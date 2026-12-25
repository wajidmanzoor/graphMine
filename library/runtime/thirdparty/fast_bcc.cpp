#include <algorithm>
#include <fstream>
#include <locale>
#include <map>

#include "fast_bcc.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_fast_bcc;
bool fast_bcc_compiled() noexcept { return true; }

std::vector<std::vector<std::size_t>> fast_bcc(const StructureInput& input, int device, Work& work) {
  const auto n = input.adjacency.size(), m = input.pairs.size();
  if (!n || n > wire::max_vertices || !m || m > wire::max_edges)
    throw Failure("unsupported_input", "Fast-BCC requires 1..65536 vertices and 1..524288 normalized edges");

  // The Euler tour needs a single connected tree. One bridge per original
  // component leaves every original block unchanged. The private prefix has
  // a single root child and a cycle so E >= V even on forests. Upstream uses
  // the edge grid for fill_left_right, which has V entries.
  std::vector<VertexIndex> leaders, stack;
  std::vector<bool> seen(n, false);
  for (VertexIndex v = 0; v < n; ++v) {
    if (seen[v]) continue;
    leaders.push_back(v);
    stack.push_back(v);
    seen[v] = true;
    while (!stack.empty()) {
      const auto u = stack.back();
      stack.pop_back();
      for (const auto& entry : input.adjacency[u]) {
        work.tick();
        if (!seen[entry.first]) {
          seen[entry.first] = true;
          stack.push_back(entry.first);
        }
      }
    }
  }
  // create_dup_edges launches ceil((V-1)/1024) blocks yet indexes all V
  // vertices, skipping root 0. Add a private leaf when the last vertex
  // would otherwise have no thread.
  const bool pad = (n + wire::prefix - 1) % 1024 == 0;
  const auto vertices = n + wire::prefix + pad;
  const auto edges = m + wire::prefix + leaders.size() + pad;
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::pin << ' ' << vertices << ' ' << edges << '\n';
    out << "0 1\n1 2\n1 3\n2 3\n";
    if (pad) out << "1 " << vertices - 1 << '\n';
    for (auto u : leaders) out << "1 " << u + wire::prefix << '\n';
    for (auto [u, v] : input.pairs) out << u + wire::prefix << ' ' << v + wire::prefix << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write Fast-BCC input");
  }
  invoke_gpu_worker("fast-bcc-on-gpus", fast_bcc_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string revision, extra;
  std::size_t count, size;
  if (!(in >> revision >> count >> size) || revision != wire::pin || count != vertices || size != edges)
    throw Failure("backend_failure", "Invalid Fast-BCC header");
  std::vector<int> label(count), head(count);
  for (std::size_t i = 0; i < count; ++i) {
    if (!(in >> label[i] >> head[i]) || label[i] < 0 || label[i] >= static_cast<int>(count) ||
        head[i] < -1 || head[i] >= static_cast<int>(count))
      throw Failure("backend_failure", "Invalid Fast-BCC component data");
  }
  if (in >> extra || !in.eof()) throw Failure("backend_failure", "Invalid Fast-BCC response length");

  // A block consists of its labelled vertices and its component head. An
  // articulation may belong to another label while heading this block.
  std::map<int, std::vector<std::size_t>> by_label;
  for (std::size_t e = 0; e < m; ++e) {
    work.tick();
    const int u = static_cast<int>(input.pairs[e].first) + wire::prefix;
    const int v = static_cast<int>(input.pairs[e].second) + wire::prefix;
    const int a = label[u], b = label[v];
    if (a < wire::prefix || b < wire::prefix || label[a] != a || label[b] != b)
      throw Failure("backend_failure", "Invalid Fast-BCC representative");
    if (a == b) by_label[a].push_back(e);
    else if ((head[a] == v) != (head[b] == u))
      by_label[head[a] == v ? a : b].push_back(e);
    else throw Failure("backend_failure", "Fast-BCC could not assign an edge to one block");
  }
  std::vector<std::vector<std::size_t>> result;
  for (auto& entry : by_label) result.push_back(std::move(entry.second));
  std::sort(result.begin(), result.end());
  return result;
}
}  // namespace graphmine::runtime
