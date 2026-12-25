#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <locale>
#include <vector>

#include "arb_nucleus_protocol.hpp"
#include "benchmarks/NucleusDecomposition/NucleusDecomposition.h"

namespace wire = graphmine_arb_nucleus;
int main(int argc, char** argv) {
  using namespace gbbs;
  using Graph = symmetric_graph<symmetric_vertex, empty>;
  if (argc != 3 || setenv("PARLAY_NUM_THREADS", "1", 1)) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  size_t n, m, r, s;
  if (!(in >> n >> m >> r >> s) || !wire::supported(n, r, s) || m > n*n/2) return 2;
  std::vector<std::vector<uintE>> adj(n);
  for (size_t i = 0; i < m; ++i) {
    uintE u, v;
    if (!(in >> u >> v) || u >= v || v >= n) return 2;
    adj[u].push_back(v);
    adj[v].push_back(u);
  }
  std::vector<vertex_data> rows(n);
  std::vector<Graph::edge_type> cols;
  for (size_t i = 0; i < n; ++i) {
    auto& row = adj[i];
    std::sort(row.begin(), row.end());
    if (std::adjacent_find(row.begin(), row.end()) != row.end()) return 2;
    rows[i] = {cols.size(), static_cast<uintE>(row.size())};
    for (auto node : row) cols.emplace_back(node, empty{});
  }
  Graph graph(rows.data(), n, cols.size(), []() {}, cols.data());
  // The release driver discards Peel's returned bucket array. Keep it and
  // use the upstream hash table to recover each supported clique.
  sequence<uintE> rank = get_ordering(graph, 3, 0.1);
  auto keep = [&](const uintE& a, const uintE& b, const empty&) { return rank[a] < rank[b]; };
  auto dg = filterGraph(graph, keep);
  auto degree = get_max_deg3(dg);
  nd_global_shift_factor = 1 + parlay::log2_up(n+1);
  if (r * nd_global_shift_factor >= 32) return 3;
  using Bucket = std::size_t;
  onetable::OnelevelHash<unsigned, nhash32, Bucket> table(r, dg, degree, nd_global_shift_factor);
  auto count = CountCliquesNuc(dg, s, r, degree, &table);
  std::vector<Bucket> supports(table.return_total());
  for (size_t i = 0; i < supports.size(); ++i) supports[i] = table.get_count(i);
  auto peel = Peel<Bucket>(graph, dg, r, s, &table, rank, 1, false, false);
  if (peel.size() != supports.size()) return 3;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ' << n << ' ' << r << ' ' << s << ' ' << count << ' '
      << std::count_if(supports.begin(), supports.end(), [](auto x) { return x != 0; }) << '\n';
  for (size_t i = 0; i < peel.size(); ++i) {
    if (!supports[i]) continue;
    uintE base[4]{};
    table.extract_clique(i, base, graph, r-1);
    for (size_t j = 0; j < r; ++j) out << base[j] << ' ';
    out << supports[i] << ' ' << peel[i] << '\n';
  }
  out.close();
  return out ? 0 : 4;
}
