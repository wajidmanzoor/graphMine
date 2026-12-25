#include "gunrock_hits.hpp"
#include "exact_number.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>

namespace graphmine::runtime {
bool gunrock_hits_compiled() noexcept { return true; }

HitsScores gunrock_hits(const WeightedGraph& graph, float threshold, std::uint64_t iterations,
                        int device, Work& work) {
  namespace wire = graphmine_gunrock_hits;
  const auto n = graph.rows.size();
  if (n < 2 || n > wire::max_vertices || !iterations || iterations > wire::max_iterations)
    throw Failure("unsupported_input", "Gunrock HITS requires 2..64 vertices and 1..10000 iterations");
  std::vector<std::size_t> offsets{0};
  std::vector<VertexIndex> columns;
  for (const auto& row : graph.rows) {
    for (const auto& arc : row) columns.push_back(arc.target);
    std::sort(columns.begin() + offsets.back(), columns.end());
    offsets.push_back(columns.size());
  }
  if (columns.empty())
    throw Failure("unsupported_input", "Gunrock HITS requires at least one non-loop edge");
  work.tick_product({iterations, n + columns.size()});
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << columns.size() << ' '
        << iterations << ' ' << std::setprecision(9) << threshold << '\n';
    for (auto pos : offsets) out << pos << ' ';
    for (auto v : columns) out << v << ' ';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write Gunrock HITS request");
  }
  invoke_gpu_worker("gunrock-hits", gunrock_hits_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, tail;
  int version;
  std::size_t count;
  if (!(in >> version >> pin >> count) || version != wire::version || pin != wire::pin || count != n)
    throw Failure("backend_failure", "Invalid Gunrock HITS reply");
  HitsScores scores;
  scores.hubs.resize(n);
  scores.authorities.resize(n);
  for (std::size_t i = 0; i < n; ++i)
    if (!(in >> scores.hubs[i] >> scores.authorities[i]))
      throw Failure("correctness_mismatch", "Invalid Gunrock HITS scores");
  if (in >> tail) throw Failure("backend_failure", "Unexpected Gunrock HITS reply data");
  return scores;
}

// A small residual alone also admits a subdominant component. Bound the largest
// singular value without solving for a second pair of vectors. The returned
// Rayleigh quotient s is a lower bound by Cauchy-Schwarz. Prove the upper
// bound s*(1+tol) by checking that the shifted Gram matrix is positive definite.
double gunrock_check_dominance(const WeightedGraph& graph, const HitsScores& scores,
                               double tolerance, Work& work) {
  const auto n = graph.rows.size();
  std::vector<std::vector<VertexIndex>> sources(n);
  Exact product = 0, hh = 0, aa = 0;
  for (VertexIndex u = 0; u < n; ++u) {
    const Exact h(scores.hubs[u]), a(scores.authorities[u]);
    hh += h * h;
    aa += a * a;
    for (const auto& e : graph.rows[u]) {
      product += h * Exact(scores.authorities[e.target]);
      sources[e.target].push_back(u);
    }
    work.tick(n);
  }
  if (product <= 0 || hh <= 0 || aa <= 0)
    throw Failure("convergence_failure", "Degenerate Gunrock HITS singular pair");
  const Exact squared = product * product / (hh * aa);
  const Exact factor = 1 + Exact(tolerance);
  // Round the shift down, never up. The 10^-15 grid is finer than the
  // smallest permitted relative tolerance on a nonempty unit graph.
  const Integer scale = 1000000000000000LL;
  const Exact scaled = squared * factor * factor * scale;
  const Integer shift = numerator(scaled) / denominator(scaled);
  std::vector<std::vector<Integer>> gram(n, std::vector<Integer>(n));
  for (std::size_t i = 0; i < n; ++i) gram[i][i] = shift;
  for (const auto& column : sources) {
    work.tick_product({column.size(), column.size()});
    for (auto i : column)
      for (auto j : column)
        if (j <= i) gram[i][j] -= scale;
  }
  // Fraction-free elimination gives the leading principal minors in order.
  // Sylvester's criterion requires every minor to be strictly positive.
  Integer previous = 1;
  for (std::size_t k = 0; k < n; ++k) {
    const auto& pivot = gram[k][k];
    if (pivot <= 0)
      throw Failure("convergence_failure", "Gunrock HITS failed the dominant singular-value check");
    for (std::size_t i = k + 1; i < n; ++i) {
      work.tick(i - k);
      for (std::size_t j = k + 1; j <= i; ++j) {
        Integer value = pivot * gram[i][j] - gram[i][k] * gram[j][k];
        gram[i][j] = value / previous;
      }
    }
    previous = pivot;
  }
  return std::sqrt(squared.convert_to<double>());
}
}  // namespace graphmine::runtime
