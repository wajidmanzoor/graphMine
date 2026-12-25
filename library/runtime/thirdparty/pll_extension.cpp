#include "family_util.hpp"

namespace graphmine::runtime {
json::object pll_extension(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"pairs"}, {"pairs"});
  require(!graph.directed(), "Distance oracle requires undirected input");
  if (graph.vertex_count() > 98)
    throw Failure("unsupported_input", "Original PLL uses INF8=100; this profile limits n<=98 to keep every finite distance below98");
  require(args.at("pairs").is_array(), "pairs must be an array of vertex pairs");
  const auto& pairs = args.at("pairs").as_array();
  if (pairs.size() > 10000) throw Failure("unsupported_input", "PLL supports at most10000 pairs per index construction");
  json::array dense_pairs, normalized_edges;
  std::vector<std::pair<VertexIndex, VertexIndex>> endpoints;
  for (const auto& item : pairs) {
    require(item.is_array() && item.as_array().size() == 2, "Each distance query must contain two vertex IDs");
    const auto& pair = item.as_array();
    const auto u = graph.dense_index(external_id(pair[0])), v = graph.dense_index(external_id(pair[1]));
    endpoints.emplace_back(u, v); dense_pairs.push_back(json::array{u, v});
  }
  auto topology = weighted_graph(graph, false, true, "min", "outgoing", work);
  for (VertexIndex u = 0; u < topology.rows.size(); ++u) for (const auto& arc : topology.rows[u])
    if (u < arc.target) normalized_edges.push_back(json::array{u, arc.target});
  work.output(pairs.size());
  const auto raw = pll_call(graph.vertex_count(), normalized_edges, {{"pairs", dense_pairs}}, work);
  const auto& distances = raw.at("distances").as_array();
  require(distances.size() == pairs.size(), "Original PLL omitted query results");
  json::array rows;
  for (std::size_t i = 0; i < pairs.size(); ++i) {
    const auto [u, v] = endpoints[i];
    require(distances[i].is_null() || uint(distances[i], "PLL distance") < 98, "Invalid original PLL distance");
    rows.push_back(json::object{{"source", id_json(graph.external_id(u))},
        {"target", id_json(graph.external_id(v))}, {"distance", distances[i]}});
  }
  auto result = output(args, {{"distances", rows}}, {{"distances", result_port("table", rows)}});
  result["diagnostics"] = json::object{{"solver", "unchanged PrunedLandmarkLabeling<50>::ConstructIndex / QueryDistance"},
      {"index_lifetime", "one request; shared by all supplied pairs"}, {"index_exported", false},
      {"indexed_vertex_slots", raw.at("indexed_vertex_slots")}, {"canonical_vertices", graph.vertex_count()},
      {"seed", 0}, {"distance_storage_limit", "INF8=100; n<=98 guarantees finite shortest paths<=97"}};
  return result;
}
}
