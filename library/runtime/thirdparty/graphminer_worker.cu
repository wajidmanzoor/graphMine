// Load CUB before GraphMiner's WARPS_PER_BLOCK macro, including for Pangolin.
#include <cub/cub.cuh>
#include "graphminer_protocol.hpp"
#include "src/pangolin/motif/base.cu"
#include "src/motif/gpu_kernels/triangle_edge_warp.cuh"
#include "src/motif/gpu_kernels/wedge_edge_warp.cuh"
#include "src/motif/gpu_kernels/motif4_edge_warp.cuh"

namespace wire = graphmine_graphminer;

namespace {
struct InputGraph final : Graph {
  explicit InputGraph(const VertexLists &rows) {
    eidType arcs = 0;
    is_directed_ = is_bipartite = false;
    has_reverse = true;
    max_degree = 0;
    for (const auto &row : rows) {
      arcs += row.size();
      max_degree = std::max(max_degree, static_cast<vidType>(row.size()));
    }
    allocateFrom(rows.size(), arcs);
    reverse_vertices = vertices;
    reverse_edges = edges;
    VertexSet::MAX_DEGREE = max_degree;
    eidType offset = 0;
    for (vidType u = 0; u < V(); ++u) {
      for (auto v : rows[u]) constructEdge(offset++, v);
      fixEndEdge(u, offset);
    }
  }
};

void check(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

// Use the original split 3-motif kernels. gpu_base.cu tries cudaMalloc(0)
// for its unused 3-vertex frontier. The 4-motif warp kernel needs two lists.
void graphminer(Graph &graph, unsigned k, std::vector<uint64_t> &counts) {
  GraphGPU gpu(graph);
  gpu.init_edgelist(graph);
  const auto m = graph.E();
  const auto degree = graph.get_max_degree();
  const int blocks = (m + WARPS_PER_BLOCK - 1) / WARPS_PER_BLOCK;
  AccType *bins;
  check(cudaMalloc(&bins, counts.size() * sizeof(AccType)));
  check(cudaMemset(bins, 0, counts.size() * sizeof(AccType)));
  vidType *lists = nullptr;
  if (k == 3) {
    triangle_warp_edge<<<blocks, BLOCK_SIZE>>>(m, gpu, nullptr, degree, bins);
    check(cudaGetLastError());
    wedge_warp_edge<<<blocks, BLOCK_SIZE>>>(m, gpu, nullptr, degree, bins);
  } else {
    check(cudaMalloc(&lists, 2ULL * blocks * WARPS_PER_BLOCK * degree * sizeof(vidType)));
    motif4_warp_edge<<<blocks, BLOCK_SIZE>>>(m, gpu, lists, degree, bins);
  }
  check(cudaGetLastError());
  check(cudaDeviceSynchronize());
  std::vector<AccType> result(counts.size());
  check(cudaMemcpy(result.data(), bins, counts.size() * sizeof(AccType), cudaMemcpyDeviceToHost));
  std::copy(result.begin(), result.end(), counts.begin());
  if (lists) check(cudaFree(lists));
  check(cudaFree(bins));
}
}  // namespace

int main(int argc, char **argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  int format, n, m;
  unsigned mask;
  std::string pin, backend, extra;
  if (!(in >> format >> pin >> backend >> n >> m >> mask) || format != wire::version ||
      pin != wire::pin || !wire::supported(backend) || n < 0 || n > wire::max_vertices ||
      m < 0 || m > n * (n-1) / 2 || !mask || mask > 3) return 3;
  VertexLists rows(n);
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(in >> u >> v) || u < 0 || u >= v || v >= n) return 4;
    rows[u].push_back(v);
    rows[v].push_back(u);
  }
  if (in >> extra) return 5;
  for (auto &row : rows) {
    std::sort(row.begin(), row.end());
    if (std::adjacent_find(row.begin(), row.end()) != row.end()) return 6;
  }
  check(cudaSetDevice(0));
  std::ofstream out(argv[2]);
  out << format << ' ' << pin << ' ' << backend << ' ' << n << ' ' << m << ' ' << mask << '\n';
  for (unsigned k = 3; k <= 4; ++k) {
    if (!(mask & (1U << (k-3)))) continue;
    // A separate (k-1)-vertex path gives a nonempty initial edge list and
    // Pangolin extension frontier. No connected k-set can touch this path.
    auto padded = rows;
    padded.resize(n + k - 1);
    for (unsigned i = 1; i < k - 1; ++i) {
      padded[n+i-1].push_back(n+i);
      padded[n+i].push_back(n+i-1);
    }
    InputGraph graph(padded);
    std::vector<uint64_t> counts(k == 3 ? 2 : 6);
    if (backend == wire::pangolin) MotifSolver(graph, k, counts);
    else graphminer(graph, k, counts);
    check(cudaGetLastError());
    check(cudaDeviceSynchronize());
    out << k;
    for (auto count : counts) out << ' ' << count;
    out << '\n';
  }
  out.close();
  return out ? 0 : 7;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 8;
}
