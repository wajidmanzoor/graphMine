// Adapter to unmodified, separately compiled CUDA translation units.
#include <cuda_runtime.h>
#include <fstream>
#include <string>
#include <vector>

#include "gardenia_protocol.hpp"
#include "csr_graph.h"

#ifdef NDEBUG
#error GARDENIA linear BFS requires assertions enabled for worklist insertion
#endif

namespace wire = graphmine_gardenia;
static_assert(sizeof(VertexId) == 4 && sizeof(DistT) == 4 && MAXCOLOR == wire::color_limit &&
              MYINFINITY == wire::unreachable);
std::vector<int> gardenia_mst(const std::vector<int>&, const std::vector<int>&, const std::vector<int>&);
void BFSSolver(Graph&, int, DistT*);
int VCSolver(Graph&, int*);
void SSSPSolver(int, int, int, int*, int*, DistT*, DistT*, int);

template <typename T>
void binary(const std::string& name, const std::vector<T>& data) {
  std::ofstream out(name, std::ios::binary);
  out.exceptions(std::ios::badbit | std::ios::failbit);
  out.write(reinterpret_cast<const char*>(data.data()), sizeof(T) * data.size());
  out.close();
}

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, op, extra;
  int version, n, m, source;
  if (!(in >> version >> pin >> op >> n >> m >> source) || version != wire::version || pin != wire::pin ||
      (op != "bfs" && op != "sssp" && op != "color" && op != "mst") ||
      (op == "mst" && n > wire::max_mst_vertices) || n < 2 || n > wire::max_vertices ||
      m < 1 || m > wire::max_arcs || source < 0 || source >= n) return 2;
  std::vector<int> offsets(n + 1), columns(m), weights(m);
  int peak = 0;
  for (int u = 0; u < n; ++u) {
    int degree;
    if (!(in >> degree) || degree < 0 || degree >= n || degree > m - offsets[u] ||
        (op == "color" && degree >= wire::color_limit)) return 2;
    peak = std::max(peak, degree);
    offsets[u + 1] = offsets[u] + degree;
    for (int i = offsets[u]; i < offsets[u + 1]; ++i) {
      if (!(in >> columns[i] >> weights[i]) || columns[i] < 0 || columns[i] >= n || columns[i] == u ||
          weights[i] < 1 || 1LL * weights[i] * n >= wire::unreachable ||
          (op != "sssp" && op != "mst" && weights[i] != 1) ||
          (op == "mst" && weights[i] > m / 2)) return 2;
    }
  }
  if (offsets.back() != m || in >> extra) return 2;
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  std::vector<int> result(n, op == "color" ? MAXCOLOR : MYINFINITY);
  if (op == "mst") {
    result = gardenia_mst(offsets, columns, weights);
  } else if (op == "sssp") {
    // The topology-driven variant accepts an unused delta argument.
    SSSPSolver(n, m, source, offsets.data(), columns.data(), weights.data(), result.data(), 1);
  } else {
    // Upstream Graph loads binary CSR with 64-bit offsets and 32-bit IDs.
    const std::string prefix = std::string(argv[1]) + ".csr";
    std::ofstream meta(prefix + ".meta.txt");
    meta << n << ' ' << m << ' ' << sizeof(VertexId) << ' ' << peak << '\n';
    meta.close();
    if (!meta) return 4;
    binary(prefix + ".vertex.bin", std::vector<uint64_t>(offsets.begin(), offsets.end()));
    binary(prefix + ".edge.bin", columns);
    Graph graph(prefix);
    if (op == "bfs") BFSSolver(graph, source, result.data());
    else VCSolver(graph, result.data());
  }
  if (cudaDeviceSynchronize() != cudaSuccess || cudaGetLastError() != cudaSuccess) return 3;
  std::ofstream out(argv[2]);
  out << wire::version << ' ' << pin << ' ' << op << ' ' << n << '\n';
  for (const auto value : result) out << value << '\n';
  out.close();
  return out ? 0 : 4;
} catch (const std::exception& e) {
  std::cerr << "GARDENIA worker failed " << e.what() << '\n';
  return 4;
}
