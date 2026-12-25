#pragma once
#include <dlfcn.h>
#include "worker_process.hpp"

namespace graphmine::runtime::extension_worker {

// Resolve installed workers relative to the loaded runtime, or beside the
// in-tree library. The explicit worker directory retains priority.
inline void invoke(const std::string& id, const void* symbol, const std::filesystem::path& input,
                   const std::filesystem::path& output, detail::isolated::TempDirectory& temp, Work& work) {
  using namespace detail::isolated;
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(symbol, &location) && location.dli_fname) {
      const auto dir = fs::path(location.dli_fname).parent_path();
      for (const auto& path : {dir / "../libexec/graphmine", dir})
        if (fs::is_regular_file(path / ("graphmine-worker-" + id))) {
          options.worker_directory = path.string();
          break;
        }
    }
  }
  try {
    invoke_worker(id, {input.string(), output.string()}, options, temp, {}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit" :
                  error.code == StatusCode::backend_unavailable ? "backend_unavailable" :
                  "backend_failure", error.what());
  }
  work.tick(0);
}
}  // namespace graphmine::runtime::extension_worker
