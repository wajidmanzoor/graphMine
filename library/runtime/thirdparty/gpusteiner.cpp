#include <algorithm>
#include <fstream>
#include <limits>
#include <locale>
#include <numeric>
#include <queue>
#include <sstream>

#include "gpusteiner.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_gpusteiner;
bool gpusteiner_compiled() noexcept { return true; }

namespace {
using namespace family_util;
using Rows = std::vector<std::vector<std::pair<VertexIndex, int>>>;

// Independently certify the KMB upper bound with a terminal metric MST.
// We only consume the host cost. The selected edges must come from the worker.
long long metric_cost(const Rows& adj, const Vertices& terminals, Work& work) {
  const auto t = terminals.size();
  std::vector<int> key(t, wire::infinity);
  std::vector<bool> used(t);
  key[0] = 0;
  long long cost = 0;
  for (std::size_t step = 0; step < t; ++step) {
    std::size_t best = t;
    for (std::size_t i = 0; i < t; ++i)
      if (!used[i] && (best == t || key[i] < key[best])) best = i;
    if (best == t || key[best] == wire::infinity)
      throw Failure("unsupported_input", "gpuSteiner needs connected terminals");
    used[best] = true;
    cost += key[best];
    if (step + 1 == t) break;
    std::vector<int> dist(adj.size(), wire::infinity);
    using State = std::pair<int, VertexIndex>;
    std::priority_queue<State, std::vector<State>, std::greater<State>> queue;
    dist[terminals[best]] = 0;
    queue.emplace(0, terminals[best]);
    while (!queue.empty()) {
      const auto [base, u] = queue.top();
      queue.pop();
      if (dist[u] != base) continue;
      for (auto [v, w] : adj[u]) {
        work.tick();
        if (dist[v] > base + w) {
          dist[v] = base + w;
          queue.emplace(dist[v], v);
        }
      }
    }
    for (std::size_t i = 0; i < t; ++i) key[i] = std::min(key[i], dist[terminals[i]]);
  }
  return cost;
}

[[noreturn]] void invalid() {
  throw Failure("backend_failure", "Invalid gpuSteiner edge list, terminal coverage or cost");
}
}  // namespace

json::object gpusteiner(const Graph& graph, const json::object& args,
                        const std::vector<Vertices>& groups, const Vertices& required,
                        const std::vector<Edge>& edges, int device, Work& work) {
  using namespace family_util;
  if (!args.contains("solution_quality") || args.at("solution_quality") != "approximate" ||
      graph.vertex_count() > wire::max_vertices || edges.size() > wire::max_edges)
    throw Failure("unsupported_input", "gpuSteiner requires approximate quality, at most 8192 vertices and 65536 normalized edges");
  std::set<VertexIndex> demands(required.begin(), required.end());
  for (const auto& group : groups) {
    if (group.size() != 1) throw Failure("unsupported_input", "gpuSteiner needs singleton groups");
    demands.insert(group.front());
  }
  if (demands.size() < 2 || demands.size() > wire::max_terminals)
    throw Failure("unsupported_input", "gpuSteiner requires 2..64 distinct terminals");
  Vertices terminals(demands.begin(), demands.end());
  Rows adj(graph.vertex_count());
  using Pair = std::pair<VertexIndex, VertexIndex>;
  std::map<Pair, const Edge*> original;
  for (const auto& e : edges) {
    work.tick();
    if (e.weight <= 0 || denominator(e.weight) != 1 || e.weight >= wire::infinity)
      throw Failure("unsupported_input", "gpuSteiner requires positive integer weights below 100000000");
    const auto weight = e.weight.convert_to<int>();
    adj[e.u].emplace_back(e.v, weight);
    adj[e.v].emplace_back(e.u, weight);
    original.emplace(std::minmax(e.u, e.v), &e);
  }
  // The original reader advances its source cursor one row at a time and
  // assumes a nonempty row for every vertex. Keep only the terminal component.
  std::vector<bool> seen(adj.size());
  Vertices component{terminals[0]};
  seen[terminals[0]] = true;
  long long sum = 0;
  std::size_t arcs = 0;
  for (std::size_t i = 0; i < component.size(); ++i) {
    const auto u = component[i];
    for (auto [v, w] : adj[u]) {
      work.tick();
      if (u < v) sum += w;
      ++arcs;
      if (!seen[v]) {
        seen[v] = true;
        component.push_back(v);
      }
    }
  }
  for (const auto v : terminals)
    if (!seen[v]) throw Failure("unsupported_input", "gpuSteiner needs connected terminals");
  if (sum >= wire::infinity || sum * static_cast<long long>(terminals.size() - 1) > std::numeric_limits<int>::max())
    throw Failure("unsupported_input", "gpuSteiner component exceeds the exact CUDA MST integer range");
  const auto bound = metric_cost(adj, terminals, work);
  const auto n = component.size();
  std::sort(component.begin(), component.end());
  Vertices dense(adj.size());
  for (std::size_t i = 0; i < n; ++i) dense[component[i]] = i;
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << n << '\n';
    std::size_t offset = 0;
    for (auto u : component) {
      out << offset << ' ' << adj[u].size() << '\n';
      offset += adj[u].size();
    }
    out << "0\n" << arcs << '\n';
    for (auto u : component)
      for (const auto& [v, weight] : adj[u]) out << dense[v] << ' ' << weight << '\n';
    out << terminals.size() << '\n';
    for (auto v : terminals) out << dense[v] << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write gpuSteiner request");
  }
  invoke_gpu_worker("gpusteiner", gpusteiner_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string line;
  const auto header = "sCount:2 terminalSize:" + std::to_string(terminals.size()) +
                      " n:" + std::to_string(n) + " m:" + std::to_string(arcs);
  if (!std::getline(in, line) || line != wire::pin || !std::getline(in, line) || line != header) invalid();
  Vertices parent(adj.size());
  std::iota(parent.begin(), parent.end(), 0);
  const auto root = [&](VertexIndex x) {
    while (parent[x] != x) {
      parent[x] = parent[parent[x]];
      x = parent[x];
    }
    return x;
  };
  std::set<VertexIndex> used;
  std::vector<std::size_t> chosen;
  long long reported = -1, total = 0;
  while (std::getline(in, line)) {
    work.tick();
    std::istringstream row(line);
    row.imbue(std::locale::classic());
    if (line.rfind("VALUE ", 0) == 0) {
      std::string tag;
      char separator;
      if (!(row >> tag >> reported >> separator) || separator != ',' || reported != total)
        invalid();
      break;
    }
    std::size_t i, j;
    std::string extra;
    if (!(row >> i >> j) || row >> extra || i < 1 || i > n || j < 1 || j > n) invalid();
    const auto u = component[i - 1], v = component[j - 1];
    const auto found = original.find(std::minmax(u, v));
    const auto a = root(u), b = root(v);
    if (a == b || found == original.end()) invalid();
    parent[b] = a;
    used.insert(u);
    used.insert(v);
    total += found->second->weight.convert_to<int>();
    chosen.push_back(found->second->original);
  }
  if (reported != total || total > bound || used.size() != chosen.size() + 1 ||
      in >> line || !in.eof()) invalid();
  for (auto v : terminals)
    if (!used.count(v) || root(v) != root(terminals.front())) invalid();
  std::sort(chosen.begin(), chosen.end());
  json::array tree_edges, representatives;
  for (const auto index : chosen) tree_edges.push_back(id_json(graph.canonical().edges[index].id));
  for (std::size_t i = 0; i < groups.size(); ++i)
    representatives.push_back(json::object{{"group", i}, {"vertex", id_json(graph.external_id(groups[i].front()))}});
  work.output(used.size() + chosen.size() + groups.size());
  const auto nodes = ids(graph, Vertices(used.begin(), used.end()));
  json::object data{{"feasible", true}, {"optimal", false}, {"tree_weight_fraction", std::to_string(total)},
                    {"tree_edges", tree_edges}, {"selected_vertices", nodes},
                    {"group_representatives", representatives}};
  exact_field(data, "tree_weight", Exact(total));
  json::object resolved{{"groups", args.at("groups")}, {"solution_quality", "approximate"},
                        {"required_vertices", args.contains("required_vertices")
                            ? args.at("required_vertices") : json::value(nullptr)}};
  auto result = output(resolved, data, {{"vertices", result_port("vertex_set", nodes)},
                       {"edges", result_port("edge_set", tree_edges)}}, true, "approximate");
  result["diagnostics"] = json::object{{"solver", "gpuSteiner KMBAlgo"}, {"terminal_count", terminals.size()},
      {"tree_and_group_coverage_checked", true}, {"terminal_metric_mst_weight", bound},
      {"approximation_factor_upper_bound", 2.0 - 2.0 / terminals.size()}, {"optimality_claimed", false}};
  return result;
}
}  // namespace graphmine::runtime
