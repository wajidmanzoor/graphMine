// Run the pinned solvers in their own process. MQLib uses global rand() and exit().
#include "heuristics/maxcut/baseline.h"
#include "heuristics/maxcut/burer2002.h"
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <string>

namespace {
constexpr const char* pin = "585496274af5abb0849d0d47e135496b4688680b";

// Stop via the documented callback after the first complete rank-two solve
// and its original 1- and 2-swap passes. No wall-clock dependent restart count.
class FirstReport final : public MaxCutCallback {
 public:
  bool Report(const MaxCutSimpleSolution&, bool, double) override { return false; }
  bool Report(const MaxCutSimpleSolution&, bool, double, int) override { return false; }
};

bool emit(const MaxCutHeuristic& solver, const char* path) {
  const auto& solution = solver.get_best_solution();
  const double score = solution.get_weight();
  if (!std::isfinite(score) || std::abs(score) > 32768000000.0 || std::trunc(score) != score)
    return false;
  std::ofstream stream(path);
  stream << pin << ' ' << static_cast<long long>(score);
  for (const auto label : solution.get_assignments()) stream << ' ' << label;
  stream << '\n';
  return static_cast<bool>(stream);
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string source, method;
  int n, m;
  unsigned seed;
  if (!(in >> source >> method >> seed >> n >> m) || source != pin ||
      n < 1 || n > 512 || m < 0 || m > 32768)
    return 2;
  std::vector<Instance::InstanceTuple> edges;
  for (int i = 0; i < m; ++i) {
    int u, v;
    long long w;
    if (!(in >> u >> v >> w) || u < 1 || u >= v || v > n ||
        w < -32768000000LL || w > 32768000000LL || !w)
      return 2;
    edges.emplace_back(std::make_pair(u, v), static_cast<double>(w));
  }
  std::srand(seed);
  const MaxCutInstance instance(edges, n);
  if (method == "one_exchange") {
    // Baseline casts its second argument to an iteration count, then
    // reports the final start only. A fractional value below 1 cannot stop.
    const Baseline solver(instance, 1.0, false, nullptr);
    return emit(solver, argv[2]) ? 0 : 3;
  }
  if (method == "burer2002" && !edges.empty()) {
    FirstReport stop;
    const Burer2002 solver(instance, 1.0, false, &stop);
    return emit(solver, argv[2]) ? 0 : 3;
  }
  return 2;
}
