#include <cmath>
#include <fstream>
#include <limits>
#include <locale>

#include "cuda_floyd.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_cuda_floyd;
bool cuda_floyd_compiled() noexcept { return true; }

namespace {
// Edge bounds certify lower bounds. A tight path to each finite entry
// certifies attainability, including when tight zero-cost cycles exist.
void verify_row(const WeightedGraph& graph, const std::vector<double>& d, VertexIndex source, Work& work) {
  if (d[source] != 0) throw Failure("correctness_mismatch", "Nonzero CUDA APSP diagonal");
  std::vector<bool> seen(d.size());
  std::vector<VertexIndex> queue{source};
  seen[source] = true;
  for (std::size_t i = 0; i < queue.size(); ++i) {
    const auto u = queue[i];
    for (const auto& arc : graph.rows[u]) {
      work.tick();
      const auto v = arc.target;
      const double bound = d[u] + arc.weight;
      if (d[v] > bound) throw Failure("correctness_mismatch", "CUDA APSP violated an edge inequality");
      if (d[v] == bound && !seen[v]) {
        seen[v] = true;
        queue.push_back(v);
      }
    }
  }
  for (VertexIndex v = 0; v < d.size(); ++v)
    if (!seen[v] && d[v] != std::numeric_limits<double>::max())
      throw Failure("correctness_mismatch", "CUDA APSP reported an unattainable distance");
}
}  // namespace

std::vector<WeightedSearch> cuda_floyd_distances(const WeightedGraph& graph, const std::vector<VertexIndex>& sources,
                                                  int device, Work& work) {
  using namespace detail::isolated;
  const std::size_t n = graph.rows.size();
  if (n < 1 || n > wire::max_vertices)
    throw Failure("unsupported_input", "Blocked CUDA APSP requires 1..512 vertices");
  std::size_t m = 0;
  for (const auto& row : graph.rows) m += row.size();
  work.tick(n * n + m);
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << m << ' ' << sources.size() << '\n';
    for (const auto u : sources) out << u << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      for (const auto& arc : graph.rows[u]) {
        const auto w = arc.weight;
        if (!std::isfinite(w) || w < 0 || w != std::trunc(w) || n * w >= wire::unreachable)
          throw Failure("unsupported_input", "CUDA APSP requires nonnegative integer weights with n*max_cost < 2^29");
        out << u << ' ' << arc.target << ' ' << static_cast<int>(w) << '\n';
      }
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize CUDA APSP input");
  }
  invoke_gpu_worker("cuda-floyd-warshall", cuda_floyd_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int version;
  std::string pin, extra;
  std::size_t size, count;
  if (!(in >> version >> pin >> size >> count) || version != wire::version || pin != wire::pin ||
      size != n || count != sources.size()) throw Failure("backend_failure", "Invalid CUDA APSP response");
  std::vector<WeightedSearch> result(count);
  for (std::size_t i = 0; i < count; ++i) {
    VertexIndex source;
    if (!(in >> source) || source != sources[i])
      throw Failure("backend_failure", "Mismatched CUDA APSP origin");
    auto& row = result[i].distances;
    row.resize(n);
    for (auto& value : row) {
      int raw;
      if (!(in >> raw) || raw < 0 || raw > wire::unreachable)
        throw Failure("backend_failure", "Invalid CUDA APSP distance");
      value = raw == wire::unreachable ? std::numeric_limits<double>::max() : static_cast<double>(raw);
    }
    verify_row(graph, row, source, work);
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected extra CUDA APSP data");
  return result;
}
}  // namespace graphmine::runtime
