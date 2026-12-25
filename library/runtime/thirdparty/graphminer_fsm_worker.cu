// The two original solvers export colliding CUDA kernels. Build this host
// adapter separately with each translation unit and its own EmbeddingList.
#include <cub/cub.cuh>
#include <fstream>
#include <memory>
#include <numeric>
#include "graphminer_fsm_protocol.hpp"
#ifdef GRAPHMINE_PANGOLIN_FSM
#include "src/pangolin/fsm/base.cu"
using Pattern = unsigned;
using Mark = bool;
#else
#include "src/fsm/gpu_base.cu"
using Pattern = int;
using Mark = mask_t;
#endif
namespace wire = graphmine_graphminer;
namespace {
static_assert(WIDTH == 32 && sizeof(BSType) == 4 && wire::fsm_vertices <= 64);

struct LabeledGraph final : Graph {
  LabeledGraph(const VertexLists& rows, const std::vector<int>& labels, int classes) {
    is_directed_ = is_bipartite = false;
    has_reverse = true;
    max_degree = 0;
    eidType arcs = 0;
    for (const auto& row : rows) {
      arcs += row.size();
      max_degree = std::max(max_degree, static_cast<vidType>(row.size()));
    }
    allocateFrom(rows.size(), arcs);
    reverse_vertices = vertices;
    reverse_edges = edges;
    VertexSet::MAX_DEGREE = max_degree;
    eidType offset = 0;
    for (vidType u = 0; u < V(); ++u) {
      for (auto v : rows[u]) constructEdge(offset++, v);
      fixEndEdge(u, offset);
    }
    num_vertex_classes = classes;
    vlabels = new vlabel_t[V()];
    std::copy(labels.begin(), labels.end(), vlabels);
    computeLabelsFrequency();
  }
};

void check(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}
void sync_device() {
  check(cudaGetLastError());
  check(cudaDeviceSynchronize());
}
template<class T>
T* buffer(int count) {
  T* p;
  check(cudaMalloc(&p, sizeof(T) * count));
  check(cudaMemset(p, 0, sizeof(T) * count));
  return p;
}

uint64_t bits(const Bitsets& sets, int i) {
  BSType data[2]{};
  check(cudaMemcpy(data, sets.h_bit_vectors[i], sets.vec_size() * sizeof(BSType), cudaMemcpyDeviceToHost));
  return data[0] | (uint64_t(data[1]) << 32);
}

int blocks(int n) { return (n + BLOCK_SIZE - 1) / BLOCK_SIZE; }

void mine(Graph& graph, int maximum, int threshold, std::ostream& out) {
  const int n = graph.num_vertices(), edges = graph.num_edges() / 2;
  const int labels = graph.get_vertex_classes();
  const int pairs = labels * labels, triples = pairs * labels;
  GraphGPU gpu(graph);
  // Single-vertex patterns use the original label frequencies. Preserve
  // isolated vertices when restoring their image sets.
  for (int c = 0; c < labels; ++c) {
    const int frequency = graph.getLabelsFrequency(c);
    if (frequency < threshold) continue;
    uint64_t set = 0;
    for (int v = 0; v < n; ++v)
      if (graph.getData(v) == c) set |= uint64_t(1) << v;
    out << "1 " << c << ' ' << set << '\n';
  }
  // Compact labels are zero-based. Keep a slot for every label tuple so
  // labels at exactly the threshold can never overrun a pruned allocation.
  Bitsets small(pairs, n), large(pairs, n);
  EmbeddingList list;
  list.init(2 * edges, 3, false);
  list.init_cpu(graph);
  auto pids = buffer<Pattern>(edges);
  std::unique_ptr<Mark[]> flags(new Mark[pairs]{});
#ifdef GRAPHMINE_PANGOLIN_FSM
  init_aggregate<<<blocks(edges), BLOCK_SIZE>>>(n, edges, gpu, list, pids, labels, threshold, small, large);
  sync_device();
  const int frequent = init_support_count(n, pairs, threshold, small, large, flags.get());
#else
  if (gpu.init_edgelist(graph, true, true) != static_cast<size_t>(edges))
    throw std::runtime_error("Invalid GraphMiner edge list");
  std::vector<int> identity(triples);
  std::iota(identity.begin(), identity.end(), 0);
  auto index = buffer<int>(triples);
  check(cudaMemcpy(index, identity.data(), sizeof(int) * triples, cudaMemcpyHostToDevice));
  init_aggregate<<<blocks(edges), BLOCK_SIZE>>>(edges, gpu, labels, threshold, index, pids, small, large);
  sync_device();
  const int frequent = init_support_count(graph, labels, threshold, small, large, identity.data(), flags.get());
#endif
  sync_device();
  int emitted = 0;
  for (int a = 0; a < labels; ++a) {
    for (int b = a; b < labels; ++b) {
      const int id = get_init_pattern_id(a, b, labels);
      if (!flags[id]) continue;
      out << "2 " << a << ' ' << bits(small, id) << ' ' << b << ' ' << bits(large, id) << '\n';
      ++emitted;
    }
  }
  if (emitted != frequent) throw std::runtime_error("Edge support count mismatch");
  if (maximum == 1 || !frequent) return;
  // Keep all one-edge embeddings for expansion. The final support kernels
  // perform the original threshold test. Zero the exclusive scan sentinel.
  auto counts = buffer<int>(edges + 1);
  auto offsets = buffer<int>(edges + 1);
#ifdef GRAPHMINE_PANGOLIN_FSM
  extend_alloc<<<blocks(edges), BLOCK_SIZE>>>(edges, 1, gpu, list, counts);
#else
  extend_alloc<<<blocks(edges), BLOCK_SIZE>>>(edges, 0, 1, gpu, list, counts);
#endif
  sync_device();
  thrust::exclusive_scan(thrust::device, counts, counts + edges + 1, offsets);
  int wedges;
  check(cudaMemcpy(&wedges, offsets + edges, sizeof(wedges), cudaMemcpyDeviceToHost));
  if (wedges < 0 || wedges > edges * (n - 2)) throw std::runtime_error("Invalid wedge count");
  if (!wedges) return;
  list.add_level(wedges);
  auto ids = buffer<Pattern>(wedges);
  auto occurrences = buffer<Pattern>(triples);
  std::vector<Pattern> slots(triples);
#ifdef GRAPHMINE_PANGOLIN_FSM
  extend_insert<<<blocks(edges), BLOCK_SIZE>>>(edges, 1, gpu, list, offsets);
  sync_device();
  aggregate_check<<<blocks(wedges), BLOCK_SIZE>>>(wedges, 2, gpu, list, ids, labels, threshold, occurrences);
  sync_device();
  auto index = buffer<unsigned>(triples);
  check(cudaMemset(index, 0xff, sizeof(unsigned) * triples));
  auto used = buffer<unsigned>(1);
  find_candidate_patterns<<<blocks(triples), BLOCK_SIZE>>>(triples, occurrences, threshold, index, used);
  sync_device();
  unsigned capacity;
  check(cudaMemcpy(&capacity, used, sizeof(unsigned), cudaMemcpyDeviceToHost));
  if (capacity > static_cast<unsigned>(triples)) throw std::runtime_error("Invalid Pangolin slots");
  if (!capacity) return;
  check(cudaMemcpy(slots.data(), index, sizeof(unsigned) * triples, cudaMemcpyDeviceToHost));
#else
  extend_insert<<<blocks(edges), BLOCK_SIZE>>>(edges, 0, 1, gpu, list, offsets);
  sync_device();
  compute_pattern_id<<<blocks(wedges), BLOCK_SIZE>>>(wedges, 2, gpu, list, labels, ids, occurrences);
  sync_device();
  const int capacity = triples;
  slots = identity;
#endif
  Bitsets left(capacity, n), middle(capacity, n), right(capacity, n);
  flags.reset(new Mark[capacity]{});
#ifdef GRAPHMINE_PANGOLIN_FSM
  aggregate<<<blocks(wedges), BLOCK_SIZE>>>(n, wedges, 2, gpu, list, ids, occurrences, index, labels,
                                               threshold, left, middle, right);
  sync_device();
  const int count = support_count(n, capacity, threshold, left, middle, right, flags.get());
#else
  aggregate<<<blocks(wedges), BLOCK_SIZE>>>(wedges, 2, gpu, list, ids, occurrences, index, threshold,
                                            left, middle, right);
  sync_device();
  const int count = support_count(graph, labels, threshold, identity.data(), left, middle, right, flags.get());
#endif
  sync_device();
  emitted = 0;
  for (int center = 0; center < labels; ++center)
    for (int a = 0; a < labels; ++a)
      for (int b = a; b < labels; ++b) {
        const auto slot = slots[get_pattern_id(center, b, a, labels)];
        if (slot >= capacity || !flags[slot]) continue;
        out << "3 " << a << ' ' << bits(left, slot) << ' ' << center << ' ' << bits(middle, slot)
            << ' ' << b << ' ' << bits(right, slot) << '\n';
        ++emitted;
      }
  if (emitted != count) throw std::runtime_error("Wedge support count mismatch");
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, extra;
  int version, n, m, q, maximum, threshold;
  if (!(in >> version >> pin >> n >> m >> q >> maximum >> threshold) ||
      version != wire::fsm_version || pin != wire::pin || n < 2 || n > wire::fsm_vertices ||
      m < 1 || m > wire::fsm_edges || q < 1 || q > wire::fsm_labels ||
      maximum < 1 || maximum > 2 || threshold < 1 || threshold > n + 1) return 2;
  VertexLists rows(n);
  std::vector<int> labels(n);
  for (auto& c : labels)
    if (!(in >> c) || c < 0 || c >= q) return 2;
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(in >> u >> v) || u < 0 || u >= v || v >= n) return 2;
    rows[u].push_back(v);
    rows[v].push_back(u);
  }
  if (in >> extra) return 2;
  for (auto& row : rows) {
    std::sort(row.begin(), row.end());
    if (std::adjacent_find(row.begin(), row.end()) != row.end()) return 2;
  }
  check(cudaSetDevice(0));
  LabeledGraph graph(rows, labels, q);
  std::ofstream out(argv[2]);
#ifdef GRAPHMINE_PANGOLIN_FSM
  const auto method = wire::pangolin;
#else
  const auto method = wire::scalable;
#endif
  out << version << ' ' << pin << ' ' << method << ' ' << n << ' ' << m << ' ' << q << '\n';
  mine(graph, maximum, threshold, out);
  sync_device();
  out << "0\n";
  out.close();
  return out ? 0 : 4;
} catch (const std::exception& e) {
  std::cerr << "GraphMiner FSM error " << e.what() << '\n';
  return 3;
}
