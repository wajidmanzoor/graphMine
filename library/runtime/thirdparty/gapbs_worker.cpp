// Each worker includes one complete, unchanged upstream translation unit.
// Renaming its CLI entry point only avoids a duplicate main definition.
#define main graphmine_gapbs_upstream_main
#include GRAPHMINE_GAPBS_SOURCE
#undef main
#include <boost/json/src.hpp>
#include <fstream>
#include <memory>
#include <stdexcept>
#include "gapbs_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
template<class Dest> auto csr(const std::vector<std::vector<Dest>>& rows) {
  std::size_t count = 0;
  for (const auto& row : rows) count += row.size();
  auto data = std::make_unique<Dest[]>(std::max<std::size_t>(1, count));
  auto index = std::make_unique<Dest*[]>(rows.size() + 1);
  std::size_t offset = 0;
  for (std::size_t u = 0; u < rows.size(); ++u) {
    index[u] = data.get() + offset;
    for (const auto& v : rows[u]) data[offset++] = v;
  }
  index[rows.size()] = data.get() + offset;
  return std::make_pair(std::move(index), std::move(data));
}
template<class Dest> CSRGraph<NodeID, Dest> input_graph(const json::object& request) {
  const auto n = request.at("n").to_number<std::uint64_t>();
  if (n >= INT32_MAX) throw std::invalid_argument("GAPBS requires fewer than INT32_MAX vertices");
  const bool directed = request.at("directed").as_bool();
  std::vector<std::vector<Dest>> out(n), in(n);
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge = value.as_array();
    auto u = edge[0].to_number<NodeID>(), v = edge[1].to_number<NodeID>();
    if (u < 0 || v < 0 || u >= n || v >= n || u == v)
      throw std::invalid_argument("Invalid GAPBS edge");
    if constexpr (std::is_same_v<Dest, NodeID>) { out[u].push_back(v); in[v].push_back(u); }
    else { auto w=edge[2].to_number<WeightT>(); out[u].emplace_back(v,w); in[v].emplace_back(u,w); }
  }
  for (auto& row : out) std::sort(row.begin(), row.end());
  auto [oi, od] = csr(out);
  if (!directed) return CSRGraph<NodeID, Dest>(n, oi.release(), od.release());
  for (auto& row : in) std::sort(row.begin(), row.end());
  auto [ii, id] = csr(in);
  return CSRGraph<NodeID, Dest>(n, oi.release(), od.release(), ii.release(), id.release());
}
json::object execute(const json::object& request) {
  if (request.at("protocol").to_number<unsigned>() != gapbs_protocol_version ||
      request.at("source_commit").as_string() != gapbs_source_commit)
    throw std::invalid_argument("GAPBS protocol or pin mismatch");
  const auto& args = request.at("parameters").as_object();
#if defined(GRAPHMINE_GAPBS_GENERATE)
  const auto n=args.at("n").to_number<std::uint64_t>();
  const auto degree=args.at("rmat_edge_factor").to_number<std::uint64_t>();
  if(!n || n>65536 || (n&(n-1)) || degree>INT32_MAX || degree>1000000/n)
    throw std::invalid_argument("GAPBS requires power-of-two n<=65536 and at most 1000000 draws");
  int scale=0;for(auto size=n;size>1;size>>=1)++scale;
  Generator<NodeID,NodeID> generator(scale,static_cast<int>(degree));
  const bool uniform = args.contains("uniform") && args.at("uniform").as_bool();
  const auto generated = generator.GenerateEL(uniform);
  json::array edges;
  for(const auto& edge:generated)edges.push_back(json::array{edge.u,edge.v});
  return {{"edges",std::move(edges)}, {"uniform",uniform}};
#elif defined(GRAPHMINE_GAPBS_SSSP)
  auto graph = input_graph<WNode>(request);
  const auto source = args.at("source").to_number<NodeID>();
  if (source < 0 || source >= graph.num_nodes()) throw std::invalid_argument("Invalid source");
  pvector<WeightT> values(graph.num_nodes(), kDistInf);
  // Upstream's frontier allocation needs at least one edge. This is the
  // empty-edge base case, with no substitute search implementation.
  if (graph.num_edges_directed()) values = DeltaStep(graph, source, 1);
  else values[source] = 0;
  json::array distances;
  for (auto value : values) distances.push_back(value == kDistInf ? json::value(nullptr) : json::value(value));
  return {{"values", distances}};
#else
  auto graph = input_graph<NodeID>(request);
#if defined(GRAPHMINE_GAPBS_BFS)
  const auto source = args.at("source").to_number<NodeID>();
  if (source < 0 || source >= graph.num_nodes()) throw std::invalid_argument("Invalid source");
  auto values = DOBFS(graph, source);
  json::array parents;
  for (auto value : values) parents.push_back(value);
  return {{"values", parents}};
#elif defined(GRAPHMINE_GAPBS_CC_SV)
  json::array labels;
  if (graph.num_nodes()) for (auto value : ShiloachVishkin(graph)) labels.push_back(value);
  return {{"values", labels}};
#elif defined(GRAPHMINE_GAPBS_CC)
  json::array labels;
  if (graph.num_nodes()) for (auto value : Afforest(graph)) labels.push_back(value);
  return {{"values", labels}};
#elif defined(GRAPHMINE_GAPBS_BC)
  const NodeID n = graph.num_nodes();
  if (n < 1 || n > gapbs_bc_limit) throw std::invalid_argument("GAPBS Brandes needs 1..64 vertices");
  std::vector<double> total(n);
  std::uint64_t sources = 0;
  std::uint64_t expected_mass = 0;
  for (NodeID root = 0; root < n; ++root) {
    // A sink contributes no interior paths. Calling Brandes here would
    // divide every score by zero in its final normalization.
    if (!graph.out_degree(root)) continue;
    ++sources;
    SourcePicker<Graph> picker(graph, root);
    const auto normalized = Brandes(graph, picker, 1);
    if (normalized[root] != 1.0f)
      throw std::runtime_error("GAPBS failed to normalize at the source");

    // The source dependency is exactly the number of reachable non-source
    // targets. Recover this scale using the original PBFS level boundaries.
    pvector<CountT> paths(n, 0);
    Bitmap successors(graph.num_edges_directed());
    successors.reset();
    std::vector<SlidingQueue<NodeID>::iterator> boundaries;
    SlidingQueue<NodeID> queue(n);
    PBFS(graph, root, paths, successors, boundaries, queue);
    if (boundaries.size() < 4 || boundaries[1] != boundaries[0] ||
        boundaries[2] - boundaries[1] != 1)
      throw std::runtime_error("Unexpected GAPBS level boundaries");
    const auto targets = boundaries.back() - boundaries.front() - 1;
    if (targets <= 0 || targets >= n) throw std::runtime_error("Invalid GAPBS reachability");
    // Level d starts at boundaries[d+1]. Each shortest path of length d
    // contributes d-1 in total across all interior vertices, even with ties.
    std::uint64_t mass = 0;
    for (std::size_t i = 3; i+1 < boundaries.size(); ++i)
      mass += (i-2) * (boundaries[i+1]-boundaries[i]);
    double observed = 0;
    for (NodeID v = 0; v < n; ++v) {
      if (v == root) continue;
      const auto value = static_cast<double>(normalized[v]) * targets;
      if (!std::isfinite(value) || value < 0 || value > targets-1 + 1.e-5 * targets ||
          (!paths[v] && value != 0))
        throw std::runtime_error("Unexpected GAPBS source dependency");
      total[v] += value;
      observed += value;
    }
    if (std::abs(observed - mass) > 1.e-5 * std::max(1.0, static_cast<double>(mass)))
      throw std::runtime_error("GAPBS source dependency mass mismatch");
    expected_mass += mass;
  }
  json::array scores;
  for (auto value : total) scores.push_back(value);
  return {{"values", scores}, {"nonempty_sources", sources}, {"interior_mass", expected_mass}};
#elif defined(GRAPHMINE_GAPBS_TC)
  return {{"count", OrderedCount(graph)}};
#elif defined(GRAPHMINE_GAPBS_PR)
  json::array scores;
  if (graph.num_nodes()) {
    const auto iterations=args.at("max_iterations").to_number<int>();
    const auto tolerance=args.at("tolerance").to_number<double>();
    for (auto value : PageRankPullGS(graph, iterations, tolerance)) scores.push_back(value);
  }
  return {{"values", scores}};
#endif
#endif
}
}
int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", gapbs_protocol_version}, {"source_commit", gapbs_source_commit}};
  try {
    std::ifstream input(argv[1]); if (!input) throw std::runtime_error("Cannot read GAPBS request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object()); response["ok"] = true;
  } catch (const std::bad_alloc&) { response["ok"]=false; response["error_code"]="resource_limit"; response["error"]="GAPBS allocation failed";
  } catch (const std::invalid_argument& error) { response["ok"]=false; response["error_code"]="unsupported_input"; response["error"]=error.what();
  } catch (const std::exception& error) { response["ok"]=false; response["error_code"]="backend_failure"; response["error"]=error.what(); }
  std::ofstream output(argv[2]); output << json::serialize(response); return output ? 0 : 2;
}
