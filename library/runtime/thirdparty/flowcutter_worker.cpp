#include <fstream>
#include <random>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

// Use the PACE routines directly. Do not enter the competition driver's
// global signal handlers or its unbounded search for improved partitions.
#define main flowcutter_competition_main
#include "pace.cpp"
#undef main

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, mode, extra;
  int n, m;
  if (!(in >> pin >> mode >> n >> m) || pin != "7f94541b0119284ea9322d528cef420e041539b6" ||
      n < 0 || n > 512 || m < 0 || m > 10000) return 3;
  const int size = std::max(1, n);
  ArrayIDIDFunc from(2 * m, size), to(2 * m, size), identity(size, size);
  for (int i = 0; i < size; ++i) identity[i] = i;
  std::set<std::pair<int, int>> arcs;
  std::pair<int, int> previous{-1, -1};
  for (int i = 0; i < 2 * m; ++i) {
    int u, v;
    if (!(in >> u >> v) || u < 0 || v < 0 || u >= n || v >= n || u == v ||
        std::make_pair(u, v) <= previous) return 4;
    from[i] = u;
    to[i] = v;
    previous = {u, v};
    arcs.insert(previous);
  }
  if (in >> extra) return 5;
  for (const auto& e : arcs)
    if (!arcs.count({e.second, e.first})) return 6;

  std::ofstream out(argv[2]);
  out << pin << ' ' << mode << '\n';
  if (mode == "flowcutter") {
    // One full round using the first node_min_expansion balance from pace.cpp.
    flow_cutter::Config config;
    config.cutter_count = 1;
    config.random_seed = 1;
    config.min_small_side_size = 0.2;
    config.max_cut_size = 10000;
    config.separator_selection = flow_cutter::Config::SeparatorSelection::node_min_expansion;
    std::vector<Cell> best;
    auto save = [&](const std::vector<Cell>& cells, bool) { best = cells; };
    compute_multilevel_partition(from, to, flow_cutter::ComputeSeparator(config), size + 1, save);
    if (best.empty()) return 7;
    print_tree_decompostion_of_multilevel_partition(out, from, to, identity, best);
  } else if (mode == "min_degree" || mode == "min_shortcut") {
    const auto order = mode == "min_degree" ? compute_greedy_min_degree_order(from, to)
                                             : compute_greedy_min_shortcut_order(from, to);
    print_tree_decompostion_of_order(out, from, to, order);
  } else return 8;
  out.close();
  return out ? 0 : 9;
} catch (const std::exception&) { return 10; }
