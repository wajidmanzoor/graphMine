#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>
#include <tuple>
#include <vector>

#include "gbbs_parhac_protocol.hpp"
#include "parhac/ParHac.h"

namespace wire = graphmine_gbbs_parhac;

int main(int argc, char** argv) {
  using namespace aspen;
  using Base = symmetric_graph<float>;
  using Graph = traversable_graph<Base>;
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  std::size_t n, m;
  if (!(in >> n >> m) || n < 2 || n > wire::max_vertices ||
      m < n-1 || m > n*(n-1)/2) return 2;
  std::vector<std::vector<std::pair<uintE, float>>> adj(n);
  for (size_t i = 0; i < m; ++i) {
    uintE u, v;
    float w;
    if (!(in >> u >> v >> w) || u >= v || v >= n ||
        !(w >= 1.0f/4096 && w <= 4096)) return 2;
    // ParHac stops below 0.01. Give the smallest permitted input a value
    // of 64, so even one tie over 64 x 64 pairs exceeds this cutoff.
    // A power of two keeps the float significand and all orderings.
    w = std::ldexp(w, wire::scale_bits);
    adj[u].emplace_back(v, w);
    adj[v].emplace_back(u, w);
  }
  if (!wire::connected(adj)) return 2;
  parlay::sequence<Base::edge> edges(2*m);
  std::size_t next = 0;
  for (size_t i = 0; i < n; ++i) {
    auto& row = adj[i];
    std::sort(row.begin(), row.end());
    if (row.empty()) return 2;
    for (std::size_t j = 0; j < row.size(); ++j) {
      if (j && row[j-1].first == row[j].first) return 2;
      edges[next++] = Base::edge(i, Base::ngh_and_weight(row[j].first, row[j].second));
    }
  }
  cpam::commandLine options(1, argv);
  Graph graph(n, edges, options);
  auto dendrogram = ParHac(graph, wire::epsilon, false);
  if (dendrogram.size() != 2*n-1 || dendrogram.back().first != UINT_E_MAX) return 3;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::aspen_pin << ' ' << n << '\n' << std::setprecision(17);
  for (size_t i = 0; i+1 < dendrogram.size(); ++i) {
    auto [parent, threshold] = dendrogram[i];
    if (parent < n || parent <= i || parent >= dendrogram.size() ||
        !std::isfinite(threshold) || threshold <= 0) return 3;
    out << i << ' ' << parent << ' ' << std::ldexp(threshold, -wire::scale_bits) << '\n';
  }
  out.close();
  return out ? 0 : 4;
}
