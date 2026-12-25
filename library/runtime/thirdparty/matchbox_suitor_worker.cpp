#include "suitor_protocol.hpp"
#include "matchbox_suitor_protocol.hpp"
#include "matchbox_suitor/defs.h"

#include <fstream>
#include <map>
#include <vector>

int main(int argc, char** argv) {
  if (argc != 3) return 1;
  std::ifstream in(argv[1]);
  int n, m;
  if (!(in >> n >> m) || n < 2 || n > graphmine_suitor::max_vertices ||
      m < 1 || m > graphmine_suitor::max_edges) return 2;
  std::vector<std::map<int, int>> rows(n);
  std::vector<bool> used(m+1);
  for (int i = 0; i < m; ++i) {
    int u, v, rank;
    if (!(in >> u >> v >> rank) || u < 0 || u >= v || v >= n || rank < 0 || rank > m ||
        (rank && used[rank]) || !rows[u].emplace(v, rank).second) return 3;
    used[rank] = true;
    rows[v].emplace(u, rank);
  }
  if (!(in >> std::ws).eof()) return 4;
  std::vector<long> offsets{0};
  std::vector<edge> csr;
  csr.reserve(2*m);
  for (int u = 0; u < n; ++u) {
    for (const auto& [v, rank] : rows[u])
      csr.push_back({u, v, static_cast<double>(rank)});
    offsets.push_back(static_cast<long>(csr.size()));
  }
  graph input{n, n, m, offsets.data(), csr.data()};
  std::vector<long> mate(n, -1);
  algoEdgeApproxDominatingEdgesSuitorSerialNew(&input, mate.data());

  std::ofstream out(argv[2]);
  out << graphmine_matchbox_suitor::pin << ' ' << n << '\n';
  for (int u = 0; u < n; ++u) {
    const auto v = mate[u];
    if (v == -1) {
      out << "-1 0\n";
      continue;
    }
    if (v < 0 || v >= n || v == u || mate[v] != u) return 5;
    const auto it = rows[u].find(static_cast<int>(v));
    if (it == rows[u].end() || it->second <= 0) return 6;
    out << v << ' ' << it->second << '\n';
  }
  out.close();
  return out ? 0 : 7;
}
