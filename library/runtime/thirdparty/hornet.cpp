#include <cmath>
#include <fstream>
#include <locale>

#include "hornet.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_hornet;
bool hornet_compiled() noexcept { return true; }

std::vector<double> hornet_call(const WeightedGraph& graph, const std::string& op, VertexIndex source,
                                  int device, Work& work, std::vector<VertexIndex>* removal_order) {
  using namespace detail::isolated;
  const auto n = graph.rows.size();
  std::size_t m = 0;
  for (const auto& row : graph.rows) m += row.size();
  if ((op == "cc" && n > wire::max_cc_vertices) || (op == "bc" && n > wire::max_bc_vertices))
    throw Failure("unsupported_input", "Hornet supports up to 30 vertices for CC and 64 for betweenness");
  if (n < 2 || n > wire::max_vertices || !m || m > wire::max_arcs)
    throw Failure("unsupported_input", "Hornet requires 2..2048 vertices and 1..131072 normalized arcs");
  if (op == "core") {
    if (!removal_order || n > wire::max_core_vertices)
      throw Failure("unsupported_input", "Hornet core needs an order buffer and at most 256 vertices");
    work.tick_product({2, n, n});
  }
  work.tick((op == "bc" ? n : 1) * (n + m));
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << op << ' ' << n << ' ' << m << ' ' << source << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      out << graph.rows[u].size() << '\n';
      for (const auto& arc : graph.rows[u]) {
        const double w = arc.weight;
        if (!std::isfinite(w) || w < 1 || std::trunc(w) != w || (op == "sssp" && w * n * n > wire::max_relaxations) ||
            (op != "sssp" && w != 1) || u == arc.target)
          throw Failure("unsupported_input", "Hornet requires loop-free arcs and positive integer costs with n*n*max_cost <= 262144");
        out << arc.target << ' ' << static_cast<int>(w) << '\n';
      }
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize Hornet graph");
  }
  invoke_gpu_worker("hornet", hornet_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int version;
  std::size_t count;
  std::string pin, operation, extra;
  if (!(in >> version >> pin >> operation >> count) || version != wire::version || pin != wire::pin ||
      operation != op || count != (op == "tc" ? 1 : n)) throw Failure("backend_failure", "Invalid Hornet response");
  std::vector<double> result(count);
  for (auto& value : result) {
    if (!(in >> value) || !std::isfinite(value))
      throw Failure("backend_failure", "Invalid Hornet value");
    if (op == "bc") {
      if (value < 0 || value > double(n - 1) * (n - 2) + 1e-9)
        throw Failure("correctness_mismatch", "Hornet centrality is outside the ordered-pair bound");
    } else {
      const double limit = op == "tc" ? n * (n - 1) * (n - 2) / 6.0
                           : op == "cc" ? n : (op == "bfs" || op == "core") ? n - 1 : wire::max_relaxations;
      if (value != std::trunc(value) || value > limit || value < ((op == "cc" || op == "tc" || op == "core") ? 0 : -1))
        throw Failure("correctness_mismatch", "Invalid Hornet label or triangle count");
    }
  }
  if (op == "core") {
    removal_order->resize(n);
    std::vector<bool> seen(n);
    double previous = 0;
    for (auto& v : *removal_order) {
      if (!(in >> v) || v >= n || seen[v] || result[v] < previous)
        throw Failure("correctness_mismatch", "Invalid Hornet removal order");
      seen[v] = true;
      previous = result[v];
    }
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected Hornet result length");
  return result;
}
}  // namespace graphmine::runtime
