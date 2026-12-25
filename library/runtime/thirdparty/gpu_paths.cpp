#include "gpu_paths.hpp"
#include "gardenia.hpp"
#include "hornet.hpp"
#include "gunrock.hpp"

#include "family_util.hpp"
#include "graphblast.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
void verify(bool ok, const char* reason) {
  if (!ok) throw Failure("correctness_mismatch", reason);
}
json::object output(const json::object& args, json::object data, json::object ports, const std::string& solver) {
  return {{"parameters", args}, {"result", std::move(data)}, {"ports", std::move(ports)},
          {"complete", true}, {"quality", "exact"}, {"diagnostics", {{"solver", solver}}}};
}

}  // namespace

json::object gpu_paths(const std::string& backend, bool bfs, const Graph& graph, const json::object& args, int device, Work& work) {
  using namespace family_util;
  const bool gunrock = backend == "gunrock";
  const bool gardenia = backend == "gardenia";
  const bool hornet = backend == "hornet";
  const std::string solver =
      hornet ? (bfs ? "Hornet::BfsTopDown2" : "Hornet::SSSP")
      : gardenia ? (bfs ? "GARDENIA::BFSSolver/linear_base" : "GARDENIA::SSSPSolver/topo_base")
      : gunrock ? (bfs ? "gunrock::bfs" : "gunrock::sssp")
                : (bfs ? "graphblas::algorithm::bfs" : "graphblas::algorithm::sssp");
  VertexIndex source;
  bool nearest = false;
  std::optional<Exact> cutoff;
  if (bfs) {
    fields(args, {"sources", "source_mode", "depth_limit", "return_predecessors"}, {"sources"});
    const auto sources = vertices(graph, args.at("sources"), "sources");
    if (sources.size() != 1) throw Failure("unsupported_input", "GPU BFS requires one source");
    source = sources.front();
    nearest = choice(args, "source_mode", "independent", {"independent", "nearest_source"}) == "nearest_source";
    if (const auto depth = limit(args, "depth_limit", 0)) cutoff = Exact(*depth);
  } else {
    fields(args, {"source", "weight_policy", "cutoff", "return_predecessors"}, {"source"});
    source = graph.dense_index(external_id(args.at("source")));
    if (args.contains("weight_policy") && args.at("weight_policy") != "nonnegative")
      throw Failure("unsupported_input", "GPU SSSP requires the nonnegative policy");
    if (args.contains("cutoff") && !args.at("cutoff").is_null()) {
      cutoff = exact_number(args.at("cutoff"), "cutoff");
      require(*cutoff >= 0, "cutoff must be nonnegative");
    }
  }
  const auto predecessors = boolean(args, "return_predecessors", true);
  const auto input = weighted_graph(graph, !bfs, true, "min", "outgoing", work);
  const auto n = graph.vertex_count();
  work.output(n);
  GunrockOptions options;
  options.source = source;
  const auto d = hornet ? hornet_call(input, bfs ? "bfs" : "sssp", source, device, work)
               : gardenia ? gardenia_call(input, bfs ? "bfs" : "sssp", source, device, work)
               : gunrock ? gunrock_call(input, bfs ? "bfs" : "sssp", device, work, options).values
                         : graphblast_call(input, bfs ? "bfs" : "sssp", source, 0, device, work).values;
  const auto upper_bound = hornet ? graphmine_hornet::max_relaxations
                           : gardenia ? graphmine_gardenia::unreachable - 1
                           : gunrock ? 9007199254740991. : graphmine_graphblast::exact_float;
  verify(d[source] == 0, "GPU returned a nonzero root distance");
  // Certify the entire vector before applying display cutoffs. Every reachable
  // non-root has a strictly descending chain of tight incoming arcs.
  std::vector<VertexIndex> parent(n, n);
  for (VertexIndex u = 0; u < n; ++u) {
    verify(d[u] >= -1 && d[u] <= upper_bound, "Invalid GPU distance");
    if (d[u] < 0) continue;
    for (const auto& arc : input.rows[u]) {
      work.tick();
      const auto v = arc.target;
      const auto upper = d[u] + arc.weight;
      verify(d[v] >= 0 && d[v] <= upper, "GPU distance violates an edge bound");
      if (d[v] == upper && parent[v] == n) parent[v] = u;
    }
  }
  json::array rows, reached;
  for (VertexIndex v = 0; v < n; ++v) {
    verify(d[v] < 0 || v == source || parent[v] != n, "GPU distance lacks a tight predecessor");
    const auto distance = static_cast<std::int64_t>(d[v]);
    const bool found = distance >= 0 && (!cutoff || Exact(distance) <= *cutoff);
    json::object row{{"vertex", id_json(graph.external_id(v))}, {"distance", nullptr}};
    if (bfs) {
      row["source"] = nearest && !found ? json::value(nullptr) : id_json(graph.external_id(source));
      if (found) {
        row["distance"] = distance;
        reached.push_back(id_json(graph.external_id(v)));
      }
    } else if (found) exact_field(row, "distance", Exact(distance));
    if (predecessors)
      row["predecessor"] = !found || v == source ? json::value(nullptr) : id_json(graph.external_id(parent[v]));
    rows.push_back(std::move(row));
  }
  if (bfs) return output(args, {{"distances", rows}},
      {{"distances", result_port("table", rows)}, {"vertices", result_port("vertex_set", reached)}},
      solver);
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "distance";
  port["exact_score_field"] = "distance_exact";
  return output(args, {{"distances", rows}}, {{"distances", port}}, solver);
}

}  // namespace graphmine::runtime
