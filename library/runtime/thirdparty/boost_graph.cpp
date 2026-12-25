#include <boost/graph/adjacency_list.hpp>
#include <boost/graph/bellman_ford_shortest_paths.hpp>
#include <boost/graph/breadth_first_search.hpp>
#include <boost/graph/closeness_centrality.hpp>
#include <boost/graph/dijkstra_shortest_paths.hpp>
#include <algorithm>
#include <cmath>
#include <numeric>

#include "exact_number.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
namespace {
using Distance = std::optional<Exact>;
struct ExactPlus {
  Work* work;
  Distance operator()(const Distance& left, const Distance& right) const {
    work->tick();
    return left && right ? Distance(Exact(*left + *right)) : std::nullopt;
  }
};
struct ExactLess {
  Work* work;
  bool operator()(const Distance& left, const Distance& right) const {
    work->tick();
    return left && (!right || *left < *right);
  }
};
struct CheckedPlus {
  Work* work;
  long double operator()(long double left, long double right) const {
    work->tick();
    const auto value = left + right;
    if (std::isfinite(left) && std::isfinite(right) && !std::isfinite(value))
      throw Failure("unsupported_input", "Positive path-length sum exceeds the available floating-point range");
    return value;
  }
};
struct BfsBudget {
  using event_filter = boost::on_examine_edge;
  Work* work;
  template<class Edge, class GraphType> void operator()(Edge, const GraphType&) const { work->tick(); }
};
struct PathVisitor : boost::default_dijkstra_visitor {
  Work* work;
  explicit PathVisitor(Work& value) : work(&value) {}
  template<class Edge, class GraphType> void examine_edge(Edge, const GraphType&) const { work->tick(); }
};
std::string option(const json::object& args, const char* name, const char* fallback) {
  return args.contains(name) ? string(args.at(name), name) : fallback;
}
}  // namespace

bool boost_graph_compiled() noexcept { return true; }

json::object boost_bellman_ford(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"source", "cutoff", "return_predecessors", "weight_policy"}, {"source"});
  const auto source = graph.dense_index(external_id(args.at("source")));
  const auto policy = option(args, "weight_policy", "nonnegative");
  require(policy == "nonnegative" || policy == "allow_negative", "Unknown weight_policy");
  std::optional<Exact> cutoff;
  if (args.contains("cutoff") && !args.at("cutoff").is_null()) {
    cutoff = exact_number(args.at("cutoff"), "cutoff");
    require(*cutoff >= 0, "cutoff must be nonnegative");
  }
  const bool predecessors = boolean(args, "return_predecessors", true);
  const auto input = weighted_graph(graph, true, policy == "nonnegative", "min", "outgoing", work);
  const auto n = graph.vertex_count();
  work.output(n);
  work.tick(n);
  using Upstream = boost::adjacency_list<boost::vecS, boost::vecS, boost::directedS,
      boost::no_property, boost::property<boost::edge_weight_t, Distance>>;
  Upstream upstream(n);
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      boost::add_edge(u, arc.target, Distance(Exact(arc.weight)), upstream);
    }
  std::vector<Distance> distances(n);
  std::vector<VertexIndex> parents(n);
  std::iota(parents.begin(), parents.end(), 0);
  distances[source] = Exact(0);
  const auto index = get(boost::vertex_index, upstream);
  auto distance_map = boost::make_iterator_property_map(distances.begin(), index);
  auto parent_map = boost::make_iterator_property_map(parents.begin(), index);
  // The explicit overload preserves our exact infinity and initialized source.
  if (!boost::bellman_ford_shortest_paths(upstream, n, get(boost::edge_weight, upstream),
      parent_map, distance_map, ExactPlus{&work}, ExactLess{&work}, boost::default_bellman_visitor()))
    throw Failure("unsupported_input", "A negative cycle is reachable from the source after normalization; finite shortest paths are undefined");
  json::array rows;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    auto distance = distances[v];
    if (distance && cutoff && *distance > *cutoff) distance.reset();
    json::object row{{"vertex", id_json(graph.external_id(v))}};
    if (distance) exact_field(row, "distance", *distance);
    else row["distance"] = nullptr;
    if (predecessors) row["predecessor"] = !distance || v == source
        ? json::value(nullptr) : id_json(graph.external_id(parents[v]));
    rows.push_back(std::move(row));
  }
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "distance";
  port["exact_score_field"] = "distance_exact";
  return {{"parameters", {{"source", args.at("source")}, {"weight_policy", policy},
                           {"cutoff", args.contains("cutoff") ? args.at("cutoff") : json::value(nullptr)},
                           {"return_predecessors", predecessors}}},
          {"result", {{"distances", rows}}}, {"ports", {{"distances", port}}},
          {"complete", true}, {"quality", "exact"},
          {"diagnostics", {{"solver", "boost::bellman_ford_shortest_paths"},
                           {"arithmetic", "exact_rational_over_native_binary64_edge_values"},
                           {"negative_cycles", "reject source-reachable cycles after normalization"},
                           {"self_loops", "discard"}, {"parallel_edges", "minimum_length"},
                           {"cutoff", "filter final distances after the complete solve"}}}};
}

json::object boost_closeness(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"direction_mode", "weight_mode", "normalization", "top_k"});
  const auto direction = option(args, "direction_mode", "incoming");
  const auto weight = option(args, "weight_mode", "unweighted");
  const auto normalization = option(args, "normalization", "wasserman_faust");
  require(direction == "incoming" || direction == "outgoing" || direction == "undirected_projection", "Unknown direction_mode");
  require(weight == "unweighted" || weight == "edge_weight", "Unknown weight_mode");
  require(normalization == "wasserman_faust" || normalization == "standard", "Unknown closeness normalization");
  const auto n = graph.vertex_count();
  const bool top = args.contains("top_k") && !args.at("top_k").is_null();
  const bool hops = top && weight == "unweighted";
  const auto k = top ? uint(args.at("top_k"), "top_k") : n;
  if (top) {
    require(k >= 1 && k <= n, "top_k must be between 1 and the vertex count");
    if (n > 4096 || graph.canonical().edges.size() > 32768)
      throw Failure("unsupported_input", "Boost ranked closeness accepts at most 4096 vertices and 32768 edges");
  }
  // The contract requires positive normalized lengths. The generic
  // nonnegative precheck would inspect even self-loops before dropping them.
  // The minimum of each retained pair is checked below, before either solve.
  const auto input = weighted_graph(graph, weight == "edge_weight", false, "min", direction, work);
  work.output(k);
  work.tick(n);
  using Upstream = boost::adjacency_list<boost::vecS, boost::vecS, boost::directedS,
      boost::no_property, boost::property<boost::edge_weight_t, long double>>;
  Upstream upstream(n);
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      require(arc.weight > 0, "Distance centrality requires strictly positive edge lengths");
      boost::add_edge(u, arc.target, static_cast<long double>(arc.weight), upstream);
    }
  std::vector<long double> distances(n);
  std::vector<double> scores(n);
  auto distance_map = boost::make_iterator_property_map(distances.begin(), get(boost::vertex_index, upstream));
  for (VertexIndex source = 0; source < n; ++source) {
    work.tick(n);
    const auto infinity = boost::numeric_values<long double>::infinity();
    if (hops) {
      std::fill(distances.begin(), distances.end(), infinity);
      distances[source] = 0;
      auto visitor = boost::make_bfs_visitor(std::make_pair(
          boost::record_distances(distance_map, boost::on_tree_edge()), BfsBudget{&work}));
      boost::breadth_first_search(upstream, source, boost::visitor(visitor));
    } else {
      boost::dijkstra_shortest_paths(upstream, source, boost::distance_map(distance_map)
          .distance_inf(infinity).distance_combine(CheckedPlus{&work}).visitor(PathVisitor(work)));
    }
    std::size_t reachable = 0;
    for (VertexIndex v = 0; v < n; ++v) {
      work.tick();
      if (!std::isfinite(distances[v])) distances[v] = 0;
      else if (v != source) ++reachable;
    }
    if (normalization == "standard" && reachable != n - 1)
      throw Failure("unsupported_input", "Standard closeness normalization requires every vertex to reach all others in the selected direction");
    if (!reachable) continue;
    // Upstream supplies reciprocal-distance centrality. These factors translate
    // its unnormalized result to the card's standard or Wasserman-Faust mode.
    const auto raw = boost::closeness_centrality(upstream, distance_map,
        boost::measure_closeness<long double>(upstream, distance_map), CheckedPlus{&work});
    const long double factor = normalization == "standard" ? static_cast<long double>(n - 1)
        : static_cast<long double>(reachable) * reachable / (n - 1);
    scores[source] = static_cast<double>(raw * factor);
    if (!std::isfinite(scores[source]) || scores[source] < 0)
      throw Failure("unsupported_input", "Closeness score cannot be represented as finite float64");
  }
  std::vector<VertexIndex> order(n);
  std::iota(order.begin(), order.end(), 0);
  const auto better = [&](VertexIndex a, VertexIndex b) {
    return scores[a] != scores[b] ? scores[a] > scores[b] : graph.external_id(a) < graph.external_id(b);
  };
  if (top) {
    std::partial_sort(order.begin(), order.begin() + k, order.end(), better);
    order.resize(k);
  } else {
    std::sort(order.begin(), order.end(), better);
  }
  auto score_row = [&](VertexIndex v) {
    return json::object{{"vertex", id_json(graph.external_id(v))}, {"score", scores[v]}};
  };
  json::array rows, ranked;
  if (!top) {
    for (VertexIndex v = 0; v < n; ++v) {
      work.tick();
      rows.push_back(score_row(v));
    }
  }
  for (auto v : order) {
    work.tick();
    auto row = score_row(v);
    if (top) rows.push_back(row);
    row["rank"] = ranked.size() + 1;
    ranked.push_back(std::move(row));
  }
  auto port = result_port("vertex_scores", rows); port["score_field"] = "score";
  json::object parameters{{"direction_mode", direction}, {"weight_mode", weight}, {"normalization", normalization}};
  if (top) parameters["top_k"] = k;
  return {{"parameters", parameters},
          {"quality", "numerical"}, {"complete", true},
          {"result", {{"vertices", rows}, {"ranked_vertices", ranked}, {"complete", true},
              {"score_definition", {{"centrality_measure", "closeness"}, {"direction_mode", direction},
                  {"weight_semantics", weight == "edge_weight" ? "positive_distance" : "unweighted"},
                  {"normalization", normalization}, {"self_loops", "discard"}, {"parallel_edges", "minimum_length"},
                  {"unreachable_vertices", normalization == "standard" ? "reject disconnected input" : "Wasserman-Faust reachability correction"}}}}},
          {"ports", {{"scores", port}}},
          {"diagnostics", {{"solver", hops
                               ? "boost::breadth_first_search + boost::closeness_centrality"
                               : "boost::dijkstra_shortest_paths + boost::closeness_centrality"},
                           {"arithmetic", "long_double_accumulation; float64_output"},
                           {"execution", "in-process native C++"}, {"scope", top
                               ? "top_k after scoring every vertex" : "full vector; no top-k pruning"}}}};
}
}  // namespace graphmine::runtime
