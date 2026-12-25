#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <map>
#include <set>
#include <stdexcept>
#include <tuple>
#include <vector>

#include "dygrass_protocol.hpp"
#include "gpu_graph.cuh"

namespace wire = graphmine_dygrass;
namespace {
using Clock = std::chrono::steady_clock;
using Pair = std::pair<vertex_t, vertex_t>;
using Edges = std::map<Pair, float>;

double elapsed(Clock::time_point start) {
  return std::chrono::duration<double>(Clock::now() - start).count();
}

void check(bool ok) {
  if (!ok) throw std::runtime_error("invalid dyGRASS state");
}

template<class T> struct Device {
  T* ptr = nullptr;
  explicit Device(const T& original) {
    HRR(cudaMalloc(&ptr, sizeof(T)));
    HRR(cudaMemcpy(ptr, &original, sizeof(T), cudaMemcpyHostToDevice));
  }
  ~Device() { cudaFree(ptr); }
  Device(const Device&) = delete;
  Device& operator=(const Device&) = delete;
};

bool connected(vertex_t n, const Edges& graph) {
  std::vector<vertex_t> parent(n);
  for (vertex_t u = 0; u < n; ++u) parent[u] = u;
  const auto find = [&](vertex_t u) {
    while (parent[u] != u) u = parent[u];
    return u;
  };
  unsigned count = n;
  for (const auto& [edge, w] : graph) {
    const auto u = find(edge.first), v = find(edge.second);
    if (u != v) {
      parent[u] = v;
      --count;
    }
  }
  return count == 1;
}

// Rebuild upstream CSR indices between updates. Its live adjacency
// storage and edge map change during every insertion and deletion.
void prepare(CSRGraph& graph, vertex_t n, const Edges& rows) {
  graph.base = 0;
  graph.vert_count = n;
  graph.v_min = 0;
  graph.v_max = n - 1;
  graph.line_count = rows.size();
  graph.edge_count = rows.size() * 2;
  graph.multiplier = n;
  graph.degree.resize(n);
  graph.begin.resize(n + 1);
  for (const auto& [key, w] : rows) {
    ++graph.degree[key.first];
    ++graph.degree[key.second];
  }
  for (unsigned v = 0; v < n; ++v) graph.begin[v+1] = graph.begin[v] + graph.degree[v];
  graph.adj.resize(graph.edge_count);
  graph.weight.resize(graph.edge_count);
  graph.from.resize(graph.edge_count);
  graph.reverse.resize(graph.edge_count);
  auto cursor = graph.begin;
  for (const auto& [edge, w] : rows) {
    const auto [u,v] = edge;
    const auto i = cursor[u]++, j = cursor[v]++;
    graph.adj[i] = graph.from[j] = v;
    graph.adj[j] = graph.from[i] = u;
    graph.reverse[i] = j;
    graph.reverse[j] = i;
    graph.weight[i] = graph.weight[j] = w;
    graph.edge_map.emplace(u * graph.multiplier + v, EdgeInfo{i-graph.begin[u], j-graph.begin[v], w});
  }
  graph.to_pointer();
}

Edges collect(const CSRGraph& graph) {
  Edges result;
  for (const auto& [key, state] : graph.edge_map) {
    const auto u = key / graph.multiplier, v = key % graph.multiplier;
    check(u >= 0 && u < v && v < graph.multiplier && std::isfinite(state.weight) && state.weight > 0);
    result.emplace(Pair{u,v}, state.weight);
  }
  return result;
}

// Each full bin that grows consumes a fresh row in the preallocated
// extra area. Count that space against the original allocation, which
// stays fixed even as the upstream live edge count increases.
bool fits(const CSRGraph& original, const GPU_Dual_Graph& dual, int type,
          const std::vector<Pair>& additions) {
  auto degree = original.degree;
  std::size_t used = 0;
  for (auto [u,v] : additions)
    for (auto i : {u,v})
      if (++degree[i] > dual.bin_size[type][i]) used += degree[i];
  return used <= original.edge_count;
}

struct Step {
  char kind;
  vertex_t u, v;
  float weight;
};

const char* process(vertex_t n, Edges& graph, Edges& sparsifier, const Step& step,
                    const std::string& folder, int& flag, double& setup, double& update) {
  const auto start = Clock::now();
  const auto [kind, u, v, weight] = step;
  const Pair edge{u, v};
  CSRGraph dense, sparse;
  prepare(dense, n, graph);
  prepare(sparse, n, sparsifier);
  GPU_Dual_Graph dual(&dense, &sparse);
  EdgeStream stream(folder, 0);
  stream.current_op = kind == '+' ? INCREMENTAL : DECREMENTAL;
  stream.batch_edges.emplace_back(u, v, weight);
  stream.batch_size = 1;
  if (kind == '+') {
    check(!graph.count(edge) && fits(dense, dual, DENSE, {edge}) && fits(sparse, dual, SPARSE, {edge}));
  } else {
    check(kind == '-' && graph.count(edge));
    auto after = graph;
    after.erase(edge);
    if (!connected(n, after)) return "disconnect";
  }
  GPU_Stream_Edges batch(1, wire::steps);
  setup += elapsed(start);
  const auto action = Clock::now();
  dual.preprocessStreamEdges(stream);
  if (stream.batch_size) {
    batch.loadEdgeFromStream(stream);
    batch.loadEdgesToDevice();
    Device<GPU_Dual_Graph> data(dual);
    Device<GPU_Stream_Edges> request(batch);
    // The upstream downloader copies all 100 slots, including the
    // unused suffix of the selected walk.
    HRR(cudaMemset(batch.path_selected_device, 0, wire::steps * sizeof(int)));
    HRR(cudaMemset(batch.path_selected_flag_device, 0xab, sizeof(int)));
    if (kind == '+')
      NBRW_incremental<<<1,wire::walkers>>>(data.ptr, request.ptr, wire::distortion, wire::steps);
    else
      NBRW_decremental<<<1,wire::walkers>>>(data.ptr, request.ptr, wire::steps);
    HRR(cudaGetLastError());
    HRR(cudaDeviceSynchronize());
    batch.downloadResult();
    flag = batch.path_selected_flag[0];
    check(flag >= -1 && flag < static_cast<int>(wire::steps));
    if (kind == '-') {
      // The no-path branch of the upstream recovery routine can use
      // uninitialized endpoints. Fail before entering it.
      if (flag < 0) return "no_path";
      vertex_t p = u;
      std::vector<Pair> missing;
      std::set<Pair> seen;
      for (int j = 0; j <= flag; ++j) {
        const vertex_t q = batch.path_selected[j];
        check(q < n && p != q);
        const Pair item = std::minmax(p, q);
        check(item != edge && graph.count(item));
        if (!sparsifier.count(item) && seen.insert(item).second) missing.push_back(item);
        p = q;
      }
      check(p == v);
      if (!fits(sparse, dual, SPARSE, missing)) return "capacity";
    }
    dual.updateSparsiferFromResult(batch);
  } else {
    check(kind == '-' && !sparsifier.count(edge));
    flag = -2;
  }
  graph = collect(dense);
  sparsifier = collect(sparse);
  check(connected(n, sparsifier));
  for (const auto& [pair, w] : sparsifier) check(graph.count(pair));
  update += elapsed(action);
  return nullptr;
}
}  // namespace

int main(int argc, char** argv) try {
  static_assert(max_steps == wire::steps);
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  vertex_t n;
  std::size_t m, s, count;
  if (!(in >> n >> m >> s >> count) || n < 3 || n > wire::max_vertices || m > n*(n-1)/2 ||
      s > m || s < n-1 || !count || count > wire::max_updates) return 2;
  Edges graph, sparsifier;
  const auto read = [&](char kind) {
    Step step{kind};
    if (!(in >> step.u >> step.v >> step.weight)) throw std::runtime_error("missing edge");
    check(step.u < step.v && step.v < n && std::isfinite(step.weight) &&
          step.weight >= 1.e-4f && step.weight <= 1.e4f);
    return step;
  };
  for (std::size_t i = 0; i < m + s; ++i) {
    const auto e = read('+');
    const Pair pair{e.u, e.v};
    if (i >= m) check(graph.count(pair));
    check((i < m ? graph : sparsifier).emplace(pair, e.weight).second);
  }
  check(connected(n, sparsifier));
  std::vector<int> flags(count);
  double setup = 0, update = 0;
  const auto folder = std::filesystem::absolute(argv[1]).parent_path().string();
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ';
  for (auto& flag : flags) {
    char kind;
    if (!(in >> kind)) return 2;
    const auto step = read(kind);
    if (const auto status = process(n, graph, sparsifier, step, folder, flag, setup, update)) {
      out << status << '\n';
      return out ? 0 : 2;
    }
  }
  out << "ok " << n << ' ' << graph.size() << ' ' << sparsifier.size() << ' ' << count << ' '
      << std::setprecision(17) << setup << ' ' << update << '\n';
  for (int flag : flags) out << flag << '\n';
  for (const auto& [pair, w] : sparsifier) out << pair.first << ' ' << pair.second << ' ' << w << '\n';
  out.close();
  return out ? 0 : 2;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 3;
}
