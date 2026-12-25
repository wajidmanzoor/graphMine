#include "thirdparty/ligra_components.hpp"
#include "thirdparty/graph_hac.hpp"
#include "thirdparty/topogpu.hpp"
#include "thirdparty/matchmaker2.hpp"
#include "thirdparty/ligra_luby.hpp"
#include "thirdparty/suitor.hpp"
#include "thirdparty/gapbs_protocol.hpp"
#include "thirdparty/hyperblocker.hpp"
#include "thirdparty/dygrass.hpp"
#include "thirdparty/gunrock_hits.hpp"
#include "thirdparty/gunrock_gtf.hpp"
#include "thirdparty/hornet_ktruss.hpp"
#include "thirdparty/gbbs_ktruss.hpp"
#include "thirdparty/arb_nucleus.hpp"
#include "thirdparty/sgmgpu.hpp"
#include "thirdparty/egsm.hpp"
#include "thirdparty/vlsi_steiner.hpp"
#include "thirdparty/wbpr.hpp"
#include "thirdparty/galois.hpp"
#include "thirdparty/gpu_cover.hpp"
#include "thirdparty/mg_mis.hpp"
#include "thirdparty/gpu_sampling.hpp"
#include "thirdparty/mbe_gpu.hpp"
#include "thirdparty/ecl.hpp"
#include "thirdparty/graphminer.hpp"
#include "thirdparty/cuda_floyd.hpp"
#include "thirdparty/hornet.hpp"
#include "thirdparty/gardenia.hpp"
#include "thirdparty/gunrock.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <queue>
#include <set>

#include "exact_number.hpp"
#include "family_util.hpp"
#include "internal.hpp"
#include "thirdparty/graphblast.hpp"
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
      args.at("scoring_measure") != "overlap" && args.at("scoring_measure") != "sorensen" &&
      args.at("scoring_measure") != "cosine")
    return "Native cuGraph link profiles support Jaccard, overlap, Sorensen and cosine";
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
  if (problem == "betweenness-centrality") {
    const bool adaptive = args.contains("sampling_method") && args.at("sampling_method") == "kadabra";
    if (adaptive != (backend == "networkit-kadabra"))
      return "Adaptive sampling_method=kadabra and networkit-kadabra require each other";
  }
  if ((problem == "closeness-centrality" || problem == "betweenness-centrality") &&
      args.contains("normalization") && args.at("normalization") == "bipartite")
    return "Bipartite path normalization requires the matching NetworkX profile";
  if (problem == "null-model-significance") {
    if (args.contains("null_model") && args.at("null_model") == "double_edge_swap")
      return "Double edge swaps require the selected NetworkX sampler";
    if (args.contains("statistic_definition") && args.at("statistic_definition").is_object()) {
      const auto& spec = args.at("statistic_definition").as_object();
      if (spec.contains("name") && spec.at("name") == "non_randomness")
        return "Spectral non-randomness requires the selected NetworkX scorer";
    }
  }
  if (problem == "community-detection" && args.contains("method") && args.at("method") == "degree_corrected_sbm")
    return "Degree-corrected SBM requires the graph-tool backend";
  if (problem == "single-source-shortest-paths" && args.contains("weight_policy") &&
      args.at("weight_policy") == "allow_negative" && backend != "lemon" && backend != "boost-bellman-ford-negative")
    return "Negative-weight shortest paths require a Bellman-Ford backend";
  if (problem == "motif-counting" && args.contains("allow_disconnected_triads") &&
      args.at("allow_disconnected_triads") == true && backend != "igraph")
    return "Disconnected directed triads require the igraph census in the native runtime";
  if (backend == "mbe-gpu-bitset")
    return mbe_gpu_limit(bipartite_input(graph, args, BipartiteTopology::bicliques, work));
  if (backend == "gunrock-legacy") {
    if (problem == "connected-components" && args.contains("connectivity_mode") &&
        args.at("connectivity_mode") != "weakly_connected")
      return "Legacy Gunrock supports weak connectivity only";
    if (problem == "salsa" && (graph.vertex_count() > 128 || graph.vertex_count() < 2))
      return "Gunrock SALSA requires 2..128 vertices";
    return {};
  }
  if (graphmine_ligra_components::accepts(backend)) {
    if ((args.contains("connectivity_mode") && args.at("connectivity_mode") != "weakly_connected") ||
        !graph.vertex_count() || graph.vertex_count() > graphmine_ligra_components::max_vertices ||
        graph.edge_count() > graphmine_ligra_components::max_edges)
      return "Ligra requires weak components, 1..4096 vertices and at most 65536 edge records";
    return {};
  }
  if (backend == "ligra-luby") {
    if (graph.directed() || graph.vertex_count() > graphmine_ligra_luby::max_vertices ||
        graph.edge_count() > graphmine_ligra_luby::max_edges)
      return "Ligra Luby requires an undirected graph up to 4096 vertices and 65536 input edges";
    if (args.contains("random_seed") && !args.at("random_seed").is_null() &&
        uint(args.at("random_seed"), "random_seed") > UINT32_MAX)
      return "Ligra Luby uses an unsigned 32-bit seed";
    return {};
  }
  if (backend == "ligra" && problem == "breadth-first-search") {
    if (graph.vertex_count() > 1000000) return "Ligra BFS supports at most one million vertices";
    if (args.contains("sources") && args.at("sources").is_array()) {
      const auto count = args.at("sources").as_array().size();
      if (count > 64 || count * graph.vertex_count() > 2000000)
        return "Ligra BFS supports 64 sources and two million source-vertex pairs";
    }
    return {};
  }
  if (backend == "gbbs-parhac" || backend == "parhac") {
    if (graph.directed() || graph.vertex_count() < 2 ||
        graph.vertex_count() > graphmine_gbbs_parhac::max_vertices ||
        graph.edge_count() > graphmine_gbbs_parhac::max_edges)
      return "Graph HAC needs 2..128 undirected vertices and up to 16384 records";
    return {};
  }
  if (backend == "arb-nucleus") {
    const auto r = family_util::natural(args, "r", 3), s = family_util::natural(args, "s", 4);
    if (graph.directed() || !graphmine_arb_nucleus::supported(graph.vertex_count(), r, s))
      return "Arb-Nucleus needs an undirected graph with up to 24 vertices and 2 <= r < s <= 5";
    return {};
  }
  if (backend == "ppscan") {
    if (graph.directed() || graph.vertex_count() < 1 || graph.vertex_count() > 4096)
      return "ppSCAN requires undirected input with 1..4096 vertices";
    if (args.contains("epsilon")) {
      const auto e = number(args.at("epsilon"), "epsilon");
      if (!(e > 0 && e <= 1) || e != std::round(e * 100) / 100.0)
        return "ppSCAN needs epsilon in hundredths from 0.01 to 1";
    }
    return {};
  }
  if (problem == "graph-reordering") {
    const auto method = family_util::choice(args, "method", "rcm", {"rcm", "gorder"});
    const bool window = args.contains("window") && !args.at("window").is_null();
    if (backend == "gorder") {
      if (method != "gorder") return "Gorder requires explicit method=gorder";
      if (graph.vertex_count() < 2 || graph.vertex_count() > 4096) return "Gorder requires 2..4096 vertices";
      if (window) {
        auto size = uint(args.at("window"), "window");
        if (size < 1 || size > 4096) return "Gorder window must be in 1..4096";
      }
    } else if (method != "rcm" || window) {
      return "Only Gorder supports method=gorder or specifying a window";
    }
    return {};
  }
  if (backend == "suitor" || backend == "matchbox-suitor") {
    if (!args.contains("solution_quality") || args.at("solution_quality") != "approximate")
      return "Suitor requires explicit solution_quality=approximate";
    if (graph.directed() || graph.vertex_count() < 2 ||
        graph.vertex_count() > graphmine_suitor::max_vertices || !graph.edge_count())
      return "Suitor needs an undirected graph with 2..4096 vertices and at least one edge";
    return {};
  }
  if (backend == "bootcmatchg") {
    if (!args.contains("solution_quality") || args.at("solution_quality") != "approximate")
      return "BootCMatchG requires explicit solution_quality=approximate";
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 4096 || !graph.edge_count())
      return "BootCMatchG needs a nonempty undirected graph with 2..4096 vertices";
    return {};
  }
  if (problem == "graph-generators") {
    const bool gnm = args.contains("model") && args.at("model") == "erdos_renyi_gnm";
    if (gnm != (args.contains("gnm_edges") && !args.at("gnm_edges").is_null()))
      return "Supply gnm_edges exactly for model=erdos_renyi_gnm";
    if (gnm && backend != "gapbs")
      return "Native fixed-edge Erdos-Renyi generation requires GAPBS";
  }
  if (problem == "graph-geolocation" &&
      ((args.contains("method_family") && args.at("method_family") == "supervised_graph_learning") ||
       (args.contains("training_definition") && !args.at("training_definition").is_null()) ||
       (args.contains("method_definition") && args.at("method_definition").is_object() &&
        args.at("method_definition").as_object().contains("objective") &&
        args.at("method_definition").as_object().at("objective") == "coordinate_regression")))
    return "Supervised coordinate regression requires the explicit hb-geo or gt-geo Python backend";
  if (backend == "networkit-current-flow") {
    if (graph.directed() || graph.vertex_count() < 3 || graph.vertex_count() > 32 ||
        graph.edge_count() > 8192 || (args.contains("mode") && args.at("mode") != "betweenness"))
      return "networkit-current-flow requires betweenness on 3..32 undirected vertices and at most 8192 records";
    return {};
  }
  if (problem == "resistance-distance") {
    const bool statistic = args.contains("mode") && args.at("mode") == "kemeny";
    if (statistic != (backend == "networkit-kemeny"))
      return "Native mode=kemeny requires explicit networkit-kemeny";
    if (statistic && (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 32 ||
                      (args.contains("pairs") && !args.at("pairs").is_null())))
      return "networkit-kemeny requires an undirected graph of order 2..32 and no pairs";
  }
  if (backend == "networkit-sampled-betweenness") {
    if (graph.vertex_count() < 3 || graph.vertex_count() > 64 || graph.edge_count() > 8192 ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
        (args.contains("sources") && !args.at("sources").is_null()) ||
        (args.contains("targets") && !args.at("targets").is_null()) ||
        !args.contains("sample_size") || args.at("sample_size").is_null())
      return "NetworKit sampling requires 3..64 vertices, at most 8192 records, unit lengths and sample_size only";
    const auto k = uint(args.at("sample_size"), "sample_size");
    if (k < 2 || k > graph.vertex_count()) return "NetworKit sampling requires 2 <= sample_size <= vertex count";
    return {};
  }
  if (backend == "networkit-kadabra") {
    if (graph.directed() || graph.vertex_count() < 4 || graph.vertex_count() > 64 ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
        (args.contains("sample_size") && !args.at("sample_size").is_null()))
      return "KADABRA requires 4..64 undirected vertices, unit distances and adaptive sampling";
    return {};
  }
  if (backend == "libcugraph-erdos-renyi") return {};
  if (backend == "libcugraph-cut-statistics") {
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 2048 || graph.edge_count() > 65536)
      return "cuGraph cut statistics require 2..2048 undirected vertices and at most 65536 edge records";
    if (args.contains("mode") && args.at("mode") != "partition" && args.at("mode") != "cut")
      return "cuGraph cut statistics accept only partition and cut modes";
    return {};
  }
  if (backend == "libcugraph" && problem == "local-clustering-coefficient") {
    if (graph.vertex_count() > 65536 || graph.edge_count() > 1000000)
      return "cuGraph triangle clustering supports at most 65536 vertices and 1000000 input edges";
    if (args.contains("mode") && args.at("mode") != "triangle")
      return "cuGraph clustering supports only mode=triangle";
    return {};
  }
  if (backend == "libcugraph-multi-source-bfs") {
    if (!args.contains("sources") || !args.at("sources").is_array())
      return "cuGraph multi-source BFS requires a sources array";
    const auto n = args.at("sources").as_array().size();
    if (n < 2 || n > 64 || graph.vertex_count() > 65536 / n)
      return "cuGraph multi-source BFS requires 2..64 sources and at most 65536 source-vertex pairs";
    return {};
  }
  if (backend == "libcugraph" && (problem == "topological-sort" ||
      problem == "weighted-matching" || problem == "graph-coarsening")) {
    if (!graph.vertex_count() || graph.vertex_count() > 65536)
      return "This cuGraph profile requires 1..65536 vertices";
    if (problem == "weighted-matching" &&
        (!args.contains("solution_quality") || args.at("solution_quality") != "approximate"))
      return "cuGraph matching requires explicit solution_quality=approximate";
    if (problem == "graph-coarsening" &&
        (!args.contains("cluster_assignment") || args.at("cluster_assignment").is_null() ||
         graph.canonical().edges.empty() || graph.canonical().edges.size() > 131072))
      return "cuGraph contraction requires cluster_assignment and 1..131072 original edges";
    return {};
  }
  if (problem == "overlapping-communities") {
    const auto method = family_util::choice(args, "method", "clique_percolation", {"clique_percolation", "bigclam"});
    if (backend == "snap") {
      if (method != "bigclam" || !args.contains("community_count") || args.at("community_count").is_null() ||
          (args.contains("k") && !args.at("k").is_null()))
        return "BigCLAM needs method=bigclam and community_count without k";
      if (graph.directed() || graph.vertex_count() < 3 || graph.vertex_count() > 512 ||
          graph.edge_count() == 0 || graph.edge_count() > 10000 ||
          family_util::natural(args, "community_count", 0, 1) > std::min<std::size_t>(32, graph.vertex_count()))
        return "BigCLAM input outside the declared CPU profile";
      return {};
    }
    if (method != "clique_percolation" || (args.contains("community_count") && !args.at("community_count").is_null()))
      return "BigCLAM requires the explicit SNAP backend";
  }
  if (backend == "graphvite") {
    if (!args.contains("training_parameters") || !args.at("training_parameters").is_object())
      return "GraphVite needs training_parameters";
    const auto& options = args.at("training_parameters").as_object();
    if (!options.contains("loss") || options.at("loss") != "graphvite_sgns")
      return "GraphVite needs explicit graphvite_sgns loss";
    if (graph.directed() && (!options.contains("direction") || options.at("direction") != "undirected_projection"))
      return "GraphVite requires an explicit undirected projection for directed input";
    return {};
  }
  if (backend == "gunrock-hits") {
    if (graph.vertex_count() < 2 || graph.vertex_count() > graphmine_gunrock_hits::max_vertices ||
        !graph.edge_count())
      return "Gunrock HITS requires 2..64 vertices and a non-loop edge";
    return {};
  }
  if (backend == "gunrock-gtf") {
    if (graph.directed() || graph.vertex_count() < 2 ||
        graph.vertex_count() > graphmine_gunrock_gtf::max_vertices || !graph.edge_count())
      return "Gunrock GTF requires 2..64 undirected vertices and at least one positive edge";
    if ((args.contains("regularizer") && args.at("regularizer") == "laplacian_quadratic") ||
        (args.contains("difference_order") && args.at("difference_order") != 0))
      return "Gunrock GTF supports weighted total variation or order-zero trend filtering";
    return {};
  }
  if (backend == "hornet-ktruss") {
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > graphmine_hornet_ktruss::max_vertices ||
        !graph.edge_count()) return "Historical KTruss requires 2..64 undirected vertices and a nonloop edge";
    return {};
  }
  if (backend == "hyperblocker") {
    namespace wire = graphmine_hyperblocker;
    if (!args.contains("task") || args.at("task") != "blocking" ||
        (args.contains("match_decision_rule") && !args.at("match_decision_rule").is_null()) ||
        (args.contains("clustering_policy") && args.at("clustering_policy") != "connected_components") ||
        (args.contains("solution_quality") && args.at("solution_quality") != "exact"))
      return "HyperBlocker supports only exact blocking without match decisions";
    if (!graph.vertex_count() || graph.vertex_count() > wire::records)
      return "HyperBlocker needs 1..256 records";
    if (!args.contains("blocking_rules") || !args.at("blocking_rules").is_array() ||
        args.at("blocking_rules").as_array().empty() || args.at("blocking_rules").as_array().size() > wire::rules)
      return "HyperBlocker needs 1..16 rules";
    for (const auto& row : args.at("blocking_rules").as_array()) {
      const auto* all = row.is_object() ? row.as_object().if_contains("all") : nullptr;
      if (!all || !all->is_array() || all->as_array().empty() || all->as_array().size() > wire::predicates)
        return "HyperBlocker needs 1..16 predicates per rule";
      for (const auto& pred : all->as_array())
        if (!pred.is_object() || !pred.as_object().contains("operator") || pred.at("operator") != "eq")
          return "HyperBlocker requires eq predicates";
    }
    return {};
  }
  if (problem == "spectral-sparsification") {
    const bool dynamic = args.contains("mode") && args.at("mode") == "dynamic_updates";
    if (dynamic != (backend == "dygrass"))
      return "Select dygrass explicitly with mode=dynamic_updates for a stream";
    if (dynamic) {
      if (graph.directed() || graph.vertex_count() < 3 || graph.vertex_count() > graphmine_dygrass::max_vertices)
        return "dyGRASS requires an undirected graph of order 3..64";
      if (!args.contains("initial_sparsifier") || !args.at("initial_sparsifier").is_object() ||
          !args.contains("update_stream") || !args.at("update_stream").is_array() ||
          args.at("update_stream").as_array().empty() ||
          args.at("update_stream").as_array().size() > graphmine_dygrass::max_updates)
        return "Supply a starting sparsifier and 1..32 ordered updates";
      if (args.contains("random_seed") && args.at("random_seed") != 0)
        return "dyGRASS fixes its per-thread cuRAND states and requires random_seed=0";
      return {};
    }
  }
  if (backend == "sgmgpu") {
    if (graph.directed() || graph.vertex_count() > graphmine_sgmgpu::max_host ||
        (args.contains("induced") && args.at("induced") != false))
      return "SubgraphMatchGPU needs undirected non-induced matching with up to 64 host vertices";
    for (const auto* key : {"vertex_predicates", "edge_predicates"})
      if (args.contains(key) && args.at(key).is_array() && !args.at(key).as_array().empty())
        return "SubgraphMatchGPU needs a query without predicates";
    if (args.contains("query_graph") && args.at("query_graph").is_object()) {
      const auto& q = args.at("query_graph").as_object();
      if (q.contains("vertices") && q.at("vertices").is_array() &&
          !graphmine_sgmgpu::bounded(graph.vertex_count(), q.at("vertices").as_array().size()))
        return "SubgraphMatchGPU needs a 2..6 vertex query and at most 65536 possible injections";
    }
    return {};
  }
  if (backend == "egsm") {
    if (graph.directed() || graph.vertex_count() > graphmine_egsm::max_host ||
        (args.contains("induced") && args.at("induced") != false))
      return "EGSM needs undirected non-induced matching with up to 64 host vertices";
    if (args.contains("query_graph") && args.at("query_graph").is_object()) {
      const auto& q = args.at("query_graph").as_object();
      if (q.contains("vertices") && q.at("vertices").is_array() &&
          !graphmine_egsm::bounded(graph.vertex_count(), q.at("vertices").as_array().size()))
        return "EGSM needs a 2..5 vertex query and at most 65536 possible injections";
    }
    return {};
  }
  if (backend == "vlsi-steiner") {
    if (graph.directed() || graph.vertex_count() < 3 || graph.vertex_count() > GM_VLSI_VERTICES ||
        !args.contains("solution_quality") || args.at("solution_quality") != "approximate")
      return "VLSI Steiner needs undirected input, 3..64 vertices and explicit approximate quality";
    return {};
  }
  if (backend == "gpusteiner") {
    if (graph.directed() || graph.vertex_count() > 8192 ||
        !args.contains("solution_quality") || args.at("solution_quality") != "approximate")
      return "gpuSteiner requires undirected input, up to 8192 vertices and explicit approximate quality";
    if (args.contains("groups") && args.at("groups").is_array())
      for (const auto& group : args.at("groups").as_array())
        if (!group.is_array() || group.as_array().size() != 1)
          return "gpuSteiner requires singleton terminal groups";
    return {};
  }
  if (backend == "fast-bcc-on-gpus") {
    if (graph.directed() || graph.vertex_count() > 65536 || !graph.edge_count())
      return "Fast-BCC needs undirected input with up to 65536 vertices and a non-loop edge";
    return {};
  }
  if (backend == "nvgraph") {
    if (problem == "graph-coarsening" &&
        (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 1024 ||
         !args.contains("cluster_assignment") || args.at("cluster_assignment").is_null()))
      return "nvGRAPH needs 2..1024 undirected vertices and a supplied cluster_assignment";
    if (problem == "widest-paths" && (graph.vertex_count() < 1 || graph.vertex_count() > 4096))
      return "nvGRAPH supports 1..4096 vertices for widest paths";
    if (!graph.edge_count()) return "nvGRAPH requires a non-loop edge";
    return {};
  }
  if (backend == "gpugraphlayout") {
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 1024 ||
        !args.contains("force_model") || args.at("force_model") != "forceatlas2" ||
        (args.contains("dimensions") && args.at("dimensions") != 2) ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
        (args.contains("optimal_distance") && !args.at("optimal_distance").is_null()))
      return "GPUGraphLayout requires 2..1024 undirected vertices and explicit 2D unweighted ForceAtlas2";
    return {};
  }
  if (backend == "graphbplus" || backend == "ecl-sgb") {
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 1024)
      return "Signed GPU workers require an undirected graph of 2..1024 vertices";
    if (args.contains("task") && args.at("task") == "frustration_minimization" &&
        (!args.contains("solution_quality") || args.at("solution_quality") != "approximate"))
      return "Signed GPU frustration minimization requires explicit approximate quality";
    return {};
  }
  if (backend == "ecl-cc") {
    if (!graph.vertex_count() || graph.vertex_count() > graphmine_ecl::max_cc_vertices)
      return "ECL-CC supports 1..1000000 vertices";
    if (args.contains("connectivity_mode") && args.at("connectivity_mode") != "weakly_connected")
      return "ECL-CC supports weak components only";
    return {};
  }
  if (gpu_cover_backend(backend)) {
    if (graph.directed() || !graph.vertex_count() || graph.vertex_count() > graphmine_gpu_cover::limit)
      return "GPU vertex cover requires an undirected graph of 1..32 vertices";
    if (args.contains("mode") && args.at("mode") != "exact" && args.at("mode") != "decision")
      return "GPU vertex cover supports exact and decision modes only";
    for (const auto& edge : graph.canonical().edges)
      if (edge.source == edge.target) return "GPU vertex cover rejects self-loops";
    return {};
  }
  if (backend == "galois-mis" || backend == "galois-mst") {
    if (graph.directed() || !graph.vertex_count() || graph.vertex_count() > graphmine_galois::vertices)
      return "Galois requires an undirected graph of 1..4096 vertices";
    if (backend == "galois-mis" && args.contains("random_seed") && !args.at("random_seed").is_null())
      return "Galois MIS uses fixed upstream priorities without a configurable seed";
    if (backend == "galois-mst" && !graph.edge_count())
      return "Galois MST requires a non-loop edge";
    return {};
  }
  if (backend == "mg-mis") {
    if (graph.directed() || !graph.vertex_count() || graph.vertex_count() > graphmine_mg_mis::vertices)
      return "MG-MIS requires an undirected graph of 1..1000000 vertices";
    if (args.contains("random_seed") && !args.at("random_seed").is_null())
      return "MG-MIS uses upstream hash priorities without a configurable seed";
    return {};
  }
  if (backend == "ecl-mis") {
    if (graph.directed() || !graph.vertex_count() || graph.vertex_count() > graphmine_ecl::max_mis_vertices)
      return "ECL-MIS requires an undirected graph of 1..256 vertices";
    if (args.contains("random_seed") && !args.at("random_seed").is_null())
      return "ECL-MIS uses the upstream degree priorities without a configurable seed";
    return {};
  }
  if (graphmine_graphminer::supported(backend)) {
    if (problem == "single-graph-frequent-subgraphs") {
      if (graph.directed() || graph.vertex_count() < 2 ||
          graph.vertex_count() > graphmine_graphminer::fsm_vertices || !graph.edge_count())
        return "GPU pattern mining requires 2..64 undirected vertices and at least one edge";
      if (!args.contains("max_pattern_edges") ||
          (args.at("max_pattern_edges") != 1 && args.at("max_pattern_edges") != 2) ||
          (args.contains("match_mode") && args.at("match_mode") == "induced" && args.at("max_pattern_edges") != 1))
        return "GPU pattern mining supports one edge or two non-induced edges";
      return {};
    }
    if (graph.directed() || graph.vertex_count() > graphmine_graphminer::max_vertices)
      return "GraphMiner requires undirected input with at most 256 vertices";
    if ((args.contains("include_orbit_counts") && args.at("include_orbit_counts") == true) ||
        (args.contains("list_instances") && args.at("list_instances") == true))
      return "GraphMiner returns global counts only";
    if (args.contains("graphlet_sizes") && args.at("graphlet_sizes").is_array())
      for (const auto& size : args.at("graphlet_sizes").as_array())
        if (size != 3 && size != 4) return "GraphMiner supports graphlet sizes three and four";
    return {};
  }
  if (backend == "cuda-floyd-warshall") {
    if (graph.vertex_count() < 1 || graph.vertex_count() > graphmine_cuda_floyd::max_vertices)
      return "Blocked CUDA APSP supports 1..512 vertices";
    if (args.contains("weight_policy") && args.at("weight_policy") != "nonnegative")
      return "Blocked CUDA APSP requires the nonnegative policy";
    return {};
  }
  if (backend == "hornet") {
    if (problem == "k-core" && (graph.directed() || graph.vertex_count() > graphmine_hornet::max_core_vertices ||
        (args.contains("mode") && args.at("mode") != "core")))
      return "Hornet requires undirected core mode on 2..256 vertices";
    if (graph.vertex_count() < 2 || graph.vertex_count() > graphmine_hornet::max_vertices || !graph.edge_count())
      return "Hornet requires 2..2048 vertices and nonempty topology";
    if (problem == "breadth-first-search" && args.contains("sources") && args.at("sources").is_array() &&
        args.at("sources").as_array().size() != 1) return "Hornet BFS requires one source";
    if (problem == "connected-components" &&
        (graph.vertex_count() > graphmine_hornet::max_cc_vertices ||
         (args.contains("connectivity_mode") && args.at("connectivity_mode") != "weakly_connected")))
      return "Hornet weak connectivity supports up to 30 vertices";
    if (problem == "betweenness-centrality" &&
        (graph.vertex_count() > graphmine_hornet::max_bc_vertices ||
         (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
         (args.contains("sample_size") && !args.at("sample_size").is_null())))
      return "Hornet betweenness requires unweighted paths, all sources and up to 64 vertices";
    if (problem == "triangle-counting" && args.contains("mode") && args.at("mode") != "count")
      return "Hornet supports triangle count mode only";
    return {};
  }
  if (backend == "gardenia") {
    if (problem == "spanning-tree-forest" &&
        (graph.directed() || graph.vertex_count() > graphmine_gardenia::max_mst_vertices))
      return "GARDENIA spanning forests require an undirected graph with 2..256 vertices";
    if (graph.vertex_count() < 2 || graph.vertex_count() > graphmine_gardenia::max_vertices || !graph.edge_count())
      return "GARDENIA requires 2..2048 vertices and nonempty topology";
    if (problem == "breadth-first-search" && args.contains("sources") && args.at("sources").is_array() &&
        args.at("sources").as_array().size() != 1) return "GARDENIA BFS requires one source";
    if (problem == "vertex-coloring" &&
        (graph.directed() || (args.contains("distance") && uint(args.at("distance"), "distance") != 1) ||
         (args.contains("random_seed") && !args.at("random_seed").is_null())))
      return "GARDENIA colors undirected graphs at distance 1 without a seed argument";
    return {};
  }
  if (problem == "seeded-local-community" && (backend == "graphblast" || backend == "gunrock")) {
    if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 2048 ||
        graph.edge_count() == 0 || graph.edge_count() > 65536)
      return "GPU local diffusion requires 2..2048 undirected vertices and 1..65536 unit edges";
    if (!args.contains("seeds") || !args.at("seeds").is_array() || args.at("seeds").as_array().size() != 1)
      return "GPU local diffusion requires exactly one seed";
    if (backend == "graphblast" && (!args.contains("method_parameters") ||
        !args.at("method_parameters").is_object() ||
        !args.at("method_parameters").as_object().contains("tolerance")))
      return "GraphBLAST local diffusion requires an explicit tolerance of at least 1e-6";
  }
  if (backend == "gunrock") {
    if (graph.vertex_count() < 2 || graph.vertex_count() > graphmine_gunrock::max_vertices || !graph.edge_count())
      return "Gunrock requires 2..2048 vertices and nonempty topology";
    if (problem == "breadth-first-search" && args.contains("sources") && args.at("sources").is_array() &&
        args.at("sources").as_array().size() != 1) return "Gunrock BFS requires one source";
    if (problem == "triangle-counting" && args.contains("mode") && args.at("mode") != "count")
      return "Gunrock supports triangle count mode only";
    if (problem == "k-core" && args.contains("mode") && args.at("mode") != "core")
      return "Gunrock supports core mode only";
    if (problem == "betweenness-centrality" &&
        (graph.vertex_count() > graphmine_gunrock::max_bc_vertices ||
         (args.contains("sample_size") && !args.at("sample_size").is_null())))
      return "Gunrock Brandes supports all-source unweighted input up to 96 vertices";
    if (problem == "vertex-coloring" &&
        ((args.contains("distance") && uint(args.at("distance"), "distance") != 1) ||
         (args.contains("random_seed") && !args.at("random_seed").is_null())))
      return "Gunrock colors distance 1 with upstream-generated priorities and no seed argument";
    if (problem == "personalized-pagerank" &&
        ((args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
         args.contains("solution_quality") || args.contains("epsilon") || args.contains("random_seed")))
      return "Gunrock PPR requires unit transitions and uses convergence_tolerance";
    if (problem == "graph-geolocation" && (!args.contains("method_definition") ||
        !args.at("method_definition").is_object() ||
        !args.at("method_definition").as_object().contains("objective") ||
        args.at("method_definition").as_object().at("objective") != "gunrock_spatial_median"))
      return "Gunrock geolocation requires the gunrock_spatial_median objective";
    return {};
  }
  if (backend == "graphblast") {
    if (graph.vertex_count() < 2 || graph.vertex_count() > graphmine_graphblast::max_vertices || !graph.edge_count())
      return "GraphBLAST requires 2..2048 vertices and nonempty topology";
    if (problem == "breadth-first-search" && args.contains("sources") &&
        args.at("sources").is_array() && args.at("sources").as_array().size() != 1)
      return "GraphBLAST BFS requires one source";
    if (problem == "connected-components" && args.contains("connectivity_mode") &&
        args.at("connectivity_mode") != "weakly_connected") return "GraphBLAST FastSV supports weak connectivity only";
    if (problem == "triangle-counting" && args.contains("mode") && args.at("mode") != "count")
      return "GraphBLAST supports triangle count mode only";
    if (problem == "vertex-coloring" && args.contains("distance") && uint(args.at("distance"), "distance") != 1)
      return "GraphBLAST Jones-Plassmann supports distance 1 only";
    if (problem == "personalized-pagerank") {
      if (!args.contains("convergence_tolerance") || number(args.at("convergence_tolerance"), "convergence_tolerance") < 1e-6)
        return "GraphBLAST float32 LGC requires convergence_tolerance >= 1e-6";
      if (args.contains("weight_mode") && args.at("weight_mode") != "unweighted")
        return "GraphBLAST LGC requires unweighted input";
      if (graph.directed() && (!args.contains("direction_mode") || args.at("direction_mode") != "undirected_projection"))
        return "GraphBLAST LGC requires undirected topology or explicit undirected projection";
      if ((args.contains("restart_probability") && number(args.at("restart_probability"), "restart_probability") >= 1) ||
          (args.contains("max_iterations") && uint(args.at("max_iterations"), "max_iterations") > graphmine_graphblast::max_steps))
        return "GraphBLAST LGC requires restart_probability < 1 and at most 100000 iterations";
      if (args.contains("epsilon") || args.contains("solution_quality") || args.contains("random_seed"))
        return "GraphBLAST LGC uses convergence_tolerance and has no random seed or alternative quality mode";
    }
    return {};
  }
  if (backend == "boost-ranked-closeness") {
    if (!args.contains("top_k") || args.at("top_k").is_null()) return "Boost ranked closeness requires top_k";
    if (graph.vertex_count() > 4096 || graph.canonical().edges.size() > 32768)
      return "Boost ranked closeness accepts at most 4096 vertices and 32768 edges";
    return {};
  }
  if (backend == "ortools") {
    if (problem == "traveling-salesperson" && args.contains("method") &&
        (args.at("method") == "greedy" || args.at("method") == "simulated_annealing" ||
         args.at("method") == "threshold_accepting"))
      return "The selected route method requires NetworkX";
    if (problem == "bipartite-matching" &&
        (!args.contains("objective") || args.at("objective") == "maximum_cardinality" ||
         !args.contains("perfect_matching_required") || args.at("perfect_matching_required") != true))
      return "OR-Tools supports only weighted perfect assignment";
    return {};
  }
  if (backend == "mqlib") return {};
  if(backend=="ripser" || backend=="ripserpp")return {};
  if (backend == "lemon" || backend.rfind("lemon-", 0) == 0 || backend == "boost" || backend.rfind("boost-", 0) == 0) return {};
  if(backend=="libcugraph-temporal" || backend=="libcugraph-k-hop" || backend=="libcugraph-per-edge-triangle" || backend=="libcugraph-hungarian")return {};
  if (problem == "community-detection" && backend.rfind("libcugraph-spectral-", 0) == 0) {
    // Validation and automatic selection must respect the same profile as the
    // spectral solver. A compiled spectral kernel cannot serve exact requests.
    if (!args.contains("method") || args.at("method") != "spectral" ||
        (args.contains("solution_quality") && args.at("solution_quality") != "heuristic"))
      return "cuGraph spectral clustering requires method=spectral and heuristic quality";
    if (graph.directed() || (args.contains("resolution") && number(args.at("resolution"), "resolution") != 1))
      return "cuGraph spectral clustering requires undirected input and resolution=1";
    const auto objective = args.contains("quality_function")
                               ? string(args.at("quality_function"), "quality_function") : "modularity";
    if (objective != (backend == "libcugraph-spectral-balanced-cut" ? "balanced_cut" : "modularity"))
      return "Spectral objective must match the selected cuGraph backend";
    if (args.contains("label_propagation_iterations") &&
        uint(args.at("label_propagation_iterations"), "label iterations") != 1000)
      return "Spectral clustering does not support custom label propagation iterations";
    if (!args.contains("num_communities") || args.at("num_communities").is_null())
      return "Spectral clustering requires num_communities";
    const auto count = uint(args.at("num_communities"), "num_communities");
    if (count < 2 || count > 32 || count >= graph.vertex_count())
      return "Spectral clustering requires 2 to 32 communities and more vertices than communities";
    return {};
  }
  if(backend=="libcugraph-forceatlas2" ||
     (backend=="libcugraph" && (problem=="edge-betweenness-centrality" || problem=="community-quality-metrics" || problem=="graph-generators" || problem=="negative-edge-sampling"))) return {};
  if(backend=="gbbs") {
    if (problem == "graph-spanners") {
      if (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 512 ||
          graph.edge_count() > 8192 || (args.contains("seed") && uint(args.at("seed"), "seed") != 0) ||
          (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
          (args.contains("stretch") && (uint(args.at("stretch"), "stretch") == 0 ||
                                        uint(args.at("stretch"), "stretch") > 512)))
        return "GBBS MPXV15 requires undirected unit lengths, 2..512 vertices, at most 8192 records, stretch 1..512 and seed 0";
      return {};
    }
    if (problem == "k-truss" &&
        (graph.directed() || graph.vertex_count() > graphmine_gbbs_ktruss::max_vertices))
      return "GBBS KTruss needs an undirected graph with up to 128 vertices";
    if (problem == "densest-subgraph" &&
        (!args.contains("solution_quality") || args.at("solution_quality") != "approximate" ||
         (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
         (args.contains("minimum_vertices") && args.at("minimum_vertices") != 1) ||
         (args.contains("clique_order") && args.at("clique_order") != 2)))
      return "GBBS Charikar requires explicit approximate quality, unweighted, minimum_vertices=1 and clique_order=2";
    if(problem=="k-core" && args.contains("mode") && args.at("mode")!="core")return "GBBS supports core mode only";
    if(problem=="maximal-independent-set" && args.contains("random_seed") && !args.at("random_seed").is_null())return "GBBS RandomGreedy exposes no seed control";
    return {};
  }
  if (backend == "gim") {
    if (!args.contains("solution_quality") || args.at("solution_quality") != "heuristic")
      return "gIM requires explicit solution_quality=heuristic";
    if (args.contains("sample_count"))
      return "gIM uses adaptive RR sampling and exact spread evaluation. Omit sample_count";
    if (args.contains("vertex_thresholds") && !args.at("vertex_thresholds").is_null())
      return "gIM requires random LT thresholds";
    if (!graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 32)
      return "gIM requires a directed graph with 2..32 vertices";
    if (args.contains("seed_set_size")) {
      const auto k = uint(args.at("seed_set_size"), "gIM seed_set_size");
      if (k < 1 || k >= graph.vertex_count() || k > 8 ||
          (args.contains("diffusion_model") && args.at("diffusion_model") == "independent_cascade" && k != 1))
        return "gIM requires k<n with 1..8 LT seeds or one IC seed";
    }
    return {};
  }
  if (backend == "ripples-imm" || backend == "ripples-tim-plus" || backend == "curipples") {
    if (backend == "ripples-tim-plus" && (graph.vertex_count() > 128 ||
        (args.contains("seed_set_size") && uint(args.at("seed_set_size"), "TIM+ seed count") > 8)))
      return "Ripples TIM+ supports up to 128 vertices and eight seeds";
    if (backend == "curipples") {
      const bool lt = args.contains("diffusion_model") && args.at("diffusion_model") == "linear_threshold";
      if (!graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > (lt ? 8 : 256))
        return "cuRipples requires directed input with 2..8 LT or 2..256 IC vertices";
      if (args.contains("seed_set_size") && uint(args.at("seed_set_size"), "cuRipples seed count") > 16)
        return "cuRipples supports up to 16 seeds";
    }
    if(!args.contains("solution_quality") || args.at("solution_quality")!="heuristic")
      return "Ripples requires explicit solution_quality=heuristic";
    if(args.contains("vertex_thresholds") && !args.at("vertex_thresholds").is_null())
      return "Ripples supports random LT thresholds only";
    return {};
  }
  if (backend == "igraph-effective-size") {
    if (graph.directed() || graph.vertex_count() > 4096 || graph.edge_count() > 32768 ||
        !args.contains("mode") || args.at("mode") != "effective_size" ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted"))
      return "igraph-effective-size requires mode=effective_size on undirected unweighted input with up to 4096 vertices and 32768 records";
    return {};
  }
  if (backend == "igraph" || backend.rfind("igraph-",0)==0) {
    if (problem=="structural-holes" && args.contains("mode") && args.at("mode")!="constraint")
      return "Choose igraph-effective-size explicitly for undirected unweighted effective size";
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
    if (args.contains("method") && args.at("method") != "objective_optimization" &&
        args.at("method") != "louvain" && args.at("method") != "leiden")
      return "NetworKit requires method=objective_optimization, louvain or leiden";
    return {};
  }
  if (backend == "networkit" && (problem=="k-core" || problem=="edge-betweenness-centrality" || problem=="group-centrality" || problem=="degree-assortativity-distribution" || problem=="community-quality-metrics")) return {};
  if (problem == "link-prediction") {
    const auto measure = args.contains("scoring_measure") ? string(args.at("scoring_measure"), "scoring_measure") : "jaccard";
    if (backend == "networkit") {
      if (measure != "katz_index" && measure != "rooted_pagerank")
        return "NetworKit requires scoring_measure=katz_index or rooted_pagerank";
      if (graph.directed() || graph.vertex_count() > 64)
        return "NetworKit link prediction requires at most 64 undirected vertices";
      return {};
    }
    if (measure == "katz_index" || measure == "rooted_pagerank")
      return "Global link scores require explicit NetworKit selection";
    if (args.contains("method_parameters") && !object(args.at("method_parameters"), "method_parameters").empty())
      return "Method parameters require NetworKit global link scores";
    const std::map<std::string, std::string> profiles{
        {"libcugraph", "jaccard"}, {"libcugraph-cosine-neighborhood-link", "cosine"},
        {"libcugraph-overlap-coefficient-link", "overlap"}, {"libcugraph-sorensen-dice-link", "sorensen"}};
    const auto selected = profiles.find(backend);
    if (selected != profiles.end() && measure != selected->second)
      return "This cuGraph backend requires scoring_measure=" + selected->second;
    if (backend == "libcugraph-cosine-neighborhood-link" && graph.vertex_count() > 512)
      return "cuGraph cosine supports at most 512 vertices";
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
  if (problem == "betweenness-centrality" && backend == "gapbs") {
    if (!graph.vertex_count() || graph.vertex_count() > gapbs_bc_limit ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
        (args.contains("sources") && !args.at("sources").is_null()) ||
        (args.contains("targets") && !args.at("targets").is_null()) ||
        (args.contains("sample_size") && !args.at("sample_size").is_null()))
      return "GAPBS Brandes requires all-source unweighted input with 1..64 vertices";
    return {};
  }
  if (problem == "betweenness-centrality") {
    const bool sampled = args.contains("sample_size") && !args.at("sample_size").is_null();
    if (sampled != (backend == "libcugraph-sampled-betweenness"))
      return sampled ? "sample_size requires libcugraph-sampled-betweenness or explicit networkit-sampled-betweenness"
                     : "The sampled betweenness backend requires an explicit sample_size";
    if (sampled) {
      const auto k = uint(args.at("sample_size"), "sample_size"), n = graph.vertex_count();
      if (k < 2 || k > n) return "Sampled betweenness requires 2 <= sample_size <= vertex count";
      if (k == n - 1)
        return "The pinned cuGraph n-1-source rescaling is inconsistent; use at most n-2 sources or all n";
    }
  }
  if (backend == "networkit-brandes-betweenness") return {};
  if (gpu_sampling_backend(backend)) {
    if (!graph.vertex_count() || graph.vertex_count() > 4096)
      return backend + " requires 1..4096 vertices";
    const bool walk = problem == "random-walks";
    const auto key = walk ? "start_vertices" : "seeds";
    if (args.contains(key) && args.at(key).is_array()) {
      const auto count = args.at(key).as_array().size();
      if (!count || count > (backend == "c-saw" ? 2000u : 4096u)) return backend + " start count outside supported range";
    }
    if (walk) {
      if (args.contains("walk_model") && args.at("walk_model") == "node2vec")
        return backend + " requires uniform or weighted walks";
      if (args.contains("length")) {
        const auto length = uint(args.at("length"), "length");
        if (!length || length > (backend == "nextdoor" ? 100u : 64u))
          return backend + " walk length outside supported range";
      }
    } else {
      if (backend == "nextdoor" && args.contains("sampling_model") && args.at("sampling_model") != "uniform")
        return "NextDoor K-hop requires uniform sampling";
      if (!boolean(args, "replacement", false) ||
          (args.contains("edge_type_fanouts") && !args.at("edge_type_fanouts").is_null()))
        return backend + " requires one untyped fanout with replacement";
      if (args.contains("fanouts") && args.at("fanouts").is_array()) {
        const auto& draws = args.at("fanouts").as_array();
        if (draws.size() != 1 || !draws[0].is_number() || draws[0].to_number<double>() < 1 ||
            draws[0].to_number<double>() > (backend == "nextdoor" ? 25 : 64))
          return backend + " fanout outside supported range";
      }
    }
    return {};
  }
  if (backend == "gthinker-mce") {
    if (graph.directed() || graph.vertex_count() > 24)
      return "G-ThinkerCG MCE requires an undirected graph of at most 24 vertices";
    return {};
  }
  if (backend == "fastqc" || backend == "quickplus") {
    if (backend == "quickplus" && graph.vertex_count() > 16) return "Quick+ supports at most 16 vertices";
    if (graph.directed()) return "Private quasi-clique solvers require undirected input";
    if (args.contains("maximal_only") && !args.at("maximal_only").as_bool())
      return "Private quasi-clique solvers enumerate globally maximal sets only";
    if (args.contains("maximum_size") && !args.at("maximum_size").is_null() &&
        uint(args.at("maximum_size"), "maximum_size") < graph.vertex_count())
      return "Private quasi-clique solvers cannot reproduce maximality within a bounded maximum size";
    if (args.contains("gamma")) {
      const auto gamma=family_util::decimal_number(args.at("gamma"), "gamma");
      const auto floating=number(args.at("gamma"), "gamma");
      if(gamma<Exact(1)/2 || gamma>1) return "Private quasi-clique solvers require gamma in [0.5,1]";
      const auto minimum=args.contains("minimum_size") ? uint(args.at("minimum_size"),"minimum_size") : 2;
      for(std::uint64_t size=std::max<std::uint64_t>(minimum,2);size<=graph.vertex_count();++size) {
        work.tick();const auto threshold=std::ceil(floating*static_cast<double>(size-1));
        const Exact exact=gamma*(size-1);
        if(Exact(threshold)<exact || (threshold>0 && Exact(threshold-1)>=exact))
          return "Private fork float64 degree thresholds differ from the decimal-rational contract";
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
  if (backend == "topogpu") {
    if (!graph.directed() || graph.vertex_count() == 0 || graph.vertex_count() > graphmine_topogpu::area ||
        graph.edge_count() > graphmine_topogpu::max_edges)
      return "TopoGPU requires directed input with 1..1089 vertices and at most 8192 edge records";
    return {};
  }
  if (backend == "matchmaker2") {
    if (!args.contains("objective") || args.at("objective") != "maximum_cardinality" ||
        (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
        (args.contains("solution_quality") && args.at("solution_quality") != "exact"))
      return "Matchmaker2 requires exact unweighted maximum_cardinality";
    if (graph.directed() || graph.vertex_count() > 2 * graphmine_matchmaker2::max_side)
      return "Matchmaker2 requires undirected bipartite input up to 256 vertices per side";
    std::size_t columns = 0;
    for (const auto& v : graph.canonical().vertices) {
      work.tick();
      auto it = v.attributes.find("side");
      if (it == v.attributes.end() || !std::holds_alternative<std::string>(it->second.value()))
        return "Matchmaker2 requires attributes.side on every vertex";
      const auto& label = std::get<std::string>(it->second.value());
      if (label != "left" && label != "right") return "Matchmaker2 requires left and right sides";
      columns += label == "left";
    }
    const auto rows = graph.vertex_count() - columns;
    if (!columns || !rows || columns > graphmine_matchmaker2::max_side || rows > graphmine_matchmaker2::max_side)
      return "Matchmaker2 requires 1..256 vertices per side";
    return {};
  }
  if (backend == "wbpr") {
    if (graph.vertex_count() > graphmine_wbpr::vertices / 2)
      return "WBPR supports up to 128 vertices";
    const bool unit = args.contains("capacity_mode") && args.at("capacity_mode") == "unit_capacity";
    std::int64_t capacity = 0;
    std::set<std::pair<VertexIndex, VertexIndex>> arcs;
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      if (!unit && !edge.weight) return {};
      const double weight = unit ? 1.0 : *edge.weight;
      if (weight < 0) return {};
      if (edge.source == edge.target) continue;
      if (weight != std::trunc(weight) || weight > 1000000000)
        return "WBPR requires nonnegative integral arc capacities up to 1e9";
      const auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
      arcs.emplace(u, v);
      if (!graph.directed()) arcs.emplace(v, u);
      capacity += static_cast<std::int64_t>(weight) * (graph.directed() ? 1 : 2);
      if (arcs.size() > 4096 || capacity > 1000000000)
        return "WBPR supports at most 4096 normalized arcs and total capacity at most 1e9";
    }
    return {};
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
