#include <algorithm>
#include <array>
#include <fstream>
#include <locale>
#include <vector>
#include "gbbs_ktruss_protocol.hpp"

// One private, sequential invocation per process. Capture removal levels
// before the original table overwrites the first and final buckets.
static std::vector<std::array<std::size_t, 3>> removed_edges;
#include "KTruss.h"

namespace wire = graphmine_gbbs_ktruss;
int main(int argc, char** argv) {
  using namespace gbbs;
  using Graph = symmetric_graph<symmetric_vertex, empty>;
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  size_t vertices, m;
  if (!(in >> vertices >> m) || vertices > wire::max_vertices || m > wire::max_edges) return 2;
  // Isolates leave edge supports unchanged. Keep the m removed edges
  // below the original compaction trigger (>2*n) on every round.
  const auto n = std::max({vertices, (m+1)/2, std::size_t{1}});
  std::vector<std::vector<uintE>> adj(n);
  for (size_t i = 0; i < m; ++i) {
    uintE u, v;
    if (!(in >> u >> v) || u >= v || v >= vertices) return 2;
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
  removed_edges.reserve(m);
  KTruss_ht(graph);
  if (removed_edges.size() != m) return 3;
  std::sort(removed_edges.begin(), removed_edges.end());
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ' << vertices << ' ' << m << '\n';
  for (auto [u, v, level] : removed_edges)
    out << u << ' ' << v << ' ' << level + 2 << '\n';
  out.close();
  return out ? 0 : 4;
}
