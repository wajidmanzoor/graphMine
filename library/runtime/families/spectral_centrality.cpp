#include <algorithm>
#include <cmath>
#include <numeric>

#include "internal.hpp"
#include "thirdparty/gunrock_hits.hpp"

namespace graphmine::runtime {
namespace {
// These operations only normalize inputs and verify the returned vectors.
// Every iterative solve remains in the unchanged pinned upstream implementation.
void check_scores(const std::vector<double>& scores, std::size_t n, bool l2) {
  require(scores.size() == n, "Incomplete centrality score vector");
  long double norm = 0;
  for (const auto x : scores) {
    if (!std::isfinite(x) || x < 0)
      throw Failure("correctness_mismatch", "Centrality returned a non-finite or negative score");
    norm += l2 ? static_cast<long double>(x) * x : x;
  }
  if (n && std::abs(norm - 1) > 1e-10L)
    throw Failure("correctness_mismatch", "Centrality returned an incorrectly normalized vector");
}
json::array score_rows(const Graph& graph, const std::vector<double>& scores) {
  json::array rows;
  for (VertexIndex v = 0; v < scores.size(); ++v)
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"score", scores[v]}});
  return rows;
}
json::array ranking(const Graph& graph, const std::vector<double>& scores) {
  std::vector<VertexIndex> order(scores.size());
  std::iota(order.begin(), order.end(), 0);
  std::sort(order.begin(), order.end(), [&](auto a, auto b) {
    return scores[a] != scores[b] ? scores[a] > scores[b] : graph.external_id(a) < graph.external_id(b);
  });
  json::array rows;
  for (const auto v : order)
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))},
                               {"score", scores[v]}, {"rank", rows.size() + 1}});
  return rows;
}
json::object scores_port(json::array rows) {
  auto result = result_port("vertex_scores", std::move(rows));
  result["score_field"] = "score";
  return result;
}
void check_residual(long double residual, double tolerance) {
  if (!std::isfinite(residual) || residual > std::max(tolerance, 1e-12))
    throw Failure("convergence_failure", "Centrality residual exceeds the declared tolerance");
}
json::object spectral(const Graph& graph, const json::object& args, bool katz, const std::string& backend,
                       int device, Work& work) {
  if (katz) fields(args, {"alpha", "beta", "direction_mode", "weight_mode", "tolerance", "max_iterations", "baseline_mode"});
  else fields(args, {"direction_mode", "weight_mode", "tolerance", "max_iterations"});
  const auto direction = args.contains("direction_mode") ? string(args.at("direction_mode"), "direction_mode") : "incoming";
  require(direction == "incoming" || direction == "outgoing" || direction == "undirected_projection", "Unknown direction_mode");
  const auto weight_mode = args.contains("weight_mode") ? string(args.at("weight_mode"), "weight_mode") : "unweighted";
  require(weight_mode == "unweighted" || weight_mode == "edge_weight", "Unknown weight_mode");
  const auto tolerance = args.contains("tolerance") ? number(args.at("tolerance"), "tolerance") : 1e-9;
  const bool uncapped = args.contains("max_iterations") && args.at("max_iterations").is_null();
  const auto iterations = uncapped ? 0 : args.contains("max_iterations") ? uint(args.at("max_iterations"), "max_iterations") : 1000;
  const auto alpha = katz && args.contains("alpha") ? number(args.at("alpha"), "alpha") : .1;
  const auto beta = katz && args.contains("beta") ? number(args.at("beta"), "beta") : 1;
  require(tolerance > 0 && (uncapped || iterations > 0), "Tolerance and finite max_iterations must be positive");
  require(!katz || (alpha >= 0 && alpha <= 1 && beta > 0), "Katz requires alpha in [0,1] and beta > 0");
  // cuGraph scores from incoming arcs. Reverse the input only when the
  // caller asks for influence from successors rather than predecessors.
  auto input = weighted_graph(graph, weight_mode == "edge_weight", true, "sum",
      direction == "incoming" ? "outgoing" : direction == "outgoing" ? "incoming" : direction, work);
  for (auto& row : input.rows)
    row.erase(std::remove_if(row.begin(), row.end(), [](const Arc& arc) { return arc.weight == 0; }), row.end());
  const auto n = graph.vertex_count();
  work.output(n);
  const auto step_tolerance = tolerance / (4.0 * std::max<std::size_t>(n, 1));
  const auto upstream_tolerance = backend == "networkit" && !katz ? step_tolerance * step_tolerance : step_tolerance;
  require(upstream_tolerance > 0, "Tolerance is too small for the upstream floating-point profile");
  std::vector<double> scores;
  if (backend == "networkit") {
    const auto response = networkit_call(input, true, katz ? "katz" : "eigenvector",
        {{"alpha", alpha}, {"beta", beta}, {"tolerance", upstream_tolerance}}, work);
    for (const auto& value : response.at("scores").as_array()) scores.push_back(number(value, "NetworKit score"));
  } else {
    scores = cugraph_spectral_centrality(input, katz, alpha, beta, upstream_tolerance, iterations, device, work);
  }
  check_scores(scores, n, true);
  std::vector<long double> product(n, 0), baseline(n, beta);
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      product[arc.target] += static_cast<long double>(arc.weight) * scores[u];
      if (katz && backend == "networkit") baseline[arc.target] += alpha * static_cast<long double>(arc.weight);
    }
  long double residual = 0, eigenvalue = 0, offset = 0;
  if (katz && n) {
    // A normalized Katz vector satisfies x - alpha A^T x = c b, c>0,
    // with uniform b or the explicitly requested NetworKit neighbor offset.
    // Positivity also certifies alpha*rho(A)<1 for this nonnegative input.
    for (VertexIndex v = 0; v < n; ++v) {
      const auto difference = scores[v] - alpha * product[v];
      if (!(difference > 0))
        throw Failure("convergence_failure", "Katz attenuation does not admit a positive converged solution");
      offset += backend == "networkit" ? difference / baseline[v] : difference;
    }
    offset /= n;
    if (!(offset > 0)) throw Failure("convergence_failure", "Katz attenuation does not admit a positive converged solution");
    for (VertexIndex v = 0; v < n; ++v)
      residual += std::abs(scores[v] - alpha * product[v] - offset * (backend == "networkit" ? baseline[v] : 1.));
  } else {
    for (VertexIndex v = 0; v < n; ++v) eigenvalue += scores[v] * product[v];
    for (VertexIndex v = 0; v < n; ++v) residual += std::abs(product[v] - eigenvalue * scores[v]);
    residual /= std::max(1.0L, eigenvalue);
  }
  check_residual(residual, tolerance);
  json::object parameters{{"direction_mode", direction}, {"weight_mode", weight_mode},
                          {"tolerance", tolerance}, {"max_iterations", uncapped ? json::value(nullptr) : json::value(iterations)}};
  if (katz) {
    parameters["alpha"] = alpha; parameters["beta"] = beta;
    parameters["baseline_mode"] = backend == "networkit" ? "neighbor_offset" : "uniform";
  }
  const auto rows = score_rows(graph, scores);
  json::object definition{{"centrality_measure", katz ? "katz" : "eigenvector"},
      {"direction_mode", direction}, {"weight_semantics", weight_mode == "edge_weight" ? "strength" : "unweighted"},
      {"normalization", "L2"}, {"parallel_edges", "sum"}, {"self_loops", "discard"},
      {"initialization", backend == "networkit" ? "all-ones vector" : katz ? "zero vector; uniform positive beta" : "uniform positive vector"},
      {"zero_weight_arcs", "discard"}, {"parameters", parameters},
      {"tie_break", "numeric IDs before strings, then ascending stored value"}};
  json::object diagnostics{{"residual_l1", static_cast<double>(residual)},
      {"accepted_residual", std::max(tolerance, 1e-12)}, {"upstream_tolerance", upstream_tolerance},
      {"arithmetic", "float64"}};
  if (!katz) diagnostics["rayleigh_eigenvalue"] = static_cast<double>(eigenvalue);
  if (backend == "networkit") {
    diagnostics["upstream_threads"] = 1;
    diagnostics["iteration_limit"] = nullptr;
    diagnostics["upstream_stopping"] = "vector-length change; result independently checked against the requested residual";
  }
  return {{"parameters", parameters}, {"quality", "numerical"}, {"complete", true},
          {"result", {{"vertices", rows}, {"ranked_vertices", ranking(graph, scores)},
                      {"score_definition", definition}, {"converged", true}, {"complete", true}}},
          {"ports", {{"scores", scores_port(rows)}}}, {"diagnostics", diagnostics}};
}
}  // namespace

json::object eigenvector_centrality(const Graph& graph, const json::object& args,
                                    const std::string& backend, int device, Work& work) {
  return spectral(graph, args, false, backend, device, work);
}
json::object katz_centrality(const Graph& graph, const json::object& args,
                             const std::string& backend, int device, Work& work) {
  return spectral(graph, args, true, backend, device, work);
}
json::object hits(const Graph& graph, const json::object& args, const std::string& backend,
                   int device, Work& work) {
  fields(args, {"tolerance", "max_iterations"});
  const auto tolerance = args.contains("tolerance") ? number(args.at("tolerance"), "tolerance") : 1e-9;
  const auto iterations = args.contains("max_iterations") ? uint(args.at("max_iterations"), "max_iterations") : 1000;
  require(tolerance > 0 && iterations > 0, "Tolerance and max_iterations must be positive");
  const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
  const auto n = graph.vertex_count();
  work.output(2 * n);
  const auto upstream_tolerance = tolerance / (4.0 * std::max<std::size_t>(n, 1));
  require(upstream_tolerance > 0, "Tolerance is too small for the upstream floating-point profile");
  const bool gunrock = backend == "gunrock-hits";
  if (gunrock && (tolerance < graphmine_gunrock_hits::min_tolerance ||
                  tolerance > graphmine_gunrock_hits::max_tolerance))
    throw Failure("unsupported_input", "Gunrock HITS tolerance must be in [1e-12,1e-6]");
  const auto threshold = static_cast<float>(upstream_tolerance);
  const auto computed = gunrock ? gunrock_hits(input, threshold, iterations, device, work)
                                : cugraph_hits_scores(input, upstream_tolerance, iterations, device, work);
  check_scores(computed.hubs, n, false);
  check_scores(computed.authorities, n, false);
  std::vector<long double> hubs(n, 0), authorities(n, 0);
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto& arc : input.rows[u]) {
      work.tick();
      hubs[u] += computed.authorities[arc.target];
      authorities[arc.target] += computed.hubs[u];
    }
  const auto hub_mass = std::accumulate(hubs.begin(), hubs.end(), 0.0L);
  const auto authority_mass = std::accumulate(authorities.begin(), authorities.end(), 0.0L);
  long double residual = 0;
  for (VertexIndex v = 0; v < n; ++v)
    residual += std::abs(hubs[v] / hub_mass - computed.hubs[v]) +
                std::abs(authorities[v] / authority_mass - computed.authorities[v]);
  check_residual(residual, tolerance);
  const auto h = score_rows(graph, computed.hubs), a = score_rows(graph, computed.authorities);
  json::object diagnostics{{"residual_l1", static_cast<double>(residual)},
      {"accepted_residual", std::max(tolerance, 1e-12)}, {"arithmetic", "float64"}};
  if (gunrock) {
    diagnostics["singular_value"] = gunrock_check_dominance(input, computed, tolerance, work);
    diagnostics["singular_value_relative_gap_bound"] = tolerance;
    diagnostics["solver"] = "gunrock_hits";
    diagnostics["upstream_tolerance"] = static_cast<double>(threshold);
    // This entrypoint returns only the scores and timing.
    diagnostics["iterations"] = nullptr;
    diagnostics["upstream_hub_difference"] = nullptr;
  } else {
    diagnostics["upstream_tolerance"] = upstream_tolerance;
    diagnostics["upstream_hub_difference"] = computed.hub_difference;
    diagnostics["iterations"] = computed.iterations;
  }
  return {{"parameters", {{"tolerance", tolerance}, {"max_iterations", iterations}}},
          {"quality", "numerical"}, {"complete", true},
          {"result", {{"hubs", h}, {"authorities", a}, {"converged", true}, {"complete", true},
              {"score_definition", {{"measure", "HITS"}, {"normalization", "L1 per vector"},
                  {"initialization", "uniform hubs"},
                  {"direction", "preserve; undirected edges contribute both arcs"},
                  {"self_loops", "discard"}, {"parallel_edges", "collapse"}, {"weights", "ignored"}}}}},
          {"ports", {{"hubs", scores_port(h)}, {"authorities", scores_port(a)}}},
          {"diagnostics", std::move(diagnostics)}};
}
}  // namespace graphmine::runtime
