#include "csaw_protocol.hpp"
#include <cuda_runtime.h>
#include <curand_kernel.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>
#include "gpu_graph.cuh"
#include "sample_class.cuh"
#include "functions.cuh"

namespace cs = graphmine_csaw;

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
  template<class T> T* create(std::size_t count = 1) {
    T* ptr{};
    checked(cudaMallocManaged(&ptr, count * sizeof(T)));
    allocations.push_back(ptr);
    for (std::size_t i = 0; i < count; ++i) ::new (ptr+i) T{};
    return ptr;
  }
  template<class T> T* copy(const std::vector<T>& items) {
    auto* data = create<T>(items.size());
    std::copy(items.begin(), items.end(), data);
    return data;
  }
};

// The original search returns the last compared slot, including exact
// hits. Internal split slots and the leaf immediately to their left map
// to the same arc. The rightmost leaf is the upper sentinel 1.0.
// Exercise every boundary and both adjacent float values on the GPU.
__global__ void certify(int rows, int* offsets, float* cache, int* owners,
                        int* first, float* upper, int* mismatch) {
  const auto u = blockIdx.x * blockDim.x + threadIdx.x;
  if (u >= rows) return;
  const int start = offsets[u], count = offsets[u+1] - start;
  if (count < 2) return;
  const int begin = first[u], end = first[u+1];
  for (int i = begin - 1; i < end; ++i) {
    const float edge = i < begin ? 0.f : upper[i];
    const float candidates[]{nextafterf(edge, 0.f), edge, nextafterf(edge, 1.f)};
    for (float r : candidates) {
      if (!(r > 0.f && r <= 1.f)) continue;
      int expected = begin;
      while (expected < end && upper[expected] < r) ++expected;
      const int actual = binary_search(0, count, r, cache + start);
      if (actual < 0 || actual >= count || expected == end || owners[start + actual] != expected)
        atomicExch(mismatch, 1);
    }
  }
}

// One instance per block. Each lane has a private copy of the read-only
// row because the cached selector cooperatively refreshes it without a
// barrier. With N=1 only lane zero draws and touches the bitmap.
__global__ void advance(gpu_graph* graph, Sampling* state, Wv* lanes, int begin,
                        int depth, int rounds, int draws, unsigned long long seed) {
  const int index = begin + blockIdx.x;
  const int job = state->candidate.instance_ID[index];
  const int source = state->candidate.vertices[index];
  const int first = graph->beg_pos[source], size = graph->beg_pos[source+1] - first;
  if (!size) return;
  Wv* lane = lanes + job * 32 + threadIdx.x;
  lane->NL = size;
  lane->NS = first;
  for (int j = 0; j < size; ++j) lane->degree[j] = state->cache.probability[first+j];
  for (int draw = 0; draw < draws; ++draw) {
    curandState stream{};
    if (!threadIdx.x) curand_init(seed + job, 0, depth + draw, &stream);
    heur_normalize(lane, &state->cache, 1, 1, stream, graph,
                   state->count.colcount + job, source, state->max, 1, 1);
    __syncwarp();
    frontier(graph, state, job, job, 1, source, index, 0, rounds);
    __syncwarp();
  }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string mode;
  unsigned n, arcs, jobs, steps;
  unsigned long long seed;
  if (!(in >> mode >> n >> arcs >> jobs >> steps >> seed) ||
      (mode != "walk" && mode != "sample") || !n || n > cs::vertices ||
      !arcs || arcs > n * cs::degree || !jobs || jobs > cs::jobs ||
      !steps || steps > cs::steps) return 2;
  const bool walk = mode == "walk";
  std::vector<unsigned> targets, destinations;
  std::vector<int> offsets{0}, first{0}, owners;
  std::vector<float> cache, upper;
  for (unsigned u = 0; u < n; ++u) {
    unsigned degree;
    if (!(in >> degree) || degree > cs::degree || targets.size() + degree > arcs) return 2;
    unsigned total = 0;
    bool uniform = true;
    std::vector<unsigned> prefix;
    for (unsigned j = 0; j < degree; ++j) {
      unsigned target, mass;
      if (!(in >> target >> mass) || target >= n || !mass || mass > cs::scale) return 2;
      targets.push_back(target);
      uniform = uniform && mass == 1;
      total += mass;
      prefix.push_back(total);
    }
    if (!uniform && total != cs::scale) return 2;
    for (auto value : prefix) upper.push_back(static_cast<float>(value) / total);
    if (degree) {
      unsigned leaves = 1;
      while (leaves < degree) leaves *= 2;
      const int base = first.back();
      for (unsigned pos = 0; pos < 2 * leaves - 1; ++pos) {
        const unsigned arc = base + std::min(pos / 2, degree - 1);
        owners.push_back(arc);
        destinations.push_back(walk ? targets[arc] : arc);
        const unsigned split = std::min((pos + 1) / 2, degree);
        cache.push_back(pos == 2 * leaves - 2 ? 1.f : (split ? upper[base + split - 1] : 0.f));
      }
    }
    offsets.push_back(cache.size());
    first.push_back(targets.size());
  }
  if (targets.size() != arcs) return 2;
  checked(cudaSetDevice(0));
  Arena arena;
  auto* graph = arena.create<gpu_graph>();
  graph->vert_count = n;
  graph->edge_count = destinations.size();
  graph->beg_pos = arena.copy(offsets);
  graph->adj_list = arena.copy(destinations);
  auto* state = arena.create<Sampling>();
  state->cache.status = arena.create<int>(n);
  std::fill_n(state->cache.status, n, 1);
  state->cache.probability = arena.copy(cache);
  auto* mismatch = arena.create<int>();
  auto* owner_map = arena.copy(owners);
  auto* starts = arena.copy(first);
  auto* thresholds = arena.copy(upper);
  certify<<<(n + 127) / 128, 128>>>(n, graph->beg_pos, state->cache.probability,
                                  owner_map, starts, thresholds, mismatch);
  finish();
  if (*mismatch) throw std::runtime_error("C-SAW probability cache failed boundary check");

  auto& queue = state->candidate;
  const unsigned rounds = walk ? steps : 1;
  queue.vertices = arena.create<int>(jobs * rounds);
  queue.instance_ID = arena.create<int>(jobs * rounds);
  queue.depth = arena.create<int>(jobs * rounds);
  queue.end = arena.create<int>();
  *queue.end = jobs;
  state->sampled_count = arena.create<int>();
  state->max = arena.create<int>();
  state->count.colcount = arena.create<int>(jobs);
  auto* lanes = arena.create<Wv>(jobs * 32);
  auto* scratch = arena.create<float>(jobs * 32 * 32);
  auto* bits = arena.create<int>(jobs);
  auto* selected = arena.create<int>(jobs);
  auto* lengths = arena.create<int>(jobs);
  auto* sources = arena.create<int>(jobs * steps);
  auto* results = arena.create<int>(jobs * steps);
  for (unsigned i = 0; i < jobs; ++i) {
    unsigned source;
    if (!(in >> source) || source >= n || (!walk && offsets[source] == offsets[source+1])) return 2;
    queue.vertices[i] = source;
    queue.instance_ID[i] = i;
    state->samples[i].vertex = sources + i * steps;
    state->samples[i].edge = results + i * steps;
    state->samples[i].start = lengths + i;
    state->wvar[i].selected = selected + i;
    for (unsigned j = 32*i; j < 32*i + 32; ++j) {
      lanes[j].bitmap = bits + i;
      lanes[j].degree = scratch + 32*j;
      lanes[j].selected = selected + i;
    }
  }
  unsigned begin = 0, end = jobs;
  for (unsigned level = 0; level < rounds && begin < end; ++level) {
    advance<<<end - begin, 32>>>(graph, state, lanes, begin, level, rounds, walk ? 1 : steps, seed);
    finish();
    begin = end;
    end = *queue.end;
    if (end < begin || end > begin + jobs || end > jobs * rounds)
      throw std::runtime_error("Invalid C-SAW frontier");
  }
  std::ofstream out(argv[2]);
  out << cs::pin << ' ' << mode << ' ' << jobs << ' ' << arcs << '\n';
  int total = 0;
  for (unsigned i = 0; i < jobs; ++i) {
    if (lengths[i] < 0 || lengths[i] > int(steps) || (!walk && lengths[i] != int(steps))) return 3;
    total += lengths[i];
    int source = queue.vertices[i];
    out << lengths[i] << ' ' << source;
    for (int j = 0; j < lengths[i]; ++j) {
      const int position = i * steps + j;
      if (sources[position] != source) return 3;
      const int next = results[position];
      if (walk) {
        if (next < 0 || next >= int(n)) return 3;
        source = next;
      } else if (next < first[source] || next >= first[source+1]) return 3;
      out << ' ' << next;
    }
    out << '\n';
  }
  if (total != *state->sampled_count) return 3;
  return out.flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << "C-SAW worker failed. " << error.what() << '\n';
  return 1;
}
