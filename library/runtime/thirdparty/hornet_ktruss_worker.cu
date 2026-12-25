// Host adapter to the historical KTruss fixed-k API in hornet-gt/hornet.
#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <vector>

#include "hornet_ktruss_protocol.hpp"
#include "Static/KTruss/KTruss.cuh"

namespace wire = graphmine_hornet_ktruss;

namespace {
struct Batch {
  int level = 0;
  int round = 0;
};
Batch removed[wire::max_vertices][wire::max_vertices];
int size, round_id, remaining;

void copy(void* dst, const void* src, size_t bytes) {
  if (cudaMemcpy(dst, src, bytes, cudaMemcpyDeviceToHost) != cudaSuccess) std::exit(3);
}
}  // namespace

namespace custinger_alg {
// Select this overload only for the typed KTrussData pointer. Invoke the
// original template with its original void* interface, then read the batch
// before bind() mirrors the arcs and the original deletion rebuilds adjacency.
template<void (*Op)(const custinger::Vertex&, void*)>
void forAllVertices(const custinger::cuStinger& graph, KTrussData* state) {
  forAllVertices<Op>(graph, static_cast<void*>(state));
}

template<>
void forAllVertices<ktruss_operators::findUnderK>(const custinger::cuStinger& graph, KTrussData* state) {
  forAllVertices<ktruss_operators::findUnderK>(graph, static_cast<void*>(state));
  int count, k;
  copy(&count, &state->counter, sizeof(count));
  if (!count) return;
  if (count < 0 || count > remaining || count % 2) std::exit(4);
  copy(&k, &state->maxK, sizeof(k));
  if (k < 3 || k > size + 1) std::exit(4);
  int* src;
  int* dst;
  copy(&src, &state->src, sizeof(src));
  copy(&dst, &state->dst, sizeof(dst));
  std::vector<int> from(count), to(count);
  copy(from.data(), src, count * sizeof(int));
  copy(to.data(), dst, count * sizeof(int));
  ++round_id;
  for (int i = 0; i < count; ++i) {
    const int u = from[i], v = to[i];
    if (u < 0 || u >= size || v < 0 || v >= size || u == v || removed[u][v].level) std::exit(4);
    removed[u][v] = {k - 1, round_id};
  }
  for (int i = 0; i < count; ++i)
    if (removed[to[i]][from[i]].round != round_id) std::exit(4);
  remaining -= count;
}
}  // namespace custinger_alg

#include "algorithms/src/Static/KTruss/KTruss.cu"

int main(int argc, char** argv) try {
  using namespace custinger;
  using namespace custinger_alg;
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  int m;
  std::string pin, extra;
  if (!(in >> pin >> size >> m) || pin != wire::pin || size < 2 || size > wire::max_vertices ||
      m < 1 || m > wire::max_edges || m > size * (size - 1) / 2) return 2;
  std::vector<std::pair<int, int>> edges(m);
  std::vector<std::vector<int>> rows(size);
  for (auto& e : edges) {
    if (!(in >> e.first >> e.second) || e.first < 0 || e.first >= e.second || e.second >= size) return 2;
    rows[e.first].push_back(e.second);
    rows[e.second].push_back(e.first);
  }
  if (in >> extra) return 2;
  std::vector<int> offsets(1, 0), columns, weights(2 * m);
  for (auto& row : rows) {
    std::sort(row.begin(), row.end());
    if (std::adjacent_find(row.begin(), row.end()) != row.end()) return 2;
    columns.insert(columns.end(), row.begin(), row.end());
    offsets.push_back(columns.size());
  }
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  remaining = 2 * m;
  cuStingerInit init(size, remaining, offsets.data(), columns.data());
  init.insertEdgeData(weights.data());
  cuStinger graph(init);
  BatchUpdate update(remaining);
  KTruss solver(graph, update);
  solver.setInitParameters(size, remaining, 1, 32, 0, size, 32);
  solver.init();
  solver.copyOffsetArrayHost(offsets.data());
  solver.reset();
  // The command-line benchmark's maximum-only run() has a different
  // stopping rule. Use the public fixed-k solver on the same shrinking graph.
  for (int k = 3; k <= size + 1 && remaining; ++k) {
    solver.runForK(k);
    if (cudaDeviceSynchronize() != cudaSuccess || cudaGetLastError() != cudaSuccess) return 3;
  }
  if (remaining) return 4;
  std::ofstream out(argv[2]);
  out << wire::pin << ' ' << size << ' ' << m << '\n';
  for (const auto& e : edges) {
    const auto b = removed[e.first][e.second];
    if (!b.level) return 4;
    out << e.first << ' ' << e.second << ' ' << b.level << ' ' << b.round << '\n';
  }
  out.close();
  return out ? 0 : 5;
} catch (const std::exception&) {
  return 5;
}
