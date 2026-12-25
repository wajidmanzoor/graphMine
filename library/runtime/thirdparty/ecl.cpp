#include <algorithm>
#include <fstream>
#include <locale>
#include "ecl.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_ecl;
bool ecl_cc_compiled() noexcept { return GRAPHMINE_ECL_CC_ENABLED; }
bool ecl_mis_compiled() noexcept { return GRAPHMINE_ECL_MIS_ENABLED; }

namespace {
VertexIndex target(VertexIndex v) { return v; }
VertexIndex target(const Arc& arc) { return arc.target; }

template<class Rows>
std::vector<double> ecl_run(const Rows& rows, bool cc, int device, Work& work) {
  using namespace detail::isolated;
  const auto compiled = cc ? ecl_cc_compiled : ecl_mis_compiled;
  if (!compiled()) throw Failure("backend_unavailable", "Selected ECL worker was not built");
  const auto n = rows.size();
  const auto pin = cc ? wire::cc_pin : wire::mis_pin;
  std::size_t m = 0;
  for (const auto& row : rows) m += row.size();
  if (!n || n > (cc ? wire::max_cc_vertices : wire::max_mis_vertices) || m > wire::max_arcs)
    throw Failure("unsupported_input", "Normalized graph exceeds ECL worker limits");
  work.tick(n + m);
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << pin << ' ' << n << ' ' << m << '\n';
    std::vector<VertexIndex> sorted;
    for (const auto& row : rows) {
      sorted.clear();
      for (const auto& edge : row) sorted.push_back(target(edge));
      std::sort(sorted.begin(), sorted.end());
      out << sorted.size();
      for (auto v : sorted) out << ' ' << v;
      out << '\n';
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize ECL input");
  }
  invoke_gpu_worker(cc ? "ecl-cc" : "ecl-mis", compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int format;
  std::size_t count;
  std::string digest, extra;
  if (!(in >> format >> digest >> count) || format != wire::version || digest != pin || count != n)
    throw Failure("backend_failure", "Unexpected ECL worker response");
  std::vector<double> labels(n);
  for (auto& label : labels) {
    std::size_t value;
    if (!(in >> value) || (cc ? value >= n : value > 1))
      throw Failure("backend_failure", "Invalid ECL vertex label");
    label = static_cast<double>(value);
  }
  if (in >> extra) throw Failure("backend_failure", "Trailing ECL data");
  return labels;
}
}  // namespace

std::vector<double> ecl_cc(const WeightedGraph& graph, int device, Work& work) {
  return ecl_run(graph.rows, true, device, work);
}

std::vector<VertexIndex> ecl_mis(const MiningGraph& graph, int device, Work& work) {
  const auto flags = ecl_run(graph, false, device, work);
  std::vector<VertexIndex> members;
  for (VertexIndex v = 0; v < flags.size(); ++v)
    if (flags[v] == 1) members.push_back(v);
  return members;
}
}  // namespace graphmine::runtime
