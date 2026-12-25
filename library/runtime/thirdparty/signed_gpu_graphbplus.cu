// Use the original graphB+ kernels. Its driver writes stale host-side edge
// arrays. Capture the device CSR and per-edge signs after processCycles.
#include <numeric>
#include <tuple>
#include <vector>
#include <memory>
#include <fstream>
#define main graphbplus_original_cli
#include "graphBplus_02.cu"
#undef main

namespace {
void check(cudaError_t code) {
  if (code != cudaSuccess) {
    std::fprintf(stderr, "graphB+ CUDA error %s\n", cudaGetErrorString(code));
    std::exit(2);
  }
}
template<class T>
struct Buffer {
  T* data = nullptr;
  explicit Buffer(int size, const T* input = nullptr) {
    check(cudaMalloc(&data, size * sizeof(T)));
    if (input) check(cudaMemcpy(data, input, size * sizeof(T), cudaMemcpyHostToDevice));
  }
  ~Buffer() { cudaFree(data); }
  Buffer(const Buffer&) = delete;
  Buffer& operator=(const Buffer&) = delete;
  void copy(T* out, int size) const {
    check(cudaMemcpy(out, data, size * sizeof(T), cudaMemcpyDeviceToHost));
  }
};
}

int main(int argc, char** argv) {
  if (argc != 4 || std::string(argv[2]) != "1") return 2;
  check(cudaSetDevice(0));
  Graph g = readGraph(argv[1]);
  const int n = g.nodes, m = g.edges;
  if (n < 2 || n > 1024 || m < 2 || m > 2 * 65536) return 2;
  std::vector<int> roots(n);
  std::iota(roots.begin(), roots.end(), 0);
  std::partial_sort(roots.begin(), roots.begin() + 1, roots.end(), [&](int a, int b) {
    return g.nindex[a+1] - g.nindex[a] > g.nindex[b+1] - g.nindex[b];
  });
  const int root = roots[0];
  cudaDeviceProp prop{};
  check(cudaGetDeviceProperties(&prop, 0));
  constexpr int threads = ThreadsPerBlock;
  const int blocks = prop.multiProcessorCount * prop.maxThreadsPerMultiProcessor / threads;
  Buffer<int> offsets(n + 1, g.nindex), neighbors(m, g.nlist), weights(m, g.eweight);
  Buffer<int> cc(n), tree(m), negative(m), parent(n), queue(n), label(n), tail(1);
  Buffer<EdgeInfo> info(m);
  Buffer<bool> sign(m);
  init<<<blocks, threads>>>(m, n, neighbors.data, weights.data, cc.data, info.data,
                            tree.data, negative.data);
  init2<<<blocks, threads>>>(m, n, root, neighbors.data, parent.data, queue.data, label.data, tail.data);
  std::vector<int> border{0, 1};
  for (int level = 0; border.back() < n; ++level) {
    generateSpanningTree<<<blocks, threads>>>(n, offsets.data, neighbors.data, 17, info.data,
        parent.data, queue.data, level, tail.data, border[level], border[level+1]);
    int next = 0;
    tail.copy(&next, 1);
    if (next <= border.back() || next > n) return 3;
    border.push_back(next);
  }
  const int levels = static_cast<int>(border.size()) - 1;
  for (int i = levels - 1; i > 0; --i)
    rootcount<<<blocks, threads>>>(parent.data, queue.data, label.data, i, border[i], border[i+1]);
  check(cudaMemset(label.data + root, 0, sizeof(int)));
  for (int i = 0; i < levels; ++i)
    treelabel<<<blocks, threads>>>(n, offsets.data, neighbors.data, info.data, tree.data,
        negative.data, parent.data, queue.data, label.data, i, border[i], border[i+1]);
  inTreeUpdate<<<blocks, threads>>>(m, neighbors.data, tree.data);
  initMinus<<<blocks, threads>>>(m, n, offsets.data, neighbors.data, info.data, sign.data);
  processCycles<<<blocks, threads>>>(n, offsets.data, neighbors.data, label.data, info.data, sign.data);
  check(cudaGetLastError());
  std::vector<int> in_tree(m);
  auto minus = std::make_unique<bool[]>(m);
  neighbors.copy(g.nlist, m);
  tree.copy(in_tree.data(), m);
  sign.copy(minus.get(), m);
  std::ofstream out(argv[3]);
  out << "source node ID, destination node ID, percentage edge was in tree, percentage edge was negative\n";
  for (int u = 0; u < n; ++u)
    for (int j = g.nindex[u]; j < g.nindex[u+1]; ++j) {
      const int v = g.nlist[j] >> 1;
      if (v < 0 || v >= n || v == u || (in_tree[j] != 0 && in_tree[j] != 1)) return 4;
      // processCycles computes non-tree signs in this direction only.
      if (u < v)
        out << g.origID[u] << ',' << g.origID[v] << ',' << 100 * in_tree[j] << ','
            << 100 * minus[j] << '\n';
    }
  freeGraph(g);
  out.close();
  return out ? 0 : 5;
}
