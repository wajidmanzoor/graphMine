#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>
#include <tuple>
#include <vector>

#include "gbbs_parhac_protocol.hpp"
#include "ParallelHAC.h"
#include "HACConfiguration.h"

namespace wire = graphmine_gbbs_parhac;

int main(int argc, char** argv) {
  using namespace gbbs;
  using Graph = symmetric_graph<symmetric_vertex, float>;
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
    adj[u].emplace_back(v, w);
    adj[v].emplace_back(u, w);
  }
  if (!wire::connected(adj)) return 2;
  std::vector<vertex_data> rows(n);
  std::vector<Graph::edge_type> cols;
  for (size_t i = 0; i < n; ++i) {
    auto& row = adj[i];
    std::sort(row.begin(), row.end());
    if (row.empty()) return 2;
    rows[i] = {cols.size(), static_cast<uintE>(row.size())};
    for (std::size_t j = 0; j < row.size(); ++j) {
      if (j && row[j-1].first == row[j].first) return 2;
      cols.emplace_back(row[j].first, row[j].second);
    }
  }
  Graph graph(rows.data(), n, cols.size(), []() {}, cols.data());
  auto weights = ApproxAverageLinkage<Graph, SimilarityClustering, ActualWeight>(graph);
  auto dendrogram = clustering::ParallelUPGMA(graph, weights, wire::epsilon, true);
  if (dendrogram.size() != 2*n-1 || dendrogram.back().first != UINT_E_MAX) return 3;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ' << n << '\n' << std::setprecision(17);
  for (size_t i = 0; i+1 < dendrogram.size(); ++i) {
    auto [parent, threshold] = dendrogram[i];
    if (parent < n || parent <= i || parent >= dendrogram.size() ||
        !std::isfinite(threshold) || threshold <= 0) return 3;
    out << i << ' ' << parent << ' ' << threshold << '\n';
  }
  out.close();
  return out ? 0 : 4;
}
