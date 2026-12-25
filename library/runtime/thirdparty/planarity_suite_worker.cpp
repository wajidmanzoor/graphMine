#include <algorithm>
#include <fstream>
#include <string>
#include <utility>

#include "c/graphLib.h"
#include "planarity_suite_protocol.hpp"
namespace limits = graphmine::runtime::planarity_suite;

struct Owner {
  graphP ptr;
  ~Owner() { if (ptr) gp_Free(&ptr); }
};

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  std::ifstream input(argv[1]);
  int n, m;
  std::string digest, extra;
  if (!(input >> digest >> n >> m) || digest != limits::pin ||
      n < 0 || n > limits::max_vertices || m < 0 || m > limits::max_edges) return 3;

  Owner graph{gp_New()};
  auto g = graph.ptr;
  // Upstream requires a positive capacity. The dummy isolate has no edges
  // or output rows and cannot change the empty graph's planarity.
  if (!g || gp_EnsureVertexCapacity(g, std::max(1, n)) != OK ||
      (m && gp_EnsureEdgeCapacity(g, m) != OK)) return 4;
  const int first = gp_LowerBoundVertices(g);
  std::pair<int, int> previous{-1, -1};
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(input >> u >> v) || u < 0 || u >= v || v >= n ||
        std::make_pair(u, v) <= previous) return 5;
    if (gp_AddEdge(g, first + u, 0, first + v, 0) != OK) return 6;
    previous = {u, v};
  }
  if (input >> extra) return 7;
  Owner original{gp_DupGraph(g)};
  if (!original.ptr) return 8;
  const int status = gp_Embed(g, EMBEDFLAGS_PLANAR);
  if ((status != OK && status != NONEMBEDDABLE) ||
      gp_TestEmbedResultIntegrity(g, original.ptr, status) != status ||
      gp_SortVertices(g) != OK) return 9;

  std::ofstream out(argv[2]);
  out << limits::pin << ' ' << n << ' ' << (status == OK) << '\n';
  int remaining = 2 * m;
  for (int u = first; u < first + n; ++u) {
    for (int e = gp_GetFirstEdge(g, u); gp_IsEdge(g, e); e = gp_GetNextEdge(g, e)) {
      const int v = gp_GetNeighbor(g, e);
      if (v < first || v >= first + n || v == u || --remaining < 0) return 10;
      out << v - first << ' ';
    }
    out << -1 << '\n';
  }
  out.close();
  return out && (status != OK || !remaining) ? 0 : 11;
}
