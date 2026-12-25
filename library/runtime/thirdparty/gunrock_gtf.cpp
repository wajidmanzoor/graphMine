#include "gunrock_gtf.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>

namespace graphmine::runtime {
bool gunrock_gtf_compiled() noexcept { return true; }

GunrockDenoising gunrock_gtf(const std::vector<double>& y, const std::vector<family_util::Edge>& edges,
                             bool trend, double lambda, double tolerance, std::uint64_t iterations,
                             int device, Work& work) {
  namespace wire = graphmine_gunrock_gtf;
  const auto n = y.size();
  if (n < 2 || n > wire::max_vertices || iterations < n || lambda <= 0)
    throw Failure("unsupported_input", "Gunrock GTF requires 2..64 vertices, positive strength and "
                  "max_iterations at least the vertex count");
  for (double value : y)
    if (!std::isfinite(value) || std::abs(value) > wire::max_signal)
      throw Failure("unsupported_input", "Gunrock GTF requires scalar signal magnitudes at most 64");
  struct Penalty { VertexIndex u, v; Exact capacity; };
  std::vector<Penalty> terms;
  for (const auto& edge : edges) {
    if (!edge.weight) continue;
    work.tick();
    // Use the same order-zero incidence convention as the native CPU solver.
    const double weight = edge.weight.convert_to<double>();
    const Exact capacity = Exact(lambda) * Exact(trend ? std::sqrt(weight) : weight);
    if (capacity < Exact(wire::min_capacity) || capacity > Exact(wire::max_capacity))
      throw Failure("unsupported_input", "Effective edge penalties must be in [0.0001,64]");
    terms.push_back({edge.u, edge.v, capacity});
  }
  if (terms.empty() || terms.size() > wire::max_edges)
    throw Failure("unsupported_input", "Gunrock GTF requires 1..256 positive edge penalties");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << std::setprecision(17) << wire::version << ' ' << wire::pin << ' ' << n << ' '
        << terms.size() << '\n';
    for (double value : y) out << value << '\n';
    for (const auto& t : terms) out << t.u << ' ' << t.v << ' ' << t.capacity.convert_to<double>() << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write Gunrock GTF input");
  }
  invoke_gpu_worker("gunrock-gtf", gunrock_gtf_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  GunrockDenoising result;
  std::string pin, tail;
  int version;
  std::size_t rows, columns;
  if (!(in >> version >> pin >> rows >> columns >> result.iterations) || version != wire::version ||
      pin != wire::pin || rows != n || columns != terms.size() || !result.iterations)
    throw Failure("backend_failure", "Invalid Gunrock GTF reply");
  if (result.iterations > iterations)
    throw Failure("numerical_failure", "Gunrock exceeded the outer iteration limit");
  // Evaluate the primal and a feasible dual in rational arithmetic on the
  // binary64 coefficients. Separated endpoints fix the sign. A tied pair
  // admits any flow in the box, including the clipped residual difference.
  // The witness never changes a fitted value.
  Exact primal = 0, dual = 0;
  std::vector<Exact> divergence(n);
  result.signal.resize(n);
  for (std::size_t v = 0; v < n; ++v) {
    auto& x = result.signal[v];
    if (!(in >> x) || !std::isfinite(x) || std::abs(x) > wire::max_signal + 1)
      throw Failure("numerical_failure", "Gunrock GTF returned an invalid fitted value");
    const Exact error = Exact(x) - Exact(y[v]);
    primal += error * error / 2;
  }
  for (const auto& t : terms) {
    work.tick();
    double forward, backward;
    if (!(in >> forward >> backward) || !std::isfinite(forward) || !std::isfinite(backward))
      throw Failure("backend_failure", "Invalid Gunrock GTF residuals");
    const Exact delta = Exact(result.signal[t.u]) - Exact(result.signal[t.v]);
    primal += t.capacity * abs(delta);
    Exact flow = (Exact(backward) - Exact(forward)) / 2;
    if (delta > 0) flow = t.capacity;
    else if (delta < 0) flow = -t.capacity;
    else if (flow > t.capacity) flow = t.capacity;
    else if (flow < -t.capacity) flow = -t.capacity;
    divergence[t.u] += flow;
    divergence[t.v] -= flow;
  }
  if (in >> tail) throw Failure("backend_failure", "Unexpected Gunrock GTF output");
  for (std::size_t v = 0; v < n; ++v)
    dual += Exact(y[v]) * divergence[v] - divergence[v] * divergence[v] / 2;
  const Exact gap = primal - dual;
  if (gap < 0 || gap > Exact(tolerance))
    throw Failure("numerical_failure", "Gunrock GTF did not meet the requested objective-gap tolerance");
  result.primal = primal.convert_to<double>();
  result.dual = dual.convert_to<double>();
  result.gap = gap.convert_to<double>();
  if (Exact(result.gap) < gap)
    result.gap = std::nextafter(result.gap, std::numeric_limits<double>::infinity());
  return result;
}
}  // namespace graphmine::runtime
