#include <dlfcn.h>
#include <fstream>
#include <limits>

#include "internal.hpp"
#include "gapbs_protocol.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool gapbs_compiled() noexcept { return true; }
bool gapbs_bc_compiled() noexcept {
#ifdef GRAPHMINE_WITH_GAPBS_BC
  return true;
#else
  return false;
#endif
}

json::object gapbs_call(const WeightedGraph& graph, const std::string& operation,
                            const json::object& parameters, Work& work) {
  using namespace detail::isolated;
  work.tick(0);
  TempDirectory temp;
  json::array edges;
  for (VertexIndex u = 0; u < graph.rows.size(); ++u)
    for (const auto& arc : graph.rows[u]) {
      work.tick();
      edges.push_back(json::array{u, arc.target, arc.weight});
    }
  const json::object request{{"protocol", gapbs_protocol_version},
      {"source_commit", gapbs_source_commit}, {"operation", operation},
      {"n", graph.rows.size()}, {"directed", graph.directed},
      {"edges", std::move(edges)}, {"parameters", parameters}};
  const auto request_path = temp.path / "request.json", response_path = temp.path / "response.json";
  {
    std::ofstream output(request_path, std::ios::binary);
    output << json::serialize(request);
    if (!output) throw Failure("backend_failure", "Cannot write GAPBS worker request");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();  // CPU worker; no CUDA device selection.
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&gapbs_compiled), &location) && location.dli_fname) {
      const auto library_dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {library_dir / "../libexec/graphmine", library_dir})
        if (fs::is_regular_file(candidate / ("graphmine-worker-gapbs-" + operation))) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  try {
    invoke_worker("gapbs-" + operation, {request_path.string(), response_path.string()}, options, temp,
                  {{"OMP_NUM_THREADS", "1"}, {"OMP_DYNAMIC", "FALSE"}}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
                  : error.code == StatusCode::backend_unavailable ? "backend_unavailable"
                                                                  : "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  const auto length = fs::file_size(response_path, error);
  std::uint64_t n = graph.rows.size();
  if(operation=="generate")n=uint(parameters.at("n"),"n")*(1+uint(parameters.at("rmat_edge_factor"),"rmat_edge_factor"));
  for (const auto& row:graph.rows) { if(row.size()>UINT64_MAX-n) throw Failure("resource_limit","GAPBS response size overflow"); n+=row.size(); }
  if (error || n > (std::numeric_limits<std::uint64_t>::max() - 65536) / 128 ||
      length > 65536 + 128 * n)
    throw Failure("backend_failure", "Missing or oversized GAPBS worker response");
  std::ifstream input(response_path, std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(input)), {});
  const auto response = strict_json(text).as_object();
  if (uint(response.at("protocol"), "worker protocol") != gapbs_protocol_version ||
      response.at("source_commit").as_string() != gapbs_source_commit)
    throw Failure("backend_failure", "GAPBS worker protocol or source pin mismatch");
  if (!response.at("ok").as_bool()) {
    const bool unsupported = response.contains("error_code") && response.at("error_code") == "unsupported_input";
    throw Failure(unsupported ? "unsupported_input" : "backend_failure", string(response.at("error"), "worker error"));
  }
  return response.at("result").as_object();
}
}  // namespace graphmine::runtime
