#include "gim.hpp"
#include "isolated_gpu.hpp"
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>

namespace graphmine::runtime {
bool gim_compiled() noexcept { return true; }

GimSelection gim_influence(const InfluenceInput& input, std::size_t k, bool ic,
                           unsigned seed, int device, Work& work) {
  const auto n = input.incoming.size();
  if (n < 2 || n > graphmine_gim::max_vertices || k == 0 || k >= n ||
      k > graphmine_gim::max_seeds || (ic && k != 1) || input.weights.empty())
    throw Failure("unsupported_input", "gIM needs 2..32 vertices, an arc and k<n with k<=8 for LT or k=1 for IC");
  std::size_t states = 1;
  for (const auto& row : input.incoming) {
    if (ic) {
      for (const auto& [v, p] : row)
        if (p < 1 && states <= graphmine_gim::max_states) states *= 2;
    } else {
      Exact mass = 0;
      for (const auto& [v, p] : row) mass += p;
      states *= row.size() + (mass < 1);
    }
    if (states > graphmine_gim::max_states)
      throw Failure("unsupported_input", "gIM spread evaluation requires at most 4096 live-edge states");
  }
  // The original reader infers n from the highest endpoint. Carry every
  // isolate through a reversible swap of one endpoint with the last index.
  const auto incident = input.weights.begin()->first.first;
  const auto remap = [=](std::size_t v) { return v == incident ? n - 1 : v == n - 1 ? incident : v; };
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << n << ' ' << k << ' ' << ic << ' ' << seed << ' ' << input.weights.size() << '\n'
        << std::setprecision(std::numeric_limits<float>::max_digits10);
    bool positive = false;
    for (const auto& [ends, p] : input.weights) {
      work.tick();
      const auto value = p.convert_to<float>();
      if (Exact(static_cast<double>(value)) != p)
        throw Failure("unsupported_input", "gIM requires exact float32 probabilities after parallel composition");
      positive |= value > 0;
      out << remap(ends.first) << ' ' << remap(ends.second) << ' ' << value << '\n';
    }
    if (ic && !positive)
      throw Failure("unsupported_input", "gIM independent cascade requires a positive arc");
    if (!out.flush()) throw Failure("backend_failure", "Could not write gIM request");
  }
  invoke_gpu_worker("gim", gim_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin;
  GimSelection result;
  if (!(in >> pin >> result.samples >> result.score) || pin != graphmine_gim::pin ||
      !result.samples || result.samples > 1200000 || !std::isfinite(result.score) ||
      result.score < 0 || result.score > n)
    throw Failure("backend_failure", "Invalid gIM sample record");
  std::set<std::size_t> seen;
  for (std::size_t i = 0; i < k; ++i) {
    std::size_t v;
    if (!(in >> v) || v >= n || !seen.insert(v).second)
      throw Failure("correctness_mismatch", "Invalid or repeated gIM seed");
    result.seeds.push_back(remap(v));
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing gIM response");
  return result;
}
}  // namespace graphmine::runtime
