#include "internal.hpp"
#include "ligra_bfs.hpp"
namespace graphmine::runtime {
std::vector<Search> ligra_bfs(const CsrView&, const std::vector<VertexIndex>&, std::optional<std::uint64_t>, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LIGRA to use Ligra");
}
bool ligra_compiled() noexcept { return false; }
std::uint64_t ligra_triangle_count(const Graph&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LIGRA to use Ligra");
}
}
