#include <algorithm>
#include <fstream>
#include <set>
#include <sstream>
#include <vector>
#include "family_util.hpp"
#include "extension_worker.hpp"

namespace graphmine::runtime {
bool flowcutter_compiled() noexcept { return true; }

json::object flowcutter_decomposition(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"mode"});
  const auto mode = choice(args, "mode", "min_fill",
                           {"flowcutter", "min_degree", "min_shortcut", "min_fill", "chordal"});
  if (mode == "min_fill" || mode == "chordal")
    throw Failure("unsupported_input", "FlowCutter requires mode flowcutter, min_degree or min_shortcut");
  if (graph.directed() || graph.vertex_count() > 512 || graph.edge_count() > 10000)
    throw Failure("unsupported_input", "FlowCutter requires undirected input up to 512 vertices and 10000 edges");
  constexpr char pin[] = "7f94541b0119284ea9322d528cef420e041539b6";
  const int n = static_cast<int>(graph.vertex_count());
  std::set<std::pair<int, int>> arcs;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const int u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u == v) continue;
    arcs.emplace(u, v);
    arcs.emplace(v, u);
  }
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "arcs", response = temp.path / "decomposition";
  {
    std::ofstream input(request);
    input << pin << ' ' << mode << ' ' << n << ' ' << arcs.size() / 2 << '\n';
    for (const auto& [u, v] : arcs) input << u << ' ' << v << '\n';
    input.close();
    if (!input) throw Failure("backend_failure", "Cannot write FlowCutter request");
  }
  extension_worker::invoke("flowcutter", reinterpret_cast<const void*>(&flowcutter_compiled),
                           request, response, temp, work);
  // Parse the original PACE output. All external numbering in that format
  // starts at one and the header reports maximum bag size, including empty bags.
  auto check = [](bool ok) {
    if (!ok) throw Failure("backend_failure", "Invalid FlowCutter tree decomposition");
  };
  std::error_code error;
  check(std::filesystem::file_size(response, error) < 4 * 1024 * 1024 && !error);
  std::ifstream file(response);
  std::string digest, algorithm, symbol, td, line;
  int count, max_size, nodes;
  check((file >> digest >> algorithm >> symbol >> td >> count >> max_size >> nodes) &&
        digest == pin && algorithm == mode && symbol == "s" && td == "td" &&
        nodes == std::max(1, n) && count >= 1 && count <= 2 * nodes + 1 &&
        max_size > 0 && max_size <= nodes);
  std::getline(file, line);
  std::vector<std::vector<bool>> member(count, std::vector<bool>(nodes));
  std::vector<int> frequency(nodes), joins(nodes);
  int largest = 0;
  std::size_t occurrences = 0;
  json::array bags, tree;
  for (int i = 0; i < count; ++i) {
    check(static_cast<bool>(std::getline(file, line)));
    std::istringstream row(line);
    int index, v, size = 0;
    check((row >> symbol >> index) && symbol == "b" && index == i + 1);
    while (row >> v) {
      check(v >= 1 && v <= nodes && !member[i][v - 1]);
      member[i][v - 1] = true;
      ++frequency[v - 1];
      ++size;
    }
    check(row.eof());
    largest = std::max(largest, size);
    json::array ids;
    for (int u = 0; u < n; ++u)
      if (member[i][u]) ids.push_back(id_json(graph.external_id(u)));
    occurrences += ids.size();
    bags.push_back(json::object{{"group", i}, {"vertices", std::move(ids)}});
  }
  check(largest == max_size);
  // Prove that the bag graph is a tree. In a tree, k bags containing a
  // particular vertex induce a connected subtree exactly when they share k-1 edges.
  std::vector<std::vector<int>> adjacent(count);
  for (int i = 1; i < count; ++i) {
    int a, b;
    check((file >> a >> b) && a >= 1 && a <= count && b >= 1 && b <= count && a != b);
    --a;
    --b;
    adjacent[a].push_back(b);
    adjacent[b].push_back(a);
    for (int u = 0; u < nodes; ++u)
      if (member[a][u] && member[b][u]) ++joins[u];
    tree.push_back(json::object{{"source", a}, {"target", b}});
  }
  check(!(file >> symbol));
  std::vector<bool> visited(count);
  std::vector<int> todo{0};
  visited[0] = true;
  for (std::size_t i = 0; i < todo.size(); ++i)
    for (int j : adjacent[todo[i]]) if (!visited[j]) {
      visited[j] = true;
      todo.push_back(j);
    }
  check(todo.size() == static_cast<std::size_t>(count));
  for (int u = 0; u < nodes; ++u) check(joins[u] + 1 == frequency[u]);
  for (const auto& [u, v] : arcs) if (u < v) {
    work.tick();
    check(std::any_of(member.begin(), member.end(), [&](const auto& bag) { return bag[u] && bag[v]; }));
  }
  work.output(occurrences + bags.size() + tree.size());
  // An internal singleton represents empty input. Its only bag becomes empty.
  const int width = n ? largest - 1 : -1;
  auto result = output(args, {{"width", width}, {"bags", bags}, {"tree_edges", tree}},
                       {{"width", result_port("scalar", width)}, {"bags", result_port("vertex_groups", bags)},
                        {"tree_edges", result_port("table", tree)}}, true, "approximate");
  result["diagnostics"] = json::object{{"method", mode}, {"decomposition_verified", true},
                                      {"width_upper_bound", true}, {"optimality_certified", false},
                                      {"partition_rounds", mode == "flowcutter" ? 1 : 0}};
  return result;
}
}  // namespace graphmine::runtime
