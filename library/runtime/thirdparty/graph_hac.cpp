#include "graph_hac.hpp"
#include "family_util.hpp"
#include "extension_worker.hpp"

#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>

namespace graphmine::runtime {
namespace {
namespace wire = graphmine_gbbs_parhac;
using namespace family_util;

// On [2^-12,2^12] every binary64 tie is an integer multiple of 2^-64.
// A cross sum uses at most 4096 ties. Even after multiplying by the
// other pair's size product and 11, fewer than 106 bits are needed.
using Units = boost::multiprecision::uint128_t;
struct Average {
  Units total = 0;
  std::size_t count = 1;

  bool operator<(const Average& other) const {
    return total * other.count < other.total * count;
  }
  Exact exact() const {
    return Exact(total) / (Integer(count) << 64);
  }
};

void check(bool ok, const char* message) {
  if (!ok) throw Failure("correctness_mismatch", message);
}

struct Merge {
  Vertices children;
  double reported = 0;
};

std::vector<Merge> solve(const WeightedGraph& graph, const std::string& backend, Work& work) {
  const auto n = graph.rows.size();
  const bool gbbs = backend == "gbbs-parhac";
  detail::isolated::TempDirectory temp;
  const auto request = temp.path / "graph", response = temp.path / "hierarchy";
  {
    std::ofstream out(request);
    out.imbue(std::locale::classic());
    std::size_t edges = 0;
    for (const auto& row : graph.rows) edges += row.size();
    out << n << ' ' << edges / 2 << '\n' << std::setprecision(17);
    for (std::size_t i = 0; i < n; ++i)
      for (auto [v, weight] : graph.rows[i])
        if (i < v) out << i << ' ' << v << ' ' << weight << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write the HAC worker input");
  }
  extension_worker::invoke(backend, reinterpret_cast<const void*>(&graph_hac),
                           request, response, temp, work);
  std::ifstream in(response);
  in.imbue(std::locale::classic());
  std::string pin, extra;
  std::size_t vertices;
  check((in >> pin >> vertices) && pin == (gbbs ? wire::pin : wire::aspen_pin) && vertices == n,
        "Invalid HAC worker identity or order");
  std::vector<Merge> merges(n-1);
  for (std::size_t i = 0; i < 2*n-2; ++i) {
    std::size_t child, parent;
    double reported;
    check((in >> child >> parent >> reported) && child == i && parent >= n && parent > i &&
              parent < 2*n-1 && std::isfinite(reported) && reported > 0,
          "Invalid HAC parent or merge tag");
    auto& merge = merges[parent-n];
    check(merge.children.empty() || (merge.children.size() == 1 && merge.reported == reported),
          "HAC parent must identify two children with the same reported score");
    merge.children.push_back(child);
    merge.reported = reported;
  }
  check(!(in >> extra) && in.eof(), "Unexpected HAC output");
  return merges;
}
}  // namespace

json::object graph_hac(const Graph& graph, const json::object& args,
                       const std::string& backend, int, Work& work) {
  using namespace family_util;
  const bool gbbs = backend == "gbbs-parhac";
  if (!(gbbs ? gbbs_parhac_compiled() : (backend == "parhac" && parhac_compiled())))
    throw Failure("backend_unavailable", "Select a compiled HAC worker");
  fields(args, {"weight_mode"});
  const auto mode = choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"});
  const std::size_t n = graph.vertex_count();
  if (graph.directed() || n < 2 || n > wire::max_vertices || graph.edge_count() > wire::max_edges)
    throw Failure("unsupported_input", "Graph HAC needs 2..128 undirected vertices and at most 16384 edge records");
  const auto input = weighted_graph(graph, mode == "edge_weight", false, "max", "outgoing", work);
  std::vector<bool> reached(n);
  Vertices order{0};
  reached[0] = true;
  for (std::size_t i = 0; i < order.size(); ++i) {
    for (auto [v, weight] : input.rows[order[i]]) {
      work.tick();
      if (!(weight >= 1.0/4096 && weight <= 4096))
        throw Failure("unsupported_input", "Each normalized HAC similarity must lie in [1/4096,4096]");
      if (!reached[v]) {
        reached[v] = true;
        order.push_back(v);
      }
    }
  }
  if (order.size() != n)
    throw Failure("unsupported_input", "Graph HAC requires connected input");

  work.output(2*n);
  work.tick_product({n, n});
  const auto merges = solve(input, backend, work);
  json::array leaves, rows;
  std::vector<std::size_t> sizes(2*n-1);
  std::vector<std::vector<Units>> ties(2*n-1, std::vector<Units>(2*n-1));
  for (std::size_t v = 0; v < n; ++v) {
    leaves.push_back(json::object{{"cluster", v}, {"vertex", id_json(graph.external_id(v))}});
    sizes[v] = 1;
    for (auto [u, weight] : input.rows[v]) ties[v][u] = Units(std::ldexp(weight, 64));
  }
  // Replay only the returned order. Never select, reorder or repair a merge.
  auto average = [&](std::size_t i, std::size_t j) {
    return Average{ties[i][j], sizes[i]*sizes[j]};
  };
  Exact worst = 1;
  for (std::size_t parent = n; parent < 2*n-1; ++parent) {
    const auto& merge = merges[parent-n];
    check(merge.children.size() == 2, "Missing HAC children");
    auto a = merge.children[0], b = merge.children[1];
    check(a != b && sizes[a] && sizes[b], "Reused HAC child");
    const auto chosen = average(a, b);
    Average best;
    for (std::size_t u = 0; u < parent; ++u) {
      if (!sizes[u]) continue;
      work.tick(parent-u);
      for (std::size_t v = u+1; v < parent; ++v)
        if (sizes[v]) best = std::max(best, average(u, v));
    }
    check(chosen.total && best.total * chosen.count * 10 <= chosen.total * best.count * 11,
          "HAC merge falls below 10/11 of the best current average similarity");
    const auto value = chosen.exact(), optimum = best.exact();
    const Exact ratio = optimum / value;
    worst = std::max(worst, ratio);
    sizes[parent] = sizes[a] + sizes[b];
    sizes[a] = sizes[b] = 0;
    for (std::size_t u = 0; u < parent; ++u)
      if (sizes[u]) ties[u][parent] = ties[parent][u] = ties[a][u] + ties[b][u];
    json::object row{{"cluster", parent}, {"left", a}, {"right", b}, {"size", sizes[parent]},
                     {gbbs ? "bucket_threshold" : "upstream_similarity", merge.reported}};
    exact_field(row, "similarity", value);
    exact_field(row, "best_similarity", optimum);
    rows.push_back(std::move(row));
  }
  check(sizes.back() == n, "HAC root does not span the input");
  const auto root = 2*n-2;
  auto answer = output({{"weight_mode", mode}},
      {{"leaves", leaves}, {"merges", rows}, {"root", root}},
      {{"leaves", result_port("table", leaves)}, {"merges", result_port("table", rows)},
       {"root", result_port("scalar", root)}}, true, "approximate");
  json::object diagnostics{
      {"solver", gbbs ? "gbbs::clustering::ParallelUPGMA" : "aspen::ParHac"},
      {"linkage", "average"}, {"epsilon", wire::epsilon}, {"threads", 1},
      {"similarity_scale", gbbs ? 1 : 1 << wire::scale_bits},
      {"verification", "Replayed all parent pointers against original normalized ties in exact binary arithmetic"},
      {"minimum_fraction_of_best", "10/11"}, {"optimal", false}};
  exact_field(diagnostics, "worst_best_to_chosen_ratio", worst);
  answer["diagnostics"] = std::move(diagnostics);
  return answer;
}
}  // namespace graphmine::runtime
