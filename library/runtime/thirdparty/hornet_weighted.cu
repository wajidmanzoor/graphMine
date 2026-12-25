// Hornet defines incompatible weighted and unweighted aliases in the same
// namespace. Keep the SSSP adapter in its own translation unit.
#include "Static/ShortestPath/SSSP.cuh"
#include "hornet_buffers.cuh"

namespace graphmine_hornet {
using namespace hornets_nest;
struct SsspLabels {
  using Member = int* SSSP::*;
  friend Member field(SsspLabels);
};
template struct BindResult<SsspLabels, &SSSP::d_distances>;

std::vector<double> weighted(int n, std::vector<int>& offsets, const std::vector<int>& columns,
                             const std::vector<int>& weights, int source) {
  // Each successful integer atomicMin decreases a finite distance by at
  // least one after first discovery. All improving walks are simple. Size
  // the upstream 4*V worklist for the bound on *all* improvements.
  const int bound = (n - 2) * (n - 2) * *std::max_element(weights.begin(), weights.end());
  const int padded = std::max(n, bound / 4 + 1);
  offsets.resize(padded + 1, columns.size());
  HornetInit init(padded, columns.size(), offsets.data(), columns.data());
  init.insertEdgeData(weights.data());
  HornetGraph graph(init);
  SSSP solver(graph);
  solver.set_parameters(source);
  solver.run();
  return distances(solver.*field(SsspLabels{}), n);
}
}  // namespace graphmine_hornet
