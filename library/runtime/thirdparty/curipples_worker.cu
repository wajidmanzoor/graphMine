#include "ripples_protocol.hpp"
#include <cuda_runtime.h>
#include <omp.h>
#include <cassert>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>
#include "ripples/graph.h"
#include "ripples/diffusion_simulation.h"
#include "ripples/imm_configuration.h"
#include "ripples/imm_interface.h"
#include "ripples/imm.h"
#include "spdlog/sinks/stdout_color_sinks.h"

namespace {
template <class Generator, class Model>
std::vector<std::uint32_t> select_gpu(const ripples::GraphBwd& graph,
                                     const ripples::IMMConfiguration& config,
                                     trng::lcg64& training, ripples::IMMExecutionRecord& record) {
  // No CPU walk worker. Host maximum coverage and holdout simulation are
  // separate stages. Both use the original Ripples implementations.
  Generator generator(graph, training, 0, 0, 1, config.gpu_batch_size,
                      config.cpu_batch_size, config.worker_to_gpu);
  if (!generator.isGpuEnabled()) throw std::runtime_error("cuRipples GPU generator inactive");
  auto selected = ripples::IMM(graph, config, 1.0, generator, record, Model{}, ripples::omp_parallel_tag{});
  if (cudaGetLastError() != cudaSuccess || cudaDeviceSynchronize() != cudaSuccess ||
      record.Theta == 0 || record.RRRSetSize == 0)
    throw std::runtime_error("cuRipples CUDA sampling incomplete");
  return selected;
}
}  // namespace

int main(int argc, char** argv) try {
  using namespace graphmine::runtime;
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  omp_set_dynamic(0);
  omp_set_num_threads(1);
  auto logger = spdlog::stdout_color_st("console");
  logger->set_level(spdlog::level::off);
  std::ifstream request(argv[1]);
  unsigned n, m, k, seed, samples, lt;
  if (!(request >> n >> m >> k >> seed >> samples >> lt) || n < 2 || n > 256 ||
      m < 1 || m > n * (n - 1) || k < 1 || k > 16 || k >= n || !samples ||
      samples > 4096 || lt > 1 || (lt && n > 8)) return 2;
  std::vector<ripples::Edge<unsigned,float>> edges;
  for (unsigned i = 0; i < m; ++i) {
    unsigned u, v;
    float p;
    if (!(request >> u >> v >> p) || u >= n || v >= n || u == v ||
        !std::isfinite(p) || p < 0 || p > 1) return 2;
    edges.push_back({u, v, p});
  }
  if (!(request >> std::ws).eof()) return 2;
  ripples::GraphBwd graph(edges.begin(), edges.end(), false);
  if (graph.num_nodes() != n) return 2;
  ripples::IMMConfiguration config;
  config.k = k;
  config.epsilon = .2;
  config.streaming_workers = config.streaming_gpu_workers = 1;
  config.worker_to_gpu.emplace(0, 0);
  config.seed_select_max_workers = 1;
  config.seed_select_max_gpu_workers = 0;
  trng::lcg64 training, holdout;
  training.seed(static_cast<unsigned long>(seed));
  holdout = training;
  training.split(2, 0);
  holdout.split(2, 1);
  ripples::IMMExecutionRecord record;
  const auto seeds = lt
      ? select_gpu<ripples::LTStreamingGenerator, ripples::linear_threshold_tag>(graph, config, training, record)
      : select_gpu<ripples::ICStreamingGenerator, ripples::independent_cascade_tag>(graph, config, training, record);
  if (seeds.size() != k) return 3;
  const auto forward = graph.get_transpose();
  std::uint64_t sum = 0;
  for (unsigned i = 0; i < samples; ++i)
    sum += lt ? ripples::simulate(forward, seeds.begin(), seeds.end(), holdout, ripples::linear_threshold_tag{}).first
              : ripples::simulate(forward, seeds.begin(), seeds.end(), holdout, ripples::independent_cascade_tag{}).first;
  std::ofstream out(argv[2]);
  out << ripples_source_commit << ' ' << record.Theta << ' ' << record.RRRSetSize << ' ' << sum << '\n';
  for (auto v : seeds) out << v << '\n';
  return out.flush() ? 0 : 4;
} catch (const std::exception& error) {
  std::cerr << "cuRipples worker failed. " << error.what() << '\n';
  return 1;
}
