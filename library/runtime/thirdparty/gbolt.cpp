#include <dlfcn.h>
#include <fstream>
#include <iomanip>
#include <sstream>
#include "internal.hpp"
#include "worker_process.hpp"
namespace graphmine::runtime {
bool gbolt_compiled() noexcept { return true; }
std::string gbolt_call(const std::string& data, double support, Work& work) {
  using namespace detail::isolated;
  work.tick(0);
  TempDirectory temp;
  const auto input = temp.path / "graphs.gspan", output = temp.path / "patterns";
  { std::ofstream file(input); file << data;
    if (!file) throw Failure("backend_failure", "Cannot write gBolt input"); }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&gbolt_compiled), &location) && location.dli_fname) {
      const auto directory = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {directory / "../libexec/graphmine", directory})
        if (fs::is_regular_file(candidate / "graphmine-worker-gbolt")) {
          options.worker_directory = candidate.string(); break;
        }
    }
  }
  std::ostringstream fraction; fraction << std::setprecision(17) << support;
  try {
    invoke_worker("gbolt", {"-i", input.string(), "-o", output.string(), "-s", fraction.str(), "-d", "-n"},
        options, temp, {{"OMP_NUM_THREADS", "1"}, {"OMP_DYNAMIC", "FALSE"}}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
        : error.code == StatusCode::backend_unavailable ? "backend_unavailable" : "backend_failure", error.what());
  }
  work.tick(0);
  std::string result;
  for (const auto suffix : {".t0", ".nodes"}) {
    const auto path = fs::path(output.string() + suffix);
    std::error_code error;
    const auto size = fs::file_size(path, error);
    if (error) throw Failure("backend_failure", "Missing gBolt pattern output");
    if (size > 64*1024*1024 - result.size()) throw Failure("resource_limit", "gBolt pattern output exceeds 64 MiB");
    std::ifstream file(path);
    result.append(std::istreambuf_iterator<char>(file), {}); result.push_back('\n');
  }
  return result;
}
}
