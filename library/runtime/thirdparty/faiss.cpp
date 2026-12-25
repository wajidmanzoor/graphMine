#include <dlfcn.h>
#include <fstream>
#include <limits>

#include "internal.hpp"
#include "faiss_protocol.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool faiss_compiled() noexcept {
#ifdef GRAPHMINE_FAISS_CPU_BUILT
  return true;
#else
  return false;
#endif
}
bool faiss_gpu_compiled() noexcept {
#ifdef GRAPHMINE_FAISS_GPU_BUILT
  return true;
#else
  return false;
#endif
}

json::object faiss_call(const json::array& vectors, std::size_t dimension,
                       std::size_t k, const std::string& backend, int device, Work& work) {
  using namespace detail::isolated;
  work.tick(0);
  TempDirectory temp;
  const bool gpu = backend != "faiss";
  const std::string worker = gpu ? "faiss-gpu" : "faiss";
  json::object request{{"protocol", faiss_protocol_version},
      {"source_commit", faiss_source_commit}, {"vectors", vectors}, {"dimension", dimension}, {"k", k}};
  if (gpu) request["backend"] = backend;
  const auto request_path = temp.path / "request.json", response_path = temp.path / "response.json";
  {
    std::ofstream output(request_path, std::ios::binary);
    output << json::serialize(request);
    if (!output) throw Failure("backend_failure", "Cannot write FAISS worker request");
  }
  IsolatedBackendOptions options;
  if (gpu) options.execution.device_ids = {device};
  else options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&faiss_compiled), &location) && location.dli_fname) {
      const auto library_dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {library_dir / "../libexec/graphmine", library_dir})
        if (fs::is_regular_file(candidate / ("graphmine-worker-" + worker))) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  try {
    invoke_worker(worker, {request_path.string(), response_path.string()}, options, temp,
                  {{"OMP_NUM_THREADS", "1"}, {"OMP_DYNAMIC", "FALSE"}, {"OPENBLAS_NUM_THREADS", "1"}}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
                  : error.code == StatusCode::backend_unavailable ? "backend_unavailable"
                                                                  : "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  const auto length = fs::file_size(response_path, error);
  if (error || length > 256ull * 1024 * 1024)
    throw Failure("backend_failure", "Missing or oversized FAISS worker response");
  std::ifstream input(response_path, std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(input)), {});
  const auto response = strict_json(text).as_object();
  if (uint(response.at("protocol"), "worker protocol") != faiss_protocol_version ||
      response.at("source_commit").as_string() != faiss_source_commit)
    throw Failure("backend_failure", "FAISS worker protocol or source pin mismatch");
  if (!response.at("ok").as_bool()) {
    const auto code = response.contains("error_code") ? string(response.at("error_code"), "worker error code") : "backend_failure";
    throw Failure(code == "unsupported_input" || code == "resource_limit" ? code : "backend_failure", string(response.at("error"), "worker error"));
  }
  return response.at("result").as_object();
}
}  // namespace graphmine::runtime
