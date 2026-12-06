#include <dlfcn.h>
#include <fstream>
#include <iomanip>
#include <sstream>
#include "internal.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool kamis_compiled() noexcept { return true; }

std::vector<VertexIndex> kamis_call(const MiningGraph& adjacency, double seconds,
                                   std::uint64_t seed, Work& work) {
  using namespace detail::isolated;
  work.tick(0);
  if (adjacency.empty()) return {};
  constexpr std::uint64_t limit = (std::uint64_t{1} << 29) - 1;
  std::uint64_t arcs = 0;
  for (const auto& neighbors : adjacency) arcs += neighbors.size();
  if (adjacency.size() > limit || arcs > limit || seed > INT32_MAX)
    throw Failure("unsupported_input", "KaMIS requires vertices/arcs <= 2^29-1 and seed <= INT32_MAX");
  TempDirectory temp;
  const auto graph_path = temp.path / "graph.metis", result_path = temp.path / "membership.txt";
  {
    std::ofstream output(graph_path, std::ios::binary);
    output << adjacency.size() << ' ' << arcs / 2 << '\n';
    for (const auto& neighbors : adjacency) {
      for (auto vertex : neighbors) output << vertex + 1 << ' ';
      output << '\n';
    }
    if (!output) throw Failure("backend_failure", "Cannot write KaMIS graph");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&kamis_compiled), &location) && location.dli_fname) {
      const auto directory = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {directory / "../libexec/graphmine", directory})
        if (fs::is_regular_file(candidate / "graphmine-worker-kamis")) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  std::ostringstream duration;
  duration << std::setprecision(17) << seconds;
  try {
    invoke_worker("kamis", {graph_path.string(), "--output=" + result_path.string(),
        "--seed=" + std::to_string(seed), "--time_limit=" + duration.str(), "--kernelization=full"},
        options, temp, {{"OMP_NUM_THREADS", "1"}, {"OMP_DYNAMIC", "FALSE"}}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
        : error.code == StatusCode::backend_unavailable ? "backend_unavailable" : "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  const auto length = fs::file_size(result_path, error);
  if (error || length > 4 * adjacency.size() + 16)
    throw Failure("backend_failure", "Missing or oversized KaMIS membership output");
  std::ifstream input(result_path);
  std::vector<VertexIndex> selected;
  std::vector<bool> mask(adjacency.size(), false);
  for (VertexIndex vertex = 0; vertex < adjacency.size(); ++vertex) {
    int value = -1;
    if (!(input >> value) || (value != 0 && value != 1))
      throw Failure("backend_failure", "Invalid KaMIS membership output");
    if (value) { mask[vertex] = true; selected.push_back(vertex); }
  }
  std::string extra;
  if (input >> extra) throw Failure("backend_failure", "KaMIS returned trailing membership data");
  for (VertexIndex vertex = 0; vertex < adjacency.size(); ++vertex) {
    work.tick(adjacency[vertex].size());
    if (mask[vertex])
      for (auto neighbor : adjacency[vertex])
        if (mask[neighbor]) throw Failure("backend_failure", "KaMIS returned adjacent selected vertices");
    if (adjacency[vertex].empty() && !mask[vertex])
      throw Failure("backend_failure", "KaMIS omitted an isolated vertex");
  }
  return selected;
}
}
