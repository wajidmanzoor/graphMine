#include "suitor_protocol.hpp"
#include <fstream>
#include <map>
#include <vector>
#include "bMatching.h"

namespace {
// The native CSR destructor owns raw pointers. This view borrows its two
// arrays from vectors and detaches them on both normal and exceptional exits.
struct BorrowedCSR final : CSR {
  ~BorrowedCSR() {
    verPtr = nullptr;
    verInd = nullptr;
  }
};
}

int main(int argc, char** argv) {
  using namespace graphmine_suitor;
  if (argc != 3) return 1;
  std::ifstream in(argv[1]);
  int n, m;
  if (!(in >> n >> m) || n < 2 || n > max_vertices || m < 1 || m > max_edges) return 2;
  std::vector<std::map<int, int>> rows(n);
  for (int i = 0; i < m; ++i) {
    int u, v, rank;
    if (!(in >> u >> v >> rank) || u < 0 || u >= v || v >= n || rank < 0 || rank > m ||
        !rows[u].emplace(v, rank).second) return 3;
    rows[v].emplace(u, rank);
  }
  if (!(in >> std::ws).eof()) return 4;
  std::vector<int> offsets{0};
  std::vector<Edge> edges;
  BorrowedCSR graph;
  graph.nVer = n;
  graph.nEdge = 2 * m;
  graph.maxDeg = graph.rVer = graph.lVer = 0;
  for (const auto& row : rows) {
    graph.maxDeg = std::max(graph.maxDeg, static_cast<int>(row.size()));
    for (auto [v, weight] : row) edges.push_back({v, static_cast<float>(weight)});
    offsets.push_back(static_cast<int>(edges.size()));
  }
  graph.verPtr = offsets.data();
  graph.verInd = edges.data();
  std::vector<Node> matches(n);
  std::vector<Info> storage(n);
  for (int u = 0; u < n; ++u) matches[u].heap = &storage[u];
  std::vector<int> capacities(n, 1), locks(n), starts(n), ends(n);
  std::vector<char> marks(edges.size());
  omp_set_dynamic(0);
  omp_set_num_threads(1);
  bSuitorBPQD(&graph, capacities.data(), locks.data(), matches.data(), starts.data(),
              ends.data(), marks.data(), 1, 3, false);

  std::ofstream out(argv[2]);
  out << pin << ' ' << n << '\n';
  for (int u = 0; u < n; ++u) {
    const Node& node = matches[u];
    if (node.maxSize != 1 || node.curSize < 0 || node.curSize > 1) return 5;
    if (node.curSize == 0) {
      out << "-1 0\n";
      continue;
    }
    const Info& offer = node.heap[0];
    const auto edge = rows[u].find(offer.id);
    if (edge == rows[u].end() || edge->second <= 0 || offer.weight != edge->second) return 6;
    out << offer.id << ' ' << edge->second << '\n';
  }
  return out.flush() ? 0 : 7;
}
