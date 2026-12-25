#include <algorithm>
#include <cmath>
#include <numeric>
#include <tuple>
#include <fstream>
#include <locale>

#include "gardenia.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_gardenia;
bool gardenia_compiled() noexcept { return true; }

std::vector<double> gardenia_call(const WeightedGraph& graph, const std::string& op, VertexIndex source,
                                  int device, Work& work) {
  using namespace detail::isolated;
  const auto n = graph.rows.size();
  std::size_t m = 0;
  for (const auto& row : graph.rows) {
    if (op == "color" && row.size() >= wire::color_limit)
      throw Failure("unsupported_input", "GARDENIA coloring supports degrees up to 127");
    m += row.size();
  }
  if (n < 2 || n > wire::max_vertices || !m || m > wire::max_arcs)
    throw Failure("unsupported_input", "GARDENIA requires 2..2048 vertices and 1..131072 normalized arcs");
  work.tick(n + m);
  TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << wire::version << ' ' << wire::pin << ' ' << op << ' ' << n << ' ' << m << ' ' << source << '\n';
    for (VertexIndex u = 0; u < n; ++u) {
      out << graph.rows[u].size() << '\n';
      for (const auto& arc : graph.rows[u]) {
        const double w = arc.weight;
        if (!std::isfinite(w) || w < 1 || std::trunc(w) != w || w * n >= wire::unreachable ||
            (op != "sssp" && op != "mst" && w != 1) || u == arc.target)
          throw Failure("unsupported_input", "GARDENIA requires loop-free arcs and positive integer costs with n*max_cost < 1000000000");
        out << arc.target << ' ' << static_cast<int>(w) << '\n';
      }
    }
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot serialize GARDENIA graph");
  }
  invoke_gpu_worker("gardenia", gardenia_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int version;
  std::size_t count;
  std::string pin, operation, extra;
  if (!(in >> version >> pin >> operation >> count) || version != wire::version || pin != wire::pin ||
      operation != op || count != n) throw Failure("backend_failure", "Invalid GARDENIA response");
  std::vector<double> result(n);
  for (auto& value : result) {
    int raw;
    if (!(in >> raw) || raw < 0 || (op == "color" ? raw >= wire::color_limit : raw > wire::unreachable))
      throw Failure("correctness_mismatch", "Invalid GARDENIA label");
    value = raw == wire::unreachable ? -1 : raw;
  }
  if (in >> extra) throw Failure("backend_failure", "Unexpected GARDENIA result length");
  return result;
}

std::vector<std::pair<VertexIndex, VertexIndex>>
gardenia_forest(WeightedGraph graph, bool maximum, int device, Work& work) {
  const auto n = graph.rows.size();
  if (graph.directed || n < 2 || n > wire::max_mst_vertices)
    throw Failure("unsupported_input", "GARDENIA forests require 2..256 undirected vertices");
  // An edge's positive integer rank is both a unique handle and its priority
  // across every cut. Break ties by endpoint indices in canonical order.
  using Key = std::tuple<double, VertexIndex, VertexIndex>;
  std::vector<Key> keys;
  auto key = [maximum](VertexIndex u, const Arc& e) {
    return Key{maximum ? -e.weight : e.weight, std::min(u, e.target), std::max(u, e.target)};
  };
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& e : graph.rows[u])
      if (u < e.target) keys.push_back(key(u, e));
  std::sort(keys.begin(), keys.end());
  for (VertexIndex u = 0; u < n; ++u) {
    for (auto& e : graph.rows[u]) {
      const auto k = key(u, e);
      const auto i = std::lower_bound(keys.begin(), keys.end(), k);
      if (i == keys.end() || *i != k) throw Failure("backend_failure", "Asymmetric GARDENIA input");
      e.weight = 1 + (i - keys.begin());
    }
  }
  const auto result = gardenia_call(graph, "mst", 0, device, work);
  std::vector<bool> chosen(keys.size());
  std::vector<std::pair<VertexIndex, VertexIndex>> edges;
  for (double raw : result) {
    if (!raw) continue;
    if (raw < 1 || raw > keys.size() || chosen[static_cast<size_t>(raw) - 1])
      throw Failure("correctness_mismatch", "Unexpected GARDENIA edge rank");
    const auto i = static_cast<size_t>(raw) - 1;
    chosen[i] = true;
    edges.emplace_back(std::get<1>(keys[i]), std::get<2>(keys[i]));
  }

  // Certify the GPU witness. Every omitted edge must close a cycle of
  // strictly better selected ranks. Never add a missing edge on the host.
  std::vector<VertexIndex> parent(n);
  std::iota(parent.begin(), parent.end(), 0);
  auto root = [&](VertexIndex u) {
    while (parent[u] != u) {
      parent[u] = parent[parent[u]];
      u = parent[u];
    }
    return u;
  };
  for (size_t i = 0; i < keys.size(); ++i) {
    work.tick();
    const auto u = root(std::get<1>(keys[i])), v = root(std::get<2>(keys[i]));
    if (chosen[i] != (u != v))
      throw Failure("correctness_mismatch", "GARDENIA forest failed the cycle certificate");
    if (chosen[i]) parent[u] = v;
  }
  return edges;
}
}  // namespace graphmine::runtime
