// Graph conversion, unchanged upstream search/maximality calls, and result conversion.
#include "cugraph_gthinker_solver.hpp"
#include "quasi_cliques/mqc_impl.cuh"

namespace graphmine::fork_worker {
QuasiResult fastqc(const std::vector<std::uint64_t>& offsets, const std::vector<int>& indices,
                   double gamma, int minimum_size) {
  namespace mqc = cugraph::detail::mqc;
  raft::handle_t handle;
  auto config = cugraph::maximal_quasi_clique_engine_config(cugraph::maximal_quasi_clique_algorithm_t::FASTQC);
  config.num_cpu_workers = 1;
  config.device_buffer_bytes = 64ull * 1024 * 1024;
  cugraph::maximal_quasi_clique_confirm_t confirm;
  mqc::result_budget_t budget(64ull * 1024 * 1024, confirm, 0);
  cugraph::maximal_quasi_clique_result_t<int> result;
  std::vector<int> restore;
  auto precheck = [](const std::string& message) { throw std::runtime_error(message); };
  // fqc_search performs the upstream core pruning and degeneracy renumbering.
  auto found = mqc::fqc_search(offsets, indices, gamma, minimum_size, config, precheck, 0,
      budget, true, false, restore, result.stats, result.app_stats);
  // Zero disables the upstream postprocessing time limit; the process deadline
  // still bounds the entire request. Incomplete maximality is never accepted.
  mqc::finish_result<int>(handle, std::nullopt, std::move(restore), std::move(found), 0, 0, result);
  QuasiResult output;
  output.gpu_results = result.stats.results_from_gpu;
  output.cpu_results = result.stats.results_from_cpu;
  for (const auto& [name, value] : result.app_stats)
    if (name == "remove_non_max_complete") output.complete = value == 1;
  for (std::size_t i = 0; i + 1 < result.offsets.size(); ++i) {
    std::vector<std::uint64_t> row;
    for (auto j = result.offsets[i]; j < result.offsets[i+1]; ++j) row.push_back(result.vertices[j]);
    output.groups.push_back(std::move(row));
  }
  return output;
}
}  // namespace graphmine::fork_worker

#ifdef GRAPHMINE_GTHINKER_ENUMERATION
#include "cugraph_gthinker_quickplus.cuh"
#endif
