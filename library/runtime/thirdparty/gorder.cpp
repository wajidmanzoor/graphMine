#include <algorithm>
#include <fstream>
#include <set>
#include "family_util.hpp"
#include "extension_worker.hpp"
#include "gorder.hpp"

namespace graphmine::runtime {
bool gorder_compiled() noexcept { return true; }

json::object gorder(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"method", "window"});
  if (!args.contains("method") || args.at("method") != "gorder")
    throw Failure("unsupported_input", "Gorder requires method=gorder");
  const auto window = args.contains("window") && !args.at("window").is_null()
                          ? uint(args.at("window"), "window") : 5;
  require(window >= 1 && window <= 4096, "Gorder window must be in 1..4096");
  if (graph.vertex_count() < 2 || graph.vertex_count() > 4096)
    throw Failure("unsupported_input", "Gorder requires 2..4096 vertices");
  const int n = static_cast<int>(graph.vertex_count());
  std::set<std::pair<int, int>> edges;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const int u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u != v) edges.emplace(std::min(u, v), std::max(u, v));
    if (edges.size() > 131072) throw Failure("unsupported_input", "Gorder supports 131072 simple edges");
  }
  work.output(2 * n);
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "edges", response = temp.path / "positions";
  {
    std::ofstream input(request);
    input << n << ' ' << edges.size() << ' ' << window << '\n';
    for (const auto& [u, v] : edges) input << u << ' ' << v << '\n';
    if (!input.flush()) throw Failure("backend_failure", "Cannot write Gorder request");
  }
  extension_worker::invoke("gorder", reinterpret_cast<const void*>(&gorder_compiled),
                           request, response, temp, work);
  std::ifstream output_file(response);
  std::string pin;
  if (!(output_file >> pin) || pin != "7ccdfe9315641525dd3e4c445b208ad010260dd6")
    throw Failure("backend_failure", "Missing Gorder solver identity");
  std::vector<int> initial(n), refined(n), position(n), order(n);
  std::vector<bool> seen_initial(n), seen_refined(n);
  for (int i = 0; i < n; ++i) {
    int a, b;
    if (!(output_file >> a >> b) || a < 0 || a >= n || b < 0 || b >= n ||
        seen_initial[a] || seen_refined[b])
      throw Failure("correctness_mismatch", "Gorder returned an invalid permutation");
    seen_initial[a] = seen_refined[b] = true;
    initial[i] = a;
    refined[i] = b;
  }
  std::string extra;
  if (output_file >> extra) throw Failure("correctness_mismatch", "Excess Gorder positions");
  json::array rows, mapping;
  for (int i = 0; i < n; ++i) {
    work.tick();
    position[i] = refined[initial[i]];
    order[position[i]] = i;
    mapping.push_back(json::object{{"vertex", id_json(graph.external_id(i))}, {"position", position[i]}});
  }
  for (int i = 0; i < n; ++i)
    rows.push_back(json::object{{"position", i}, {"vertex", id_json(graph.external_id(order[i]))}});
  int before = 0, after = 0;
  for (const auto& [u, v] : edges) {
    work.tick();
    before = std::max(before, v - u);
    after = std::max(after, std::abs(position[u] - position[v]));
  }
  auto result = output({{"method", "gorder"}, {"window", window}},
                       {{"ordering", rows}, {"mapping", mapping}, {"bandwidth_before", before},
                        {"bandwidth_after", after}, {"optimal", false}},
                       {{"ordering", result_port("table", rows)}, {"mapping", result_port("table", mapping)},
                        {"bandwidth", result_port("scalar", after)}}, true, "approximate");
  result["diagnostics"] = json::object{{"solver", "Graph::GorderGreedy"},
                                        {"initialization", "Graph::RCMOrder"},
                                        {"simple_edges", edges.size()}};
  return result;
}
}  // namespace graphmine::runtime
