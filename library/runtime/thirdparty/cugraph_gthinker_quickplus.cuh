#include "cugraph_gthinker_solver.hpp"
#include "cugraph_gthinker_view.cuh"
#include "quasi_cliques/mqc_impl.cuh"

namespace graphmine::fork_worker {
QuasiResult quickplus(const std::vector<std::uint64_t>& offsets, const std::vector<int>& indices,
                      double gamma, int minimum_size) {
  DeviceGraph graph(offsets, indices);
  const auto view = graph.view();
  cugraph::maximal_quasi_clique_options_t options;
  options.algorithm = cugraph::maximal_quasi_clique_algorithm_t::QUICK;
  options.result_budget_bytes = 64ull << 20;
  options.remove_non_max_time_limit_s = 0;
  options.verbose = 0;
  auto config = cugraph::maximal_quasi_clique_engine_config(options.algorithm);
  config.mode = cugraph::subgraph_engine_mode_t::GPU_ONLY;
  config.device_buffer_bytes = 64ull << 20;
  const auto result = cugraph::maximal_quasi_cliques<int, int>(
      graph.handle, view, std::nullopt, gamma, minimum_size, options, config, {});
  QuasiResult output;
  output.gpu_results = result.stats.results_from_gpu;
  output.cpu_results = result.stats.results_from_cpu;
  if (output.cpu_results) throw std::runtime_error("Quick+ CPU fallback was not requested");
  for (const auto& [name, value] : result.app_stats) {
    if (name == "remove_non_max_complete") output.complete = value == 1;
    if (name == "pruned_vertices" && value < minimum_size) output.complete = true;
  }
  if (!result.offsets.empty() && (result.offsets.front() || result.offsets.back() != result.vertices.size()))
    throw std::runtime_error("Invalid Quick+ batch boundaries");
  for (std::size_t i = 1; i < result.offsets.size(); ++i) {
    const auto first = result.offsets[i - 1], last = result.offsets[i];
    if (last <= first || last > result.vertices.size()) throw std::runtime_error("Invalid Quick+ group");
    output.groups.emplace_back(result.vertices.begin() + first, result.vertices.begin() + last);
  }
  return output;
}
}  // namespace graphmine::fork_worker
