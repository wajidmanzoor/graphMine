// Isolate the legacy template and its CUDA context. No score postprocessing.
#include "gunrock_hits_protocol.hpp"
#include <gunrock/app/hits/hits_app.cu>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>
#include <string>
#include <vector>

int main(int argc, char** argv) try {
  namespace wire = graphmine_gunrock_hits;
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  in.imbue(std::locale::classic());
  std::string pin, tail;
  int version, n, m, iterations;
  float tolerance;
  if (!(in >> version >> pin >> n >> m >> iterations >> tolerance) ||
      version != wire::version || pin != wire::pin || n < 2 || n > wire::max_vertices ||
      m < 1 || m > n * (n - 1) || iterations < 1 || iterations > wire::max_iterations ||
      !std::isfinite(tolerance) || tolerance <= 0 || tolerance > wire::max_tolerance) return 2;
  std::vector<int> offsets(n + 1), columns(m);
  for (auto& k : offsets) if (!(in >> k) || k < 0 || k > m) return 2;
  if (offsets.front() || offsets.back() != m) return 2;
  for (int u = 0; u < n; ++u) {
    if (offsets[u] > offsets[u + 1]) return 2;
    int previous = -1;
    for (int k = offsets[u]; k < offsets[u + 1]; ++k) {
      int v;
      if (!(in >> v) || v <= previous || v >= n || v == u) return 2;
      previous = columns[k] = v;
    }
  }
  if (in >> tail) return 2;
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  std::vector<double> hubs(n), authorities(n);
  const double elapsed = hits<int, int, double>(n, m, offsets.data(), columns.data(),
      iterations, tolerance, 1, hubs.data(), authorities.data(), gunrock::util::HOST);
  if (cudaDeviceSynchronize() != cudaSuccess || !std::isfinite(elapsed) || elapsed < 0) return 3;
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << std::setprecision(17) << wire::version << ' ' << wire::pin << ' ' << n << '\n';
  for (int v = 0; v < n; ++v) out << hubs[v] << ' ' << authorities[v] << '\n';
  out.close();
  return out ? 0 : 4;
} catch (...) {
  return 5;
}
