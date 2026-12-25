#include <algorithm>
#include <random>
#include <thread>
#include <sstream>
#include <limits>
#include <functional>
#include <numeric>
#include <iostream>
#include <chrono>
#include <atomic>
#include <set>
#include "instance/graph.cuh"
#include <fstream>
#include <iomanip>
#include <locale>
#include <stdexcept>
#include "graphvite_protocol.hpp"

namespace {
namespace wire = graphmine_graphvite;
using Index = unsigned;
struct Config {
  std::string pin, model;
  unsigned n, m, dimensions, epochs, batch, negative, length, window;
  unsigned long long seed;
  float lr, p, q;
};

template<std::size_t D>
void solve(graphvite::Graph<Index>& graph, const Config& c, std::ostream& out) {
  std::seed_seq sequence{static_cast<unsigned>(c.seed), static_cast<unsigned>(c.seed >> 32)};
  graphvite::seed.seed(sequence);
  // One GPU, one CPU sampler and one partition. Episode size one keeps the
  // last partial epoch from rounding up to a much larger sample pool.
  graphvite::GraphSolver<D, float, Index> solver({0}, 1);
  solver.build(graph, graphvite::SGD(c.lr, 0), 1, c.negative, c.batch, 1);
  solver.train(c.model, c.epochs, false, c.window, c.length, 4, 1,
               c.p, c.q, 1, .75f, 1.f, 1000);
  if (cudaDeviceSynchronize() != cudaSuccess || solver.num_batch != c.epochs * c.m / c.batch ||
      solver.batch_id != solver.num_batch || solver.vertex_embeddings->size() != c.n ||
      solver.context_embeddings->size() != c.n)
    throw std::runtime_error("Incomplete GraphVite training");
  // Read the original GPU buffers after the worker's final batch. The
  // kernel uses {tail, head} order and local partition IDs in both arrays.
  auto* worker = solver.workers.at(0);
  worker->batch.to_host();
  worker->negative_batch.to_host();
  worker->loss.to_host();
  out << c.pin << ' ' << c.model << ' ' << c.n << ' ' << D << ' ' << solver.num_batch
      << ' ' << c.batch << ' ' << c.negative << '\n';
  out << std::setprecision(std::numeric_limits<float>::max_digits10);
  for (unsigned i = 0; i < c.n; ++i) {
    for (unsigned k = 0; k < 2; ++k) {
      const auto& embedding = (k ? solver.context_embeddings : solver.vertex_embeddings)->at(i);
      for (std::size_t j = 0; j < D; ++j) out << embedding[j] << ' ';
      out << '\n';
    }
  }
  for (unsigned i = 0; i < c.batch; ++i) {
    out << worker->head_global_ids.at(worker->batch[2 * i + 1]) << ' '
        << worker->tail_global_ids.at(worker->batch[2 * i]);
    for (unsigned j = 0; j < c.negative; ++j)
      out << ' ' << worker->tail_global_ids.at(worker->negative_batch[i * c.negative + j]);
    out << ' ' << worker->loss[i] << '\n';
  }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  FLAGS_logtostderr = true;
  FLAGS_minloglevel = google::ERROR;
  google::InitGoogleLogging(argv[0]);
  Config c{};
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  if (!(in >> c.pin >> c.model >> c.n >> c.m >> c.dimensions >> c.seed >> c.epochs
        >> c.batch >> c.negative >> c.lr >> c.length >> c.window >> c.p >> c.q) ||
      c.pin != wire::pin || (c.model != "DeepWalk" && c.model != "LINE" && c.model != "node2vec") ||
      c.n < 2 || c.n > wire::max_vertices || !c.m || c.m > wire::max_edges ||
      !wire::dimension(c.dimensions) || !c.epochs || c.epochs > wire::max_epochs ||
      !c.batch || c.batch > wire::max_batch_size || !c.negative || c.negative > wire::max_negative ||
      !(c.lr >= 1e-6f && c.lr <= .25f) || c.length < 2 || c.length > 80 || c.window > c.length ||
      (c.model == "LINE" ? c.window != 1 : c.window < 2) || !(c.p >= 1.f/64 && c.p <= 64) ||
      !(c.q >= 1.f/64 && c.q <= 64) || !(c.epochs * c.m / c.batch) ||
      c.epochs * c.m / c.batch > wire::max_batches) return 2;
  graphvite::Graph<Index> graph;
  graph.clear();
  graph.as_undirected = true;
  graph.normalization = false;
  // Reserve every dense row, including isolates, before calling add_edge.
  for (Index v = 0; v < c.n; ++v) {
    auto name = std::to_string(v);
    graph.name2id.emplace(name, v);
    graph.id2name.push_back(name);
    graph.vertex_edges.emplace_back();
    graph.vertex_weights.push_back(0.f);
    ++graph.num_vertex;
  }
  for (unsigned i = 0; i < c.m; ++i) {
    Index u, v;
    float weight;
    if (!(in >> u >> v >> weight) || u >= v || v >= c.n || !(weight > 0 && weight <= 1.e6f))
      return 2;
    graph.add_edge(graph.id2name[u], graph.id2name[v], weight);
  }
  std::string extra;
  if (in >> extra) return 2;
  std::size_t transitions = 0;
  for (const auto& row : graph.vertex_edges) transitions += row.size() * row.size();
  if (c.model == "node2vec" && transitions > wire::max_transitions) return 2;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  switch (c.dimensions) {
    case 8: solve<8>(graph, c, out); break;
    case 32: solve<32>(graph, c, out); break;
    case 64: solve<64>(graph, c, out); break;
    case 128: solve<128>(graph, c, out); break;
    default: return 2;
  }
  out.close();
  return out ? 0 : 4;
} catch (const std::exception& error) {
  std::cerr << "GraphVite: " << error.what() << '\n';
  return 3;
}
