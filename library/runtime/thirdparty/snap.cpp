#include <cmath>
#include <fstream>
#include <set>

#include "family_util.hpp"
#include "extension_worker.hpp"
#include "snap.hpp"

namespace graphmine::runtime {
bool snap_compiled() noexcept { return true; }

json::object snap_bigclam(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"method", "k", "community_count", "minimum_community_size", "include_unassigned_vertices"},
         {"method", "community_count"});
  if (string(args.at("method"), "method") != "bigclam" || (args.contains("k") && !args.at("k").is_null()))
    throw Failure("unsupported_input", "SNAP requires method=bigclam and community_count instead of k");
  const auto rank = natural(args, "community_count", 0, 1);
  const auto minimum = natural(args, "minimum_community_size", 1, 1);
  const bool unassigned = boolean(args, "include_unassigned_vertices", true);
  const auto n = graph.vertex_count();
  if (graph.directed() || n < 3 || n > 512 || graph.edge_count() > 10000 || rank > 32 || rank > n)
    throw Failure("unsupported_input", "BigCLAM needs 3..512 undirected vertices, up to 10000 edges and 1..min(n,32) factors");
  std::set<std::pair<VertexIndex, VertexIndex>> edges;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u != v) edges.insert(std::minmax(u, v));
  }
  if (edges.empty()) throw Failure("unsupported_input", "BigCLAM needs at least one non-loop edge");
  work.tick_product({n, rank});
  work.output(n * rank);
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "graph", response = temp.path / "memberships";
  constexpr char pin[] = "6924a035aabd1ce0a547b94e995e142f29eb5040";
  {
    std::ofstream input(request);
    input << pin << ' ' << n << ' ' << edges.size() << ' ' << rank << '\n';
    for (const auto& [u, v] : edges) input << u << ' ' << v << '\n';
    input.close();
    if (!input) throw Failure("backend_failure", "Cannot write SNAP request");
  }
  extension_worker::invoke("snap", reinterpret_cast<const void*>(&snap_compiled),
                           request, response, temp, work);
  std::error_code error;
  if (std::filesystem::file_size(response, error) > 256 + 48 * n * rank || error)
    throw Failure("backend_failure", "Missing or oversized SNAP result");
  std::ifstream input(response);
  std::string digest;
  std::size_t vertices, factors, steps, count;
  double likelihood;
  if (!(input >> digest >> vertices >> factors >> steps >> likelihood >> count) ||
      digest != pin || vertices != n || factors != rank || !steps || steps > n * 1000 ||
      !std::isfinite(likelihood) || count > rank)
    throw Failure("backend_failure", "Invalid BigCLAM fit");

  const double threshold = std::sqrt(2.0 * edges.size() / n / n);
  json::array strengths;
  std::vector<Vertices> selected(rank);
  for (VertexIndex u = 0; u < n; ++u) {
    json::array values;
    for (std::size_t c = 0; c < rank; ++c) {
      double value;
      if (!(input >> value) || !std::isfinite(value) || value < 0)
        throw Failure("backend_failure", "Invalid BigCLAM affiliation strength");
      values.push_back(value);
      if (value >= threshold) selected[c].push_back(u);
    }
    strengths.push_back(json::object{{"vertex", id_json(graph.external_id(u))}, {"values", std::move(values)}});
  }

  // Read GetCmtyVV directly. Verify its original size-three threshold against
  // the fitted matrix without changing SNAP's factor ordering or tie behavior.
  std::multiset<Vertices> expected;
  for (const auto& group : selected) if (group.size() >= 3) expected.insert(group);
  json::array rows;
  std::vector<bool> assigned(n);
  std::size_t items = n * rank;
  for (std::size_t i = 0; i < count; ++i) {
    std::size_t size;
    if (!(input >> size) || size < 3 || size > n)
      throw Failure("backend_failure", "Invalid BigCLAM group size");
    Vertices group(size);
    for (auto& u : group) {
      if (!(input >> u) || u >= n) throw Failure("backend_failure", "Unknown SNAP vertex");
      assigned[u] = true;
    }
    std::sort(group.begin(), group.end());
    auto it = expected.find(group);
    if (it == expected.end()) throw Failure("backend_failure", "SNAP membership disagrees with strengths");
    expected.erase(it);
    if (size >= minimum) {
      items += 1 + size;
      rows.push_back(json::object{{"group", rows.size()}, {"vertices", ids(graph, group)}, {"size", size}});
    }
  }
  if (input >> digest || !expected.empty()) throw Failure("backend_failure", "Incomplete SNAP communities");
  json::object data{{"groups", rows}, {"count", rows.size()}, {"affiliations", std::move(strengths)},
                    {"training_summary", {{"community_count", rank}, {"seed", 10}, {"coordinate_steps", steps},
                                          {"membership_threshold", threshold}, {"minimum_members", 3},
                                          {"snap_likelihood", likelihood}, {"convergence_certified", false}}}};
  if (unassigned) {
    Vertices remaining;
    for (VertexIndex u = 0; u < n; ++u) if (!assigned[u]) remaining.push_back(u);
    items += remaining.size();
    data["unassigned_vertices"] = ids(graph, remaining);
  }
  work.output(items);
  auto result = output({{"method", "bigclam"}, {"community_count", rank},
                        {"minimum_community_size", minimum}, {"include_unassigned_vertices", unassigned}},
                       data, {{"groups", result_port("vertex_groups", rows)}}, true, "learned_estimate");
  result["diagnostics"] = json::object{{"method", "TAGMFast::MLEGradAscent"},
                                      {"simple_edges", edges.size()}, {"groups_before_filter", count}};
  return result;
}
}  // namespace graphmine::runtime
