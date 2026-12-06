#include <algorithm>
#include <limits>

#include "internal.hpp"
#include "view_profiles.hpp"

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
  json::array vertex_counts;
  json::array vertex_scores;
  if (backend == "libcugraph-vertex-triangle-counting") {
    const auto counts = cugraph_vertex_triangles(
        weighted_graph(graph, false, false, "collapse", "outgoing", work), device, work);
    require(counts.size() == graph.vertex_count(), "cuGraph omitted triangle vertices");
    std::uint64_t sum = 0;
    work.output(counts.size());
    for (VertexIndex v = 0; v < counts.size(); ++v) {
      sum += counts[v];
      vertex_counts.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"count", counts[v]}});
      vertex_scores.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"score", counts[v]}});
    }
    if (sum % 3 != 0) throw Failure("correctness_mismatch", "Vertex triangle counts do not sum to a multiple of three");
    gpu_count = sum / 3;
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
  if (backend == "libcugraph-vertex-triangle-counting")
    ports["scores"] = {{"type", "vertex_scores"}, {"value", vertex_scores}, {"complete", true}};
  return {{"parameters",
           {{"mode", mode}, {"result_limit", limit ? json::value(*limit) : json::value(nullptr)}}},
          {"result", {{"count", count}, {"groups", groups}, {"vertex_triangle_counts", vertex_counts}}},
          {"ports", ports},
          {"complete", mode == "count" || complete},
          {"quality", "exact"}};
}
}  // namespace graphmine::runtime
