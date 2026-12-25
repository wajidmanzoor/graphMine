// The CLI drops its final labels. Observe the application arrays only at
// release, with all framework headers already included as in the BFS worker.
#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>
#include "ligra_components_protocol.hpp"

#define main ligra_unused_benchmark_main
#include "ligra.h"
#undef main

namespace {
std::vector<uintE> labels;
void release_array(uintE* data, long n, std::string_view name) {
  if (name == "IDs" || name == "Parents") labels.assign(data, data + n);
  std::free(data);
}
}  // namespace

#define free(values) release_array(values, n, #values)
#include "../apps/BFSCC.C"
namespace propagation {
#include "../apps/Components.C"
}
namespace shortcut {
#include "../apps/Components-Shortcut.C"
}
#undef free

namespace wire = graphmine_ligra_components;
int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, method, extra;
  std::size_t n, m;
  if (!(in >> pin >> method >> n >> m) || pin != wire::pin || !wire::accepts(method) ||
      !n || n > wire::max_vertices || m > wire::max_edges) return 3;
  std::vector<std::vector<uintE>> adj(n);
  std::pair<uintE, uintE> previous{0, 0};
  for (std::size_t i = 0; i < m; ++i) {
    uintE u, v;
    if (!(in >> u >> v) || u >= v || v >= n || std::make_pair(u, v) <= previous) return 4;
    previous = {u, v};
    adj[u].push_back(v);
    adj[v].push_back(u);
  }
  if (in >> extra) return 5;
  std::vector<symmetricVertex> vertices;
  vertices.reserve(n);
  for (auto& row : adj) vertices.emplace_back(row.data(), row.size());
  // Adjacency and vertices are borrowed for this call, as in ligra_bfs_worker.
  graph<symmetricVertex> input(vertices.data(), n, 2 * m, nullptr);
  commandLine options(1, argv);
  if (method == wire::bfs) Compute(input, options);
  else if (method == wire::shortcut) shortcut::Compute(input, options);
  else propagation::Compute(input, options);
  if (labels.size() != n) return 6;
  std::ofstream out(argv[2]);
  out << pin << ' ' << method << ' ' << n << '\n';
  for (auto v : labels) out << v << '\n';
  out.close();
  return out ? 0 : 7;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 8;
}
