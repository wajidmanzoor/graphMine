#include "wbpr_protocol.hpp"
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <numeric>
#include <string>
#include <tuple>
#include <vector>
#include "src/preflow.cu"
#include "src/global_relabel.cu"
#include "src/push_relabel_kernel.cu"

namespace wb = graphmine_wbpr;
namespace {
unsigned launches = 0;

// The original cooperative kernel assigns a whole warp to each active
// vertex. A single tile retains the 32-way neighborhood reduction without
// overlapping pushes and reads by adjacent active vertices.
cudaError_t launch_warp(const void* fn, dim3, dim3, void** args, std::size_t, cudaStream_t stream) {
  if (fn != reinterpret_cast<const void*>(coop_push_relabel_kernel) ||
      ++launches > 4U * wb::vertices) return cudaErrorInvalidConfiguration;
  return cudaLaunchCooperativeKernel(fn, dim3(1), dim3(TILE_SIZE), args, 3 * TILE_SIZE * sizeof(int), stream);
}
}  // namespace
#define cudaLaunchCooperativeKernel launch_warp
#include "src/push_relabel.cu"
#undef cudaLaunchCooperativeKernel

namespace {
struct Buffer {
  int* data = nullptr;
  explicit Buffer(std::size_t n) { CHECK(cudaMalloc(&data, n * sizeof(int))); }
  explicit Buffer(const std::vector<int>& host) : Buffer(host.size()) {
    CHECK(cudaMemcpy(data, host.data(), host.size() * sizeof(int), cudaMemcpyHostToDevice));
  }
  Buffer(const Buffer&) = delete;
  Buffer& operator=(const Buffer&) = delete;
  ~Buffer() { cudaFree(data); }
};

struct Arc { int u, v, capacity, index; };
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  int n, m, source, sink, supply;
  std::string pin, extra;
  if (!(in >> pin >> n >> m >> source >> sink >> supply) || pin != wb::pin ||
      n < 2 || n > wb::vertices || m < 1 || m > wb::arcs ||
      source < 0 || sink < 0 || source >= n || sink >= n || source == sink ||
      supply < 1 || supply > wb::max_capacity) return 2;
  std::vector<Arc> edges;
  for (int i = 0; i < m; ++i) {
    int u, v, c;
    if (!(in >> u >> v >> c) || u < 0 || v < 0 || u >= n || v >= n ||
        u == v || c < 0 || c > wb::max_capacity) return 2;
    edges.push_back({u, v, c, i});
  }
  if (in >> extra) return 2;
  // A single supply arc bounds total excess and guarantees that even a
  // trivial or disconnected input actually reaches the GPU discharge stage.
  const int start = n++;
  edges.push_back({start, source, supply, m++});
  std::sort(edges.begin(), edges.end(), [](const Arc& a, const Arc& b) {
    return std::tie(a.u, a.v, a.index) < std::tie(b.u, b.v, b.index);
  });
  std::vector<int> offsets(n+1), destinations(m), capacities(m), forward(m), backward(m);
  std::vector<int> reverse(n+1), origins(m), positions(m), height(n), excess(n);
  for (const auto& e : edges) {
    ++offsets[e.u+1];
    ++reverse[e.v+1];
  }
  std::partial_sum(offsets.begin(), offsets.end(), offsets.begin());
  std::partial_sum(reverse.begin(), reverse.end(), reverse.begin());
  auto cursor = reverse;
  for (int i = 0; i < m; ++i) {
    const auto& e = edges[i];
    destinations[i] = e.v;
    capacities[i] = forward[i] = e.capacity;
    const int j = cursor[e.v]++;
    origins[j] = e.u;
    positions[j] = i;
  }
  int total = 0;
  preflow(n, start, sink, height.data(), excess.data(), offsets.data(), destinations.data(),
          capacities.data(), forward.data(), backward.data(), reverse.data(), origins.data(),
          positions.data(), &total);
  if (total != supply || excess[source] != supply) return 3;
  CHECK(cudaSetDevice(0));
  Buffer h(n), x(n), off(offsets), dst(destinations), cap(capacities), f(m), b(m),
         rev(reverse), src(origins), pos(positions), queue(n), cycle(1);
  push_relabel(1, n, m, start, sink, height.data(), excess.data(), offsets.data(), destinations.data(),
               capacities.data(), forward.data(), backward.data(), reverse.data(), origins.data(),
               positions.data(), &total, h.data, x.data, off.data, dst.data, cap.data, f.data, b.data,
               rev.data, src.data, pos.data, queue.data, cycle.data);
  CHECK(cudaGetLastError());
  CHECK(cudaDeviceSynchronize());
  if (!launches || excess[sink] < 0 || excess[sink] > supply) return 3;
  std::vector<int> result(m);
  std::vector<long long> balance(n);
  for (int i = 0; i < m; ++i) {
    const auto& e = edges[i];
    if (forward[i] < 0 || backward[i] < 0 ||
        forward[i] + static_cast<long long>(backward[i]) != e.capacity) return 3;
    result[e.index] = backward[i];
    balance[e.u] -= backward[i];
    balance[e.v] += backward[i];
  }
  for (int i = 0; i < start; ++i)
    if (excess[i] < 0 || balance[i] != excess[i]) return 3;
  if (result.back() != supply) return 3;
  std::ofstream out(argv[2]);
  out << wb::pin << ' ' << launches << ' ' << excess[sink] << ' ' << m - 1 << '\n';
  for (int i = 0; i < m - 1; ++i) out << result[i] << '\n';
  return out.flush() ? 0 : 3;
}
