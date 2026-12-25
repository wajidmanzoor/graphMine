#include "ortools.hpp"

#include <algorithm>
#include <cmath>
#include <dlfcn.h>
#include <fstream>
#include <map>
#include <set>
#include <sstream>

#include "worker_process.hpp"

namespace graphmine::runtime {
bool ortools_compiled() noexcept { return true; }

namespace {
using namespace graphmine_ortools;
using I = std::int64_t;
using Pair = std::pair<VertexIndex, VertexIndex>;

void supported(bool ok, const char* message) {
  if (!ok) throw Failure("unsupported_input", message);
}

void checked(bool ok) {
  if (!ok) throw Failure("backend_failure", "Invalid OR-Tools worker response");
}

I bounded(double value) {
  supported(std::isfinite(value) && std::trunc(value) == value && std::abs(value) <= unit_limit,
            "OR-Tools requires integral lengths, costs, capacities and demands within +/-1000000");
  return static_cast<I>(value);
}

std::istringstream execute(const std::string& method, const std::string& payload, Work& work) {
  using namespace detail::isolated;
  TempDirectory temp;
  const auto request = temp.path / "request", response = temp.path / "response";
  {
    std::ofstream out(request);
    out << protocol << ' ' << pin << ' ' << method << ' ' << payload << std::endl;
    if (!out) throw Failure("backend_failure", "Cannot write OR-Tools request");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&ortools_compiled), &location) && location.dli_fname) {
      const auto dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {dir / "../libexec/graphmine", dir})
        if (fs::is_regular_file(candidate / "graphmine-worker-ortools")) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  work.tick(0);
  try {
    invoke_worker("ortools", {request.string(), response.string()}, options, temp, {}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
                  : error.code == StatusCode::backend_unavailable ? "backend_unavailable"
                                                                  : "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  checked(fs::file_size(response, error) <= 1024 * 1024 && !error);
  std::ifstream file(response);
  std::istringstream in{std::string(std::istreambuf_iterator<char>(file), {})};
  int version;
  std::string source, operation, status;
  checked(bool(in >> version >> source >> operation >> status) && version == protocol &&
          source == pin && operation == method);
  if (status == "INFEASIBLE" && method == "min_cost_flow")
    require(false, "Minimum-cost flow is infeasible");
  if (status == "DISCONNECTED" && method != "min_cost_flow")
    require(false, "TSP requires a connected graph");
  checked(status == "OK");
  return in;
}
}  // namespace

std::vector<std::size_t> ortools_assignment(const std::vector<I>& costs, std::size_t n,
                                            const std::string& objective, Work& work) {
  std::ostringstream request;
  request << n;
  for (const I cost : costs) request << ' ' << cost;
  work.tick_product({n, n, n});
  auto in = execute(objective, request.str(), work);
  std::vector<std::size_t> columns(n);
  std::vector<bool> used(n);
  for (auto& j : columns) {
    checked(bool(in >> j) && j < n && !used[j]);
    used[j] = true;
  }
  checked((in >> std::ws).eof());
  return columns;
}

json::object ortools_tsp(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"method", "cycle"});
  const auto method = args.contains("method") ? string(args.at("method"), "method") : "christofides";
  const bool cycle = boolean(args, "cycle", true);
  supported(method == "christofides" || method == "two_opt" || method == "guided_local_search",
            "OR-Tools route methods are christofides, two_opt and guided_local_search");
  const auto n = graph.vertex_count();
  supported(!graph.directed() && n >= 2 && n <= graphmine_ortools::max_order,
            "OR-Tools TSP requires 2..128 vertices and an undirected graph");
  std::map<Pair, I> lengths;
  for (const auto& e : graph.canonical().edges) {
    work.tick();
    auto u = graph.dense_index(e.source), v = graph.dense_index(e.target);
    if (u == v) continue;
    if (v < u) std::swap(u, v);
    const I w = bounded(e.weight.value_or(1));
    require(w >= 0, "TSP requires nonnegative lengths");
    auto [it, added] = lengths.emplace(Pair{u, v}, w);
    if (!added) it->second = std::min(w, it->second);
  }
  std::ostringstream request;
  request << n << ' ' << lengths.size() << ' ' << cycle;
  for (const auto& [uv, w] : lengths)
    request << ' ' << uv.first << ' ' << uv.second << ' ' << w;
  work.tick_product({n, n, n});
  auto in = execute(method, request.str(), work);
  std::size_t count;
  I expected;
  checked(bool(in >> expected >> count) && count >= n + cycle && count <= n * n + 1);
  work.output(count);
  json::array rows;
  std::vector<bool> visited(n);
  VertexIndex start = 0, previous = 0;
  I sum = 0;
  for (std::size_t i = 0; i < count; ++i) {
    VertexIndex v;
    checked(bool(in >> v) && v < n);
    visited[v] = true;
    if (i == 0) start = v;
    else {
      const auto it = lengths.find(std::minmax(previous, v));
      checked(it != lengths.end());
      sum += it->second;
    }
    rows.push_back(json::object{{"position", i}, {"vertex", id_json(graph.external_id(v))}});
    previous = v;
  }
  checked((in >> std::ws).eof() && cycle == (start == previous) && sum == expected &&
          std::find(visited.begin(), visited.end(), false) == visited.end());
  const char* solver = method == "christofides" ? "ChristofidesPathSolver::MINIMUM_WEIGHT_MATCHING"
      : method == "two_opt" ? "routing::Model GREEDY_DESCENT TwoOpt only"
                             : "routing::Model GUIDED_LOCAL_SEARCH (150 ms)";
  return {{"parameters", {{"method", method}, {"cycle", cycle}}},
          {"result", {{"route", rows}, {"weight", sum}}},
          {"ports", {{"route", result_port("table", rows)}, {"weight", result_port("scalar", sum)}}},
          {"complete", true}, {"quality", "approximate"},
          {"diagnostics", {{"solver", solver}, {"metric_closure", "OR-Tools all-pairs shortest paths"},
                           {"expanded_walk_cost_checked", true}}}};
}

json::object ortools_flow(const Graph& graph, const json::object& args, Work& work) {
  fields(args, {"demands"}, {"demands"});
  require(graph.directed(), "Minimum-cost flow requires directed input");
  require(args.at("demands").is_array(), "demands must be an array");
  const auto n = graph.vertex_count();
  supported(n > 0 && n <= graphmine_ortools::max_flow_nodes,
            "OR-Tools flow requires 1..4096 vertices");
  std::vector<I> demand(n), balance(n);
  std::set<VertexIndex> specified;
  I sum = 0;
  for (const auto& item : args.at("demands").as_array()) {
    const auto row = object(item, "demand");
    fields(row, {"vertex", "value"}, {"vertex", "value"});
    const auto v = graph.dense_index(external_id(row.at("vertex")));
    require(specified.insert(v).second, "Duplicate demand vertex");
    const auto& value = row.at("value");
    require(value.is_int64() || value.is_uint64(), "Demands must be integers");
    demand[v] = bounded(number(value, "demand"));
    sum += demand[v];
  }
  require(specified.size() == n && sum == 0, "Demands must cover every vertex and sum to zero");
  struct InputArc { VertexIndex u, v; I capacity, cost; };
  std::vector<InputArc> arcs;
  std::set<Pair> seen;
  I bound = 0;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u == v) continue;
    require(seen.emplace(u, v).second, "Minimum-cost flow rejects parallel arcs");
    supported(seen.size() <= graphmine_ortools::max_flow_arcs, "OR-Tools accepts at most 65536 arcs");
    I capacity = 1;
    if (const auto it = edge.attributes.find("capacity"); it != edge.attributes.end()) {
      const auto* c = std::get_if<I>(&it->second.value());
      require(c && *c >= 0, "Capacities must be nonnegative integers");
      capacity = bounded(static_cast<double>(*c));
    }
    const I cost = bounded(edge.weight.value_or(1));
    bound += capacity * std::abs(cost);
    supported(bound < graphmine_ortools::cost_limit, "OR-Tools requires sum(capacity * abs(cost)) < 2^50");
    arcs.push_back({u, v, capacity, cost});
  }
  std::ostringstream request;
  request << n << ' ' << arcs.size();
  for (const I value : demand) request << ' ' << value;
  for (const auto& arc : arcs)
    request << ' ' << arc.u << ' ' << arc.v << ' ' << arc.capacity << ' ' << arc.cost;
  work.tick_product({n + 1, arcs.size() + 1});
  work.output(arcs.size());
  auto in = execute("min_cost_flow", request.str(), work);
  I expected, total = 0;
  checked(bool(in >> expected));
  json::array rows;
  for (const auto& arc : arcs) {
    I amount;
    checked(bool(in >> amount) && amount >= 0 && amount <= arc.capacity);
    balance[arc.u] -= amount;
    balance[arc.v] += amount;
    total += amount * arc.cost;
    rows.push_back(json::object{{"source", id_json(graph.external_id(arc.u))},
                                {"target", id_json(graph.external_id(arc.v))}, {"flow", amount}});
  }
  checked((in >> std::ws).eof() && total == expected && balance == demand);
  return {{"parameters", args}, {"result", {{"cost", total}, {"flows", rows}}},
          {"ports", {{"cost", result_port("scalar", total)}, {"flows", result_port("table", rows)}}},
          {"complete", true}, {"quality", "exact"},
          {"diagnostics", {{"solver", "SimpleMinCostFlow::Solve (cost scaling)"},
                           {"flow_conservation_checked", true}}}};
}
}  // namespace graphmine::runtime
