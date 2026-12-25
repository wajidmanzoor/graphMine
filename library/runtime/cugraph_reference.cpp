#include <cugraph_c/array.h>
#include <cugraph_c/coo.h>
#include <cugraph_c/graph_generators.h>
#include <cugraph_c/layout_algorithms.h>
#include <cugraph_c/centrality_algorithms.h>
#include <cugraph_c/community_algorithms.h>
#include <cugraph_c/core_algorithms.h>
#include <cugraph_c/graph.h>
#include <cugraph_c/graph_functions.h>
#include <cugraph_c/labeling_algorithms.h>
#include <cugraph_c/random.h>
#include <cugraph_c/resource_handle.h>
#include <cugraph_c/sampling_algorithms.h>
#include <cugraph_c/similarity_algorithms.h>
#include <cugraph_c/traversal_algorithms.h>
// The pinned tree header repeats an unused layout typedef. Rename only that
// unused declaration so both unchanged public C headers can share this TU.
#define cugraph_layout_result_t graphmine_unused_tree_layout_tag
#include <cugraph_c/tree_algorithms.h>
#undef cugraph_layout_result_t

#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <queue>
#include <set>
#include <type_traits>

#include "internal.hpp"
#include "cugraph_cpp_extension.hpp"
#include "family_util.hpp"
#include "native_time.hpp"
#include "native_random.hpp"

namespace graphmine::runtime {
namespace {
template <class T, void (*Free)(T*)>
using Owned = std::unique_ptr<T, decltype(Free)>;
struct Error {
  cugraph_error_t* value = nullptr;
  ~Error() {
    if (value) cugraph_error_free(value);
  }
  void check(cugraph_error_code_t status) {
    if (status != CUGRAPH_SUCCESS)
      throw Failure(
          status == CUGRAPH_ALLOC_ERROR ? "resource_limit" : "backend_failure",
          value ? cugraph_error_message(value) : "libcugraph failed without an error message");
  }
};
template <class T>
constexpr cugraph_data_type_id_t type_id() {
  return std::is_same_v<T, double> ? FLOAT64 : std::is_same_v<T,float> ? FLOAT32 : INT32;
}
struct Array {
  Owned<cugraph_type_erased_device_array_t, cugraph_type_erased_device_array_free> value{
      nullptr, cugraph_type_erased_device_array_free};
  Owned<cugraph_type_erased_device_array_view_t, cugraph_type_erased_device_array_view_free> view{
      nullptr, cugraph_type_erased_device_array_view_free};
  template <class T>
  Array(const cugraph_resource_handle_t* handle, const std::vector<T>& data) {
    Error error;
    cugraph_type_erased_device_array_t* raw = nullptr;
    const auto status = cugraph_type_erased_device_array_create(handle, data.size(), type_id<T>(),
                                                                &raw, &error.value);
    value.reset(raw);
    error.check(status);
    view.reset(cugraph_type_erased_device_array_view(value.get()));
    if (!view) throw Failure("resource_limit", "libcugraph array view allocation failed");
    if (!data.empty())
      error.check(cugraph_type_erased_device_array_view_copy_from_host(
          handle, view.get(), reinterpret_cast<const byte_t*>(data.data()), &error.value));
  }
};
template <class T>
std::vector<T> copy(const cugraph_resource_handle_t* handle,
                    cugraph_type_erased_device_array_view_t* view) {
  Owned<cugraph_type_erased_device_array_view_t, cugraph_type_erased_device_array_view_free> owner(
      view, cugraph_type_erased_device_array_view_free);
  require(view && cugraph_type_erased_device_array_view_type(view) == type_id<T>(),
          "Unexpected libcugraph result array type");
  std::vector<T> result(cugraph_type_erased_device_array_view_size(view));
  Error error;
  if (!result.empty())
    error.check(cugraph_type_erased_device_array_view_copy_to_host(
        handle, reinterpret_cast<byte_t*>(result.data()), view, &error.value));
  return result;
}
struct Instance {
  DeviceScope device;
  Owned<cugraph_resource_handle_t, cugraph_free_resource_handle> handle{
      nullptr, cugraph_free_resource_handle};
  std::vector<std::int32_t> ids;
  std::unique_ptr<Array> vertices, starts, ends, weights;
  Owned<cugraph_graph_t, cugraph_graph_free> graph{nullptr, cugraph_graph_free};
  Instance(const WeightedGraph& input, int ordinal, Work& work, bool transposed = false)
      : device(ordinal) {
    if (input.rows.size() >= INT32_MAX)
      throw Failure("unsupported_input",
                    "This libcugraph profile requires fewer than INT32_MAX vertices");
    ids.resize(input.rows.size());
    std::iota(ids.begin(), ids.end(), 0);
    std::vector<std::int32_t> src, dst;
    std::vector<double> weight;
    for (VertexIndex u = 0; u < input.rows.size(); ++u)
      for (const auto& arc : input.rows[u]) {
        work.tick();
        src.push_back(u);
        dst.push_back(arc.target);
        weight.push_back(arc.weight);
      }
    if (src.size() >= INT32_MAX)
      throw Failure("unsupported_input",
                    "This libcugraph profile requires fewer than INT32_MAX arcs");
    handle.reset(cugraph_create_resource_handle(nullptr));
    if (!handle) throw Failure("resource_limit", "libcugraph resource allocation failed");
    vertices = std::make_unique<Array>(handle.get(), ids);
    starts = std::make_unique<Array>(handle.get(), src);
    ends = std::make_unique<Array>(handle.get(), dst);
    weights = std::make_unique<Array>(handle.get(), weight);
    cugraph_graph_properties_t properties{input.directed ? FALSE : TRUE, FALSE};
    cugraph_graph_t* raw = nullptr;
    Error error;
    const auto status = cugraph_graph_create_with_times_sg(
        handle.get(), &properties, vertices->view.get(), starts->view.get(), ends->view.get(),
        weights->view.get(), nullptr, nullptr, nullptr, nullptr, transposed ? TRUE : FALSE, TRUE,
        FALSE, FALSE, FALSE, TRUE, &raw, &error.value);
    graph.reset(raw);
    error.check(status);
  }
};
bool edgeless(const WeightedGraph& input) {
  return std::all_of(input.rows.begin(), input.rows.end(),
                     [](const auto& row) { return row.empty(); });
}
template <class T>
std::vector<T> mapped(const std::vector<std::int32_t>& ids, const std::vector<T>& values,
                      std::size_t n) {
  require(ids.size() == n && values.size() == n,
          "libcugraph returned an incomplete vertex mapping");
  std::vector<T> result(n);
  std::vector<bool> seen(n, false);
  for (std::size_t i = 0; i < n; ++i) {
    require(ids[i] >= 0 && static_cast<std::size_t>(ids[i]) < n && !seen[ids[i]],
            "libcugraph returned an invalid vertex mapping");
    seen[ids[i]] = true;
    result[ids[i]] = values[i];
  }
  return result;
}
}  // namespace

std::vector<std::vector<VertexIndex>> cugraph_walks(const WeightedGraph& input,
                                                    const std::vector<VertexIndex>& starts,
                                                    std::uint64_t length, const std::string& model,
                                                    double p, double q, std::uint64_t seed,
                                                    int device, Work& work) {
  if (starts.empty()) return {};
  if (!length || edgeless(input)) {
    work.output(starts.size());
    std::vector<std::vector<VertexIndex>> output;
    for (const auto v : starts) output.push_back({v});
    return output;
  }
  // cuGraph allocates a dense matrix even when walks reach dead ends early.
  require(length < UINT64_MAX && starts.size() <= SIZE_MAX / (length + 1),
          "Dense GPU walk allocation exceeds native storage range");
  const auto capacity = starts.size() * (length + 1);
  work.output(capacity);
  work.tick(capacity);
  Instance instance(input, device, work);
  std::vector<std::int32_t> ids(starts.begin(), starts.end());
  Array sources(instance.handle.get(), ids);
  Error error;
  cugraph_rng_state_t* raw_rng = nullptr;
  auto status = cugraph_rng_state_create(instance.handle.get(), seed, &raw_rng, &error.value);
  Owned<cugraph_rng_state_t, cugraph_rng_state_free> rng(raw_rng, cugraph_rng_state_free);
  error.check(status);
  cugraph_random_walk_result_t* raw = nullptr;
  if (model == "uniform")
    status = ::cugraph_uniform_random_walks(instance.handle.get(), rng.get(), instance.graph.get(),
                                            sources.view.get(), length, &raw, &error.value);
  else if (model == "weighted")
    status = ::cugraph_biased_random_walks(instance.handle.get(), rng.get(), instance.graph.get(),
                                           sources.view.get(), length, &raw, &error.value);
  else
    throw Failure("unsupported_input",
                  "Native GPU walks support uniform and weighted models; node2vec uses native CPU");
  Owned<cugraph_random_walk_result_t, cugraph_random_walk_result_free> result(
      raw, cugraph_random_walk_result_free);
  error.check(status);
  work.tick(0);
  const auto values =
      copy<std::int32_t>(instance.handle.get(), cugraph_random_walk_result_get_paths(result.get()));
  if (cugraph_random_walk_result_get_max_path_length(result.get()) != length ||
      values.size() != capacity)
    throw Failure("correctness_mismatch", "libcugraph returned an invalid walk matrix shape");
  std::vector<std::vector<VertexIndex>> output;
  for (std::size_t row = 0; row < starts.size(); ++row) {
    std::vector<VertexIndex> path;
    bool stopped = false;
    for (std::uint64_t col = 0; col <= length; ++col) {
      work.tick();
      const auto v = values[row * (length + 1) + col];
      if (v == -1) {
        stopped = true;
        continue;
      }
      if (stopped || v < 0 || static_cast<std::size_t>(v) >= input.rows.size())
        throw Failure("correctness_mismatch",
                      "libcugraph returned an invalid walk vertex or padding");
      path.push_back(v);
    }
    output.push_back(std::move(path));
  }
  return output;
}

std::vector<WeightedSearch> cugraph_shortest_paths(const WeightedGraph& input,
                                                   const std::vector<VertexIndex>& sources,
                                                   int device, Work& work) {
  std::vector<WeightedSearch> output;
  if (sources.empty()) return output;
  std::unique_ptr<Instance> instance;
  if (!edgeless(input)) instance = std::make_unique<Instance>(input, device, work);
  const bool all_zero = std::all_of(input.rows.begin(), input.rows.end(), [](const auto& row) {
    return std::all_of(row.begin(), row.end(), [](const Arc& arc) { return arc.weight == 0; });
  });
  const auto n = input.rows.size();
  for (const auto source : sources) {
    work.tick(n);
    WeightedSearch result{std::vector<double>(n, std::numeric_limits<double>::max()),
                          std::vector<std::int64_t>(n, -1)};
    result.distances[source] = 0;
    if (instance) {
      cugraph_paths_result_t* raw = nullptr;
      Error error;
      // libcugraph SSSP can stall when every stored length is zero. In that
      // case the answer is exactly GPU reachability with zero distance.
      std::unique_ptr<Array> seeds;
      if (all_zero)
        seeds = std::make_unique<Array>(
            instance->handle.get(), std::vector<std::int32_t>{static_cast<std::int32_t>(source)});
      const auto status =
          all_zero
              ? ::cugraph_bfs(instance->handle.get(), instance->graph.get(), seeds->view.get(),
                              FALSE, n, FALSE, TRUE, &raw, &error.value)
              : ::cugraph_sssp(instance->handle.get(), instance->graph.get(), source,
                               std::numeric_limits<double>::max(), FALSE, TRUE, &raw, &error.value);
      Owned<cugraph_paths_result_t, cugraph_paths_result_free> paths(raw,
                                                                     cugraph_paths_result_free);
      error.check(status);
      const auto ids = copy<std::int32_t>(instance->handle.get(),
                                          cugraph_paths_result_get_vertices(paths.get()));
      if (all_zero) {
        const auto hops =
            mapped(ids,
                   copy<std::int32_t>(instance->handle.get(),
                                      cugraph_paths_result_get_distances(paths.get())),
                   n);
        for (std::size_t v = 0; v < n; ++v)
          if (hops[v] >= 0 && hops[v] < INT32_MAX) result.distances[v] = 0;
      } else
        result.distances = mapped(
            ids,
            copy<double>(instance->handle.get(), cugraph_paths_result_get_distances(paths.get())),
            n);
      require(result.distances[source] == 0, "libcugraph returned a nonzero source distance");
      // Build an acyclic witness tree from tight edges. Equal-cost zero cycles
      // may have cyclic predecessor choices in the upstream result.
      std::queue<VertexIndex> queue;
      queue.push(source);
      std::vector<bool> seen(n, false);
      seen[source] = true;
      while (!queue.empty()) {
        const auto u = queue.front();
        queue.pop();
        for (const auto& arc : input.rows[u]) {
          work.tick();
          const auto sum = result.distances[u] + arc.weight,
                     distance = result.distances[arc.target];
          require(distance <= sum, "libcugraph distance violates an edge relaxation");
          if (!seen[arc.target] && distance == sum) {
            seen[arc.target] = true;
            result.predecessors[arc.target] = u;
            queue.push(arc.target);
          }
        }
      }
      for (VertexIndex v = 0; v < n; ++v) {
        require(std::isfinite(result.distances[v]) && result.distances[v] >= 0,
                "libcugraph returned an invalid path distance");
        require((result.distances[v] < std::numeric_limits<double>::max()) == seen[v],
                "libcugraph distance has no path witness");
      }
    }
    output.push_back(std::move(result));
  }
  return output;
}

std::vector<std::pair<VertexIndex, VertexIndex>> cugraph_spanning_forest(const WeightedGraph& input,
                                                                         bool maximum, int device,
                                                                         Work& work) {
  if (edgeless(input)) return {};
  // A spanning forest depends only on edge-weight ordering. Consecutive ranks
  // preserve that ordering exactly and keep the upstream solver away from
  // extreme magnitudes, negative weights and overflow in its tie adjustment.
  std::map<double, std::size_t> ranks;
  for (const auto& row : input.rows)
    for (const auto& arc : row) ranks.emplace(arc.weight, 0);
  std::size_t next = 0;
  for (auto& [weight, rank] : ranks) rank = ++next;
  auto ordered = input;
  for (auto& row : ordered.rows)
    for (auto& arc : row)
      arc.weight = maximum ? ranks.size() + 1 - ranks.at(arc.weight) : ranks.at(arc.weight);
  Instance instance(ordered, device, work);
  cugraph_induced_subgraph_result_t* raw = nullptr;
  Error error;
  const auto status = ::cugraph_minimum_spanning_tree(instance.handle.get(), instance.graph.get(),
                                                      TRUE, &raw, &error.value);
  Owned<cugraph_induced_subgraph_result_t, cugraph_induced_subgraph_result_free> result(
      raw, cugraph_induced_subgraph_result_free);
  error.check(status);
  const auto src =
      copy<std::int32_t>(instance.handle.get(), cugraph_induced_subgraph_get_sources(result.get()));
  const auto dst = copy<std::int32_t>(instance.handle.get(),
                                      cugraph_induced_subgraph_get_destinations(result.get()));
  require(src.size() == dst.size(), "libcugraph forest returned mismatched endpoints");
  std::vector<std::pair<VertexIndex, VertexIndex>> output;
  for (std::size_t i = 0; i < src.size(); ++i) {
    require(src[i] >= 0 && dst[i] >= 0, "libcugraph forest returned negative endpoints");
    output.emplace_back(src[i], dst[i]);
  }
  return output;
}

std::vector<std::vector<VertexIndex>> cugraph_components(const WeightedGraph& input, bool strong,
                                                         int device, Work& work) {
  std::vector<std::vector<VertexIndex>> output;
  if (edgeless(input)) {
    for (VertexIndex v = 0; v < input.rows.size(); ++v) output.push_back({v});
    return output;
  }
  Instance instance(input, device, work);
  cugraph_labeling_result_t* raw = nullptr;
  Error error;
  const auto status =
      strong ? ::cugraph_strongly_connected_components(instance.handle.get(), instance.graph.get(),
                                                       TRUE, &raw, &error.value)
             : ::cugraph_weakly_connected_components(instance.handle.get(), instance.graph.get(),
                                                     TRUE, &raw, &error.value);
  Owned<cugraph_labeling_result_t, cugraph_labeling_result_free> result(
      raw, cugraph_labeling_result_free);
  error.check(status);
  const auto ids =
      copy<std::int32_t>(instance.handle.get(), cugraph_labeling_result_get_vertices(result.get()));
  const auto labels = mapped(
      ids,
      copy<std::int32_t>(instance.handle.get(), cugraph_labeling_result_get_labels(result.get())),
      input.rows.size());
  std::map<std::int32_t, std::vector<VertexIndex>> groups;
  for (VertexIndex v = 0; v < labels.size(); ++v) groups[labels[v]].push_back(v);
  for (auto& [label, members] : groups) output.push_back(std::move(members));
  return output;
}

std::vector<double> cugraph_pagerank(const WeightedGraph& input,
                                     const std::vector<double>& personalization, double alpha,
                                     double tolerance, std::uint64_t iterations, int device,
                                     Work& work) {
  if (edgeless(input)) return personalization;
  Instance instance(input, device, work, true);
  Array seeds(instance.handle.get(), instance.ids), weights(instance.handle.get(), personalization);
  // Reserve a bounded worst-case iteration cost before entering an upstream
  // call that cannot consult Work during its CUDA iterations.
  std::uint64_t cost = input.rows.size();
  for (const auto& row : input.rows) cost += row.size();
  auto allowed = iterations;
  if (work.max_candidates) {
    const auto remaining = *work.max_candidates - std::min(work.candidates, *work.max_candidates);
    allowed = remaining > cost
        ? std::min(iterations, (remaining - cost) / std::max<std::uint64_t>(1, cost)) : 0;
  }
  if (!allowed) throw Failure("resource_limit", "PageRank GPU iteration budget exhausted");
  cugraph_centrality_result_t* raw = nullptr;
  Error error;
  const auto status = ::cugraph_personalized_pagerank_allow_nonconvergence(
      instance.handle.get(), instance.graph.get(), nullptr, nullptr, nullptr, nullptr,
      seeds.view.get(), weights.view.get(), alpha,
      std::max(tolerance, 1e-12) * 0.25 / input.rows.size(), allowed, TRUE, &raw, &error.value);
  Owned<cugraph_centrality_result_t, cugraph_centrality_result_free> result(
      raw, cugraph_centrality_result_free);
  error.check(status);
  const auto used = cugraph_centrality_result_get_num_iterations(result.get());
  require(used <= allowed, "libcugraph exceeded its PageRank iteration bound");
  work.tick_product({cost, used});
  if (!cugraph_centrality_result_converged(result.get()))
    throw Failure(allowed < iterations ? "resource_limit" : "convergence_failure",
                  "libcugraph PageRank did not converge within its iteration budget");
  const auto ids = copy<std::int32_t>(instance.handle.get(),
                                      cugraph_centrality_result_get_vertices(result.get()));
  return mapped(
      ids, copy<double>(instance.handle.get(), cugraph_centrality_result_get_values(result.get())),
      input.rows.size());
}

std::vector<double> cugraph_jaccard(const WeightedGraph& input,
    const std::vector<std::pair<VertexIndex, VertexIndex>>& pairs, int device, Work& work) {
  return cugraph_similarity(input, pairs, "jaccard", device, work);
}
namespace {
// This version computes both norms on the intersection of structural
// coordinates. A complete bipartite incidence layout gives every row the
// entire coordinate domain, including explicit zeros for non-neighbors.
// Original graph edge weights are deliberately irrelevant.
WeightedGraph cosine_incidence(const WeightedGraph& input, std::size_t pairs, Work& work) {
  const auto n = input.rows.size();
  if (n > 512 || (n && pairs > 4194304 / n))
    throw Failure("unsupported_input", "cuGraph cosine allows <=512 vertices and <=4194304 pair coordinates");
  work.tick_product({n, pairs});
  work.tick_product({n, n});
  WeightedGraph encoded;
  encoded.rows.resize(n * 2);
  std::vector<bool> present(n);
  for (VertexIndex u = 0; u < n; ++u) {
    std::fill(present.begin(), present.end(), false);
    for (const auto& arc : input.rows[u]) present[arc.target] = true;
    // An isolate's own column is zero in all other rows. Its private unit
    // avoids a zero norm while preserving zero similarity to every other row.
    if (input.rows[u].empty()) present[u] = true;
    for (VertexIndex v = 0; v < n; ++v) {
      const auto column = static_cast<VertexIndex>(n + v);
      const double value = present[v] ? 1.0 : 0.0;
      encoded.rows[u].push_back({column, value});
      encoded.rows[column].push_back({u, value});
    }
  }
  return encoded;
}

void normalize_cosine_ties(std::vector<double>& scores) {
  // Distinct squared binary cosines are fractions with denominators <=512^2.
  // Distinct scores therefore differ by >=1/(2*512^4), over 7e-12. The
  // dot product and both sums of squares are exact small integers. Group
  // only sqrt/division roundoff so top-k keeps the stable pair-ID tie break.
  constexpr double tolerance = 32 * std::numeric_limits<double>::epsilon();
  std::map<double, double> representatives;
  for (double score : scores) {
    if (!(score >= 0.0 && score <= 1.0 + tolerance))
      throw Failure("correctness_mismatch", "Nonfinite or out-of-range cuGraph cosine score");
    representatives.emplace(score, score);
  }
  double previous = -1.0;
  for (auto& [score, value] : representatives) {
    if (score - previous > tolerance) previous = score;
    value = 1.0 - previous <= tolerance ? 1.0 : previous;
  }
  for (auto& score : scores) score = representatives.at(score);
}
}  // namespace

std::vector<double> cugraph_similarity(const WeightedGraph& input,
    const std::vector<std::pair<VertexIndex, VertexIndex>>& pairs, const std::string& measure,
    int device, Work& work) {
  if (pairs.empty()) return {};
  const bool cosine = measure == "cosine";
  if (!cosine && edgeless(input)) return std::vector<double>(pairs.size(), 0);
  std::optional<WeightedGraph> incidence;
  if (cosine) incidence = cosine_incidence(input, pairs.size(), work);
  Instance instance(incidence ? *incidence : input, device, work);
  std::vector<std::int32_t> first, second;
  std::map<std::pair<VertexIndex, VertexIndex>, std::size_t> positions;
  for (std::size_t i = 0; i < pairs.size(); ++i) {
    first.push_back(pairs[i].first);
    second.push_back(pairs[i].second);
    positions[pairs[i]] = i;
  }
  Array a(instance.handle.get(), first), b(instance.handle.get(), second);
  cugraph_vertex_pairs_t* raw_pairs = nullptr;
  Error error;
  auto status = cugraph_create_vertex_pairs(instance.handle.get(), instance.graph.get(),
                                            a.view.get(), b.view.get(), &raw_pairs, &error.value);
  Owned<cugraph_vertex_pairs_t, cugraph_vertex_pairs_free> selected(raw_pairs,
                                                                    cugraph_vertex_pairs_free);
  error.check(status);
  cugraph_similarity_result_t* raw = nullptr;
  const auto function = cosine ? ::cugraph_cosine_similarity_coefficients
      : measure == "overlap" ? ::cugraph_overlap_coefficients
      : measure == "sorensen" ? ::cugraph_sorensen_coefficients : ::cugraph_jaccard_coefficients;
  status = function(instance.handle.get(), instance.graph.get(),
                    selected.get(), cosine ? TRUE : FALSE, TRUE, &raw, &error.value);
  Owned<cugraph_similarity_result_t, cugraph_similarity_result_free> result(
      raw, cugraph_similarity_result_free);
  error.check(status);
  const auto scores =
      copy<double>(instance.handle.get(), cugraph_similarity_result_get_similarity(result.get()));
  first = copy<std::int32_t>(instance.handle.get(), cugraph_vertex_pairs_get_first(selected.get()));
  second =
      copy<std::int32_t>(instance.handle.get(), cugraph_vertex_pairs_get_second(selected.get()));
  require(scores.size() == pairs.size() && first.size() == pairs.size() &&
              second.size() == pairs.size(),
          "libcugraph returned incomplete pair scores");
  std::vector<double> output(pairs.size());
  std::vector<bool> seen(pairs.size(), false);
  for (std::size_t i = 0; i < scores.size(); ++i) {
    const auto found = positions.find({first[i], second[i]});
    require(found != positions.end() && !seen[found->second],
            "libcugraph returned an invalid pair mapping");
    seen[found->second] = true;
    // All public profiles define an empty-neighborhood similarity as zero.
    // This boundary normalization also handles upstream 0/0 for isolated endpoints.
    output[found->second] = input.rows[first[i]].empty() || input.rows[second[i]].empty()
        ? 0.0 : scores[i];
  }
  if (cosine) normalize_cosine_ties(output);
  return output;
}
std::vector<double> cugraph_betweenness(const WeightedGraph& input, int device, Work& work) {
  if (input.rows.size() < 3 || edgeless(input)) return std::vector<double>(input.rows.size(), 0);
  std::uint64_t per_source = input.rows.size();
  for (const auto& row : input.rows) per_source += row.size();
  work.tick_product({per_source, input.rows.size()});
  Instance instance(input, device, work);
  cugraph_centrality_result_t* raw = nullptr;
  Error error;
  const auto status = ::cugraph_betweenness_centrality(
      instance.handle.get(), instance.graph.get(), nullptr, FALSE, FALSE, TRUE, &raw, &error.value);
  Owned<cugraph_centrality_result_t, cugraph_centrality_result_free> result(
      raw, cugraph_centrality_result_free);
  error.check(status);
  const auto ids = copy<std::int32_t>(instance.handle.get(),
                                      cugraph_centrality_result_get_vertices(result.get()));
  auto values = mapped(
      ids, copy<double>(instance.handle.get(), cugraph_centrality_result_get_values(result.get())),
      input.rows.size());
  if (!input.directed)
    for (auto& value : values) value *= 2;
  work.tick(0);
  return values;
}
SampledBetweenness cugraph_sampled_betweenness(const WeightedGraph& input, std::uint64_t count,
                                              std::uint64_t seed, bool normalized,
                                              int device, Work& work) {
  Instance instance(input, device, work);
  Error error;
  cugraph_rng_state_t* raw_rng = nullptr;
  auto status = cugraph_rng_state_create(instance.handle.get(), seed, &raw_rng, &error.value);
  Owned<cugraph_rng_state_t, cugraph_rng_state_free> rng(raw_rng, cugraph_rng_state_free);
  error.check(status);
  cugraph_type_erased_device_array_t* raw_sources = nullptr;
  status = cugraph_select_random_vertices(instance.handle.get(), instance.graph.get(), rng.get(),
                                          count, &raw_sources, &error.value);
  Owned<cugraph_type_erased_device_array_t, cugraph_type_erased_device_array_free> sources(
      raw_sources, cugraph_type_erased_device_array_free);
  error.check(status);
  const auto selected = copy<std::int32_t>(instance.handle.get(),
      cugraph_type_erased_device_array_view(sources.get()));
  require(selected.size() == count, "libcugraph returned the wrong sample size");
  std::vector<bool> seen(input.rows.size(), false);
  SampledBetweenness output;
  for (const auto v : selected) {
    require(v >= 0 && static_cast<std::size_t>(v) < seen.size() && !seen[v],
            "libcugraph returned invalid or duplicate sampled sources");
    seen[v] = true;
    output.sources.push_back(v);
  }
  // These are mathematical zero-score boundaries, still using the upstream
  // sampler so the disclosed source set describes the actual request.
  if (input.rows.size() < 3 || edgeless(input)) {
    output.values.assign(input.rows.size(), 0);
    return output;
  }
  Owned<cugraph_type_erased_device_array_view_t, cugraph_type_erased_device_array_view_free> view(
      cugraph_type_erased_device_array_view(sources.get()), cugraph_type_erased_device_array_view_free);
  std::uint64_t per_source = input.rows.size();
  for (const auto& row : input.rows) per_source += row.size();
  work.tick_product({per_source, count});
  cugraph_centrality_result_t* raw = nullptr;
  status = ::cugraph_betweenness_centrality(instance.handle.get(), instance.graph.get(),
      view.get(), normalized ? TRUE : FALSE, FALSE, TRUE, &raw, &error.value);
  Owned<cugraph_centrality_result_t, cugraph_centrality_result_free> result(
      raw, cugraph_centrality_result_free);
  error.check(status);
  output.values = mapped(copy<std::int32_t>(instance.handle.get(),
      cugraph_centrality_result_get_vertices(result.get())),
      copy<double>(instance.handle.get(), cugraph_centrality_result_get_values(result.get())),
      input.rows.size());
  work.tick(0);
  return output;
}

std::vector<double> cugraph_spectral_centrality(const WeightedGraph& input, bool katz,
                                               double alpha, double beta, double tolerance,
                                               std::uint64_t iterations, int device, Work& work) {
  if (input.rows.empty()) return {};
  Instance instance(input, device, work, true);
  Error error;
  cugraph_centrality_result_t* raw = nullptr;
  const auto status = katz
      ? ::cugraph_katz_centrality(instance.handle.get(), instance.graph.get(), nullptr,
                                 alpha, beta, tolerance, iterations, TRUE, &raw, &error.value)
      : ::cugraph_eigenvector_centrality(instance.handle.get(), instance.graph.get(),
                                         tolerance, iterations, TRUE, &raw, &error.value);
  Owned<cugraph_centrality_result_t, cugraph_centrality_result_free> result(
      raw, cugraph_centrality_result_free);
  error.check(status);
  auto values = mapped(copy<std::int32_t>(instance.handle.get(),
      cugraph_centrality_result_get_vertices(result.get())),
      copy<double>(instance.handle.get(), cugraph_centrality_result_get_values(result.get())),
      input.rows.size());
  work.tick(0);
  return values;
}

HitsScores cugraph_hits_scores(const WeightedGraph& input, double tolerance,
                              std::uint64_t iterations, int device, Work& work) {
  if (input.rows.empty()) return {};
  if (edgeless(input))
    throw Failure("unsupported_input", "HITS requires at least one non-loop edge on a nonempty graph");
  Instance instance(input, device, work, true);
  Error error;
  cugraph_hits_result_t* raw = nullptr;
  const auto status = ::cugraph_hits(instance.handle.get(), instance.graph.get(), tolerance,
                                    iterations, nullptr, nullptr, TRUE, TRUE, &raw, &error.value);
  Owned<cugraph_hits_result_t, cugraph_hits_result_free> result(raw, cugraph_hits_result_free);
  error.check(status);
  const auto ids = copy<std::int32_t>(instance.handle.get(), cugraph_hits_result_get_vertices(result.get()));
  HitsScores output{
      mapped(ids, copy<double>(instance.handle.get(), cugraph_hits_result_get_hubs(result.get())), input.rows.size()),
      mapped(ids, copy<double>(instance.handle.get(), cugraph_hits_result_get_authorities(result.get())), input.rows.size()),
      cugraph_hits_result_get_hub_score_differences(result.get()),
      cugraph_hits_result_get_number_of_iterations(result.get())};
  work.tick(0);
  return output;
}

std::vector<std::uint32_t> cugraph_core_numbers(const WeightedGraph& input, int device,
                                                Work& work) {
  if (edgeless(input)) return std::vector<std::uint32_t>(input.rows.size(), 0);
  Instance instance(input, device, work);
  cugraph_core_result_t* raw = nullptr;
  Error error;
  const auto status = ::cugraph_core_number(instance.handle.get(), instance.graph.get(),
                                            K_CORE_DEGREE_TYPE_OUT, TRUE, &raw, &error.value);
  Owned<cugraph_core_result_t, cugraph_core_result_free> result(raw, cugraph_core_result_free);
  error.check(status);
  const auto ids =
      copy<std::int32_t>(instance.handle.get(), cugraph_core_result_get_vertices(result.get()));
  const auto values = mapped(
      ids,
      copy<std::int32_t>(instance.handle.get(), cugraph_core_result_get_core_numbers(result.get())),
      input.rows.size());
  std::vector<std::uint32_t> output;
  for (const auto value : values) {
    require(value >= 0, "libcugraph returned a negative core number");
    output.push_back(value);
  }
  return output;
}
std::vector<std::uint32_t> cugraph_truss_numbers(
    const WeightedGraph& input, const std::vector<std::pair<VertexIndex, VertexIndex>>& edges,
    int device, Work& work) {
  std::vector<std::uint32_t> values(edges.size(), 2);
  if (edges.empty()) return values;
  Instance instance(input, device, work);
  std::map<std::pair<VertexIndex, VertexIndex>, std::size_t> positions;
  for (std::size_t e = 0; e < edges.size(); ++e) positions[edges[e]] = e;
  std::size_t maximum_degree = 0;
  for (const auto& row : input.rows) maximum_degree = std::max(maximum_degree, row.size());
  std::vector<bool> previous(edges.size(), true);
  for (std::size_t k = 3; k <= maximum_degree + 1; ++k) {
    work.tick(input.rows.size() + edges.size());
    cugraph_induced_subgraph_result_t* raw = nullptr;
    Error error;
    const auto status = ::cugraph_k_truss_subgraph(instance.handle.get(), instance.graph.get(), k,
                                                   TRUE, &raw, &error.value);
    Owned<cugraph_induced_subgraph_result_t, cugraph_induced_subgraph_result_free> result(
        raw, cugraph_induced_subgraph_result_free);
    error.check(status);
    const auto sources = copy<std::int32_t>(instance.handle.get(),
                                            cugraph_induced_subgraph_get_sources(result.get()));
    const auto targets = copy<std::int32_t>(
        instance.handle.get(), cugraph_induced_subgraph_get_destinations(result.get()));
    require(sources.size() == targets.size(), "libcugraph returned inconsistent truss endpoints");
    if (sources.empty()) break;
    std::vector<bool> current(edges.size(), false);
    for (std::size_t i = 0; i < sources.size(); ++i) {
      work.tick();
      require(sources[i] >= 0 && targets[i] >= 0 && sources[i] != targets[i],
              "libcugraph returned invalid truss endpoints");
      const std::pair<VertexIndex, VertexIndex> edge = std::minmax(sources[i], targets[i]);
      const auto found = positions.find(edge);
      require(found != positions.end() && previous[found->second],
              "libcugraph truss output lost original edge identity or nesting");
      values[found->second] = k;
      current[found->second] = true;
    }
    previous = std::move(current);
  }
  return values;
}

std::vector<std::uint64_t> cugraph_degrees(const WeightedGraph& input, bool both,
                                         int device, Work& work) {
  const auto n = input.rows.size();
  if (edgeless(input)) return std::vector<std::uint64_t>(n, 0);
  Instance instance(input, device, work);
  Error error;
  cugraph_degrees_result_t* raw = nullptr;
  const auto status = ::cugraph_degrees(instance.handle.get(), instance.graph.get(), nullptr,
                                      TRUE, &raw, &error.value);
  Owned<cugraph_degrees_result_t, cugraph_degrees_result_free> result(raw, cugraph_degrees_result_free);
  error.check(status);
  const auto ids = copy<std::int32_t>(instance.handle.get(), cugraph_degrees_result_get_vertices(result.get()));
  const auto out = mapped(ids, copy<std::int32_t>(instance.handle.get(),
      cugraph_degrees_result_get_out_degrees(result.get())), n);
  const auto in = both && input.directed ? mapped(ids, copy<std::int32_t>(instance.handle.get(),
      cugraph_degrees_result_get_in_degrees(result.get())), n) : std::vector<std::int32_t>(n, 0);
  std::vector<std::uint64_t> output(n);
  for (std::size_t i = 0; i < n; ++i) {
    work.tick();
    if (out[i] < 0 || in[i] < 0) throw Failure("correctness_mismatch", "Negative upstream degree");
    output[i] = static_cast<std::uint64_t>(out[i]) + static_cast<std::uint64_t>(in[i]);
  }
  return output;
}

std::vector<std::uint64_t> cugraph_vertex_triangles(const WeightedGraph& input,
                                                  int device, Work& work) {
  const auto n = input.rows.size();
  // The linked int32 graph returns int32 per-vertex counts. Bound the largest
  // possible neighborhood clique count before executing unchanged upstream code.
  if (n > 65536) throw Failure("unsupported_input", "cuGraph triangle counts require n<=65536 to bound int32 counts");
  if (edgeless(input)) return std::vector<std::uint64_t>(n, 0);
  Instance instance(input, device, work);
  Error error;
  cugraph_triangle_count_result_t* raw = nullptr;
  const auto status = ::cugraph_triangle_count(instance.handle.get(), instance.graph.get(), nullptr,
                                              TRUE, &raw, &error.value);
  Owned<cugraph_triangle_count_result_t, cugraph_triangle_count_result_free> result(raw, cugraph_triangle_count_result_free);
  error.check(status);
  const auto counts = mapped(copy<std::int32_t>(instance.handle.get(), cugraph_triangle_count_result_get_vertices(result.get())),
      copy<std::int32_t>(instance.handle.get(), cugraph_triangle_count_result_get_counts(result.get())), n);
  std::vector<std::uint64_t> output;
  output.reserve(n);
  for (const auto count : counts) {
    work.tick();
    if (count < 0) throw Failure("correctness_mismatch", "Negative upstream triangle count");
    output.push_back(static_cast<std::uint64_t>(count));
  }
  return output;
}

std::vector<std::size_t> cugraph_communities(const WeightedGraph& input, const std::string& method,
    double resolution, std::uint64_t seed, int device, Work& work) {
  std::vector<std::size_t> assignment(input.rows.size());
  std::iota(assignment.begin(), assignment.end(), 0);
  const bool positive = std::any_of(input.rows.begin(), input.rows.end(), [](const auto& row) {
    return std::any_of(row.begin(), row.end(), [](const auto& arc) { return arc.weight > 0; });
  });
  if (!positive) return assignment;
  Instance instance(input, device, work);
  Error error;
  cugraph_rng_state_t* raw_rng = nullptr;
  auto status = cugraph_rng_state_create(instance.handle.get(), seed, &raw_rng, &error.value);
  Owned<cugraph_rng_state_t, cugraph_rng_state_free> rng(raw_rng, cugraph_rng_state_free);
  error.check(status);
  cugraph_hierarchical_clustering_result_t* raw = nullptr;
  if (method == "louvain")
    status = ::cugraph_louvain(instance.handle.get(), instance.graph.get(), 100, 1e-7, resolution, TRUE, &raw, &error.value);
  else if (method == "leiden")
    status = ::cugraph_leiden(instance.handle.get(), rng.get(), instance.graph.get(), 100, resolution, 1.0, TRUE, &raw, &error.value);
  else if (method == "ecg")
    status = ::cugraph_ecg(instance.handle.get(), rng.get(), instance.graph.get(), 0.05, 16, 100, 1e-7, resolution, TRUE, &raw, &error.value);
  else throw Failure("unsupported_input", "Unknown cuGraph community method");
  Owned<cugraph_hierarchical_clustering_result_t, cugraph_hierarchical_clustering_result_free> result(raw, cugraph_hierarchical_clustering_result_free);
  error.check(status);
  const auto labels = mapped(copy<std::int32_t>(instance.handle.get(), cugraph_hierarchical_clustering_result_get_vertices(result.get())),
      copy<std::int32_t>(instance.handle.get(), cugraph_hierarchical_clustering_result_get_clusters(result.get())), input.rows.size());
  for (std::size_t i = 0; i < labels.size(); ++i) {
    work.tick();
    if (labels[i] < 0 || static_cast<std::size_t>(labels[i]) >= labels.size())
      throw Failure("correctness_mismatch", "Invalid cuGraph community label");
    assignment[i] = static_cast<std::size_t>(labels[i]);
  }
  return assignment;
}
namespace {
json::object cugraph_partition_statistics(const Graph& graph, const json::object& args,
                                           const WeightedGraph& input, bool weighted,
                                           int ordinal, Work& work) {
  using namespace family_util;
  fields(args, {"mode", "partition", "vertices", "resolution", "weight_mode"});
  require(!graph.directed(), "cuGraph quality metrics require undirected input");
  require(!args.contains("resolution") || number(args.at("resolution"), "resolution") == 1.,
          "cuGraph quality metrics require resolution=1");
  const auto mode = choice(args, "mode", "partition", {"partition", "cut"});
  const auto n = graph.vertex_count();
  std::vector<std::int32_t> labels(n, -1);
  std::vector<std::size_t> sizes;
  if (mode == "cut") {
    require(!args.contains("partition") || args.at("partition").as_array().empty(),
            "Cut mode accepts a subset only");
    require(args.contains("vertices"), "Cut mode requires vertices");
    const auto selected = vertices(graph, args.at("vertices"), "vertices");
    require(!selected.empty() && selected.size() < n, "Cut requires a nonempty proper subset");
    std::fill(labels.begin(), labels.end(), 0);
    for (auto v : selected) labels[v] = 1;
    sizes = {n - selected.size(), selected.size()};
  } else {
    require(!args.contains("vertices") || args.at("vertices").as_array().empty(),
            "Partition mode does not take a vertex subset");
    require(args.contains("partition"), "A complete partition is required");
    for (const auto& group : args.at("partition").as_array()) {
      const auto members = vertices(graph, group, "partition");
      require(!members.empty(), "Empty partition group");
      for (const auto v : members) {
        require(labels[v] == -1, "Partition groups overlap");
        labels[v] = static_cast<std::int32_t>(sizes.size());
      }
      sizes.push_back(members.size());
    }
    require(std::find(labels.begin(), labels.end(), -1) == labels.end(),
            "Partition must cover every vertex");
  }
  if (sizes.size() > 256)
    throw Failure("unsupported_input", "cuGraph partition quality supports at most 256 groups");
  const auto strengths = cugraph_weight_sums(input, ordinal, work);
  if (strengths.size() != n)
    throw Failure("correctness_mismatch", "cuGraph strength vector has the wrong length");
  auto certify = [](double value, long double reference) {
    if (!std::isfinite(value) || value < 0 ||
        std::abs(value - reference) > 1e-10L * std::abs(reference))
      throw Failure("correctness_mismatch", "cuGraph strength or edge cut failed the numerical check");
  };
  std::vector<long double> volume(sizes.size());
  std::size_t edges = 0, crossing = 0;
  long double expected_cut = 0;
  for (VertexIndex u = 0; u < n; ++u) {
    long double total = 0;
    for (const auto& arc : input.rows[u]) {
      work.tick();
      total += arc.weight;
      if (u >= arc.target) continue;
      ++edges;
      if (labels[u] != labels[arc.target]) {
        ++crossing;
        expected_cut += arc.weight;
      }
    }
    certify(strengths[u], total);
    volume[labels[u]] += strengths[u];
  }
  work.tick_product({sizes.size(), n + 2 * edges});
  auto score = [&](Instance& instance, bool modularity) {
    Array assignment(instance.handle.get(), labels);
    double value = 0;
    Error error;
    const auto call = modularity ? cugraph_analyze_clustering_modularity
                                 : cugraph_analyze_clustering_edge_cut;
    error.check(call(instance.handle.get(), instance.graph.get(), sizes.size(),
                     instance.vertices->view.get(), assignment.view.get(), &value, &error.value));
    return value;
  };
  Instance instance(input, ordinal, work);
  const auto cut = score(instance, false);
  certify(cut, expected_cut);
  json::array rows;
  if (mode == "cut") {
    const auto denom = std::min(volume[0], volume[1]);
    json::value conductance = nullptr;
    if (denom > 0) {
      const auto ratio = cut / denom;
      if (ratio > 1 + 1e-10L) throw Failure("correctness_mismatch", "Invalid conductance");
      conductance = std::min(1., static_cast<double>(ratio));
    }
    rows = {json::object{{"metric", "cut_size"}, {"value", cut}},
            json::object{{"metric", "conductance"}, {"value", conductance}}};
  } else {
    const auto total = std::accumulate(volume.begin(), volume.end(), 0.L);
    if (total <= 0)
      throw Failure("unsupported_input", "cuGraph modularity requires positive total strength");
    const auto modularity = score(instance, true);
    long double expected = 1 - 2.L * cut / total;
    for (auto v : volume) expected -= (v / total) * (v / total);
    if (!std::isfinite(modularity) || std::abs(modularity - expected) > 1e-9L)
      throw Failure("correctness_mismatch", "cuGraph modularity failed the partition check");
    // Coverage and performance always refer to unweighted unordered pairs.
    double unit_cut = cut;
    if (weighted) {
      auto unit = input;
      for (auto& row : unit.rows) for (auto& arc : row) arc.weight = 1;
      Instance topology(unit, ordinal, work);
      unit_cut = score(topology, false);
    }
    if (unit_cut != crossing)
      throw Failure("correctness_mismatch", "cuGraph returned an inconsistent unit edge cut");
    const double pairs = n * (n - 1) / 2.;
    double within = 0;
    for (auto size : sizes) within += size * (size - 1) / 2.;
    const auto coverage = (edges - unit_cut) / edges;
    const auto performance = (edges - unit_cut + pairs - within - unit_cut) / pairs;
    rows = {json::object{{"metric", "modularity"}, {"value", modularity}},
            json::object{{"metric", "unweighted_coverage"}, {"value", coverage}},
            json::object{{"metric", "unweighted_performance"}, {"value", performance}}};
  }
  work.output(rows.size());
  auto out = output(args, {{"metrics", rows}}, {{"metrics", result_port("table", rows)}}, true, "exact");
  out["diagnostics"] = json::object{
      {"edge_cut", "cugraph_analyze_clustering_edge_cut"},
      {"strengths", "cugraph::compute_out_weight_sums"},
      {"normalization", mode == "cut" ? "boundary divided by smaller volume"
                                     : "unweighted cut and unordered pair counts"}};
  if (mode == "partition")
    out.at("diagnostics").as_object()["modularity"] = "cugraph_analyze_clustering_modularity";
  return out;
}
}  // namespace

json::object cugraph_next_extension(const std::string& problem,const Graph& graph,const json::object& args,const std::string& backend,int ordinal,Work& work) {
  using namespace family_util;
  require(cugraph_extension_compiled(),"These cuGraph profiles require the exact reviewed native distribution");
  auto result_value=[&](json::object result,json::object ports,const char* quality="exact") {return output(args,std::move(result),std::move(ports),true,quality);};
  if(problem=="graph-generators") {
    fields(args,{"model","n","probability","attachment_edges","directed","seed","tau1","tau2","mixing","average_degree","min_community","max_iterations","rmat_edge_factor","rmat_probabilities","rmat_scramble","rmat_edge_policy", "gnm_edges"},{"n"});
    require(!args.contains("gnm_edges") || args.at("gnm_edges").is_null(), "gnm_edges requires fixed-edge generation");
    if (backend == "libcugraph-erdos-renyi") {
      require(choice(args, "model", "erdos_renyi", {"erdos_renyi"}) == "erdos_renyi",
              "This cuGraph profile requires model=erdos_renyi");
      for (const auto& [key, value] : std::map<std::string, double>{
               {"attachment_edges", 1}, {"tau1", 3}, {"tau2", 1.5}, {"mixing", .1},
               {"average_degree", 5}, {"min_community", 20}, {"max_iterations", 500},
               {"rmat_edge_factor", 16}})
        require(!args.contains(key) || number(args.at(key), key) == value,
                "Unrelated generator controls must retain defaults");
      const json::array defaults{.57, .19, .19, .05};
      require((!args.contains("rmat_probabilities") || args.at("rmat_probabilities") == defaults) &&
              boolean(args, "rmat_scramble", true) &&
              choice(args, "rmat_edge_policy", "simple", {"simple"}) == "simple",
              "R-MAT controls must retain defaults for G(n,p)");
      const auto n = natural(args, "n", 0, 1), seed = natural(args, "seed", 0);
      const auto p = args.contains("probability") ? number(args.at("probability"), "probability") : .1;
      const float threshold = static_cast<float>(p);
      require(n <= 512 && seed <= 2147483646 && p >= 0 && p <= 1 &&
              (p == 0 || p == 1 || (threshold > 0 && threshold < 1)),
              "cuGraph G(n,p) requires 1..512 vertices, seed 0..2147483646 and a float32 probability in [0,1]");
      const bool directed = boolean(args, "directed", false);
      auto [sources, targets] = cugraph_gnp(static_cast<std::int32_t>(n), threshold, seed, ordinal, work);
      json::array vertices, edges;
      work.output(n);
      for (std::size_t v = 0; v < n; ++v) vertices.push_back(json::object{{"id", v}});
      std::set<std::pair<std::int32_t, std::int32_t>> seen;
      for (std::size_t i = 0; i < sources.size(); ++i) {
        const auto u = sources[i], v = targets[i];
        if (u < 0 || v < 0 || u >= n || v >= n || !seen.emplace(u, v).second)
          throw Failure("correctness_mismatch", "Invalid or duplicate cuGraph G(n,p) arc");
        // A single independent trial per pair. Taking the union of opposite
        // directions would change the probability to 1-(1-p)^2.
        if (u == v || (!directed && u > v)) continue;
        work.output(n + edges.size() + 1);
        edges.push_back(json::object{{"id", edges.size()}, {"source", u}, {"target", v}});
      }
      json::object generated{{"graph", {{"id", "cugraph-erdos-renyi"}, {"directed", directed},
                                         {"allows_self_loops", false}, {"allows_parallel_edges", false}}},
                             {"vertices", std::move(vertices)}, {"edges", std::move(edges)}};
      auto result = result_value({{"graph", generated}, {"output_edge_count", generated.at("edges").as_array().size()}},
                                 {{"graph", result_port("graph", generated)}}, "approximate");
      result["diagnostics"] = json::object{{"solver", "cugraph::generate_erdos_renyi_graph_edgelist_gnp"},
          {"float32_probability", static_cast<double>(threshold)}, {"upstream_arcs", sources.size()},
          {"projection", directed ? "off-diagonal" : "strict upper triangle"}};
      return result;
    }
    require(choice(args,"model","erdos_renyi",{"erdos_renyi","barabasi_albert","lfr","rmat"})=="rmat","cuGraph graph generation supports explicit model=rmat only");
    for(const auto& [key,value]:std::map<std::string,double>{{"probability",.1},{"attachment_edges",1},{"tau1",3},{"tau2",1.5},{"mixing",.1},{"average_degree",5},{"min_community",20},{"max_iterations",500}})
      require(!args.contains(key) || number(args.at(key),key)==value,"Unrelated generator controls must retain defaults");
    const auto n=natural(args,"n",0,2),factor=natural(args,"rmat_edge_factor",16,1),seed=natural(args,"seed",0);
    require(n<=65536 && (n&(n-1))==0 && factor<=64,"cuGraph R-MAT requires power-of-two n in [2,65536] and edge factor1..64");
    const auto probabilities=args.contains("rmat_probabilities")?args.at("rmat_probabilities").as_array():json::array{.57,.19,.19,.05};
    require(probabilities.size()==4,"R-MAT requires four quadrant probabilities");double p[4],sum=0;
    for(int i=0;i<4;++i){p[i]=number(probabilities[i],"quadrant probability");require(p[i]>=0,"Negative quadrant probability");sum+=p[i];}
    require(std::abs(sum-1)<=1e-12 && p[0]+p[1]+p[2]<=1.,"Quadrant probabilities must sum to one");
    const bool directed=boolean(args,"directed",false),scramble=boolean(args,"rmat_scramble",true);
    const auto policy=choice(args,"rmat_edge_policy","simple",{"simple","preserve"});const auto count=n*factor;
    work.tick(count);work.output(n+count);std::size_t scale=0;for(auto x=n;x>1;x>>=1)++scale;
    DeviceScope device(ordinal);Owned<cugraph_resource_handle_t,cugraph_free_resource_handle> handle(cugraph_create_resource_handle(nullptr),cugraph_free_resource_handle);
    if(!handle)throw Failure("resource_limit","Cannot allocate cuGraph handle");Error error;cugraph_rng_state_t* raw_rng=nullptr;
    error.check(cugraph_rng_state_create(handle.get(),seed,&raw_rng,&error.value));Owned<cugraph_rng_state_t,cugraph_rng_state_free> rng(raw_rng,cugraph_rng_state_free);
    cugraph_coo_t* raw=nullptr;auto status=cugraph_generate_rmat_edgelist(handle.get(),rng.get(),scale,count,p[0],p[1],p[2],FALSE,scramble?TRUE:FALSE,&raw,&error.value);
    Owned<cugraph_coo_t,cugraph_coo_free> coo(raw,cugraph_coo_free);error.check(status);
    auto src=copy<std::int32_t>(handle.get(),cugraph_coo_get_sources(coo.get())),dst=copy<std::int32_t>(handle.get(),cugraph_coo_get_destinations(coo.get()));
    require(src.size()==count && dst.size()==count,"R-MAT returned unexpected edge count");json::array vertices,edges;
    for(std::size_t v=0;v<n;++v)vertices.push_back(json::object{{"id",v}});std::set<std::pair<std::int32_t,std::int32_t>> seen;
    for(std::size_t i=0;i<count;++i){auto u=src[i],v=dst[i];require(u>=0 && v>=0 && u<n && v<n,"R-MAT endpoint outside declared vertex range");if(!directed && u>v)std::swap(u,v);if(policy=="simple" && (u==v || !seen.emplace(u,v).second))continue;edges.push_back(json::object{{"id",edges.size()},{"source",u},{"target",v}});}
    json::object generated{{"graph",{{"id","cugraph-rmat"},{"directed",directed},{"allows_self_loops",policy=="preserve"},{"allows_parallel_edges",policy=="preserve"}}},{"vertices",vertices},{"edges",edges}};
    return result_value({{"graph",generated},{"original_edge_draws",count},{"output_edge_count",edges.size()}},{{"graph",result_port("graph",generated)}},"approximate");
  }
  const auto n=graph.vertex_count();require(n>=2 && n<=2048 && graph.edge_count()<=65536,"cuGraph follow-up profiles require2..2048vertices and at most65536input edges");
  const bool weighted=choice(args,"weight_mode","unweighted",{"unweighted","edge_weight"})=="edge_weight";
  auto input=weighted_graph(graph,weighted,true,weighted?"sum":"collapse","outgoing",work);
  if(problem=="negative-edge-sampling") {
    fields(args,{"count","seed","distribution"},{"count"});require(graph.directed(),"This cuGraph negative-sampling profile requires directed input");
    require(choice(args,"distribution","uniform",{"uniform","upstream"})=="upstream","cuGraph requires explicit distribution=upstream; no uniformity guarantee");
    const auto count=natural(args,"count",0),seed=natural(args,"seed",0);std::size_t edge_count=0;for(const auto& row:input.rows)edge_count+=row.size();
    require(count>0 && count<=n*(n-1)-edge_count,"cuGraph requires a positive count within the available nonloop nonedges");work.output(count);work.tick_product({n,n});
    // Encode the no-self-pair constraint as forbidden diagonal edges in the sampler's adjacency mask.
    for(VertexIndex v=0;v<n;++v)input.rows[v].push_back({v,1});
    Instance instance(input,ordinal,work);Error error;cugraph_rng_state_t* raw_rng=nullptr;error.check(cugraph_rng_state_create(instance.handle.get(),seed,&raw_rng,&error.value));Owned<cugraph_rng_state_t,cugraph_rng_state_free> rng(raw_rng,cugraph_rng_state_free);
    cugraph_coo_t* raw=nullptr;auto status=cugraph_negative_sampling(instance.handle.get(),rng.get(),instance.graph.get(),nullptr,nullptr,nullptr,count,TRUE,TRUE,TRUE,TRUE,&raw,&error.value);
    Owned<cugraph_coo_t,cugraph_coo_free> coo(raw,cugraph_coo_free);error.check(status);
    auto src=copy<std::int32_t>(instance.handle.get(),cugraph_coo_get_sources(coo.get())),dst=copy<std::int32_t>(instance.handle.get(),cugraph_coo_get_destinations(coo.get()));
    require(src.size()==count && dst.size()==count,"cuGraph negative sampler returned wrong cardinality");std::set<std::pair<std::int32_t,std::int32_t>> seen;json::array pairs;
    for(std::size_t i=0;i<count;++i){auto u=src[i],v=dst[i];require(u>=0 && v>=0 && u<n && v<n && u!=v && seen.emplace(u,v).second,"Invalid negative pair");for(const auto& e:input.rows[u])require(e.target!=v,"Negative sampler returned an existing or forbidden edge");pairs.push_back(json::object{{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))}});}
    return result_value({{"pairs",pairs},{"count",count}},{{"pairs",result_port("table",pairs)},{"count",result_port("scalar",count)}},"approximate");
  }
  require(!edgeless(input),"This cuGraph profile requires at least one normalized edge");
  if (problem == "community-quality-metrics" && backend == "libcugraph-cut-statistics")
    return cugraph_partition_statistics(graph, args, input, weighted, ordinal, work);
  Instance instance(input,ordinal,work);Error error;
  if(problem=="edge-betweenness-centrality") {
    fields(args,{"normalized","weight_mode"});require(!weighted,"Pinned cuGraph edge betweenness supports unweighted paths only");work.tick_product({n,n+graph.edge_count()});
    cugraph_edge_centrality_result_t* raw=nullptr;auto status=cugraph_edge_betweenness_centrality(instance.handle.get(),instance.graph.get(),nullptr,boolean(args,"normalized",true)?TRUE:FALSE,TRUE,&raw,&error.value);
    Owned<cugraph_edge_centrality_result_t,cugraph_edge_centrality_result_free> result(raw,cugraph_edge_centrality_result_free);error.check(status);
    auto src=copy<std::int32_t>(instance.handle.get(),cugraph_edge_centrality_result_get_src_vertices(result.get())),dst=copy<std::int32_t>(instance.handle.get(),cugraph_edge_centrality_result_get_dst_vertices(result.get()));
    auto values=copy<double>(instance.handle.get(),cugraph_edge_centrality_result_get_values(result.get()));require(src.size()==dst.size() && src.size()==values.size(),"Incomplete edge centralities");json::array rows;std::set<std::pair<int,int>> seen;
    std::map<std::pair<int,int>,double> scores;
    for(std::size_t i=0;i<src.size();++i){auto u=src[i],v=dst[i];require(u>=0 && v>=0 && u<n && v<n && std::isfinite(values[i]),"Invalid edge centrality");require(seen.emplace(u,v).second,"Repeated edge centrality");if(!graph.directed() && u>v)std::swap(u,v);scores[{u,v}]+=values[i];}
    // Upstream emits one score for each oriented arc; merge reciprocal arcs
    // into the canonical undirected edge, preserving the sum of arc contributions.
    for(const auto& [ends,score]:scores)rows.push_back(json::object{{"source",id_json(graph.external_id(ends.first))},{"target",id_json(graph.external_id(ends.second))},{"score",score}});
    work.output(rows.size());return result_value({{"scores",rows}},{{"scores",result_port("edge_scores",rows)}});
  }
  if(problem=="force-directed-layout") {
    fields(args,{"dimensions","force_model","weight_mode","iterations","random_seed","initial_positions","optimal_distance","force_tolerance","solution_quality"});
    require(choice(args,"force_model","fruchterman_reingold",{"fruchterman_reingold","kamada_kawai","forceatlas2"})=="forceatlas2" && natural(args,"dimensions",2)==2,"cuGraph requires explicit force_model=forceatlas2 and dimensions=2");
    require(choice(args,"solution_quality","approximate",{"approximate","converged"})=="approximate","cuGraph ForceAtlas2 does not expose a convergence certificate");
    require((!args.contains("optimal_distance") || args.at("optimal_distance").is_null()) && (!args.contains("force_tolerance") || number(args.at("force_tolerance"),"force_tolerance")==1e-6),"ForceAtlas2 has no optimal_distance or residual tolerance control");
    require(!args.contains("initial_positions") || args.at("initial_positions").is_null(),"This ForceAtlas2 profile uses original seeded initialization");
    const auto iterations=natural(args,"iterations",50,1),seed=natural(args,"random_seed",0);require(iterations<=1000 && !graph.directed(),"ForceAtlas2 requires undirected input and1..1000iterations");work.tick_product({n,n,iterations});
    cugraph_rng_state_t* raw_rng=nullptr;error.check(cugraph_rng_state_create(instance.handle.get(),seed,&raw_rng,&error.value));Owned<cugraph_rng_state_t,cugraph_rng_state_free> rng(raw_rng,cugraph_rng_state_free);
    cugraph_layout_result_t* raw=nullptr;auto status=cugraph_force_atlas2(instance.handle.get(),rng.get(),instance.graph.get(),iterations,nullptr,nullptr,nullptr,FALSE,FALSE,FALSE,nullptr,nullptr,100.,1.,1.,FALSE,.5,2.,FALSE,1.,nullptr,nullptr,nullptr,nullptr,FALSE,TRUE,&raw,&error.value);
    Owned<cugraph_layout_result_t,cugraph_layout_result_free> result(raw,cugraph_layout_result_free);error.check(status);
    auto ids=copy<std::int32_t>(instance.handle.get(),cugraph_layout_result_get_vertices(result.get()));auto x=mapped(ids,copy<float>(instance.handle.get(),cugraph_layout_result_get_x_axis(result.get())),n),y=mapped(ids,copy<float>(instance.handle.get(),cugraph_layout_result_get_y_axis(result.get())),n);json::array rows;
    for(VertexIndex v=0;v<n;++v){require(std::isfinite(x[v]) && std::isfinite(y[v]),"Nonfinite ForceAtlas2 position");rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"coordinates",json::array{x[v],y[v]}}});}
    work.output(n*2);auto out=result_value({{"vertex_positions",rows},{"dimensions",2},{"iterations_run",iterations},{"converged",nullptr},{"final_energy",nullptr},{"max_force_norm",nullptr}},{{"positions",result_port("vertex_positions",rows)}},"approximate");
    out["diagnostics"]=json::object{{"solver","original cuGraph ForceAtlas2"},{"position_precision","float32"},{"barnes_hut",false},{"scaling_ratio",2.},{"gravity",1.},{"edge_weight_influence",1.},{"jitter_tolerance",1.},{"optimality_claimed",false}};return out;
  }
  require(!graph.directed(),"cuGraph clustering profiles require undirected input");
  require(!args.contains("resolution") || number(args.at("resolution"),"resolution")==1.,"Legacy cuGraph clustering metrics require resolution=1");
  std::vector<std::int32_t> labels(n,-1);std::size_t clusters=0;std::string metric;
  if(problem=="community-quality-metrics") {
    fields(args,{"mode","partition","vertices","resolution","weight_mode"});metric=choice(args,"mode","partition",{"partition","cut","modularity","edge_cut","ratio_cut"});require(metric!="partition" && metric!="cut","cuGraph requires explicit modularity, edge_cut or ratio_cut mode");
    require(!args.contains("vertices") || args.at("vertices").as_array().empty(),"Partition metric modes do not accept a vertex subset");require(args.contains("partition"),"Partition is required");
    for(const auto& group:args.at("partition").as_array()){require(!group.as_array().empty(),"Partition groups cannot be empty");for(auto v:vertices(graph,group,"partition")){require(labels[v]==-1,"Partition repeats a vertex");labels[v]=clusters;}++clusters;}
    require(clusters>0 && std::all_of(labels.begin(),labels.end(),[](int c){return c>=0;}),"Partition must cover all vertices");
  } else {
    fields(args,{"quality_function","resolution","weight_mode","solution_quality","seed","method","label_propagation_iterations","num_communities"});
    require(args.contains("method") && args.at("method")=="spectral" && (!args.contains("solution_quality") || args.at("solution_quality")=="heuristic"),"cuGraph spectral clustering requires explicit method=spectral and heuristic quality");
    const bool balanced=backend=="libcugraph-spectral-balanced-cut";const auto objective=choice(args,"quality_function","modularity",{"modularity","constant_potts_model","balanced_cut"});require(objective==(balanced?"balanced_cut":"modularity"),"Spectral objective must match the selected cuGraph backend");
    require(!args.contains("label_propagation_iterations") || uint(args.at("label_propagation_iterations"),"label iterations")==1000,"Unrelated label-propagation controls must retain defaults");
    require(args.contains("num_communities") && !args.at("num_communities").is_null(),"Spectral clustering requires num_communities");clusters=uint(args.at("num_communities"),"num_communities");require(clusters>=2 && clusters<n && clusters<=32,"Spectral clustering requires2<=num_communities<min(n,33)");
    for(const auto& row:input.rows){double strength=0;for(auto e:row)strength+=e.weight;require(strength>0,"Spectral clustering requires positive strength at every vertex");}work.tick_product({n,n,1000});
    cugraph_rng_state_t* raw_rng=nullptr;error.check(cugraph_rng_state_create(instance.handle.get(),natural(args,"seed",0),&raw_rng,&error.value));Owned<cugraph_rng_state_t,cugraph_rng_state_free> rng(raw_rng,cugraph_rng_state_free);cugraph_clustering_result_t* raw=nullptr;
    auto status=balanced?cugraph_balanced_cut_clustering(instance.handle.get(),rng.get(),instance.graph.get(),clusters,clusters,1e-6,1000,1e-6,1000,TRUE,&raw,&error.value):cugraph_spectral_modularity_maximization(instance.handle.get(),rng.get(),instance.graph.get(),clusters,clusters,1e-6,1000,1e-6,1000,TRUE,&raw,&error.value);
    Owned<cugraph_clustering_result_t,cugraph_clustering_result_free> result(raw,cugraph_clustering_result_free);error.check(status);
    labels=mapped(copy<std::int32_t>(instance.handle.get(),cugraph_clustering_result_get_vertices(result.get())),copy<std::int32_t>(instance.handle.get(),cugraph_clustering_result_get_clusters(result.get())),n);metric=balanced?"ratio_cut":"modularity";
  }
  for(auto c:labels)require(c>=0 && c<clusters,"Invalid cuGraph cluster label");Array cluster_array(instance.handle.get(),labels);double score=0;
  auto status=metric=="modularity"?cugraph_analyze_clustering_modularity(instance.handle.get(),instance.graph.get(),clusters,instance.vertices->view.get(),cluster_array.view.get(),&score,&error.value):metric=="edge_cut"?cugraph_analyze_clustering_edge_cut(instance.handle.get(),instance.graph.get(),clusters,instance.vertices->view.get(),cluster_array.view.get(),&score,&error.value):cugraph_analyze_clustering_ratio_cut(instance.handle.get(),instance.graph.get(),clusters,instance.vertices->view.get(),cluster_array.view.get(),&score,&error.value);
  error.check(status);require(std::isfinite(score),"Nonfinite cuGraph partition score");
  if(problem=="community-quality-metrics"){json::array rows{json::object{{"metric",metric},{"value",score}}};return result_value({{"metrics",rows}},{{"metrics",result_port("table",rows)}});}
  std::map<int,json::array> members;json::array partition,groups;
  for(VertexIndex v=0;v<n;++v){const auto id=id_json(graph.external_id(v));members[labels[v]].push_back(id);partition.push_back(json::object{{"vertex",id},{"community",labels[v]}});}
  require(members.size()==clusters,"cuGraph spectral clustering returned fewer nonempty groups than requested");for(const auto& [c,vs]:members)groups.push_back(json::object{{"community",c},{"vertices",vs}});
  work.output(n);return result_value({{"partition",partition},{"groups",groups},{"quality_score",score},{"quality_function",metric},{"optimal",false}},{{"partition",result_port("vertex_partition",partition)},{"groups",result_port("vertex_groups",groups)}},"approximate");
}

}  // namespace graphmine::runtime

namespace graphmine::runtime {
json::object cugraph_temporal_sampling(const Graph& input,const json::object& args,int ordinal,Work& work) {
  fields(args,{"seeds","fanouts","replacement","sampling_model","edge_type_fanouts","time_cutoff","random_seed"},{"seeds","fanouts"});
  const auto unsupported=[](bool yes,const char* message){if(yes)throw Failure("unsupported_input",message);};
  unsupported(!input.directed() || input.vertex_count()<1 || input.vertex_count()>2048 || input.edge_count()<1 || input.edge_count()>65536,
    "cuGraph temporal sampling requires directed input with 1..2048 vertices and 1..65536 edge instances");
  require(args.at("seeds").is_array() && args.at("fanouts").is_array(),"seeds and fanouts must be arrays");
  unsupported(args.at("seeds").as_array().size()!=1 || args.at("fanouts").as_array().size()!=1,
    "cuGraph temporal sampling currently supports one seed and one hop");
  unsupported((args.contains("sampling_model") && args.at("sampling_model")!="uniform") ||
    (args.contains("edge_type_fanouts") && !args.at("edge_type_fanouts").is_null()),"cuGraph temporal sampling supports uniform untyped fanouts only");
  unsupported(!args.contains("time_cutoff") || args.at("time_cutoff").is_null(),"cuGraph temporal sampling requires an explicit time_cutoff");
  const auto exact_int32=[&](const Exact& value){
    unsupported(denominator(value)!=1 || value<INT32_MIN || value>INT32_MAX,
      "cuGraph temporal timestamps and cutoff must be exact int32 seconds");
    return value.convert_to<std::int32_t>();
  };
  const auto cutoff=exact_int32(exact_number(args.at("time_cutoff"),"time_cutoff"));
  const auto seed_vertex=input.dense_index(external_id(args.at("seeds").as_array().front()));
  const auto& requested=args.at("fanouts").as_array().front();
  require(requested.is_int64() || (requested.is_uint64() && requested.as_uint64()<=INT64_MAX),"fanout must be a signed integer");
  const auto count=requested.to_number<std::int64_t>();
  require(count>=-1,"fanout must be -1 or nonnegative");
  unsupported(count>65536,"cuGraph temporal fanout must be at most 65536");
  const bool replacement=boolean(args,"replacement",false);
  unsupported(replacement,"The pinned cuGraph temporal sampler requires disjoint sampling and rejects replacement=true");
  const auto random_seed=NativeRandom::resolve(args);
  std::vector<std::int32_t> vertices(input.vertex_count()),src,dst,edge_ids,times;
  std::iota(vertices.begin(),vertices.end(),0);
  std::size_t eligible=0;std::set<std::pair<std::int32_t,std::int32_t>> original_pairs;
  for(std::size_t i=0;i<input.edge_count();++i) {
    work.tick(); const auto& e=input.canonical().edges[i];
    src.push_back(input.dense_index(e.source)); dst.push_back(input.dense_index(e.target));
    unsupported(src.back()==dst.back() || !original_pairs.emplace(src.back(),dst.back()).second,
      "The pinned disjoint temporal sampler requires loop-free, parallel-free input for this edge-instance contract");
    edge_ids.push_back(i);times.push_back(exact_int32(timestamp_seconds(e.timestamp,work)));
    if(src.back()==static_cast<std::int32_t>(seed_vertex) && times.back()<=cutoff)++eligible;
  }
  const std::size_t expected=count==-1 ? eligible : !eligible ? 0 : replacement ? count : std::min<std::size_t>(count,eligible);
  work.output(expected+input.vertex_count());work.tick_product({input.vertex_count()+input.edge_count(),2});
  DeviceScope device(ordinal);
  Owned<cugraph_resource_handle_t,cugraph_free_resource_handle> handle(cugraph_create_resource_handle(nullptr),cugraph_free_resource_handle);
  if(!handle)throw Failure("resource_limit","cuGraph resource allocation failed");
  Array v(handle.get(),vertices),s(handle.get(),src),d(handle.get(),dst),ei(handle.get(),edge_ids),t(handle.get(),times),
    seeds(handle.get(),std::vector<std::int32_t>{static_cast<std::int32_t>(seed_vertex)}),
    upper(handle.get(),std::vector<std::int32_t>{cutoff});
  cugraph_graph_properties_t properties{FALSE,FALSE};cugraph_graph_t* raw_graph=nullptr;Error error;
  auto status=cugraph_graph_create_with_times_sg(handle.get(),&properties,v.view.get(),s.view.get(),d.view.get(),
    nullptr,ei.view.get(),nullptr,t.view.get(),nullptr,FALSE,TRUE,FALSE,FALSE,FALSE,TRUE,&raw_graph,&error.value);
  Owned<cugraph_graph_t,cugraph_graph_free> graph(raw_graph,cugraph_graph_free);error.check(status);
  cugraph_rng_state_t* raw_rng=nullptr;status=cugraph_rng_state_create(handle.get(),random_seed,&raw_rng,&error.value);
  Owned<cugraph_rng_state_t,cugraph_rng_state_free> rng(raw_rng,cugraph_rng_state_free);error.check(status);
  cugraph_sampling_options_t* raw_options=nullptr;status=cugraph_sampling_options_create(&raw_options,&error.value);
  Owned<cugraph_sampling_options_t,cugraph_sampling_options_free> options(raw_options,cugraph_sampling_options_free);error.check(status);
  cugraph_sampling_set_with_replacement(options.get(),replacement?TRUE:FALSE);
  cugraph_sampling_set_compression_type(options.get(),COO);
  cugraph_sampling_set_renumber_results(options.get(),FALSE);
  cugraph_sampling_set_return_hops(options.get(),TRUE);
  cugraph_sampling_set_dedupe_sources(options.get(),TRUE);
  cugraph_sampling_set_temporal_sampling_comparison(options.get(),MONOTONICALLY_DECREASING);
  cugraph_sampling_set_fixed_window(options.get(),TRUE);
  cugraph_sampling_set_disjoint_sampling(options.get(),TRUE);
  cugraph_sampling_set_neighbor_selection(options.get(),CUGRAPH_NEIGHBOR_SELECTION_RANDOM);
  auto fanout=static_cast<std::int32_t>(count);
  Owned<cugraph_type_erased_host_array_view_t,cugraph_type_erased_host_array_view_free> fanouts(
    cugraph_type_erased_host_array_view_create(&fanout,1,INT32),cugraph_type_erased_host_array_view_free);
  if(!fanouts)throw Failure("resource_limit","cuGraph host fanout view allocation failed");
  cugraph_sample_result_t* raw_result=nullptr;
  // The public API receives natural lower/upper bounds. Its original decreasing
  // sampler begins at the inclusive upper bound; the omitted lower side is unbounded.
  status=cugraph_neighbor_sample(handle.get(),rng.get(),graph.get(),nullptr,seeds.view.get(),nullptr,upper.view.get(),
    nullptr,nullptr,fanouts.get(),1,options.get(),TRUE,&raw_result,&error.value);
  Owned<cugraph_sample_result_t,cugraph_sample_result_free> result(raw_result,cugraph_sample_result_free);error.check(status);
  auto selected=copy<std::int32_t>(handle.get(),cugraph_sample_result_get_edge_id(result.get()));
  if(selected.size()!=expected)throw Failure("correctness_mismatch","cuGraph temporal sampler returned an incorrect sample count");
  std::sort(selected.begin(),selected.end());
  if((!replacement || count==-1) && std::adjacent_find(selected.begin(),selected.end())!=selected.end())
    throw Failure("correctness_mismatch","cuGraph temporal sampler repeated an edge without replacement");
  json::array rows,chosen_vertices;std::vector<bool> seen(input.vertex_count());seen[seed_vertex]=true;
  for(const auto i:selected) {
    work.tick();if(i<0 || static_cast<std::size_t>(i)>=edge_ids.size() || src[i]!=static_cast<std::int32_t>(seed_vertex) || times[i]>cutoff)
      throw Failure("correctness_mismatch","cuGraph temporal sampler returned an ineligible edge");
    const auto& e=input.canonical().edges[i];seen[dst[i]]=true;
    rows.push_back(json::object{{"edge_id",id_json(e.id)},{"source",id_json(e.source)},{"target",id_json(e.target)},
      {"hop",1},{"batch",0},{"seed",id_json(input.external_id(seed_vertex))}});
  }
  for(VertexIndex i=0;i<seen.size();++i)if(seen[i])chosen_vertices.push_back(id_json(input.external_id(i)));
  auto vp=result_port("vertex_set",chosen_vertices);vp["scope"]="requested_random_sample";
  return {{"parameters",{{"seeds",args.at("seeds")},{"fanouts",args.at("fanouts")},{"replacement",replacement},
    {"sampling_model","uniform"},{"edge_type_fanouts",nullptr},{"time_cutoff",cutoff},{"random_seed",random_seed}}},
    {"result",{{"sampled_edges",rows},{"sampled_vertices",chosen_vertices}}},
    {"ports",{{"edges",result_port("edge_sample",rows)},{"vertices",vp}}},{"complete",true},{"quality","stochastic"},
    {"diagnostics",{{"entrypoint","cugraph_neighbor_sample"},{"comparison","MONOTONICALLY_DECREASING"},
      {"fixed_window",true},{"original_edge_instances_preserved",true},{"random_seed",random_seed}}}};
}
} // namespace graphmine::runtime
