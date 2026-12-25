#pragma once
#include <dlfcn.h>
#include "internal.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
inline void invoke_gpu_worker(const std::string& name, bool (*compiled)() noexcept, int device,
                              detail::isolated::TempDirectory& temp, Work& work,
                              std::vector<std::string> arguments = {}) {
  using namespace detail::isolated;
  if (arguments.empty())
    arguments = {(temp.path / "request").string(), (temp.path / "response").string()};
  IsolatedBackendOptions options;
  options.execution.device_ids = {device};
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(compiled), &location) && location.dli_fname) {
      const auto dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {dir / "../libexec/graphmine", dir})
        if (fs::is_regular_file(candidate / ("graphmine-worker-" + name))) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  try {
    invoke_worker(name, std::move(arguments), options, temp, {}, work.deadline());
  } catch (const BackendError& e) {
    throw Failure(e.code == StatusCode::resource_exhausted ? "resource_limit"
                   : e.code == StatusCode::backend_unavailable ? "backend_unavailable"
                                                                : "backend_failure", e.what());
  }
  work.tick(0);
}
}  // namespace graphmine::runtime
