#include "galois.hpp"
#include "isolated_gpu.hpp"
#include <algorithm>
#include <fstream>
#include <numeric>
#include <tuple>

namespace graphmine::runtime {
namespace {
namespace gl = graphmine_galois;
using Pair = std::pair<VertexIndex, VertexIndex>;
using Job = detail::isolated::TempDirectory;

template<class Rows>
std::ofstream request(const Rows& rows, const Job& job, Work& work, bool forest) {
  std::size_t arcs = 0;
  for (const auto& row : rows) arcs += row.size();
  // Upstream AppendOnlyList does not allocate the counter at zero capacity.
  if (rows.empty() || rows.size() > gl::vertices || arcs > gl::arcs || (forest && !arcs))
    throw Failure("unsupported_input", forest
        ? "Galois forest needs a non-loop edge, at most 4096 vertices and 65536 normalized arcs"
        : "Galois MIS needs 1..4096 vertices and at most 65536 normalized arcs");
  work.tick(arcs + rows.size());
  std::ofstream out(job.path / "request");
  out << gl::pin << ' ' << rows.size() << ' ' << arcs << '\n';
  return out;
}

std::ifstream run(std::ofstream& out, Job& job, const char* key, int device, Work& work, std::size_t n) {
  out.close();
  if (!out) throw Failure("backend_failure", "Could not write Galois request");
  invoke_gpu_worker(key, galois_compiled, device, job, work);
  std::ifstream in(job.path / "response");
  std::string pin;
  std::size_t size;
  if (!(in >> pin >> size) || pin != gl::pin || size != n)
    throw Failure("backend_failure", "Invalid Galois response header");
  return in;
}
}  // namespace

bool galois_compiled() noexcept { return true; }

std::vector<VertexIndex> galois_mis(const MiningGraph& graph, int device, Work& work) {
  Job job;
  auto out = request(graph, job, work, false);
  for (const auto& row : graph) {
    out << row.size();
    for (auto v : row) out << ' ' << v << " 1";
    out << '\n';
  }
  auto in = run(out, job, "galois-mis", device, work, graph.size());
  std::string flags, tail;
  if (!(in >> flags) || flags.size() != graph.size() || flags.find_first_not_of("01") != std::string::npos ||
      (in >> tail)) throw Failure("backend_failure", "Invalid Galois memberships");
  std::vector<VertexIndex> chosen;
  for (VertexIndex u = 0; u < graph.size(); ++u)
    if (flags[u] == '1') chosen.push_back(u);
  return chosen;
}

std::vector<Pair> galois_forest(const WeightedGraph& graph, bool maximum, int device, Work& work) {
  const auto& rows = graph.rows;
  Job job;
  auto out = request(rows, job, work, true);
  // The CUDA code expects positive integral keys. A total ordering of the
  // original finite weights with stable endpoint ties preserves every cut.
  using Key = std::tuple<double, VertexIndex, VertexIndex>;
  std::vector<Key> order;
  for (VertexIndex u = 0; u < rows.size(); ++u)
    for (const auto& arc : rows[u])
      if (u < arc.target) order.emplace_back(arc.weight, u, arc.target);
  auto before = [maximum](const Key& a, const Key& b) {
    if (std::get<0>(a) != std::get<0>(b))
      return maximum ? std::get<0>(a) > std::get<0>(b) : std::get<0>(a) < std::get<0>(b);
    return a < b;
  };
  std::sort(order.begin(), order.end(), before);
  std::vector<std::size_t> rank;
  for (VertexIndex u = 0; u < rows.size(); ++u) {
    out << rows[u].size();
    for (const auto& arc : rows[u]) {
      Key key{arc.weight, std::min(u, arc.target), std::max(u, arc.target)};
      const auto it = std::lower_bound(order.begin(), order.end(), key, before);
      if (it == order.end() || *it != key) throw Failure("backend_failure", "Asymmetric Galois input");
      rank.push_back(it - order.begin());
      out << ' ' << arc.target << ' ' << rank.back() + 1;
    }
    out << '\n';
  }
  auto in = run(out, job, "galois-mst", device, work, rows.size());
  std::size_t count;
  if (!(in >> count) || !count || count >= rows.size()) throw Failure("backend_failure", "Invalid forest size");
  std::vector<bool> selected(order.size());
  std::vector<Pair> edges;
  for (std::size_t j = 0; j < count; ++j) {
    std::size_t id;
    if (!(in >> id) || id >= rank.size() || selected[rank[id]])
      throw Failure("backend_failure", "Invalid or repeated Galois edge");
    const auto k = rank[id];
    selected[k] = true;
    edges.emplace_back(std::get<1>(order[k]), std::get<2>(order[k]));
  }
  std::string tail;
  if (in >> tail) throw Failure("backend_failure", "Unexpected trailing Galois result");
  // Certify optimality using just the selected edges. Each skipped edge must
  // close a cycle of strictly better ranks. Never replace the CUDA result.
  std::vector<VertexIndex> parents(rows.size());
  std::iota(parents.begin(), parents.end(), 0);
  auto root = [&](VertexIndex u) {
    while (parents[u] != u) {
      parents[u] = parents[parents[u]];
      u = parents[u];
    }
    return u;
  };
  for (std::size_t k = 0; k < order.size(); ++k) {
    work.tick();
    const auto u = root(std::get<1>(order[k])), v = root(std::get<2>(order[k]));
    if (selected[k] != (u != v))
      throw Failure("correctness_mismatch", "Galois forest failed the ranked cycle certificate");
    if (selected[k]) parents[u] = v;
  }
  return edges;
}
}  // namespace graphmine::runtime
