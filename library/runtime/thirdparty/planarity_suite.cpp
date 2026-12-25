#include <fstream>
#include <set>
#include "family_util.hpp"
#include "extension_worker.hpp"
#include "planarity_suite_protocol.hpp"

namespace graphmine::runtime {
bool planarity_suite_compiled() noexcept { return true; }

json::object edge_addition_planarity(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  using namespace planarity_suite;
  fields(args, {"counterexample"});
  const bool witness = boolean(args, "counterexample", false);
  const auto n = graph.vertex_count();
  if (n > max_vertices || graph.edge_count() > max_edges)
    throw Failure("unsupported_input", "Planarity Suite allows up to 100000 vertices and 1000000 edges");
  using Pair = std::pair<VertexIndex, VertexIndex>;
  std::set<Pair> edges;
  for (const auto& e : graph.canonical().edges) {
    work.tick();
    auto u = graph.dense_index(e.source), v = graph.dense_index(e.target);
    if (u != v) edges.insert(std::minmax(u, v));
  }
  work.output(n + graph.edge_count());
  detail::isolated::TempDirectory temp;
  const auto input = temp.path / "edges", response = temp.path / "rotation";
  {
    std::ofstream request(input);
    request << pin << ' ' << n << ' ' << edges.size() << '\n';
    for (const auto& [u, v] : edges) request << u << ' ' << v << '\n';
    request.close();
    if (!request) throw Failure("backend_failure", "Cannot write planarity request");
  }
  extension_worker::invoke("planarity-suite", reinterpret_cast<const void*>(&planarity_suite_compiled),
                           input, response, temp, work);
  std::error_code error;
  if (std::filesystem::file_size(response, error) > 128 + 4 * n + 16 * edges.size() || error)
    throw Failure("backend_failure", "Missing or oversized planarity result");
  std::ifstream file(response);
  std::string digest;
  std::size_t count;
  int flag;
  if (!(file >> digest >> count >> flag) || digest != pin || count != n || (flag != 0 && flag != 1))
    throw Failure("backend_failure", "Invalid planarity response");
  const bool planar = flag == 1;
  json::array rows;
  std::set<Pair> arcs;
  for (VertexIndex u = 0; u < n; ++u) {
    json::array neighbors;
    while (true) {
      int index;
      if (!(file >> index)) throw Failure("backend_failure", "Truncated planarity adjacency");
      if (index == -1) break;
      const auto v = static_cast<VertexIndex>(index);
      if (index < 0 || v >= n || !edges.count(std::minmax(u, v)) || !arcs.emplace(u, v).second)
        throw Failure("backend_failure", "Invalid planarity edge");
      if (planar) neighbors.push_back(id_json(graph.external_id(v)));
      else if (witness && u < v)
        rows.push_back(json::object{{"source", id_json(graph.external_id(u))},
                                    {"target", id_json(graph.external_id(v))}});
    }
    if (planar) rows.push_back(json::object{{"vertex", id_json(graph.external_id(u))},
                                             {"clockwise_neighbors", std::move(neighbors)}});
  }
  for (const auto& [u, v] : arcs)
    if (!arcs.count({v, u})) throw Failure("backend_failure", "Asymmetric planarity edge");
  if (file >> digest || (planar && arcs.size() != 2 * edges.size()) || (!planar && arcs.empty()))
    throw Failure("backend_failure", "Incomplete planarity certificate");
  json::object data{{"planar", planar}}, ports{{"planar", result_port("scalar", planar)}};
  if (planar || witness) {
    const char* key = planar ? "embedding" : "counterexample";
    data[key] = rows;
    ports[key] = result_port(planar ? "table" : "edge_set", rows);
  }
  return {{"parameters", args}, {"result", data}, {"ports", ports},
          {"complete", true}, {"quality", "exact"},
          {"diagnostics", {{"solver", "gp_Embed(EMBEDFLAGS_PLANAR)"},
                           {"upstream_integrity_checked", true}, {"simple_edges", edges.size()}}}};
}
}  // namespace graphmine::runtime
