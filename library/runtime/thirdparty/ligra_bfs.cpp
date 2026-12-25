#include <algorithm>
#include <fstream>
#include <locale>

#include "isolated_cpu.hpp"
#include "ligra_bfs.hpp"
#include "ligra_bfs_protocol.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_ligra_bfs;
namespace {
// Convert a rooted parent forest into depths by memoizing chains. A path to
// the root and the arc inequalities together certify exact reachability.
Search decode_tree(const CsrRows& rows, VertexIndex source, std::istream& in,
                   std::optional<std::uint64_t> depth, Work& work) {
  const auto n = rows.size();
  Search result{std::vector<std::int64_t>(n, -1), std::vector<std::int64_t>(n, -1)};
  auto& distance = result.distances;
  auto& parent = result.predecessors;
  for (VertexIndex v = 0; v < n; ++v) {
    std::uint64_t raw;
    if (!(in >> raw) || (raw >= n && raw != wire::unreachable))
      throw Failure("backend_failure", "Invalid Ligra parent");
    if (raw != wire::unreachable) parent[v] = static_cast<std::int64_t>(raw);
  }
  if (parent[source] != source) throw Failure("correctness_mismatch", "Ligra BFS root mismatch");
  distance[source] = 0;
  std::vector<VertexIndex> path;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    if (parent[v] < 0 || distance[v] >= 0) continue;
    auto u = v;
    while (distance[u] == -1 && parent[u] >= 0) {
      work.tick();
      distance[u] = -2;
      path.push_back(u);
      u = static_cast<VertexIndex>(parent[u]);
    }
    if (distance[u] < 0) throw Failure("correctness_mismatch", "Unrooted Ligra parent chain");
    auto length = distance[u];
    while (!path.empty()) {
      distance[path.back()] = ++length;
      path.pop_back();
    }
  }
  std::vector<bool> witnessed(n);
  witnessed[source] = true;
  for (VertexIndex u = 0; u < n; ++u) {
    work.tick(rows[u].size());
    for (auto v : rows[u]) {
      if (distance[u] >= 0 && (distance[v] < 0 || distance[v] > distance[u] + 1))
        throw Failure("correctness_mismatch", "Ligra BFS violates an edge bound");
      if (parent[v] == u) witnessed[v] = true;
    }
  }
  for (VertexIndex v = 0; v < n; ++v) {
    if (distance[v] >= 0 && !witnessed[v])
      throw Failure("correctness_mismatch", "Missing Ligra parent edge");
    if (depth && distance[v] >= 0 && static_cast<std::uint64_t>(distance[v]) > *depth)
      distance[v] = parent[v] = -1;
  }
  parent[source] = -1;
  return result;
}
}  // namespace

std::vector<Search> ligra_bfs(const CsrView& view, const std::vector<VertexIndex>& sources,
                              std::optional<std::uint64_t> depth, Work& work) {
  using namespace detail::isolated;
  const CsrRows rows{view};
  const auto m = view.indices.size(), n = rows.size();
  if (!wire::within_limits(n, m, sources.size()))
    throw Failure("unsupported_input", "Ligra BFS graph or source batch exceeds worker limits");
  work.tick(n + m);
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << m << ' ' << sources.size() << '\n';
    for (auto source : sources) out << source << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      out << rows[u].size();
      for (auto v : rows[u]) out << ' ' << v;
      out << '\n';
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize Ligra BFS request");
  }
  invoke_cpu_worker("ligra-bfs", ligra_compiled, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  unsigned version;
  std::string pin, extra;
  std::size_t vertices, count;
  if (!(in >> version >> pin >> vertices >> count) || version != wire::version || pin != wire::pin ||
      vertices != n || count != sources.size())
    throw Failure("backend_failure", "Wrong Ligra BFS response");
  std::vector<Search> results;
  results.reserve(count);
  for (auto source : sources) {
    VertexIndex root;
    if (!(in >> root) || root != source) throw Failure("backend_failure", "Wrong Ligra BFS source");
    results.push_back(decode_tree(rows, source, in, depth, work));
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected Ligra BFS response data");
  return results;
}
}  // namespace graphmine::runtime
