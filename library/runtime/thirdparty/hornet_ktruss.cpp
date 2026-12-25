#include "hornet_ktruss.hpp"
#include "isolated_gpu.hpp"

#include <fstream>
#include <locale>

namespace graphmine::runtime {
bool hornet_ktruss_compiled() noexcept { return true; }

std::vector<std::uint32_t> hornet_ktruss(
    std::size_t n, const std::vector<std::pair<VertexIndex, VertexIndex>>& edges, int device, Work& work) {
  namespace wire = graphmine_hornet_ktruss;
  if (n < 2 || n > wire::max_vertices || edges.empty() || edges.size() > wire::max_edges)
    throw Failure("unsupported_input", "Historical KTruss supports 2..64 vertices and 1..256 simple edges");
  work.tick_product({n, edges.size()});
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::pin << ' ' << n << ' ' << edges.size() << '\n';
    for (auto [u, v] : edges) out << u << ' ' << v << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write KTruss graph");
  }
  invoke_gpu_worker("hornet-ktruss", hornet_ktruss_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, more;
  std::size_t vertices, count;
  if (!(in >> pin >> vertices >> count) || pin != wire::pin || vertices != n || count != edges.size())
    throw Failure("backend_failure", "Invalid historical KTruss worker response");
  struct Witness {
    std::uint32_t level = 0, round = 0;
  };
  std::vector<Witness> witness(n * n);
  std::vector<std::uint32_t> values, rounds(count + 1);
  for (const auto& edge : edges) {
    VertexIndex u, v;
    Witness b;
    if (!(in >> u >> v >> b.level >> b.round) || edge != std::make_pair(u, v) ||
        b.level < 2 || b.level > n || b.round < 1 || b.round > count)
      throw Failure("correctness_mismatch", "KTruss lost an edge or returned an invalid batch");
    witness[u * n + v] = witness[v * n + u] = b;
    if (rounds[b.round] && rounds[b.round] != b.level)
      throw Failure("correctness_mismatch", "Inconsistent KTruss batch level");
    rounds[b.round] = b.level;
    values.push_back(b.level);
  }
  if (in >> more || !in.eof()) throw Failure("correctness_mismatch", "Extra KTruss output");
  while (!rounds.back()) rounds.pop_back();
  for (std::size_t i = 1; i < rounds.size(); ++i)
    if (!rounds[i] || rounds[i] < rounds[i - 1])
      throw Failure("correctness_mismatch", "Unordered KTruss batches");
  // Each edge labeled k needs k-2 triangles among edges labeled at least k.
  // Before its removal, at most k-2 of its triangles can still be present.
  // This certifies both membership at k and elimination by threshold k+1.
  for (auto [u, v] : edges) {
    const auto e = witness[u * n + v];
    std::uint32_t at_level = 0, before_removal = 0;
    for (std::size_t x = 0; x < n; ++x) {
      const auto a = witness[u * n + x], b = witness[v * n + x];
      at_level += a.level >= e.level && b.level >= e.level;
      before_removal += a.round >= e.round && b.round >= e.round;
    }
    if (at_level < e.level - 2 || before_removal > e.level - 2)
      throw Failure("correctness_mismatch", "KTruss failed a support or deletion certificate");
  }
  return values;
}
}  // namespace graphmine::runtime
