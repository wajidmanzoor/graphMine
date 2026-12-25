// One GPU request per process. Build the CSR expected by the original GTF
// enactor, including the sorted source/sink rows and reverse arc indices.
#include "gunrock_gtf_protocol.hpp"
#include <gunrock/app/gtf/gtf_app.cu>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>
#include <map>
#include <stdexcept>
#include <vector>

namespace {
namespace wire = graphmine_gunrock_gtf;
using namespace gunrock;
using Index = unsigned;
using GraphType = app::TestGraph<Index, Index, double, graph::HAS_EDGE_VALUES | graph::HAS_CSR>;
using Problem = app::gtf::Problem<GraphType>;
using Enactor = app::gtf::Enactor<Problem>;

void check(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  int version;
  std::string pin, tail;
  Index n, m;
  if (!(in >> version >> pin >> n >> m) || version != wire::version || pin != wire::pin ||
      n < 2 || n > wire::max_vertices || !m || m > wire::max_edges) return 2;
  std::vector<double> y(n), initial(n + 2), solution(n + 2);
  std::vector<std::pair<Index, Index>> pairs;
  std::vector<std::map<Index, double>> rows(n + 2);
  long double sum = 0;
  for (auto& t : y) {
    if (!(in >> t) || !std::isfinite(t) || std::abs(t) > wire::max_signal) return 2;
    sum += t;
  }
  for (Index i = 0; i < m; ++i) {
    Index u, v;
    double w;
    if (!(in >> u >> v >> w) || u >= n || v >= n || u == v || !std::isfinite(w) ||
        w < wire::min_capacity || w > wire::max_capacity || rows[u].count(v)) return 2;
    rows[u][v] = rows[v][u] = w;
    pairs.emplace_back(u, v);
  }
  if (in >> tail) return 2;

  // Translation commutes with graph total variation. All fitted values lie
  // between min(y) and max(y) by clipping. A shift of 4 - min(y) therefore
  // keeps every group above the original final soft threshold of 3. The
  // centered terminal capacities do not depend on this shift.
  const double mean = sum / n, offset = 1 - *std::min_element(y.begin(), y.end());
  initial[0] = mean + offset + 3;
  for (Index v = 0; v < n; ++v) {
    rows[n][v] = std::max(0.0, y[v] - mean);
    rows[v][n] = 0;
    rows[v][n + 1] = std::max(0.0, mean - y[v]);
    rows[n + 1][v] = 0;
  }
  util::Parameters p("graphmine-gtf");
  check(graphio::UseParameters(p));
  check(app::gtf::UseParameters(p));
  check(app::UseParameters_test(p));
  // The nested MF application reads this option. Its example uses 10 for
  // every augmented graph size admitted here.
  check(p.Use<int>("num-repeats", util::REQUIRED_ARGUMENT | util::SINGLE_VALUE |
                  util::OPTIONAL_PARAMETER, 10, "MF repeats", __FILE__, __LINE__));
  char arg0[] = "gtf", arg1[] = "--device=0", arg2[] = "--quiet";
  // Both frontiers fit the augmented arc count plus two. Avoid copying
  // the unused tail when Gunrock grows its MF queue on dense graphs.
  char arg3[] = "--queue-factor=32";
  char* args[] = {arg0, arg1, arg2, arg3, nullptr};
  check(p.Parse_CommandLine(4, args));
  if (32 * (n + 2) < 2 * m + 4 * n + 2) return 3;
  check(p.Set("source", n));
  check(p.Set("sink", n + 1));
  GraphType g;
  check(g.CsrT::Allocate(n + 2, 2 * m + 4 * n, util::HOST));
  check(g.FromCsr(g.csr(), util::HOST, 0, true, true));
  if (g.nodes != n + 2 || g.edges != 2 * m + 4 * n) return 3;
  Index e = 0;
  for (Index v = 0; v < g.nodes; ++v) {
    g.row_offsets[v] = e;
    for (const auto& item : rows[v]) {
      g.column_indices[e] = item.first;
      g.edge_values[e++] = item.second;
    }
  }
  if (e != g.edges) return 3;
  g.row_offsets[g.nodes] = e;
  std::vector<Index> reverse(e);
  std::vector<double> residuals(e);
  std::map<std::pair<Index, Index>, Index> ids;
  app::mf::GetEdgesIds(g, ids);
  app::mf::InitReverse(g, ids, reverse.data());
  for (Index i = 0; i < e; ++i)
    if (reverse[i] >= e || reverse[reverse[i]] != i) return 3;
  Problem problem(p);
  Enactor enactor;
  check(problem.Init(g, util::DEVICE));
  check(enactor.Init(problem, util::DEVICE));
  check(problem.Reset(g, initial.data(), reverse.data(), util::DEVICE));
  // Extract copies two unused terminal slots too. Initialize every slot to
  // a NaN sentinel and reject any unfilled user vertex.
  check(cudaMemset(problem.data_slices[0][0].Y.GetPointer(util::DEVICE), 0xff,
                   sizeof(double) * g.nodes));
  check(enactor.Reset(n, util::DEVICE));
  check(enactor.Enact());
  check(problem.Extract(solution.data(), residuals.data()));
  check(cudaDeviceSynchronize());
  const auto steps = enactor.enactor_slices[0].enactor_stats.iteration;
  for (Index v = 0; v < n; ++v)
    if (!std::isfinite(solution[v]) || solution[v] <= 0) return 3;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << std::setprecision(17) << version << ' ' << pin << ' ' << n << ' ' << m << ' ' << steps << '\n';
  for (Index v = 0; v < n; ++v) out << solution[v] - offset << '\n';
  for (const auto& pair : pairs) {
    const Index i = ids.at(pair);
    out << residuals[i] << ' ' << residuals[reverse[i]] << '\n';
  }
  out.close();
  check(enactor.Release(util::DEVICE));
  check(problem.Release(util::DEVICE));
  check(g.Release());
  return out ? 0 : 1;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 1;
}
