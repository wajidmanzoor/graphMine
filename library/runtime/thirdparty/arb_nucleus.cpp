#include "arb_nucleus.hpp"
#include "family_util.hpp"
#include "extension_worker.hpp"

#include <deque>
#include <fstream>
#include <locale>

namespace graphmine::runtime {
bool arb_nucleus_compiled() noexcept { return true; }

namespace {
using namespace family_util;
namespace wire = graphmine_arb_nucleus;

[[noreturn]] void mismatch() {
  throw Failure("correctness_mismatch", "Arb-Nucleus clique support or peel certificate is invalid");
}

struct Clique {
  Vertices vertices;
  std::size_t initial = 0, number = 0;
  std::vector<std::size_t> incident;
};
using Supports = std::vector<std::vector<std::size_t>>;

// Verify the supplied numbers, including tied levels. At level k, every
// labeled clique has at least k intact supports. Removing that level in
// an order with at most k live supports proves it cannot survive k+1.
void certify(const std::vector<Clique>& rows, const Supports& supports, Work& work) {
  std::map<std::size_t, std::vector<std::size_t>> levels;
  std::vector<std::size_t> remaining;
  for (std::size_t i = 0; i < rows.size(); ++i) {
    const auto& row = rows[i];
    if (row.incident.size() != row.initial || row.number > row.initial) mismatch();
    levels[row.number].push_back(i);
    remaining.push_back(row.initial);
  }
  std::vector<bool> removed(supports.size());
  for (const auto& [k, indices] : levels) {
    std::deque<std::size_t> ready;
    for (auto i : indices) {
      work.tick();
      if (remaining[i] < k) mismatch();
      if (remaining[i] == k) ready.push_back(i);
    }
    std::size_t done = 0;
    while (!ready.empty()) {
      const auto i = ready.front();
      ready.pop_front();
      ++done;
      for (auto edge : rows[i].incident) {
        work.tick();
        if (removed[edge]) continue;
        removed[edge] = true;
        for (auto j : supports[edge]) {
          if (!remaining[j]) mismatch();
          if (--remaining[j] == k && rows[j].number == k) ready.push_back(j);
        }
      }
    }
    if (done != indices.size()) mismatch();
  }
}

// Only s-cliques with every r-subset present connect surviving rows.
void groups_at(const Graph& graph, const std::vector<Clique>& rows, const Supports& supports,
               std::uint64_t k, json::array& nuclei, json::array& groups, Work& work) {
  std::vector<bool> seen(rows.size()), visited(supports.size());
  for (std::size_t i = 0; i < rows.size(); ++i) {
    if (seen[i] || rows[i].number < k) continue;
    seen[i] = true;
    std::vector<std::size_t> members{i};
    std::set<VertexIndex> vertices;
    std::size_t count = 0;
    for (std::size_t pos = 0; pos < members.size(); ++pos) {
      const auto& row = rows[members[pos]];
      vertices.insert(row.vertices.begin(), row.vertices.end());
      for (auto edge : row.incident) {
        work.tick();
        if (visited[edge]) continue;
        visited[edge] = true;
        const auto& incident = supports[edge];
        if (std::any_of(incident.begin(), incident.end(),
                        [&](auto j) { return rows[j].number < k; })) continue;
        ++count;
        for (auto j : incident)
          if (!seen[j]) {
            seen[j] = true;
            members.push_back(j);
          }
      }
    }
    if (!count) mismatch();
    std::sort(members.begin(), members.end());
    json::array indices;
    for (auto member : members) indices.push_back(member);
    groups.push_back(ids(graph, Vertices(vertices.begin(), vertices.end())));
    nuclei.push_back(json::object{{"clique_indices", indices}, {"vertices", groups.back()},
                                  {"s_clique_count", count}});
  }
}
}  // namespace

json::object arb_nucleus(const Graph& graph, const json::object& args, const std::string&, int,
                         Work& work) {
  using namespace family_util;
  fields(args, {"r", "s", "requested_k"});
  const auto r = natural(args, "r", 3, 2), s = natural(args, "s", 4, 3);
  const auto requested = limit(args, "requested_k");
  const auto n = graph.vertex_count();
  require(r < s && s <= 5, "Nucleus decomposition needs 2 <= r < s <= 5");
  if (graph.directed() || !wire::supported(n, r, s))
    throw Failure("unsupported_input", "Arb-Nucleus requires an undirected graph with at most 24 vertices");
  const auto adj = adjacency(graph, work);
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "graph", reply = temp.path / "peel";
  std::size_t arcs = 0;
  for (const auto& list : adj) arcs += list.size();
  {
    std::ofstream out(request);
    out.imbue(std::locale::classic());
    out << n << ' ' << arcs/2 << ' ' << r << ' ' << s << '\n';
    for (VertexIndex u = 0; u < n; ++u)
      for (auto v : adj[u])
        if (u < v) out << u << ' ' << v << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write nucleus graph");
  }
  extension_worker::invoke("arb-nucleus", reinterpret_cast<const void*>(&arb_nucleus_compiled),
                           request, reply, temp, work);
  std::ifstream in(reply);
  in.imbue(std::locale::classic());
  std::string pin, more;
  std::size_t size, small, large, count, positive;
  if (!(in >> pin >> size >> small >> large >> count >> positive) ||
      pin != wire::pin || size != n || small != r || large != s) mismatch();

  // The solver stores only r-cliques that belong to an s-clique. Enumerate
  // canonical rows to restore all zeroes and check the returned keys.
  std::vector<Clique> rows;
  std::map<Vertices, std::size_t> index;
  each_clique(adj, r, r, work, [&](const Vertices& v) {
    work.output(rows.size()+1);
    index.emplace(v, rows.size());
    rows.push_back({v, 0, 0, {}});
    return true;
  });
  if (positive > rows.size()) mismatch();
  std::size_t maximum = 0;
  for (std::size_t i = 0; i < positive; ++i) {
    work.tick(r);
    Vertices v(r);
    for (auto& u : v) if (!(in >> u) || u >= n) mismatch();
    const auto found = index.find(v);
    if (found == index.end()) mismatch();
    auto& row = rows[found->second];
    if (row.initial || !(in >> row.initial >> row.number) || !row.initial || !row.number) mismatch();
    maximum = std::max(maximum, row.number);
  }
  if (in >> more || !in.eof()) mismatch();
  Supports supports;
  each_clique(adj, s, s, work, [&](const Vertices& v) {
    const auto edge = supports.size();
    supports.emplace_back();
    combinations(s, r, work, [&](const Vertices& positions) {
      Vertices subset;
      for (auto pos : positions) subset.push_back(v[pos]);
      const auto i = index.at(subset);
      rows[i].incident.push_back(edge);
      supports.back().push_back(i);
      return true;
    });
    return true;
  });
  if (count != supports.size()) mismatch();
  certify(rows, supports, work);

  const auto threshold = requested.value_or(maximum);
  json::array nuclei, groups, scores;
  if (threshold) groups_at(graph, rows, supports, threshold, nuclei, groups, work);
  work.output(rows.size() + groups.size());
  for (const auto& row : rows)
    scores.push_back(json::object{{"vertices", ids(graph, row.vertices)},
                                  {"initial_support", row.initial}, {"nucleus_number", row.number}});
  return output({{"r", r}, {"s", s}, {"requested_k", requested ? json::value(*requested) : nullptr}},
                {{"cliques", scores}, {"s_clique_count", count}, {"maximum_nucleus_number", maximum},
                 {"selected_k", threshold ? json::value(threshold) : nullptr}, {"nuclei", nuclei}},
                {{"cliques", result_port("table", scores)}, {"nuclei", result_port("vertex_groups", groups)},
                 {"maximum", result_port("scalar", maximum)}});
}
}  // namespace graphmine::runtime
