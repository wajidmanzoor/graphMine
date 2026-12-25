#include <algorithm>
#include <fstream>
#include <numeric>
#include <stdexcept>
#include <vector>
#include "Graph.h"

namespace Gorder {
// The original DecreaseTop reads LinkedList[next] even when the list
// terminator is -1. IncrementKey can use the next header before resizing.
// Provide backing storage for both accesses. Inherit every heap operation.
class PaddedHeap final : public UnitHeap {
  ListElement* original_;
  std::vector<ListElement> storage_;
 public:
  explicit PaddedHeap(int n) : UnitHeap(n), original_(LinkedList), storage_(n + 1) {
    Header.resize(static_cast<std::size_t>(n) + 8);
    storage_.front() = {INT_MIN, -1, -1};
    std::copy_n(original_, n, storage_.data() + 1);
    LinkedList = storage_.data() + 1;
  }
  ~PaddedHeap() { LinkedList = original_; }
  PaddedHeap(const PaddedHeap&) = delete;
  PaddedHeap& operator=(const PaddedHeap&) = delete;
};
}  // namespace Gorder

// Graph.h and UnitHeap.h are already included. Only the local heap
// allocation inside GorderGreedy uses the padded storage.
#define UnitHeap PaddedHeap
#include "Graph.cpp"
#undef UnitHeap

namespace {
using Rows = std::vector<std::vector<int>>;

void check(const std::vector<int>& permutation, int n) {
  if (static_cast<int>(permutation.size()) != n) throw std::runtime_error("Incomplete ordering");
  std::vector<bool> seen(n);
  for (auto v : permutation) {
    if (v < 0 || v >= n || seen[v]) throw std::runtime_error("Invalid permutation");
    seen[v] = true;
  }
}

// Repack the simple undirected projection with the given old-to-new map.
// Preserve every vertex, and retain the initialization permutation that
// the command-line Transform method discards.
void pack(Gorder::Graph& graph, const Rows& rows, const std::vector<int>& position) {
  const int n = static_cast<int>(rows.size());
  graph.clear();
  graph.vsize = n;
  graph.graph.resize(n + 1);
  Rows relabeled(n);
  for (int u = 0; u < n; ++u)
    for (int v : rows[u]) relabeled[position[u]].push_back(position[v]);
  for (int u = 0; u < n; ++u) {
    auto& row = relabeled[u];
    std::sort(row.begin(), row.end());
    if (std::adjacent_find(row.begin(), row.end()) != row.end())
      throw std::runtime_error("Repeated adjacency");
    auto& vertex = graph.graph[u];
    vertex.instart = vertex.outstart = static_cast<int>(graph.outedge.size());
    vertex.indegree = vertex.outdegree = static_cast<int>(row.size());
    graph.outedge.insert(graph.outedge.end(), row.begin(), row.end());
  }
  graph.edgenum = static_cast<long long>(graph.outedge.size());
  graph.graph[n].instart = graph.graph[n].outstart = static_cast<int>(graph.edgenum);
  graph.inedge = graph.outedge;
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream input(argv[1]);
  int n, m, window;
  if (!(input >> n >> m >> window) || n < 2 || n > 4096 || m < 0 || m > 131072 ||
      window < 1 || window > 4096) return 3;
  Rows rows(n);
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(input >> u >> v) || u < 0 || u >= v || v >= n) return 4;
    rows[u].push_back(v);
    rows[v].push_back(u);
  }
  Gorder::Graph graph;
  std::vector<int> initial(n), rcm, refined;
  std::iota(initial.begin(), initial.end(), 0);
  pack(graph, rows, initial);
  graph.RCMOrder(rcm);
  check(rcm, n);
  pack(graph, rows, rcm);
  graph.GorderGreedy(refined, window);
  check(refined, n);
  std::ofstream output(argv[2]);
  output << "7ccdfe9315641525dd3e4c445b208ad010260dd6" << '\n';
  for (int i = 0; i < n; ++i) output << rcm[i] << ' ' << refined[i] << '\n';
  return output.flush() ? 0 : 5;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 6;
}
