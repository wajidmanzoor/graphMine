#include "bootcmatchg.hpp"
#include "isolated_gpu.hpp"
#include <cmath>
#include <fstream>
#include <map>

namespace graphmine::runtime {
bool bootcmatchg_compiled() noexcept { return true; }

std::vector<std::size_t> bootcmatchg_matching(std::size_t n, const MatchingEdges& edges,
                                              int device, Work& work) {
  namespace wire = graphmine_bootcmatchg;
  if (n > wire::max_vertices || edges.empty() || edges.size() > wire::max_edges)
    throw Failure("unsupported_input", "BootCMatchG needs <=4096 vertices and 1..65536 simple edges");
  std::vector<std::map<int, std::size_t>> rows(n);
  for (std::size_t i = 0; i < edges.size(); ++i) {
    work.tick();
    const auto& edge = edges[i];
    rows[edge.u].emplace(edge.v, i);
    rows[edge.v].emplace(edge.u, i);
  }
  std::vector<int> offsets{0}, columns;
  std::vector<double> weights;
  for (const auto& row : rows) {
    for (const auto& [v, i] : row) {
      const auto weight = edges[i].value.convert_to<double>();
      if (!std::isfinite(weight) || weight < 0 || Exact(weight) != edges[i].value)
        throw Failure("unsupported_input", "BootCMatchG requires nonnegative binary64 edge weights");
      columns.push_back(v);
      weights.push_back(weight);
    }
    offsets.push_back(static_cast<int>(columns.size()));
  }
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request", std::ios::binary);
    const int size[] = {static_cast<int>(n), static_cast<int>(columns.size())};
    out.write(reinterpret_cast<const char*>(size), sizeof(size));
    out.write(reinterpret_cast<const char*>(offsets.data()), sizeof(int) * offsets.size());
    out.write(reinterpret_cast<const char*>(columns.data()), sizeof(int) * columns.size());
    out.write(reinterpret_cast<const char*>(weights.data()), sizeof(double) * weights.size());
    if (!out.flush()) throw Failure("backend_failure", "Could not write BootCMatchG request");
  }
  invoke_gpu_worker("bootcmatchg", bootcmatchg_compiled, device, temp, work);
  std::ifstream in(temp.path / "response", std::ios::binary);
  std::string pin;
  std::getline(in, pin);
  std::vector<int> partner(n);
  std::vector<double> offers(n);
  in.read(reinterpret_cast<char*>(partner.data()), sizeof(int) * n);
  in.read(reinterpret_cast<char*>(offers.data()), sizeof(double) * n);
  if (pin != wire::pin || !in || in.peek() != EOF)
    throw Failure("backend_failure", "Invalid BootCMatchG response");
  std::vector<std::size_t> chosen;
  std::vector<Exact> prices(n, 0);
  for (int u = 0; u < static_cast<int>(n); ++u) {
    work.tick();
    const auto v = partner[u];
    if (v == -1 && offers[u] == 0) continue;
    const auto it = rows[u].find(v);
    if (v < 0 || v >= static_cast<int>(n) || u == v || partner[v] != u || it == rows[u].end() ||
        !std::isfinite(offers[u]) || offers[u] <= 0 || Exact(offers[u]) != edges[it->second].value)
      throw Failure("correctness_mismatch", "Invalid BootCMatchG partner or accepted offer");
    prices[u] = edges[it->second].value;
    if (u < v) chosen.push_back(it->second);
  }
  // Vertex prices cover every original edge. Any matching uses each price
  // at most once, and their sum is twice the returned matching's weight.
  for (const auto& edge : edges) {
    work.tick();
    if (prices[edge.u] + prices[edge.v] < edge.value)
      throw Failure("correctness_mismatch", "BootCMatchG matching failed the half-approximation certificate");
  }
  return chosen;
}
}  // namespace graphmine::runtime
