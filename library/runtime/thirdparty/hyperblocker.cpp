#include "hyperblocker.hpp"
#include "isolated_gpu.hpp"

#include <fstream>
#include <locale>

namespace graphmine::runtime {
bool hyperblocker_compiled() noexcept { return true; }

std::vector<HyperBlockerPairs> hyperblocker_join(const std::vector<HyperBlockerTable>& tables,
                                                 int device, Work& work) {
  namespace wire = graphmine_hyperblocker;
  require(!tables.empty() && tables.size() <= wire::rules, "HyperBlocker needs 1..16 rules");
  const auto n = tables.front().size();
  require(n && n <= wire::records, "HyperBlocker needs 1..256 records");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << n << ' ' << tables.size() << '\n';
    for (const auto& rows : tables) {
      require(rows.size() == n, "HyperBlocker needs equal table sizes");
      const auto columns = rows.front().size();
      require(columns && columns <= wire::predicates, "HyperBlocker needs 1..16 equalities per rule");
      work.tick_product({n, n, columns});
      out << columns << '\n';
      for (const auto& row : rows) {
        require(row.size() == columns, "HyperBlocker needs rectangular tables");
        for (const auto& field : row) {
          require(!field.empty() && field.size() <= wire::bytes &&
                      field.find_first_of("\r\n\0", 0, 3) == std::string::npos,
                  "HyperBlocker requires at most 512 encoded bytes per field");
          out << field << '\n';
        }
      }
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write HyperBlocker request");
  }
  invoke_gpu_worker("hyperblocker", hyperblocker_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::size_t count, rules;
  std::string pin;
  if (!(in >> pin >> count >> rules) || pin != wire::pin || count != n || rules != tables.size())
    throw Failure("backend_failure", "Unexpected HyperBlocker response");
  std::vector<HyperBlockerPairs> result(rules);
  for (auto& pairs : result) {
    if (!(in >> count) || count > n*(n-1)/2)
      throw Failure("backend_failure", "Invalid HyperBlocker count");
    for (std::size_t i = 0; i < count; ++i) {
      work.tick();
      VertexIndex u, v;
      if (!(in >> u >> v) || u >= v || v >= n || !pairs.emplace(u,v).second)
        throw Failure("backend_failure", "Invalid HyperBlocker candidate");
    }
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing HyperBlocker data");
  return result;
}
}  // namespace graphmine::runtime
