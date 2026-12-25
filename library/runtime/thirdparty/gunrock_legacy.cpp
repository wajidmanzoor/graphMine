#include "gunrock_legacy.hpp"
#include "verified_components.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <map>

#include "isolated_gpu.hpp"

namespace graphmine::runtime {
bool gunrock_legacy_compiled() noexcept { return true; }

namespace {
namespace wire = graphmine_gunrock_legacy;

void verify(bool ok, const char* reason) {
  if (!ok) throw Failure("correctness_mismatch", reason);
}

std::vector<double> call(const WeightedGraph& graph, int device, std::uint64_t steps, Work& work) {
  using namespace detail::isolated;
  const bool rank = steps != 0;
  const char* op = rank ? "salsa" : "cc";
  const char* pin = rank ? wire::salsa_pin : wire::cc_pin;
  const auto n = graph.rows.size();
  std::size_t m = 0;
  for (const auto& row : graph.rows) m += row.size();
  if (rank && (n < 2 || n > wire::max_vertices || m < n || m > wire::max_arcs ||
               steps > wire::max_iterations))
    throw Failure("unsupported_input", "Gunrock SALSA requires 2..128 vertices, n..4096 normalized arcs and 1..4096 steps");
  if (!rank && (n < 2 || n > wire::max_cc_vertices || m < 1 || m > wire::max_cc_arcs))
    throw Failure("unsupported_input", "Gunrock CC requires 2..2048 vertices and 1..131072 normalized arcs");
  work.tick(n + m);
  if (rank) work.tick_product({steps, m, 2});
  TempDirectory temp;
  const auto request = temp.path / "request", response = temp.path / "response";
  {
    std::ofstream out(request);
    out << wire::version << ' ' << pin << ' ' << op << ' ' << n << ' ' << m << ' ' << steps << '\n';
    for (VertexIndex u = 0; u < n; ++u)
      for (const auto& arc : graph.rows[u]) out << u << ' ' << arc.target << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write legacy Gunrock request");
  }
  invoke_gpu_worker("gunrock-legacy", gunrock_legacy_compiled, device, temp, work);
  std::error_code ec;
  if (fs::file_size(response, ec) > 512 + n * 64 || ec)
    throw Failure("backend_failure", "Missing or oversized legacy Gunrock response");
  std::ifstream in(response);
  std::string source, operation, extra;
  std::size_t count, iterations;
  int version;
  if (!(in >> version >> source >> operation >> count >> iterations) || version != wire::version ||
      source != pin || operation != op || count != n || steps != iterations)
    throw Failure("backend_failure", "Invalid legacy Gunrock response header");
  std::vector<double> result(rank ? 2 * n : n);
  for (auto& value : result)
    verify(bool(in >> value) && std::isfinite(value) && value >= 0,
           "Invalid legacy Gunrock value");
  verify(!(in >> extra), "Unexpected legacy Gunrock result length");
  return result;
}

// Uniform starts conserve each role's initial mass in each bipartite component.
// At stationarity the mass within each side is proportional to degree. Use this
// identity only as a certificate. Always return the upstream vectors unchanged.
long double certificate(const WeightedGraph& graph, const std::vector<double>& scores, Work& work) {
  const auto n = graph.rows.size();
  std::vector<std::vector<VertexIndex>> neighbors(2 * n);
  for (VertexIndex u = 0; u < n; ++u) {
    for (const auto& arc : graph.rows[u]) {
      neighbors[u].push_back(n + arc.target);
      neighbors[n + arc.target].push_back(u);
    }
  }
  std::size_t active[2]{};
  for (VertexIndex v = 0; v < 2 * n; ++v)
    if (!neighbors[v].empty()) ++active[v / n];
  std::vector<bool> seen(2 * n);
  long double error[2]{};
  for (VertexIndex start = 0; start < 2 * n; ++start) {
    if (neighbors[start].empty()) {
      verify(scores[start] == 0, "SALSA returned mass for an inactive role");
      continue;
    }
    if (seen[start]) continue;
    seen[start] = true;
    std::vector<VertexIndex> component{start};
    std::size_t count[2]{}, arcs = 0;
    for (std::size_t i = 0; i < component.size(); ++i) {
      const auto u = component[i];
      ++count[u / n];
      if (u < n) arcs += neighbors[u].size();
      for (const auto v : neighbors[u]) {
        work.tick();
        if (seen[v]) continue;
        seen[v] = true;
        component.push_back(v);
      }
    }
    for (const auto u : component) {
      const auto side = u / n;
      const auto mass = static_cast<long double>(count[side]) / active[side];
      error[side] += std::abs(scores[u] - mass * neighbors[u].size() / arcs);
    }
  }
  return std::max(error[0], error[1]);
}
}  // namespace

std::vector<std::vector<VertexIndex>> gunrock_components(const WeightedGraph& input, int device,
                                                         Work& work) {
  const auto labels = call(input, device, 0, work);
  return verified_components(input, labels, work, labels.size() - 1);
}

json::object gunrock_salsa(const Graph& graph, const json::object& args, const std::string&,
                           int device, Work& work) {
  fields(args, {"tolerance", "max_iterations"});
  const double tolerance = args.contains("tolerance") ? number(args.at("tolerance"), "tolerance") : 1e-9;
  const auto steps = args.contains("max_iterations") ? uint(args.at("max_iterations"), "max_iterations") : 512;
  require(tolerance >= 1e-12 && tolerance <= 1e-5, "SALSA requires tolerance in [1e-12,1e-5]");
  require(steps >= 1 && steps <= wire::max_iterations, "SALSA requires max_iterations in [1,4096]");
  const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
  const auto n = input.rows.size();
  work.output(2 * n);
  const auto scores = call(input, device, steps, work);
  const auto error = certificate(input, scores, work);
  if (error > tolerance)
    throw Failure("convergence_failure", "SALSA did not reach the requested stationary-score tolerance");
  auto rows = [&](std::size_t offset) {
    json::array table;
    for (VertexIndex v = 0; v < n; ++v)
      table.push_back(json::object{{"vertex", id_json(graph.external_id(v))},
                                   {"score", scores[offset + v]}});
    return table;
  };
  auto port = [](const json::array& table) {
    auto value = result_port("vertex_scores", table);
    value["score_field"] = "score";
    return value;
  };
  const auto hubs = rows(0), authorities = rows(n);
  return {{"parameters", {{"tolerance", tolerance}, {"max_iterations", steps}}},
          {"quality", "numerical"}, {"complete", true},
          {"result", {{"hubs", hubs}, {"authorities", authorities}, {"converged", true}}},
          {"ports", {{"hubs", port(hubs)}, {"authorities", port(authorities)}}},
          {"diagnostics", {{"solver", "gunrock::app::salsa::SALSAEnactor::Enact"},
                           {"iterations", steps}, {"max_stationary_l1_error", static_cast<double>(error)},
                           {"initialization", "Uniform over active vertices in each role"}}}};
}
}  // namespace graphmine::runtime
