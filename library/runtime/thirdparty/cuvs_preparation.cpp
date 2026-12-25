#include "feature_input.hpp"

namespace graphmine::runtime {
namespace {
const ViewProfile features{"knn-graph:cuvs:features", {"knn-graph"},
  R"({"kind":"dense","weights":"f64"})"};
}
json::object cuvs_knn_graph(const json::value& input, const json::object& args,
                            const std::string& backend, int device, Work& work) {
  using namespace family_util;
  fields(args, {"k", "distance", "search_mode", "symmetrization"}, {"k"});
  const auto mode = choice(args, "search_mode", "exact", {"exact", "approximate"});
  if (mode != "approximate") throw Failure("unsupported_input", "cuVS requires explicit search_mode=approximate");
  const auto distance = choice(args, "distance", "squared_euclidean", {"squared_euclidean", "euclidean", "cosine"});
  const auto symmetry = choice(args, "symmetrization", "directed", {"directed", "union", "mutual"});
  const auto data = feature_view_input(input, features, work);
  const auto n = data.ids.size(), dimension = data.vectors.cols, k = natural(args, "k", 0);
  require(k < n, "k must be smaller than the number of vectors");
  if (backend != "cuvs" &&
      (n < 256 || n > 65536 || k < 1 || k > 32 || dimension > 1024 || n * dimension > 8388608))
    throw Failure("unsupported_input", "cuVS graph indexes require 256..65536 vectors, 1..32 neighbors, "
                                       "at most 1024 dimensions and 8388608 coordinates");
  if (n > INT32_MAX || dimension > 65536)
    throw Failure("unsupported_input", "cuVS supports at most INT32_MAX vectors and 65536 dimensions");
  work.output(n * (2 + 2 * k));
  std::vector<long double> norms(n, 0);
  for (std::size_t i = 0; i < n; ++i) {
    for (std::size_t c = 0; c < dimension; ++c) {
      work.tick();
      const long double value = data.vectors(i, c);
      if (std::abs(value) > 1e15L) throw Failure("unsupported_input", "cuVS feature magnitude exceeds 1e15");
      norms[i] += value * value;
    }
    if (distance == "cosine") require(norms[i] > 0, "Cosine distance is undefined for a zero vector");
    norms[i] = std::sqrt(norms[i]);
  }
  json::array vectors;
  for (std::size_t i = 0; i < n; ++i) {
    json::array row;
    for (std::size_t c = 0; c < dimension; ++c)
      row.push_back(static_cast<double>(distance == "cosine" ? data.vectors(i, c) / norms[i] : data.vectors(i, c)));
    vectors.push_back(std::move(row));
  }
  const auto response = cuvs_call(vectors, dimension, k, backend, device, work);
  const auto& neighbor_rows = response.at("neighbors").as_array();
  if (neighbor_rows.size() != n) throw Failure("backend_failure", "cuVS lost a query vector");
  auto metric = [&](std::size_t i, std::size_t j) {
    long double sum = 0;
    for (std::size_t c = 0; c < dimension; ++c) {
      work.tick();
      const long double a = data.vectors(i, c), b = data.vectors(j, c);
      sum += distance == "cosine" ? (a / norms[i]) * (b / norms[j]) : (a - b) * (a - b);
    }
    return numeric::finite(distance == "cosine" ? std::max(0.0L, std::min(2.0L, 1 - sum))
                           : distance == "euclidean" ? std::sqrt(sum) : sum);
  };
  std::map<std::pair<std::size_t, std::size_t>, double> arcs;
  json::array rows;
  for (std::size_t i = 0; i < n; ++i) {
    const auto& candidates = neighbor_rows[i].as_array();
    if (candidates.size() < k || candidates.size() > k + 1)
      throw Failure("backend_failure", "cuVS returned an invalid neighbor count");
    std::set<std::size_t> seen;
    std::vector<std::pair<double, std::size_t>> ranked;
    for (const auto& value : candidates) {
      const auto j = uint(value, "cuVS neighbor");
      if (j >= n || j == i || !seen.insert(j).second)
        throw Failure("backend_failure", "cuVS returned an invalid or repeated neighbor");
      ranked.emplace_back(metric(i, j), j);
    }
    std::sort(ranked.begin(), ranked.end());
    json::array neighbors, distances;
    for (std::size_t p = 0; p < k; ++p) {
      const auto [value, j] = ranked[p];
      arcs.emplace(std::make_pair(i, j), value);
      neighbors.push_back(id_json(data.ids[j]));
      distances.push_back(value);
    }
    rows.push_back(json::object{{"vertex", id_json(data.ids[i])}, {"neighbors", neighbors}, {"distances", distances}});
  }
  std::map<std::pair<std::size_t, std::size_t>, double> pairs;
  for (const auto& [edge, value] : arcs) {
    auto [a, b] = edge;
    if (symmetry == "mutual" && !arcs.count({b, a})) continue;
    if (symmetry != "directed" && a > b) std::swap(a, b);
    pairs.emplace(std::make_pair(a, b), value);
  }
  json::array vertices, edges;
  for (const auto& id : data.ids) vertices.push_back(json::object{{"id", id_json(id)}});
  for (const auto& [edge, value] : pairs)
    edges.push_back(json::object{{"id", edges.size()}, {"source", id_json(data.ids[edge.first])},
        {"target", id_json(data.ids[edge.second])}, {"weight", value}});
  work.output(n * (2 + 2 * k) + edges.size());
  json::object graph{{"graph", {{"id", data.dataset_id + ":knn"}, {"directed", symmetry == "directed"},
        {"allows_self_loops", false}, {"allows_parallel_edges", false}}}, {"vertices", vertices}, {"edges", edges}};
  json::object metadata{
      {"actual_search_mode", "approximate"}, {"requested_search_mode", mode}, {"distance", distance},
      {"tie_break", "input_vector_order_among_retrieved_candidates"},
      {"arithmetic", "float32 search; original float64 distances with extended accumulation"}};
  if (backend == "cuvs") {
    metadata["algorithm"] = "cuVS IVF-Flat";
    metadata["n_lists"] = response.at("n_lists");
    metadata["n_probes"] = response.at("n_probes");
  } else {
    if (!response.contains("backend") || string(response.at("backend"), "cuVS backend") != backend)
      throw Failure("backend_failure", "cuVS graph index identity mismatch");
    if (backend == "cuvs-nn-descent") {
      metadata["algorithm"] = "cuVS NN-Descent";
      metadata["graph_construction_device"] = "gpu";
    } else {
      const bool cagra = backend == "cuvs-cagra";
      metadata["algorithm"] = cagra ? "cuVS CAGRA" : "cuVS HNSW";
      metadata["index_build"] = cagra ? "GPU" : "GPU CAGRA with HNSW hierarchy";
      metadata["query_device"] = cagra ? "gpu" : "cpu";
    }
    metadata["index_parameters"] = response.at("index_parameters");
  }
  return output({{"k", k}, {"distance", distance}, {"search_mode", mode}, {"symmetrization", symmetry}},
      {{"graph", graph}, {"neighbor_lists", rows}, {"search_metadata", metadata}},
      {{"graph", result_port("graph", graph)}, {"neighbors", result_port("neighbor_lists", rows)}}, true, "approximate");
}
}
