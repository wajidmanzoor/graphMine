#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <set>

#include "force_layout.hpp"
#include "gpu_layout.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_gpu_layout;
bool gpu_layout_compiled() noexcept { return true; }

json::object gpu_layout(const Graph& graph, const json::object& args, int device, Work& work) {
  using namespace family_util;
  fields(args, {"dimensions", "force_model", "weight_mode", "iterations", "random_seed",
                "initial_positions", "optimal_distance", "force_tolerance", "solution_quality"});
  const auto quality = choice(args, "solution_quality", "approximate", {"approximate", "converged"});
  const auto tol = numeric::tolerance(args, "force_tolerance");
  const auto steps = natural(args, "iterations", 50, 1);
  const auto seed = natural(args, "random_seed", 0);
  const auto n = graph.vertex_count();
  if (n < 2 || n > wire::max_vertices || graph.directed() || steps > wire::max_steps ||
      seed > std::numeric_limits<std::uint32_t>::max() ||
      choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"}) != "unweighted" ||
      natural(args, "dimensions", 2) != 2 ||
      choice(args, "force_model", "fruchterman_reingold",
             {"fruchterman_reingold", "kamada_kawai", "forceatlas2"}) != "forceatlas2" ||
      (args.contains("optimal_distance") && !args.at("optimal_distance").is_null()))
    throw Failure("unsupported_input", "GPUGraphLayout needs explicit unweighted 2D ForceAtlas2, undirected input with 2..1024 vertices, 1..1000 iterations, uint32 seed and no optimal_distance");
  auto input = force_layout_input(graph, false, 2, work);
  std::vector<std::pair<VertexIndex, VertexIndex>> pairs;
  std::vector<double> mass(n, 1.);
  for (VertexIndex u = 0; u < n; ++u)
    for (VertexIndex v = u + 1; v < n; ++v)
      if (input.weights(u, v)) {
        if (pairs.size() >= wire::max_edges)
          throw Failure("unsupported_input", "GPUGraphLayout supports up to 65536 normalized edges");
        pairs.emplace_back(u, v);
        ++mass[u];
        ++mass[v];
      }
  if (pairs.empty()) throw Failure("unsupported_input", "GPUGraphLayout requires at least one edge");
  const bool supplied = args.contains("initial_positions") && !args.at("initial_positions").is_null();
  if (supplied) {
    const auto rows = vertex_values(graph, args.at("initial_positions"), "initial_positions");
    std::set<std::pair<float, float>> unique;
    for (std::size_t v = 0; v < n; ++v) {
      require(rows[v].is_array() && rows[v].as_array().size() == 2,
              "Initial positions require two coordinates");
      for (std::size_t j = 0; j < 2; ++j) {
        const auto x = numeric::float64(rows[v].as_array()[j], "initial coordinate");
        require(std::abs(x) <= 1e8, "Initial coordinate exceeds GPUGraphLayout range");
        input.positions(v, j) = static_cast<float>(x);
      }
      if (!unique.emplace(input.positions(v, 0), input.positions(v, 1)).second)
        throw Failure("unsupported_input", "Barnes-Hut requires distinct initial float32 positions");
    }
  }
  work.tick_product({n + pairs.size(), steps});
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    // Upstream UGraph reads only the edge rows and skips comment lines.
    out << "# " << wire::pin << ' ' << n << ' ' << pairs.size() << ' ' << steps << ' '
        << seed << ' ' << supplied << '\n' << std::setprecision(std::numeric_limits<float>::max_digits10);
    for (const auto& [u, v] : pairs) out << u << ' ' << v << '\n';
    if (supplied)
      for (std::size_t v = 0; v < n; ++v)
        out << "# " << input.positions(v, 0) << ' ' << input.positions(v, 1) << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GPUGraphLayout input");
  }
  invoke_gpu_worker("gpugraphlayout", gpu_layout_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, extra;
  std::size_t count, completed;
  if (!(in >> pin >> count >> completed) || pin != wire::pin || count != n || completed != steps)
    throw Failure("backend_failure", "Invalid GPUGraphLayout response");
  auto& pos = input.positions;
  json::array rows;
  for (VertexIndex v = 0; v < n; ++v) {
    std::size_t index;
    float x, y;
    if (!(in >> index >> x >> y) || index != v || !std::isfinite(x) || !std::isfinite(y))
      throw Failure("backend_failure", "Invalid GPUGraphLayout position");
    pos(v, 0) = x;
    pos(v, 1) = y;
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))},
                                {"coordinates", json::array{pos(v, 0), pos(v, 1)}}});
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected GPUGraphLayout data");

  // Score the returned layout using the ungrouped potentials corresponding
  // to the pinned soft repulsion, linear attraction and weak gravity.
  std::vector<std::array<double, 2>> force(n);
  long double energy = 0;
  for (std::size_t u = 0; u < n; ++u) {
    const double radius = std::hypot(pos(u, 0), pos(u, 1));
    energy += wire::gravity * mass[u] * radius;
    if (radius > 0)
      for (int j = 0; j < 2; ++j)
        force[u][j] -= wire::gravity * mass[u] * pos(u, j) / radius;
    for (std::size_t v = u + 1; v < n; ++v) {
      work.tick();
      const double dx = pos(u, 0) - pos(v, 0), dy = pos(u, 1) - pos(v, 1);
      const double squared = dx * dx + dy * dy;
      const double softened = squared + wire::softening * wire::softening;
      const double repulsion = wire::scale * mass[u] * mass[v];
      const double attraction = input.weights(u, v);
      energy += (attraction * squared - repulsion * std::log(softened)) / 2;
      const double factor = repulsion / softened - attraction;
      for (int j = 0; j < 2; ++j) {
        const double delta = factor * (pos(u, j) - pos(v, j));
        force[u][j] += delta;
        force[v][j] -= delta;
      }
    }
  }
  double residual = 0;
  for (const auto& f : force) residual = std::max(residual, std::hypot(f[0], f[1]));
  const bool converged = residual <= tol;
  if (quality == "converged" && !converged)
    throw Failure("backend_failure", "GPUGraphLayout did not meet the requested force tolerance");
  work.output(n * 2);
  auto result = output(
      {{"dimensions", 2}, {"force_model", "forceatlas2"}, {"weight_mode", "unweighted"},
       {"iterations", steps}, {"random_seed", seed},
       {"initial_positions", supplied ? args.at("initial_positions") : json::value(nullptr)},
       {"optimal_distance", nullptr}, {"force_tolerance", tol}, {"solution_quality", quality}},
      {{"vertex_positions", rows}, {"dimensions", 2}, {"iterations_run", completed},
       {"final_energy", numeric::finite(energy)}, {"max_force_norm", numeric::finite(residual)},
       {"converged", converged}}, {{"positions", result_port("vertex_positions", rows)}}, true, "approximate");
  result["diagnostics"] = json::object{{"solver", "RPGraph::CUDAForceAtlas2"},
      {"position_precision", "float32"}, {"barnes_hut", true}, {"theta", 1.},
      {"scaling_ratio", wire::scale}, {"softening", wire::softening}, {"gravity", wire::gravity},
      {"strong_gravity", false}, {"initialization", supplied ? "supplied" : "upstream_seeded"},
      {"scoring", "direct_all_pairs"}, {"optimality_claimed", false}};
  return result;
}
}  // namespace graphmine::runtime
