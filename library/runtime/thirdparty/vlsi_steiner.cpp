#include "vlsi_steiner.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <fstream>
#include <locale>
#include <map>
#include <set>

namespace graphmine::runtime {
bool vlsi_steiner_compiled() noexcept { return true; }

namespace {
using namespace family_util;

[[noreturn]] void invalid() {
  throw Failure("backend_failure", "VLSI Steiner returned an invalid tree, cost or demand certificate");
}

std::vector<Vertices> demands_for(const std::vector<Vertices>& groups, const Vertices& required,
                                  std::size_t n, Work& work) {
  std::set<VertexIndex> fixed(required.begin(), required.end()), used = fixed;
  std::vector<Vertices> demands;
  for (auto vertex : fixed) demands.push_back({vertex});
  for (const auto& group : groups) {
    work.tick(group.size());
    if (std::any_of(group.begin(), group.end(), [&](auto v) { return fixed.count(v); })) continue;
    for (auto v : group)
      if (!used.insert(v).second)
        throw Failure("unsupported_input", "VLSI Steiner requires disjoint unsatisfied groups");
    demands.push_back(group);
  }
  if (demands.size() < 2 || demands.size() > GM_VLSI_GROUPS || demands.size() >= n)
    throw Failure("unsupported_input", "VLSI Steiner needs 2..16 demands, fewer than the vertex count");
  return demands;
}

using Adjacency = std::vector<std::vector<std::pair<VertexIndex, int>>>;
using Originals = std::map<std::pair<VertexIndex, VertexIndex>, const Edge*>;

void require_connected(const Adjacency& graph, Work& work) {
  Vertices order{0};
  std::vector<bool> seen(graph.size());
  seen.front() = true;
  for (std::size_t i = 0; i < order.size(); ++i) {
    for (auto [v, weight] : graph[order[i]]) {
      work.tick();
      if (!seen[v]) {
        seen[v] = true;
        order.push_back(v);
      }
    }
  }
  if (order.size() != graph.size())
    throw Failure("unsupported_input", "VLSI Steiner needs connected input");
}

// A tree spans the selected vertices at minimum cost iff no original edge
// is lighter than the heaviest tree edge on its endpoints' unique path.
void verify_prim(const Adjacency& original, const Adjacency& tree, const Vertices& selected, Work& work) {
  for (auto source : selected) {
    std::vector<int> heaviest(tree.size(), -1);
    heaviest[source] = 0;
    Vertices order{source};
    for (std::size_t j = 0; j < order.size(); ++j) {
      const auto u = order[j];
      for (auto [v, weight] : tree[u]) {
        work.tick();
        if (heaviest[v] >= 0) continue;
        heaviest[v] = std::max(heaviest[u], weight);
        order.push_back(v);
      }
    }
    if (order.size() != selected.size()) invalid();
    for (auto [v, weight] : original[source])
      if (heaviest[v] > weight) invalid();
  }
}
}  // namespace

json::object vlsi_steiner(const Graph& graph, const json::object& args,
                          const std::vector<Vertices>& groups, const Vertices& required,
                          const std::vector<Edge>& edges, int device, Work& work) {
  using namespace family_util;
  const auto n = graph.vertex_count();
  if (n < 3 || n > GM_VLSI_VERTICES || !args.contains("solution_quality") ||
      args.at("solution_quality") != "approximate")
    throw Failure("unsupported_input", "VLSI Steiner requires 3..64 vertices and explicit approximate quality");
  const auto demands = demands_for(groups, required, n, work);
  Originals original;
  Adjacency adjacent(n), tree(n);
  for (const auto& e : edges) {
    work.tick();
    if (denominator(e.weight) != 1 || e.weight < 1 || e.weight > GM_VLSI_WEIGHT)
      throw Failure("unsupported_input", "VLSI Steiner requires integral weights from 1 through 10000");
    const int w = e.weight.convert_to<int>();
    adjacent[e.u].emplace_back(e.v, w);
    adjacent[e.v].emplace_back(e.u, w);
    original.emplace(std::minmax(e.u, e.v), &e);
  }
  require_connected(adjacent, work);
  work.tick_product({n, n, n});
  work.tick_product({n, n, demands.size(), demands.size()});
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << n << ' ' << edges.size() << ' ' << demands.size() << '\n';
    for (const auto& e : edges)
      out << e.u << ' ' << e.v << ' ' << e.weight.convert_to<int>() << '\n';
    for (const auto& group : demands) {
      out << group.size();
      for (auto v : group) out << ' ' << v;
      out << '\n';
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write VLSI Steiner request");
  }
  invoke_gpu_worker("vlsi-steiner", vlsi_steiner_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, extra;
  std::size_t root, stars, count;
  long long cost;
  if (!(in >> pin >> root >> stars >> cost >> count) || pin != GM_VLSI_PIN ||
      root >= n || !stars || stars > demands.size() || count < 2 || count > n || cost <= 0 ||
      cost > static_cast<long long>((demands.size()+stars)*(n-1)*GM_VLSI_WEIGHT)) invalid();
  std::vector<std::size_t> chosen;
  long long total = 0;
  for (std::size_t i = 1; i < count; ++i) {
    VertexIndex u, v;
    int w;
    if (!(in >> u >> v >> w) || u >= n || v >= n || u == v) invalid();
    const auto found = original.find(std::minmax(u, v));
    if (found == original.end() || found->second->weight != w) invalid();
    tree[u].emplace_back(v, w);
    tree[v].emplace_back(u, w);
    chosen.push_back(found->second->original);
    total += w;
  }
  if (in >> extra || !in.eof() || total > cost || tree[root].empty()) invalid();
  Vertices selected;
  for (VertexIndex v = 0; v < n; ++v)
    if (!tree[v].empty()) selected.push_back(v);
  if (selected.size() != count) invalid();
  verify_prim(adjacent, tree, selected, work);
  for (auto v : required)
    if (tree[v].empty()) invalid();
  std::sort(chosen.begin(), chosen.end());
  json::array tree_edges, representatives;
  for (auto index : chosen) tree_edges.push_back(id_json(graph.canonical().edges[index].id));
  for (std::size_t i = 0; i < groups.size(); ++i) {
    VertexIndex representative = n;
    for (auto v : groups[i])
      if (!tree[v].empty()) representative = std::min(representative, v);
    if (representative >= n) invalid();
    representatives.push_back(json::object{{"group", i}, {"vertex", id_json(graph.external_id(representative))}});
  }
  work.output(selected.size() + chosen.size() + groups.size());
  const auto nodes = ids(graph, selected);
  json::object data{{"feasible", true}, {"optimal", false}, {"tree_weight_fraction", std::to_string(total)},
                    {"tree_edges", tree_edges}, {"selected_vertices", nodes},
                    {"group_representatives", representatives}};
  exact_field(data, "tree_weight", Exact(total));
  json::object resolved{{"groups", args.at("groups")}, {"solution_quality", "approximate"},
                        {"required_vertices", args.contains("required_vertices")
                            ? args.at("required_vertices") : json::value(nullptr)}};
  auto result = output(resolved, data, {{"vertices", result_port("vertex_set", nodes)},
                       {"edges", result_port("edge_set", tree_edges)}}, true, "approximate");
  result["diagnostics"] = json::object{{"solver", "VLSI CUDA Floyd-Warshall and single-rank two-star"},
      {"two_star_root", id_json(graph.external_id(root))}, {"partial_stars", stars},
      {"two_star_path_cost", cost}, {"demand_count", demands.size()}, {"optimality_claimed", false},
      {"tree_and_group_coverage_checked", true}, {"metric_closure_checked", true},
      {"induced_mst_checked", true}};
  return result;
}
}  // namespace graphmine::runtime
