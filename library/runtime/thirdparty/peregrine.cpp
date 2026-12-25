#include "peregrine.hpp"
#include "extension_worker.hpp"
#include <algorithm>
#include <fstream>
#include <numeric>
#include <set>

namespace graphmine::runtime {
namespace {
namespace pg = graphmine_peregrine;
using Vertices = std::vector<VertexIndex>;
using Edges = std::vector<std::pair<VertexIndex, VertexIndex>>;

bool edge(const MiningGraph& g, VertexIndex u, VertexIndex v) {
  return std::find(g[u].begin(), g[u].end(), v) != g[u].end();
}

// Peregrine emits a representative per image-edge class. For all_embeddings,
// permute the *query* roles by every symmetry. At most 5! permutations.
// This never searches for additional images in the data graph.
std::vector<Vertices> symmetries(const MiningGraph& query, bool embeddings, Work& work) {
  Vertices order(query.size());
  std::iota(order.begin(), order.end(), 0);
  if (!embeddings) return {order};
  std::vector<Vertices> result;
  do {
    work.tick();
    bool valid = true;
    for (VertexIndex u = 0; u < query.size() && valid; ++u)
      for (auto v : query[u])
        if (!edge(query, order[u], order[v])) { valid = false; break; }
    if (valid) result.push_back(order);
  } while (std::next_permutation(order.begin(), order.end()));
  return result;
}

void write_edges(std::ofstream& out, const MiningGraph& graph, const Vertices& ids) {
  Edges edges;
  for (VertexIndex u = 0; u < graph.size(); ++u)
    for (auto v : graph[u])
      if (u < v) edges.emplace_back(ids[u], ids[v]);
  std::sort(edges.begin(), edges.end());
  out << edges.size() << '\n';
  for (auto [u, v] : edges) out << u << ' ' << v << '\n';
}
}  // namespace

bool peregrine_compiled() noexcept { return true; }
PeregrineOccurrences peregrine(const MiningGraph& graph, const MiningGraph& query, bool induced,
                                bool embeddings, std::uint64_t list_limit, Work& work) {
  if (query.size() < pg::min_pattern || query.size() > pg::max_pattern)
    throw Failure("unsupported_input", "Peregrine requires connected motifs on 2..5 vertices");
  work.tick(graph.size());
  // Upstream DataGraph::from_smallgraph reads the first element of each
  // adjacency vector. An isolated vertex cannot occur in a connected motif
  // of size at least two. Compact only the nonempty rows and restore IDs.
  Vertices dense(graph.size()), active;
  for (VertexIndex u = 0; u < graph.size(); ++u)
    if (!graph[u].empty()) {
      if (active.size() >= pg::max_active)
        throw Failure("unsupported_input", "Peregrine supports at most 48 non-isolated vertices");
      active.push_back(u);
      dense[u] = active.size();
    }
  Vertices roles(query.size());
  std::iota(roles.begin(), roles.end(), 1);
  const auto group = symmetries(query, embeddings, work);
  const auto bounded = std::min(list_limit, pg::max_list);
  const auto request_count = (bounded + group.size() - 1) / group.size();
  detail::isolated::TempDirectory temp;
  const auto src = temp.path / "request", dst = temp.path / "response";
  {
    std::ofstream out(src);
    out << pg::pin << ' ' << active.size() << ' ' << query.size() << ' ' << induced << ' ' << request_count << '\n';
    write_edges(out, graph, dense);
    write_edges(out, query, roles);
    if (!out.flush()) throw Failure("backend_failure", "Cannot write Peregrine request");
  }
  extension_worker::invoke("peregrine", reinterpret_cast<const void*>(&peregrine_compiled), src, dst, temp, work);
  std::ifstream in(dst);
  std::uint64_t total, stored, bound = 1;
  for (std::size_t i = 0; i < query.size(); ++i)
    bound *= i < active.size() ? active.size() - i : 0;
  std::string pin, tail;
  if (!(in >> pin >> total >> stored) || pin != pg::pin || stored != std::min(total, request_count) ||
      total > bound / group.size())
    throw Failure("backend_failure", "Invalid Peregrine count response");
  PeregrineOccurrences result{total * group.size(), {}};
  const auto returned = std::min(list_limit, result.count);
  if (returned > pg::max_list)
    throw Failure("resource_limit", "Peregrine can list 65536 mappings per motif. Use result_limit_per_motif");
  std::set<Edges> seen;
  for (std::uint64_t i = 0; i < stored; ++i) {
    work.tick(query.size());
    Vertices mapping;
    Edges image;
    for (VertexIndex u = 0; u < query.size(); ++u) {
      std::size_t id;
      if (!(in >> id) || !id || id > active.size()) throw Failure("backend_failure", "Invalid Peregrine vertex");
      const auto v = active[id - 1];
      for (VertexIndex j = 0; j < u; ++j) {
        const bool required = edge(query, j, u);
        if (mapping[j] == v || ((required || induced) && required != edge(graph, mapping[j], v)))
          throw Failure("correctness_mismatch", "Invalid Peregrine motif mapping");
        if (required) image.emplace_back(std::min(mapping[j], v), std::max(mapping[j], v));
      }
      mapping.push_back(v);
    }
    std::sort(image.begin(), image.end());
    if (!seen.insert(std::move(image)).second)
      throw Failure("correctness_mismatch", "Repeated Peregrine occurrence");
    for (const auto& perm : group) {
      if (result.matches.size() >= returned) break;
      auto& row = result.matches.emplace_back();
      for (auto j : perm) row.push_back(mapping[j]);
    }
  }
  if (in >> tail || result.matches.size() != returned)
    throw Failure("backend_failure", "Malformed Peregrine result");
  return result;
}
}  // namespace graphmine::runtime
