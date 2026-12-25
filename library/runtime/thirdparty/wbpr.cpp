#include "wbpr.hpp"
#include "isolated_gpu.hpp"
#include <algorithm>
#include <fstream>
#include <queue>

namespace graphmine::runtime {
bool wbpr_compiled() noexcept { return true; }
std::vector<std::int64_t> wbpr_flow(std::size_t n, const std::vector<IntegerFlowArc>& arcs,
                                    VertexIndex source, VertexIndex sink, std::int64_t supply,
                                    int device, WBPRStats& stats, Work& work) {
  namespace wb = graphmine_wbpr;
  if (n > wb::vertices || arcs.size() > wb::arcs || supply < 1 || supply > wb::max_capacity)
    throw Failure("unsupported_input", "WBPR split graph or normalized capacity exceeds its limit");
  work.tick(n + arcs.size());
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << wb::pin << ' ' << n << ' ' << arcs.size() << ' ' << source << ' ' << sink << ' ' << supply << '\n';
    for (const auto& arc : arcs)
      out << arc.source << ' ' << arc.target << ' ' << arc.capacity << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Cannot write WBPR request");
  }
  invoke_gpu_worker("wbpr", wbpr_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::size_t size;
  std::string pin, tail;
  if (!(in >> pin >> stats.launches >> stats.sink_excess >> size) || pin != wb::pin ||
      !stats.launches || stats.launches > 4U * wb::vertices || size != arcs.size() ||
      stats.sink_excess < 0 || stats.sink_excess > supply)
    throw Failure("backend_failure", "Invalid WBPR preflow response");
  std::vector<std::int64_t> remaining(size), result(size), balance(n);
  std::vector<std::vector<std::size_t>> incoming(n);
  balance[source] = supply;
  for (std::size_t i = 0; i < size; ++i) {
    const auto& a = arcs[i];
    if (!(in >> remaining[i]) || remaining[i] < 0 || remaining[i] > a.capacity)
      throw Failure("correctness_mismatch", "WBPR preflow violates capacity");
    balance[a.source] -= remaining[i];
    balance[a.target] += remaining[i];
    if (remaining[i]) incoming[a.target].push_back(i);
  }
  if ((in >> tail) || balance[sink] != stats.sink_excess ||
      *std::min_element(balance.begin(), balance.end()) < 0)
    throw Failure("correctness_mismatch", "WBPR preflow has inconsistent excess");

  // A maximum preflow can strand excess on the source side of the cut.
  // Decompose only the positive WBPR amounts arriving at the sink. Never
  // increase an arc beyond its reported preflow or traverse unused capacity.
  // Every path accounts for at least one whole arc or the final amount.
  auto left = stats.sink_excess;
  stats.discarded_supply = supply - left;
  while (left > 0) {
    work.tick(n);
    std::vector<std::size_t> next(n, size);
    std::queue<VertexIndex> queue;
    queue.push(sink);
    while (!queue.empty() && next[source] == size) {
      const auto v = queue.front();
      queue.pop();
      for (auto i : incoming[v]) {
        work.tick();
        const auto u = arcs[i].source;
        if (remaining[i] && u != sink && next[u] == size) {
          next[u] = i;
          queue.push(u);
        }
      }
    }
    if (next[source] == size)
      throw Failure("correctness_mismatch", "WBPR sink excess lacks a positive-flow path");
    auto amount = left;
    for (auto u = source; u != sink; u = arcs[next[u]].target)
      amount = std::min(amount, remaining[next[u]]);
    for (auto u = source; u != sink; u = arcs[next[u]].target) {
      result[next[u]] += amount;
      remaining[next[u]] -= amount;
    }
    left -= amount;
  }
  return result;
}
}  // namespace graphmine::runtime
