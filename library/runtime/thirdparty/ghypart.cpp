#include "ghypart.hpp"
#include "isolated_gpu.hpp"
#include <fstream>
#include <iomanip>

namespace graphmine::runtime {
bool ghypart_compiled() noexcept { return true; }

std::pair<std::vector<std::size_t>, std::size_t>
ghypart_partition(const HypergraphInput& data, double tolerance, int device, Work& work) {
  namespace wire = graphmine_ghypart;
  const auto n = data.ids.size(), m = data.edges.size();
  if (n < 8 || n % 2 || n > wire::max_vertices || !m || m > wire::max_nets)
    throw Failure("unsupported_input", "gHyPart requires an even 8..4096 vertices and 1..8192 nets");
  for (const auto& weight : data.weights)
    if (weight != 1) throw Failure("unsupported_input", "gHyPart requires unit vertex weights");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << n << ' ' << m << ' ' << std::setprecision(17) << tolerance << '\n';
    std::vector<bool> seen(n);
    std::size_t pins = 0;
    for (const auto& edge : data.edges) {
      if (edge.weight != 1 || edge.vertices.size() < 2 || edge.vertices.size() > wire::max_net_size ||
          (pins += edge.vertices.size()) > wire::max_pins)
        throw Failure("unsupported_input", "gHyPart requires unit nets of size 2..32 and at most 32768 pins");
      work.tick(edge.vertices.size());
      out << edge.vertices.size();
      for (auto v : edge.vertices) {
        seen[v] = true;
        out << ' ' << v;
      }
      out << '\n';
    }
    if (std::find(seen.begin(), seen.end(), false) != seen.end())
      throw Failure("unsupported_input", "gHyPart requires every vertex to occur in a net");
    if (!out.flush()) throw Failure("backend_failure", "Could not write gHyPart input");
  }
  invoke_gpu_worker("ghypart", ghypart_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin;
  std::size_t cut;
  if (!(in >> pin >> cut) || pin != wire::pin || cut > m)
    throw Failure("backend_failure", "Invalid gHyPart response");
  std::vector<std::size_t> labels(n);
  for (auto& label : labels)
    if (!(in >> label) || label > 1) throw Failure("backend_failure", "Invalid gHyPart label");
  if ((in >> std::ws).peek() != EOF) throw Failure("backend_failure", "Trailing gHyPart response");
  return {std::move(labels), cut};
}
}  // namespace graphmine::runtime
