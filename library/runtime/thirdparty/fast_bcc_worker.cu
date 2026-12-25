#include <chrono>
#include <cstdint>
#include <fstream>
#include <numeric>
#include <string>
#include <vector>

#include "common.hxx"
#include "rst.hxx"
#include "tags.hxx"
#include "cc.hxx"
#include "fast_bcc_protocol.hpp"

namespace wire = graphmine_fast_bcc;

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, extra;
  std::size_t n, m;
  if (!(in >> pin >> n >> m) || pin != wire::pin || n <= wire::prefix ||
      n > wire::max_vertices + wire::prefix + 1 || (n - 1) % 1024 == 0 ||
      m < n || m > wire::max_edges + n)
    return 2;
  // The upstream Euler tour has one root. Check the connected, augmented
  // edge list before allowing it to index the N-1 spanning tree edges.
  std::vector<int> parent(n);
  std::iota(parent.begin(), parent.end(), 0);
  auto find_root = [&](int v) {
    while (parent[v] != v) {
      parent[v] = parent[parent[v]];
      v = parent[v];
    }
    return v;
  };
  std::size_t trees = n, root_degree = 0;
  std::vector<std::uint64_t> packed(m);
  for (auto& pair : packed) {
    int u, v;
    if (!(in >> u >> v) || u < 0 || u >= v || v >= static_cast<int>(n)) return 2;
    if (!u) ++root_degree;
    pair = (static_cast<std::uint64_t>(u) << 32) | static_cast<unsigned>(v);
    const int a = find_root(u), b = find_root(v);
    if (a != b) {
      parent[b] = a;
      --trees;
    }
  }
  if (in >> extra || trees != 1 || root_degree != 1) return 2;
  CUDA_CHECK(cudaSetDevice(0), "Cannot select worker GPU");
  graph_data graph;
  graph.V = static_cast<int>(n);
  graph.E = static_cast<long>(m);
  const auto size = m * sizeof(std::uint64_t);
  CUDA_CHECK(cudaMalloc(&graph.edgelist, size), "Cannot allocate graph");
  CUDA_CHECK(cudaMemcpy(graph.edgelist, packed.data(), size, cudaMemcpyHostToDevice), "Graph upload");
  construct_st(graph);
  assign_tags(graph);
  CC(graph);
  CUDA_CHECK(cudaDeviceSynchronize(), "Fast-BCC failed");
  std::vector<int> labels(n), heads(n);
  CUDA_CHECK(cudaMemcpy(labels.data(), graph.label, sizeof(int) * n, cudaMemcpyDeviceToHost), "Labels");
  CUDA_CHECK(cudaMemcpy(heads.data(), graph.comp_head, sizeof(int) * n, cudaMemcpyDeviceToHost), "Block heads");
  std::ofstream out(argv[2]);
  out << wire::pin << ' ' << n << ' ' << m << '\n';
  for (std::size_t v = 0; v < n; ++v)
    out << labels[v] << ' ' << heads[v] << '\n';
  out.close();
  return out ? 0 : 3;
}
