#include <dlfcn.h>
#include <fstream>
#include <limits>

#include "internal.hpp"
#include "networkit_protocol.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool networkit_compiled() noexcept { return true; }

json::object networkit_call(const WeightedGraph& graph, bool weighted, const std::string& operation,
                            const json::object& parameters, Work& work) {
  using namespace detail::isolated;
  work.tick(0);
  TempDirectory temp;
  json::array edges;
  for (VertexIndex u = 0; u < graph.rows.size(); ++u)
    for (const auto& arc : graph.rows[u]) {
      work.tick();
      if (graph.directed || u < arc.target) edges.push_back(json::array{u, arc.target, arc.weight});
    }
  const json::object request{{"protocol", networkit_protocol_version},
      {"source_commit", networkit_source_commit}, {"operation", operation},
      {"n", graph.rows.size()}, {"directed", graph.directed}, {"weighted", weighted},
      {"edges", std::move(edges)}, {"parameters", parameters}};
  const auto request_path = temp.path / "request.json", response_path = temp.path / "response.json";
  {
    std::ofstream output(request_path, std::ios::binary);
    output << json::serialize(request);
    if (!output) throw Failure("backend_failure", "Cannot write NetworKit worker request");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();  // CPU worker; no CUDA device selection.
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&networkit_compiled), &location) && location.dli_fname) {
      const auto library_dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {library_dir / "../libexec/graphmine", library_dir})
        if (fs::is_regular_file(candidate / "graphmine-worker-networkit")) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  try {
    invoke_worker("networkit", {request_path.string(), response_path.string()}, options, temp,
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
  for (const auto& row:graph.rows) { if(row.size()>UINT64_MAX-n) throw Failure("resource_limit","NetworKit response size overflow"); n+=row.size(); }
  // These bounded adapters return pair/snapshot/generated-edge collections rather than only vertex vectors.
  if(operation=="link_rooted" || operation=="link_katz")
    n=std::max<std::uint64_t>(n,graph.rows.size()*graph.rows.size());
  if(operation=="resistance") n=std::max<std::uint64_t>(n,parameters.at("pairs").as_array().size());
  if(operation=="dynamic_components" || operation=="dynamic_betweenness") n=std::max<std::uint64_t>(n,graph.rows.size()*(parameters.at("updates").as_array().size()+1));
  if(operation=="generator") n=std::max<std::uint64_t>(n,graph.rows.size()*graph.rows.size());
  if (error || n > (std::numeric_limits<std::uint64_t>::max() - 65536) / 128 ||
      length > 65536 + 128 * n)
    throw Failure("backend_failure", "Missing or oversized NetworKit worker response");
  std::ifstream input(response_path, std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(input)), {});
  const auto response = strict_json(text).as_object();
  if (uint(response.at("protocol"), "worker protocol") != networkit_protocol_version ||
      response.at("source_commit").as_string() != networkit_source_commit)
    throw Failure("backend_failure", "NetworKit worker protocol or source pin mismatch");
  if (!response.at("ok").as_bool()) {
    const bool unsupported = response.contains("error_code") && response.at("error_code") == "unsupported_input";
    throw Failure(unsupported ? "unsupported_input" : "backend_failure", string(response.at("error"), "worker error"));
  }
  return response.at("result").as_object();
}
}  // namespace graphmine::runtime
