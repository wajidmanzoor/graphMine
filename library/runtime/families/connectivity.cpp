#include "thirdparty/topogpu.hpp"
#include "cugraph_cpp_extension.hpp"
#include "thirdparty/ecl.hpp"
#include "thirdparty/hornet.hpp"
#include "thirdparty/verified_components.hpp"
#include "thirdparty/ligra_components.hpp"
#include <algorithm>
#include <numeric>
#include <map>
#include <queue>

#include "internal.hpp"
#include "view_profiles.hpp"
#include "thirdparty/gunrock_legacy.hpp"

namespace graphmine::runtime {
namespace {
const ViewProfile weak_view{"connected-components:cpp:weak", {"connected-components"}, R"({
  "kind":"csr", "direction":"symmetrize", "self_loops":"drop",
  "parallel_edges":"collapse:first", "weights":"f64", "weight_source":"unit"
})"};
const ViewProfile strong_view{"connected-components:cpp:strong", {"connected-components"}, R"({
  "kind":"csr", "direction":"both", "self_loops":"drop",
  "parallel_edges":"collapse:first", "weights":"f64", "weight_source":"unit"
})"};
const ViewProfile topological_view{"topological-sort:cpp:default", {"topological-sort"}, R"({
  "kind":"csr", "direction":"keep", "self_loops":"drop",
  "parallel_edges":"collapse:first", "weights":"none"
})"};
std::vector<std::vector<VertexIndex>> cpu_components(const CsrView& graph, bool strong,
                                                     Work& work) {
  const CsrRows rows{graph};
  const auto n = rows.size();
  std::vector<bool> seen(n, false);
  std::vector<VertexIndex> order;
  for (VertexIndex root = 0; root < n; ++root) {
    if (seen[root]) continue;
    std::vector<std::pair<VertexIndex, std::size_t>> stack{{root, 0}};
    seen[root] = true;
    while (!stack.empty()) {
      work.tick();
      auto& [u, position] = stack.back();
      if (position == rows[u].size()) {
        order.push_back(u);
        stack.pop_back();
        continue;
      }
      const auto v = rows[u][position++];
      if (!seen[v]) {
        seen[v] = true;
        stack.emplace_back(v, 0);
      }
    }
  }
  // The factory supplies the exact old transpose. Symmetric weak views already
  // have the same rows in both directions. Retain the old indexing work cost.
  work.tick(graph.indices.size());
  const CsrRows reverse{graph, strong};
  std::fill(seen.begin(), seen.end(), false);
  if (strong)
    std::reverse(order.begin(), order.end());
  else {
    std::iota(order.begin(), order.end(), 0);
  }
  std::vector<std::vector<VertexIndex>> result;
  for (const auto root : order) {
    if (seen[root]) continue;
    std::vector<VertexIndex> members, stack{root};
    seen[root] = true;
    while (!stack.empty()) {
      work.tick();
      const auto u = stack.back();
      stack.pop_back();
      members.push_back(u);
      for (const auto v : reverse[u]) {
        work.tick();
        if (!seen[v]) {
          seen[v] = true;
          stack.push_back(v);
        }
      }
    }
    result.push_back(std::move(members));
  }
  return result;
}
}  // namespace

json::object components(const Graph& graph, const json::object& args, const std::string& backend,
                        int device, Work& work) {
  fields(args, {"connectivity_mode"});
  const auto mode = args.contains("connectivity_mode")
                        ? string(args.at("connectivity_mode"), "connectivity_mode")
                        : "weakly_connected";
  require(mode == "weakly_connected" || mode == "strongly_connected", "Unknown connectivity_mode");
  const bool strong = mode == "strongly_connected" && graph.directed();
  work.output(graph.vertex_count());
  std::vector<std::vector<VertexIndex>> groups;
  if (backend == "cpp") {
    const auto input = consume_view(graph, strong ? strong_view : weak_view, work,
                                    ViewBudget::weighted_adjacency);
    groups = cpu_components(std::get<CsrView>(input->view), strong, work);
  } else if (graphmine_ligra_components::accepts(backend)) {
    namespace wire = graphmine_ligra_components;
    if (mode != "weakly_connected" || !graph.vertex_count() || graph.vertex_count() > wire::max_vertices ||
        graph.edge_count() > wire::max_edges)
      throw Failure("unsupported_input", "Ligra needs weak mode, 1..4096 vertices and at most 65536 records");
    const auto input = weighted_graph(graph, false, false, "collapse", "undirected_projection", work);
    groups = verified_components(input, ligra_component_labels(input, backend, work), work,
                                 graph.vertex_count() - 1);
  } else if (backend == "ecl-cc") {
    if (mode != "weakly_connected")
      throw Failure("unsupported_input", "ECL-CC supports weak components only");
    const auto input = weighted_graph(graph, false, false, "collapse", "undirected_projection", work);
    groups = verified_components(input, ecl_cc(input, device, work), work, input.rows.size());
  } else if (backend == "hornet") {
    if (mode != "weakly_connected")
      throw Failure("unsupported_input", "Hornet supports weak connectivity only");
    const auto input = weighted_graph(graph, false, true, "min", "undirected_projection", work);
    groups = verified_components(input, hornet_call(input, "cc", 0, device, work), work, input.rows.size());
  } else if (backend == "gunrock-legacy") {
    if (mode != "weakly_connected")
      throw Failure("unsupported_input", "Legacy Gunrock supports weak connectivity only");
    groups = gunrock_components(weighted_graph(graph, false, true, "min", "undirected_projection", work),
                                device, work);
  } else if (backend == "lagraph") {
    if(strong)throw Failure("unsupported_input","LAGraph connected components supports weak connectivity only");
    const auto input=weighted_graph(graph,false,false,"collapse","undirected_projection",work);
    const auto labels=lagraph_call(input,false,"components",{},work).at("values").as_array();
    require(labels.size()==graph.vertex_count(),"LAGraph omitted component labels");
    std::map<std::uint64_t,std::vector<VertexIndex>> parts;
    for(VertexIndex v=0;v<labels.size();++v){auto label=uint(labels[v],"component");require(label<labels.size(),"Invalid component label");parts[label].push_back(v);}
    for(auto& entry:parts)groups.push_back(std::move(entry.second));
  } else {
    const auto input = weighted_graph(graph, false, false, "collapse",
                                      strong ? "outgoing" : "undirected_projection", work);
    groups = cugraph_components(input, strong, device, work);
  }
  for (auto& members : groups) std::sort(members.begin(), members.end());
  std::sort(groups.begin(), groups.end(), [](const auto& a, const auto& b) {
    return a.size() != b.size() ? a.size() > b.size() : a < b;
  });
  json::array rows;
  for (const auto& group : groups) {
    json::array members;
    for (const auto v : group) members.push_back(id_json(graph.external_id(v)));
    rows.push_back(
        json::object{{"group", rows.size()}, {"vertices", members}, {"size", members.size()}});
  }
  json::object result{{"parameters", {{"connectivity_mode", mode}}},
          {"result", {{"groups", rows}, {"count", rows.size()}}},
          {"ports", {{"groups", result_port("vertex_groups", rows)}}},
          {"complete", true},
          {"quality", "exact"}};
  if (graphmine_ligra_components::accepts(backend))
    result["diagnostics"] = json::object{{"solver", graphmine_ligra_components::solver(backend)},
        {"worker", "ligra-components"}, {"partition_verified", true}, {"threads", 1}};
  return result;
}

json::object topological(const Graph& graph, const json::object& args, const std::string& backend, int device,
                         Work& work) {
  fields(args, {});
  require(graph.directed(), "Topological sorting requires a directed graph");
  work.output(graph.vertex_count());
  for (const auto& edge : graph.canonical().edges)
    require(edge.source != edge.target,
            "A self-loop is a directed cycle; no topological ordering exists");
  const auto input = consume_view(graph, topological_view, work, ViewBudget::original_edges);
  if (backend == "topogpu")
    return topogpu_order(graph, adjacency_layout(std::get<CsrView>(input->view)), device, work);
  if (backend == "libcugraph") {
    const auto arcs = adjacency_layout(std::get<CsrView>(input->view));
    const auto levels = cugraph_dag_levels(arcs, device, work);
    if (levels.size() != arcs.size()) throw Failure("correctness_mismatch", "Missing cuGraph DAG levels");
    std::vector<VertexIndex> order(arcs.size());
    std::iota(order.begin(), order.end(), 0);
    std::vector<std::int32_t> expected(arcs.size());
    for (auto u : order) {
      if (levels[u] < 0 || static_cast<std::size_t>(levels[u]) >= arcs.size())
        throw Failure("correctness_mismatch", "Invalid cuGraph DAG level");
      for (auto v : arcs[u]) expected[v] = std::max(expected[v], levels[u] + 1);
    }
    if (expected != levels) throw Failure("correctness_mismatch", "Invalid dependency level certificate");
    std::stable_sort(order.begin(), order.end(), [&](auto u, auto v) { return levels[u] < levels[v]; });
    json::array ids, rows;
    for (auto u : order) {
      ids.push_back(id_json(graph.external_id(u)));
      rows.push_back(json::object{{"vertex", id_json(graph.external_id(u))}, {"level", levels[u]}});
    }
    return {{"parameters", json::object{}}, {"result", {{"order", ids}, {"levels", rows}}},
            {"ports", {{"vertices", result_port("vertex_set", ids)}}}, {"complete", true},
            {"quality", "exact"}, {"diagnostics", {{"solver", "cugraph::topological_sort"},
                                                    {"tie_break", "input_vertex_order"}}}};
  }
  const CsrRows adj{std::get<CsrView>(input->view)};
  std::vector<std::size_t> degree(graph.vertex_count(), 0);
  for (VertexIndex u = 0; u < adj.size(); ++u)
    for (const auto v : adj[u]) {
      work.tick();
      ++degree[v];
    }
  std::priority_queue<VertexIndex, std::vector<VertexIndex>, std::greater<VertexIndex>> ready;
  for (VertexIndex v = 0; v < degree.size(); ++v)
    if (!degree[v]) ready.push(v);
  json::array order;
  while (!ready.empty()) {
    work.tick();
    const auto u = ready.top();
    ready.pop();
    order.push_back(id_json(graph.external_id(u)));
    for (const auto v : adj[u]) {
      work.tick();
      if (--degree[v] == 0) ready.push(v);
    }
  }
  require(order.size() == graph.vertex_count(),
          "The graph has a directed cycle; no topological ordering exists");
  return {{"parameters", json::object{}},
          {"result", {{"order", order}}},
          {"ports", {{"vertices", result_port("vertex_set", order)}}},
          {"complete", true},
          {"quality", "exact"}};
}
}  // namespace graphmine::runtime
