#include "gbbs_ktruss.hpp"
#include "extension_worker.hpp"

#include <fstream>
#include <locale>

namespace graphmine::runtime {
bool gbbs_ktruss_compiled() noexcept { return true; }

std::vector<std::uint32_t> gbbs_ktruss(
    std::size_t n, const std::vector<std::pair<VertexIndex, VertexIndex>>& edges, Work& work) {
  namespace wire = graphmine_gbbs_ktruss;
  if (n > wire::max_vertices || edges.size() > wire::max_edges)
    throw Failure("unsupported_input", "GBBS KTruss supports 128 vertices and 4096 simple edges");
  work.tick_product({n, edges.size()});
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "graph", response = temp.path / "levels";
  {
    std::ofstream out(request);
    out.imbue(std::locale::classic());
    out << n << ' ' << edges.size() << '\n';
    for (auto [u, v] : edges) out << u << ' ' << v << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GBBS truss graph");
  }
  extension_worker::invoke("gbbs-ktruss", reinterpret_cast<const void*>(&gbbs_ktruss_compiled),
                           request, response, temp, work);
  std::ifstream in(response);
  in.imbue(std::locale::classic());
  std::string pin, more;
  std::size_t vertices, count;
  if (!(in >> pin >> vertices >> count) || pin != wire::pin || vertices != n || count != edges.size())
    throw Failure("backend_failure", "Invalid GBBS KTruss worker response");
  std::vector<std::uint32_t> values(count);
  for (std::size_t i = 0; i < count; ++i) {
    work.tick();
    VertexIndex u, v;
    if (!(in >> u >> v >> values[i]) || edges[i] != std::make_pair(u, v) ||
        values[i] < 2 || values[i] > n)
      throw Failure("correctness_mismatch", "GBBS KTruss lost an edge or returned an invalid level");
  }
  if (in >> more || !in.eof())
    throw Failure("correctness_mismatch", "Extra GBBS KTruss output");
  return values;
}
}  // namespace graphmine::runtime
