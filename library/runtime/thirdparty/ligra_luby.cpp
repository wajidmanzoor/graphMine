#include "ligra_luby.hpp"
#include "isolated_cpu.hpp"

#include <fstream>
#include <locale>
#include <numeric>

namespace graphmine::runtime {
bool ligra_luby_compiled() noexcept { return true; }

std::vector<VertexIndex> ligra_luby(const MiningGraph& rows, std::uint32_t seed,
                                    std::size_t& rounds, Work& work) {
  namespace wire = graphmine_ligra_luby;
  const std::size_t n = rows.size();
  std::size_t arcs = 0;
  for (const auto& row : rows) arcs += row.size();
  if (n > wire::max_vertices || arcs > 2 * wire::max_edges)
    throw Failure("unsupported_input", "Ligra Luby graph exceeds the worker limits");
  work.tick(n + arcs);
  std::vector<VertexIndex> chosen;
  if (!arcs) {
    // The unique maximal set of an edgeless projection is the full vertex set.
    // The old edgeMap has an allocation leak in its zero-degree early return.
    chosen.resize(n);
    std::iota(chosen.begin(), chosen.end(), 0);
    rounds = 0;
    return chosen;
  }
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << arcs << ' ' << seed << '\n';
    for (const auto& row : rows) {
      out << row.size();
      for (auto v : row) out << ' ' << v;
      out << '\n';
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write Ligra Luby request");
  }
  invoke_cpu_worker("ligra-luby", ligra_luby_compiled, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  unsigned version;
  std::size_t vertices;
  std::uint64_t reported_seed;
  std::string pin, extra;
  if (!(in >> version >> pin >> vertices >> reported_seed >> rounds) ||
      version != wire::version || pin != wire::pin || vertices != n || reported_seed != seed ||
      !rounds || rounds > n)
    throw Failure("backend_failure", "Invalid Ligra Luby response");
  for (VertexIndex v = 0; v < n; ++v) {
    int flag;
    if (!(in >> flag) || (flag != 0 && flag != 1))
      throw Failure("backend_failure", "Invalid Ligra Luby membership");
    if (flag) chosen.push_back(v);
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected Ligra Luby response data");
  work.tick(rounds * n);
  return chosen;
}
}  // namespace graphmine::runtime
