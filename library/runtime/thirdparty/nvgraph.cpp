#include <fstream>
#include <limits>
#include <locale>
#include <queue>

#include "isolated_gpu.hpp"
#include "nvgraph.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_nvgraph;
bool nvgraph_compiled() noexcept { return true; }

namespace {
using detail::isolated::TempDirectory;
std::ifstream solve(TempDirectory& temp, std::ofstream& out, int device, Work& work,
                    const std::string& op, std::size_t n, std::size_t arg) {
  out.close();
  if (!out) throw Failure("backend_failure", "Cannot write nvGRAPH request");
  invoke_gpu_worker("nvgraph", nvgraph_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, action;
  std::size_t vertices, parameter;
  if (!(in >> pin >> action >> vertices >> parameter) || pin != wire::pin ||
      action != op || vertices != n || parameter != arg)
    throw Failure("backend_failure", "Invalid nvGRAPH response header");
  return in;
}
void finish(std::ifstream& in) {
  std::string extra;
  if (in >> extra || !in.eof()) throw Failure("backend_failure", "Invalid nvGRAPH response length");
}
}  // namespace

void nvgraph_widest(const CapacityRows& adj, VertexIndex source, int device, Work& work,
                    std::vector<std::optional<double>>& capacity,
                    std::vector<std::optional<VertexIndex>>& parent) {
  const auto n = adj.size();
  if (!n || n > wire::max_vertices)
    throw Failure("unsupported_input", "nvGRAPH widest paths requires 1..4096 vertices");
  // nvGRAPH expects CSC. Max-min is invariant under increasing relabelings.
  // Positive integer ranks separate zero from the unreachable sentinel and
  // preserve adjacent binary64 capacities through the solver's stopping test.
  std::map<std::pair<VertexIndex, VertexIndex>, double> arcs;
  for (VertexIndex u = 0; u < n; ++u) {
    for (const auto& [v, weight] : adj[u]) {
      work.tick();
      auto& value = arcs[{v, u}];
      value = std::max(value, weight);
      if (arcs.size() > wire::max_edges)
        throw Failure("unsupported_input", "nvGRAPH supports up to 131072 normalized arcs");
    }
  }
  if (arcs.empty()) throw Failure("unsupported_input", "nvGRAPH requires a non-loop arc");
  std::vector<double> levels;
  for (const auto& entry : arcs) levels.push_back(entry.second);
  std::sort(levels.begin(), levels.end());
  levels.erase(std::unique(levels.begin(), levels.end()), levels.end());
  TempDirectory temp;
  std::ofstream out(temp.path / "request");
  out.imbue(std::locale::classic());
  out << wire::pin << " widest " << n << ' ' << arcs.size() << ' ' << source << '\n';
  for (const auto& [arc, weight] : arcs) {
    const auto rank = std::lower_bound(levels.begin(), levels.end(), weight) - levels.begin() + 1;
    out << arc.first << ' ' << arc.second << ' ' << rank << '\n';
  }
  auto in = solve(temp, out, device, work, "widest", n, source);
  for (VertexIndex v = 0; v < n; ++v) {
    long long rank;
    if (!(in >> rank) || (v == source ? rank != -1 : rank < 0 || rank > static_cast<long long>(levels.size())))
      throw Failure("backend_failure", "Invalid nvGRAPH capacity");
    if (rank == -1) capacity[v] = std::numeric_limits<double>::infinity();
    else if (rank > 0) capacity[v] = levels[rank - 1];
  }
  finish(in);
  // Every reported value needs a tight path from the source. No arc from a
  // reachable vertex may improve its target. Together these certify optimality.
  std::queue<VertexIndex> queue;
  queue.push(source);
  while (!queue.empty()) {
    const auto u = queue.front();
    queue.pop();
    for (const auto& [v, weight] : adj[u]) {
      work.tick();
      const auto value = std::min(*capacity[u], weight);
      if (!capacity[v] || *capacity[v] < value)
        throw Failure("backend_failure", "nvGRAPH bottleneck bound violated");
      if (v != source && !parent[v] && *capacity[v] == value) {
        parent[v] = u;
        queue.push(v);
      }
    }
  }
  for (VertexIndex v = 0; v < n; ++v)
    if (v != source && capacity[v] && !parent[v])
      throw Failure("backend_failure", "nvGRAPH capacity lacks a tight path");
}

ContractedWeights nvgraph_contract(const std::vector<family_util::Edge>& edges,
                                   const std::vector<std::int64_t>& assignment,
                                   bool drop, int device, Work& work) {
  const auto n = assignment.size();
  if (n < 2 || n > wire::max_contraction_vertices)
    throw Failure("unsupported_input", "nvGRAPH contraction requires 2..1024 vertices");
  auto labels = assignment;
  std::sort(labels.begin(), labels.end());
  labels.erase(std::unique(labels.begin(), labels.end()), labels.end());
  std::vector<std::size_t> cluster;
  for (auto id : assignment)
    cluster.push_back(std::lower_bound(labels.begin(), labels.end(), id) - labels.begin());
  // Use one orientation per undirected edge. All coarse pairs are then in the
  // upper triangle, including edges internal to a cluster on the diagonal.
  std::map<std::pair<VertexIndex, VertexIndex>, Exact> fine;
  for (const auto& edge : edges) {
    work.tick();
    auto u = edge.u, v = edge.v;
    if (cluster[u] > cluster[v] || (cluster[u] == cluster[v] && u > v)) std::swap(u, v);
    fine[{u, v}] += edge.weight;
    if (fine.size() > wire::max_contraction_edges)
      throw Failure("unsupported_input", "nvGRAPH supports up to 32768 normalized edges");
  }
  if (fine.empty()) throw Failure("unsupported_input", "nvGRAPH contraction needs an edge");
  // Express the binary64 weights in common units. The extra count digit
  // keeps true zero-weight edges present through sparse matrix products.
  Integer scale = 1, divisor = 0;
  for (const auto& edge : fine) scale = std::max(scale, denominator(edge.second));
  for (const auto& [pair, value] : fine) {
    const auto denom = denominator(value);
    if (scale % denom != 0)
      throw Failure("unsupported_input", "nvGRAPH needs a common binary scale");
    const Integer units = numerator(value) * (scale / denom);
    divisor = gcd(divisor, units);
  }
  if (!divisor) divisor = 1;
  const long long stride = static_cast<long long>(fine.size()) + 1;
  Integer total = 0;
  TempDirectory temp;
  std::ofstream out(temp.path / "request");
  out.imbue(std::locale::classic());
  out << wire::pin << " contract " << n << ' ' << fine.size() << ' ' << labels.size() << '\n';
  for (const auto c : cluster) out << c << ' ';
  out << '\n';
  for (const auto& [pair, value] : fine) {
    work.tick();
    const Integer units = numerator(value) * (scale / denominator(value)) / divisor;
    const Integer encoded = units * stride + 1;
    total += encoded;
    if (encoded <= 0 || total > wire::max_integer)
      throw Failure("unsupported_input", "nvGRAPH contraction exceeds the 52-bit exact sum bound");
    out << pair.first << ' ' << pair.second << ' ' << encoded << '\n';
  }
  auto in = solve(temp, out, device, work, "contract", n, labels.size());
  std::size_t size;
  if (!(in >> size) || !size || size > fine.size())
    throw Failure("backend_failure", "Invalid nvGRAPH quotient size");
  ContractedWeights result;
  long long observed = 0;
  for (std::size_t i = 0; i < size; ++i) {
    work.tick();
    std::size_t a, b;
    long long value;
    if (!(in >> a >> b >> value) || a > b || b >= labels.size() ||
        value <= 0 || value > wire::max_integer - observed || value % stride == 0)
      throw Failure("backend_failure", "Invalid nvGRAPH quotient edge");
    observed += value;
    // Some Boost releases retain a noncanonical 0/scale after division
    // by a cpp_int. Ensure an exact zero also compares equal to Exact(0).
    const Exact weight = value < stride ? Exact(0) : Exact(divisor) * (value / stride) / scale;
    if (!result.emplace(std::make_pair(labels[a], labels[b]), weight).second)
      throw Failure("backend_failure", "Duplicate nvGRAPH quotient edge");
  }
  finish(in);
  if (observed != total) throw Failure("backend_failure", "nvGRAPH lost edge mass");
  if (drop)
    for (auto label : labels) result.erase({label, label});
  return result;
}
}  // namespace graphmine::runtime
