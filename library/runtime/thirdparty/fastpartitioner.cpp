#include "fastpartitioner.hpp"
#include "isolated_gpu.hpp"
#include <fstream>

namespace graphmine::runtime {
bool fastpartitioner_compiled() noexcept { return true; }

std::vector<std::size_t> fastpartitioner_refine(const HypergraphInput& data, std::size_t k,
                                                 int device, Work& work) {
  namespace wire = graphmine_fastpartitioner;
  const auto n = data.ids.size(), m = data.edges.size();
  if (n > wire::max_vertices || !m || m > wire::max_nets || k < 2 || k > wire::max_parts || k > n)
    throw Failure("unsupported_input", "FastPartitioner needs 2..4096 vertices, 1..8192 nets and 2..32 parts");
  for (const auto& weight : data.weights)
    if (weight != 1) throw Failure("unsupported_input", "FastPartitioner requires unit vertex weights");
  std::vector<int> offsets{0}, pins;
  for (const auto& e : data.edges) {
    if (e.weight != 1 || e.vertices.empty() || e.vertices.size() > wire::max_net_size ||
        pins.size() + e.vertices.size() > wire::max_pins)
      throw Failure("unsupported_input", "FastPartitioner needs unit nets of size 1..32 and at most 32768 pins");
    work.tick(e.vertices.size());
    for (auto v : e.vertices) pins.push_back(static_cast<int>(v));
    offsets.push_back(static_cast<int>(pins.size()));
  }
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request", std::ios::binary);
    const int header[] = {static_cast<int>(n), static_cast<int>(m), static_cast<int>(k)};
    out.write(reinterpret_cast<const char*>(header), sizeof(header));
    out.write(reinterpret_cast<const char*>(offsets.data()), sizeof(int) * offsets.size());
    out.write(reinterpret_cast<const char*>(pins.data()), sizeof(int) * pins.size());
    if (!out.flush()) throw Failure("backend_failure", "Could not write FastPartitioner request");
  }
  invoke_gpu_worker("fastpartitioner", fastpartitioner_compiled, device, temp, work);
  std::ifstream in(temp.path / "response", std::ios::binary);
  std::string pin;
  std::getline(in, pin);
  std::vector<int> labels(n);
  in.read(reinterpret_cast<char*>(labels.data()), sizeof(int) * n);
  if (pin != wire::pin || !in || in.peek() != EOF)
    throw Failure("backend_failure", "Invalid FastPartitioner response");
  return std::vector<std::size_t>(labels.begin(), labels.end());
}
}  // namespace graphmine::runtime
