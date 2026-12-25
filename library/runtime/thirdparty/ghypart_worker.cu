#include "ghypart_protocol.hpp"
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <unistd.h>
#include "utility/utils.cuh"
#include "no_uvm_impl/use_no_uvm.cuh"

// The upstream driver also references a separate non-UVM program. Never link
// or dispatch it. All solver arguments below are fixed or typed numeric data.
void SetupWithoutUVM(OptionConfigs, char**, cudaDeviceProp) {
  throw std::runtime_error("gHyPart worker supports UVM only");
}

namespace {
std::vector<int> labels;
int cut = -1;

void capture_balance(Hypergraph* graph, int k, float tolerance, std::vector<int>& parts) {
  if (k != 2 || cudaDeviceSynchronize() != cudaSuccess)
    throw std::runtime_error("gHyPart synchronization failed");
  auto* begin = graph->nodes + N_PARTITION(graph);
  labels.assign(begin, begin + graph->nodeNum);
  for (int value : labels)
    if (value != 0 && value != 1) throw std::runtime_error("Invalid gHyPart partition");
  cut = computeHyperedgeCut(graph);
  computeBalanceResult(graph, k, tolerance, parts);
}
}  // namespace

// Observe the final full-size partition immediately before upstream cleanup.
#define computeBalanceResult capture_balance
#define main graphmine_ghypart_main
#include "main.cu"
#undef main
#undef computeBalanceResult

int main(int argc, char** argv) try {
  namespace wire = graphmine_ghypart;
  namespace fs = std::filesystem;
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  // Bound even a stalled upstream rebalancing loop. The parent enforces
  // shorter caller deadlines and removes the private request directory.
  alarm(30);
  std::ifstream in(argv[1]);
  const auto response = fs::absolute(argv[2]);
  const auto scratch = response.parent_path() / "uvm";
  if (!fs::create_directory(scratch)) return 2;
  fs::current_path(scratch);
  int n, m;
  double tolerance;
  if (!(in >> n >> m >> tolerance) || n < 8 || n > wire::max_vertices || n % 2 ||
      m < 1 || m > wire::max_nets || !(tolerance >= 0 && tolerance <= 0.5)) return 3;
  {
    std::ofstream hgr("instance.hgr");
    hgr << m << ' ' << n << '\n';
    int pins = 0;
    std::vector<int> seen(n, -1);
    for (int e = 0; e < m; ++e) {
      int count;
      if (!(in >> count) || count < 2 || count > wire::max_net_size ||
          (pins += count) > wire::max_pins) return 3;
      for (int j = 0; j < count; ++j) {
        int v;
        if (!(in >> v) || v < 0 || v >= n || seen[v] == e) return 3;
        seen[v] = e;
        hgr << (j ? " " : "") << v + 1;
      }
      hgr << '\n';
    }
    if (std::find(seen.begin(), seen.end(), -1) != seen.end() ||
        (in >> std::ws).peek() != EOF || !hgr.flush()) return 3;
  }
  // Upstream derives max/min = (50 + bal)/(50 - bal).
  std::ostringstream percent;
  percent << std::setprecision(17) << 50.0 * tolerance;
  std::string args[] = {"gHyPart", "instance.hgr", "-useuvm", "1", "-bal", percent.str()};
  char* params[7]{};
  for (int i = 0; i < 6; ++i) params[i] = args[i].data();
  if (graphmine_ghypart_main(6, params) || labels.size() != static_cast<std::size_t>(n) ||
      cut < 0 || cut > m || cudaDeviceSynchronize() != cudaSuccess) return 4;
  std::ofstream out(response);
  out << wire::pin << '\n' << cut << '\n';
  for (int value : labels) out << value << '\n';
  return out.flush() ? 0 : 5;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 6;
}
