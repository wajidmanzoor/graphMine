#include "bipartite_input.hpp"
#include "family_util.hpp"

namespace graphmine::runtime {
json::object gbbs_set_cover(const Graph& graph, const json::object& args, const std::string&, int,
                            Work& work) {
  using namespace family_util;
  fields(args, {});
  if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 4096)
    throw Failure("unsupported_input", "GBBS set cover requires 2..4096 undirected vertices");
  auto input = bipartite_input(graph, args, BipartiteTopology::set_cover, work);
  const auto n = input.left.size();
  Vertices sets, elements;
  std::vector<std::size_t> element_index(n);
  std::size_t max_size = 0, count = 0;
  for (VertexIndex v = 0; v < n; ++v) {
    if (input.left[v]) {
      sets.push_back(v);
      max_size = std::max(max_size, input.adjacency[v].size());
      count += input.adjacency[v].size();
    } else {
      require(!input.adjacency[v].empty(), "No set covers an isolated element");
      element_index[v] = elements.size();
      elements.push_back(v);
    }
  }
  require(!elements.empty() && max_size, "Set cover needs a nonempty universe with memberships");
  // Every element gets two identical incidence columns. This leaves all
  // feasible covers and costs unchanged and keeps positive degrees >= 2.
  // The upstream threshold uses unsigned cur_bkt - 1 at degree one.
  const auto total = sets.size() + 2 * elements.size();
  if (total > 4096 || count > 65536)
    throw Failure("unsupported_input", "GBBS set cover needs sets + 2 * elements <= 4096 and at most 65536 memberships");
  json::array pairs;
  for (std::size_t i = 0; i < sets.size(); ++i)
    for (auto v : input.adjacency[sets[i]]) {
      const auto column = sets.size() + 2 * element_index[v];
      pairs.push_back(json::array{i, column});
      pairs.push_back(json::array{i, column + 1});
      work.tick(2);
    }
  const auto reply = gbbs_call(total, pairs, true, false, "set-cover", {{"sets", sets.size()}}, work);
  std::vector<bool> seen(n), covered(n);
  Vertices chosen;
  for (const auto& raw : reply.at("vertices").as_array()) {
    const auto i = uint(raw, "GBBS set index");
    if (i >= sets.size() || seen[sets[i]])
      throw Failure("backend_failure", "GBBS returned a duplicate or unknown set");
    const auto u = sets[i];
    seen[u] = true;
    chosen.push_back(u);
    for (auto v : input.adjacency[u]) {
      covered[v] = true;
      work.tick();
    }
  }
  for (auto v : elements)
    if (!covered[v]) throw Failure("backend_failure", "GBBS omitted a required element");
  std::sort(chosen.begin(), chosen.end());
  work.output(chosen.size());
  const auto selected = ids(graph, chosen);
  // A set covers at most max_size distinct original elements.
  const auto lower = (elements.size() + max_size - 1) / max_size;
  json::object data{{"selected_sets", selected}, {"cover_size", chosen.size()},
                    {"covered_count", elements.size()}, {"optimal", chosen.size() == lower}};
  exact_field(data, "approximation_bound", Exact(chosen.size()) / lower);
  auto result = output({}, data, {{"vertices", result_port("vertex_set", selected)}}, true, "approximate");
  result["diagnostics"] = json::object{{"solver", "gbbs::SetCover"}, {"lower_bound", lower},
                                       {"bound_kind", "multiplicative_upper_bound"}};
  return result;
}
}  // namespace graphmine::runtime
