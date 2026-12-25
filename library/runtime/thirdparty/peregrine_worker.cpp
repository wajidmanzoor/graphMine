#include "peregrine_protocol.hpp"
#include <fstream>
#include <iostream>
#include <vector>
#include "Peregrine.hh"

namespace pg = graphmine_peregrine;
using Edge = std::pair<std::uint32_t, std::uint32_t>;
using Edges = std::vector<Edge>;

namespace {
Edges read_simple(std::istream& in, unsigned n) {
  std::vector<bool> incident(n + 1);
  unsigned m;
  if (!(in >> m) || m < 1 || m > n * (n - 1) / 2) return {};
  Edges edges(m);
  Edge previous{};
  for (auto& e : edges) {
    auto& [u, v] = e;
    if (!(in >> u >> v) || !u || u >= v || v > n || e <= previous) return {};
    incident[u] = incident[v] = true;
    previous = e;
  }
  if (std::find(incident.begin() + 1, incident.end(), false) != incident.end()) return {};
  return edges;
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  unsigned n, k;
  int induced;
  std::uint64_t limit;
  std::string pin, extra;
  if (!(in >> pin >> n >> k >> induced >> limit) || pin != pg::pin ||
      n == 1 || n > pg::max_active || k < pg::min_pattern || k > pg::max_pattern ||
      (induced != 0 && induced != 1) || limit > pg::max_list) return 2;
  Edges data;
  if (n) {
    data = read_simple(in, n);
    if (data.empty()) return 2;
  } else {
    unsigned m;
    if (!(in >> m) || m) return 2;
  }
  const auto query = read_simple(in, k);
  if (query.empty() || in >> extra) return 2;

  using namespace Peregrine;
  DataGraph graph{SmallGraph(data)};
  SmallGraph pattern(query);
  if (induced)
    for (unsigned u = 1; u < k; ++u)
      for (unsigned v = u + 1; v <= k; ++v)
        if (!std::binary_search(query.begin(), query.end(), Edge{u, v})) pattern.add_anti_edge(u, v);
  graph.set_rbi(pattern);
  graph.set_known_labels(std::vector<SmallGraph>{pattern});
  Context::task_ctr = 0;
  std::vector<std::vector<std::uint32_t>> scratch(k + 2);
  for (auto& row : scratch) row.reserve(10000);
  std::uint64_t count = 0;
  std::vector<std::vector<std::uint32_t>> matches;
  auto observe = [&](const CompleteMatch& result) {
    ++count;
    if (count <= limit) matches.push_back(result.mapping);
  };
  // The same unlabelled Matcher path as the upstream enumeration app.
  // A single synchronous caller owns task_ctr and the callback state.
  struct {} handle;
  if (graph.rbi.has_anti_edges())
    match_loop<Graph::UNLABELLED, true, false, AT_THE_END, UNSTOPPABLE>(
        {}, &graph, observe, scratch, handle);
  else
    match_loop<Graph::UNLABELLED, false, false, AT_THE_END, UNSTOPPABLE>(
        {}, &graph, observe, scratch, handle);

  std::ofstream out(argv[2]);
  out << pg::pin << ' ' << count << ' ' << matches.size() << '\n';
  for (const auto& match : matches) {
    if (match.size() != k) return 3;
    for (std::size_t i = 0; i < match.size(); ++i) out << (i ? " " : "") << match[i];
    out << '\n';
  }
  return out.flush() ? 0 : 3;
} catch (const std::exception& err) {
  std::cerr << "Peregrine worker failed. " << err.what() << '\n';
  return 1;
}
