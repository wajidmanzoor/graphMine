#include "ligra_components.hpp"
#include "extension_worker.hpp"
#include <algorithm>
#include <fstream>

namespace graphmine::runtime {
bool ligra_components_compiled() noexcept { return true; }

std::vector<double> ligra_component_labels(const WeightedGraph& input,
                                           const std::string& method, Work& work) {
  namespace wire = graphmine_ligra_components;
  const auto n = input.rows.size();
  if (!wire::accepts(method) || input.directed || !n || n > wire::max_vertices)
    throw Failure("unsupported_input", "Invalid Ligra components request");
  std::vector<std::pair<VertexIndex, VertexIndex>> pairs;
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      if (u < arc.target) pairs.emplace_back(u, arc.target);
    }
  if (pairs.size() > wire::max_edges)
    throw Failure("unsupported_input", "Ligra component edge limit exceeded");
  std::sort(pairs.begin(), pairs.end());
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "graph", response = temp.path / "labels";
  {
    std::ofstream out(request);
    out << wire::pin << ' ' << method << ' ' << n << ' ' << pairs.size() << '\n';
    for (const auto& [u, v] : pairs) out << u << ' ' << v << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Cannot write Ligra component input");
  }
  extension_worker::invoke("ligra-components", reinterpret_cast<const void*>(&ligra_components_compiled),
                           request, response, temp, work);
  std::ifstream in(response);
  std::string pin, solver;
  std::size_t count;
  if (!(in >> pin >> solver >> count) || pin != wire::pin || solver != method || count != n)
    throw Failure("backend_failure", "Invalid Ligra component response");
  std::vector<double> labels(n);
  for (auto& label : labels) {
    std::size_t v;
    if (!(in >> v) || v >= n) throw Failure("backend_failure", "Invalid Ligra component label");
    label = static_cast<double>(v);
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Extra Ligra component data");
  return labels;
}
}  // namespace graphmine::runtime
