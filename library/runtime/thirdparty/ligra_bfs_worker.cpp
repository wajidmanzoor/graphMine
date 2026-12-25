// Only the benchmark's final release sees the parent observer. Include all
// Ligra internals first so that their allocator calls retain their normal ABI.
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

#include "ligra_bfs_protocol.hpp"
#define main ligra_unused_benchmark_main
#include "ligra.h"
#undef main

namespace {
std::vector<uintE> parents;
void export_parents(uintE* values, long vertices) {
  parents.assign(values, values + vertices);
  std::free(values);
}
}  // namespace

#define free(values) export_parents(values, n)
#include "../apps/BFS.C"
#undef free

namespace wire = graphmine_ligra_bfs;
static_assert(sizeof(uintE) == 4 && UINT_E_MAX == wire::unreachable);

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string commit, extra;
  unsigned version;
  std::size_t n, m, count;
  if (!(in >> version >> commit >> n >> m >> count) || version != wire::version ||
      commit != wire::pin || !wire::within_limits(n, m, count)) return 3;
  std::vector<uintE> roots(count);
  for (auto& source : roots)
    if (!(in >> source) || source >= n) return 4;
  std::vector<std::vector<uintE>> incoming(n), outgoing(n);
  std::size_t seen = 0;
  for (uintE u = 0; u < n; ++u) {
    std::size_t degree;
    if (!(in >> degree) || degree > m - seen || degree >= n) return 5;
    auto& row = outgoing[u];
    row.reserve(degree);
    for (std::size_t i = 0; i < degree; ++i) {
      uintE v;
      if (!(in >> v) || v >= n || v == u || (!row.empty() && v <= row.back())) return 6;
      row.push_back(v);
      incoming[v].push_back(u);
    }
    seen += degree;
  }
  if (seen != m || in >> extra) return 7;
  // Vectors own the storage, so do not call graph::del on this borrowed view.
  std::vector<asymmetricVertex> vertices;
  vertices.reserve(n);
  for (uintE v = 0; v < n; ++v)
    vertices.emplace_back(incoming[v].data(), outgoing[v].data(), incoming[v].size(), outgoing[v].size());
  graph<asymmetricVertex> input(vertices.data(), n, m, nullptr);
  std::ofstream out(argv[2]);
  out << version << ' ' << commit << ' ' << n << ' ' << count << '\n';
  for (auto source : roots) {
    auto root = std::to_string(source);
    char flag[] = "-r";
    char* options[] = {argv[0], flag, root.data()};
    parents.clear();
    Compute(input, commandLine(3, options));
    if (parents.size() != n || parents[source] != source) return 8;
    out << source;
    for (auto parent : parents) out << ' ' << parent;
    out << '\n';
  }
  out.close();
  return out ? 0 : 9;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 10;
}
