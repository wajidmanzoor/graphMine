#include <climits>
#include <algorithm>
#include <cmath>
#include <map>
#include <set>
#include <tuple>
#include <lemon/bellman_ford.h>
#include <lemon/connectivity.h>
#include <lemon/cost_scaling.h>
#include <lemon/edmonds_karp.h>
#include <lemon/euler.h>
#include <lemon/gomory_hu.h>
#include <lemon/howard_mmc.h>
#include <lemon/karp_mmc.h>
#include <lemon/min_cost_arborescence.h>
#include <lemon/nagamochi_ibaraki.h>
#include <lemon/network_simplex.h>
#include <lemon/preflow.h>
#include <lemon/list_graph.h>
#include <lemon/suurballe.h>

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
namespace {
using I = std::int64_t;
using DG = lemon::ListDigraph;
using UG = lemon::ListGraph;
using Ends = std::pair<VertexIndex, VertexIndex>;
void supported(bool condition, const char* message) {
  if (!condition) throw Failure("unsupported_input", message);
}
std::string option(const json::object& args, const char* key, const char* fallback) {
  return args.contains(key) ? string(args.at(key), key) : fallback;
}
I integer(double value) {
  supported(std::isfinite(value) && std::trunc(value) == value && std::abs(value) <= 1000000,
            "LEMON capacities/costs require integers with absolute value at most 1000000");
  return static_cast<I>(value);
}
json::object output(const json::object& args, json::object data, json::object ports,
                    const char* solver) {
  return {{"parameters", args}, {"result", data}, {"ports", ports}, {"complete", true},
          {"quality", "exact"}, {"diagnostics", {{"solver", solver},
          {"upstream", "unchanged pinned LEMON"}}}};
}
json::object canonical(const Graph& original, json::array edges, bool directed) {
  json::array vertices;
  for (VertexIndex v = 0; v < original.vertex_count(); ++v)
    vertices.push_back(json::object{{"id", id_json(original.external_id(v))}});
  return {{"graph", {{"id", "lemon-result"}, {"directed", directed},
                     {"allows_self_loops", false}, {"allows_parallel_edges", false}}},
          {"vertices", vertices}, {"edges", edges}};
}
json::object edge_row(const Graph& graph, VertexIndex u, VertexIndex v) {
  return {{"source", id_json(graph.external_id(u))}, {"target", id_json(graph.external_id(v))}};
}
std::set<Ends> topology(const Graph& graph, Work& work) {
  std::set<Ends> edges;
  for (const auto& e : graph.canonical().edges) {
    work.tick(); auto u = graph.dense_index(e.source), v = graph.dense_index(e.target);
    if (u == v) continue;
    if (!graph.directed() && u > v) std::swap(u, v);
    edges.emplace(u, v);
  }
  return edges;
}

json::object euler(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"mode", "source"});
  const auto mode = option(args, "mode", "path");
  supported(mode == "path" || mode == "circuit", "LEMON supports Eulerian path/circuit; eulerize augmentation is unavailable");
  const auto n = graph.vertex_count(); require(n > 0, "Eulerian traversal requires a nonempty graph");
  const auto edges = topology(graph, work);
  std::vector<I> in(n), out(n);
  for (const auto [u, v] : edges) { ++out[u]; ++in[v]; if (!graph.directed()) { ++out[v]; ++in[u]; } }
  const bool explicit_source = args.contains("source") && !args.at("source").is_null();
  VertexIndex start = explicit_source ? graph.dense_index(external_id(args.at("source"))) : 0, finish = start;
  std::vector<VertexIndex> positive, negative;
  for (VertexIndex v = 0; v < n; ++v) {
    require(n == 1 || in[v] + out[v] > 0, "Eulerian connectivity excludes isolated vertices");
    if (graph.directed()) {
      require(std::abs(out[v] - in[v]) <= 1, "Eulerian degree conditions are not satisfied");
      if (out[v] > in[v]) positive.push_back(v);
      if (out[v] < in[v]) negative.push_back(v);
    } else if (out[v] % 2) positive.push_back(v);
  }
  const bool open = !positive.empty();
  if (graph.directed()) {
    require((positive.empty() && negative.empty()) || (positive.size() == 1 && negative.size() == 1), "Eulerian degree conditions are not satisfied");
    if (open) { require(!explicit_source || start == positive[0], "Source must be the Eulerian path start"); start = positive[0]; finish = negative[0]; }
  } else {
    require(positive.empty() || positive.size() == 2, "Eulerian degree conditions are not satisfied");
    if (open) { require(!explicit_source || start == positive[0] || start == positive[1], "Source must be an odd-degree endpoint"); if (!explicit_source) start = positive[0]; finish = positive[0] == start ? positive[1] : positive[0]; }
  }
  require(mode != "circuit" || !open, "Eulerian circuit requires balanced degrees");
  std::vector<std::tuple<VertexIndex, VertexIndex, bool>> route;
  if (graph.directed()) {
    DG g; std::vector<DG::Node> nodes; DG::NodeMap<VertexIndex> ids(g);
    for (VertexIndex v = 0; v < n; ++v) { nodes.push_back(g.addNode()); ids[nodes.back()] = v; }
    for (auto [u, v] : edges) g.addArc(nodes[u], nodes[v]);
    DG::Arc extra = lemon::INVALID; if (open) extra = g.addArc(nodes[finish], nodes[start]);
    for (lemon::DiEulerIt<DG> it(g, nodes[start]); it != lemon::INVALID; ++it) {
      work.tick(); DG::Arc a = it; route.emplace_back(ids[g.source(a)], ids[g.target(a)], a == extra);
    }
  } else {
    UG g; std::vector<UG::Node> nodes; UG::NodeMap<VertexIndex> ids(g);
    for (VertexIndex v = 0; v < n; ++v) { nodes.push_back(g.addNode()); ids[nodes.back()] = v; }
    for (auto [u, v] : edges) g.addEdge(nodes[u], nodes[v]);
    UG::Edge extra = lemon::INVALID; if (open) extra = g.addEdge(nodes[finish], nodes[start]);
    for (lemon::EulerIt<UG> it(g, nodes[start]); it != lemon::INVALID; ++it) {
      work.tick(); UG::Arc a = it; UG::Edge e = it;
      route.emplace_back(ids[g.source(a)], ids[g.target(a)], e == extra);
    }
  }
  require(route.size() == edges.size() + (open ? 1 : 0), "Eulerian input must be connected");
  if (open) {
    const auto extra = std::find_if(route.begin(), route.end(), [](const auto& row) { return std::get<2>(row); });
    supported(extra != route.end(), "LEMON Eulerian augmentation edge is missing");
    std::rotate(route.begin(), extra + 1, route.end()); route.pop_back();
    if (!route.empty() && std::get<0>(route.front()) != start && !graph.directed()) {
      std::reverse(route.begin(), route.end()); for (auto& [u, v, fake] : route) std::swap(u, v);
    }
  }
  json::array rows; VertexIndex previous = start;
  for (auto [u, v, fake] : route) { supported(!fake && u == previous, "LEMON Eulerian path is discontinuous"); rows.push_back(edge_row(graph, u, v)); previous = v; }
  work.output(rows.size());
  return output(args, {{"edges", rows}}, {{"edges", result_port("table", rows)}}, graph.directed() ? "lemon::DiEulerIt" : "lemon::EulerIt");
}

json::object minimum_mean_cycle(const Graph& graph, const json::object& args,
                                const std::string& backend, Work& work) {
  fields(args, {"source"});
  require(!args.contains("source") || args.at("source").is_null(),
          "A minimum-mean cycle is a global optimum. Source witnesses require the detection profile");
  const auto n = graph.vertex_count();
  supported(n <= 512 && graph.edge_count() <= 32768,
            "LEMON minimum-mean cycles support up to 512 vertices and 32768 edges");
  const auto input = weighted_graph(graph, true, false, "min", "outgoing", work);
  DG g;
  std::vector<DG::Node> nodes;
  DG::NodeMap<VertexIndex> ids(g);
  DG::ArcMap<I> costs(g);
  for (VertexIndex v = 0; v < n; ++v) {
    nodes.push_back(g.addNode());
    ids[nodes.back()] = v;
  }
  // Both solvers perform integer comparisons of products of path costs
  // and lengths. A common power-of-two scale retains the original costs
  // exactly. The bounds keep even 2*n*n*max_scaled_cost below 2^50.
  constexpr I scale = 1024;
  for (VertexIndex u = 0; u < n; ++u) {
    for (const auto& arc : input.rows[u]) {
      work.tick();
      const auto scaled = scale * arc.weight;
      supported(std::abs(arc.weight) <= 1000000 && std::trunc(scaled) == scaled,
                "LEMON minimum-mean cycles require weights in [-1e6,1e6] on the 1/1024 grid");
      const auto a = g.addArc(nodes[u], nodes[arc.target]);
      costs[a] = static_cast<I>(scaled);
    }
  }
  const bool howard = backend == "lemon-howard-mmc";
  const auto name = howard ? "lemon::HowardMmc" : "lemon::KarpMmc";
  lemon::Path<DG> path;
  bool found = false;
  if (howard) {
    using Solver = lemon::HowardMmc<DG, decltype(costs)>;
    Solver solver(g, costs);
    solver.cycle(path);
    const auto status = solver.findCycleMean(10000);
    supported(status != Solver::ITERATION_LIMIT, "Howard reached its iteration limit without an exact result");
    found = status == Solver::OPTIMAL;
    if (found && !solver.findCycle()) throw Failure("correctness_mismatch", "Howard omitted the optimum cycle");
  } else {
    lemon::KarpMmc<DG, decltype(costs)> solver(g, costs);
    solver.cycle(path);
    found = solver.findCycleMean();
    if (found && !solver.findCycle()) throw Failure("correctness_mismatch", "Karp omitted the optimum cycle");
  }
  work.tick();
  if (!found) {
    if (!lemon::dag(g)) throw Failure("correctness_mismatch", "Missing minimum-mean cycle on cyclic input");
    work.output(2);
    return output(args, {{"detected", false}, {"minimum_mean", nullptr}},
                  {{"detected", result_port("scalar", false)}, {"minimum_mean", result_port("scalar", nullptr)}}, name);
  }

  const I length = path.length();
  if (length < 2 || length > static_cast<I>(n))
    throw Failure("correctness_mismatch", "Invalid minimum-mean cycle length");
  I total = 0;
  json::array rows;
  const auto first = g.source(path.front());
  auto current = first;
  std::set<VertexIndex> seen;
  for (lemon::Path<DG>::ArcIt a(path); a != lemon::INVALID; ++a) {
    work.tick();
    if (current != g.source(a) || !seen.insert(ids[current]).second)
      throw Failure("correctness_mismatch", "Expected a simple contiguous cycle");
    total += costs[a];
    rows.push_back(json::object{{"position", rows.size()}, {"vertex", id_json(graph.external_id(ids[current]))}});
    current = g.target(a);
  }
  if (current != first) throw Failure("correctness_mismatch", "Minimum-mean cycle is open");
  rows.push_back(json::object{{"position", rows.size()}, {"vertex", id_json(graph.external_id(ids[first]))}});

  // The witness attains total/length. A strictly better cycle would
  // have negative cost after subtracting that mean from every edge.
  DG::ArcMap<Distance> shifted(g);
  for (DG::ArcIt a(g); a != lemon::INVALID; ++a) shifted[a] = Exact(costs[a] * length - total);
  using Check = lemon::BellmanFord<DG, decltype(shifted)>::SetOperationTraits<ExactOperations>::Create;
  WorkScope scope(work);
  Check check(g, shifted);
  check.init();
  for (const auto node : nodes) check.addSource(node);
  if (!check.checkedStart()) throw Failure("correctness_mismatch", "Cycle failed the minimum-mean optimality check");

  work.output(rows.size() + 2);
  const bool negative = total < 0;
  json::object data{{"detected", negative}, {"cycle", rows}};
  exact_field(data, "minimum_mean", Exact(total) / (scale * length));
  auto result = output(args, data, {{"detected", result_port("scalar", negative)},
                                   {"cycle", result_port("table", rows)},
                                   {"minimum_mean", result_port("scalar", data.at("minimum_mean"))}}, name);
  result.at("diagnostics").as_object()["optimality"] = "Closed cycle and no negative cycle after exact mean subtraction";
  return result;
}

json::object negative_cycle(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"source"}); const auto input = weighted_graph(graph, true, false, "min", "outgoing", work);
  DG g; std::vector<DG::Node> nodes; DG::NodeMap<VertexIndex> ids(g); DG::ArcMap<Distance> costs(g);
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) { nodes.push_back(g.addNode()); ids[nodes.back()] = v; }
  for (VertexIndex u = 0; u < input.rows.size(); ++u) for (const auto& a : input.rows[u]) costs[g.addArc(nodes[u], nodes[a.target])] = Exact(a.weight);
  using Solver = lemon::BellmanFord<DG, decltype(costs)>::SetOperationTraits<ExactOperations>::Create;
  WorkScope scope(work); Solver solver(g, costs); solver.init();
  for (auto node : nodes) solver.addSource(node);
  const bool detected = !solver.checkedStart(); json::object data{{"detected", detected}}, ports{{"detected", result_port("scalar", detected)}};
  if (args.contains("source") && !args.at("source").is_null()) {
    const auto source = graph.dense_index(external_id(args.at("source")));
    if (detected) {
      solver.init(); solver.addSource(nodes[source]);
      require(!solver.checkedStart(), "No negative cycle is reachable from the requested source");
      auto path = solver.negativeCycle(); json::array rows; Exact total = 0;
      supported(path.length() > 0, "LEMON negative cycle witness is missing");
      rows.push_back(json::object{{"position", 0}, {"vertex", id_json(graph.external_id(ids[g.source(path.front())]))}});
      for (lemon::Path<DG>::ArcIt a(path); a != lemon::INVALID; ++a) {
        work.tick(); total += *costs[a]; rows.push_back(json::object{{"position", rows.size()}, {"vertex", id_json(graph.external_id(ids[g.target(a)]))}});
      }
      supported(total < 0 && g.source(path.front()) == g.target(path.back()), "LEMON negative-cycle certificate is invalid");
      work.output(rows.size()); data["cycle"] = rows; ports["cycle"] = result_port("table", rows);
    }
  }
  return output(args, data, ports, "lemon::BellmanFord::checkedStart/negativeCycle");
}

json::object disjoint(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"source", "target", "mode"}, {"source", "target"});
  const auto s = graph.dense_index(external_id(args.at("source"))), t = graph.dense_index(external_id(args.at("target")));
  require(s != t, "Disjoint paths require distinct endpoints"); const auto mode = option(args, "mode", "vertex");
  require(mode == "edge" || mode == "vertex", "Unknown disjoint path mode");
  const bool split = mode == "vertex"; DG g; DG::ArcMap<I> lengths(g); DG::NodeMap<VertexIndex> ids(g);
  std::vector<DG::Node> in, out;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) { auto node = g.addNode(); ids[node] = v; in.push_back(node); if (split && v != s && v != t) { auto second = g.addNode(); ids[second] = v; out.push_back(second); lengths[g.addArc(node, second)] = 0; } else out.push_back(node); }
  for (const auto [u, v] : topology(graph, work)) { lengths[g.addArc(out[u], in[v])] = 1; if (!graph.directed()) lengths[g.addArc(out[v], in[u])] = 1; }
  work.tick_product({graph.vertex_count() + 1, graph.edge_count() + 1});
  lemon::Suurballe<DG, decltype(lengths)> solver(g, lengths);
  solver.run(out[s], in[t], static_cast<int>(graph.vertex_count()));
  json::array paths; std::set<VertexIndex> used_vertices; std::set<Ends> used_edges;
  for (int i = 0; i < solver.pathNum(); ++i) {
    json::array vertices{id_json(graph.external_id(s))}; VertexIndex previous = s; std::set<VertexIndex> seen{s};
    for (lemon::Path<DG>::ArcIt a(solver.path(i)); a != lemon::INVALID; ++a) {
      work.tick(); const auto v = ids[g.target(a)]; if (v == previous) continue;
      supported(seen.insert(v).second, "LEMON returned a nonsimple path");
      if (split && v != t) supported(used_vertices.insert(v).second, "LEMON vertex-disjoint certificate is invalid");
      Ends edge{previous, v}; if (!graph.directed() && edge.first > edge.second) std::swap(edge.first, edge.second);
      supported(used_edges.insert(edge).second, "LEMON edge-disjoint certificate is invalid");
      vertices.push_back(id_json(graph.external_id(v))); previous = v;
    }
    supported(previous == t, "LEMON path does not reach the target"); work.output(vertices.size()); paths.push_back(json::object{{"vertices", vertices}});
  }
  return output(args, {{"paths", paths}, {"count", paths.size()}}, {{"paths", result_port("path_set", paths)}, {"count", result_port("scalar", paths.size())}}, "lemon::Suurballe::run");
}

std::map<Ends, I> capacities(const Graph& graph, bool weighted, Work& work) {
  require(!graph.directed(), "LEMON cut trees and global cuts require undirected input"); std::map<Ends, I> edges; I total = 0;
  for (const auto& e : graph.canonical().edges) {
    work.tick(); auto u = graph.dense_index(e.source), v = graph.dense_index(e.target); if (u == v) continue; if (u > v) std::swap(u, v);
    const I w = weighted ? integer(e.weight.value_or(1)) : 1; require(w >= 0, "Cut capacities must be nonnegative");
    total += w; supported(total < (I(1) << 40), "LEMON total capacity exceeds 2^40");
    if (weighted) edges[{u, v}] += w; else edges[{u, v}] = 1;
  }
  return edges;
}
json::object cuts(const Graph& graph, const json::object& args, bool tree, Work& work) {
  if (tree) fields(args, {}); else fields(args, {"mode", "weight_mode"});
  const auto weight_mode = option(args, "weight_mode", "unweighted");
  require(weight_mode == "unweighted" || weight_mode == "edge_weight", "Unknown weight_mode");
  if (!tree) supported(option(args, "mode", "edge") == "edge", "LEMON Nagamochi-Ibaraki supports edge cuts only");
  require(graph.vertex_count() >= (tree ? 1 : 2), "Cut input has too few vertices");
  const auto input = capacities(graph, tree || weight_mode == "edge_weight", work);
  UG g; std::vector<UG::Node> nodes; UG::NodeMap<VertexIndex> ids(g); UG::EdgeMap<I> weights(g);
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) { nodes.push_back(g.addNode()); ids[nodes.back()] = v; }
  for (auto [ends, weight] : input) weights[g.addEdge(nodes[ends.first], nodes[ends.second])] = weight;
  work.tick_product({graph.vertex_count(), input.size() + 1});
  if (tree) {
    lemon::GomoryHu<UG, decltype(weights)> solver(g, weights); solver.run(); json::array edges;
    for (VertexIndex v = 0; v < nodes.size(); ++v) { const auto parent = solver.predNode(nodes[v]); if (parent == lemon::INVALID) continue; auto row = edge_row(graph, v, ids[parent]); row["id"] = edges.size(); row["weight"] = solver.predValue(nodes[v]); edges.push_back(row); }
    work.output(nodes.size() + edges.size()); const auto data = canonical(graph, edges, false);
    return output(args, {{"tree", data}}, {{"tree", result_port("graph", data)}}, "lemon::GomoryHu::run");
  }
  require(lemon::connected(g), "Global minimum cut requires connected input");
  lemon::NagamochiIbaraki<UG, decltype(weights)> solver(g, weights); solver.run(); UG::NodeMap<bool> side(g); const I value = solver.minCutMap(side);
  json::array left, right; I certificate = 0;
  for (VertexIndex v = 0; v < nodes.size(); ++v) (side[nodes[v]] ? right : left).push_back(id_json(graph.external_id(v)));
  for (auto [ends, weight] : input) if (side[nodes[ends.first]] != side[nodes[ends.second]]) certificate += weight;
  supported(certificate == value && !left.empty() && !right.empty(), "LEMON global-cut certificate is invalid");
  json::array groups{json::object{{"group", 0}, {"vertices", left}}, json::object{{"group", 1}, {"vertices", right}}}; work.output(nodes.size());
  return output(args, {{"value", value}, {"groups", groups}}, {{"value", result_port("scalar", value)}, {"groups", result_port("vertex_groups", groups)}}, "lemon::NagamochiIbaraki::run");
}

json::object arborescence(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"objective"}); require(graph.directed(), "Arborescence requires directed input");
  const auto objective = option(args, "objective", "minimum"); require(objective == "minimum" || objective == "maximum", "Unknown arborescence objective"); const bool maximum = objective == "maximum";
  require(graph.vertex_count() > 0, "Arborescence requires a nonempty graph");
  supported(graph.vertex_count() <= 256 && graph.edge_count() <= 4096, "LEMON all-root arborescence supports at most256 vertices/4096 input edges");
  const auto input = weighted_graph(graph, true, false, maximum ? "max" : "min", "outgoing", work);
  DG g; std::vector<DG::Node> nodes; DG::NodeMap<VertexIndex> ids(g); DG::ArcMap<Exact> costs(g); std::vector<DG::Arc> arcs;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) { nodes.push_back(g.addNode()); ids[nodes.back()] = v; }
  for (VertexIndex u = 0; u < input.rows.size(); ++u) for (const auto& a : input.rows[u]) { auto arc = g.addArc(nodes[u], nodes[a.target]); arcs.push_back(arc); costs[arc] = maximum ? Exact(-Exact(a.weight)) : Exact(a.weight); }
  std::optional<Exact> best; std::vector<DG::Arc> chosen;
  // The public contract chooses the root. Evaluate each root with the original
  // fixed-root solver, retaining the best complete result (not a fixed-root substitute).
  for (const auto root : nodes) {
    work.tick_product({nodes.size() + 1, arcs.size() + 1});
    lemon::MinCostArborescence<DG, decltype(costs)> solver(g, costs); solver.run(root);
    if (!std::all_of(nodes.begin(), nodes.end(), [&](auto node) { return solver.reached(node); })) continue;
    const Exact value = solver.arborescenceCost();
    if (!best || value < *best) { best = value; chosen.clear(); for (auto arc : arcs) if (solver.arborescence(arc)) chosen.push_back(arc); }
  }
  require(best.has_value(), "No spanning arborescence exists"); supported(chosen.size() + 1 == nodes.size(), "LEMON arborescence edge count is invalid");
  json::array edges; for (auto arc : chosen) { auto row = edge_row(graph, ids[g.source(arc)], ids[g.target(arc)]); row["id"] = edges.size(); row["weight"] = display_number(maximum ? Exact(-costs[arc]) : costs[arc]); edges.push_back(row); }
  const auto data = canonical(graph, edges, true); const Exact weight = maximum ? Exact(-*best) : *best; json::object result{{"graph", data}}; exact_field(result, "weight", weight); work.output(nodes.size() + edges.size());
  return output(args, result, {{"graph", result_port("graph", data)}, {"weight", result_port("scalar", display_number(weight))}}, "lemon::MinCostArborescence::run (all roots)");
}

json::object min_cost(const Graph& graph, const json::object& args, const std::string& backend, Work& work) {
  fields(args, {"demands"}, {"demands"}); require(graph.directed(), "Minimum-cost flow requires directed input");
  require(args.at("demands").is_array(), "demands must be an array");
  DG g; std::vector<DG::Node> nodes; DG::ArcMap<I> capacity(g), cost(g); DG::NodeMap<I> supply(g, 0); std::vector<I> demand(graph.vertex_count()); std::set<VertexIndex> supplied;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) nodes.push_back(g.addNode());
  I sum = 0;
  for (const auto& value : args.at("demands").as_array()) { const auto row = object(value, "demand"); fields(row, {"vertex", "value"}, {"vertex", "value"}); const auto v = graph.dense_index(external_id(row.at("vertex"))); require(supplied.insert(v).second, "Duplicate demand vertex"); require(row.at("value").is_int64() || row.at("value").is_uint64(), "Demands must be integers"); demand[v] = integer(number(row.at("value"), "demand")); supply[nodes[v]] = -demand[v]; sum += demand[v]; }
  require(supplied.size() == nodes.size() && sum == 0, "Demands must cover every vertex and sum to zero");
  std::set<Ends> seen; std::vector<std::tuple<DG::Arc, VertexIndex, VertexIndex>> arcs; long double cost_bound = 0;
  for (const auto& e : graph.canonical().edges) {
    work.tick(); const auto u = graph.dense_index(e.source), v = graph.dense_index(e.target); if (u == v) continue;
    require(seen.emplace(u, v).second, "Minimum-cost flow rejects parallel arcs"); I cap = 1;
    if (const auto entry = e.attributes.find("capacity"); entry != e.attributes.end()) { const auto* value = std::get_if<I>(&entry->second.value()); require(value != nullptr && *value >= 0, "Capacities must be nonnegative integers"); cap = integer(static_cast<double>(*value)); }
    const I c = integer(e.weight.value_or(1)); cost_bound += static_cast<long double>(cap) * std::abs(c);
    supported(cost_bound < (I(1) << 50), "LEMON flow objective bound exceeds 2^50"); auto arc = g.addArc(nodes[u], nodes[v]); capacity[arc] = cap; cost[arc] = c; arcs.emplace_back(arc, u, v);
  }
  work.tick_product({nodes.size() + 1, arcs.size() + 1}); std::vector<I> flow;
  if (backend == "lemon-cost-scaling") {
    lemon::CostScaling<DG, I, I> solver(g); const auto status = solver.upperMap(capacity).costMap(cost).supplyMap(supply).run();
    require(status == decltype(solver)::OPTIMAL, status == decltype(solver)::INFEASIBLE ? "Minimum-cost flow is infeasible" : "Minimum-cost flow is unbounded");
    for (const auto& [arc, u, v] : arcs) flow.push_back(solver.flow(arc));
  } else {
    lemon::NetworkSimplex<DG, I, I> solver(g); const auto status = solver.upperMap(capacity).costMap(cost).supplyMap(supply).run();
    require(status == decltype(solver)::OPTIMAL, status == decltype(solver)::INFEASIBLE ? "Minimum-cost flow is infeasible" : "Minimum-cost flow is unbounded");
    for (const auto& [arc, u, v] : arcs) flow.push_back(solver.flow(arc));
  }
  json::array rows; std::vector<I> balance(nodes.size()); I total = 0;
  for (std::size_t i = 0; i < arcs.size(); ++i) { auto [arc, u, v] = arcs[i]; const I amount = flow[i]; supported(amount >= 0 && amount <= capacity[arc], "LEMON flow violates capacity"); balance[u] -= amount; balance[v] += amount; total += amount * cost[arc]; auto row = edge_row(graph, u, v); row["flow"] = amount; rows.push_back(row); }
  supported(balance == demand, "LEMON flow violates demand conservation"); work.output(rows.size());
  return output(args, {{"cost", total}, {"flows", rows}}, {{"cost", result_port("scalar", total)}, {"flows", result_port("table", rows)}}, backend == "lemon-cost-scaling" ? "lemon::CostScaling::run" : "lemon::NetworkSimplex::run");
}
}  // namespace

json::object lemon_extension(const std::string& problem, const Graph& graph,
                             const json::object& args, const std::string& backend, Work& work) {
  supported(graph.vertex_count() <= 10000 && graph.edge_count() <= 100000,
            "LEMON extension profiles support at most10000 vertices/100000 input edges");
  if (problem == "eulerian-path") return euler(graph, args, work);
  if (problem == "negative-cycles-min-mean-cycle" && (backend == "lemon-karp-mmc" || backend == "lemon-howard-mmc"))
    return minimum_mean_cycle(graph, args, backend, work);
  if (problem == "negative-cycles-min-mean-cycle") return negative_cycle(graph, args, work);
  if (problem == "disjoint-paths") return disjoint(graph, args, work);
  if (problem == "global-min-cut") return cuts(graph, args, false, work);
  if (problem == "gomory-hu-tree") return cuts(graph, args, true, work);
  if (problem == "min-spanning-arborescence") return arborescence(graph, args, work);
  if (problem == "min-cost-flow") return min_cost(graph, args, backend, work);
  throw Failure("unsupported_input", "Unknown LEMON extension profile");
}
}  // namespace graphmine::runtime
