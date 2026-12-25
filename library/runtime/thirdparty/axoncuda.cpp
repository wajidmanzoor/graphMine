#include "axoncuda.hpp"
#include "isolated_gpu.hpp"
#include <fstream>

namespace graphmine::runtime {
bool axoncuda_compiled() noexcept { return true; }

AxonPartition axoncuda_partition(const HypergraphInput& data, std::size_t k, int percent,
                                 int device, Work& work) {
  namespace wire = graphmine_axoncuda;
  const auto n = data.ids.size(), m = data.edges.size();
  if (n < wire::min_vertices || n > wire::max_vertices || !m || m > wire::max_nets)
    throw Failure("unsupported_input", "AxonCUDA requires 8192..32768 vertices and 1..65536 nets");
  for (const auto& weight : data.weights)
    if (weight != 1) throw Failure("unsupported_input", "AxonCUDA requires unit vertex weights");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << n << ' ' << m << ' ' << k << ' ' << percent << '\n';
    std::vector<int> degree(n);
    std::size_t pins = 0;
    for (const auto& edge : data.edges) {
      if (edge.weight != 1 || edge.vertices.size() < 2 || edge.vertices.size() > wire::max_net_size ||
          (pins += edge.vertices.size()) > wire::max_pins)
        throw Failure("unsupported_input", "AxonCUDA requires unit nets of size 2..32 and at most 262144 pins");
      work.tick(edge.vertices.size());
      out << edge.vertices.size();
      for (auto v : edge.vertices) {
        if (++degree[v] > wire::max_degree)
          throw Failure("unsupported_input", "AxonCUDA supports at most 64 nets per vertex");
        out << ' ' << v;
      }
      out << '\n';
    }
    if (std::find(degree.begin(), degree.end(), 0) != degree.end())
      throw Failure("unsupported_input", "AxonCUDA requires every vertex to occur in a net");
    if (!out.flush()) throw Failure("backend_failure", "Could not write AxonCUDA input");
  }
  invoke_gpu_worker("axoncuda", axoncuda_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin;
  AxonPartition result{};
  if (!(in >> pin >> result.cost >> result.cut >> result.refinement_levels) || pin != wire::pin ||
      result.cut > m || result.cost > wire::max_pins || !result.refinement_levels)
    throw Failure("backend_failure", "Invalid AxonCUDA response");
  result.labels.resize(n);
  for (auto& label : result.labels)
    if (!(in >> label) || label >= k) throw Failure("backend_failure", "Invalid AxonCUDA label");
  if ((in >> std::ws).peek() != EOF) throw Failure("backend_failure", "Trailing AxonCUDA response");
  return result;
}
}  // namespace graphmine::runtime
