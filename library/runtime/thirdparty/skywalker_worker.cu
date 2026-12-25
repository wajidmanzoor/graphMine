#include "skywalker_protocol.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#include "app.cuh"
#include "src/api/bias_static.cu"
#include "original.cuh"

namespace sw = graphmine_skywalker;

namespace {
void checked(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

void finish() {
  checked(cudaGetLastError());
  checked(cudaDeviceSynchronize());
}

struct Arena {
  std::vector<void*> allocations;
  ~Arena() { for (auto* p : allocations) cudaFree(p); }
  template<class T> T* allocate(std::size_t count) {
    T* ptr{};
    checked(cudaMallocManaged(&ptr, count * sizeof(T)));
    allocations.push_back(ptr);
    std::fill_n(ptr, count, T{});
    return ptr;
  }
  template<class T, class... Args> T* create(Args&&... args) {
    T* ptr{};
    checked(cudaMallocManaged(&ptr, sizeof(T)));
    allocations.push_back(ptr);
    std::memset(ptr, 0, sizeof(T));
    return ::new (ptr) T(std::forward<Args>(args)...);
  }
};

// Each warp gets a row. During construction the destination is an arc
// index, so the original static bias lookup retrieves that arc's mass.
__global__ void build_rows(Sampler* sampler) {
  using Table = alias_table_constructor_shmem<uint, thread_block_tile<32>, BufferType::SHMEM>;
  __shared__ Table table[1];
  const uint row = blockIdx.x;
  if (!sampler->ggraph.getDegree(row)) return;
  auto* graph = &sampler->ggraph;
  if (table->loadFromGraph(graph->getNeighborPtr(row), graph, graph->getDegree(row), 0, row)) {
    table->construct();
    __syncwarp();
    table->SaveAliasTable(graph);
    if (threadIdx.x == 0) graph->SetValid(row);
  }
  // Shared memory expires with the block. Never reuse a live table.
}

// The original kernels assume their curand_uniform draws are strictly
// below one. Check the same streams before launching. No resampling.
__global__ void check_streams(unsigned count, unsigned steps, int* rejected) {
  if (TID >= count) return;
  curandState state;
  curand_init(TID, 0, 0, &state);
  for (unsigned i = 0; i < steps * 2; ++i)
    if (curand_uniform(&state) >= 1.f) atomicExch(rejected, 1);
}

// Require the exact input distribution after upstream alias construction.
// For column i, its direct probability stays at i and its complement goes
// to alias[i]. Columns with unit probability never take the second branch.
void certify(const gpu_graph& graph) {
  for (uint u = 0; u < graph.vtx_num; ++u) {
    const auto start = graph.xadj[u], size = graph.xadj[u+1] - start;
    if (!size) continue;
    if (!graph.valid[u]) throw std::runtime_error("Skywalker omitted a row");
    std::vector<double> total(size);
    for (uint j = 0; j < size; ++j) {
      const double probability = graph.prob_array[start+j];
      if (!(probability >= 0 && probability <= 1))
        throw std::runtime_error("Out-of-range alias probability");
      total[j] += probability;
      if (probability < 1) {
        const auto alias = graph.alias_array[start+j];
        if (alias >= size) throw std::runtime_error("Invalid alias target");
        total[alias] += 1 - probability;
      }
    }
    for (uint j = 0; j < size; ++j)
      if (total[j] * sw::scale != graph.adjwgt[start+j])
        throw std::runtime_error("Skywalker alias mass mismatch");
  }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string mode;
  unsigned n, arcs, jobs, steps, offset;
  if (!(in >> mode >> n >> arcs >> jobs >> steps >> offset) ||
      (mode != "walk" && mode != "sample") || !n || n > sw::vertices ||
      !arcs || arcs > n * sw::degree || !jobs || jobs > sw::jobs ||
      !steps || steps > sw::steps || offset >= sw::stream_offsets) return 2;
  const bool walk = mode == "walk";
  checked(cudaSetDevice(0));
  Arena arena;
  auto* sampler = arena.create<Sampler>();
  auto& graph = sampler->ggraph;
  graph.local_vtx_num = graph.vtx_num = n;
  graph.local_edge_num = graph.edge_num = arcs;
  graph.xadj = arena.allocate<uint>(n + 1);
  graph.adjncy = arena.allocate<uint>(arcs);
  graph.adjwgt = arena.allocate<float>(arcs);
  graph.valid = arena.allocate<char>(n);
  graph.prob_array = arena.allocate<float>(arcs);
  graph.alias_array = arena.allocate<uint>(arcs);
  std::vector<unsigned> targets(arcs);
  unsigned cursor = 0;
  for (uint u = 0; u < n; ++u) {
    unsigned degree, total = 0, light = 0, heavy = 0;
    if (!(in >> degree) || degree > sw::degree || cursor + degree > arcs) return 2;
    for (uint j = 0; j < degree; ++j, ++cursor) {
      unsigned mass;
      if (!(in >> targets[cursor] >> mass) || targets[cursor] >= n || !mass || mass > degree * sw::scale)
        return 2;
      graph.adjncy[cursor] = cursor;
      graph.adjwgt[cursor] = static_cast<float>(mass);
      total += mass;
      light += mass < sw::scale;
      heavy += mass > sw::scale;
    }
    if (total != degree * sw::scale || light > 1 || heavy > 1) return 2;
    graph.xadj[u+1] = cursor;
  }
  if (cursor != arcs) return 2;
  const unsigned count = offset + jobs, stride = steps + 1;
  auto* data = arena.allocate<uint>(count * stride);
  auto* lengths = arena.allocate<uint>(count);
  for (uint i = offset; i < count; ++i) {
    auto& start = data[i * stride];
    if (!(in >> start) || start >= n || (!walk && graph.xadj[start] == graph.xadj[start+1])) return 2;
  }
  for (uint i = 0; i < offset; ++i) data[i * stride] = data[offset * stride];
  const auto blocks = (count + BLOCK_SIZE - 1) / BLOCK_SIZE;
  auto* rejected = arena.allocate<int>(1);
  check_streams<<<blocks, BLOCK_SIZE>>>(count, steps, rejected);
  finish();
  if (*rejected) {
    std::ofstream out(argv[2]);
    return (out << sw::pin << " endpoint\n").flush() ? 0 : 3;
  }
  build_rows<<<n, 32>>>(sampler);
  finish();
  certify(graph);
  if (walk) {
    std::copy(targets.begin(), targets.end(), graph.adjncy);
    auto* walker = arena.create<Walker>(graph, 0u);
    auto& result = walker->result;
    result.size = count;
    result.data = data;
    result.length = lengths;
    result.hop_num = stride;
    result.alive = arena.allocate<char>(count);
    std::fill_n(result.alive + offset, jobs, 1);
    sample_kernel_static<<<blocks, BLOCK_SIZE>>>(walker);
    finish();
    walker->~Walker();
  } else {
    // Keep arc positions as destinations. The caller restores original
    // edge IDs, including parallel instances that share a target vertex.
    auto* instances = arena.create<Sampler_new>(graph, 0u);
    auto& result = instances->result;
    result.size = count;
    result.data = data;
    result.length_per_sample = stride;
    result.hop_num = 2;
    result.sample_lengths = lengths;
    result.size_of_sample_lengths = 1;
    result.offsets = arena.allocate<uint>(2);
    result.offsets[1] = 1;
    result.hops = arena.allocate<uint>(2);
    result.hops[0] = 1;
    result.hops[1] = steps;
    sample_kernel_first<<<blocks, BLOCK_SIZE>>>(instances, 0);
    finish();
    instances->~Sampler_new();
  }
  sampler->~Sampler();
  std::ofstream out(argv[2]);
  out << sw::pin << ' ' << mode << ' ' << jobs << ' ' << arcs << '\n';
  for (unsigned i = offset; i < count; ++i) {
    if (lengths[i] > steps || (!walk && lengths[i] != steps)) return 3;
    out << lengths[i];
    for (unsigned j = 0; j <= lengths[i]; ++j) out << ' ' << data[i * stride + j];
    out << '\n';
  }
  return out.flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << "Skywalker worker failed. " << error.what() << '\n';
  return 1;
}
