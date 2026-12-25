#include <algorithm>
#include <fstream>
#include <locale>
#include <numeric>
#include <sstream>
#include "signed_gpu.hpp"
#include "isolated_gpu.hpp"

namespace graphmine::runtime {
bool graphbplus_compiled() noexcept { return GRAPHMINE_GRAPHBPLUS_ENABLED; }
bool ecl_sgb_compiled() noexcept { return GRAPHMINE_ECL_SGB_ENABLED; }

namespace {
using family_util::Vertices;
using Pair = std::pair<VertexIndex, VertexIndex>;
using Signs = std::map<Pair, bool>;
[[noreturn]] void bad_edges() {
  throw Failure("backend_failure", "Signed GPU response failed the single-tree certificate");
}

Signs connected_input(const SignedInput& edges, std::size_t n, Work& work) {
  // Both upstream readers keep only the largest connected component. Positive
  // bridges join components without introducing a cycle or constraining their
  // relative orientation after removal. They are never included in the score.
  Vertices parent(n);
  std::iota(parent.begin(), parent.end(), 0);
  auto root = [&](VertexIndex u) {
    while (u != parent[u]) u = parent[u] = parent[parent[u]];
    return u;
  };
  Signs input;
  for (const auto& [key, edge] : edges) {
    const auto u = root(edge.u), v = root(edge.v);
    parent[std::max(u, v)] = std::min(u, v);
    input.emplace(key, edge.negative);
    work.tick();
  }
  VertexIndex last = 0;
  for (VertexIndex v = 1; v < n; ++v)
    if (parent[v] == v) {
      input.emplace(Pair{last, v}, false);
      last = v;
    }
  return input;
}

std::vector<int> decode(std::istream& csv, const Signs& input, std::size_t n, Work& work) {
  std::string line;
  if (!std::getline(csv, line) ||
      line != "source node ID, destination node ID, percentage edge was in tree, percentage edge was negative")
    bad_edges();
  Signs returned;
  std::vector<std::vector<std::pair<VertexIndex, bool>>> tree(n);
  std::size_t tree_edges = 0;
  while (std::getline(csv, line)) {
    work.tick();
    std::istringstream row(line);
    row.imbue(std::locale::classic());
    int u, v;
    char a, b, c;
    double in_tree, negative;
    if (!(row >> u >> a >> v >> b >> in_tree >> c >> negative) || !(row >> std::ws).eof() ||
        a != ',' || b != ',' || c != ',' || u < 0 || v < 0 || u == v ||
        (in_tree != 0 && in_tree != 100) || (negative != 0 && negative != 100))
      bad_edges();
    const Pair key = std::minmax(u, v);
    const bool sign = negative == 100;
    const auto it = input.find(key);
    if (it == input.end() || !returned.emplace(key, sign).second) bad_edges();
    if (in_tree == 100) {
      if (sign != it->second) bad_edges();
      ++tree_edges;
      tree[u].emplace_back(v, sign);
      tree[v].emplace_back(u, sign);
    }
  }
  if (!csv.eof() || returned.size() != input.size() || tree_edges + 1 != n) bad_edges();
  // Tree signs fix each faction relative to the first vertex. Verify every
  // returned sign, including non-tree edges whose signs the GPU changed.
  std::vector<int> parts(n, -1);
  parts[0] = 0;
  Vertices order{0};
  for (std::size_t i = 0; i < order.size(); ++i) {
    const auto u = order[i];
    for (const auto& [v, sign] : tree[u])
      if (parts[v] == -1) {
        parts[v] = parts[u] ^ sign;
        order.push_back(v);
      }
  }
  if (order.size() != n) bad_edges();
  for (const auto& [key, sign] : returned) {
    if ((parts[key.first] != parts[key.second]) != sign) bad_edges();
    work.tick();
  }
  return parts;
}
}  // namespace

std::vector<int> signed_gpu_partition(const SignedInput& edges, std::size_t n,
                                      const std::string& backend, int device, Work& work) {
  using namespace detail::isolated;
  const bool ecl = backend == "ecl-sgb";
  const auto compiled = ecl ? ecl_sgb_compiled : graphbplus_compiled;
  if (!compiled()) throw Failure("backend_unavailable", "Selected signed GPU worker was not built");
  if (n < 2 || n > 1024 || edges.size() > 65536)
    throw Failure("unsupported_input", "Signed GPU workers need 2..1024 vertices and at most 65536 edges");
  const auto input = connected_input(edges, n, work);
  if (input.size() > 65536)
    throw Failure("unsupported_input", "Signed GPU input with connecting bridges exceeds 65536 edges");
  TempDirectory temp;
  const auto request = temp.path / "input.csv", prefix = temp.path / "result";
  {
    std::ofstream out(request);
    out.imbue(std::locale::classic());
    out << "source,target,sign\n";
    for (const auto& [key, negative] : input)
      out << key.first << ',' << key.second << ',' << (negative ? -1 : 1) << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write signed GPU input");
  }
  invoke_gpu_worker(backend, compiled, device, temp, work, {request.string(), "1", prefix.string()});
  std::ifstream csv(prefix.string() + (ecl ? ".edge-out.csv" : ""));
  return decode(csv, input, n, work);
}
}  // namespace graphmine::runtime
