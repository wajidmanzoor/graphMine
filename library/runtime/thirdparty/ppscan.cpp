#include <algorithm>
#include <cmath>
#include <fstream>
#include <map>
#include <set>
#include "family_util.hpp"
#include "extension_worker.hpp"
#include "ppscan.hpp"

namespace graphmine::runtime {
bool ppscan_compiled() noexcept { return true; }

namespace {
// ppSCAN uses an integer cutoff. GBBS compares a rounded float to a float.
// Check the two adjacent integer counts at that cutoff for each degree pair.
// Comparing degrees only needs no neighborhood intersection or clustering.
void check_cutoff(std::uint64_t a, std::uint64_t b, int hundredths, float epsilon) {
  const auto target = a * b * hundredths * hundredths;
  auto cutoff = static_cast<std::uint64_t>(std::sqrt(static_cast<double>(target)) / 100);
  if (cutoff * cutoff * 10000 < target) ++cutoff;
  const auto norm = std::sqrt(static_cast<double>(a)) * std::sqrt(static_cast<double>(b));
  if ((cutoff <= std::min(a, b) && static_cast<float>(cutoff / norm) < epsilon) ||
      (cutoff > 2 && cutoff - 1 <= std::min(a, b) && static_cast<float>((cutoff - 1) / norm) >= epsilon))
    throw Failure("unsupported_input", "ppSCAN and float32 thresholds differ at these degrees");
}
}  // namespace

json::object ppscan(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"mu", "epsilon"});
  const auto mu = natural(args, "mu", 2, 1);
  const double epsilon = args.contains("epsilon") ? number(args.at("epsilon"), "epsilon") : 0.7;
  require(!graph.directed(), "SCAN requires undirected input");
  require(mu <= 4096 && epsilon > 0 && epsilon <= 1, "SCAN requires mu in [1,4096] and epsilon in (0,1]");
  const int hundredths = static_cast<int>(std::round(epsilon * 100));
  if (hundredths < 1 || epsilon != hundredths / 100.0)
    throw Failure("unsupported_input", "ppSCAN supports thresholds in hundredths from 0.01 to 1");
  const auto n = graph.vertex_count();
  if (n < 1 || n > 4096) throw Failure("unsupported_input", "ppSCAN requires 1..4096 vertices");
  const auto adj = adjacency(graph, work);
  std::vector<std::pair<int, int>> edges;
  for (VertexIndex u = 0; u < n; ++u) {
    for (auto v : adj[u]) if (u < v) {
      work.tick();
      if (edges.size() >= 131072) throw Failure("unsupported_input", "ppSCAN supports 131072 simple edges");
      check_cutoff(adj[u].size() + 1, adj[v].size() + 1, hundredths, static_cast<float>(epsilon));
      edges.emplace_back(u, v);
    }
  }
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "input", response = temp.path / "memberships";
  {
    std::ofstream file(request);
    file << n << ' ' << edges.size() << ' ' << mu << ' ' << hundredths << '\n';
    for (auto [u, v] : edges) file << u << ' ' << v << '\n';
    if (!file.flush()) throw Failure("backend_failure", "Cannot write ppSCAN request");
  }
  extension_worker::invoke("ppscan", reinterpret_cast<const void*>(&ppscan_compiled),
                           request, response, temp, work);
  std::ifstream in(response);
  std::string token;
  if (!(in >> token) || token != "691b39309da1c6b5df46b264b5a300a35d644f70")
    throw Failure("backend_failure", "Invalid ppSCAN solver identity");
  std::vector<std::set<VertexIndex>> labels(n);
  std::vector<bool> cores(n);
  while (in >> token && token != "end") {
    work.tick();
    VertexIndex v, root;
    if ((token != "c" && token != "n") || !(in >> v >> root) || v >= n || root >= n ||
        cores[v] || (token == "c" && !labels[v].empty()) || !labels[v].insert(root).second)
      throw Failure("correctness_mismatch", "Invalid ppSCAN membership");
    if (token == "c") {
      if (root > v || adj[v].size() + 1 < mu)
        throw Failure("correctness_mismatch", "Invalid ppSCAN core");
      cores[v] = true;
    }
  }
  if (token != "end" || (in >> token)) throw Failure("backend_failure", "Incomplete ppSCAN response");

  json::array groups, membership, unassigned;
  std::map<VertexIndex, json::array> clusters;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    if (mu == 1 && !cores[v]) throw Failure("correctness_mismatch", "Missing ppSCAN singleton core");
    auto id = id_json(graph.external_id(v));
    json::array roots;
    for (auto root : labels[v]) {
      if (!cores[root] || !labels[root].count(root))
        throw Failure("correctness_mismatch", "ppSCAN cluster lacks its representative core");
      roots.push_back(id_json(graph.external_id(root)));
      clusters[root].push_back(id);
    }
    if (roots.empty()) unassigned.push_back(id);
    membership.push_back(json::object{{"vertex", id}, {"clusters", roots}});
  }
  for (const auto& [root, members] : clusters)
    groups.push_back(json::object{{"cluster", id_json(graph.external_id(root))}, {"vertices", members}});
  work.output(membership.size() + groups.size() + unassigned.size());
  auto result = output({{"mu", mu}, {"epsilon", epsilon}},
                       {{"groups", groups}, {"membership", membership}, {"unassigned", unassigned}},
                       {{"groups", result_port("vertex_groups", groups)},
                        {"membership", result_port("table", membership)},
                        {"unassigned", result_port("vertex_set", unassigned)}}, true, "numerical");
  result["diagnostics"] = json::object{{"solver", "ppSCAN Graph::pSCAN"}, {"minimum_neighbors", mu - 1},
                                        {"integer_cutoffs_checked", true}, {"pool_threads", 1}};
  return result;
}
}  // namespace graphmine::runtime
