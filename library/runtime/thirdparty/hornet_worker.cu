#include "Static/BreadthFirstSearch/TopDown2.cuh"
#include "Static/ConnectedComponents/CC.cuh"
#include "Static/TriangleCounting/triangle2.cuh"
#include "Static/BetweennessCentrality/bc.cuh"
#include <iostream>
#include <fstream>
#include <iomanip>

#include "hornet_protocol.hpp"
#include "hornet_buffers.cuh"

namespace graphmine_hornet {
using namespace hornets_nest;
struct BfsLabels {
  using Member = int* BfsTopDown2::*;
  friend Member field(BfsLabels);
};
template struct BindResult<BfsLabels, &BfsTopDown2::d_distances>;
struct CcLabels {
  using Member = int* CC::*;
  friend Member field(CcLabels);
};
template struct BindResult<CcLabels, &CC::d_colors>;

std::vector<double> unweighted(int n, std::vector<int>& offsets, std::vector<int>& columns,
                               const std::string& op, int source) {
  if (op == "bc") {
    // The upstream reverse pass excludes the first layer after the root.
    // A private incoming arc to each source shifts every scored vertex
    // one layer deeper, with no change to any shortest-path multiplicity.
    for (int v = 0; v < n; ++v) {
      columns.push_back(v);
      offsets.push_back(columns.size());
    }
  } else if (op == "cc") {
    // The first component's frontier can include repeated discoveries.
    // Bound shortest paths to one layer by the product of layer widths.
    // The other component pass can enqueue one item per undirected edge.
    int bound = 1;
    for (int i = 0; i < n; i += 3) bound *= 3;
    int padded = std::max({n, bound / 2 + 1, static_cast<int>(columns.size() / 2 + 1)});
    offsets.resize(padded + 1, columns.size());
  }
  HornetInit init(offsets.size() - 1, columns.size(), offsets.data(), columns.data());
  HornetGraph graph(init);
  if (op == "bfs") {
    BfsTopDown2 solver(graph);
    solver.set_parameters(source);
    solver.run();
    return distances(solver.*field(BfsLabels{}), n);
  }
  if (op == "cc") {
    CC solver(graph);
    solver.run();
    const auto labels = read_device(solver.*field(CcLabels{}), n);
    return std::vector<double>(labels.begin(), labels.end());
  }
  if (op == "bc") {
    BCCentrality solver(graph);
    std::vector<double> scores(n, 0.0);
    for (int root = 2; root < n; ++root) {
      solver.setRoot(n + root);
      solver.run();
      const auto delta = read_device(solver.getDeltas(), n);
      for (int v = 0; v < n; ++v)
        if (v != root) scores[v] += delta[v];
    }
    return scores;
  }
  TriangleCounting2 solver(graph);
  solver.init();
  solver.run();
  // These are partial intersection sums assigned to work bins. Only the
  // sum over all bins has a graph interpretation (six hits per triangle).
  std::vector<triangle_t> bins(n);
  solver.copyTCToHost(bins.data());
  triangle_t hits = 0;
  for (auto value : bins) hits += value;
  const auto limit = 1ULL * n * (n - 1) * (n - 2);
  if (hits % 6 || hits > limit) throw std::runtime_error("Invalid Hornet intersection sum");
  return {static_cast<double>(hits / 6)};
}

int run(const char* request, const char* response) {
  std::ifstream in(request);
  std::string commit, op, extra;
  int v, n, m, source;
  if (!(in >> v >> commit >> op >> n >> m >> source) || v != version || commit != pin ||
      (op != "bfs" && op != "sssp" && op != "cc" && op != "bc" && op != "tc" && op != "core") ||
      n < 2 || n > max_vertices || m < 1 || m > max_arcs || source < 0 || source >= n ||
      (op == "core" && n > max_core_vertices) ||
      (op == "cc" && n > max_cc_vertices) || (op == "bc" && n > max_bc_vertices)) return 2;
  std::vector<int> offsets(n + 1), columns(m), weights(m);
  for (int u = 0; u < n; ++u) {
    int degree;
    if (!(in >> degree) || degree < 0 || degree >= n || degree > m - offsets[u]) return 2;
    offsets[u + 1] = offsets[u] + degree;
    for (int i = offsets[u]; i < offsets[u + 1]; ++i) {
      if (!(in >> columns[i] >> weights[i]) || columns[i] < 0 || columns[i] >= n || columns[i] == u ||
          (i > offsets[u] && columns[i] <= columns[i - 1]) || weights[i] < 1 ||
          (op == "sssp" ? 1LL * weights[i] * n * n > max_relaxations : weights[i] != 1)) return 2;
    }
  }
  if (offsets.back() != m || in >> extra) return 2;
  if (op == "core") {
    for (int u = 0; u < n; ++u)
      for (int j = offsets[u]; j < offsets[u+1]; ++j) {
        const auto v = columns[j];
        if (!std::binary_search(columns.begin()+offsets[v], columns.begin()+offsets[v+1], u)) return 2;
      }
  }
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  // The Hornet block allocator shares bin zero between degrees 0 and 1.
  // Creating that bin from an empty row calls log2(0). A leading, disjoint
  // two-vertex component creates it with block size one before any sink or
  // padding row. Its sole undirected edge contributes no triangle.
  for (auto& offset : offsets) offset += 2;
  for (auto& dst : columns) dst += 2;
  offsets.insert(offsets.begin(), {0, 1});
  columns.insert(columns.begin(), {1, 0});
  weights.insert(weights.begin(), {1, 1});
  std::vector<int> order;
  auto result = op == "core" ? core_levels(n + 2, offsets, columns, order)
              : op == "sssp" ? weighted(n + 2, offsets, columns, weights, source + 2)
                              : unweighted(n + 2, offsets, columns, op, source + 2);
  if (op != "tc") result.erase(result.begin(), result.begin() + 2);
  if (op == "cc") {
    for (auto& label : result) {
      if (label == 1 || label == 2) throw std::runtime_error("Hornet connected the auxiliary component");
      if (label != 0) label -= 2;  // Non-giant labels use the internal ID plus one.
    }
  }
  if (cudaDeviceSynchronize() != cudaSuccess || cudaGetLastError() != cudaSuccess) return 3;
  std::ofstream out(response);
  out << version << ' ' << pin << ' ' << op << ' ' << result.size() << '\n' << std::setprecision(17);
  for (auto value : result) out << value << '\n';
  for (auto vertex : order) out << vertex << '\n';
  out.close();
  return out ? 0 : 4;
}
}  // namespace graphmine_hornet

int main(int argc, char** argv) try {
  return argc == 3 ? graphmine_hornet::run(argv[1], argv[2]) : 2;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 4;
}
