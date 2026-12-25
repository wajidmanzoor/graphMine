#include <cuda_runtime_api.h>

#include <algorithm>
#include <cugraph/algorithms.hpp>
#include <cugraph/graph_generators.hpp>
#include <cugraph/graph_functions.hpp>
#include <numeric>
#include <map>
#include <raft/core/handle.hpp>
#include <raft/random/rng_state.hpp>
#include <rmm/device_uvector.hpp>

#include "internal.hpp"
#include "cugraph_cpp_extension.hpp"

#ifdef GRAPHMINE_WITH_CUGRAPH_CYCLES
// Public declaration from the 26.12 snapshot. Keep 26.10 ABI headers for the
// matching installed graph_view_t, RMM, and RAFT definitions.
namespace cugraph {
template <typename vertex_t, typename edge_t, bool multi_gpu>
std::tuple<rmm::device_uvector<vertex_t>, rmm::device_uvector<size_t>> simple_cycles(
  raft::handle_t const& handle,
  graph_view_t<vertex_t, edge_t, false, multi_gpu> const& graph_view,
  std::optional<raft::device_span<vertex_t const>> seed_vertices,
  vertex_t length_bound,
  bool do_expensive_check);
}  // namespace cugraph
#endif

namespace graphmine::runtime {
namespace {
void cuda_check(cudaError_t code) {
  if (code != cudaSuccess)
    throw Failure(code == cudaErrorMemoryAllocation ? "resource_limit" : "backend_failure",
                  cudaGetErrorString(code));
}
template<class Value>
rmm::device_uvector<Value> device_copy(const std::vector<Value>& values,
                                       rmm::cuda_stream_view stream) {
  rmm::device_uvector<Value> output(values.size(), stream);
  if (!values.empty())
    cuda_check(cudaMemcpyAsync(output.data(), values.data(), values.size() * sizeof(Value),
                               cudaMemcpyHostToDevice, stream.value()));
  return output;
}
template<class Value>
std::vector<Value> host_copy(const rmm::device_uvector<Value>& values,
                             rmm::cuda_stream_view stream) {
  std::vector<Value> output(values.size());
  if (!values.is_empty())
    cuda_check(cudaMemcpyAsync(output.data(), values.data(), values.size() * sizeof(Value),
                               cudaMemcpyDeviceToHost, stream.value()));
  stream.synchronize();
  return output;
}
std::vector<VertexIndex> solve(const MiningGraph& input, std::uint64_t seed, int ordinal,
                               Work& work, bool coloring) {
  if (input.empty()) return {};
  if (input.size() >= INT32_MAX)
    throw Failure("unsupported_input",
                  "This cuGraph profile requires fewer than INT32_MAX vertices");
  std::vector<std::int32_t> ids(input.size()), src, dst;
  std::iota(ids.begin(), ids.end(), 0);
  for (VertexIndex u = 0; u < input.size(); ++u)
    for (const auto v : input[u]) {
      work.tick();
      src.push_back(u);
      dst.push_back(v);
    }
  if (src.empty()) {
    if (coloring) return std::vector<VertexIndex>(input.size(), 0);
    return std::vector<VertexIndex>(ids.begin(), ids.end());
  }
  if (src.size() >= INT32_MAX)
    throw Failure("unsupported_input", "This cuGraph profile requires fewer than INT32_MAX arcs");
  // Iterative calls cannot consult Work while executing. Charge a conservative
  // n*(n+m) scan bound before entering CUDA, then validate every returned value.
  const auto cost = input.size() + src.size();
  work.tick_product({cost, input.size()});
  DeviceScope device(ordinal);
  raft::handle_t handle;
  const auto stream = handle.get_stream();
  auto vertices = std::make_optional(device_copy(ids, stream));
  auto sources = device_copy(src, stream), targets = device_copy(dst, stream);
  auto [graph, properties, mapping] =
      cugraph::create_graph_from_edgelist<std::int32_t, std::int32_t, false, false>(
          handle, std::move(vertices), std::move(sources), std::move(targets), {},
          cugraph::graph_properties_t{true, false}, true, std::nullopt, std::nullopt, true);
  raft::random::RngState rng(seed);
  auto values = coloring ? cugraph::vertex_coloring(handle, graph.view(), rng)
                         : cugraph::maximal_independent_set(handle, graph.view(), rng);
  const auto raw = host_copy(values, stream);
  const auto map = host_copy(*mapping, stream);
  work.tick(0);
  if (map.size() != input.size())
    throw Failure("correctness_mismatch", "cuGraph renumbering omits vertices");
  std::vector<bool> seen(input.size(), false);
  for (const auto v : map) {
    if (v < 0 || static_cast<std::size_t>(v) >= input.size() || seen[v])
      throw Failure("correctness_mismatch", "Invalid cuGraph renumbering");
    seen[v] = true;
  }
  std::vector<VertexIndex> output;
  if (coloring) {
    if (raw.size() != input.size())
      throw Failure("correctness_mismatch", "cuGraph coloring omits vertices");
    output.resize(input.size());
    for (std::size_t i = 0; i < raw.size(); ++i) {
      if (raw[i] < 0 || static_cast<std::size_t>(raw[i]) >= input.size())
        throw Failure("correctness_mismatch", "Invalid cuGraph color");
      output[map[i]] = raw[i];
    }
  } else
    for (const auto v : raw) {
      if (v < 0 || static_cast<std::size_t>(v) >= map.size())
        throw Failure("correctness_mismatch", "Invalid cuGraph independent vertex");
      output.push_back(map[v]);
    }
  return output;
}
}  // namespace
bool cugraph_cpp_compiled() noexcept { return true; }
std::pair<std::vector<std::int32_t>, std::vector<std::int32_t>> cugraph_gnp(
    std::int32_t n, float probability, std::uint64_t seed, int ordinal, Work& work) {
  work.tick_product({static_cast<std::size_t>(n), static_cast<std::size_t>(n)});
  DeviceScope device(ordinal);
  raft::handle_t handle;
  auto [sources, targets] = cugraph::generate_erdos_renyi_graph_edgelist_gnp<std::int32_t>(
      handle, n, probability, 0, seed);
  if (sources.size() != targets.size() || sources.size() > static_cast<std::size_t>(n) * n)
    throw Failure("correctness_mismatch", "Invalid cuGraph G(n,p) edge count");
  return {host_copy(sources, handle.get_stream()), host_copy(targets, handle.get_stream())};
}

std::vector<VertexIndex> cugraph_maximal_independent(const MiningGraph& input, std::uint64_t seed,
                                                     int device, Work& work) {
  return solve(input, seed, device, work, false);
}
std::vector<std::uint32_t> cugraph_vertex_coloring(const MiningGraph& input, std::uint64_t seed,
                                                   int device, Work& work) {
  auto values = solve(input, seed, device, work, true);
  return {values.begin(), values.end()};
}
}  // namespace graphmine::runtime

namespace graphmine::runtime {
namespace {
template<class Run>
auto prepared_cpp_graph(const MiningGraph& input,bool symmetric,int ordinal,Work& work,Run run) {
  if(input.empty() || input.size()>2048)throw Failure("unsupported_input","cuGraph C++ profile requires 1..2048 vertices");
  std::vector<std::int32_t> ids(input.size()),src,dst;std::iota(ids.begin(),ids.end(),0);
  for(VertexIndex u=0;u<input.size();++u)for(const auto v:input[u]){work.tick();src.push_back(u);dst.push_back(v);}
  if(src.empty() || src.size()>131072)throw Failure("unsupported_input","cuGraph C++ profile requires 1..131072 normalized arcs");
  DeviceScope device(ordinal);raft::handle_t handle;const auto stream=handle.get_stream();
  auto vertices=std::make_optional(device_copy(ids,stream));auto sources=device_copy(src,stream),targets=device_copy(dst,stream);
  auto [graph,properties,mapping]=cugraph::create_graph_from_edgelist<std::int32_t,std::int32_t,false,false>(
    handle,std::move(vertices),std::move(sources),std::move(targets),{},
    cugraph::graph_properties_t{symmetric,false},false,std::nullopt,std::nullopt,true);
  return run(handle,graph.view());
}
}
std::vector<VertexIndex> cugraph_one_hop(const MiningGraph& input,bool symmetric,VertexIndex source,int ordinal,Work& work) {
  return prepared_cpp_graph(input,symmetric,ordinal,work,[&](auto& handle,const auto& view){
    auto sources=device_copy(std::vector<std::int32_t>{static_cast<std::int32_t>(source)},handle.get_stream());
    auto [offsets,vertices]=cugraph::k_hop_nbrs(handle,view,raft::device_span<const std::int32_t>{sources.data(),sources.size()},1,true);
    auto values=host_copy(vertices,handle.get_stream());std::vector<VertexIndex> out;
    for(auto v:values){if(v<0 || static_cast<std::size_t>(v)>=input.size())throw Failure("correctness_mismatch","Invalid cuGraph neighbor");out.push_back(v);}
    std::sort(out.begin(),out.end());out.erase(std::unique(out.begin(),out.end()),out.end());return out;
  });
}
std::vector<std::tuple<VertexIndex,VertexIndex,std::uint32_t>> cugraph_edge_triangles(const MiningGraph& input,int ordinal,Work& work) {
  work.tick_product({input.size(),input.size()});
  return prepared_cpp_graph(input,true,ordinal,work,[&](auto& handle,const auto& view){
    auto counts=cugraph::edge_triangle_count(handle,view,true);
    // Carry the unchanged integer edge property through the decompressor's
    // integer edge-ID slot; this converts storage order without recounting triangles.
    auto [src,dst,weights,values,types]=cugraph::decompress_to_edgelist<std::int32_t,std::int32_t,double,std::int32_t,false,false>(
      handle,view,std::nullopt,std::make_optional(counts.view()),std::nullopt,std::nullopt,std::nullopt,true);
    const auto s=host_copy(src,handle.get_stream()),d=host_copy(dst,handle.get_stream()),c=host_copy(*values,handle.get_stream());
    std::map<std::pair<VertexIndex,VertexIndex>,std::uint32_t> unique;
    for(std::size_t i=0;i<s.size();++i){
      if(s[i]<0 || d[i]<0 || s[i]==d[i] || static_cast<std::size_t>(std::max(s[i],d[i]))>=input.size() || c[i]<0 || c[i]%3!=0 || static_cast<std::size_t>(c[i]/3)>input.size()-2)
        throw Failure("correctness_mismatch","Invalid cuGraph edge triangle count");
      // Pinned upstream increments all three triangle edges for each edge traversal;
      // its own reference test explicitly multiplies conventional support by3.
      const auto support=static_cast<std::uint32_t>(c[i]/3);
      const auto key=std::minmax(s[i],d[i]);auto [it,inserted]=unique.emplace(key,support);
      if(!inserted && it->second!=support)throw Failure("correctness_mismatch","Asymmetric cuGraph triangle support");
    }
    std::vector<std::tuple<VertexIndex,VertexIndex,std::uint32_t>> out;
    for(const auto& [key,value]:unique)out.emplace_back(key.first,key.second,value);return out;
  });
}
std::vector<std::int32_t> cugraph_dense_assignment(const std::vector<std::int32_t>& costs,std::size_t n,int ordinal,Work& work) {
  require(n>0 && n<=64 && costs.size()==n*n,"Invalid bounded cuGraph assignment matrix");work.tick_product({n,n,n});
  DeviceScope device(ordinal);raft::handle_t handle;const auto stream=handle.get_stream();auto matrix=device_copy(costs,stream);
  rmm::device_uvector<std::int32_t> assignments(n,stream);
  const auto objective=cugraph::dense::hungarian<std::int32_t,std::int32_t>(handle,matrix.data(),n,n,assignments.data(),0);
  const auto result=host_copy(assignments,stream);std::vector<bool> seen(n);std::int64_t total=0;
  for(std::size_t row=0;row<n;++row){const auto col=result[row];if(col<0 || static_cast<std::size_t>(col)>=n || seen[col])throw Failure("correctness_mismatch","Invalid cuGraph assignment");seen[col]=true;total+=costs[row*n+col];}
  if(total!=objective)throw Failure("correctness_mismatch","cuGraph assignment objective disagrees with returned pairs");return result;
}
}

namespace graphmine::runtime {
namespace {
template<class Run>
auto with_edges(std::size_t n, std::vector<std::int32_t> from, std::vector<std::int32_t> to,
                const std::vector<double>& weights, bool symmetric, bool multigraph,
                int ordinal, Run run) {
  DeviceScope device(ordinal);
  raft::handle_t handle;
  const auto stream = handle.get_stream();
  std::vector<std::int32_t> ids(n);
  std::iota(ids.begin(), ids.end(), 0);
  auto vertices = std::make_optional(device_copy(ids, stream));
  auto sources = device_copy(from, stream), targets = device_copy(to, stream);
  std::vector<cugraph::arithmetic_device_uvector_t> props;
  if (!weights.empty()) props.emplace_back(device_copy(weights, stream));
  auto [graph, properties, mapping] =
      cugraph::create_graph_from_edgelist<std::int32_t, std::int32_t, false, false>(
          handle, std::move(vertices), std::move(sources), std::move(targets), std::move(props),
          cugraph::graph_properties_t{symmetric, multigraph}, false, std::nullopt, std::nullopt, true);
  if (graph.view().number_of_vertices() != static_cast<std::int32_t>(n) || mapping)
    throw Failure("correctness_mismatch", "cuGraph changed the dense vertex map");
  return run(handle, graph.view(), properties);
}

template<class Run>
auto with_weights(std::size_t n, const std::vector<CuWeightedArc>& edges, bool matching,
                  int ordinal, Work& work, Run run) {
  if (!n || n > 65536 || edges.empty() || edges.size() > 131072)
    throw Failure("unsupported_input", "cuGraph needs 1..65536 vertices and 1..131072 normalized arcs");
  std::vector<std::int32_t> from, to;
  std::vector<double> weights;
  for (const auto& e : edges) {
    work.tick();
    from.push_back(e.from);
    to.push_back(e.to);
    weights.push_back(e.weight);
  }
  return with_edges(n, std::move(from), std::move(to), weights, matching, !matching, ordinal,
                    [&](auto& handle, const auto& view, const auto& props) {
      const auto& w = std::get<cugraph::edge_property_t<std::int32_t, double>>(props.at(0));
      return run(handle, view, w.view());
    });
}
}  // namespace

std::vector<double> cugraph_weight_sums(const WeightedGraph& input, int ordinal, Work& work) {
  std::vector<std::int32_t> src, dst;
  std::vector<double> values;
  for (VertexIndex u = 0; u < input.rows.size(); ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      src.push_back(u);
      dst.push_back(arc.target);
      values.push_back(arc.weight);
    }
  return with_edges(input.rows.size(), std::move(src), std::move(dst), values, true, false, ordinal,
                    [](auto& handle, const auto& view, const auto& props) {
    const auto& w = std::get<cugraph::edge_property_t<std::int32_t, double>>(props.at(0));
    return host_copy(cugraph::compute_out_weight_sums(handle, view, w.view()), handle.get_stream());
  });
}

std::vector<std::int32_t> cugraph_dag_levels(const MiningGraph& input, int ordinal, Work& work) {
  if (input.empty() || input.size() > 65536)
    throw Failure("unsupported_input", "cuGraph DAG levels require 1..65536 vertices");
  std::vector<std::int32_t> from, to;
  for (VertexIndex u = 0; u < input.size(); ++u) for (auto v : input[u]) {
    work.tick();
    from.push_back(u);
    to.push_back(v);
  }
  if (from.size() > 131072)
    throw Failure("unsupported_input", "cuGraph DAG levels support at most 131072 simple arcs");
  return with_edges(input.size(), std::move(from), std::move(to), {}, false, false, ordinal,
                    [](auto& handle, const auto& view, const auto&) {
    try {
      // The solver itself checks the total processed frontier size, even
      // without the optional additional SCC pass.
      auto levels = cugraph::topological_sort(handle, view, false);
      return host_copy(levels, handle.get_stream());
    } catch (const std::exception& error) {
      if (std::string(error.what()).find("graph may contain cycles") != std::string::npos)
        throw Failure("invalid_input", "The graph has a directed cycle. No topological ordering exists.");
      throw;
    }
  });
}

std::vector<Search> cugraph_multi_bfs(const MiningGraph& input, bool symmetric,
    const std::vector<VertexIndex>& sources, std::optional<std::uint64_t> depth,
    int ordinal, Work& work) {
  const auto n = input.size(), k = sources.size();
  if (k < 2 || k > 64 || n > 65536 / k)
    throw Failure("unsupported_input", "Multi-source BFS requires 2..64 sources and at most 65536 copied vertices");
  std::size_t m = 0;
  for (const auto& row : input) m += row.size();
  if (m > 524288 / k)
    throw Failure("unsupported_input", "Multi-source BFS allows at most 524288 copied arcs");
  // One source per connected component is required by this revision. Each
  // disjoint block has its own source and preserves all original isolates.
  std::vector<std::int32_t> from, to, roots;
  for (std::size_t i = 0; i < k; ++i) {
    roots.push_back(i * n + sources[i]);
    for (VertexIndex u = 0; u < n; ++u) for (auto v : input[u]) {
      work.tick();
      from.push_back(i * n + u);
      to.push_back(i * n + v);
    }
  }
  return with_edges(n * k, std::move(from), std::move(to), {}, symmetric, false, ordinal,
                    [&](auto& handle, const auto& view, const auto&) {
    const auto stream = handle.get_stream();
    auto seeds = device_copy(roots, stream);
    rmm::device_uvector<std::int32_t> distance(n * k, stream), parent(n * k, stream);
    cugraph::bfs(handle, view, distance.data(), parent.data(), seeds.data(), seeds.size(),
                 false, INT32_MAX, true);
    const auto dist = host_copy(distance, stream), pred = host_copy(parent, stream);
    std::vector<Search> result;
    for (std::size_t i = 0; i < k; ++i) {
      Search row{std::vector<std::int64_t>(n, -1), std::vector<std::int64_t>(n, -1)};
      const auto offset = i * n;
      for (VertexIndex v = 0; v < n; ++v) {
        work.tick();
        const auto d = dist[offset + v], p = pred[offset + v];
        if ((v == sources[i]) != (d == 0) || d < 0)
          throw Failure("correctness_mismatch", "Invalid cuGraph BFS root or distance");
        if (d == INT32_MAX || (depth && static_cast<std::uint64_t>(d) > *depth)) continue;
        row.distances[v] = d;
        if (d > 0) {
          if (p < 0 || static_cast<std::size_t>(p) < offset || static_cast<std::size_t>(p) >= offset + n ||
              dist[p] != d - 1 || !std::binary_search(input[p - offset].begin(), input[p - offset].end(), v))
            throw Failure("correctness_mismatch", "Invalid cuGraph BFS predecessor");
          row.predecessors[v] = p - offset;
        }
      }
      result.push_back(std::move(row));
    }
    return result;
  });
}

std::pair<std::vector<std::int32_t>, double> cugraph_match(
    std::size_t n, const std::vector<CuWeightedArc>& edges, int ordinal, Work& work) {
  return with_weights(n, edges, true, ordinal, work, [](auto& handle, const auto& view, auto weights) {
    auto [partners, sum] = cugraph::approximate_weighted_matching(handle, view, weights);
    return std::make_pair(host_copy(partners, handle.get_stream()), sum);
  });
}

std::vector<CuWeightedArc> cugraph_contract(
    const std::vector<std::int32_t>& groups, const std::vector<CuWeightedArc>& edges,
    int ordinal, Work& work) {
  return with_weights(groups.size(), edges, false, ordinal, work,
                      [&](auto& handle, const auto& view, auto weights) {
    const auto stream = handle.get_stream();
    auto labels = device_copy(groups, stream);
    // The pinned single-GPU implementation dereferences its optional map at
    // return. Request a real map even for contiguous labels and verify it
    // independently for each digit before restoring the caller's groups.
    auto [quotient, properties, mapping] =
        cugraph::coarsen_graph<std::int32_t, std::int32_t, double, false, false>(
            handle, view, std::make_optional(weights), labels.data(), true, true);
    const int count = *std::max_element(groups.begin(), groups.end()) + 1;
    if (!mapping || !properties || quotient.view().number_of_vertices() != count ||
        mapping->size() != static_cast<std::size_t>(count))
      throw Failure("correctness_mismatch", "Incomplete cuGraph quotient vertex map");
    const auto original = host_copy(*mapping, stream);
    std::vector<bool> seen(count);
    for (auto id : original) {
      if (id < 0 || id >= count || seen[id])
        throw Failure("correctness_mismatch", "Invalid cuGraph quotient vertex map");
      seen[id] = true;
    }
    auto [src, dst, values, ids, types] =
        cugraph::decompress_to_edgelist<std::int32_t, std::int32_t, double, std::int32_t, false, false>(
            handle, quotient.view(), std::make_optional(properties->view()),
            std::nullopt, std::nullopt, std::nullopt, std::nullopt, true);
    if (!values || src.size() != dst.size() || values->size() != src.size())
      throw Failure("correctness_mismatch", "Invalid cuGraph quotient edge arrays");
    const auto from = host_copy(src, stream), to = host_copy(dst, stream);
    const auto sums = host_copy(*values, stream);
    std::vector<CuWeightedArc> result;
    for (std::size_t i = 0; i < from.size(); ++i) {
      if (from[i] < 0 || from[i] >= count || to[i] < 0 || to[i] >= count ||
          original[to[i]] < original[from[i]])
        throw Failure("correctness_mismatch", "Invalid cuGraph quotient endpoint");
      result.push_back({original[from[i]], original[to[i]], sums[i]});
    }
    return result;
  });
}
}  // namespace graphmine::runtime

namespace graphmine::runtime {
#ifdef GRAPHMINE_WITH_CUGRAPH_CYCLES
bool cugraph_cycles_compiled() noexcept { return true; }

MiningGraph cugraph_cycles(const MiningGraph& adjacency, std::optional<VertexIndex> seed,
                            std::int32_t hops, int ordinal, Work& work) {
  std::vector<std::int32_t> src, dst;
  for (VertexIndex u = 0; u < adjacency.size(); ++u)
    for (const auto v : adjacency[u]) {
      src.push_back(u);
      dst.push_back(v);
    }
  if (src.empty()) throw Failure("unsupported_input", "cuGraph cycles need a non-loop arc");
  return with_edges(adjacency.size(), std::move(src), std::move(dst), {}, false, false,
                    ordinal, [&](auto& handle, const auto& view, auto&) {
    const auto stream = handle.get_stream();
    std::optional<rmm::device_uvector<std::int32_t>> storage;
    std::optional<raft::device_span<std::int32_t const>> seeds;
    if (seed) {
      storage.emplace(device_copy(std::vector<std::int32_t>{static_cast<std::int32_t>(*seed)}, stream));
      seeds.emplace(storage->data(), storage->size());
    }
    auto [vertices, offsets] =
        cugraph::simple_cycles<std::int32_t, std::int32_t, false>(handle, view, seeds, hops, true);
    if (offsets.is_empty() || offsets.size() > 500001 || vertices.size() > 5000000)
      throw Failure("correctness_mismatch", "cuGraph cycle buffers exceed the path bound");
    const auto data = host_copy(vertices, stream);
    const auto starts = host_copy(offsets, stream);
    if (starts.front() || starts.back() != data.size())
      throw Failure("correctness_mismatch", "Invalid cuGraph cycle offsets");
    MiningGraph out;
    out.reserve(starts.size() - 1);
    for (std::size_t i = 1; i < starts.size(); ++i) {
      const auto lo = starts[i - 1], hi = starts[i];
      if (hi > data.size() || hi < lo + 2 || hi - lo > static_cast<std::size_t>(hops))
        throw Failure("correctness_mismatch", "Invalid cuGraph cycle length");
      work.tick(hi - lo);
      std::uint64_t seen = 0;
      for (auto j = lo; j < hi; ++j) {
        const auto v = data[j];
        if (v < 0 || static_cast<std::size_t>(v) >= adjacency.size() || (seen & (UINT64_C(1) << v)))
          throw Failure("correctness_mismatch", "cuGraph returned a non-simple cycle");
        seen |= UINT64_C(1) << v;
      }
      if (seed && !(seen & (UINT64_C(1) << *seed)))
        throw Failure("correctness_mismatch", "cuGraph omitted the requested vertex");
      out.emplace_back(data.begin() + lo, data.begin() + hi);
    }
    return out;
  });
}
#else
bool cugraph_cycles_compiled() noexcept { return false; }
MiningGraph cugraph_cycles(const MiningGraph&, std::optional<VertexIndex>, std::int32_t, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph elementary cycles are disabled");
}
#endif
}  // namespace graphmine::runtime
