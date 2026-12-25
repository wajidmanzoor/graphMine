#include <map>

#include "family_util.hpp"
#include "graphblast.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
void verify(bool ok, const char* reason) {
  if (!ok) throw Failure("correctness_mismatch", reason);
}
json::object output(const json::object& args, json::object data, json::object ports, const char* solver) {
  return {{"parameters", args}, {"result", std::move(data)}, {"ports", std::move(ports)},
          {"complete", true}, {"quality", "exact"}, {"diagnostics", {{"solver", solver}}}};
}

json::object components(const Graph& graph, const json::object& args, int device, Work& work) {
  fields(args, {"connectivity_mode"});
  if (args.contains("connectivity_mode") && args.at("connectivity_mode") != "weakly_connected")
    throw Failure("unsupported_input", "GraphBLAST FastSV computes weak connectivity only");
  const auto input = weighted_graph(graph, false, true, "min", "undirected_projection", work);
  const auto labels = graphblast_call(input, "cc", 0, 0, device, work).values;
  std::map<VertexIndex, std::vector<VertexIndex>> by_label;
  for (VertexIndex v = 0; v < labels.size(); ++v) {
    verify(labels[v] >= 0 && labels[v] < labels.size(), "Invalid GraphBLAST component label");
    by_label[static_cast<VertexIndex>(labels[v])].push_back(v);
  }
  // A label must describe one connected subgraph, and no edge can cross labels.
  std::vector<bool> seen(labels.size());
  std::vector<std::vector<VertexIndex>> ordered;
  for (auto& entry : by_label) {
    auto& part = entry.second;
    std::vector<VertexIndex> queue{part.front()};
    seen[part.front()] = true;
    for (std::size_t i = 0; i < queue.size(); ++i)
      for (const auto& arc : input.rows[queue[i]]) {
        work.tick();
        verify(labels[arc.target] == entry.first, "GraphBLAST split a connected component");
        if (!seen[arc.target]) {
          seen[arc.target] = true;
          queue.push_back(arc.target);
        }
      }
    verify(queue.size() == part.size(), "GraphBLAST joined disconnected components");
    ordered.push_back(std::move(part));
  }
  std::sort(ordered.begin(), ordered.end(), [](const auto& a, const auto& b) {
    return a.size() != b.size() ? a.size() > b.size() : a < b;
  });
  json::array groups;
  for (const auto& part : ordered)
    groups.push_back(json::object{{"group", groups.size()}, {"vertices", ids(graph, part)}, {"size", part.size()}});
  work.output(graph.vertex_count());
  return output(args, {{"groups", groups}, {"count", groups.size()}},
                {{"groups", result_port("vertex_groups", groups)}}, "graphblas::algorithm::cc");
}
}  // namespace

json::object graphblast_extension(const std::string& problem, const Graph& graph, const json::object& args,
                                  int device, Work& work) {
  if (problem == "connected-components") return components(graph, args, device, work);
  require(problem == "triangle-counting", "Unknown GraphBLAST problem");
  fields(args, {"mode", "result_limit"});
  require(!graph.directed(), "Triangle counting requires undirected input");
  if (args.contains("mode") && args.at("mode") != "count")
    throw Failure("unsupported_input", "GraphBLAST supports triangle count mode only");
  require(!args.contains("result_limit") || args.at("result_limit").is_null(), "result_limit requires enumeration");
  const auto input = weighted_graph(graph, false, true, "min", "undirected_projection", work);
  const auto raw = graphblast_call(input, "tc", 0, 0, device, work).values.front();
  const std::uint64_t n = input.rows.size();
  verify(raw >= 0 && raw <= n * (n - 1) * (n - 2) / 6, "Invalid GraphBLAST triangle count");
  const auto count = static_cast<std::uint64_t>(raw);
  work.output(1);
  return output(args, {{"count", count}, {"groups", json::array{}}, {"vertex_triangle_counts", json::array{}}},
                {{"count", result_port("scalar", count)}, {"groups", result_port("vertex_groups", json::array{}, false)}},
                "graphblas::algorithm::tc");
}
}  // namespace graphmine::runtime
