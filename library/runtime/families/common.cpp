#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <queue>
#include <set>

#include "exact_number.hpp"
#include "family_util.hpp"
#include "internal.hpp"
#include "graphmine/views.hpp"
#include "catalog_data.hpp"

namespace graphmine::runtime {
double number(const json::value& value, const std::string& context) {
  require(value.is_number(), context + " must be numeric");
  const auto result = value.to_number<double>();
  require(std::isfinite(result), context + " must be finite");
  return result;
}
bool boolean(const json::object& values, const char* key, bool initial) {
  if (!values.contains(key)) return initial;
  require(values.at(key).is_bool(), std::string(key) + " must be boolean");
  return values.at(key).as_bool();
}
json::object result_port(const char* type, json::value value, bool complete) {
  return {{"type", type}, {"value", std::move(value)}, {"complete", complete}};
}
WeightedGraph weighted_graph(const Graph& graph, bool weighted, bool nonnegative,
                             const std::string& aggregation, const std::string& direction,
                             Work& work) {
  ViewSpec spec;
  spec.self_loops = "drop";
  spec.parallel_edges = aggregation == "min" || aggregation == "max" || aggregation == "sum"
                            ? "collapse:" + aggregation : "collapse:first";
  spec.direction = direction == "incoming" ? "reverse" :
                   direction == "undirected_projection" ? "symmetrize" : "keep";
  spec.weights = "f64";
  spec.weight_source = weighted ? "edge.weight" : "unit";
  spec.nonnegative_weights = nonnegative;
  ViewBuildOptions options;
  options.charge = [&](std::uint64_t amount) { work.tick(amount); };
  options.observe = [&](const ViewResult& view, bool hit, bool retained) {
    if (work.representations.size() >= 32) return;
    // The request fingerprint and implementation identify provenance; the
    // trailing native snapshot/spec is the actual shared-store identity.
    const auto key = work.input_fingerprint + ":" + implementation_sha256 + ":" +
                     view.snapshot_hash + ":standard-view-v2:" + view.canonical_spec;
    work.representations.push_back(json::object{
        {"kind", "weighted_adjacency"}, {"key", key}, {"hit", hit}, {"retained", retained},
        {"view", json::parse(view.canonical_spec)}, {"normalization", json::parse(view.normalization_json())}});
  };
  std::shared_ptr<const ViewResult> view;
  try { view = make_view(graph, spec, options); }
  catch (const std::invalid_argument& error) {
    const std::string message = error.what();
    if (message == "Graph view: f64 sum overflows")
      throw Failure("invalid_input", "Aggregated edge weight overflowed");
    if (message == "Graph view: This problem requires nonnegative edge weights")
      throw Failure("invalid_input", "This problem requires nonnegative edge weights");
    throw;
  }
  const auto& csr = std::get<CsrView>(view->view);
  const auto& weights = std::get<std::vector<double>>(csr.weights);
  WeightedGraph result{std::vector<std::vector<Arc>>(graph.vertex_count()), csr.directed};
  for (VertexIndex u = 0; u < result.rows.size(); ++u) {
    result.rows[u].reserve(csr.offsets[u + 1] - csr.offsets[u]);
    for (auto i = csr.offsets[u]; i < csr.offsets[u + 1]; ++i)
      result.rows[u].push_back({csr.indices[i], weights[i]});
  }
  return result;
}

std::string gpu_support_reason(const std::string& problem, const Graph& graph,
                               const json::object& args) {
  if (problem == "induced-subgraph" && args.contains("mode") && args.at("mode") == "induced")
    return "Explicit induced selection uses native CPU; GPU supports ego discovery";
  if (problem == "betweenness-centrality" && args.contains("weight_mode") &&
      args.at("weight_mode") == "edge_weight")
    return "Native GPU betweenness profiles support unweighted paths; positive weighted paths use "
           "exact C++ CPU code";
  if (problem == "link-prediction" && args.contains("scoring_measure") &&
      args.at("scoring_measure") != "jaccard" &&
      args.at("scoring_measure") != "overlap" && args.at("scoring_measure") != "sorensen")
    return "Native cuGraph link profiles support Jaccard, overlap and Sorensen";
  if (problem == "personalized-pagerank" && args.contains("dangling_policy") &&
      args.at("dangling_policy") == "redistribute_uniformly")
    return "The native libcugraph personalized PageRank profile does not expose custom dangling "
           "weights";
  if (problem == "single-source-shortest-paths" || problem == "many-source-shortest-paths") {
    const bool weighted = problem == "single-source-shortest-paths" ||
                          !args.contains("weight_mode") || args.at("weight_mode") == "edge_weight";
    if (!weighted) return {};
    bool integral = true;
    double maximum = 0;
    for (const auto& edge : graph.canonical().edges) {
      const auto weight = edge.weight.value_or(1);
      integral = integral && std::trunc(weight) == weight;
      maximum = std::max(maximum, std::abs(weight));
    }
    const auto bound =
        static_cast<long double>(maximum) *
        std::max<std::size_t>(1, graph.vertex_count() ? graph.vertex_count() - 1 : 0);
    if (bound >= std::numeric_limits<double>::max())
      return "Path costs may reach the float64 unreachable sentinel or overflow; use the native "
             "CPU implementation";
    if (integral && bound > 9007199254740992.0L)
      return "Integer path costs may exceed exact float64 range; use the native CPU implementation";
  }
  return {};
}
namespace {
bool shortest_path_counts_fit(const WeightedGraph& input, std::uint64_t limit, Work& work) {
  for (VertexIndex source = 0; source < input.rows.size(); ++source) {
    work.tick(input.rows.size());
    std::vector<std::int64_t> distance(input.rows.size(), -1);
    std::vector<std::uint64_t> paths(input.rows.size(), 0);
    std::queue<VertexIndex> queue;
    queue.push(source);
    paths[source] = 1;
    distance[source] = 0;
    while (!queue.empty()) {
      work.tick();
      const auto u = queue.front();
      queue.pop();
      for (const auto& arc : input.rows[u]) {
        work.tick();
        const auto v = arc.target;
        if (distance[v] < 0) {
          distance[v] = distance[u] + 1;
          queue.push(v);
        }
        if (distance[v] == distance[u] + 1) {
          if (paths[v] > limit - paths[u]) return false;
          paths[v] += paths[u];
        }
      }
    }
  }
  return true;
}
}  // namespace

std::string backend_support_reason(const std::string& problem, const std::string& backend,
                                   const Graph& graph, const json::object& args, Work& work) {
  if (problem == "single-source-shortest-paths" && args.contains("weight_policy") &&
      args.at("weight_policy") == "allow_negative" && backend != "lemon" && backend != "boost-bellman-ford-negative")
    return "Negative-weight shortest paths require a Bellman-Ford backend";
  if (backend == "lemon" || backend.rfind("lemon-", 0) == 0 || backend == "boost" || backend.rfind("boost-", 0) == 0) return {};
  if (backend == "igraph" || backend.rfind("igraph-",0)==0) {
    if (problem=="structural-holes" && args.contains("mode") && args.at("mode")!="constraint")
      return "igraph exposes constraint only; effective_size requires another backend";
    if (problem=="community-detection") {
      const std::map<std::string,std::string> methods{{"igraph-greedy-modularity-clauset","objective_optimization"},
        {"igraph-girvan-newman-edge","girvan_newman"},{"igraph-walktrap","walktrap"}};
      const auto method=args.contains("method")?string(args.at("method"),"method"):"objective_optimization";
      if (!methods.count(backend) || methods.at(backend)!=method)
        return "Explicit method must match the igraph community backend";
      if (graph.directed()) return "igraph community profiles require undirected input";
      if ((args.contains("quality_function") && args.at("quality_function")!="modularity") ||
          (args.contains("solution_quality") && args.at("solution_quality")!="heuristic") ||
          (args.contains("resolution") && number(args.at("resolution"),"resolution")!=1.) ||
          (args.contains("seed") && uint(args.at("seed"),"seed")!=0))
        return "igraph community profiles require heuristic modularity, resolution=1 and seed=0";
      if (args.contains("label_propagation_iterations"))
        return "igraph community profiles do not use a label iteration limit";
      if (backend=="igraph-greedy-modularity-clauset" && args.contains("num_communities") && !args.at("num_communities").is_null())
        return "igraph fastgreedy selects its upstream maximum-modularity hierarchy cut";
      if (backend=="igraph-girvan-newman-edge" && args.contains("weight_mode") && args.at("weight_mode")!="unweighted")
        return "igraph Girvan-Newman profile uses unweighted edge betweenness";
    }
    return {};
  }
  if (backend == "networkit-louvain-leiden-networkit") {
    if (args.contains("method") && args.at("method") != "objective_optimization")
      return "NetworKit PLM requires method=objective_optimization";
    return {};
  }
  if (backend == "networkit" && (problem=="k-core" || problem=="edge-betweenness-centrality" || problem=="group-centrality" || problem=="degree-assortativity-distribution" || problem=="community-quality-metrics")) return {};
  if (problem == "link-prediction") {
    const auto measure = args.contains("scoring_measure") ? string(args.at("scoring_measure"), "scoring_measure") : "jaccard";
    const std::map<std::string, std::string> profiles{
        {"libcugraph", "jaccard"},
        {"libcugraph-overlap-coefficient-link", "overlap"}, {"libcugraph-sorensen-dice-link", "sorensen"}};
    const auto selected = profiles.find(backend);
    if (selected != profiles.end() && measure != selected->second)
      return "This cuGraph backend requires scoring_measure=" + selected->second;
  }
  if (problem == "community-detection") {
    const auto method = args.contains("method") ? string(args.at("method"), "method") : "objective_optimization";
    if (method == "spectral" || method == "asynchronous_fluid" || method == "girvan_newman" || method == "walktrap")
      return "This community method requires a supporting backend";
    const std::map<std::string, std::string> profiles{
        {"libcugraph-ensemble-clustering-ecg", "ecg"},
        {"libcugraph-leiden-community-detection", "leiden"},
        {"libcugraph-louvain-modularity-optimization", "louvain"}};
    const auto selected = profiles.find(backend);
    if (selected != profiles.end() || method == "ecg" || method == "leiden" || method == "louvain") {
      if (selected == profiles.end() || selected->second != method)
        return "Explicit cuGraph community methods require their matching backend";
      if (args.contains("label_propagation_iterations"))
        return "label_propagation_iterations requires method=label_propagation";
      if ((args.contains("quality_function") && args.at("quality_function") != "modularity") ||
          (args.contains("solution_quality") && args.at("solution_quality") != "heuristic"))
        return "cuGraph community methods require heuristic modularity mode";
      if (method == "ecg" && args.contains("resolution") && number(args.at("resolution"), "resolution") > 1)
        return "The pinned cuGraph ECG profile requires resolution<=1";
      if (method == "louvain" && args.contains("seed") && uint(args.at("seed"), "seed") != 0)
        return "The pinned cuGraph Louvain API has no seed argument; only seed=0 is admitted";
    }
    const bool map_equation = args.contains("method") && args.at("method") == "infomap";
    if (map_equation != (backend == "infomap"))
      return map_equation ? "method=infomap requires the Infomap backend" : "Infomap requires explicit method=infomap";
    if (map_equation) {
      if (graph.directed()) return "Infomap profile requires undirected input";
      if (graph.vertex_count() == 0 || graph.vertex_count() > std::numeric_limits<unsigned>::max())
        return "Infomap profile requires 1..UINT32_MAX vertices";
      if ((args.contains("quality_function") && args.at("quality_function") != "modularity") ||
          (args.contains("resolution") && number(args.at("resolution"), "resolution") != 1) ||
          (args.contains("solution_quality") && args.at("solution_quality") != "heuristic"))
        return "Infomap optimizes the map equation; only diagnostic modularity at resolution=1 is supported";
      const auto seed = args.contains("seed") ? uint(args.at("seed"), "seed") : 0;
      if (!seed || seed > std::numeric_limits<unsigned>::max()) return "Infomap requires an explicit seed in 1..UINT32_MAX";
      if (args.contains("label_propagation_iterations")) return "Infomap does not use label_propagation_iterations";
      return {};
    }
    const bool labels = args.contains("method") && args.at("method") == "label_propagation";
    if (!labels && args.contains("label_propagation_iterations"))
      return "label_propagation_iterations requires method=label_propagation";
    if (labels != (backend == "networkit-label-propagation-lpa" || backend == "lagraph"))
      return labels ? "Label propagation requires a label-propagation backend"
                    : "This backend requires method=label_propagation";
    if (labels) {
      if (graph.directed()) return "Label propagation requires undirected input";
      if ((args.contains("quality_function") && args.at("quality_function") != "modularity") ||
          (args.contains("resolution") && number(args.at("resolution"), "resolution") != 1) ||
          (args.contains("solution_quality") && args.at("solution_quality") != "heuristic"))
        return "Label propagation is heuristic; only diagnostic modularity at resolution=1 is supported";
      if (backend == "lagraph") {
        if (args.contains("weight_mode") && args.at("weight_mode") != "unweighted")
          return "LAGraph CDLP supports unweighted label propagation only";
        if (args.contains("seed") && uint(args.at("seed"), "seed") != 0)
          return "LAGraph CDLP is deterministic and accepts only seed=0";
        if (args.contains("label_propagation_iterations") &&
            uint(args.at("label_propagation_iterations"), "label iterations") > static_cast<std::uint64_t>(std::numeric_limits<int>::max()))
          return "LAGraph label-propagation iteration limit must fit a positive int";
      }
      return {};
    }
  }
  if (problem == "eigenvector-centrality" || problem == "katz-centrality") {
    const bool uncapped = args.contains("max_iterations") && args.at("max_iterations").is_null();
    if (uncapped != (backend == "networkit"))
      return uncapped ? "This backend requires a finite max_iterations"
                      : "NetworKit requires explicit max_iterations=null; use a job timeout to bound execution";
    if (problem == "katz-centrality") {
      const bool offset = args.contains("baseline_mode") && args.at("baseline_mode") == "neighbor_offset";
      if (offset != (backend == "networkit"))
        return offset ? "neighbor_offset requires the NetworKit Katz backend"
                      : "The pinned NetworKit Katz routine requires baseline_mode=neighbor_offset";
      if (offset && args.contains("alpha") && number(args.at("alpha"), "alpha") <= 0)
        return "NetworKit treats alpha=0 as an automatic value; literal zero attenuation is unsupported";
    }
    if (backend == "networkit") return {};
  }
  if (problem == "betweenness-centrality") {
    const bool sampled = args.contains("sample_size") && !args.at("sample_size").is_null();
    if (sampled != (backend == "libcugraph-sampled-betweenness"))
      return sampled ? "sample_size requires the libcugraph-sampled-betweenness backend"
                     : "The sampled betweenness backend requires an explicit sample_size";
    if (sampled) {
      const auto k = uint(args.at("sample_size"), "sample_size"), n = graph.vertex_count();
      if (k < 2 || k > n) return "Sampled betweenness requires 2 <= sample_size <= vertex count";
      if (k == n - 1)
        return "The pinned cuGraph n-1-source rescaling is inconsistent; use at most n-2 sources or all n";
    }
  }
  if (backend == "networkit-brandes-betweenness") return {};
  if (backend == "fastqc") {
    if (graph.directed()) return "FastQC requires undirected input";
    if (args.contains("maximal_only") && !args.at("maximal_only").as_bool())
      return "FastQC enumerates globally maximal sets only";
    if (args.contains("maximum_size") && !args.at("maximum_size").is_null() &&
        uint(args.at("maximum_size"), "maximum_size") < graph.vertex_count())
      return "FastQC cannot reproduce maximality within a bounded maximum size";
    if (args.contains("gamma")) {
      const auto gamma=family_util::decimal_number(args.at("gamma"), "gamma");
      const auto floating=number(args.at("gamma"), "gamma");
      if(gamma<Exact(1)/2 || gamma>1) return "FastQC requires gamma in [0.5,1]";
      const auto minimum=args.contains("minimum_size") ? uint(args.at("minimum_size"),"minimum_size") : 2;
      for(std::uint64_t size=std::max<std::uint64_t>(minimum,2);size<=graph.vertex_count();++size) {
        work.tick();const auto threshold=std::ceil(floating*static_cast<double>(size-1));
        const Exact exact=gamma*(size-1);
        if(Exact(threshold)<exact || (threshold>0 && Exact(threshold-1)>=exact))
          return "FastQC float64 degree thresholds differ from the decimal-rational contract";
      }
    }
  }
  if (backend == "metis") {
    if (!args.contains("solution_quality") || args.at("solution_quality") != "approximate")
      return "METIS requires solution_quality=approximate";
    if (args.contains("objective") && args.at("objective") != "edge_cut")
      return "METIS supports objective=edge_cut only";
    return {};
  }
  if (backend == "networkit" || backend == "lagraph" || backend == "cuplex" || backend == "fastqc") return {};
  if (backend == "cpp") return {};
  if (original_extension_backend(problem, backend))
    return original_extension_support(problem, backend, graph, args, work);
  if (problem == "random-walks") {
    const auto model = args.contains("walk_model") ? args.at("walk_model") : json::value("uniform");
    if (model == "node2vec")
      return "Node2vec uses exact native CPU: the linked cuGraph bias operator does not implement "
             "weighted node2vec probabilities";
    if (model == "weighted") {
      std::vector<std::map<VertexIndex, Exact>> rows(graph.vertex_count());
      work.tick(graph.vertex_count());
      for (const auto& edge : graph.canonical().edges) {
        work.tick();
        const auto weight = edge.weight.value_or(1);
        if (weight < 0) return {};
        const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
        rows[u][v] += Exact(weight);
        if (!graph.directed() && u != v) rows[v][u] += Exact(weight);
      }
      for (const auto& row : rows) {
        Exact maximum = 0;
        for (const auto& [v, w] : row) {
          work.tick();
          maximum = std::max(maximum, w);
        }
        for (const auto& [v, w] : row) {
          work.tick();
          if (w > 0 && (w / maximum).convert_to<double>() == 0)
            return "A positive GPU walk probability underflows float64; exact rational sampling "
                   "uses native CPU";
        }
      }
    }
  }
  if (problem == "max-flow-min-cut") {
    if (graph.vertex_count() > 1000000 || graph.edge_count() > 10000000)
      return "ECL flow supports at most 1M vertices and 10M input edges";
    if (args.contains("vertex_capacities") && !args.at("vertex_capacities").is_null() &&
        (!args.at("vertex_capacities").is_array() ||
         !args.at("vertex_capacities").as_array().empty()))
      return "The ECL GPU flow profile does not support vertex capacities; use native CPU";
    const bool unit = args.contains("capacity_mode") && args.at("capacity_mode") == "unit_capacity";
    Exact total = 0;
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      if (!unit && !edge.weight) return {};  // Shared parameter validation reports missing weights.
      const double value = unit ? 1 : *edge.weight;
      if (value < 0) return {};
      if (std::trunc(value) != value)
        return "ECL GPU flow supports integral capacities; fractional capacities use exact native "
               "CPU";
      if (edge.source != edge.target) total += Exact(value) * (graph.directed() ? 1 : 2);
      if (total > 1000000000)
        return "ECL GPU flow requires total normalized capacity <=1e9 to prevent int32 overflow; "
               "use native CPU";
    }
  }
  if (problem == "bipartite-matching") {
    if ((args.contains("objective") && !args.at("objective").is_string()) ||
        (args.contains("perfect_matching_required") &&
         !args.at("perfect_matching_required").is_bool()))
      return {};
    if (!args.contains("objective") || args.at("objective") != "minimum_cost" ||
        !args.contains("perfect_matching_required") || args.at("perfect_matching_required") != true)
      return "Hungarian CUDA supports minimum-cost matching with required perfect coverage; other "
             "objectives use native CPU";
    std::vector<bool> left;
    std::size_t count = 0;
    for (const auto& vertex : graph.canonical().vertices) {
      work.tick();
      const auto found = vertex.attributes.find("side");
      if (found == vertex.attributes.end() ||
          !std::holds_alternative<std::string>(found->second.value()))
        return {};
      const auto& side = std::get<std::string>(found->second.value());
      if (side != "left" && side != "right") return {};
      left.push_back(side == "left");
      count += left.back();
    }
    if (count * 2 != graph.vertex_count() || count > 64)
      return "Hungarian CUDA requires equal sides with at most 64 vertices each";
    std::set<std::pair<VertexIndex, VertexIndex>> pairs;
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      if (!edge.weight) return {};
      if (*edge.weight < 0 || *edge.weight > 999 || std::trunc(*edge.weight) != *edge.weight)
        return "Hungarian CUDA requires every input cost to be an integer in [0,999]; use native "
               "CPU";
      auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
      if (left[u] == left[v]) return {};
      if (!left[u]) std::swap(u, v);
      pairs.emplace(u, v);
    }
    if (pairs.size() != count * count)
      return "Hungarian CUDA requires a complete bipartite graph; sparse matching uses native CPU";
  }
  if (problem == "betweenness-centrality" && backend == "turbo-bc" && graph.directed())
    return "The original TurboBC profile supports undirected graphs; use libcugraph or C++ for "
           "directed betweenness";
  if (problem == "betweenness-centrality" && graph.vertex_count() > 32) {
    // Both linked GPU profiles use signed int32 shortest-path counters, even
    // though their returned scores are floating point. A simple shortest path
    // is determined by its interior vertex subset, so n<=32 is safe outright.
    // For larger graphs, bounded BFS admission detects overflow before CUDA.
    const auto input = weighted_graph(graph, false, false, "collapse", "outgoing", work);
    if (!shortest_path_counts_fit(input, INT32_MAX, work))
      return "The GPU shortest-path counter would exceed signed int32; use exact native C++ betweenness";
  }
  std::uint64_t k = 0;
  if (problem == "k-cliques") {
    if (!args.contains("k") ||
        !(args.at("k").is_uint64() || (args.at("k").is_int64() && args.at("k").as_int64() >= 0)))
      return {};
    k = uint(args.at("k"), "k");
    if (k > graph.vertex_count()) return {};  // Exact empty boundary; no kernel launch.
    const unsigned maximum = backend == "graphset" ? 6 : backend == "gamma" ? 7 : 10;
    if (k < 3 || k > maximum)
      return "The " + backend + " count kernel supports 3 <= k <= " + std::to_string(maximum) +
             "; native CPU has no upper k bound";
  }
  if (graph.directed() || (problem != "maximal-cliques" && problem != "k-cliques")) return {};
  // Every nonempty clique has one first vertex in this ordering. Counting
  // all possible forward subsets bounds both fixed-size and maximal counts.
  work.tick(graph.vertex_count() + graph.canonical().edges.size());
  const auto simple = graph.simple_undirected({});
  Integer bound = 0;
  for (VertexIndex v = 0; v < simple.csr.vertex_count(); ++v) {
    work.tick(simple.csr.offsets[v + 1] - simple.csr.offsets[v] + 1);
    std::size_t degree = 0;
    for (auto i = simple.csr.offsets[v]; i < simple.csr.offsets[v + 1]; ++i)
      degree += simple.csr.neighbors[i] > v;
    Integer choices = 1;
    if (problem == "maximal-cliques") {
      if (degree >= 64)
        return "Cannot certify that the original maximal-clique count fits uint64; use native CPU";
      choices <<= degree;
    } else {
      if (degree < k - 1) continue;
      for (std::uint64_t j = 1; j < k; ++j) choices = choices * (degree - j + 1) / j;
    }
    bound += choices;
    if (bound > UINT64_MAX)
      return "Cannot certify that the original clique count fits uint64; use native CPU";
  }
  return {};
}
}  // namespace graphmine::runtime
