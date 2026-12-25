#include <queue>

#include "family_util.hpp"
#include "native_random.hpp"
#include "signed_input.hpp"
#include "thirdparty/signed_gpu.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
constexpr const char* weighted_spec = R"({"kind":"coo","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:sum","weights":"rational_exact","nonnegative_weights":true,"edge_ids":true})";
constexpr const char* unweighted_spec = R"({"kind":"coo","direction":"keep","self_loops":"drop",
  "parallel_edges":"collapse:first","weights":"rational_exact","weight_source":"unit",
  "nonnegative_weights":true,"edge_ids":true})";
const ViewProfile community_weighted{"community-detection:cpp:edge_weight", {"community-detection"}, weighted_spec};
const ViewProfile community_unweighted{"community-detection:cpp:unweighted", {"community-detection"}, unweighted_spec};
const ViewProfile partition_weighted{"balanced-partitioning:cpp:edge_weight", {"balanced-partitioning"}, weighted_spec};
const ViewProfile partition_unweighted{"balanced-partitioning:cpp:unweighted", {"balanced-partitioning"}, unweighted_spec};
const ViewProfile signed_weighted{"signed-balance:cpp:edge_weight", {"signed-balance"},
  R"({"kind":"coo","direction":"symmetrize","self_loops":"drop","parallel_edges":"collapse:sum",
       "weights":"rational_exact","nonnegative_weights":true,"labels":["edge_label"]})"};
const ViewProfile signed_unweighted{"signed-balance:cpp:unweighted", {"signed-balance"},
  R"({"kind":"coo","direction":"symmetrize","self_loops":"drop","parallel_edges":"collapse:first",
       "weights":"rational_exact","weight_source":"unit","nonnegative_weights":true,"labels":["edge_label"]})"};
json::object assignment_output(const Graph& graph, const std::vector<std::size_t>& assignment,
                               json::object args, json::object data, Work& work,
                               const char* quality = "exact") {
  require(assignment.size() == graph.vertex_count(), "Partition did not cover every vertex");
  std::map<std::size_t, std::size_t> labels;
  std::vector<Vertices> groups;
  json::array rows, group_rows;
  for (VertexIndex v = 0; v < graph.vertex_count(); ++v) {
    auto [it, inserted] = labels.emplace(assignment[v], labels.size());
    if (inserted) groups.emplace_back();
    groups[it->second].push_back(v);
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"part", it->second}});
  }
  for (const auto& group : groups)
    group_rows.push_back(
        json::object{{"group", group_rows.size()}, {"vertices", ids(graph, group)}});
  work.output(2 * graph.vertex_count() + groups.size());
  data["partition_assignment"] = rows;
  data["groups"] = group_rows;
  return output(args, data,
                {{"partition", result_port("vertex_partition", rows)},
                 {"groups", result_port("vertex_groups", group_rows)}},
                true, quality);
}
}  // namespace
SignedInput signed_input(const Graph& graph, bool weighted, Work& work) {
  // These keys only validate sign consistency; no graph input is built here.
  // The factory owns projection, loop removal, weight casts and aggregation.
  std::map<std::pair<VertexIndex,VertexIndex>,bool> signs;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    require(edge.type && (*edge.type == "positive" || *edge.type == "negative"),
            "Every edge requires type positive or negative");
    require(!weighted || edge.weight.value_or(1) >= 0,"Frustration costs must be nonnegative");
    const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u == v) continue;
    const auto [it,inserted] = signs.emplace(std::minmax(u,v),*edge.type == "negative");
    require(inserted || it->second == (*edge.type == "negative"),
            "Contradictory parallel signed edges require a resolution policy");
  }
  const auto input = consume_view(graph,weighted ? signed_weighted : signed_unweighted,
                                  work,ViewBudget::algorithm_owned);
  const auto& view = std::get<CooView>(input->view);
  const auto& weights = std::get<std::vector<RationalWeight>>(view.weights);
  SignedInput result;
  for (std::size_t i=0; i<view.src.size(); ++i) {
    if (view.src[i] > view.dst[i]) continue;
    const bool negative = view.side_tables.edge_label_dictionary.at(view.side_tables.edge_label->at(i)) == "negative";
    result.emplace(std::make_pair(view.src[i],view.dst[i]),SignedInputEdge{view.src[i],view.dst[i],negative,
      Exact(Integer(weights[i].numerator))/Integer(weights[i].denominator)});
  }
  return result;
}
json::object community_detection(const Graph& graph, const json::object& args, const std::string& backend,
                                 int device, Work& work) {
  if(backend.rfind("libcugraph-spectral-",0)==0)return cugraph_next_extension("community-detection",graph,args,backend,device,work);
  using namespace family_util;
  fields(args, {"quality_function", "resolution", "weight_mode", "solution_quality", "seed", "method", "label_propagation_iterations", "num_communities"});
  const bool igraph_profile=backend.rfind("igraph-",0)==0;
  require(igraph_profile || !args.contains("num_communities") || args.at("num_communities").is_null(), "num_communities requires a supporting community method");
  require(!graph.directed(), "Community detection requires undirected input");
  const auto objective =
      choice(args, "quality_function", "modularity", {"modularity", "constant_potts_model"});
  const auto weight_mode = choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"});
  const auto requested = choice(args, "solution_quality", "heuristic", {"exact", "heuristic"});
  const Exact resolution =
      args.contains("resolution") ? exact_number(args.at("resolution"), "resolution") : Exact(1);
  require(resolution > 0, "resolution must be positive");
  const auto seed = natural(args, "seed", 0);
  const auto n = graph.vertex_count();
  const auto normalized = backend == "cpp"
    ? edges(graph, weight_mode == "edge_weight" ? community_weighted : community_unweighted, work)
    : edges(graph, weight_mode == "edge_weight", work);
  std::vector<Exact> degrees(n, 0);
  Exact total = 0;
  for (const auto& edge : normalized) {
    degrees[edge.u] += edge.weight;
    degrees[edge.v] += edge.weight;
    total += edge.weight;
  }
  std::vector<std::size_t> selected(n);
  std::iota(selected.begin(), selected.end(), 0);
  const bool nk_modularity = backend == "networkit-louvain-leiden-networkit";
  const bool leiden = nk_modularity && args.contains("method") && args.at("method") == "leiden";
  if (nk_modularity) {
    require(leiden || !args.contains("method") || args.at("method") == "objective_optimization" ||
            args.at("method") == "louvain", "NetworKit requires objective_optimization, louvain or leiden");
    require(objective == "modularity" && requested == "heuristic", "NetworKit supports heuristic modularity only");
    if (leiden) {
      const auto volume = 2 * total.convert_to<double>();
      const auto gamma = resolution.convert_to<double>();
      require(n <= 1000000 && volume > 0 && std::isfinite(volume) &&
              gamma > 0 && std::isfinite(gamma * volume * volume) && std::isfinite(1. / volume),
              "ParallelLeiden requires positive finite volume and resolution, and at most one million vertices");
      for (const auto& edge : normalized)
        require(edge.weight.convert_to<double>() > 0, "ParallelLeiden requires positive normalized edge weights");
    }
    require(!args.contains("label_propagation_iterations"),"Label iteration limit requires label propagation");
  }
  const bool labels = backend == "networkit-label-propagation-lpa" || backend == "lagraph";
  const auto label_limit = natural(args, "label_propagation_iterations", 1000, 1);
  std::optional<std::uint64_t> label_iterations;
  std::optional<double> map_codelength;
  if(igraph_profile) {
    selected=igraph_communities(graph,args,backend,work);
  } else if (backend == "infomap") {
    const auto flow_total = total.convert_to<long double>();
    if (!std::isfinite(flow_total) || flow_total > std::numeric_limits<double>::max()/2)
      throw Failure("unsupported_input", "Infomap degree sum exceeds float64 range");
    for (const auto& edge : normalized)
      if (edge.weight <= 0 || edge.weight.convert_to<double>() <= 0)
        throw Failure("unsupported_input", "Infomap requires positive representable normalized edge weights");
    const auto input = weighted_graph(graph, weight_mode == "edge_weight", true,
                                     weight_mode == "edge_weight" ? "sum" : "min", "outgoing", work);
    const auto response = infomap_call(input, weight_mode == "edge_weight", "infomap", {{"seed", seed}}, work);
    const auto& assignment = response.at("assignment").as_array();
    if (assignment.size() != n) throw Failure("backend_failure", "Infomap omitted vertices");
    std::map<std::uint64_t, std::size_t> canonical;
    for (VertexIndex v = 0; v < n; ++v) {
      work.tick();const auto raw = uint(assignment[v], "Infomap module");
      if (raw > n) throw Failure("backend_failure", "Invalid Infomap module label");
      selected[v] = canonical.emplace(raw, canonical.size()).first->second;
    }
    // Independent two-level map-equation check on the original normalized
    // undirected graph. This evaluates a returned partition; it never searches.
    long double checked = 0;
    if (total > 0) {
      std::vector<long double> mass(canonical.size(), 0), boundary(canonical.size(), 0);
      const auto xlogx = [](long double x) { return x > 0 ? x*std::log2(x) : 0.L; };
      for (VertexIndex v = 0; v < n; ++v) {
        const long double probability = degrees[v].convert_to<long double>()/(2*flow_total);
        mass[selected[v]] += probability;checked -= xlogx(probability);
      }
      for (const auto& edge : normalized) {
        work.tick();if (selected[edge.u] == selected[edge.v]) continue;
        const long double q = edge.weight.convert_to<long double>()/(2*flow_total);
        boundary[selected[edge.u]] += q;boundary[selected[edge.v]] += q;
      }
      long double exits = 0;
      for (std::size_t i=0;i<mass.size();++i) {
        exits += boundary[i];checked += xlogx(mass[i]+boundary[i])-2*xlogx(boundary[i]);
      }
      checked += xlogx(exits);
    }
    const auto reported = number(response.at("codelength_bits"), "Infomap codelength");
    if (!std::isfinite(reported) || std::fabs(checked-reported) > 1e-8L*(1+std::fabs(checked)))
      throw Failure("backend_failure", "Infomap codelength differs from independent map-equation evaluation");
    map_codelength = reported;
  } else if (labels || nk_modularity) {
    const auto input = weighted_graph(graph, weight_mode == "edge_weight", true,
                                     weight_mode == "edge_weight" ? "sum" : "min", "outgoing", work);
    const auto response = (backend == "lagraph" ? lagraph_call : networkit_call)(input, weight_mode == "edge_weight", leiden ? "leiden" : nk_modularity ? "plm" : "label_propagation",
                                        {{"max_iterations", label_limit}, {"seed", seed}, {"resolution", display_number(resolution)}}, work);
    const auto& assignment = response.at("assignment").as_array();
    if (assignment.size() != n) throw Failure("correctness_mismatch", "Incomplete community partition");
    for (VertexIndex v = 0; v < n; ++v) {
      selected[v] = uint(assignment[v], "community label");
      if (selected[v] >= n) throw Failure("correctness_mismatch", "Invalid upstream community label");
    }
    if (!response.at("iterations").is_null())
      label_iterations = uint(response.at("iterations"), "label iterations");
  } else if (backend == "libcugraph-ensemble-clustering-ecg" ||
             backend == "libcugraph-leiden-community-detection" ||
             backend == "libcugraph-louvain-modularity-optimization") {
    const auto method = string(args.at("method"), "method");
    const auto input = weighted_graph(graph, weight_mode == "edge_weight", true,
        weight_mode == "edge_weight" ? "sum" : "min", "outgoing", work);
    selected = cugraph_communities(input, method, resolution.convert_to<double>(), seed, device, work);
  } else if (backend != "cpp") selected = original_communities(graph, args, backend, device, work);
  Exact best = 0;
  bool optimal = n == 0 || total == 0;
  if (total > 0 && backend != "cpp") {
    // Certify a GPU partition in O(V+E), without the CPU search's dense
    // pair-objective matrix or a global-optimum claim.
    std::map<std::size_t, Exact> volume, internal;
    for (VertexIndex v = 0; v < n; ++v) { work.tick(); volume[selected[v]] += degrees[v]; }
    for (const auto& edge : normalized) {
      work.tick();
      if (selected[edge.u] == selected[edge.v]) internal[selected[edge.u]] += edge.weight;
    }
    for (const auto& [part, degree] : volume)
      best += internal[part] / total - resolution * degree * degree / (4 * total * total);
    optimal = false;
  } else if (total > 0) {
    work.tick(n * n);
    std::vector<std::vector<Exact>> pair(n, std::vector<Exact>(n, 0));
    for (const auto& edge : normalized) pair[edge.u][edge.v] = edge.weight;
    Exact offset = 0;
    for (VertexIndex u = 0; u < n; ++u) {
      if (objective == "modularity")
        offset -= resolution * degrees[u] * degrees[u] / (4 * total * total);
      for (VertexIndex v = u + 1; v < n; ++v) {
        if (objective == "modularity")
          pair[u][v] =
              pair[u][v] / total - resolution * degrees[u] * degrees[v] / (2 * total * total);
        else
          pair[u][v] -= resolution;
        pair[v][u] = pair[u][v];
      }
    }
    auto score = [&](const std::vector<std::size_t>& parts) {
      Exact value = offset;
      for (VertexIndex u = 0; u < n; ++u)
        for (VertexIndex v = u + 1; v < n; ++v) {
          work.tick();
          if (parts[u] == parts[v]) value += pair[u][v];
        }
      return value;
    };
    best = score(selected);
    if (requested == "exact") {
      partitions(n, 1, n, work, [&](const auto& parts) {
        const auto value = score(parts);
        if (value > best) {
          best = value;
          selected = parts;
        }
      });
      optimal = true;
    } else {
      NativeRandom random(json::object{{"random_seed", seed}});
      auto order = all_vertices(graph);
      random.shuffle(order, work);
      // Positive-gain single-vertex moves terminate because the exact objective
      // strictly increases over a finite set of partitions. No optimality claim.
      for (;;) {
        bool changed = false;
        for (const auto u : order) {
          work.tick(n);
          std::vector<Exact> gain(n, 0);
          std::vector<bool> occupied(n, false);
          for (VertexIndex v = 0; v < n; ++v) {
            occupied[selected[v]] = true;
            if (u != v) gain[selected[v]] += pair[u][v];
          }
          auto target = selected[u];
          const auto current = gain[target];
          Exact improvement = 0;
          for (std::size_t p = 0; p < n; ++p) {
            work.tick();
            const Exact delta = (occupied[p] ? gain[p] : Exact(0)) - current;
            if (delta > improvement) {
              improvement = delta;
              target = p;
            }
          }
          if (improvement > 0) {
            selected[u] = target;
            best += improvement;
            changed = true;
          }
        }
        if (!changed) break;
      }
      if (score(selected) != best)
        throw Failure("correctness_mismatch", "Community objective failed recomputation");
    }
  }
  if (backend == "infomap" || igraph_profile) optimal = false;
  json::object data{
      {"community_count", std::set<std::size_t>(selected.begin(), selected.end()).size()},
      {"quality_function", objective},
      {"optimal", optimal}};
  if (map_codelength) data["codelength_bits"] = *map_codelength;
  exact_field(data, "quality_score", best);
  auto result = assignment_output(graph, selected,
                                  {{"quality_function", objective},
                                   {"resolution", display_number(resolution)},
                                   {"weight_mode", weight_mode},
                                   {"solution_quality", requested},
                                   {"seed", seed}},
                                  data, work, backend == "infomap" || igraph_profile ? "approximate" : optimal ? "exact" : "heuristic");
  json::array communities;
  for (const auto& row : result.at("result").as_object().at("partition_assignment").as_array())
    communities.push_back(json::object{{"vertex", row.as_object().at("vertex")},
                                       {"community", row.as_object().at("part")}});
  result.at("result").as_object()["community_by_vertex"] = communities;
  result["diagnostics"] = json::object{
      {"solver", backend != "cpp" ? backend : optimal ? "native_exact_partition_search" : "native_positive_gain_vertex_moves"},
      {"arithmetic", "exact rational"}};
  if (backend == "libcugraph-ensemble-clustering-ecg" ||
      backend == "libcugraph-leiden-community-detection" ||
      backend == "libcugraph-louvain-modularity-optimization") {
    const auto method = string(args.at("method"), "method");
    result.at("parameters").as_object()["method"] = method;
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["arithmetic"] = "float64 upstream optimization; exact rational recomputed modularity";
    diagnostics["upstream_max_level"] = 100;
    diagnostics["upstream_threshold"] = method == "leiden" ? json::value(nullptr) : json::value(1e-7);
    if (method == "leiden") diagnostics["upstream_theta"] = 1.0;
    if (method == "ecg") {
      diagnostics["upstream_ensemble_size"] = 16;
      diagnostics["upstream_min_weight"] = 0.05;
      diagnostics["quality_score_role"] = "diagnostic modularity on original normalized weights; ECG optimizes ensemble reweighted edges";
    }
  }
  if(igraph_profile) {
    auto& parameters=result.at("parameters").as_object();
    parameters["method"]=args.contains("method")?args.at("method"):json::value("objective_optimization");
    parameters["num_communities"]=args.contains("num_communities")?args.at("num_communities"):json::value(nullptr);
    auto& diagnostics=result.at("diagnostics").as_object();
    diagnostics["arithmetic"]="unchanged float64 igraph hierarchy; exact rational modularity recomputation";
    diagnostics["quality_score_role"]=backend=="igraph-greedy-modularity-clauset"?"hierarchy selection objective; no global optimum":"diagnostic modularity; no global optimum";
    if(backend=="igraph-walktrap")diagnostics["walk_length"]=4;
    if(backend=="igraph-girvan-newman-edge")diagnostics["default_hierarchy_cut"]="first split into two groups on connected input";
  }
  if (map_codelength) {
    result.at("parameters").as_object()["method"] = "infomap";
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["solver"] = "unchanged InfomapWrapper::run; two-level map equation";
    diagnostics["arithmetic"] = "float64 upstream flow; long-double map-equation verification; exact rational modularity";
    diagnostics["quality_score_role"] = "diagnostic modularity; Infomap minimizes codelength_bits";
    diagnostics["upstream_threads"] = 1;diagnostics["num_trials"] = 1;
  }
  if (nk_modularity) {
    result.at("parameters").as_object()["method"] = args.contains("method") ? args.at("method") : json::value("objective_optimization");
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["solver"] = leiden ? "NetworKit::ParallelLeiden" : "NetworKit::PLM";
    diagnostics["arithmetic"] = "float64 solver with exact rational modularity verification";
    diagnostics["upstream_threads"] = 1;
    if (leiden) diagnostics["upstream_iteration_limit"] = 3;
  }
  if (labels) {
    result.at("parameters").as_object()["method"] = "label_propagation";
    result.at("parameters").as_object()["label_propagation_iterations"] = label_limit;
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["arithmetic"] = backend == "lagraph" ? "unweighted integer label counts; exact rational diagnostic modularity"
                                                    : "float64 label weights; exact rational diagnostic modularity";
    diagnostics["quality_score_role"] = "diagnostic; not the label-propagation objective";
    diagnostics["upstream_threads"] = 1;
    diagnostics["label_iterations"] = label_iterations ? json::value(*label_iterations) : json::value(nullptr);
    diagnostics["label_stability"] = !label_iterations ? "not reported by upstream"
        : *label_iterations < label_limit ? "upstream stopped before cap" : "not certified at cap";
  }
  return result;
}
json::object balanced_partitioning(const Graph& graph, const json::object& args, const std::string& backend,
                                   int, Work& work) {
  using namespace family_util;
  const bool upstream = backend == "metis" || backend == "kahip" || backend == "kaminpar";
  fields(args,
         {"num_parts", "balance_mode", "vertex_weights", "imbalance_tolerance", "edge_weight_mode",
          "objective", "solution_quality"},
         {"num_parts"});
  require(!graph.directed(), "Balanced partitioning requires undirected input");
  const auto k = natural(args, "num_parts", 2, 2), n = graph.vertex_count();
  require(k <= n, "num_parts exceeds vertex count");
  const auto balance_mode =
      choice(args, "balance_mode", "vertex_count", {"vertex_count", "vertex_weight"});
  const auto edge_mode =
      choice(args, "edge_weight_mode", "unweighted", {"unweighted", "edge_weight"});
  const auto objective = choice(args, "objective", "edge_cut", {"edge_cut", "normalized_cut"});
  const auto quality = choice(args, "solution_quality", "exact", {"exact", "approximate"});
  const Exact tolerance = decimal_number(
      args.contains("imbalance_tolerance") ? args.at("imbalance_tolerance") : json::value(0.03),
      "imbalance_tolerance");
  require(tolerance >= 0, "imbalance_tolerance must be nonnegative");
  std::vector<Exact> weights(n, 1);
  if (balance_mode == "vertex_count")
    require(!args.contains("vertex_weights") || args.at("vertex_weights").is_null(),
            "vertex_weights requires vertex_weight balance mode");
  else {
    require(args.contains("vertex_weights"), "vertex_weights is required");
    const auto values = vertex_values(graph, args.at("vertex_weights"), "vertex_weights");
    for (VertexIndex v = 0; v < n; ++v) {
      weights[v] = exact_number(values[v], "vertex weight");
      require(weights[v] >= 0, "Vertex weights must be nonnegative");
    }
  }
  Exact total = 0;
  for (const auto& weight : weights) total += weight;
  const Exact ideal = total / k;
  const Exact lower = std::max(Exact(0), Exact((1 - tolerance) * ideal)),
              upper = (1 + tolerance) * ideal;
  const auto normalized = backend == "cpp"
    ? edges(graph, edge_mode == "edge_weight" ? partition_weighted : partition_unweighted, work)
    : edges(graph, edge_mode == "edge_weight", work);
  std::optional<Exact> best;
  std::vector<std::size_t> selected;
  std::vector<Exact> best_sizes;
  Exact best_cut = 0;
  const auto evaluate = [&](const auto& parts) {
    work.tick(n);
    std::vector<Exact> sizes(k, 0), boundary(k, 0);
    for (VertexIndex v = 0; v < n; ++v) sizes[parts[v]] += weights[v];
    for (const auto& size : sizes)
      if (size < lower || size > upper || (objective == "normalized_cut" && size <= 0)) return;
    Exact cut = 0, value = 0;
    for (const auto& edge : normalized) {
      work.tick();
      if (parts[edge.u] != parts[edge.v]) {
        cut += edge.weight;
        boundary[parts[edge.u]] += edge.weight;
        boundary[parts[edge.v]] += edge.weight;
      }
    }
    if (objective == "edge_cut")
      value = cut;
    else
      for (std::size_t p = 0; p < k; ++p) value += boundary[p] / sizes[p];
    if (!best || value < *best) {
      best = value;
      selected = parts;
      best_sizes = sizes;
      best_cut = cut;
    }
  };
  if (upstream) {
    if (quality != "approximate" || objective != "edge_cut")
      throw Failure("unsupported_input", "Partitioner requires approximate edge_cut partitioning");
    constexpr std::int64_t limit = (std::int64_t{1} << 29) - 1;
    if (n > static_cast<std::size_t>(limit) || normalized.size() > static_cast<std::size_t>(limit))
      throw Failure("unsupported_input", "Partitioner vertex/edge count exceeds 2^29-1");
    const auto integral = [&](const Exact& value) {
      if (value <= 0 || value > limit)
        throw Failure("unsupported_input", "Partitioner weights must be positive integers with totals <= 2^29-1");
      const auto integer = value.convert_to<std::int64_t>();
      if (value != integer) throw Failure("unsupported_input", "Partitioner requires integral weights");
      return integer;
    };
    json::array vertex_weights, input_edges;
    if (total > limit) throw Failure("unsupported_input", "Partitioner vertex-weight total exceeds 2^29-1");
    for (const auto& weight : weights) { work.tick(); vertex_weights.push_back(integral(weight)); }
    Exact edge_total = 0;
    for (const auto& edge : normalized) {
      work.tick(); edge_total += edge.weight;
      if (edge_total > limit) throw Failure("unsupported_input", "Partitioner edge-weight total exceeds 2^29-1");
      input_edges.push_back(json::array{edge.u, edge.v, integral(edge.weight)});
    }
    // Upstream balances only an upper floating-point target. Validate the
    // original exact lower AND upper bounds independently before returning.
    const double upper_ratio = std::min(Exact(1 + tolerance), Exact(n)).convert_to<double>();
    const auto solver_call = backend == "kahip" ? kahip_call : backend == "kaminpar" ? kaminpar_call : metis_call;
    const auto response = solver_call(n, input_edges,
        {{"num_parts", k}, {"vertex_weights", vertex_weights}, {"upper_ratio", upper_ratio}}, work);
    const auto& labels = response.at("assignment").as_array();
    if (labels.size() != n) throw Failure("backend_failure", "Partitioner assignment omitted vertices");
    std::vector<std::size_t> parts;
    std::map<std::uint64_t, std::size_t> canonical;
    for (const auto& label : labels) {
      work.tick(); const auto id = uint(label, "Partitioner partition label");
      if (id >= k) throw Failure("backend_failure", "Partitioner returned an invalid part label");
      auto [it, inserted] = canonical.emplace(id, canonical.size());
      parts.push_back(it->second);
    }
    if (canonical.size() != k)
      throw Failure("backend_failure", "Partitioner did not produce the requested nonempty parts; infeasibility is not certified");
    evaluate(parts);
    if (!best)
      throw Failure("backend_failure", "Partitioner output violates GraphMine's exact lower or upper balance bound; infeasibility is not certified");
    if (best_cut != exact_number(response.at("edge_cut"), "Partitioner cut"))
      throw Failure("backend_failure", "Partitioner edge cut disagrees with the independently recomputed objective");
  } else {
    partitions(n, k, k, work, evaluate);
  }
  json::object resolved{
      {"num_parts", k},
      {"balance_mode", balance_mode},
      {"vertex_weights",
       args.contains("vertex_weights") ? args.at("vertex_weights") : json::value(nullptr)},
      {"imbalance_tolerance",
       args.contains("imbalance_tolerance") ? args.at("imbalance_tolerance") : json::value(0.03)},
      {"edge_weight_mode", edge_mode},
      {"objective", objective},
      {"solution_quality", quality}};
  if (!best)
    return output(resolved,
                  {{"feasible", false},
                   {"balanced", false},
                   {"infeasibility_certified", true},
                   {"partition_assignment", json::array{}},
                   {"part_sizes", json::array{}},
                   {"objective_value", nullptr},
                   {"optimal", false}},
                  {});
  json::array sizes, sizes_exact;
  Exact deviation = 0;
  for (const auto& size : best_sizes) {
    sizes.push_back(display_number(size));
    sizes_exact.push_back(fraction_json(size));
    if (ideal > 0) deviation = std::max(deviation, Exact(abs(size - ideal) / ideal));
  }
  json::object data{{"feasible", true},
                    {"balanced", true},
                    {"part_sizes", sizes},
                    {"part_sizes_exact", sizes_exact},
                    {"optimal", !upstream}};
  exact_field(data, "objective_value", *best);
  exact_field(data, "edge_cut", best_cut);
  exact_field(data, "imbalance_ratio", deviation);
  auto result = assignment_output(graph, selected, resolved, data, work,
                                  upstream ? "approximate" : "exact");
  if (upstream) result["diagnostics"] = json::object{
      {"solver", backend == "kahip" ? "unchanged kaffpa FAST" : backend == "kaminpar" ? "unchanged KaMinPar::compute_partition default context" : "unchanged METIS_PartGraphKway"}, {"seed", 0},
      {"independent_check", "partition coverage, nonempty parts, exact balance bounds and edge cut"},
      {"optimality", "not certified"}};
  return result;
}
json::object signed_balance(const Graph& graph, const json::object& args,
                            const std::string& backend, int device, Work& work) {
  using namespace family_util;
  fields(args, {"task", "weight_mode", "solution_quality"}, {"task"});
  require(!graph.directed(), "Signed balance requires undirected input");
  const auto task =
      choice(args, "task", "balance_check", {"balance_check", "frustration_minimization"});
  const auto weight_mode = choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"});
  const auto quality = choice(args, "solution_quality", "exact", {"exact", "approximate"});
  const auto edges = signed_input(graph,weight_mode == "edge_weight",work);
  const auto n = graph.vertex_count();
  const bool sampled = backend == "graphbplus" || backend == "ecl-sgb";
  const bool minimize = task == "frustration_minimization";
  std::vector<int> parity(n, -1);
  Vertices roots;
  if (sampled) {
    if (minimize && quality != "approximate")
      throw Failure("unsupported_input", "Signed GPU frustration minimization needs approximate quality");
    parity = signed_gpu_partition(edges, n, backend, device, work);
  } else {
    std::vector<std::vector<std::pair<VertexIndex, bool>>> adj(n);
    for (const auto& [_, edge] : edges) {
      adj[edge.u].emplace_back(edge.v, edge.negative);
      adj[edge.v].emplace_back(edge.u, edge.negative);
    }
    for (VertexIndex start = 0; start < n; ++start)
      if (parity[start] == -1) {
        roots.push_back(start);
        parity[start] = 0;
        std::queue<VertexIndex> queue;
        queue.push(start);
        while (!queue.empty()) {
          auto u = queue.front();
          queue.pop();
          for (const auto& [v, negative] : adj[u]) {
            work.tick();
            if (parity[v] < 0) {
              parity[v] = parity[u] ^ negative;
              queue.push(v);
            }
          }
        }
      }
  }
  auto score = [&](const auto& values) {
    Exact value = 0;
    for (const auto& [_, edge] : edges) {
      work.tick();
      if ((values[edge.u] != values[edge.v]) != edge.negative) value += edge.weight;
    }
    return value;
  };
  bool balanced = true;
  for (const auto& [_, edge] : edges)
    if ((parity[edge.u] != parity[edge.v]) != edge.negative) balanced = false;
  Exact best = score(parity);
  if (!sampled && !balanced && minimize) {
    Vertices free;
    for (VertexIndex v = 0; v < n; ++v)
      if (!std::binary_search(roots.begin(), roots.end(), v)) free.push_back(v);
    std::vector<int> trial(n, 0);
    std::vector<bool> bits(free.size(), false);
    for (;;) {
      work.tick();
      const auto value = score(trial);
      if (value < best) {
        best = value;
        parity = trial;
      }
      if (best == 0)
        break;  // Nonnegative costs certify this optimum, even when structurally unbalanced.
      std::size_t pos = 0;
      while (pos < free.size() && bits[pos]) {
        bits[pos] = false;
        trial[free[pos]] = 0;
        ++pos;
      }
      if (pos == free.size()) break;
      bits[pos] = true;
      trial[free[pos]] = 1;
    }
  }
  json::array rows, partition_rows, frustrated;
  for (VertexIndex v = 0; v < n; ++v) {
    const char* label = parity[v] ? "B" : "A";
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"faction", label}});
    partition_rows.push_back(
        json::object{{"vertex", id_json(graph.external_id(v))}, {"part", label}});
  }
  for (const auto& [_, edge] : edges)
    if ((parity[edge.u] != parity[edge.v]) != edge.negative) {
      json::object row{{"source", id_json(graph.external_id(edge.u))},
                       {"target", id_json(graph.external_id(edge.v))}};
      exact_field(row, "weight", edge.weight);
      frustrated.push_back(row);
    }
  work.output(rows.size() + frustrated.size());
  // If the tree forces a violated edge, every partition violates at least
  // one edge. This gives an additive bound even with zero frustration costs.
  Exact lower = 0;
  if (sampled && !balanced) {
    lower = best;
    for (const auto& entry : edges) lower = std::min(lower, entry.second.weight);
  }
  const bool certified = sampled ? best == lower : balanced || minimize;
  json::object data{{"balanced", balanced},
                    {"faction_assignment", rows},
                    {"frustrated_edges", frustrated},
                    {"optimal", !minimize || certified},
                    {"frustration_optimal", certified}};
  exact_field(data, "frustrated_weight", best);
  if (sampled && minimize) exact_field(data, "approximation_bound", best - lower);
  auto result = output({{"task", task}, {"weight_mode", weight_mode}, {"solution_quality", quality}},
                       data, {{"partition", result_port("vertex_partition", partition_rows)}},
                       true, sampled && minimize && !certified ? "approximate" : "exact");
  if (sampled) {
    json::object diagnostics{{"trees", 1}, {"balance_certificate", "sign-preserving tree and all edge signs checked"}};
    if (minimize) {
      exact_field(diagnostics, "frustration_lower_bound", lower);
      diagnostics["bound_kind"] = "additive_gap_upper_bound";
    }
    result["diagnostics"] = diagnostics;
  }
  return result;
}
}  // namespace graphmine::runtime
