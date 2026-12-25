#include "suitor.hpp"
#include "extension_worker.hpp"
#include <fstream>
#include <map>
#include <limits>
#include <utility>

namespace graphmine::runtime {
bool suitor_compiled() noexcept { return GRAPHMINE_HAS_BSUITOR; }
bool matchbox_suitor_compiled() noexcept { return GRAPHMINE_HAS_MATCHBOX_SUITOR; }

std::vector<std::size_t> suitor_matching(std::size_t n, const MatchingEdges& edges,
                                         const std::string& backend, Work& work) {
  namespace wire = graphmine_suitor;
  const bool serial = backend == "matchbox-suitor";
  if (!(serial ? matchbox_suitor_compiled() : suitor_compiled()))
    throw Failure("backend_unavailable", "The requested Suitor worker is disabled");
  if (n < 2 || n > wire::max_vertices || edges.empty() || edges.size() > wire::max_edges)
    throw Failure("unsupported_input", "Suitor needs 2..4096 vertices and 1..65536 simple edges");
  // Both solvers only compare positive weights. b-Suitor preserves ties.
  // MatchboxMT may produce non-mutual partners on ties, so compare earlier
  // input positions first within an equal-weight group. Zero stays a sentinel.
  using Key = std::pair<Exact, std::size_t>;
  auto key = [serial](const MatchingEdge& e) -> Key {
    return {e.value, serial ? std::numeric_limits<std::size_t>::max() - e.original : 0};
  };
  std::map<Key, int> ranks;
  std::vector<std::map<int, std::size_t>> lookup(n);
  for (std::size_t i = 0; i < edges.size(); ++i) {
    work.tick();
    const auto& edge = edges[i];
    ranks.emplace(key(edge), 0);
    lookup[edge.u].emplace(edge.v, i);
    lookup[edge.v].emplace(edge.u, i);
  }
  int positive = 0;
  for (auto& [weight, rank] : ranks)
    if (weight.first > 0) rank = ++positive;
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "input", response = temp.path / "offers";
  {
    std::ofstream out(request);
    out << n << ' ' << edges.size() << '\n';
    for (const auto& edge : edges)
      out << std::min(edge.u, edge.v) << ' ' << std::max(edge.u, edge.v)
          << ' ' << ranks.at(key(edge)) << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Could not write Suitor input");
  }
  extension_worker::invoke(backend, reinterpret_cast<const void*>(&suitor_compiled),
                           request, response, temp, work);
  std::ifstream in(response);
  std::string revision;
  std::size_t count;
  if (!(in >> revision >> count) ||
      revision != (serial ? graphmine_matchbox_suitor::pin : wire::pin) || count != n)
    throw Failure("backend_failure", "Invalid Suitor response header");
  std::vector<int> partners(n), offers(n);
  for (std::size_t u = 0; u < n; ++u)
    if (!(in >> partners[u] >> offers[u])) throw Failure("backend_failure", "Missing Suitor offer");
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Unexpected Suitor data");
  std::vector<std::size_t> chosen;
  std::vector<Exact> prices(n, 0);
  for (int u = 0; u < static_cast<int>(n); ++u) {
    work.tick();
    const auto v = partners[u];
    if (v == -1 && offers[u] == 0) continue;
    const auto it = lookup[u].find(v);
    if (it == lookup[u].end() || v == u || partners[v] != u || offers[u] <= 0 ||
        offers[u] != ranks.at(key(edges[it->second])))
      throw Failure("correctness_mismatch", "Invalid Suitor partner or accepted weight");
    prices[u] = edges[it->second].value;
    if (u < v) chosen.push_back(it->second);
  }
  // Each matching can spend each price only once. Their sum is twice the
  // returned objective, so coverage proves the bound in original units.
  for (const auto& edge : edges) {
    work.tick();
    if (prices[edge.u] + prices[edge.v] < edge.value)
      throw Failure("correctness_mismatch", "Suitor failed the half-approximation certificate");
  }
  return chosen;
}
}  // namespace graphmine::runtime
