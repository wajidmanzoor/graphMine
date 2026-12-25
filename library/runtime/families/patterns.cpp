#include "thirdparty/hornet.hpp"
#include "thirdparty/gunrock.hpp"
#include <algorithm>
#include <limits>
#include <map>

#include "internal.hpp"
#include "view_profiles.hpp"
#include "cugraph_cpp_extension.hpp"

#ifdef GRAPHMINE_NATIVE_ORIGINAL_TRIANGLES
#include "graphmine/problems/triangle_counting.hpp"
#endif

namespace graphmine::runtime {
namespace {
const ViewProfile triangle_profile{"triangle-counting:cpp:default", {"triangle-counting"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop","parallel_edges":"collapse:first","weights":"none"})"};
}
bool original_triangles_compiled(const std::string& backend) {
#ifdef GRAPHMINE_NATIVE_ORIGINAL_TRIANGLES
  for (const auto& item : TriangleCounting::backends())
    if (item.id == backend && item.compiled) return true;
#endif
  return false;
}

json::object triangles(const Graph& graph, const json::object& args, const std::string& backend,
                       int device, Work& work) {
  if(backend=="gbbs")return gbbs_extension("triangle-counting",graph,args,work);
  fields(args, {"mode", "result_limit"});
  require(!graph.directed(), "triangle-counting requires an explicitly undirected graph");
  const auto mode = args.contains("mode") ? string(args.at("mode"), "mode") : "count";
  require(mode == "count" || mode == "enumerate", "mode must be count or enumerate");
  std::optional<std::uint64_t> limit;
  if (args.contains("result_limit") && !args.at("result_limit").is_null()) {
    limit = uint(args.at("result_limit"), "result_limit");
    require(*limit > 0 && mode == "enumerate",
            "result_limit requires enumerate mode and a positive integer");
  }
  std::optional<std::uint64_t> gpu_count;
  if(backend=="libcugraph-per-edge-triangle") {
    if(mode!="count" || graph.vertex_count()<2 || graph.vertex_count()>2048 || graph.edge_count()>65536)
      throw Failure("unsupported_input","cuGraph edge triangle profile supports count mode,2..2048 vertices and<=65536 input edges");
    const auto counts=cugraph_edge_triangles(adjacency(graph,work),device,work);
    std::map<std::pair<VertexIndex,VertexIndex>,std::size_t> representative;
    for(std::size_t i=0;i<graph.edge_count();++i){const auto& e=graph.canonical().edges[i];auto u=graph.dense_index(e.source),v=graph.dense_index(e.target);if(u!=v)representative.emplace(std::minmax(u,v),i);}
    if(counts.size()!=representative.size())throw Failure("correctness_mismatch","cuGraph edge triangle output omits normalized edges");
    std::uint64_t total=0;json::array rows,scores;work.output(counts.size());
    for(const auto& [u,v,count]:counts){const auto it=representative.find({u,v});if(it==representative.end())throw Failure("correctness_mismatch","Unexpected cuGraph triangle edge");
      const auto& edge=graph.canonical().edges[it->second];total+=count;
      rows.push_back(json::object{{"edge_id",id_json(edge.id)},{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))},{"count",count}});
      scores.push_back(json::object{{"edge_id",id_json(edge.id)},{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))},{"score",count}});
    }
    if(total%3)throw Failure("correctness_mismatch","Edge triangle support sum is not divisible by three");
    return {{"parameters",{{"mode","count"},{"result_limit",nullptr}}},{"result",{{"count",total/3},{"groups",json::array{}},{"edge_triangle_counts",rows}}},
      {"ports",{{"count",result_port("scalar",total/3)},{"groups",result_port("vertex_groups",json::array{},false)},{"edge_scores",result_port("edge_scores",scores)}}},
      {"complete",true},{"quality","exact"},{"diagnostics",{{"solver","cugraph::edge_triangle_count"},{"global_count","sum original unique-edge support /3"},{"parallel_edge_representative","first original edge"}}}};
  }
  json::array vertex_counts;
  json::array vertex_scores;
  const bool vertex_counts_requested = backend == "libcugraph-vertex-triangle-counting" || backend == "gunrock";
  if (vertex_counts_requested) {
    const auto input = weighted_graph(graph, false, false, "collapse", "outgoing", work);
    const auto counts = backend == "gunrock" ? gunrock_triangles(input, device, work)
                                              : cugraph_vertex_triangles(input, device, work);
    require(counts.size() == graph.vertex_count(), "GPU triangle counts omitted vertices");
    std::uint64_t sum = 0;
    work.output(counts.size());
    for (VertexIndex v = 0; v < counts.size(); ++v) {
      sum += counts[v];
      vertex_counts.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"count", counts[v]}});
      vertex_scores.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"score", counts[v]}});
    }
    if (sum % 3 != 0) throw Failure("correctness_mismatch", "Vertex triangle counts do not sum to a multiple of three");
    gpu_count = sum / 3;
  } else if (backend == "hornet") {
    if (mode != "count") throw Failure("unsupported_input", "Hornet supports triangle count mode only");
    const auto input = weighted_graph(graph, false, true, "collapse", "outgoing", work);
    gpu_count = static_cast<std::uint64_t>(hornet_call(input, "tc", 0, device, work).front());
  } else if (backend == "ligra") {
    if(mode!="count")throw Failure("unsupported_input","Ligra supports triangle count mode only");
    gpu_count=ligra_triangle_count(graph,work);
  } else if (backend == "lagraph") {
    if(mode!="count")throw Failure("unsupported_input","LAGraph triangle profile supports count mode only");
    const auto input=weighted_graph(graph,false,false,"collapse","outgoing",work);
    gpu_count=uint(lagraph_call(input,false,"triangles",{},work).at("count"),"triangle count");
  } else if (backend != "cpp") {
#ifdef GRAPHMINE_NATIVE_ORIGINAL_TRIANGLES
    TriangleOptions options;
    options.backend = backend == "tot" ? TriangleBackend::tot : TriangleBackend::wetric;
    options.execution.device_ids = {device};
    const auto output = TriangleCounting(options).run(graph);
    if (!output.ok()) throw Failure("backend_failure", output.status().message());
    gpu_count = output.value().global_triangle_count;
#else
    throw Failure("backend_unavailable",
                  "Original triangle CUDA backends are not linked into this build");
#endif
  }
  std::uint64_t count = 0;
  json::array groups;
  if (!gpu_count || mode == "enumerate") {
    MiningGraph adj;
    if (backend == "cpp") {
      const auto input = consume_view(graph, triangle_profile, work, ViewBudget::original_edges);
      adj = adjacency_layout(std::get<CsrView>(input->view));
    } else adj = adjacency(graph, work);
    for (VertexIndex u = 0; u < graph.vertex_count(); ++u) {
      for (const auto v : adj[u]) {
        work.tick();
        if (v <= u) continue;
        auto a = std::upper_bound(adj[u].begin(), adj[u].end(), v);
        auto b = std::upper_bound(adj[v].begin(), adj[v].end(), v);
        while (a != adj[u].end() && b != adj[v].end()) {
          work.tick();
          if (*a < *b)
            ++a;
          else if (*b < *a)
            ++b;
          else {
            if (count == std::numeric_limits<std::uint64_t>::max())
              throw Failure("resource_limit", "Triangle count exceeds uint64");
            ++count;
            if (mode == "enumerate" && (!limit || groups.size() < *limit)) {
              work.output(groups.size() + 1);
              groups.push_back(
                  json::object{{"vertices", json::array{id_json(graph.external_id(u)),
                                                        id_json(graph.external_id(v)),
                                                        id_json(graph.external_id(*a))}}});
            }
            ++a;
            ++b;
          }
        }
      }
    }
    if (gpu_count && *gpu_count != count)
      throw Failure("correctness_mismatch",
                    "Native CPU materialization disagrees with original GPU count");
  } else
    count = *gpu_count;
  const bool complete = mode == "enumerate" && groups.size() == count;
  json::object ports{
      {"count", {{"type", "scalar"}, {"value", count}, {"complete", true}}},
      {"groups", {{"type", "vertex_groups"}, {"value", groups}, {"complete", complete}}}};
  if (vertex_counts_requested)
    ports["scores"] = {{"type", "vertex_scores"}, {"value", vertex_scores}, {"complete", true}};
  return {{"parameters",
           {{"mode", mode}, {"result_limit", limit ? json::value(*limit) : json::value(nullptr)}}},
          {"result", {{"count", count}, {"groups", groups}, {"vertex_triangle_counts", vertex_counts}}},
          {"ports", ports},
          {"complete", mode == "count" || complete},
          {"quality", "exact"}};
}
}  // namespace graphmine::runtime
