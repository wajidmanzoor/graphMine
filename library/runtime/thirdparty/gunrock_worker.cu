// Isolated Gunrock worker. All solvers come from the pinned upstream headers.
#include <gunrock/algorithms/bfs.hxx>
#include <gunrock/algorithms/sssp.hxx>
#include <gunrock/algorithms/mst.hxx>
#include <gunrock/algorithms/kcore.hxx>
#include <gunrock/algorithms/bc.hxx>
#include <gunrock/algorithms/pr.hxx>
#include <gunrock/algorithms/ppr.hxx>
#include <gunrock/algorithms/tc.hxx>
#include <gunrock/algorithms/color.hxx>
#include <gunrock/algorithms/geo.hxx>
#include <fstream>
#include <iomanip>
#include <numeric>
#include <set>

#include "gunrock_protocol.hpp"

namespace {
using namespace gunrock;
using namespace gunrock::memory;
namespace wire = graphmine_gunrock;

// The current tc::run clears all frontiers and its advance operator reads
// vertices from a frontier. Supply all CSR rows at the framework's input hook.
template<class Problem>
struct TriangleInput final : tc::enactor_t<Problem> {
  using tc::enactor_t<Problem>::enactor_t;
  void prepare_frontier(typename tc::enactor_t<Problem>::frontier_t* input,
                        gcuda::multi_context_t& context) override {
    input->sequence(0, this->get_problem()->get_graph().get_number_of_vertices(),
                    context.get_context(0)->stream());
  }
};

// Expose the selected CSR indices while the original Boruvka round's public
// buffers are live. A mutually chosen edge occurs twice in min_neighbors.
template<class Problem>
struct TreeWitness final : mst::enactor_t<Problem> {
  using mst::enactor_t<Problem>::enactor_t;
  std::set<int> edges;
  bool is_converged(gcuda::multi_context_t& context) override {
    if (this->iteration) {
      thrust::host_vector<int> selected = this->get_problem()->min_neighbors;
      for (int id : selected)
        if (id != std::numeric_limits<int>::max()) edges.insert(id);
    }
    return mst::enactor_t<Problem>::is_converged(context);
  }
};

// Preserve the upstream stopping condition, plus GraphMine's iteration budget.
// An exhausted worker never emits partial scores as a success.
template<class Enactor>
struct Budgeted final : Enactor {
  using Enactor::Enactor;
  int bound = 0;
  bool exhausted = false;
  bool is_converged(gcuda::multi_context_t& context) override {
    if (Enactor::is_converged(context)) return true;
    exhausted = this->iteration >= bound;
    return exhausted;
  }
};

struct Output {
  std::vector<double> values;
  int steps = 0;
  bool exhausted = false;
  long long total = 0;

  template<class T>
  void read(const thrust::device_vector<T>& vector) {
    thrust::host_vector<T> host = vector;
    values.assign(host.begin(), host.end());
  }

  template<class Solver>
  void rank(Solver& solver, int limit, const thrust::device_vector<double>& vector) {
    solver.bound = limit;
    solver.enact();
    exhausted = solver.exhausted;
    steps = solver.iteration;
    if (!exhausted) read(vector);
  }
};

template<class T>
using Csr = format::csr_t<memory_space_t::device, int, int, T>;

template<class T>
void load(Csr<T>& csr, const std::vector<int>& offsets, const std::vector<int>& columns,
          const std::vector<double>& weights) {
  csr.row_offsets.assign(offsets.begin(), offsets.end());
  csr.column_indices.assign(columns.begin(), columns.end());
  csr.nonzero_values.assign(weights.begin(), weights.end());
}

int run(const char* request, const char* response) {
  std::ifstream in(request);
  std::string pin, op, extra;
  int version, n, m, source, limit, spatial, seeds;
  bool directed;
  double alpha, threshold;
  if (!(in >> version >> pin >> op >> n >> m >> directed >> source >> limit >> alpha >> threshold >> spatial >> seeds)
      || version != wire::version || pin != wire::pin || n < 2 || n > wire::max_vertices ||
      m < 1 || m > wire::max_arcs || source < 0 || source >= n || limit < 1 || limit > wire::max_steps ||
      seeds < 0 || seeds > n || (op != "geo" && seeds) || (op == "bc" && n > wire::max_bc_vertices) ||
      ((op == "ppr" || op == "pr") && !(alpha > 0 && alpha < 1 && threshold > 0)) ||
      (op == "geo" && (limit > wire::max_geo_iterations || spatial < 1 || spatial > wire::max_geo_iterations)))
    return 2;
  std::vector<int> offsets(n + 1, 0), columns(m);
  std::vector<double> weights(m);
  int last = -1;
  for (int e = 0; e < m; ++e) {
    int u, v;
    double w;
    if (!(in >> u >> v >> w) || u < 0 || v < 0 || u >= n || v >= n || u == v || !std::isfinite(w) ||
        u < last || (u == last && v <= columns[e-1]) ||
        (op == "mst" && (std::abs(w) > wire::max_mst_weight || std::trunc(w) != w)) ||
        (op != "mst" && w < 0)) return 2;
    ++offsets[u + 1];
    columns[e] = v;
    weights[e] = w;
    last = u;
  }
  std::partial_sum(offsets.begin(), offsets.end(), offsets.begin());
  std::vector<geo::coordinates_t> locations;
  if (op == "geo") {
    locations.resize(n, {NAN, NAN});
    for (int i = 0; i < seeds; ++i) {
      int v;
      float lat, lon;
      if (!(in >> v >> lat >> lon) || v < 0 || v >= n || std::abs(lat) > 90 || std::abs(lon) > 180) return 2;
      locations[v] = {lat, lon};
    }
  }
  if (in >> extra) return 2;
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  auto ctx = std::make_shared<gcuda::multi_context_t>(0);
  graph::graph_properties_t properties;
  properties.directed = directed;
  properties.symmetric = !directed;
  Output out;
  if (op == "mst") {
    Csr<int> csr(n, n, m);
    load(csr, offsets, columns, weights);
    auto graph = graph::build<memory_space_t::device>(properties, csr);
    thrust::device_vector<int> total(1, 0);
    mst::param_t<int> options;
    mst::result_t<int, int> result(total.data().get());
    mst::problem_t<decltype(graph), decltype(options), decltype(result)> problem(graph, options, result, ctx);
    problem.init();
    problem.reset();
    TreeWitness<decltype(problem)> solver(&problem, ctx);
    solver.enact();
    out.values.assign(solver.edges.begin(), solver.edges.end());
    out.total = total[0];
    out.steps = solver.iteration;
  } else {
    Csr<double> csr(n, n, m);
    load(csr, offsets, columns, weights);
    auto graph = graph::build<memory_space_t::device>(properties, csr);
    thrust::device_vector<int> integers(n, 0), parent(n, -1);
    thrust::device_vector<double> scores(n, 0);
    auto ids = integers.data().get();
    auto data = scores.data().get();
    if (op == "bfs") {
      bfs::run(graph, source, ids, parent.data().get(), ctx);
      out.read(integers);
      for (auto& value : out.values) if (value == INT_MAX) value = -1;
    } else if (op == "sssp") {
      sssp::run(graph, source, data, parent.data().get(), ctx);
      out.read(scores);
      for (auto& value : out.values) if (value == std::numeric_limits<double>::max()) value = -1;
    } else if (op == "kcore") {
      kcore::run(graph, ids, ctx);
      out.read(integers);
    } else if (op == "color") {
      color::run(graph, ids, ctx);
      out.read(integers);
    } else if (op == "bc") {
      // Upstream always adds one half of each ordered dependency.
      for (int v = 0; v < n; ++v) bc::run(graph, v, data, ctx);
      out.read(scores);
      for (auto& value : out.values) value *= 2;
    } else if (op == "pr") {
      pr::param_t<double> options(alpha, threshold);
      pr::result_t<double> result(data);
      pr::problem_t<decltype(graph), decltype(options), decltype(result)> problem(graph, options, result, ctx);
      problem.init();
      problem.reset();
      enactor_properties_t properties;
      properties.self_manage_frontiers = true;
      Budgeted<pr::enactor_t<decltype(problem)>> solver(&problem, ctx, properties);
      out.rank(solver, limit, scores);
    } else if (op == "ppr") {
      ppr::param_t<int, double> options(source, alpha, threshold);
      ppr::result_t<double> result(data);
      ppr::problem_t<decltype(graph), decltype(options), decltype(result)> problem(graph, options, result, ctx);
      problem.init();
      problem.reset();
      Budgeted<ppr::enactor_t<decltype(problem)>> solver(&problem, ctx);
      out.rank(solver, limit, scores);
    } else if (op == "tc") {
      std::size_t total = 0;
      tc::param_t<int> options(true);
      tc::result_t<int> result(ids, &total);
      tc::problem_t<decltype(graph), decltype(options), decltype(result)> problem(graph, options, result, ctx);
      problem.init();
      problem.reset();
      TriangleInput<decltype(problem)> solver(&problem, ctx, enactor_properties_t{});
      solver.enact();
      solver.post_process();
      out.read(integers);
      out.total = total;
    } else if (op == "geo") {
      thrust::device_vector<geo::coordinates_t> device(locations.begin(), locations.end());
      geo::run(graph, device.data().get(), limit, spatial, ctx);
      thrust::host_vector<geo::coordinates_t> host = device;
      for (auto point : host) {
        if (std::isnan(point.latitude) && std::isnan(point.longitude))
          out.values.insert(out.values.end(), {0, 0, 0});
        else
          out.values.insert(out.values.end(), {1, point.latitude, point.longitude});
      }
      out.steps = limit;
    } else return 2;
  }
  if (cudaDeviceSynchronize() != cudaSuccess || cudaGetLastError() != cudaSuccess) return 3;
  std::ofstream stream(response);
  stream << wire::version << ' ' << wire::pin << ' ' << op << ' ' << out.values.size() << ' '
         << out.steps << ' ' << out.exhausted << ' ' << out.total << '\n' << std::setprecision(17);
  for (auto value : out.values) stream << value << '\n';
  stream.close();
  return stream ? 0 : 5;
}
}  // namespace

int main(int argc, char** argv) try {
  return argc == 3 ? run(argv[1], argv[2]) : 2;
} catch (const std::exception& ex) {
  std::cerr << ex.what() << '\n';
  return 1;
}
