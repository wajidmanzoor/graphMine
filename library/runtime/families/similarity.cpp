#include <algorithm>
#include <cmath>
#include <set>

#include "internal.hpp"
#include "view_profiles.hpp"

namespace graphmine::runtime {
namespace {
const ViewProfile link_profile{"link-prediction:cpp:default", {"link-prediction"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop","parallel_edges":"collapse:first",
       "weights":"f64","weight_source":"unit"})"};

using Pair = std::pair<VertexIndex, VertexIndex>;

std::vector<double> verified_katz(const WeightedGraph& input, const std::vector<Pair>& pairs,
                                  json::object& params, json::object& diagnostics, Work& work) {
  fields(params, {"max_path_length", "damping"});
  const auto length = params.contains("max_path_length")
                          ? uint(params.at("max_path_length"), "max_path_length") : 3;
  const double damping = params.contains("damping") ? number(params.at("damping"), "damping") : .5;
  require(length >= 1 && length <= 6, "Katz max_path_length must be in 1..6");
  require(damping == .5 || damping == .25 || damping == .125 || damping == .0625,
          "Katz damping must be one of 0.5, 0.25, 0.125 or 0.0625");
  params = {{"max_path_length", length}, {"damping", damping}};
  const auto n = input.rows.size();
  json::array requested;
  for (auto [u, v] : pairs) requested.push_back(json::array{u, v});
  work.tick_product({pairs.size(), length, n, n});
  auto request = params;
  request["pairs"] = std::move(requested);
  const auto result = networkit_call(input, false, "link_katz", request, work);
  const auto& values = result.at("values").as_array();
  require(values.size() == pairs.size(), "Incomplete NetworKit Katz reply");

  // The upstream frontier merges repeated intermediate vertices. Verify
  // every score against integer walk counts BEFORE top_k. A mismatch fails
  // the whole request. Only original KatzIndex scores enter the output.
  // n <= 64 and length <= 6 keep each count below 64^6. The selected
  // powers of two also make the scaled sum exactly representable in double.
  std::vector<double> output, expected(n);
  VertexIndex root = n;
  for (std::size_t i = 0; i < pairs.size(); ++i) {
    const auto [u, v] = pairs[i];
    if (u != root) {
      root = u;
      std::fill(expected.begin(), expected.end(), 0.);
      std::vector<std::uint64_t> walks(n);
      walks[u] = 1;
      double factor = 1.;
      for (std::uint64_t depth = 1; depth <= length; ++depth) {
        work.tick_product({n, n});
        std::vector<std::uint64_t> next(n);
        factor *= damping;
        for (VertexIndex j = 0; j < n; ++j) {
          for (const auto& edge : input.rows[j]) next[j] += walks[edge.target];
          expected[j] += factor * next[j];
        }
        walks.swap(next);
      }
    }
    const auto upstream = number(values[i], "Katz score");
    if (upstream != expected[v])
      throw Failure("correctness_mismatch", "NetworKit KatzIndex lost walk multiplicity");
    output.push_back(upstream);
  }
  diagnostics = {{"solver", "NetworKit::KatzIndex"}, {"walk_counts_verified", true},
                 {"arithmetic", "exact dyadic scores"}, {"truncated", true}};
  return output;
}

std::vector<double> rooted_scores(const WeightedGraph& input, const std::vector<Pair>& pairs,
                                  json::object& params, json::object& diagnostics, Work& work) {
  fields(params, {"restart_probability"});
  const auto restart = params.contains("restart_probability")
                           ? number(params.at("restart_probability"), "restart_probability") : .15;
  require(restart >= .1 && restart <= .9, "Rooted PageRank restart_probability must be in [0.1,0.9]");
  params = {{"restart_probability", restart}};
  const auto n = input.rows.size();
  std::set<VertexIndex> roots;
  for (auto [u, v] : pairs) {
    roots.insert(u);
    roots.insert(v);
  }
  json::array requested;
  for (auto root : roots) {
    // A zero-volume root can keep the upstream queue active indefinitely.
    if (input.rows[root].empty())
      throw Failure("unsupported_input", "Rooted PageRank requires positive degree at both endpoints");
    requested.push_back(root);
  }
  work.tick_product({roots.size(), n, n});
  const auto result = networkit_call(input, false, "link_rooted",
      {{"roots", requested}, {"restart_probability", restart}}, work);
  const auto& vectors = result.at("vectors").as_array();
  require(vectors.size() == roots.size(), "Incomplete rooted PageRank reply");
  std::vector<std::vector<double>> scores(n);
  long double max_error = 0;
  for (const auto& vector : vectors) {
    const auto& record = vector.as_object();
    const auto root = uint(record.at("root"), "root");
    const auto& values = record.at("scores").as_array();
    require(root < n && roots.count(root) && scores[root].empty() && values.size() == n,
            "Invalid NetworKit rooted PageRank identity");
    std::vector<long double> residual(n);
    residual[root] = restart;
    for (VertexIndex u = 0; u < n; ++u) {
      work.tick(1 + input.rows[u].size());
      const auto s = number(values[u], "rooted PageRank");
      require(s >= 0 && s <= 1 && (s == 0 || !input.rows[u].empty()), "Invalid rooted probability");
      scores[root].push_back(s);
      residual[u] -= s;
      for (const auto& e : input.rows[u])
        residual[e.target] += (1.L - restart) * s / input.rows[u].size();
    }
    long double norm = 0;
    for (auto value : residual) norm += std::abs(value);
    max_error = std::max(max_error, norm / restart);
  }
  if (!std::isfinite(max_error) || max_error > 1e-9L)
    throw Failure("convergence_failure", "NetworKit rooted PageRank failed its L1 error bound");
  std::vector<double> output;
  for (auto [u, v] : pairs) output.push_back((scores[u][v] + scores[v][u]) / 2);
  diagnostics = {{"solver", "NetworKit::ApproximatePageRank"}, {"roots", roots.size()},
                 {"pair_reduction", "mean of both directions"}, {"upstream_epsilon", 1e-14},
                 {"lazy_restart_probability", restart / (2 - restart)},
                 {"max_residual_over_restart", static_cast<double>(max_error)},
                 {"absolute_error_bound", 1e-9}};
  return output;
}
}
json::object link_prediction(const Graph& graph, const json::object& args,
                             const std::string& backend, int device, Work& work) {
  fields(args, {"scoring_measure", "candidate_pairs", "exclude_existing_edges", "top_k", "method_parameters"});
  const auto networkit = backend == "networkit";
  json::object params = args.contains("method_parameters")
                            ? object(args.at("method_parameters"), "method_parameters") : json::object{};
  if (!networkit && !params.empty())
    throw Failure("unsupported_input", "Only NetworKit link scores take method_parameters");
  if (networkit && graph.vertex_count() > 64)
    throw Failure("unsupported_input", "NetworKit link scores support at most 64 vertices");
  require(!graph.directed(), "Link prediction requires an undirected graph");
  const auto measure = args.contains("scoring_measure")
                           ? string(args.at("scoring_measure"), "scoring_measure")
                           : "jaccard";
  const std::set<std::string> measures{"jaccard",
                                       "common_neighbors",
                                       "adamic_adar",
                                       "resource_allocation",
                                       "preferential_attachment",
                                       "sorensen",
                                       "overlap",
                                       "cosine"};
  if (networkit)
    require(measure == "katz_index" || measure == "rooted_pagerank", "Unknown NetworKit link measure");
  else
    require(measures.count(measure), "Unknown scoring_measure");
  const auto exclude = boolean(args, "exclude_existing_edges", true);
  std::optional<std::uint64_t> top;
  if (args.contains("top_k") && !args.at("top_k").is_null()) {
    top = uint(args.at("top_k"), "top_k");
    require(*top > 0, "top_k must be positive");
  }
  std::optional<WeightedGraph> normalized_input;
  MiningGraph adj;
  if (backend == "cpp") {
    const auto input = consume_view(graph, link_profile, work, ViewBudget::weighted_adjacency);
    // Preserve the old second adjacency builder's record cost.
    work.tick(graph.edge_count());
    adj = adjacency_layout(std::get<CsrView>(input->view));
  } else {
    normalized_input = weighted_graph(graph, false, false, "collapse", "outgoing", work);
    adj = adjacency(graph, work);
  }
  std::set<Pair> selected;
  auto add = [&](VertexIndex u, VertexIndex v) {
    work.tick();
    require(u != v, "Candidate pairs must contain distinct vertices");
    if (v < u) std::swap(u, v);
    if (exclude && std::binary_search(adj[u].begin(), adj[u].end(), v)) return;
    selected.emplace(u, v);
    work.output(selected.size());
  };
  const bool explicit_pairs =
      args.contains("candidate_pairs") && !args.at("candidate_pairs").is_null();
  if (explicit_pairs) {
    require(args.at("candidate_pairs").is_array(), "candidate_pairs must be an array or null");
    for (const auto& value : args.at("candidate_pairs").as_array()) {
      require(value.is_array() && value.as_array().size() == 2,
              "Each candidate pair must have exactly two vertices");
      add(graph.dense_index(external_id(value.as_array()[0])),
          graph.dense_index(external_id(value.as_array()[1])));
    }
  } else
    for (VertexIndex u = 0; u < adj.size(); ++u)
      for (VertexIndex v = u + 1; v < adj.size(); ++v) add(u, v);
  const std::vector<Pair> pairs(selected.begin(), selected.end());
  std::vector<double> scores;
  json::object diagnostics;
  if (networkit) {
    scores = measure == "katz_index"
                 ? verified_katz(*normalized_input, pairs, params, diagnostics, work)
                 : rooted_scores(*normalized_input, pairs, params, diagnostics, work);
  } else if (backend != "cpp")
    scores = cugraph_similarity(*normalized_input, pairs, measure, device, work);
  else
    for (const auto [u, v] : pairs) {
      work.tick(adj[u].size() + adj[v].size());
      std::vector<VertexIndex> common;
      std::set_intersection(adj[u].begin(), adj[u].end(), adj[v].begin(), adj[v].end(),
                            std::back_inserter(common));
      const double a = adj[u].size(), b = adj[v].size(), count = common.size();
      double score = 0;
      if (measure == "common_neighbors")
        score = count;
      else if (measure == "preferential_attachment")
        score = a * b;
      else if (measure == "adamic_adar" || measure == "resource_allocation") {
        for (const auto x : common)
          score += measure == "adamic_adar" ? 1.0 / std::log(adj[x].size()) : 1.0 / adj[x].size();
      } else {
        const auto divisor = measure == "jaccard"    ? a + b - count
                             : measure == "sorensen" ? (a + b) / 2
                             : measure == "overlap"  ? std::min(a, b)
                                                     : std::sqrt(a * b);
        score = divisor ? count / divisor : 0;
      }
      scores.push_back(score);
    }
  require(scores.size() == pairs.size(), "Link prediction returned an incomplete score vector");
  std::vector<std::size_t> order;
  json::array normalized_pairs;
  for (std::size_t i = 0; i < pairs.size(); ++i) {
    require(std::isfinite(scores[i]) && scores[i] >= 0,
            "Link prediction returned an invalid score");
    order.push_back(i);
    normalized_pairs.push_back(json::array{id_json(graph.external_id(pairs[i].first)),
                                           id_json(graph.external_id(pairs[i].second))});
  }
  std::sort(order.begin(), order.end(), [&](auto a, auto b) {
    return scores[a] != scores[b] ? scores[a] > scores[b] : pairs[a] < pairs[b];
  });
  if (top && order.size() > *top) order.resize(*top);
  json::array rows;
  for (const auto i : order)
    rows.push_back(json::object{{"source", id_json(graph.external_id(pairs[i].first))},
                                {"target", id_json(graph.external_id(pairs[i].second))},
                                {"score", scores[i]}});
  const bool complete = rows.size() == pairs.size();
  json::object result{
      {"parameters",
       {{"scoring_measure", measure},
        {"candidate_pairs", explicit_pairs ? json::value(normalized_pairs) : json::value(nullptr)},
        {"exclude_existing_edges", exclude},
        {"top_k", top ? json::value(*top) : json::value(nullptr)}}},
      {"result", {{"pairs", rows}, {"candidate_count", pairs.size()}}},
      {"ports", {{"pairs", result_port("table", rows, complete)}}},
      {"complete", complete},
      {"quality", "numerical"}};
  if (networkit) {
    result.at("parameters").as_object()["method_parameters"] = std::move(params);
    result["diagnostics"] = std::move(diagnostics);
  }
  return result;
}
}  // namespace graphmine::runtime
