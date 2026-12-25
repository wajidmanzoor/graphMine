#include "curipples.hpp"
#include "isolated_gpu.hpp"
#include <fstream>
#include <iomanip>
#include <limits>

namespace graphmine::runtime {
bool curipples_compiled() noexcept { return true; }

json::object curipples_call(std::size_t n, const json::array& edges, const json::object& args,
                            int device, Work& work) {
  const auto k = uint(args.at("k"), "k"), samples = uint(args.at("sample_count"), "sample_count");
  const bool lt = args.at("linear_threshold").as_bool();
  if (n < 2 || n > (lt ? 8 : 256) || !k || k >= n || k > 16 || !samples || samples > 4096)
    throw Failure("unsupported_input", "cuRipples supports 2..256 IC or 2..8 LT vertices, k<=16 and k<n");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << n << ' ' << edges.size() << ' ' << k << ' ' << uint(args.at("random_seed"), "seed")
        << ' ' << samples << ' ' << lt << '\n' << std::setprecision(std::numeric_limits<float>::max_digits10);
    for (const auto& item : edges) {
      const auto& row = item.as_array();
      out << uint(row[0], "source") << ' ' << uint(row[1], "target") << ' '
          << static_cast<float>(number(row[2], "probability")) << '\n';
    }
    if (!out.flush()) throw Failure("backend_failure", "Could not write cuRipples request");
  }
  invoke_gpu_worker("curipples", curipples_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin;
  std::uint64_t count, bytes, sum;
  if (!(in >> pin >> count >> bytes >> sum) || pin != ripples_source_commit || !count ||
      !bytes || sum < k * samples || sum > n * samples)
    throw Failure("backend_failure", "Invalid cuRipples sample record");
  json::array seeds;
  for (std::size_t i = 0; i < k; ++i) {
    std::size_t v;
    if (!(in >> v) || v >= n) throw Failure("backend_failure", "Invalid cuRipples seed");
    seeds.push_back(v);
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing cuRipples response");
  return {{"seeds", seeds}, {"expected_spread", static_cast<double>(sum) / samples},
          {"rr_set_count", count}, {"rr_bytes", bytes}, {"holdout_sum", sum}};
}
}  // namespace graphmine::runtime
