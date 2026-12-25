#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>

#include "gunrock.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_gunrock;
bool gunrock_compiled() noexcept { return true; }

GunrockResult gunrock_call(const WeightedGraph& graph, const std::string& op, int device, Work& work,
                           const GunrockOptions& args) {
  using namespace detail::isolated;
  const auto n = graph.rows.size();
  std::size_t m = 0;
  for (const auto& row : graph.rows) m += row.size();
  if (n < 2 || n > wire::max_vertices || !m || m > wire::max_arcs)
    throw Failure("unsupported_input", "Gunrock requires 2..2048 vertices and 1..131072 normalized arcs");
  if (args.iterations < 1 || args.iterations > wire::max_steps)
    throw Failure("unsupported_input", "Gunrock supports at most 100000 iterations");
  if (op == "bc" && n > wire::max_bc_vertices)
    throw Failure("unsupported_input", "Gunrock all-source Brandes supports at most 96 vertices");
  work.tick((op == "bc" ? n : 1) * (n + m));
  TempDirectory temp;
  const auto response = temp.path / "response";
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << op << ' ' << n << ' ' << m << ' '
        << graph.directed << ' ' << args.source << ' ' << args.iterations << ' ' << std::setprecision(17)
        << args.alpha << ' ' << args.threshold << ' ' << args.spatial << ' ' << args.seeds.size() << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      for (const auto& arc : graph.rows[u]) {
        const auto w = arc.weight;
        if (op == "sssp" && (w < 1 || std::trunc(w) != w || w * n > 9007199254740991.))
          throw Failure("unsupported_input", "Gunrock SSSP requires positive integer costs with n*max_cost < 2^53");
        if (op == "pr" && (w < 0 || w > 1e12 || (w > 0 && w < 1e-12)))
          throw Failure("unsupported_input", "Gunrock PageRank accepts zero or positive weights in [1e-12,1e12]");
        if (op != "sssp" && op != "mst" && op != "pr" && w != 1)
          throw Failure("unsupported_input", "This Gunrock profile requires normalized unit arcs");
        if (u == arc.target) throw Failure("unsupported_input", "Gunrock requires loop-free normalized input");
        out << u << ' ' << arc.target << ' ' << w << '\n';
      }
    }
    for (const auto& seed : args.seeds)
      out << seed.vertex << ' ' << seed.latitude << ' ' << seed.longitude << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write Gunrock request");
  }
  invoke_gpu_worker("gunrock", gunrock_compiled, device, temp, work);
  std::error_code error;
  if (fs::file_size(response, error) > 512 + n * 128 || error)
    throw Failure("backend_failure", "Missing or oversized Gunrock response");
  std::ifstream in(response);
  in.imbue(std::locale::classic());
  int version;
  bool exhausted;
  std::string pin, operation, extra;
  std::size_t count;
  GunrockResult result;
  const bool rank = op == "pr" || op == "ppr";
  if (!(in >> version >> pin >> operation >> count >> result.steps >> exhausted >> result.total) ||
      version != wire::version || pin != wire::pin || operation != op ||
      ((rank || op == "geo") && (!result.steps || result.steps > args.iterations)) ||
      (exhausted && (!rank || count || result.steps != args.iterations)))
    throw Failure("backend_failure", "Gunrock source revision, protocol or iteration mismatch");
  if (exhausted) throw Failure("convergence_failure", "Gunrock exhausted max_iterations before convergence");
  if (count != (op == "mst" ? n - 1 : op == "geo" ? 3 * n : n))
    throw Failure("correctness_mismatch", "Incorrect Gunrock result dimensions");
  result.values.resize(count);
  for (auto& value : result.values)
    if (!(in >> value) || !std::isfinite(value) ||
        (!rank && op != "bc" && op != "geo" && std::trunc(value) != value))
      throw Failure("backend_failure", "Malformed Gunrock result value");
  if (in >> extra) throw Failure("backend_failure", "Unexpected data after Gunrock result");
  return result;
}

std::vector<std::pair<VertexIndex, VertexIndex>> gunrock_tree(const WeightedGraph& input, bool maximum,
                                                             int device, Work& work) {
  const auto n = input.rows.size();
  if (n < 2 || n > wire::max_vertices)
    throw Failure("unsupported_input", "Gunrock MST requires 2..2048 vertices");
  // The original Boruvka routine terminates at one supervertex.
  std::vector<bool> seen(n);
  std::vector<VertexIndex> queue{0};
  seen[0] = true;
  for (std::size_t i = 0; i < queue.size(); ++i)
    for (const auto& arc : input.rows[queue[i]]) {
      work.tick();
      if (!seen[arc.target]) {
        seen[arc.target] = true;
        queue.push_back(arc.target);
      }
    }
  if (queue.size() != n) throw Failure("unsupported_input", "Gunrock MST requires a connected graph");
  auto graph = input;
  std::vector<std::pair<VertexIndex, VertexIndex>> endpoints;
  std::vector<std::int64_t> weights;
  for (VertexIndex u = 0; u < n; ++u)
    for (auto& arc : graph.rows[u]) {
      if (std::trunc(arc.weight) != arc.weight || std::abs(arc.weight) > wire::max_mst_weight)
        throw Failure("unsupported_input", "Gunrock MST requires integral weights of magnitude <= 1000000");
      if (maximum) arc.weight = -arc.weight;
      endpoints.emplace_back(u, arc.target);
      weights.push_back(static_cast<std::int64_t>(arc.weight));
    }
  const auto tree = gunrock_call(graph, "mst", device, work);
  std::int64_t total = 0;
  std::vector<std::pair<VertexIndex, VertexIndex>> result;
  for (const auto index : tree.values) {
    if (index < 0 || index >= endpoints.size())
      throw Failure("correctness_mismatch", "Gunrock tree contains an invalid arc index");
    const auto id = static_cast<std::size_t>(index);
    result.push_back(endpoints[id]);
    total += weights[id];
  }
  if (total != tree.total) throw Failure("correctness_mismatch", "Gunrock tree edge weights disagree with its total");
  return result;
}

std::vector<std::uint64_t> gunrock_triangles(const WeightedGraph& input, int device, Work& work) {
  const auto triangles = gunrock_call(input, "tc", device, work);
  std::vector<std::uint64_t> counts;
  std::int64_t total = 0;
  for (const auto value : triangles.values) {
    const auto degree = input.rows[counts.size()].size();
    if (value < 0 || value > (degree < 2 ? 0 : degree * (degree - 1) / 2))
      throw Failure("correctness_mismatch", "Gunrock triangle incidence exceeds the degree bound");
    counts.push_back(static_cast<std::uint64_t>(value));
    total += counts.back();
  }
  if (total != triangles.total || total % 3)
    throw Failure("correctness_mismatch", "Gunrock triangle reduction differs from the per-vertex counts");
  return counts;
}
}  // namespace graphmine::runtime
