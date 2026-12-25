#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>

#include "graphblast.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
bool graphblast_compiled() noexcept { return true; }

GraphBlastResult graphblast_call(const WeightedGraph& graph, const std::string& op, VertexIndex source,
                                std::uint64_t seed, int device, Work& work, std::uint64_t limit,
                                double restart, double epsilon) {
  using namespace detail::isolated;
  namespace wire = graphmine_graphblast;
  const auto n = graph.rows.size();
  std::size_t m = 0;
  for (const auto& row : graph.rows) m += row.size();
  if (n < 2 || n > wire::max_vertices || m < 1 || m > wire::max_arcs)
    throw Failure("unsupported_input", "GraphBLAST requires 2..2048 vertices and 1..131072 normalized arcs");
  if (seed > INT32_MAX || limit > wire::max_steps)
    throw Failure("unsupported_input", "GraphBLAST requires a nonnegative int32 seed and at most 100000 iterations");
  if (!limit) limit = n + 2;
  work.tick(n + m);
  TempDirectory temp;
  const auto request = temp.path / "request", response = temp.path / "response";
  {
    std::ofstream out(request);
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << op << ' ' << n << ' ' << m << ' '
        << source << ' ' << seed << ' ' << limit << ' ' << std::setprecision(17)
        << restart << ' ' << epsilon << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      for (const auto& arc : graph.rows[u]) {
        if (arc.weight < 1 || arc.weight > wire::exact_float / n || std::trunc(arc.weight) != arc.weight ||
            (op != "sssp" && arc.weight != 1) || u == arc.target)
          throw Failure("unsupported_input", "GraphBLAST requires loop-free unit arcs or positive integral SSSP costs with n*max_cost <= 2^24");
        out << u << ' ' << arc.target << ' ' << static_cast<int>(arc.weight) << '\n';
      }
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GraphBLAST worker request");
  }
  invoke_gpu_worker("graphblast", graphblast_compiled, device, temp, work);
  std::error_code error;
  if (fs::file_size(response, error) > 512 + n * 64 || error)
    throw Failure("backend_failure", "Missing or oversized GraphBLAST response");
  std::ifstream in(response);
  in.imbue(std::locale::classic());
  int version;
  std::size_t count;
  std::string pin, operation, extra;
  GraphBlastResult result;
  if (!(in >> version >> pin >> operation >> count >> result.iterations >> result.pending) ||
      version != wire::version || pin != wire::pin || operation != op || count != (op == "tc" ? 1 : n) ||
      result.iterations > limit || result.pending > n ||
      (op == "lgc" ? !result.iterations : result.iterations || result.pending))
    throw Failure("backend_failure", "Invalid GraphBLAST response header, dimensions or source revision");
  result.values.resize(count);
  for (auto& value : result.values)
    if (!(in >> value) || !std::isfinite(value) || (op != "lgc" && std::trunc(value) != value))
      throw Failure("backend_failure", "Invalid GraphBLAST response value");
  if (in >> extra) throw Failure("backend_failure", "Unexpected data after GraphBLAST result");
  return result;
}
}  // namespace graphmine::runtime
