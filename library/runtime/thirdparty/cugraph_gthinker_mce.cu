#include "cugraph_gthinker_solver.hpp"
#include "cugraph_gthinker_view.cuh"
#include "cliques/maximal_cliques_impl.cuh"

namespace graphmine::fork_worker {
QuasiResult gthinker_mce(const std::vector<std::uint64_t>& offsets, const std::vector<int>& indices,
                         int minimum_size) {
  DeviceGraph graph(offsets, indices);
  const auto view = graph.view();
  cugraph::subgraph_engine_config_t config;
  config.mode = cugraph::subgraph_engine_mode_t::HYBRID;
  config.num_cpu_workers = 1;
  config.cpu_chunk = 1;
  config.gpu_chunk = 4;
  config.device_buffer_bytes = 64ull << 20;
  cugraph::maximal_clique_options_t options;
  options.dense_pool_bytes = 16ull << 20;
  cugraph::maximal_clique_enumerator_t<int, int> search(
      graph.handle, view, std::nullopt, minimum_size, 64, config, options, false);
  QuasiResult output;
  while (auto batch = search.next_batch(graph.handle.get_stream())) {
    auto& [starts, members] = *batch;
    std::vector<int> offsets_host(starts.size()), ids(members.size());
    graph.copy(offsets_host.data(), starts.data(), starts.size(), cudaMemcpyDeviceToHost);
    graph.copy(ids.data(), members.data(), members.size(), cudaMemcpyDeviceToHost);
    graph.handle.sync_stream();
    if (offsets_host.empty() || offsets_host.front() || offsets_host.back() != static_cast<int>(ids.size()))
      throw std::runtime_error("Invalid MCE batch boundaries");
    for (std::size_t i = 1; i < offsets_host.size(); ++i) {
      const auto first = offsets_host[i - 1], last = offsets_host[i];
      if (last <= first || last > static_cast<int>(ids.size())) throw std::runtime_error("Invalid MCE group");
      output.groups.emplace_back(ids.begin() + first, ids.begin() + last);
    }
  }
  const auto result = search.result();
  output.gpu_results = result.stats.results_from_gpu;
  output.cpu_results = result.stats.results_from_cpu;
  output.complete = output.groups.size() == result.num_cliques;
  return output;
}
}  // namespace graphmine::fork_worker
