#include <climits>
#include <lemon/bellman_ford.h>
#include <lemon/edmonds_karp.h>
#include <lemon/preflow.h>
#include <lemon/list_graph.h>

#include "exact_number.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
namespace {
// LEMON supplies the solver. These documented template operations adapt its
// numeric type to GraphMine's exact costs, infinity and job budget.
using Distance = std::optional<Exact>;
thread_local Work* active_work = nullptr;
struct WorkScope {
  Work* previous = active_work;
  explicit WorkScope(Work& work) { active_work = &work; }
  ~WorkScope() { active_work = previous; }
};
struct ExactOperations {
  static Distance zero() { return Exact(0); }
  static Distance infinity() { return std::nullopt; }
  static Distance plus(const Distance& left, const Distance& right) {
    active_work->tick();
    return left && right ? Distance(Exact(*left + *right)) : infinity();
  }
  static bool less(const Distance& left, const Distance& right) {
    active_work->tick();
    return left && (!right || *left < *right);
  }
};
}  // namespace

bool lemon_compiled() noexcept { return true; }

json::object lemon_shortest_paths(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"source", "cutoff", "return_predecessors", "weight_policy"}, {"source"});
  const auto source = graph.dense_index(external_id(args.at("source")));
  const auto policy = args.contains("weight_policy") ? string(args.at("weight_policy"), "weight_policy") : "nonnegative";
  require(policy == "nonnegative" || policy == "allow_negative", "Unknown weight_policy");
  std::optional<Exact> cutoff;
  if (args.contains("cutoff") && !args.at("cutoff").is_null()) {
    cutoff = exact_number(args.at("cutoff"), "cutoff");
    require(*cutoff >= 0, "cutoff must be nonnegative");
  }
  const bool predecessors = boolean(args, "return_predecessors", true);
  const auto n = graph.vertex_count();
  if (n > INT_MAX) throw Failure("unsupported_input", "LEMON node indices require at most INT_MAX vertices");
  const auto input = weighted_graph(graph, true, policy == "nonnegative", "min", "outgoing", work);
  std::uint64_t arcs = 0;
  for (const auto& row : input.rows) arcs += row.size();
  if (arcs > INT_MAX) throw Failure("unsupported_input", "LEMON arc indices require at most INT_MAX normalized arcs");
  work.output(n);
  work.tick(n);
  lemon::ListDigraph upstream;
  std::vector<lemon::ListDigraph::Node> nodes;
  nodes.reserve(n);
  lemon::ListDigraph::NodeMap<VertexIndex> original(upstream);
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    nodes.push_back(upstream.addNode());
    original[nodes.back()] = v;
  }
  lemon::ListDigraph::ArcMap<Distance> lengths(upstream);
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      lengths[upstream.addArc(nodes[u], nodes[arc.target])] = Exact(arc.weight);
    }
  using Solver = lemon::BellmanFord<lemon::ListDigraph, decltype(lengths)>
      ::SetOperationTraits<ExactOperations>::Create;
  WorkScope scope(work);
  Solver solver(upstream, lengths);
  solver.init();
  solver.addSource(nodes[source]);
  if (!solver.checkedStart())
    throw Failure("unsupported_input", "A negative cycle is reachable from the source after normalization; finite shortest paths are undefined");
  json::array rows;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    auto distance = solver.dist(nodes[v]);
    if (distance && cutoff && *distance > *cutoff) distance.reset();
    json::object row{{"vertex", id_json(graph.external_id(v))}};
    if (distance) exact_field(row, "distance", *distance);
    else row["distance"] = nullptr;
    if (predecessors) {
      const auto parent = solver.predNode(nodes[v]);
      row["predecessor"] = !distance || v == source || parent == lemon::INVALID
          ? json::value(nullptr) : id_json(graph.external_id(original[parent]));
    }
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
          {"diagnostics", {{"solver", "lemon::BellmanFord::checkedStart"},
                           {"arithmetic", "exact_rational_over_native_binary64_edge_values"},
                           {"display_policy", "distance_exact is authoritative; rounded displays are marked; out-of-range numbers use a rational object"},
                           {"negative_cycles", "reject source-reachable cycles after normalization"},
                           {"self_loops", "discard"}, {"parallel_edges", "minimum_length"},
                           {"cutoff", "filter final distances after the complete solve"}}}};
}

std::vector<std::int64_t> lemon_flow(std::size_t n, const std::vector<IntegerFlowArc>& input,
    VertexIndex source, VertexIndex sink, const std::string& backend, Work& work) {
  if (n > 200000 || input.size() > 1000000)
    throw Failure("unsupported_input", "LEMON flow allows at most200000 split nodes and1000000 normalized arcs");
  using G = lemon::ListDigraph;
  G graph;
  std::vector<G::Node> nodes;
  for (std::size_t v = 0; v < n; ++v) { work.tick(); nodes.push_back(graph.addNode()); }
  G::ArcMap<std::int64_t> capacity(graph);
  std::vector<G::Arc> arcs;
  for (const auto& arc : input) {
    work.tick(); const auto edge = graph.addArc(nodes.at(arc.source), nodes.at(arc.target));
    capacity[edge] = arc.capacity; arcs.push_back(edge);
  }
  std::vector<std::int64_t> result;
  if (backend == "lemon-push-relabel") {
    lemon::Preflow<G, decltype(capacity)> solver(graph, capacity, nodes.at(source), nodes.at(sink));
    solver.run();
    for (const auto arc : arcs) { work.tick(); result.push_back(solver.flow(arc)); }
  } else {
    lemon::EdmondsKarp<G, decltype(capacity)> solver(graph, capacity, nodes.at(source), nodes.at(sink));
    solver.run();
    for (const auto arc : arcs) { work.tick(); result.push_back(solver.flow(arc)); }
  }
  return result;
}
}  // namespace graphmine::runtime
