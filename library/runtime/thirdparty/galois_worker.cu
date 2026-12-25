#include "galois_protocol.hpp"
#include <algorithm>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

// One generated application per process. The two upstream gg_main definitions
// have the same external symbols and share the GGC runtime's global state.
#include "csr_graph.cu"
#include "ggc_rt.cu"
#if GRAPHMINE_GALOIS_FOREST
#include "galois_mst.cuh"
#else
#include "independentset/mis.cu"
#endif

namespace gl = graphmine_galois;

// The generated code calls this host hook. Serial CUDA worklists avoid
// concurrent reads and writes of node_data and spinning ticket locks.
void kernel_sizing(CSRGraph&, dim3& blocks, dim3& threads) {
  blocks = dim3(1);
  threads = dim3(1);
}

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, extra;
  CSRGraph host, device;
  if (!(in >> pin >> host.nnodes >> host.nedges) || pin != gl::pin ||
      host.nnodes == 0 || host.nnodes > gl::vertices || host.nedges > gl::arcs ||
      host.nedges % 2 || (GRAPHMINE_GALOIS_FOREST && !host.nedges)) return 2;
  if (!host.allocOnHost()) return 3;
  for (unsigned u = 0; u < host.nnodes; ++u) {
    unsigned degree;
    const auto start = host.row_start[u];
    if (!(in >> degree) || degree > host.nedges - start) return 2;
    host.row_start[u+1] = start + degree;
    for (auto i = start; i < start + degree; ++i) {
      auto& v = host.edge_dst[i];
      auto& w = host.edge_data[i];
      if (!(in >> v >> w) || v >= host.nnodes || v == u || (i > start && v <= host.edge_dst[i-1]) ||
          w < 1 || w > static_cast<int>(host.nedges)) return 2;
    }
  }
  if (host.row_start[host.nnodes] != host.nedges || in >> extra) return 2;
  for (unsigned u = 0; u < host.nnodes; ++u) {
    for (auto i = host.row_start[u]; i < host.row_start[u+1]; ++i) {
      const auto v = host.edge_dst[i];
      const auto end = host.edge_dst + host.row_start[v+1];
      const auto back = std::lower_bound(host.edge_dst + host.row_start[v], end, u);
      if (back == end || *back != u || host.edge_data[back - host.edge_dst] != host.edge_data[i]) return 2;
    }
  }
  ggc_set_gpu_device(0);
  host.copy_to_gpu(device);
  gg_main(host, device);
  check_cuda(cudaGetLastError());
  check_cuda(cudaDeviceSynchronize());
  std::ofstream out(argv[2]);
  out << gl::pin << ' ' << host.nnodes << ' ';
#if GRAPHMINE_GALOIS_FOREST
  const int count = el.nitems();
  if (count < 1 || count >= static_cast<int>(host.nnodes)) return 3;
  std::vector<int> selected(count);
  check_cuda(cudaMemcpy(selected.data(), el.dl, count * sizeof(int), cudaMemcpyDeviceToHost));
  out << count;
  for (int edge : selected) out << ' ' << edge;
#else
  check_cuda(cudaMemcpy(host.node_data, device.node_data, host.nnodes * sizeof(int), cudaMemcpyDeviceToHost));
  for (unsigned u = 0; u < host.nnodes; ++u) {
    if (host.node_data[u] != MARKED && host.node_data[u] != NON_INDEPENDENT) return 3;
    out << (host.node_data[u] == MARKED ? '1' : '0');
  }
#endif
  host.dealloc();
  device.dealloc();
  return (out << '\n').flush() ? 0 : 3;
}
