#include "nextdoor_protocol.hpp"
#include "nextdoor_kernel.cuh"
#include "apps/khop/khop.cu"
#include "apps/randomwalks/randomWalks.cu"
#include <fstream>
#include <stdexcept>
#include <string>

namespace nd = graphmine_nextdoor;
namespace {
void checked(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

template<class T>
class Managed {
 public:
  explicit Managed(std::size_t count) {
    checked(cudaMallocManaged(&ptr, count * sizeof(T)));
    for (std::size_t i = 0; i < count; ++i) ::new (ptr + i) T{};
  }
  Managed(const Managed&) = delete;
  Managed& operator=(const Managed&) = delete;
  ~Managed() { cudaFree(ptr); }
  T* get() { return ptr; }
  T& operator[](std::size_t i) { return ptr[i]; }

 private:
  T* ptr{};
};

// NextDoor's transit-parallel, direct sampling kernel maps one random
// state to every requested neighbor. Pass complete warps at the barrier.
template<class Sample, class App>
void execute(bool walk, unsigned jobs, unsigned requested, unsigned offset,
             std::istream& in, std::ostream& out, CSRPartition& partition) {
  const unsigned batches = (jobs + 31) / 32 * 32;
  const unsigned width = App().stepSize(0);
  const unsigned threads = batches * width;
  const unsigned stride = walk ? App().steps() : width;
  const unsigned rounds = walk ? requested : 1;
  constexpr unsigned block = 256;
  const int invalid = -1;
  if ((walk && (width != 1 || stride != nd::steps)) || (!walk && width != nd::fanout))
    throw std::runtime_error("Unexpected NextDoor sampling dimensions");
  Managed<int> a(threads), b(threads), c(threads), d(threads), stored(batches * stride);
  Managed<Sample> samples(batches);
  Managed<curandState> states(threads + offset);
  std::vector<int> starts(jobs);
  for (unsigned i = 0; i < batches; ++i) {
    if (i < jobs) {
      if (!(in >> starts[i]) || !partition.has_vertex(starts[i]) ||
          (!walk && partition.get_n_edges_for_vertex(starts[i]) == 0))
        throw std::invalid_argument("Invalid NextDoor start");
      a[i] = starts[i];
    } else a[i] = invalid;
    b[i] = i;
  }
  std::fill_n(stored.get(), batches * stride, invalid);
  auto* transits = a.get();
  auto* sample_ids = b.get();
  auto* next_ids = c.get();
  auto* next_transits = d.get();
  checked(cudaMemcpyToSymbol(csrPartitionBuff, &partition, sizeof(partition)));
  init_curand_states<<<(threads + offset + block - 1) / block, block>>>(states.get(), threads + offset);
  checked(cudaGetLastError());
  GPUCSRPartition graph{};
  for (unsigned step = 0; step < rounds; ++step) {
    samplingKernel<Sample, App, NextFuncExecution, 1><<<(threads + block - 1) / block, block>>>(
        step, graph, 0, threads, 0, invalid, transits, sample_ids, batches,
        samples.get(), batches, next_ids, next_transits, stored.get(), stride,
        nullptr, nullptr, nullptr, nullptr, nullptr, states.get() + offset);
    checked(cudaGetLastError());
    std::swap(transits, next_transits);
    std::swap(sample_ids, next_ids);
  }
  checked(cudaDeviceSynchronize());
  // The upstream kernel combines two walk stores. An odd-length prefix
  // ends on an unpaired transit kept in the next-step map.
  for (unsigned i = 0; i < jobs; ++i) {
    int* row = stored.get() + i * stride;
    unsigned length = requested;
    if (walk) {
      if (requested % 2) row[requested - 1] = transits[i];
      length = 0;
      while (length < requested && row[length] != invalid) ++length;
      for (unsigned j = length; j < requested; ++j)
        if (row[j] != invalid) throw std::runtime_error("Resumed walk after invalid transit");
    } else {
      for (unsigned j = 0; j < width; ++j)
        if (row[j] == invalid || row[j] != transits[i * width + j])
          throw std::runtime_error("Missing NextDoor K-hop draw");
    }
    out << length << ' ' << starts[i];
    for (unsigned j = 0; j < length; ++j) out << ' ' << row[j];
    out << '\n';
  }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string mode;
  unsigned n, arcs, jobs, steps, offset;
  if (!(in >> mode >> n >> arcs >> jobs >> steps >> offset) ||
      (mode != "walk" && mode != "sample") || !n || n > nd::vertices ||
      !arcs || arcs > n * nd::degree || !jobs || jobs > nd::jobs ||
      !steps || steps > (mode == "walk" ? nd::steps : nd::fanout) ||
      offset >= nd::stream_offsets) return 2;
  checked(cudaSetDevice(0));
  Managed<CSR::Vertex> vertices(n);
  Managed<CSR::Edge> edges(arcs);
  Managed<float> weights(arcs);
  unsigned cursor = 0;
  for (unsigned u = 0; u < n; ++u) {
    unsigned degree;
    if (!(in >> degree) || degree > nd::degree || cursor + degree > arcs) return 2;
    auto& vertex = vertices[u];
    vertex.id = u;
    vertex.start_edge_id = cursor;
    vertex.end_edge_id = degree ? int(cursor + degree - 1) : -1;
    vertex.max_weight = 0;
    for (unsigned j = 0; j < degree; ++j, ++cursor) {
      unsigned target;
      float weight;
      if (!(in >> target >> weight) || target >= n ||
          !(weight >= 1.f / 65536 && weight <= 65536.f) || (mode == "sample" && weight != 1.f)) return 2;
      edges[cursor] = mode == "walk" ? target : cursor;
      weights[cursor] = weight;
      vertex.max_weight = std::max(vertex.max_weight, weight);
    }
  }
  if (cursor != arcs) return 2;
  CSRPartition partition(0, n - 1, 0, arcs - 1, vertices.get(), edges.get(), weights.get());
  std::ofstream out(argv[2]);
  out << nd::pin << ' ' << mode << ' ' << jobs << ' ' << arcs << '\n';
  if (mode == "walk")
    execute<DummySample, DeepWalkApp>(true, jobs, steps, offset, in, out, partition);
  else
    execute<KHopSample, KHopApp>(false, jobs, steps, offset, in, out, partition);
  return out.flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << "NextDoor worker failed. " << error.what() << '\n';
  return 1;
}
