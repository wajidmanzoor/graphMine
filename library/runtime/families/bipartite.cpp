#include "thirdparty/mbe_gpu.hpp"
#include <array>

#include "family_util.hpp"
#include "bipartite_input.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
const ViewProfile biclique_profile{"maximal-bicliques:cpp:sides", {"maximal-bicliques"},
  R"({"kind":"bipartite","bipartite_sides":"parameters","parameters":{"left_partition":[],"right_partition":[]},
       "self_loops":"drop","parallel_edges":"collapse:first","weights":"none"})",true};
const ViewProfile butterfly_profile{"butterfly-counting:cpp:sides", {"butterfly-counting"},
  R"({"kind":"bipartite","bipartite_sides":"attribute:side","self_loops":"keep","parallel_edges":"collapse:first","weights":"none"})"};
const ViewProfile set_cover_profile{"set-cover:gbbs:sides", {"set-cover"},
  R"({"kind":"bipartite","bipartite_sides":"attribute:side","self_loops":"drop","parallel_edges":"collapse:first","weights":"none"})"};
const ViewProfile count_profile{"maximal-biclique-counting:cpp:sides", {"maximal-biclique-counting"},
  R"({"kind":"bipartite","bipartite_sides":"attribute:side","self_loops":"drop","parallel_edges":"collapse:first","weights":"none"})"};
std::vector<bool> partition(const Graph& graph, const json::object& args, bool explicit_sides) {
  require(!graph.directed(), "Bipartite problems require undirected input");
  std::vector<bool> left(graph.vertex_count(), false), seen(graph.vertex_count(), false);
  if (explicit_sides) {
    for (const auto key : {"left_partition", "right_partition"}) {
      for (const auto v : vertices(graph, args.at(key), key)) {
        require(!seen[v], "Partitions overlap");
        seen[v] = true;
        left[v] = std::string_view(key) == "left_partition";
      }
    }
    require(std::all_of(seen.begin(), seen.end(), [](bool v) { return v; }),
            "Partitions must cover every vertex, including isolates");
  } else
    for (VertexIndex v = 0; v < graph.vertex_count(); ++v) {
      const auto& attrs = graph.canonical().vertices[v].attributes;
      const auto it = attrs.find("side");
      require(it != attrs.end() && std::holds_alternative<std::string>(it->second.value()),
              "Every vertex requires attributes.side=left|right");
      const auto& side = std::get<std::string>(it->second.value());
      require(side == "left" || side == "right", "Invalid bipartite side");
      left[v] = side == "left";
    }
  return left;
}
}  // namespace
json::object resolve_biclique_parameters(const Graph& graph, const json::object& args) {
  if (args.contains("left_partition") || args.contains("right_partition")) {
    require(args.contains("left_partition") && args.contains("right_partition"),
            "Supply both left_partition and right_partition, or omit both to use attributes.side");
    return args;
  }
  const auto sides = partition(graph, args, false);
  json::array left, right;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v)
    (sides[v] ? left : right).push_back(id_json(graph.external_id(v)));
  auto resolved = args;
  resolved["left_partition"] = std::move(left);
  resolved["right_partition"] = std::move(right);
  return resolved;
}
BipartiteInput bipartite_input(const Graph& graph, const json::object& args, BipartiteTopology kind, Work& work) {
  const bool butterfly=kind==BipartiteTopology::butterflies;
  const bool cover=kind==BipartiteTopology::set_cover;
  const auto validated=partition(graph,args,!butterfly && !cover);
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const auto u=graph.dense_index(edge.source), v=graph.dense_index(edge.target);
    if (u==v && !butterfly) continue;
    require(validated[u]!=validated[v],"Edge joins vertices on the same bipartite side");
  }
  const auto& profile=cover ? set_cover_profile : butterfly ? butterfly_profile :
                      kind==BipartiteTopology::count ? count_profile : biclique_profile;
  const auto built=consume_view(graph,profile,work,ViewBudget::original_edges,args);
  const auto& view=std::get<BipartiteView>(built->view);
  BipartiteInput input{std::vector<bool>(graph.vertex_count()),MiningGraph(graph.vertex_count())};
  // Restore the solver's original dense order using the reversible V3 map.
  for (VertexIndex u=0; u<graph.vertex_count(); ++u) {
    const auto original=view.csr.vertices.to_original[u];
    input.left[original]=u<view.L;
    for (auto i=view.csr.offsets[u]; i<view.csr.offsets[u+1]; ++i)
      input.adjacency[original].push_back(view.csr.vertices.to_original[view.csr.indices[i]]);
    std::sort(input.adjacency[original].begin(),input.adjacency[original].end());
  }
  return input;
}
namespace {
json::object maximal_bicliques_impl(const Graph& graph, const json::object& args, bool counting, Work& work, int bitmap_device = -1) {
  using namespace family_util;
  fields(args,
         {"left_partition", "right_partition", "minimum_left_size", "minimum_right_size",
          "result_limit"},
         {"left_partition", "right_partition"});
  auto input=bipartite_input(graph,args,counting ? BipartiteTopology::count : BipartiteTopology::bicliques,work);
  const auto& left=input.left;
  const auto minimum_left = natural(args, "minimum_left_size", 1, 1),
             minimum_right = natural(args, "minimum_right_size", 1, 1);
  const auto cap = limit(args);
  json::array rows;
  std::uint64_t output_items = 0;
  const auto emit = [&](const Vertices& l, const Vertices& r) {
    if (l.size() < minimum_left || r.size() < minimum_right) return true;
    if (cap && rows.size() == *cap) return false;
    output_items += 1 + l.size() + r.size();
    work.output(output_items);
    rows.push_back(json::object{{"left_vertices", ids(graph, l)}, {"right_vertices", ids(graph, r)}});
    return true;
  };
  bool complete;
  if (bitmap_device >= 0) {
    complete = mbe_gpu_memberships(input, bitmap_device, work, emit);
  } else {
    auto adj = std::move(input.adjacency);
    const auto n = graph.vertex_count();
    // Completing the two sides preserves maximal bicliques as maximal cliques.
    work.tick(n * (n ? n - 1 : 0) / 2);
    for (VertexIndex u = 0; u < n; ++u) {
      for (VertexIndex v = 0; v < n; ++v)
        if (u != v && left[u] == left[v]) adj[u].push_back(v);
      std::sort(adj[u].begin(), adj[u].end());
    }
    complete = enumerate_maximal_cliques(adj, [&](const Vertices& clique) {
      Vertices l, r;
      for (auto v : clique) (left[v] ? l : r).push_back(v);
      return emit(l, r);
    }, work);
  }
  json::object data{{"bicliques", rows}, {"returned_count", rows.size()}, {"complete", complete}};
  if (complete) data["total_count"] = rows.size();
  return output({{"left_partition", args.at("left_partition")},
                 {"right_partition", args.at("right_partition")},
                 {"minimum_left_size", minimum_left},
                 {"minimum_right_size", minimum_right},
                 {"result_limit", cap ? json::value(*cap) : json::value(nullptr)}},
                data, {{"bicliques", result_port("bipartite_groups", rows, complete)}}, complete);
}
}  // namespace
json::object maximal_bicliques(const Graph& graph, const json::object& args, const std::string& backend, int device, Work& work) {
  return maximal_bicliques_impl(graph, args, false, work, backend == "mbe-gpu-bitset" ? device : -1);
}
json::object maximal_bicliques_for_count(const Graph& graph, const json::object& args, Work& work) {
  return maximal_bicliques_impl(graph,args,true,work);
}
json::object butterflies(const Graph& graph, const json::object& args, const std::string&, int,
                         Work& work) {
  using namespace family_util;
  fields(args, {"mode", "alpha", "beta", "core_measure", "solution_quality"});
  const auto mode =
      choice(args, "mode", "count", {"count", "per_vertex", "per_edge", "alpha_beta_core"});
  const auto measure = choice(args, "core_measure", "butterfly_participation",
                              {"butterfly_participation", "degree"});
  const auto quality = choice(args, "solution_quality", "exact", {"exact", "approximate"});
  const auto alpha = limit(args, "alpha"), beta = limit(args, "beta");
  require(mode == "alpha_beta_core" || (!alpha && !beta && measure == "butterfly_participation"),
          "alpha, beta and core_measure apply only to alpha_beta_core");
  const auto input=bipartite_input(graph,args,BipartiteTopology::butterflies,work);
  const auto& left=input.left; const auto& adj=input.adjacency;
  const auto n = graph.vertex_count();
  std::vector<std::uint64_t> per_vertex(n, 0);
  std::map<std::pair<VertexIndex, VertexIndex>, std::uint64_t> per_edge;
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto v : adj[u])
      if (u < v) per_edge[{u, v}] = 0;
  std::vector<std::array<VertexIndex, 4>> instances;
  std::uint64_t count = 0;
  for (VertexIndex u = 0; u < n; ++u)
    if (left[u])
      for (VertexIndex v = u + 1; v < n; ++v)
        if (left[v]) {
          work.tick(adj[u].size() + adj[v].size());
          Vertices common;
          std::set_intersection(adj[u].begin(), adj[u].end(), adj[v].begin(), adj[v].end(),
                                std::back_inserter(common));
          for (std::size_t a = 0; a < common.size(); ++a)
            for (std::size_t b = a + 1; b < common.size(); ++b) {
              work.tick();
              if (count == UINT64_MAX)
                throw Failure("resource_limit", "Butterfly count exceeds uint64");
              ++count;
              const std::array<VertexIndex, 4> instance{u, v, common[a], common[b]};
              for (const auto vertex : instance) ++per_vertex[vertex];
              for (const auto x : {u, v})
                for (const auto y : {common[a], common[b]}) ++per_edge[std::minmax(x, y)];
              if (mode == "alpha_beta_core" && measure == "butterfly_participation")
                instances.push_back(instance);
            }
        }
  json::object data{{"butterfly_count", count}, {"complete", true}},
      ports{{"count", result_port("scalar", count)}};
  if (mode == "per_vertex") {
    work.output(n);
    json::array rows;
    for (VertexIndex v = 0; v < n; ++v)
      rows.push_back(
          json::object{{"vertex", id_json(graph.external_id(v))}, {"count", per_vertex[v]}});
    data["vertices"] = rows;
    auto p = result_port("vertex_scores", rows);
    p["score_field"] = "count";
    ports["scores"] = p;
  } else if (mode == "per_edge") {
    work.output(per_edge.size());
    json::array rows;
    for (const auto& [ends, value] : per_edge)
      rows.push_back(json::object{{"source", id_json(graph.external_id(ends.first))},
                                  {"target", id_json(graph.external_id(ends.second))},
                                  {"count", value}});
    data["edges"] = rows;
    auto p = result_port("edge_scores", rows);
    p["score_field"] = "count";
    ports["edges"] = p;
  } else if (mode == "alpha_beta_core") {
    std::uint64_t maximum_left = 0, maximum_right = 0;
    for (VertexIndex v = 0; v < n; ++v) {
      auto& maximum = left[v] ? maximum_left : maximum_right;
      maximum =
          std::max<std::uint64_t>(maximum, measure == "degree" ? adj[v].size() : per_vertex[v]);
    }
    json::array rows;
    std::uint64_t output_items = 0;
    for (std::uint64_t a = alpha.value_or(1); a <= alpha.value_or(maximum_left); ++a) {
      for (std::uint64_t b = beta.value_or(1); b <= beta.value_or(maximum_right); ++b) {
        work.tick(n);
        std::vector<bool> remaining(n, true);
        for (;;) {
          work.tick(n);
          std::vector<std::uint64_t> values(n, 0);
          if (measure == "degree") {
            for (VertexIndex u = 0; u < n; ++u)
              if (remaining[u])
                for (const auto v : adj[u]) {
                  work.tick();
                  values[u] += remaining[v];
                }
          } else
            for (const auto& instance : instances) {
              work.tick();
              if (std::all_of(instance.begin(), instance.end(),
                              [&](auto v) { return remaining[v]; }))
                for (const auto v : instance) ++values[v];
            }
          bool changed = false;
          for (VertexIndex v = 0; v < n; ++v)
            if (remaining[v] && values[v] < (left[v] ? a : b)) {
              remaining[v] = false;
              changed = true;
            }
          if (!changed) break;
        }
        Vertices selected;
        for (VertexIndex v = 0; v < n; ++v)
          if (remaining[v]) selected.push_back(v);
        output_items += 1 + selected.size();
        work.output(output_items);
        rows.push_back(json::object{{"alpha", a}, {"beta", b}, {"vertices", ids(graph, selected)}});
        if (b == UINT64_MAX) break;
      }
      if (a == UINT64_MAX) break;
    }
    data["cores"] = rows;
    data["core_measure"] = measure;
    ports["cores"] = result_port("vertex_groups", rows);
  }
  return output({{"mode", mode},
                 {"alpha", alpha ? json::value(*alpha) : json::value(nullptr)},
                 {"beta", beta ? json::value(*beta) : json::value(nullptr)},
                 {"core_measure", measure},
                 {"solution_quality", quality}},
                data, ports);
}
}  // namespace graphmine::runtime
