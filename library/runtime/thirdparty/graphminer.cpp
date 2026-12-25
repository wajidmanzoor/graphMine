#include <fstream>
#include <locale>
#include "graphminer.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_graphminer;

bool graphminer_compiled() noexcept { return true; }

GraphletBins graphminer_counts(const MiningGraph& graph, const std::set<std::uint64_t>& sizes,
                               const std::string& backend, int device, Work& work) {
  using namespace detail::isolated;
  const auto n = graph.size();
  if (!wire::supported(backend) || n > wire::max_vertices || sizes.empty() ||
      *sizes.begin() < 3 || *sizes.rbegin() > 4)
    throw Failure("unsupported_input", "GraphMiner requires sizes three or four and at most 256 vertices");
  const unsigned mask = sizes.count(3) | (sizes.count(4) << 1);
  std::size_t arcs = 0;
  for (const auto& row : graph) arcs += row.size();
  work.tick(n + arcs);
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << backend << ' ' << n << ' '
        << arcs / 2 << ' ' << mask << '\n';
    for (VertexIndex u = 0; u < n; ++u)
      for (auto v : graph[u])
        if (u < v) out << u << ' ' << v << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize GraphMiner input");
  }
  invoke_gpu_worker("graphminer", graphminer_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int format;
  std::string pin, method, extra;
  std::size_t vertices, edges;
  unsigned selection;
  if (!(in >> format >> pin >> method >> vertices >> edges >> selection) || format != wire::version ||
      pin != wire::pin || method != backend || vertices != n || edges != arcs / 2 || selection != mask)
    throw Failure("backend_failure", "Invalid GraphMiner response");

  // Sorted degrees distinguish the eight connected graphlets of orders 3 and 4.
  // The upstream four-vertex counters use different permutations.
  using Keys = std::vector<std::vector<std::size_t>>;
  static const Keys three{{2,2,2}, {1,1,2}};
  static const Keys warp{{1,1,1,3}, {1,1,2,2}, {1,2,2,3}, {2,2,2,2}, {2,2,3,3}, {3,3,3,3}};
  static const Keys pangolin{{1,1,2,2}, {1,1,1,3}, {2,2,2,2}, {1,2,2,3}, {2,2,3,3}, {3,3,3,3}};
  GraphletBins result;
  for (const auto k : sizes) {
    unsigned order;
    if (!(in >> order) || order != k) throw Failure("backend_failure", "Wrong graphlet order");
    std::uint64_t remaining = n < k ? 0 : 1;
    if (remaining)
      for (unsigned i = 0; i < k; ++i) remaining = remaining * (n - i) / (i + 1);
    for (const auto& signature : (k == 3 ? three : backend == wire::pangolin ? pangolin : warp)) {
      std::uint64_t count;
      if (!(in >> count) || count > remaining)
        throw Failure("correctness_mismatch", "GraphMiner exceeded the number of vertex subsets");
      remaining -= count;
      result.emplace(signature, count);
    }
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected trailing GraphMiner results");
  return result;
}
}  // namespace graphmine::runtime
