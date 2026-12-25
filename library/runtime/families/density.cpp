#include "exact_flow.hpp"
#include "family_util.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
constexpr const char* weighted_spec = R"({"kind":"coo","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:sum","weights":"rational_exact","nonnegative_weights":true,"edge_ids":true})";
constexpr const char* unweighted_spec = R"({"kind":"coo","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"rational_exact","weight_source":"unit",
  "nonnegative_weights":true,"edge_ids":true})";
constexpr const char* adjacency_spec = R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"none","sorted_neighbors":true})";
const ViewProfile density_weighted{"densest-subgraph:cpp:edge_weight", {"densest-subgraph"}, weighted_spec};
const ViewProfile density_unweighted{"densest-subgraph:cpp:unweighted", {"densest-subgraph"}, unweighted_spec};
const ViewProfile fixed_weighted{"densest-k-subgraph:cpp:edge_weight", {"densest-k-subgraph"}, weighted_spec};
const ViewProfile fixed_unweighted{"densest-k-subgraph:cpp:unweighted", {"densest-k-subgraph"}, unweighted_spec};
const ViewProfile clique_profile{"densest-subgraph:cpp:clique_terms", {"densest-subgraph"}, adjacency_spec};
const ViewProfile quasi_profile{"quasi-cliques:cpp:default", {"quasi-cliques"}, adjacency_spec};
struct Term {
  Vertices vertices;
  Exact weight;
};
std::vector<Term> terms(const Graph& graph, const std::vector<Edge>& edges, std::uint64_t order,
                        Work& work) {
  std::vector<Term> result;
  if (order == 2) {
    for (const auto& edge : edges) result.push_back({{edge.u, edge.v}, edge.weight});
    return result;
  }
  const auto input = consume_view(graph, clique_profile, work, ViewBudget::original_edges);
  const auto adj = adjacency_layout(std::get<CsrView>(input->view));
  if (order <= graph.vertex_count())
    each_clique(adj, order, order, work, [&](const Vertices& selected) {
      work.tick(selected.size());
      result.push_back({selected, 1});
      return true;
    });
  return result;
}
Exact induced_value(const std::vector<Term>& terms, const std::vector<bool>& selected, Work& work) {
  Exact result = 0;
  for (const auto& term : terms) {
    work.tick(term.vertices.size());
    bool inside = true;
    for (const auto v : term.vertices)
      if (!selected[v]) {
        inside = false;
        break;
      }
    if (inside) result += term.weight;
  }
  return result;
}
// Maximum-weight closure gives an exact Dinkelbach ratio iteration. Unlike
// cardinality enumeration, this path scales to graphs with thousands of nodes.
Vertices closure_density(std::size_t n, const std::vector<Term>& terms, Work& work) {
  Vertices best(n);
  std::iota(best.begin(), best.end(), 0);
  Exact total = 0;
  for (const auto& term : terms) total += term.weight;
  Exact ratio = total / n;
  for (;;) {
    work.tick(n + terms.size());
    const auto source = n + terms.size(), sink = source + 1;
    ExactFlow flow(sink + 1);
    const Exact infinity = total + n * ratio + 1;
    for (std::size_t i = 0; i < terms.size(); ++i) {
      work.tick(terms[i].vertices.size());
      flow.add(source, n + i, terms[i].weight);
      for (const auto v : terms[i].vertices) flow.add(n + i, v, infinity);
    }
    for (std::size_t v = 0; v < n; ++v) flow.add(v, sink, ratio);
    flow.solve(source, sink, work);
    const auto reached = flow.reachable(source, work);
    Vertices selected;
    for (VertexIndex v = 0; v < n; ++v)
      if (reached[v]) selected.push_back(v);
    const auto value = induced_value(terms, reached, work);
    if (value <= ratio * selected.size()) return best;
    best = std::move(selected);
    ratio = value / best.size();
  }
}
// The upstream scalar uses an exclusive reverse scan. Recover the exact
// denominator's suffix and score its induced edges under GraphMine semantics.
json::object gbbs_density(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"clique_order", "minimum_vertices", "weight_mode", "solution_quality"});
  const auto n = graph.vertex_count();
  if (graph.directed() || n < 1 || n > 4096 ||
      natural(args, "clique_order", 2, 2) != 2 || natural(args, "minimum_vertices", 1, 1) != 1 ||
      choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"}) != "unweighted" ||
      choice(args, "solution_quality", "exact", {"exact", "approximate"}) != "approximate")
    throw Failure("unsupported_input", "GBBS Charikar requires 1..4096 undirected vertices, unweighted edges, clique_order=2, minimum_vertices=1 and explicit approximate quality");
  const auto normalized = edges(graph, density_unweighted, work);
  if (normalized.size() > 131072)
    throw Failure("unsupported_input", "GBBS supports at most 131072 normalized edges");
  json::array pairs;
  for (const auto& e : normalized) pairs.push_back(json::array{e.u, e.v});
  const auto reply = gbbs_call(n, pairs, false, false, "densest-subgraph", {}, work);
  const auto& trace = reply.at("order").as_array();
  const auto pos = uint(reply.at("position"), "GBBS winning position");
  if (trace.size() != n || pos >= n)
    throw Failure("backend_failure", "GBBS omitted the density witness");
  std::vector<std::size_t> rank(n, n), degree(n), forward(n);
  Vertices subset;
  for (std::size_t i = 0; i < n; ++i) {
    const auto v = uint(trace[i], "GBBS vertex");
    if (v >= n || rank[v] != n)
      throw Failure("backend_failure", "Invalid GBBS peeling permutation");
    rank[v] = i;
    if (i >= pos) subset.push_back(v);
  }
  std::size_t induced = 0, exclusive = 0;
  for (const auto& e : normalized) {
    work.tick();
    ++degree[e.u];
    ++degree[e.v];
    ++forward[rank[e.u] < rank[e.v] ? e.u : e.v];
    const auto first = std::min(rank[e.u], rank[e.v]);
    induced += first >= pos;
    exclusive += first > pos;
  }
  const double score = reply.at("score").to_number<double>();
  if (score != static_cast<double>(2 * exclusive) / subset.size())
    throw Failure("backend_failure", "GBBS density trace disagrees with returned score");
  // In any induced subgraph, summing forward degrees in the given order
  // counts every edge once. Half the maximum degree is a second upper bound.
  const Exact upper = std::min(Exact(*std::max_element(forward.begin(), forward.end())),
                               Exact(*std::max_element(degree.begin(), degree.end())) / 2);
  const Exact value = Exact(induced) / subset.size();
  if (2 * value < upper)
    throw Failure("unsupported_input", "The original GBBS selection did not certify a factor of two");
  work.output(subset.size());
  std::sort(subset.begin(), subset.end());
  const auto selected = ids(graph, subset);
  json::object data{{"vertices", selected}, {"optimal", upper == value}, {"clique_order", 2},
                    {"clique_count", induced}};
  exact_field(data, "density", value);
  exact_field(data, "induced_edge_value", Exact(induced));
  exact_field(data, "approximation_bound", value == 0 ? Exact(1) : Exact(upper / value));
  auto result = output({{"clique_order", 2}, {"minimum_vertices", 1}, {"weight_mode", "unweighted"},
                        {"solution_quality", "approximate"}}, data,
                       {{"vertices", result_port("vertex_set", selected)}}, true, "approximate");
  json::object diagnostics{{"solver", "gbbs::CharikarAppxDensestSubgraph"},
                           {"upstream_exclusive_score", score}, {"peeling_position", pos},
                           {"bound_kind", "multiplicative_upper_bound"}};
  exact_field(diagnostics, "density_upper_bound", upper);
  result["diagnostics"] = diagnostics;
  return result;
}

json::object density(const Graph& graph, const json::object& args, Work& work, bool fixed) {
  require(!graph.directed(), "Density requires an undirected graph");
  if (fixed)
    fields(args, {"k", "weight_mode", "solution_quality"}, {"k"});
  else
    fields(args, {"clique_order", "minimum_vertices", "weight_mode", "solution_quality"});
  const auto order = fixed ? 2 : natural(args, "clique_order", 2, 2);
  const auto minimum = natural(args, fixed ? "k" : "minimum_vertices", 1, 1);
  const auto weight = choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"});
  const auto quality = choice(args, "solution_quality", "exact", {"exact", "approximate"});
  require(order == 2 || weight == "unweighted",
          "Weighted density is defined only for clique_order=2");
  require(minimum <= graph.vertex_count(), "No feasible nonempty vertex set at the requested size");
  const auto& profile = fixed ? (weight == "edge_weight" ? fixed_weighted : fixed_unweighted)
                             : (weight == "edge_weight" ? density_weighted : density_unweighted);
  const auto normalized = edges(graph, profile, work);
  const auto objective = terms(graph, normalized, order, work);
  Vertices best;
  Exact best_ratio = -1;
  if (!fixed && minimum == 1)
    best = closure_density(graph.vertex_count(), objective, work);
  else
    for (std::size_t size = minimum; size <= (fixed ? minimum : graph.vertex_count()); ++size) {
      combinations(graph.vertex_count(), size, work, [&](const Vertices& selected) {
        work.tick(graph.vertex_count());
        std::vector<bool> mask(graph.vertex_count(), false);
        for (const auto v : selected) mask[v] = true;
        const Exact ratio = induced_value(objective, mask, work) / size;
        if (ratio > best_ratio) {
          best_ratio = ratio;
          best = selected;
        }
        return true;
      });
    }
  std::vector<bool> mask(graph.vertex_count(), false);
  for (const auto v : best) mask[v] = true;
  const Exact numerator = induced_value(objective, mask, work);
  std::uint64_t count = 0;
  Exact edge_value = 0;
  for (const auto& term : objective) {
    work.tick(term.vertices.size());
    if (std::all_of(term.vertices.begin(), term.vertices.end(), [&](auto v) { return mask[v]; }))
      ++count;
  }
  for (const auto& edge : normalized) {
    work.tick();
    if (mask[edge.u] && mask[edge.v]) edge_value += edge.weight;
  }
  work.output(best.size());
  const auto selected = ids(graph, best);
  json::object data{
      {"vertices", selected}, {"optimal", true}, {"clique_order", order}, {"clique_count", count}};
  exact_field(data, "density", numerator / best.size());
  exact_field(data, "induced_edge_value", edge_value);
  json::object resolved{{"weight_mode", weight}, {"solution_quality", quality}};
  if (fixed)
    resolved["k"] = minimum;
  else {
    resolved["minimum_vertices"] = minimum;
    resolved["clique_order"] = order;
  }
  auto result = output(resolved, data, {{"vertices", result_port("vertex_set", selected)}});
  result["diagnostics"] =
      json::object{{"solver", !fixed && minimum == 1 ? "native_exact_maximum_weight_closure"
                                                     : "native_exact_cardinality_search"},
                   {"arithmetic", "exact rational"}};
  return result;
}
}  // namespace
json::object densest_subgraph(const Graph& graph, const json::object& args,
                              const std::string& backend, int, Work& work) {
  if (backend == "gbbs") return gbbs_density(graph, args, work);
  return density(graph, args, work, false);
}
json::object densest_k_subgraph(const Graph& graph, const json::object& args, const std::string&,
                                int, Work& work) {
  return density(graph, args, work, true);
}
json::object private_quickplus(const Graph&, const json::object&, int, Work&);
json::object quasi_cliques(const Graph& graph, const json::object& args, const std::string& backend, int device,
                           Work& work) {
  if (backend == "quickplus") return private_quickplus(graph, args, device, work);
  if (backend == "fastqc") return private_fastqc(graph,args,device,work);
  using namespace family_util;
  fields(args, {"gamma", "minimum_size", "maximum_size", "maximal_only"},
         {"gamma", "minimum_size"});
  require(!graph.directed(), "Quasi-cliques require undirected input");
  const auto gamma = decimal_number(args.at("gamma"), "gamma");
  require(gamma > 0 && gamma <= 1, "gamma must be in (0,1]");
  const auto minimum = natural(args, "minimum_size", 2, 2),
             upper = limit(args, "maximum_size", 2).value_or(graph.vertex_count());
  require(!args.contains("maximum_size") || args.at("maximum_size").is_null() || upper >= minimum,
          "maximum_size is below minimum_size");
  const bool maximal_only = boolean(args, "maximal_only", true);
  const auto input = consume_view(graph, quasi_profile, work, ViewBudget::original_edges);
  const auto adj = adjacency_layout(std::get<CsrView>(input->view));
  std::vector<Vertices> accepted;
  json::array rows;
  std::uint64_t output_items = 0;
  for (std::size_t size = std::min<std::uint64_t>(upper, graph.vertex_count()); size >= minimum;
       --size) {
    const Exact threshold = gamma * (size - 1);
    combinations(graph.vertex_count(), size, work, [&](const Vertices& selected) {
      std::uint64_t degree_sum = 0, minimum_degree = size;
      for (const auto v : selected) {
        std::uint64_t degree = 0;
        for (const auto u : selected) {
          work.tick();
          degree += adjacent(adj, u, v);
        }
        if (Exact(degree) < threshold) return true;
        degree_sum += degree;
        minimum_degree = std::min(minimum_degree, degree);
      }
      if (maximal_only)
        for (const auto& bigger : accepted) {
          work.tick(bigger.size() + selected.size());
          if (std::includes(bigger.begin(), bigger.end(), selected.begin(), selected.end()))
            return true;
        }
      output_items += 1 + selected.size();
      work.output(output_items);
      accepted.push_back(selected);
      rows.push_back(
          json::object{{"vertices", ids(graph, selected)},
                       {"size", size},
                       {"induced_edge_count", degree_sum / 2},
                       {"density", static_cast<double>(degree_sum) / (size * (size - 1))},
                       {"minimum_internal_degree", minimum_degree}});
      return true;
    });
  }
  auto result = output({{"gamma", args.at("gamma")},
                        {"minimum_size", minimum},
                        {"maximum_size", args.contains("maximum_size") ? args.at("maximum_size")
                                                                       : json::value(nullptr)},
                        {"maximal_only", maximal_only}},
                       {{"quasi_cliques", rows}, {"count", rows.size()}, {"complete", true}},
                       {{"groups", result_port("vertex_groups", rows)}});
  result["diagnostics"] = json::object{{"threshold_arithmetic", "decimal_rational"},
                                       {"maximality_scope", "qualifying_sets_within_size_bounds"}};
  return result;
}
}  // namespace graphmine::runtime
