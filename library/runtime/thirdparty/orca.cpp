#include <charconv>
#include <dlfcn.h>
#include <fstream>
#include "internal.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool orca_compiled() noexcept { return true; }
std::vector<std::vector<std::uint64_t>> orca_call(
    const std::vector<std::vector<VertexIndex>>& adjacency, unsigned size, Work& work) {
  using namespace detail::isolated;
  const auto n = adjacency.size();
  if (n > 512 || (size != 4 && size != 5))
    throw Failure("unsupported_input", "ORCA supports at most 512 vertices and graphlet sizes through five");
  const unsigned columns = size == 4 ? 15 : 73;
  if (!n) return {};
  TempDirectory temp;
  const auto input_path = temp.path / "input.txt", output_path = temp.path / "orbits.txt";
  std::size_t edges = 0;
  for (VertexIndex u = 0; u < n; ++u) for (auto v : adjacency[u]) if (u < v) ++edges;
  {
    std::ofstream input(input_path);
    input << n << ' ' << edges << '\n';
    for (VertexIndex u = 0; u < n; ++u) for (auto v : adjacency[u]) if (u < v) input << u << ' ' << v << '\n';
    if (!input) throw Failure("backend_failure", "Cannot write original ORCA input");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&orca_compiled), &location) && location.dli_fname) {
      const auto library_dir = fs::path(location.dli_fname).parent_path();
      for (const auto& candidate : {library_dir / "../libexec/graphmine", library_dir})
        if (fs::is_regular_file(candidate / "graphmine-worker-orca")) {
          options.worker_directory = candidate.string();
          break;
        }
    }
  }
  try {
    invoke_worker("orca", {std::to_string(size), input_path.string(), output_path.string()},
                  options, temp, {}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit"
        : error.code == StatusCode::backend_unavailable ? "backend_unavailable" : "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  const auto bytes = fs::file_size(output_path, error);
  if (error || bytes > 4096 + n * columns * 24)
    throw Failure("backend_failure", "Missing or oversized original ORCA response");
  std::ifstream output(output_path);
  std::vector<std::vector<std::uint64_t>> values(n, std::vector<std::uint64_t>(columns));
  std::string token;
  for (auto& row : values) for (auto& value : row) {
    work.tick();
    if (!(output >> token)) throw Failure("backend_failure", "ORCA omitted orbit counts");
    const auto parsed = std::from_chars(token.data(), token.data() + token.size(), value);
    if (parsed.ec != std::errc{} || parsed.ptr != token.data() + token.size() || value > INT64_MAX)
      throw Failure("backend_failure", "Invalid original ORCA orbit count");
  }
  if (output >> token) throw Failure("backend_failure", "ORCA returned extra orbit counts");
  return values;
}
}
