#include "thirdparty/ligra_luby.hpp"
#include "thirdparty/galois.hpp"
#include "thirdparty/mg_mis.hpp"
#include "thirdparty/ecl.hpp"
#include "thirdparty/gardenia.hpp"
#include "thirdparty/gunrock.hpp"
#include <algorithm>
#include <numeric>
#include <set>

#include "internal.hpp"
#include "thirdparty/graphblast.hpp"
#include "native_random.hpp"
#include "view_profiles.hpp"

namespace graphmine::runtime {
namespace {
constexpr const char* adjacency_spec = R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"none","sorted_neighbors":true})";
const ViewProfile independent_profile{"maximal-independent-set:cpp:default", {"maximal-independent-set"}, adjacency_spec};
const ViewProfile coloring_profile{"vertex-coloring:cpp:default", {"vertex-coloring"}, adjacency_spec};
MiningGraph conflicts(const Graph& graph, unsigned distance, const ViewProfile& profile,
                       const std::string& backend, Work& work) {
  require(!graph.directed(), "Independent sets and coloring require undirected input");
  work.tick(graph.vertex_count());
  MiningGraph adj;
  if (backend == "cpp") {
    const auto input = consume_view(graph, profile, work, ViewBudget::original_edges);
    adj = adjacency_layout(std::get<CsrView>(input->view));
  } else adj = adjacency(graph, work);
  if (distance == 1) return adj;
  MiningGraph output(adj.size());
  for (VertexIndex u = 0; u < adj.size(); ++u) {
    std::set<VertexIndex> row;
    for (const auto v : adj[u]) {
      work.tick();
      row.insert(v);
      for (const auto w : adj[v]) {
        work.tick();
        if (w != u) row.insert(w);
      }
    }
    output[u].assign(row.begin(), row.end());
  }
  return output;
}
std::vector<VertexIndex> order(const MiningGraph& adj, NativeRandom& rng, Work& work) {
  work.tick(adj.size());
  std::vector<VertexIndex> result(adj.size());
  std::iota(result.begin(), result.end(), 0);
  rng.shuffle(result, work);
  return result;
}
}  // namespace
json::object maximal_independent(const Graph& graph, const json::object& args,
                                 const std::string& backend, int device, Work& work) {
  if(backend=="gbbs")return gbbs_extension("maximal-independent-set",graph,args,work);
  fields(args, {"random_seed"});
  const bool fixed_priority = backend == "ecl-mis" || backend == "mg-mis" || backend == "galois-mis";
  NativeRandom rng(fixed_priority ? json::object{{"random_seed", 0}} : args);
  const auto adj = conflicts(graph, 1, independent_profile, backend, work);
  std::vector<VertexIndex> chosen;
  std::size_t rounds = 0;
  if (backend == "ligra-luby") {
    if (!args.contains("random_seed") || args.at("random_seed").is_null()) rng.seed &= UINT32_MAX;
    if (rng.seed > UINT32_MAX || graph.edge_count() > graphmine_ligra_luby::max_edges)
      throw Failure("unsupported_input", "Ligra Luby requires a uint32 seed and up to 65536 input edges");
    chosen = ligra_luby(adj, static_cast<std::uint32_t>(rng.seed), rounds, work);
  } else if (backend == "galois-mis") {
    chosen = galois_mis(adj, device, work);
  } else if (backend == "mg-mis") {
    chosen = mg_mis(adj, device, work);
  } else if (backend == "ecl-mis") {
    chosen = ecl_mis(adj, device, work);
  } else if (backend == "cpp") {
    std::vector<bool> blocked(adj.size(), false);
    for (const auto u : order(adj, rng, work))
      if (!blocked[u]) {
        work.tick();
        chosen.push_back(u);
        blocked[u] = true;
        for (const auto v : adj[u]) {
          work.tick();
          blocked[v] = true;
        }
      }
  } else if (backend == "graphblast") {
    if (!args.contains("random_seed") || args.at("random_seed").is_null()) rng.seed &= INT32_MAX;
    const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
    const auto flags = graphblast_call(input, "mis", 0, rng.seed, device, work).values;
    for (VertexIndex v = 0; v < flags.size(); ++v) {
      if (flags[v] != 0 && flags[v] != 1) throw Failure("correctness_mismatch", "Invalid GraphBLAST membership flag");
      if (flags[v]) chosen.push_back(v);
    }
  } else if(backend=="lagraph") {
    const auto input=weighted_graph(graph,false,false,"collapse","outgoing",work);
    const auto result=lagraph_call(input,false,"mis",{{"seed",rng.seed}},work);
    for(const auto& v:result.at("vertices").as_array())chosen.push_back(uint(v,"selected vertex"));
  } else
    chosen = cugraph_maximal_independent(adj, rng.seed, device, work);
  std::vector<bool> selected(adj.size(), false), covered(adj.size(), false);
  for (const auto u : chosen) {
    if (u >= adj.size() || selected[u])
      throw Failure("correctness_mismatch", "Independent set has an invalid or duplicate vertex");
    selected[u] = covered[u] = true;
  }
  for (const auto u : chosen)
    for (const auto v : adj[u]) {
      work.tick();
      if (selected[v]) throw Failure("correctness_mismatch", "Selected vertices are adjacent");
      covered[v] = true;
    }
  if (!std::all_of(covered.begin(), covered.end(), [](bool value) { return value; }))
    throw Failure("correctness_mismatch", "Independent set is not maximal");
  work.output(chosen.size());
  std::sort(chosen.begin(), chosen.end());
  json::array ids;
  for (const auto u : chosen) ids.push_back(id_json(graph.external_id(u)));
  const json::value seed = fixed_priority ? json::value(nullptr) : json::value(rng.seed);
  json::object diagnostics{{"random_seed", seed}, {"maximum_cardinality_claimed", false},
                           {"verified", "independence and maximality"}};
  if (backend == "ligra-luby") {
    diagnostics["rounds"] = rounds;
    diagnostics["solver"] = rounds ? "Ligra apps/Luby.C::Compute" : "edgeless full-set base case";
    diagnostics["random_engine"] = "C library rand, sequential";
  }
  return {{"parameters", {{"random_seed", seed}}},
          {"result", {{"vertices", ids}, {"size", ids.size()}, {"maximal", true}}},
          {"ports", {{"vertices", result_port("vertex_set", ids)}}},
          {"complete", true},
          {"quality", "exact"},
          {"diagnostics", std::move(diagnostics)}};
}
json::object vertex_coloring(const Graph& graph, const json::object& args,
                             const std::string& backend, int device, Work& work) {
  fields(args, {"distance", "random_seed"});
  const auto distance = args.contains("distance") ? uint(args.at("distance"), "distance") : 1;
  require(distance == 1 || distance == 2, "Coloring distance must be 1 or 2");
  NativeRandom rng(args);
  const auto adj = conflicts(graph, distance, coloring_profile, backend, work);
  work.output(adj.size());
  std::vector<std::uint32_t> colors;
  if (backend == "cpp") {
    colors.assign(adj.size(), UINT32_MAX);
    for (const auto u : order(adj, rng, work)) {
      std::set<std::uint32_t> used;
      for (const auto v : adj[u]) {
        work.tick();
        if (colors[v] != UINT32_MAX) used.insert(colors[v]);
      }
      std::uint32_t color = 0;
      while (used.count(color)) {
        work.tick();
        ++color;
      }
      colors[u] = color;
    }
  } else if (backend == "graphblast") {
    if (!args.contains("random_seed") || args.at("random_seed").is_null()) rng.seed &= INT32_MAX;
    const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
    const auto labels = graphblast_call(input, "gc", 0, rng.seed, device, work).values;
    for (const auto label : labels) {
      if (label < 1 || label > adj.size()) throw Failure("correctness_mismatch", "Invalid GraphBLAST color");
      colors.push_back(static_cast<std::uint32_t>(label));
    }
  } else if (backend == "gardenia") {
    const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
    for (auto label : gardenia_call(input, "color", 0, device, work))
      colors.push_back(static_cast<std::uint32_t>(label));
  } else if (backend == "gunrock") {
    const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
    for (auto label : gunrock_call(input, "color", device, work).values) {
      if (label < 0 || label >= 2 * adj.size()) throw Failure("correctness_mismatch", "Invalid Gunrock color");
      colors.push_back(static_cast<std::uint32_t>(label));
    }
  } else
    colors = cugraph_vertex_coloring(adj, rng.seed, device, work);
  if (colors.size() != adj.size()) throw Failure("correctness_mismatch", "Coloring omits vertices");
  std::map<std::uint32_t, std::uint32_t> labels;
  json::array rows;
  for (VertexIndex u = 0; u < adj.size(); ++u) {
    for (const auto v : adj[u]) {
      work.tick();
      if (colors[u] == colors[v])
        throw Failure("correctness_mismatch", "Coloring conflicts at the requested distance");
    }
    const auto label = labels.emplace(colors[u], labels.size()).first->second;
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(u))}, {"color", label}});
  }
  const auto used_seed = (backend == "gunrock" || backend == "gardenia") ? json::value(nullptr) : json::value(rng.seed);
  return {{"parameters", {{"distance", distance}, {"random_seed", used_seed}}},
          {"result", {{"colors", rows}, {"color_count", labels.size()}, {"proper", true}}},
          {"ports", {{"colors", result_port("table", rows)}}},
          {"complete", true},
          {"quality", "heuristic"},
          {"diagnostics",
           {{"random_seed", used_seed},
            {"minimum_color_count_claimed", false},
            {"verified", "proper coloring on the distance conflict graph"}}}};
}
}  // namespace graphmine::runtime
