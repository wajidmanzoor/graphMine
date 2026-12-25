// This worker includes the original benchmark in one sequential translation unit.
#include <algorithm>
#include <climits>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>

#include "ligra_luby_protocol.hpp"
#define main ligra_luby_unused_main
#include "ligra.h"
#undef main

namespace {
std::vector<int> result;
int iterations = 0;

template<class T>
void release(T* values, std::string_view name, std::size_t n, int rounds) {
  if (name == "inMis") {
    result.assign(values, values + n);
    iterations = rounds;
  }
  std::free(values);
}
}  // namespace

// Only the application sees these wrappers. The original two calls discard
// their returned vertex subsets. Release each temporary after its call and
// capture the final membership array immediately before its original free.
#define edgeMap(...) (edgeMap(__VA_ARGS__).del())
#define free(values) release(values, #values, n, round)
#include "../apps/Luby.C"
#undef free
#undef edgeMap

namespace wire = graphmine_ligra_luby;
static_assert(CHAR_BIT == 8 && sizeof(int) == 4 && sizeof(bool) == 1 && (-1 >> 1) == -1);
static_assert(UINT_MAX == UINT32_MAX);

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::size_t n, arcs;
  unsigned version;
  std::uint64_t seed;
  std::string pin, extra;
  if (!(in >> version >> pin >> n >> arcs >> seed) || version != wire::version || pin != wire::pin ||
      n < 2 || n > wire::max_vertices || !arcs || arcs > 2 * wire::max_edges || arcs % 2 ||
      seed > UINT32_MAX) return 3;
  std::vector<std::vector<uintE>> rows(n);
  std::vector<symmetricVertex> vertices;
  vertices.reserve(n);
  std::size_t remaining = arcs;
  for (uintE u = 0; u < n; ++u) {
    std::size_t degree;
    if (!(in >> degree) || degree >= n || degree > remaining) return 4;
    remaining -= degree;
    auto& row = rows[u];
    row.reserve(degree);
    for (std::size_t i = 0; i < degree; ++i) {
      uintE v;
      if (!(in >> v) || v >= n || v == u || (!row.empty() && row.back() >= v)) return 5;
      row.push_back(v);
    }
    vertices.emplace_back(row.data(), degree);
  }
  if (remaining || in >> extra) return 6;
  for (uintE u = 0; u < n; ++u)
    for (auto v : rows[u])
      if (!std::binary_search(rows[v].begin(), rows[v].end(), u)) return 7;
  graph<symmetricVertex> input(vertices.data(), n, arcs, nullptr, nullptr);
  std::srand(static_cast<unsigned>(seed));
  Compute(input, commandLine(1, argv));
  if (result.size() != n || iterations <= 0 || static_cast<std::size_t>(iterations) > n) return 8;
  std::ofstream out(argv[2]);
  out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << seed << ' ' << iterations << '\n';
  for (int flag : result) out << flag << '\n';
  out.close();
  return out ? 0 : 9;
} catch (...) {
  return 10;
}
