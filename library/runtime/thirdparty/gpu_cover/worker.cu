#include "solver.cuh"

namespace cv = graphmine_gpu_cover;

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream input(argv[1]);
  std::string pin, tail;
  unsigned n, m;
  if (!(input >> pin >> n >> m) || pin != cv::pin || !n || n > cv::limit ||
      m > n * (n - 1) / 2) return 2;
  cv::Rows rows(n);
  for (unsigned i = 0; i < m; ++i) {
    unsigned u, v;
    if (!(input >> u >> v) || u >= v || v >= n || ((rows[u] >> v) & 1u)) return 2;
    rows[u] |= std::uint32_t{1} << v;
    rows[v] |= std::uint32_t{1} << u;
  }
  if (input >> tail) return 2;
  cv::Solver solve(n);
  unsigned size = solve(rows);
  const auto flags = cv::witness(solve, rows, size);
  std::ofstream output(argv[2]);
  output << pin << ' ' << n << ' ' << size << ' ' << solve.calls << '\n' << flags << '\n';
  return output.flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << "Vertex cover worker failed. " << error.what() << '\n';
  return 1;
}
