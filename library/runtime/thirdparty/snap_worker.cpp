#include <fstream>
#include <iomanip>
#include <string>
#include <omp.h>
#include "Snap.h"
#include "agmfast.h"

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream request(argv[1]);
  int n, m, count;
  std::string digest, extra;
  if (!(request >> digest >> n >> m >> count) ||
      digest != "6924a035aabd1ce0a547b94e995e142f29eb5040" ||
      n < 3 || n > 512 || m < 1 || m > 10000 ||
      count < 1 || count > n || count > 32) return 3;
  omp_set_num_threads(1);
  PUNGraph graph = TUNGraph::New();
  for (int u = 0; u < n; ++u) graph->AddNode(u);
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(request >> u >> v) || u < 0 || u >= v || v >= n || graph->IsEdge(u, v)) return 4;
    graph->AddEdge(u, v);
  }
  if (request >> extra) return 5;

  // Original examples/bigclam/bigclam.cpp single-threaded, fixed-rank path.
  TAGMFast model(graph, 10, 10);
  model.NeighborComInit(count);
  const int steps = model.MLEGradAscent(0.0001, 1000 * graph->GetNodes(), "", 0.05, 0.3);
  TVec<TIntV> groups;
  model.GetCmtyVV(groups);
  std::ofstream out(argv[2]);
  out << std::setprecision(17) << digest << ' ' << n << ' ' << count << ' '
      << steps << ' ' << model.Likelihood(false) << ' ' << groups.Len() << '\n';
  for (int u = 0; u < n; ++u) {
    for (int c = 0; c < count; ++c) out << model.GetCom(u, c) << ' ';
    out << '\n';
  }
  for (int i = 0; i < groups.Len(); ++i) {
    out << groups[i].Len();
    for (int j = 0; j < groups[i].Len(); ++j) out << ' ' << groups[i][j].Val;
    out << '\n';
  }
  out.close();
  return out ? 0 : 6;
} catch (...) { return 7; }
