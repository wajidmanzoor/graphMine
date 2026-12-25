#include <cmath>
#include <dlfcn.h>
#include <fstream>
#include "family_util.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool mqlib_compiled() noexcept { return true; }

json::object mqlib_max_cut(const Graph& graph, const json::object& args, Work& work) {
  using namespace detail::isolated;
  using namespace family_util;
  constexpr const char* pin = "585496274af5abb0849d0d47e135496b4688680b";
  fields(args, {"method", "seed"});
  const auto method = choice(args, "method", "one_exchange", {"one_exchange", "burer2002"});
  const auto seed = natural(args, "seed", 0);
  const auto n = graph.vertex_count();
  if (graph.directed() || n < 1 || n > 512 || graph.canonical().edges.size() > 32768 || seed > UINT32_MAX)
    throw Failure("unsupported_input", "MQLib requires undirected input, 1..512 vertices, at most 32768 edges and a uint32 seed");
  using Pair = std::pair<VertexIndex, VertexIndex>;
  std::map<Pair, std::int64_t> edges;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u == v) continue;
    const auto w = edge.weight.value_or(1.);
    if (!std::isfinite(w) || std::trunc(w) != w || std::abs(w) > 1000000)
      throw Failure("unsupported_input", "MQLib expects integral edge weights between -1000000 and 1000000");
    edges[std::minmax(u, v)] += static_cast<std::int64_t>(w);
  }
  for (auto it = edges.begin(); it != edges.end();) {
    if (it->second == 0) it = edges.erase(it);
    else ++it;
  }
  if (method == "burer2002" && edges.empty())
    throw Failure("unsupported_input", "Burer2002 requires a nonzero weight norm");
  work.tick_product({n, edges.size() + 1});
  work.output(n + 1);
  TempDirectory temp;
  const auto input = temp.path / "input", output_path = temp.path / "cut";
  {
    std::ofstream file(input);
    file << pin << ' ' << method << ' ' << seed << ' ' << n << ' ' << edges.size() << '\n';
    // Instance::Load takes one-based endpoints even for the in-memory constructor.
    for (const auto& [uv, w] : edges)
      file << uv.first + 1 << ' ' << uv.second + 1 << ' ' << w << '\n';
    file.close();
    if (!file) throw Failure("backend_failure", "Cannot write MQLib input");
  }
  IsolatedBackendOptions options;
  options.execution.device_ids.clear();
  if (!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if (dladdr(reinterpret_cast<const void*>(&mqlib_compiled), &location) && location.dli_fname) {
      const auto dir = fs::path(location.dli_fname).parent_path();
      for (const auto& path : {dir / "../libexec/graphmine", dir})
        if (fs::is_regular_file(path / "graphmine-worker-mqlib")) {
          options.worker_directory = path.string();
          break;
        }
    }
  }
  try {
    invoke_worker("mqlib", {input.string(), output_path.string()}, options, temp, {}, work.deadline());
  } catch (const BackendError& error) {
    throw Failure(error.code == StatusCode::resource_exhausted ? "resource_limit" :
                  error.code == StatusCode::backend_unavailable ? "backend_unavailable" :
                  "backend_failure", error.what());
  }
  work.tick(0);
  std::error_code error;
  if (fs::file_size(output_path, error) > 128 + 4 * n || error)
    throw Failure("backend_failure", "Missing or oversized MQLib response");
  std::ifstream file(output_path);
  std::string token;
  std::int64_t score;
  if (!(file >> token >> score) || token != pin)
    throw Failure("backend_failure", "Invalid MQLib source pin or result");
  std::vector<int> assignment(n);
  json::array sides[2];
  for (VertexIndex v = 0; v < n; ++v) {
    if (!(file >> assignment[v]) || (assignment[v] != -1 && assignment[v] != 1))
      throw Failure("backend_failure", "MQLib did not assign each vertex to one of two sides");
    sides[assignment[v] == 1].push_back(id_json(graph.external_id(v)));
  }
  if (file >> token) throw Failure("backend_failure", "Extra MQLib assignments");
  std::int64_t checked = 0;
  for (const auto& [uv, w] : edges)
    if (assignment[uv.first] != assignment[uv.second]) checked += w;
  if (score != checked) throw Failure("correctness_mismatch", "MQLib cut weight disagrees with its partition");
  json::array groups;
  for (int i = 0; i < 2; ++i) groups.push_back(json::object{{"group", i}, {"vertices", std::move(sides[i])}});
  auto answer = output({{"method", method}, {"seed", seed}}, {{"groups", groups}, {"value", checked}},
      {{"groups", result_port("vertex_groups", groups)}, {"value", result_port("scalar", checked)}},
      true, "approximate");
  answer["diagnostics"] = json::object{{"solver", method == "one_exchange"
      ? "MQLib Baseline, one random start with AllFirst1Swap"
      : "MQLib Burer2002, first rank-two solve and its local searches"},
      {"reports", 1}, {"optimality_certified", false}, {"verified_cut_weight", checked}};
  return answer;
}
}  // namespace graphmine::runtime
