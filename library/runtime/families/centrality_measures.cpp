#include "thirdparty/gapbs_protocol.hpp"
#include "thirdparty/hornet.hpp"
#include "thirdparty/gunrock.hpp"
#include <algorithm>
#include <cmath>
#include <numeric>
#include <queue>
#include <type_traits>

#include "exact_number.hpp"
#include "internal.hpp"
#include "view_profiles.hpp"

namespace graphmine::runtime {
namespace {
const ViewProfile betweenness_unweighted{"betweenness-centrality:cpp:unweighted", {"betweenness-centrality"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:min","weights":"f64","weight_source":"unit",
  "nonnegative_weights":true})"};
const ViewProfile betweenness_edge_weight{"betweenness-centrality:cpp:edge_weight", {"betweenness-centrality"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:min","weights":"f64","weight_source":"edge.weight",
  "nonnegative_weights":true})"};
const ViewProfile degree_outgoing{"degree-centrality:cpp:outgoing", {"degree-centrality"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"f64","weight_source":"unit"})"};
const ViewProfile degree_incoming{"degree-centrality:cpp:incoming", {"degree-centrality"},
  R"({"kind":"csr","direction":"reverse","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"f64","weight_source":"unit"})"};
const ViewProfile degree_both{"degree-centrality:cpp:both", {"degree-centrality"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"f64","weight_source":"unit"})"};
const ViewProfile degree_undirected_projection{"degree-centrality:cpp:undirected_projection", {"degree-centrality"},
  R"({"kind":"csr","direction":"symmetrize","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"f64","weight_source":"unit"})"};
const ViewProfile& degree_profile(const std::string& direction) {
  if (direction == "incoming") return degree_incoming;
  if (direction == "both") return degree_both;
  if (direction == "undirected_projection") return degree_undirected_projection;
  return degree_outgoing;
}
// Brandes accumulation with unbounded integer path counts and exact rational
// distances/dependencies. Positive weights ensure the predecessor DAG is acyclic.
std::vector<Exact> cpu_betweenness(const WeightedCsrInput& graph, bool weighted, Work& work,
                                    const std::vector<bool>* sources = nullptr) {
  const auto n = graph.rows.size();
  std::vector<Exact> scores(n, 0);
  if (n < 3) return scores;
  for (VertexIndex source = 0; source < n; ++source) {
    if (sources && !(*sources)[source]) continue;
    work.tick(n);
    std::vector<Integer> paths(n, 0);
    paths[source] = 1;
    std::vector<std::vector<VertexIndex>> predecessors(n);
    std::vector<VertexIndex> order;
    if (!weighted) {
      std::vector<std::int64_t> distance(n, -1);
      distance[source] = 0;
      std::queue<VertexIndex> queue;
      queue.push(source);
      while (!queue.empty()) {
        work.tick();
        const auto u = queue.front();
        queue.pop();
        order.push_back(u);
        for (const auto& arc : graph.rows[u]) {
          work.tick();
          const auto v = arc.target;
          if (distance[v] < 0) {
            distance[v] = distance[u] + 1;
            queue.push(v);
          }
          if (distance[v] == distance[u] + 1) {
            paths[v] += paths[u];
            predecessors[v].push_back(u);
          }
        }
      }
    } else {
      std::vector<std::optional<Exact>> distance(n);
      distance[source] = 0;
      using Item = std::pair<Exact, VertexIndex>;
      std::priority_queue<Item, std::vector<Item>, std::greater<Item>> queue;
      queue.emplace(0, source);
      while (!queue.empty()) {
        work.tick();
        const auto [cost, u] = queue.top();
        queue.pop();
        if (cost != *distance[u]) continue;
        order.push_back(u);
        for (const auto& arc : graph.rows[u]) {
          work.tick();
          const auto v = arc.target;
          const Exact candidate = cost + Exact(arc.weight);
          if (!distance[v] || candidate < *distance[v]) {
            distance[v] = candidate;
            paths[v] = 0;
            predecessors[v].clear();
            queue.emplace(candidate, v);
          }
          if (candidate == *distance[v]) {
            paths[v] += paths[u];
            predecessors[v].push_back(u);
          }
        }
      }
    }
    std::vector<Exact> dependency(n, 0);
    for (auto it = order.rbegin(); it != order.rend(); ++it) {
      work.tick();
      const auto v = *it;
      const Exact factor = (1 + dependency[v]) / Exact(paths[v]);
      for (const auto u : predecessors[v]) {
        work.tick();
        dependency[u] += Exact(paths[u]) * factor;
      }
      if (v != source) scores[v] += dependency[v];
    }
  }
  return scores;
}

template <class Number>
json::object output(const Graph& graph, const std::vector<Number>& scores, json::object parameters,
                    json::object definition, Work& work) {
  work.output(scores.size());
  work.tick(scores.size());
  json::array rows;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) {
    json::object row{{"vertex", id_json(graph.external_id(v))}};
    if constexpr (std::is_same_v<Number, Exact>)
      exact_field(row, "score", scores[v]);
    else
      row["score"] = scores[v];
    rows.push_back(row);
  }
  std::vector<VertexIndex> order(scores.size());
  std::iota(order.begin(), order.end(), 0);
  std::sort(order.begin(), order.end(), [&](auto a, auto b) {
    return scores[a] != scores[b] ? scores[a] > scores[b]
                                  : graph.external_id(a) < graph.external_id(b);
  });
  json::array ranking;
  for (const auto v : order) {
    auto row = rows[v].as_object();
    row["rank"] = ranking.size() + 1;
    ranking.push_back(row);
  }
  definition["tie_break"] = "numeric IDs before strings, then ascending stored value";
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "score";
  if constexpr (std::is_same_v<Number, Exact>) port["exact_score_field"] = "score_exact";
  return {{"parameters", parameters},
          {"result",
           {{"vertices", rows},
            {"ranked_vertices", ranking},
            {"score_definition", definition},
            {"complete", true}}},
          {"ports", {{"scores", port}}},
          {"complete", true},
          {"quality", std::is_same_v<Number, Exact> ? "exact" : "numerical"}};
}
}  // namespace

json::object betweenness(const Graph& graph, const json::object& args, const std::string& backend,
                         int device, Work& work) {
  fields(args, {"normalized", "normalization", "weight_mode", "sample_size", "random_seed", "sources", "targets", "sampling_method"});
  require((args.contains("sampling_method") && args.at("sampling_method") == "kadabra") ==
              (backend == "networkit-kadabra"),
          "Adaptive sampling_method=kadabra and networkit-kadabra require each other");
  require(!args.contains("normalization") || args.at("normalization") == "standard",
          "Bipartite normalization requires the matching NetworkX profile");
  require((!args.contains("sources") || args.at("sources").is_null()) && (!args.contains("targets") || args.at("targets").is_null()), "Subset betweenness requires a supporting backend");
  const bool normalized = boolean(args, "normalized", true);
  const auto mode =
      args.contains("weight_mode") ? string(args.at("weight_mode"), "weight_mode") : "unweighted";
  require(mode == "unweighted" || mode == "edge_weight", "Unknown weight_mode");
  if (mode == "edge_weight")
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      require(edge.weight.value_or(1) > 0,
              "Weighted betweenness requires strictly positive edge lengths");
    }
  work.output(graph.vertex_count());
  std::shared_ptr<const ViewResult> cpu_input;
  std::optional<WeightedGraph> adapter_input;
  if (backend == "cpp")
    cpu_input = consume_view(graph, mode == "edge_weight" ? betweenness_edge_weight : betweenness_unweighted,
                             work, ViewBudget::weighted_adjacency);
  else
    adapter_input = weighted_graph(graph, mode == "edge_weight", true, "min", "outgoing", work);
  const auto n = graph.vertex_count();
  if (backend == "networkit-sampled-betweenness") {
    if (n < 3 || n > 64 || graph.edge_count() > 8192 || mode != "unweighted" ||
        !args.contains("sample_size") || args.at("sample_size").is_null())
      throw Failure("unsupported_input", "NetworKit sampling needs unit lengths, 3..64 vertices and sample_size");
    const auto k = uint(args.at("sample_size"), "sample_size");
    require(k >= 2 && k <= n, "NetworKit sampling requires 2 <= sample_size <= vertex count");
    const auto seed = args.contains("random_seed") ? uint(args.at("random_seed"), "random_seed") : 42;
    work.tick_product({n + k, n + k + 2 * graph.edge_count() + k * n});
    const auto data = networkit_call(*adapter_input, false, "sampled_brandes", {{"k", k}, {"seed", seed}}, work);
    const auto& selected = data.at("sources").as_array();
    const auto& before = data.at("baseline").as_array();
    const auto& after = data.at("augmented").as_array();
    if (selected.size() != k || before.size() != n || after.size() != n + k)
      throw Failure("correctness_mismatch", "Incomplete NetworKit sampled dependency data");
    json::array sources;
    std::vector<bool> sampled(n, false);
    for (const auto& source : selected) {
      const auto u = uint(source, "sampled source");
      if (u >= n || sampled[u]) throw Failure("correctness_mismatch", "Invalid NetworKit source sample");
      sampled[u] = true;
      sources.push_back(id_json(graph.external_id(u)));
    }
    for (std::size_t u = n; u < n + k; ++u)
      if (number(after[u], "source-copy score") != 0)
        throw Failure("correctness_mismatch", "A NetworKit source copy became an interior vertex");

    // Certify against the selected-source part of the existing exact CPU
    // oracle. Never substitute its scores for the two upstream runs.
    const auto input = consume_view(graph, betweenness_unweighted, work, ViewBudget::weighted_adjacency);
    const auto check = cpu_betweenness(WeightedCsrInput(std::get<CsrView>(input->view)), false, work, &sampled);
    const Exact scale = normalized ? Exact(1) / (Integer(n - 1) * (n - 2))
                                   : graph.directed() ? Exact(1) : Exact(1) / 2;
    double max_error = 0;
    std::vector<double> scores;
    for (std::size_t v = 0; v < n; ++v) {
      const auto endpoints = k - static_cast<std::size_t>(sampled[v]);
      const Exact factor = scale * (n - 1) / endpoints;
      const auto dependency = number(after[v], "augmented score") - number(before[v], "base score");
      const auto value = dependency * factor.convert_to<double>();
      const Exact error = abs(Exact(value) - check[v] * factor);
      if (!std::isfinite(value) || value < 0 || error > Exact(1) / 1000000000)
        throw Failure("correctness_mismatch", "NetworKit sampled dependency check failed");
      max_error = std::max(max_error, error.convert_to<double>());
      scores.push_back(value);
    }
    auto result = output(graph, scores,
        {{"normalized", normalized}, {"normalization", "standard"}, {"weight_mode", mode},
         {"sampling_method", "standard"}, {"sample_size", k}, {"random_seed", seed}},
        {{"centrality_measure", "betweenness"}, {"direction_mode", graph.directed() ? "preserve" : "undirected"},
         {"weight_semantics", "unweighted"}, {"include_endpoints", false}, {"normalized", normalized},
         {"source_set", "uniform_sample_without_replacement"}, {"sampled_sources", sources},
         {"parallel_edges", "collapse"}, {"self_loops", "discard"},
         {"estimator", "Source-conditioned Brandes, scaled by (n-1)/(k-I[v sampled]) before normalization"},
         {"sampling_bound", nullptr}}, work);
    result["quality"] = k == n ? "numerical" : "approximate";
    result["diagnostics"] = json::object{
        {"solver", "NetworKit::Betweenness"}, {"sampler", "NetworKit::GraphTools::randomNodes"},
        {"sampled", k != n}, {"upstream_source_sampling", true}, {"upstream_threads", 1},
        {"brandes_runs", 2}, {"source_copies", k}, {"confidence_guarantee", false},
        {"verification", "exact rational dependencies for the disclosed sources"},
        {"max_arithmetic_error", max_error}, {"arithmetic_error_limit", 1e-9}};
    return result;
  }
  if (backend == "networkit-kadabra") {
    if (mode != "unweighted" || graph.directed() || n < 4 || n > 64 ||
        (args.contains("sample_size") && !args.at("sample_size").is_null()))
      throw Failure("unsupported_input", "KADABRA requires 4..64 undirected vertices, unit distances and adaptive sampling");
    const auto seed = args.contains("random_seed") ? uint(args.at("random_seed"), "random_seed") : 42;
    work.tick_product({n, n + graph.edge_count()});
    const auto response = networkit_call(*adapter_input, false, "kadabra", {{"seed", seed}}, work);
    const auto samples = uint(response.at("sample_count"), "sample count");
    const auto& estimated = response.at("scores").as_array();
    const auto& reference = response.at("verification_scores").as_array();
    if (estimated.size() != n || reference.size() != n || !samples)
      throw Failure("correctness_mismatch", "Incomplete KADABRA response");
    work.tick(samples);
    // SpSampler draws distinct endpoints among n*(n-1) ordered pairs.
    // This upstream implementation doubles the hit frequency on undirected
    // input. Remove that factor and exclude endpoint pairs for each vertex.
    const double frequency_scale = n / (2.0 * (n - 2));
    const double raw_scale = (n - 1) * (n - 2) / 2.0;
    std::vector<double> scores;
    double max_error = 0;
    for (std::size_t i = 0; i < n; ++i) {
      const auto value = number(estimated[i], "KADABRA score") * frequency_scale;
      const auto exact = number(reference[i], "normalized Brandes score");
      max_error = std::max(max_error, std::abs(value - exact));
      if (value < 0 || value > 1 || exact < 0 || exact > 1 || max_error > .01)
        throw Failure("correctness_mismatch", "KADABRA failed the normalized range or 0.01 absolute error check");
      scores.push_back(normalized ? value : value * raw_scale);
    }
    auto result = output(graph, scores,
        {{"normalized", normalized}, {"normalization", "standard"}, {"weight_mode", mode},
         {"sampling_method", "kadabra"}, {"sample_size", nullptr}, {"random_seed", seed}},
        {{"centrality_measure", "betweenness"}, {"direction_mode", "undirected"},
         {"weight_semantics", "unweighted"}, {"normalized", normalized}, {"include_endpoints", false},
         {"source_set", "adaptive_uniform_distinct_endpoint_pairs"}, {"parallel_edges", "collapse"},
         {"self_loops", "discard"}, {"estimator", "NetworKit::KadabraBetweenness"},
         {"sampling_bound", nullptr}}, work);
    result["quality"] = "approximate";
    result["diagnostics"] = json::object{
        {"solver", "NetworKit::KadabraBetweenness"}, {"sampled", true}, {"upstream_threads", 1},
        {"sample_count_including_pilot", samples}, {"unique_shortest_paths_checked", true},
        {"sampler_error", .005}, {"sampler_delta", .01}, {"confidence_guarantee", false},
        {"verification", "NetworKit::Betweenness, all sources"},
        {"max_normalized_absolute_error", max_error}, {"normalized_error_limit", .01},
        {"output_error_limit", normalized ? .01 : .01 * raw_scale}};
    return result;
  }
  if (backend == "libcugraph-sampled-betweenness") {
    require(mode == "unweighted", "Sampled cuGraph betweenness supports unweighted paths");
    const auto k = uint(args.at("sample_size"), "sample_size");
    const auto seed = args.contains("random_seed") ? uint(args.at("random_seed"), "random_seed") : 42;
    const auto computed = cugraph_sampled_betweenness(*adapter_input, k, seed, normalized, device, work);
    for (const auto value : computed.values)
      if (!std::isfinite(value) || value < 0)
        throw Failure("correctness_mismatch", "Sampled betweenness returned a non-finite or negative score");
    json::array sources;
    for (const auto v : computed.sources) sources.push_back(id_json(graph.external_id(v)));
    auto result = output(graph, computed.values,
        {{"normalized", normalized}, {"weight_mode", mode}, {"sample_size", k}, {"random_seed", seed}},
        {{"centrality_measure", "betweenness"}, {"direction_mode", graph.directed() ? "preserve" : "undirected"},
         {"weight_semantics", "unweighted"}, {"include_endpoints", false}, {"normalized", normalized},
         {"source_set", "uniform_sample_without_replacement"}, {"sampled_sources", sources},
         {"parallel_edges", "minimum_length"}, {"self_loops", "discard"},
         {"estimator", "Source-conditioned Brandes sum; rescale by (n-1)/(k-I[v sampled]), then apply the all-source normalization"},
         {"sampling_bound", nullptr}}, work);
    result["quality"] = k == n ? "numerical" : "approximate";
    result["diagnostics"] = json::object{{"sampled", k != n}, {"upstream_source_sampling", true},
                                         {"arithmetic", "float64"}, {"confidence_guarantee", false}};
    return result;
  }
  // Both CPU and adapters supply ordered-pair accumulation. Undirected raw
  // scores divide by two; normalized scores divide by (n-1)(n-2) in both cases.
  Exact scale = graph.directed() ? Exact(1) : Exact(1) / 2;
  if (normalized) scale = n < 3 ? Exact(0) : Exact(1) / (Integer(n - 1) * (n - 2));
  const json::object parameters{{"normalized", normalized}, {"weight_mode", mode}};
  const json::object definition{
      {"centrality_measure", "betweenness"},
      {"direction_mode", graph.directed() ? "preserve" : "undirected"},
      {"weight_semantics", mode == "edge_weight" ? "positive_distance" : "unweighted"},
      {"normalized", normalized},
      {"include_endpoints", false},
      {"source_set", "all_vertices"},
      {"parallel_edges", "minimum_length"},
      {"self_loops", "discard"}};
  if (backend == "cpp") {
    auto scores = cpu_betweenness(WeightedCsrInput(std::get<CsrView>(cpu_input->view)), mode == "edge_weight", work);
    for (auto& value : scores) {
      work.tick();
      value *= scale;
    }
    auto result = output(graph, scores, parameters, definition, work);
    result["diagnostics"] = json::object{
        {"arithmetic",
         "exact rational over admitted binary64 lengths; unbounded integer path counts"}};
    return result;
  }
  const auto& input = *adapter_input;
  std::vector<double> scores;
  if (backend == "gapbs") {
    if (mode != "unweighted" || !n || n > gapbs_bc_limit ||
        (args.contains("sample_size") && !args.at("sample_size").is_null()))
      throw Failure("unsupported_input", "GAPBS requires all sources and unweighted input with 1..64 vertices");
    std::uint64_t arcs = 0, active = 0;
    for (const auto& row : input.rows) {
      arcs += row.size();
      active += !row.empty();
    }
    work.tick_product({3, active, n + arcs});
    const auto response = gapbs_call(input, "bc", {}, work);
    const auto mass = uint(response.at("interior_mass"), "interior mass");
    for (const auto& x : response.at("values").as_array()) scores.push_back(number(x, "betweenness"));
    if (scores.size() != n || active != uint(response.at("nonempty_sources"), "sources") ||
        std::abs(std::accumulate(scores.begin(), scores.end(), 0.0) - mass) > 1.e-5 * std::max(1., double(mass)))
      throw Failure("correctness_mismatch", "Invalid GAPBS dependency totals");
    for (auto& score : scores) {
      if (!std::isfinite(score) || score < 0 || score > (n > 2 ? (n-1)*(n-2)*1.00001 : 0.))
        throw Failure("correctness_mismatch", "GAPBS score outside the ordered pair range");
      score *= scale.convert_to<double>();
    }
    auto result = output(graph, scores, parameters, definition, work);
    result["diagnostics"] = json::object{
        {"solver", "GAPBS Brandes + PBFS"}, {"sampled", false}, {"nonempty_sources", active},
        {"ordered_interior_mass", mass}, {"source_mass_verified", true},
        {"arithmetic", "float32 dependencies with float64 path counts, aggregation and scaling"}};
    return result;
  }
  if (backend == "hornet") {
    if (mode != "unweighted" || (args.contains("sample_size") && !args.at("sample_size").is_null()))
      throw Failure("unsupported_input", "Hornet betweenness requires all sources and unweighted input");
    scores = hornet_call(input, "bc", 0, device, work);
  } else if (backend == "gunrock") {
    scores = gunrock_call(input, "bc", device, work).values;
  } else if (backend == "turbo-bc") {
    MiningGraph adjacency(input.rows.size());
    for (VertexIndex u = 0; u < input.rows.size(); ++u)
      for (const auto& arc : input.rows[u]) {
        work.tick();
        adjacency[u].push_back(arc.target);
      }
    scores = original_betweenness(adjacency, device, work);
  } else if (backend == "lagraph") {
    if(mode!="unweighted" || n>2048 || (args.contains("sample_size")&&!args.at("sample_size").is_null()))
      throw Failure("unsupported_input","LAGraph betweenness supports all-source unweighted input up to 2048 vertices");
    work.tick(n*n);
    const auto response=lagraph_call(input,false,"betweenness",{},work);
    for(const auto& x:response.at("values").as_array())scores.push_back(number(x,"betweenness"));
  } else if (backend == "networkit-brandes-betweenness") {
    const auto response=networkit_call(input,mode=="edge_weight","brandes",{},work);
    for(const auto& x:response.at("scores").as_array()) scores.push_back(number(x,"betweenness"));
  } else
    scores = cugraph_betweenness(input, device, work);
  require(scores.size() == n, "GPU betweenness returned an incomplete score vector");
  for (auto& value : scores) {
    work.tick();
    value *= scale.convert_to<double>();
    if (!std::isfinite(value) || value < 0)
      throw Failure("correctness_mismatch",
                    "GPU betweenness returned a non-finite or negative score");
  }
  auto result = output(graph, scores, parameters, definition, work);
  result["diagnostics"] = json::object{
      {"solver",backend=="hornet"?"Hornet::BCCentrality::getDeltas(one-way entry per source)":backend=="gunrock"?"gunrock::bc::run(all sources)":backend=="lagraph"?"LAGr_Betweenness(all vertices)":"native_brandes"},
      {"arithmetic",
       backend == "turbo-bc" ? "float32 upstream accumulation; float64 normalization" : "float64"},
      {"sampled", false}};
  return result;
}

json::object degree_centrality(const Graph& graph, const json::object& args, const std::string& backend,
                               int device, Work& work) {
  fields(args, {"normalized", "direction_mode", "normalization"});
  require(!args.contains("normalization") || string(args.at("normalization"), "normalization") == "standard", "Bipartite normalization requires a supporting backend");
  const bool normalized = boolean(args, "normalized", true);
  const auto direction = args.contains("direction_mode")
                             ? string(args.at("direction_mode"), "direction_mode")
                             : "outgoing";
  require(direction == "outgoing" || direction == "incoming" || direction == "both" ||
              direction == "undirected_projection",
          "Unknown direction_mode");
  work.output(graph.vertex_count());
  std::vector<Exact> scores(graph.vertex_count(), 0);
  if (backend == "libcugraph") {
    const auto input = weighted_graph(graph, false, false, "collapse", direction, work);
    const auto counts = cugraph_degrees(input, direction == "both", device, work);
    require(counts.size() == scores.size(), "cuGraph returned incomplete degree scores");
    for (std::size_t i = 0; i < scores.size(); ++i) scores[i] = counts[i];
  } else {
    const auto view = consume_view(graph, degree_profile(direction), work, ViewBudget::weighted_adjacency);
    const WeightedCsrInput input(std::get<CsrView>(view->view));
    for (VertexIndex u = 0; u < input.rows.size(); ++u) {
      work.tick(input.rows[u].size() + 1);
      scores[u] += input.rows[u].size();
      if (direction == "both" && graph.directed())
        for (const auto& arc : input.rows[u]) ++scores[arc.target];
    }
  }
  if (normalized && graph.vertex_count() > 1)
    for (auto& score : scores) score /= graph.vertex_count() - 1;
  return output(graph, scores, {{"normalized", normalized}, {"direction_mode", direction}},
                {{"centrality_measure", "degree"},
                 {"direction_mode", direction},
                 {"weight_semantics", "unweighted"},
                 {"normalized", normalized},
                 {"normalization_denominator",
                  std::max<std::size_t>(1, graph.vertex_count() ? graph.vertex_count() - 1 : 0)},
                 {"parallel_edges", "collapse"},
                 {"self_loops", "discard"}},
                work);
}
}  // namespace graphmine::runtime
