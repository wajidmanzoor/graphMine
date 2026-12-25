#include "Static/KCore/KCore.cuh"
#include "hornet_buffers.cuh"

namespace hornets_nest {
struct PeelVertices;
// Intercept only the fully specified peel operator. The overload calls the
// original template first and then reads the marker written by the kernel.
void forAllVertices(HornetGraph&, const TwoLevelQueue<vid_t>&, const PeelVertices&);
}

#include "hornetsnest/src/Static/KCore/KCore.cu"

namespace hornets_nest {
namespace {
std::vector<double> levels;
std::vector<int> removed;
}

void forAllVertices(HornetGraph& graph, const TwoLevelQueue<vid_t>& queue, const PeelVertices& op) {
  forAllVertices<HornetGraph, PeelVertices>(graph, queue, op);
  const auto marks = graphmine_hornet::read_device(op.vertex_pres, levels.size());
  if (op.peel >= levels.size()) throw std::runtime_error("Invalid Hornet peel round");
  for (unsigned i = 0; i < marks.size(); ++i) {
    if (marks[i] == 2 && levels[i] == 0) {
      if (op.peel == 0) throw std::runtime_error("Invalid Hornet nonisolated core");
      levels[i] = op.peel;
      if (i >= 2) removed.push_back(i-2);
    }
  }
}
}  // namespace hornets_nest

namespace graphmine_hornet {
std::vector<double> core_levels(int n, std::vector<int>& offsets, std::vector<int>& columns,
                                std::vector<int>& order) {
  using namespace hornets_nest;
  HornetInit init(n, columns.size(), offsets.data(), columns.data());
  HornetGraph graph(init);
  TwoLevelQueue<vid_t> peel(graph), active(graph), iteration(graph);
  load_balancing::VertexBased1 balancing(graph);
  HostDeviceVar<KCoreData> data(KCoreData{});
  gpu::allocate(data().src, graph.nE());
  gpu::allocate(data().dst, graph.nE());
  gpu::allocate(data().counter, 1);
  vid_t *degrees, *marks;
  gpu::allocate(degrees, n);
  gpu::allocate(marks, n);
  gpu::memsetZero(degrees, n);
  gpu::memsetZero(marks, n);
  // Degree-zero vertices never enter the upstream active queue.
  levels.assign(n, 0);
  removed.clear();
  for (int i = 2; i < n; ++i)
    if (offsets[i] == offsets[i+1]) removed.push_back(i-2);
  unsigned maximum = 0;
  int size = 0;
  kcores_new(graph, data, peel, active, iteration, balancing, degrees, marks, &maximum, &size);
  if (*std::max_element(levels.begin(), levels.end()) != maximum ||
      removed.size() != n-2 || size < 0 || size > graph.nE() || levels[0] != 1 || levels[1] != 1)
    throw std::runtime_error("Inconsistent Hornet peel output");
  gpu::free(degrees);
  gpu::free(marks);
  gpu::free(data().src);
  gpu::free(data().dst);
  gpu::free(data().counter);
  order = removed;
  return levels;
}
}  // namespace graphmine_hornet
