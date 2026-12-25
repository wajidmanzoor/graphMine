#include <algorithm>
#include <cmath>
#include <numeric>

#include "internal.hpp"

namespace graphmine::runtime {
namespace {
std::string option(const json::object& args, const char* name, const char* fallback) {
  return args.contains(name) ? string(args.at(name), name) : fallback;
}
void path_weights(const WeightedGraph& graph, Work& work) {
  for (const auto& row : graph.rows)
    for (const auto& arc : row) {
      work.tick();
      require(arc.weight > 0, "Distance centrality requires strictly positive edge lengths");
    }
}
json::object score_output(const Graph& graph, const json::array& values,
                          const json::object& parameters, const json::object& definition, Work& work,
                          const json::array* nodes = nullptr, std::size_t k = 0) {
  if (!nodes && values.size() != graph.vertex_count())
    throw Failure("correctness_mismatch", "Upstream returned an incomplete vertex score vector");
  if (nodes && (nodes->size() != values.size() || values.size() < k || values.size() > graph.vertex_count()))
    throw Failure("correctness_mismatch", "TopCloseness returned inconsistent vertices and scores");
  work.output(nodes ? k : values.size());
  std::vector<VertexIndex> vertex(values.size());
  std::vector<bool> seen(nodes ? graph.vertex_count() : 0, false);
  std::vector<VertexIndex> order(values.size());
  std::iota(order.begin(), order.end(), 0);
  json::array rows, ranked;
  for (VertexIndex v = 0; v < values.size(); ++v) {
    work.tick();
    const auto score = number(values[v], "upstream score");
    if (score < 0) throw Failure("correctness_mismatch", "Upstream returned a negative score");
    const auto id = nodes ? uint(nodes->at(v), "top closeness vertex") : v;
    if (nodes) {
      if (id >= graph.vertex_count() || seen[id] || score <= 0 || score > 1)
        throw Failure("correctness_mismatch", "Invalid TopCloseness score or vertex");
      seen[id] = true;
    }
    vertex[v] = id;
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(id))}, {"score", score}});
  }
  std::sort(order.begin(), order.end(), [&](VertexIndex a, VertexIndex b) {
    const auto x = values[a].to_number<double>(), y = values[b].to_number<double>();
    return x != y ? x > y : graph.external_id(vertex[a]) < graph.external_id(vertex[b]);
  });
  if (nodes) order.resize(k);
  json::array selected;
  for (const auto v : order) {
    if (nodes) selected.push_back(rows[v]);
    auto row = rows[v].as_object();
    row["rank"] = ranked.size() + 1;
    ranked.push_back(std::move(row));
  }
  if (nodes) rows = std::move(selected);
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "score";
  return {{"parameters", parameters}, {"quality", "numerical"}, {"complete", true},
          {"result", {{"vertices", rows}, {"ranked_vertices", ranked},
                      {"score_definition", definition}, {"complete", true}}},
          {"ports", {{"scores", port}}},
          {"diagnostics", {{"arithmetic", "float64"}, {"upstream_threads", 1},
                           {"execution", "isolated native NetworKit worker"}}}};
}
// The problem defines local coefficients and transitivity as ratios of
// incident triangle and neighbor-pair counts. Both vectors come from cuGraph.
json::object normalized_cugraph_clustering(const WeightedGraph& input, int device, Work& work) {
  const auto n = input.rows.size();
  const auto triangles = cugraph_vertex_triangles(input, device, work);
  const auto degrees = cugraph_degrees(input, false, device, work);
  if (triangles.size() != n || degrees.size() != n)
    throw Failure("correctness_mismatch", "Incomplete cuGraph clustering inputs");
  std::uint64_t closed = 0, pairs = 0;
  long double sum = 0;
  json::array scores;
  scores.reserve(n);
  for (std::size_t i = 0; i < n; ++i) {
    work.tick();
    const auto degree = degrees[i];
    if (degree != input.rows[i].size() || degree >= n)
      throw Failure("correctness_mismatch", "Invalid projected cuGraph degree");
    const auto possible = degree > 1 ? degree * (degree - 1) / 2 : 0;
    if (triangles[i] > possible)
      throw Failure("correctness_mismatch", "Excess incident triangle count");
    const double score = possible ? static_cast<double>(triangles[i]) / possible : 0.0;
    scores.push_back(score);
    sum += score;
    closed += triangles[i];
    pairs += possible;
  }
  if (closed % 3 != 0)
    throw Failure("correctness_mismatch", "Incident triangle counts must sum to a multiple of three");
  return {{"scores", std::move(scores)}, {"average_clustering", n ? static_cast<double>(sum / n) : 0.0},
          {"transitivity", pairs ? static_cast<double>(closed) / pairs : 0.0}};
}
json::object distance_scores(const Graph& graph, const json::object& args, bool harmonic, Work& work) {
  if (harmonic) fields(args, {"direction_mode", "weight_mode", "normalized"});
  else fields(args, {"direction_mode", "weight_mode", "normalization", "top_k"});
  const auto direction = option(args, "direction_mode", "incoming");
  require(direction == "incoming" || direction == "outgoing" || direction == "undirected_projection",
          "Unknown direction_mode");
  const auto weight = option(args, "weight_mode", "unweighted");
  require(weight == "unweighted" || weight == "edge_weight", "Unknown weight_mode");
  const auto normalization = harmonic ? "harmonic_sum" : option(args, "normalization", "wasserman_faust");
  require(harmonic || normalization == "wasserman_faust" || normalization == "standard",
          "Unknown closeness normalization");
  const bool normalized = harmonic && boolean(args, "normalized", false);
  const auto input = weighted_graph(graph, weight == "edge_weight", true, "min", direction, work);
  path_weights(input, work);
  json::object parameters{{"direction_mode", direction}, {"weight_mode", weight}};
  json::object upstream;
  if (harmonic) { parameters["normalized"] = normalized; upstream["normalized"] = normalized; }
  else { parameters["normalization"] = normalization; upstream["normalization"] = normalization; }
  const bool top = !harmonic && args.contains("top_k") && !args.at("top_k").is_null();
  std::uint64_t k = 0;
  if (top) {
    k = uint(args.at("top_k"), "top_k");
    const auto n = graph.vertex_count();
    require(k >= 1 && k <= n, "top_k must be between 1 and the vertex count");
    if (n < 2 || n > 4096 || weight != "unweighted" || input.directed)
      throw Failure("unsupported_input", "TopCloseness requires 2..4096 unweighted undirected vertices or a projection");
    work.tick_product({n, n + graph.canonical().edges.size()});
    parameters["top_k"] = upstream["top_k"] = k;
  }
  const auto response = networkit_call(input, weight == "edge_weight",
      top ? "top_closeness" : harmonic ? "harmonic" : "closeness", upstream, work);
  json::object definition{{"centrality_measure", harmonic ? "harmonic" : "closeness"},
      {"direction_mode", direction}, {"weight_semantics", weight == "edge_weight" ? "positive_distance" : "unweighted"},
      {"normalization", harmonic ? (normalized ? "divide_by_n_minus_one" : "none") : normalization},
      {"self_loops", "discard"}, {"parallel_edges", "minimum_length"},
      {"unreachable_vertices", harmonic ? "zero contribution" : normalization == "standard" ? "reject disconnected input" : "Wasserman-Faust reachability correction"}};
  if (top) {
    definition["algorithm"] = "NetworKit::TopCloseness";
    definition["scope"] = "Exactly top_k vertices, descending score then ascending typed ID";
    definition["unreachable_vertices"] = "reject disconnected input";
    return score_output(graph, response.at("scores").as_array(), parameters, definition, work,
                        &response.at("nodes").as_array(), k);
  }
  return score_output(graph, response.at("scores").as_array(), parameters, definition, work);
}
}  // namespace

json::object closeness_centrality(const Graph& graph, const json::object& args, const std::string& backend,
                                  int, Work& work) {
  if (backend == "boost-ranked-closeness") {
    require(args.contains("top_k") && !args.at("top_k").is_null(), "Boost ranked closeness requires top_k");
    return boost_closeness(graph, args, work);
  }
  if (backend == "boost") {
    if (args.contains("top_k") && !args.at("top_k").is_null())
      throw Failure("unsupported_input", "Boost provides full-vector closeness only");
    auto full = args;
    full.erase("top_k");
    return boost_closeness(graph, full, work);
  }
  return distance_scores(graph, args, false, work);
}
json::object harmonic_centrality(const Graph& graph, const json::object& args, const std::string&,
                                 int, Work& work) {
  return distance_scores(graph, args, true, work);
}
json::object local_clustering_coefficient(const Graph& graph, const json::object& args,
                                         const std::string& backend, int device, Work& work) {
  fields(args, {"direction_mode", "weight_mode", "mode"});
  require(!args.contains("mode") || string(args.at("mode"), "mode") == "triangle", "This native backend supports triangle clustering only");
  const auto direction = option(args, "direction_mode", "undirected_projection");
  const auto weight = option(args, "weight_mode", "unweighted");
  require(direction == "undirected_projection", "Clustering uses the undirected simple projection");
  require(weight == "unweighted", "This clustering profile ignores weights");
  const auto input = weighted_graph(graph, false, true, "min", direction, work);
  const auto response = backend == "libcugraph"
      ? normalized_cugraph_clustering(input, device, work)
      : (backend == "lagraph" ? lagraph_call : networkit_call)(input, false, "clustering", {}, work);
  const json::object parameters{{"direction_mode", direction}, {"weight_mode", weight}};
  auto result = score_output(graph, response.at("scores").as_array(), parameters,
      {{"measure", "local_clustering_coefficient"}, {"direction_mode", direction},
       {"weights", "ignored"}, {"self_loops", "discard"}, {"parallel_edges", "collapse"},
       {"degree_below_two", "zero"}, {"average_scope", "all_vertices"}}, work);
  if (backend == "libcugraph") {
    result["quality"] = "exact";
    result["parameters"].as_object()["mode"] = "triangle";
    result["diagnostics"] = json::object{
        {"execution", std::any_of(input.rows.begin(), input.rows.end(), [](const auto& row) { return !row.empty(); })
             ? "direct native cuGraph" : "edgeless normalization"},
        {"arithmetic", "exact integer counts and float64 ratios"},
        {"solver", "cugraph_triangle_count and cugraph_degrees"}};
  }
  if (backend == "lagraph") {
    result.at("diagnostics").as_object()["execution"] = "isolated native LAGraph worker";
    result.at("diagnostics").as_object()["solver"] = "LAGraph_lcc and LAGraph_TriangleCount";
    result.at("diagnostics").as_object()["jit"] = false;
  }
  for (const auto name : {"transitivity", "average_clustering"}) {
    const auto value = number(response.at(name), name);
    if (value < 0 || value > 1) throw Failure("correctness_mismatch", "Clustering statistic outside [0,1]");
    result.at("result").as_object()[name] = value;
    result.at("ports").as_object()[name] = result_port("scalar", value);
  }
  return result;
}
json::object eccentricity_diameter_radius(const Graph& graph, const json::object& args,
                                          const std::string&, int, Work& work) {
  fields(args, {"direction_mode", "weight_mode"});
  const auto direction = option(args, "direction_mode", "outgoing");
  require(direction == "incoming" || direction == "outgoing" || direction == "undirected_projection",
          "Unknown direction_mode");
  require(option(args, "weight_mode", "unweighted") == "unweighted",
          "NetworKit eccentricity uses hop distances and cannot accept weighted lengths");
  const auto input = weighted_graph(graph, false, true, "min", direction, work);
  const auto response = networkit_call(input, false, "eccentricity", {}, work);
  const auto& eccentricities = response.at("eccentricities").as_array();
  const auto& farthest = response.at("farthest").as_array();
  const auto n = graph.vertex_count();
  if (eccentricities.size() != n || farthest.size() != n)
    throw Failure("correctness_mismatch", "Incomplete NetworKit eccentricity vector");
  work.output(3 * n);
  std::uint64_t radius = n ? UINT64_MAX : 0, diameter = 0;
  json::array rows, centers, periphery;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    const auto value = uint(eccentricities[v], "eccentricity");
    const auto other = uint(farthest[v], "farthest vertex");
    if (value >= n || other >= n) throw Failure("correctness_mismatch", "Invalid NetworKit eccentricity");
    radius = std::min(radius, value);
    diameter = std::max(diameter, value);
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"eccentricity", value},
                                {"farthest_vertex", id_json(graph.external_id(other))}});
  }
  if (diameter != uint(response.at("diameter"), "diameter"))
    throw Failure("correctness_mismatch", "Upstream diameter and eccentricities disagree");
  for (VertexIndex v = 0; v < n; ++v) {
    const auto value = uint(eccentricities[v], "eccentricity");
    if (value == radius) centers.push_back(id_json(graph.external_id(v)));
    if (value == diameter) periphery.push_back(id_json(graph.external_id(v)));
  }
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "eccentricity";
  const json::value diameter_value = n ? json::value(diameter) : json::value(nullptr);
  const json::value radius_value = n ? json::value(radius) : json::value(nullptr);
  return {{"parameters", {{"direction_mode", direction}, {"weight_mode", "unweighted"}}},
      {"quality", "exact"}, {"complete", true},
      {"result", {{"vertices", rows}, {"diameter", diameter_value}, {"radius", radius_value},
                  {"centers", centers}, {"periphery", periphery}, {"complete", true},
                  {"distance_definition", "maximum finite hop distance; unreachable vertices omitted; isolate eccentricity zero"}}},
      {"ports", {{"eccentricities", port}, {"diameter", result_port("scalar", diameter_value)},
                  {"radius", result_port("scalar", radius_value)}, {"centers", result_port("vertex_set", centers)},
                  {"periphery", result_port("vertex_set", periphery)}}},
      {"diagnostics", {{"solver", "NetworKit::Eccentricity and exact Diameter"},
                       {"radius_and_extrema", "reductions of the returned exact eccentricity vector"},
                       {"upstream_threads", 1}}}};
}
}  // namespace graphmine::runtime
