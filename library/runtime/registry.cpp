#include "thirdparty/ligra_components.hpp"
#include "thirdparty/graph_hac.hpp"
#include "thirdparty/igraph_statistics.hpp"
#include "thirdparty/topogpu.hpp"
#include "thirdparty/matchmaker2.hpp"
#include "thirdparty/ligra_luby.hpp"
#include "thirdparty/suitor.hpp"
#include "cugraph_cpp_extension.hpp"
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
#include "thirdparty/peregrine.hpp"
#include "thirdparty/galois.hpp"
#include "thirdparty/gpu_cover.hpp"
#include "thirdparty/mg_mis.hpp"
#include "thirdparty/gpu_sampling.hpp"
#include "thirdparty/curipples.hpp"
#include "thirdparty/gim.hpp"
#include "thirdparty/mbe_gpu.hpp"
#include "thirdparty/snap.hpp"
#include "thirdparty/ppscan.hpp"
#include "thirdparty/gorder.hpp"
#include "thirdparty/axoncuda.hpp"
#include "thirdparty/ghypart.hpp"
#include "thirdparty/fastpartitioner.hpp"
#include "thirdparty/bootcmatchg.hpp"
#include "thirdparty/graphvite.hpp"
#include "thirdparty/gpusteiner.hpp"
#include "thirdparty/fast_bcc.hpp"
#include "thirdparty/nvgraph.hpp"
#include "thirdparty/gpu_layout.hpp"
#include "thirdparty/signed_gpu.hpp"
#include "thirdparty/ecl.hpp"
#include "thirdparty/graphminer.hpp"
#include "thirdparty/cuda_floyd.hpp"
#include "thirdparty/hornet.hpp"
#include "thirdparty/gardenia.hpp"
#include "thirdparty/gunrock.hpp"
#include "thirdparty/gunrock_legacy.hpp"
#include "thirdparty/ortools.hpp"
#include "thirdparty/ripser.hpp"
#include "catalog_data.hpp"
#include "internal.hpp"
#include "thirdparty/graphblast.hpp"

#include <map>

namespace graphmine::runtime {
namespace {
const std::map<std::string, std::string>& problem_families() {
  static const auto assignments = [] {
    std::map<std::string, std::string> result;
    const auto taxonomy = json::parse(taxonomy_json).as_object();
    for (const auto& value : taxonomy.at("families").as_array()) {
      const auto& family = value.as_object();
      const auto id = string(family.at("id"), "family");
      for (const auto& member : family.at("problems").as_array()) {
        const auto problem = string(member, "problem");
        require(result.emplace(problem, id).second,
                "Native problem belongs to multiple families: " + problem);
      }
    }
    return result;
  }();
  return assignments;
}

json::object parameter(std::string kind, json::value initial, bool required = false,
                       bool nullable = false) {
  json::object result{{"kind", kind}, {"required", required}, {"nullable", nullable}};
  if (!required) result["default"] = std::move(initial);
  return result;
}
json::object card(const char* id, const char* topic, const char* title, const char* description,
                  json::object parameters, json::object ports, json::array gpu_backends,
                  bool include_cpu = true) {
  json::array backends;
  if (include_cpu) backends.push_back(json::object{{"id", "cpp"}, {"device", "cpu"}, {"compiled", true}});
  for (const auto& backend : gpu_backends) backends.push_back(backend);
  const auto declared = problem_families().find(id);
  require(declared != problem_families().end(),
          "Native problem has no declared family: " + std::string(id));
  return {{"id", id},
          {"problem_id", id},
          {"topic_id", topic},
          {"family", declared->second},
          {"title", title},
          {"description", description},
          {"input_kind", "graph"},
          {"parameters", parameters},
          {"output_ports", ports},
          {"backends", backends},
          {"quality", "exact"},
          {"implementation_language", "c++/cuda"},
          {"evidence_status", "requires_matching_validation_report"}};
}
struct Problem {
  json::object metadata;
  NativeAlgorithm handler;
  NativeInputAlgorithm input_handler = nullptr;
};
const std::vector<Problem>& definitions() {
  static const auto registry = [] {
    auto source_mode = parameter("string", "independent");
    source_mode["choices"] = json::array{"independent", "nearest_source"};
    auto depth = parameter("integer", nullptr, false, true);
    depth["minimum"] = 0;
    depth["maximum"] = UINT32_MAX;
    auto mode = parameter("string", "count");
    mode["choices"] = json::array{"count", "enumerate"};
    auto limit = parameter("integer", nullptr, false, true);
    limit["minimum"] = 1;
    auto port = [](const char* kind) {
      return json::object{{"type", kind}, {"availability", "runtime_checked"}};
    };
    auto choice = [](const char* initial, json::array choices) {
      auto p = parameter("string", initial);
      p["choices"] = choices;
      return p;
    };
    auto positive = [](json::value initial, bool nullable = false) {
      auto p = parameter("integer", initial, false, nullable);
      p["minimum"] = 1;
      return p;
    };
    auto real = [](double initial, double minimum, std::optional<double> maximum = {}) {
      auto p = parameter("number", initial);
      p["minimum"] = minimum;
      if (maximum) p["maximum"] = *maximum;
      return p;
    };
    const json::array gpu{
        json::object{{"id", "libcugraph"}, {"device", "gpu"}, {"compiled", cugraph_compiled()},
          {"source_commit", cugraph_extension_compiled()
              ? json::value("8ff922fabf4521cf540a7ac3cfae857f7edc6f10") : json::value(nullptr)}}};
    const json::array cpp_gpu{json::object{
        {"id", "libcugraph"}, {"device", "gpu"}, {"compiled", cugraph_cpp_compiled()}}};
    const auto seed = parameter("integer", nullptr, false, true);
    const auto weights = choice("unweighted", {"unweighted", "edge_weight"});
    const auto extension_backend = [](const char* id, const char* quality) {
      return json::object{{"id", id}, {"device", "gpu"}, {"compiled", cugraph_extension_compiled()},
          {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "cuGraph"},
          {"quality", quality}, {"license", "Apache-2.0"}, {"source", "https://github.com/rapidsai/cugraph"},
          {"source_commit", "8ff922fabf4521cf540a7ac3cfae857f7edc6f10"}};
    };
    const json::array spectral_gpu{extension_backend("libcugraph", "exact")};
    auto link_backends = gpu;
    link_backends.push_back(extension_backend("libcugraph-overlap-coefficient-link", "exact"));
    link_backends.push_back(extension_backend("libcugraph-sorensen-dice-link", "exact"));
    auto cosine_backend = extension_backend("libcugraph-cosine-neighborhood-link", "exact");
    cosine_backend["limits"] = json::object{{"scope", "Explicit scoring_measure=cosine on undirected simple neighborhoods. Original weights and loops ignored. Weighted binary incidence, up to 512 vertices and 4194304 pair coordinates before top_k. Empty neighborhood similarity is zero."}};
    link_backends.push_back(std::move(cosine_backend));
    const auto networkit_backend = [](const char* id, const char* quality) {
      return json::object{{"id", id}, {"device", "cpu"}, {"compiled", networkit_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "NetworKit"},
          {"quality", quality}, {"license", "MIT"}, {"source", "https://github.com/networkit/networkit"},
          {"source_commit", "81664f058c5fab70683cd76e61202e76db0acf91"},
          {"execution", "isolated native worker; one OpenMP thread"}};
    };
    auto networkit_links = networkit_backend("networkit", "exact");
    networkit_links["explicit_backend_required"] = true;
    networkit_links["limits"] = json::object{{"scope", "Explicit NetworKit on undirected graphs up to 64 vertices. KatzIndex checks every truncated walk score at lengths 1..6 with damping 1/2, 1/4, 1/8 or 1/16. Any lost walk multiplicity rejects the entire request. Rooted PageRank averages both directions with restart 0.1..0.9 and a 1e-9 L1 error check per root. Candidate endpoints must have positive degree for PageRank."},
        {"max_vertices", 64},
        {"parameters", json::object{
            {"scoring_measure", json::object{{"choices", json::array{"katz_index", "rooted_pagerank"}}}}}}};
    link_backends.push_back(std::move(networkit_links));
    auto spectral_networkit = spectral_gpu;
    spectral_networkit.push_back(networkit_backend("networkit", "exact"));
    const json::array networkit_exact{networkit_backend("networkit", "exact")};
    const auto boost_backend = [](const char* id) {
      return json::object{{"id", id}, {"device", "cpu"}, {"compiled", boost_graph_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "Boost Graph Library"},
          {"quality", "exact"}, {"license", "BSL-1.0"}, {"source", "https://github.com/boostorg/graph"},
          {"source_commit", "e62d023c0bef25b748f4b3d8a5af0e4769bfa627"}};
    };
    auto closeness_backends = networkit_exact;
    closeness_backends.push_back(boost_backend("boost"));
    auto ranked_closeness = boost_backend("boost-ranked-closeness");
    ranked_closeness["explicit_backend_required"] = true;
    ranked_closeness["limits"] = json::object{
        {"scope", "Explicit Boost.Graph ranked closeness with 1 <= top_k <= n, at most 4096 vertices and 32768 records. Use upstream BFS for hops or Dijkstra for strictly positive lengths, then Boost closeness. Keep minimum parallel lengths and drop loops. Rank all scores by descending value then typed ID. No early pruning."},
        {"max_vertices", 4096}, {"max_edges", 32768},
        {"parameters", json::object{
            {"normalization", json::object{{"choices", json::array{"wasserman_faust", "standard"}}}},
            {"top_k", json::object{{"minimum", 1}, {"nullable", false}, {"requires_explicit_value", true}}}}}};
    closeness_backends.push_back(std::move(ranked_closeness));
    const auto lagraph_backend = [](const char* quality) {
      return json::object{{"id", "lagraph"}, {"device", "cpu"}, {"compiled", lagraph_compiled()},
          {"runtime", "native"}, {"language", "C/C++"}, {"library", "LAGraph / SuiteSparse:GraphBLAS"},
          {"quality", quality}, {"license", "BSD-2-Clause AND Apache-2.0"},
          {"source", "https://github.com/GraphBLAS/LAGraph"},
          {"source_commit", "7543de1f310371c540c23ff5da82705aa4e94ea0"}};
    };
    const json::object faiss_backend{{"id","faiss"},{"device","cpu"},{"compiled",faiss_compiled()},
        {"runtime","native"},{"language","C++"},{"library","FAISS HNSW"},{"quality","approximate"},
        {"license","MIT"},{"source","https://github.com/facebookresearch/faiss"},
        {"source_commit","07979b10e64d39a611196483f103b2d7b349b5f7"}};
    auto faiss_gpu_ivf = faiss_backend;
    faiss_gpu_ivf["id"] = "faiss-gpu-ivf-flat";
    faiss_gpu_ivf["library"] = "FAISS";
    faiss_gpu_ivf["license"] = "MIT AND Apache-2.0";
    faiss_gpu_ivf["device"] = "gpu";
    faiss_gpu_ivf["language"] = "CUDA/C++";
    faiss_gpu_ivf["compiled"] = faiss_gpu_compiled();
    auto faiss_gpu_cagra = faiss_gpu_ivf;
    faiss_gpu_cagra["id"] = "faiss-gpu-cagra";
    const auto igraph_backend=[](const char* id,const char* quality="exact") {
      return json::object{{"id",id},{"device","cpu"},{"compiled",igraph_compiled()},
        {"runtime","native"},{"language","C/C++"},{"library","igraph"},{"quality",quality},
        {"license","GPL-2.0-or-later AND GPL-2.0-only AND LGPL-3.0-or-later"},
        {"source","https://github.com/igraph/igraph"},{"source_commit","b9b573902ccbe393a78252ab5e94c7876ed92597"}};
    };
    const json::object nauty_backend{{"id","nauty"},{"device","cpu"},{"compiled",nauty_compiled()},
        {"runtime","native"},{"language","C"},{"library","nauty & Traces"},{"quality","exact"},
        {"license","Apache-2.0"},{"source","https://pallini.di.uniroma1.it"},
        {"source_commit","9fc4edae04f88a0f5883985be3b39cf7f898fd6cc96e96b9ee25452743cc1b5b"}};
    auto traces_backend = nauty_backend;
    traces_backend["id"] = "nauty-traces";
    const json::object gbolt_backend{{"id", "gbolt"}, {"device", "cpu"}, {"compiled", gbolt_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "gBolt"},
        {"quality", "exact"}, {"license", "BSD-2-Clause AND MIT"},
        {"source", "https://github.com/Jokeren/gBolt"},
        {"source_commit", "83774d171c99fc22756d790c39d0158ec613e786"}};
    const json::object infomap_backend{{"id", "infomap"}, {"device", "cpu"}, {"compiled", infomap_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "Infomap"},
        {"quality", "approximate"}, {"license", "GPL-3.0-or-later"},
        {"source", "https://github.com/mapequation/infomap"}, {"source_commit", "6f0dc9547eddc810169c7b13423babbabc5ab31a"}};
    const json::object kahypar_backend{{"id", "kahypar"}, {"device", "cpu"}, {"compiled", kahypar_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "KaHyPar"},
        {"quality", "approximate"}, {"license", "GPL-3.0-or-later"},
        {"source", "https://github.com/kahypar/kahypar"}, {"source_commit", "d207276070d176097273f7d4ee94043067eb97f0"}};
    const json::object mt_backend{{"id", "mt-kahypar"}, {"device", "cpu"}, {"compiled", mt_kahypar_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "Mt-KaHyPar"},
        {"quality", "approximate"}, {"license", "MIT AND Apache-2.0 AND BSD-3-Clause"},
        {"source", "https://github.com/kahypar/mt-kahypar"}, {"source_commit", "efbd81d1d93f2177096d181946fcb2fc0ca3a997"}};
    const json::object orca_backend{{"id","orca"},{"device","cpu"},{"compiled",orca_compiled()},
      {"runtime","native"},{"language","C++"},{"library","ORCA"},{"quality","exact"},{"license","GPL-3.0-or-later"},
      {"source","https://file.biolab.si/biolab/supp/orca/"},{"source_commit","ddad4dda1724a8b14a02176774cc8b5f277e68179b3806c755c10078d59988fc"},
      {"limits",json::object{{"scope","Original count4/count5; sizes 2..5, at most512 vertices; counts and vertex orbits, no instance listing. Static conversion to the shared atlas labels."}}}};
    const json::object kahip_backend{{"id","kahip"},{"device","cpu"},{"compiled",kahip_compiled()},
      {"runtime","native"},{"language","C++"},{"library","KaHIP"},{"quality","approximate"},
      {"license","MIT"},{"source","https://github.com/KaHIP/KaHIP"},{"source_commit","2b60f2238fcb9452f1be3aac2ce231b5cb7b23ce"},
      {"limits",json::object{{"scope","Explicit approximate edge_cut only; positive integer vertex/edge weights with totals <=2^29-1; seed0, one thread. Independent exact lower/upper balance and cut checks; no optimum or infeasibility certificate."}}}};
    const json::object kaminpar_backend{{"id","kaminpar"},{"device","cpu"},{"compiled",kaminpar_compiled()},
      {"runtime","native"},{"language","C++"},{"library","KaMinPar"},{"quality","approximate"},
      {"license","MIT AND Apache-2.0"},{"source","https://github.com/KaHIP/KaMinPar"},{"source_commit","387a6d7ab394e2c124abe9b4f326df6a17cb0557"},
      {"limits",json::object{{"scope","Explicit approximate edge_cut only; positive integer vertex/edge weights with totals <=2^29-1; seed0, one thread. Independent exact lower/upper balance and cut checks; no optimum or infeasibility certificate."}}}};
    const json::object metis_backend{{"id", "metis"}, {"device", "cpu"}, {"compiled", metis_compiled()},
        {"runtime", "native"}, {"language", "C/C++"}, {"library", "METIS / GKlib"},
        {"quality", "approximate"}, {"license", "Apache-2.0"},
        {"source", "https://github.com/KarypisLab/METIS"},
        {"source_commit", "f86e4e1cd6f891a22676845f6f38a278b028919c"}};
    const json::object cuvs_backend{{"id", "cuvs"}, {"device", "gpu"}, {"compiled", cuvs_compiled()},
        {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "cuVS"},
        {"quality", "approximate"}, {"license", "Apache-2.0"},
        {"source", "https://github.com/rapidsai/cuvs"},
        {"source_commit", "24ee1bf1cb17cad0ac611e39643af39ee1870124"}};
    auto cagra_backend = cuvs_backend;
    cagra_backend["id"] = "cuvs-cagra";
    auto hnsw_backend = cuvs_backend;
    hnsw_backend["id"] = "cuvs-hnsw";
    auto descent_backend = cuvs_backend;
    descent_backend["id"] = "cuvs-nn-descent";
    auto independent_backends = original_mining_backends("maximum-clique");
    independent_backends.push_back(json::object{{"id", "kamis"}, {"device", "cpu"},
        {"compiled", kamis_compiled()}, {"runtime", "native"}, {"language", "C++"},
        {"library", "KaMIS"}, {"quality", "approximate"},
        {"license", "MIT AND BSD-3-Clause-LBNL AND BSD-3-Clause"},
        {"source", "https://github.com/KarlsruheMIS/KaMIS"},
        {"source_commit", "2e4b3861b8063f05e8520434b97ce59e21ca49e7"}});
    const auto fork_backend = [](const char* id) {
      return json::object{{"id",id},{"device","gpu"},{"compiled",cugraph_gthinker_compiled()},
          {"runtime","native"},{"language","CUDA/C++"},{"library","cugraph-gthinker"},
          {"quality","exact"},{"license","NOASSERTION"},
          {"source_commit","5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e"}};
    };
    auto clustering_backends = networkit_exact;
    clustering_backends.push_back(lagraph_backend("exact"));
    const auto lemon_flow_backend = [](const char* id) {
      return json::object{{"id", id}, {"device", "cpu"}, {"compiled", lemon_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "LEMON"},
          {"quality", "exact"}, {"license", "BSL-1.0"}, {"source", "https://lemon.cs.elte.hu"},
          {"source_commit", "bdabbf66b2ad131199059736178664f44c69adaf"},
          {"limits", json::object{{"capacities", "nonnegative integers; total capacity+1<2^50"},
              {"max_split_vertices", 200000}, {"max_normalized_arcs", 1000000}}}};
    };
    const auto lemon_extension_backend = [](const char* id, const char* scope, std::uint64_t max_vertices = 10000, std::uint64_t max_edges = 100000) {
      return json::object{{"id", id}, {"device", "cpu"}, {"compiled", lemon_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "LEMON"},
          {"quality", "exact"}, {"license", "BSL-1.0"}, {"source", "https://lemon.cs.elte.hu"},
          {"source_commit", "bdabbf66b2ad131199059736178664f44c69adaf"},
          {"limits", {{"max_vertices", max_vertices}, {"max_edges", max_edges}, {"scope", scope}}}};
    };
    auto shortest_path_backends = gpu;
    shortest_path_backends.push_back(json::object{{"id", "lemon"}, {"device", "cpu"},
        {"compiled", lemon_compiled()}, {"runtime", "native"}, {"language", "C++"},
        {"library", "LEMON"}, {"quality", "exact"}, {"license", "BSL-1.0"},
        {"source", "https://lemon.cs.elte.hu"},
        {"source_commit", "bdabbf66b2ad131199059736178664f44c69adaf"}});
    shortest_path_backends.push_back(boost_backend("boost-bellman-ford-negative"));
    auto core_backends = gpu;
    for (const auto& backend : original_mining_backends("k-core")) core_backends.push_back(backend);
    auto betweenness_backends = gpu;
    for (const auto& backend : original_mining_backends("betweenness-centrality"))
      betweenness_backends.push_back(backend);
    betweenness_backends.push_back(extension_backend("libcugraph-sampled-betweenness", "approximate"));
    std::vector<Problem> result{
        {card(
             "node-lookup", "graph_record_queries", "Look up entity records",
             "Native deterministic selection of original vertex records by typed IDs and AND field "
             "predicates. Explicit empty vertex lists select nothing. Missing fields match only "
             "exists=false; unknown field paths fail. Counts remain complete when row collections "
             "are capped.",
             {{"vertices", parameter("array", nullptr, false, true)},
              {"vertex_filters", parameter("array", json::array{})},
              {"result_limit", positive(nullptr, true)}},
             {{"rows", port("table")}, {"count", port("scalar")}, {"vertices", port("vertex_set")}},
             {}),
         node_lookup},
        {card("edge-filter", "graph_record_queries",
              "Filter relationship records and join endpoint attributes",
              "Native deterministic original-edge selection without collapsing loops or parallel "
              "events. Edge and source/target predicates use stored endpoints even for undirected "
              "input. Typed IDs, exact decimal scalar comparisons and explicit incomplete capped "
              "ports.",
              {{"edge_ids", parameter("array", nullptr, false, true)},
               {"edge_filters", parameter("array", json::array{})},
               {"source_filters", parameter("array", json::array{})},
               {"target_filters", parameter("array", json::array{})},
               {"result_limit", positive(nullptr, true)}},
              {{"rows", port("table")},
               {"count", port("scalar")},
               {"edges", port("edge_ids")},
               {"vertices", port("vertex_set")}},
              {}),
         edge_filter},
        {card(
             "neighbors", "graph_record_queries",
             "Find nearby entities over selected relationships",
             "Native filtered hop reachability with exact distances. Directed out/in/both "
             "traversal; undirected edges traverse both ways. Parallel records do not duplicate "
             "vertices; include_seed controls the root. Original input vertex ordering and "
             "explicit collection completeness.",
             {{"entity", parameter("vertex_id", nullptr, true)},
              {"hops", parameter("integer", 1)},
              {"direction", choice("out", {"out", "in", "both"})},
              {"edge_filters", parameter("array", json::array{})},
              {"include_seed", parameter("boolean", false)},
              {"result_limit", positive(nullptr, true)}},
             {{"rows", port("table")}, {"count", port("scalar")}, {"vertices", port("vertex_set")}},
             {}),
         query_neighbors},
        {card(
             "common-neighbors", "graph_record_queries",
             "Find the direct neighbors two entities share",
             "Native intersection of direct filtered neighbor sets, preserving the declared "
             "direction and self-loop adjacency meaning. Typed entity IDs; stable original vertex "
             "order. Complete count with explicitly capped collections.",
             {{"source", parameter("vertex_id", nullptr, true)},
              {"target", parameter("vertex_id", nullptr, true)},
              {"direction", choice("out", {"out", "in", "both"})},
              {"edge_filters", parameter("array", json::array{})},
              {"result_limit", positive(nullptr, true)}},
             {{"rows", port("table")}, {"count", port("scalar")}, {"vertices", port("vertex_set")}},
             {}),
         query_common_neighbors},
        {card("query-paths", "graph_record_queries",
              "Find bounded connections between two entities",
              "Native iterative enumeration of all hop-shortest or all vertex-simple paths within "
              "max_hops. Filtered directed out/in/both traversal with parallel edge identities "
              "preserved. Source equal to target has one zero-edge path. Counts are exhaustive; "
              "capped path and membership ports are incomplete.",
              {{"source", parameter("vertex_id", nullptr, true)},
               {"target", parameter("vertex_id", nullptr, true)},
               {"mode", choice("shortest", {"shortest", "all_simple"})},
               {"max_hops", parameter("integer", 3)},
               {"direction", choice("out", {"out", "in", "both"})},
               {"edge_filters", parameter("array", json::array{})},
               {"result_limit", positive(nullptr, true)}},
              {{"rows", port("table")},
               {"count", port("scalar")},
               {"vertices", port("vertex_set")},
               {"edges", port("edge_ids")}},
              {}),
         query_paths},
        {card("graph-aggregate", "graph_record_queries", "Summarize recorded numeric values",
              "Native count, sum, average, minimum or maximum of an explicit field, grouped by a "
              "scalar field or vertex. Exact decimal rational arithmetic is authoritative; display "
              "values disclose rounding. Per-vertex edge groups include isolates and count loops "
              "once. Missing numeric/group fields fail. Stable exact-value sorting and "
              "completeness-aware result limits.",
              {{"scope", choice("edges", {"vertices", "edges"})},
               {"filters", parameter("array", json::array{})},
               {"metric", choice("count", {"count", "sum", "avg", "min", "max"})},
               {"field", parameter("string", nullptr, false, true)},
               {"group_by", parameter("string", nullptr, false, true)},
               {"direction", choice("out", {"out", "in", "both"})},
               {"order", choice("input", {"input", "ascending", "descending"})},
               {"result_limit", positive(nullptr, true)}},
              {{"rows", port("table")},
               {"count", port("scalar")},
               {"scores", port("vertex_scores")}},
              {}),
         graph_aggregate},
        {card("query-subgraph", "graph_record_queries", "Extract selected records as a graph",
              "Native vertex-induced, edge-induced or filtered-neighborhood extraction. Preserve "
              "typed IDs, original attributes, direction, weights, loop and parallel records. Edge "
              "mode retains endpoints; vertex mode retains selected isolates. Derived graph "
              "identity carries source content lineage.",
              {{"mode", choice("vertices", {"vertices", "edges", "neighborhood"})},
               {"vertices", parameter("array", nullptr, false, true)},
               {"edge_ids", parameter("array", nullptr, false, true)},
               {"entity", parameter("vertex_id", nullptr, false, true)},
               {"hops", parameter("integer", 1)},
               {"direction", choice("out", {"out", "in", "both"})},
               {"vertex_filters", parameter("array", json::array{})},
               {"edge_filters", parameter("array", json::array{})}},
              {{"graph", port("graph")},
               {"vertices", port("vertex_set")},
               {"edges", port("edge_ids")}},
              {}),
         query_subgraph},
        {card("node-embedding", "node_embedding",
              "Learn vertex vectors from edge or walk context objectives",
              "Learn vertex vectors under an explicit graph-context objective. Existing native LINE, DeepWalk and node2vec modes use fixed contexts, full-softmax cross entropy and L2 regularization with declared weighted projection. Explicit pyg_sgns_tied uses original PyG Node2Vec with sampled negatives, SparseAdam and a tied table. The pyg backend uses uniform walks. The pyg-biased-node2vec backend accepts bounded return and outward biases on undirected topology. Explicit graphvite_sgns selects GraphVite CUDA LINE, DeepWalk or biased node2vec with separate source and context tables and sampled logistic loss. Preserve typed vertices and declare context, loop, parallel and dead-end semantics. Report the attained objective or its labeled diagnostic sample; no global optimum or unique embedding claim.",
              {{"model", parameter("string", nullptr, true)},
               {"dimensions", parameter("integer", nullptr, true)},
               {"training_parameters", parameter("object", nullptr, true)},
               {"random_seed", seed}},
              {{"embeddings", port("vertex_embeddings")},
               {"context_embeddings", port("vertex_embeddings")}},
              {}),
         node_embedding},
        {card("knowledge-graph-embedding", "knowledge_graph_embedding",
              "Learn typed directed triple scores",
              "Train on declared directed triples. Preserve relation identities, self triples and "
              "isolated entities. Collapse duplicate triples. Validation uses known relations and "
              "never affects fitting. Native DistMult uses logistic loss on fixed corruptions plus "
              "L2. Explicit PyKEEN and DGL-KE backends offer TransE, RotatE, ComplEx and DistMult. "
              "DGL-KE uses alternating head and tail corruptions with row-wise AdaGrad. Report "
              "filtered validation ranks with pessimistic ties for DGL-KE and average ties otherwise.",
              {{"model", parameter("string", nullptr, true)},
               {"dimensions", parameter("integer", nullptr, true)},
               {"training_triples", parameter("array", nullptr, true)},
               {"validation_triples", parameter("array", json::array{})},
               {"training_parameters", parameter("object", nullptr, true)}},
              {{"entities", port("vertex_embeddings")}, {"relations", port("relation_embeddings")}},
              {}),
         knowledge_embedding},
        {card("node-learning", "node_classification_regression",
              "Train a graph-based vertex classifier or regressor",
              "Explicit architecture selects native sgc, PyG gcn/graphsage/gat/sgconv, DGL dgl_gcn/dgl_graphsage/dgl_gat, or NetworkX harmonic_function/local_global_consistency. Native sgc uses mean-message layers and a trained "
              "linear softmax or scalar regression readout. Numeric vertex_features and "
              "training_labels use objects containing typed {vertex,value} rows. Disjoint "
              "train/validation/test IDs; preprocessing and loss use training labels only. "
              "Transductive unlabeled features/topology are explicit. Saved coefficients, split "
              "metrics, objective and convergence status; one self message, collapsed parallels, "
              "weights ignored.",
              {{"task", parameter("string", nullptr, true)},
               {"vertex_features", parameter("object", nullptr, true)},
               {"training_labels", parameter("object", nullptr, true)},
               {"split", parameter("object", nullptr, true)},
               {"model_definition", parameter("object", nullptr, true)}},
              {{"predictions", port("vertex_predictions")},
               {"model", port("model_state")},
               {"metrics", port("learning_metrics")}},
              {}),
         node_learning},
        {card("graph-learning", "graph_classification_regression",
              "Train a permutation-invariant graph predictor",
              "Independent graph predictors with explicit architecture: native mean_graph_convolution "
              "preserves mean message passing, sum/mean pooling and linear classification/regression. "
              "Optional original PyG mean GraphConv, DiffPool, GIN and SAGPool classifiers require explicit named "
              "architectures and nonempty graphs. Structural [one,in-degree,out-degree] or attribute "
              "features; disjoint graph splits, train-only fitted preprocessing and supervised loss, "
              "saved model state and held-out metrics. Weights ignored; no cross-graph edges.",
              {{"task", parameter("string", nullptr, true)},
               {"graph_labels", parameter("object", nullptr, true)},
               {"split", parameter("object", nullptr, true)},
               {"model_definition", parameter("object", nullptr, true)}},
              {{"predictions", port("graph_predictions")},
               {"model", port("model_state")},
               {"metrics", port("learning_metrics")}},
              {}),
         nullptr, graph_learning},
        {card("hypergraph-node-learning", "hypergraph_node_learning",
              "Learn vertex targets through the original hyperedge incidence",
              "Native hgnn-linear-v1: weighted hyperedge feature means followed by normalized "
              "vertex incidence means and a trained linear softmax/regression layer. No pairwise "
              "projection. Isolates retain features, singleton edges remain. Feature, target and "
              "split attributes are explicit; only train labels fit parameters or preprocessing. "
              "Record model state, finite predictions and metrics with split denominators. "
              "Optional model_parameters declare layers and optimizer settings.",
              {{"task", choice("classification", {"classification", "regression"})},
               {"feature_key", parameter("string", "features")},
               {"target_key", parameter("string", "target")},
               {"split_key", parameter("string", "split")},
               {"model", parameter("string", nullptr, true)},
               {"seed", parameter("integer", 0)},
               {"model_parameters", parameter("object", json::object{})}},
              {{"predictions", port("vertex_predictions")},
               {"model", port("model_state")},
               {"metrics", port("learning_metrics")}},
              {}),
         nullptr, hypergraph_learning},
        {card("graph-geolocation", "graph_based_geolocation",
              "Estimate vertex coordinates by spatial propagation or supervised regression",
              "Native geodesic median propagation minimizes weighted spherical distance over seed "
              "locations in each component. Use undirected nonnegative input, reject loops and "
              "sum parallel weights. Seedless components remain unresolved. Explicit "
              "gunrock_spatial_median estimates from adjacent fixed seeds at unit strengths with "
              "no adjacent unknowns and no convergence claim. Explicit hb-geo and gt-geo fit a "
              "CPU model on one simple connected unit graph using degree features and "
              "training-only normalization. Report neighbor dispersion and optional held-out "
              "haversine errors. Estimates have no accuracy or calibration guarantee.",
              {{"method_family", parameter("string", nullptr, true)},
               {"seed_locations", parameter("object", nullptr, true)},
               {"method_definition", parameter("object", nullptr, true)},
               {"hold_seeds_fixed", parameter("boolean", true)},
               {"training_definition", parameter("object", nullptr, false, true)}},
              {{"locations", port("vertex_locations")}, {"confidence", port("vertex_confidence")}},
              {}),
         graph_geolocation},
        {card("graph-condensation", "graph_condensation",
              "Learn a small synthetic training graph",
              "Learn features for a budgeted synthetic graph and measure held-out classification "
              "utility against training on the original graph. Use undirected nonnegative weights, "
              "sum parallel edges and reject loops. Only training labels enter fitting. Synthetic "
              "vertices have fresh IDs and fixed class labels. Native gradient_matching_linear_sgc_v1 "
              "matches softmax gradients at zero parameters on edgeless synthetic data using "
              "transductive SGC features. The explicit GraphSlim CPU backend fits on the training "
              "subgraph. GCond and DosCond learn weighted adjacency. GCDM uses identity propagation.",
              {{"synthetic_vertex_budget", parameter("integer", nullptr, true)},
               {"feature_key", parameter("string", "features")},
               {"label_key", parameter("string", "label")},
               {"split_key", parameter("string", "split")},
               {"method", parameter("string", nullptr, true)},
               {"seed", parameter("integer", 0)},
               {"method_parameters", parameter("object", json::object{})}},
              {{"graph", port("graph")}}, {}),
         graph_condensation},
        {card("graph-anomalies", "graph_anomaly_detection",
              "Rank graph entities against a declared reference",
              "Rank graph entities against an explicit normality reference. Statistical modes use population or declared location/scale and weighted standardized L1, L2 or maximum deviation, preserving zero-variance failures. Explicit PyGOD modes fit original unsupervised vertex detectors on the declared transductive input graph and score the final model, or replay its saved state on that exact graph. Preserve typed entity IDs, stable score ordering and top-k completeness; scores are relative to the declared baseline, not ground truth.",
              {{"anomaly_target", parameter("string", nullptr, true)},
               {"feature_definitions", parameter("array", nullptr, true)},
               {"normality_reference", parameter("object", nullptr, true)},
               {"scoring_definition", parameter("object", nullptr, true)},
               {"candidate_entities", parameter("array", nullptr, false, true)},
               {"subgraphs", parameter("array", nullptr, false, true)},
               {"top_k", parameter("integer", nullptr, true)}},
              {{"ranking", port("entity_ranking")}}, {}),
         graph_anomalies},
        {card("entity-resolution", "entity_resolution_blocking",
              "Find candidate record pairs and resolve declared matches",
              "Complete native disjunctive blocking rules with equality, Unicode tokens, codepoint "
              "Levenshtein or exact numeric difference. ICU NFKC and full case folding; optional "
              "missing fields fail the predicate. Input edges are unused hints. "
              "Connected-components resolution or exact bounded minimum candidate-pair "
              "disagreement partitions; neutral noncandidates and no cross-component clusters.",
              {{"task", parameter("string", nullptr, true)},
               {"blocking_rules", parameter("array", nullptr, true)},
               {"match_decision_rule", parameter("object", nullptr, false, true)},
               {"clustering_policy",
                choice("connected_components", {"connected_components", "correlation_clustering"})},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"candidates", port("record_pair_collection")},
               {"clusters", port("vertex_partition")}},
              {}),
         entity_resolution},
        {card("graph-edit-distance", "graph_edit_distance_mcs",
              "Compute graph edit cost with an executable witness",
              "Compute the exact edit cost on normalized directed or undirected graphs with "
              "categorical labels and rational costs. Each result includes a checked edit script "
              "with stable handles. Weights and timestamps are ignored.",
              {{"other_graph", parameter("object", nullptr, true)},
               {"label_match_policy", choice("exact", {"exact", "ignore_labels"})},
               {"vertex_label_fields", parameter("array", json::array{"label", "type"})},
               {"edge_label_fields", parameter("array", json::array{"type"})},
               {"self_loops", choice("drop", {"drop", "reject"})},
               {"parallel_edges", choice("reject", {"reject", "collapse"})},
               {"solution_quality", choice("exact", {"exact"})},
               {"edit_costs", parameter("object", json::object{})}},
              {{"distance", port("rational_scalar")},
               {"mapping", port("cross_graph_mapping")},
               {"edits", port("table")}},
              {}),
         graph_edit_distance},
        {card("maximum-common-subgraph", "graph_edit_distance_mcs",
              "Find the largest common graph by vertex count",
              "Exact bounded native induced matching, or label-compatible maximum vertex matching "
              "for non-induced output where isolated vertices are allowed. Preserve direction and "
              "selected categorical labels, ignore weights/timestamps. Returns a checked common "
              "graph and injective correspondence. No secondary maximum-edge objective. Explicit "
              "loop/parallel normalization.",
              {{"other_graph", parameter("object", nullptr, true)},
               {"label_match_policy", choice("exact", {"exact", "ignore_labels"})},
               {"vertex_label_fields", parameter("array", json::array{"label", "type"})},
               {"edge_label_fields", parameter("array", json::array{"type"})},
               {"self_loops", choice("drop", {"drop", "reject"})},
               {"parallel_edges", choice("reject", {"reject", "collapse"})},
               {"induced", parameter("boolean", true)}},
              {{"graph", port("graph")},
               {"mapping", port("cross_graph_mapping")},
               {"size", port("scalar")}},
              {}),
         maximum_common_subgraph},
        {card("graph-coarsening", "graph_coarsening",
              "Aggregate vertices and edges into a weighted quotient graph",
              "Supplied integer partition or native greedy maximal matching; all vertices remain "
              "represented. Undirected nonnegative input, reject loops. Sum original parallel edge "
              "weights once, retain or drop intra-cluster edges, sum or mean feature vectors. "
              "Exact rational aggregates are reported separately from rounded binary64 graph "
              "values. Greedy partition has no optimality claim.",
              {{"cluster_assignment", parameter("array", nullptr, false, true)},
               {"method", choice("greedy_matching", {"greedy_matching"})},
               {"self_loop_policy", choice("keep", {"keep", "drop"})},
               {"feature_reduction", choice("sum", {"sum", "mean"})}},
              {{"graph", port("graph")}, {"mapping", port("vertex_coarsening")}}, {}),
         graph_coarsening},
        {card("spectral-sparsification", "spectral_graph_sparsification",
              "Sample fewer edges and measure every Laplacian distortion direction",
              "Static sampling uses effective resistance with replacement and importance "
              "reweighting. Explicit dyGRASS updates a supplied sparsifier using ordered insertions "
              "and deletions on GPU. Both modes measure all generalized eigenvalues on grounded "
              "Laplacians and enforce the requested edge budget and optional epsilon. Inputs are "
              "simple undirected weighted graphs. No probabilistic approximation guarantee.",
              {{"mode", choice("static", {"static", "dynamic_updates"})},
               {"initial_sparsifier", parameter("object", nullptr, false, true)},
               {"update_stream", parameter("array", json::array{})},
               {"edge_budget", parameter("integer", nullptr, true)},
               {"epsilon", parameter("number", nullptr, false, true)},
               {"random_seed", parameter("integer", 0)}},
              {{"graph", port("graph")}}, {}),
         spectral_sparsification},
        {card("frequent-subgraphs", "frequent_subgraph_mining",
              "Mine patterns shared across graph transactions",
              "Exact bounded native enumeration of simple labeled directed or undirected patterns, "
              "including disconnected and isolated vertices by default; connected_only restricts patterns. "
              "gBolt requires connected_only=true and induced=false on undirected transactions. "
              "Support counts transactions once. "
              "Native lexicographic canonicalization has its own stable pattern IDs. Positive "
              "support fraction uses exact decimal comparison. Explicit loop and parallel "
              "policies; no Python runtime.",
              {{"minimum_support_fraction", parameter("number", nullptr, true)},
               {"minimum_edges", parameter("integer", 1)},
               {"maximum_edges", parameter("integer", nullptr, true)},
               {"minimum_vertices", parameter("integer", 1)},
               {"maximum_vertices", parameter("integer", nullptr, false, true)},
               {"induced", parameter("boolean", false)},
               {"label_semantics",
                choice("vertex_and_edge_type",
                       {"unlabeled", "vertex_type", "edge_type", "vertex_and_edge_type"})},
               {"self_loops", choice("reject", {"reject", "drop"})},
               {"parallel_edges", choice("reject", {"reject", "collapse"})},
               {"include_supporting_graph_ids", parameter("boolean", false)},
               {"connected_only", parameter("boolean", false)}},
              {{"patterns", port("pattern_collection")}, {"count", port("scalar")}}, {gbolt_backend}),
         nullptr, frequent_subgraphs},
        {card("single-graph-frequent-subgraphs", "single_graph_frequent_subgraph_mining",
              "Mine frequent labeled patterns within a graph",
              "Exact connected undirected patterns including single vertices. Minimum-image "
              "support is the smallest host image-set size over all injective embeddings. Every "
              "vertex needs the selected label or type. Reject loops; explicit parallel collapse. "
              "Native canonical IDs, bounded enumeration and complete counts; count mode does not "
              "materialize patterns.",
              {{"minimum_image_support", parameter("integer", nullptr, true)},
               {"max_pattern_edges", parameter("integer", nullptr, true)},
               {"match_mode", choice("non_induced", {"non_induced", "induced"})},
               {"output_mode", choice("count", {"count", "patterns"})},
               {"vertex_label_field", choice("label", {"label", "type"})},
               {"parallel_edges", choice("reject", {"reject", "collapse"})},
               {"include_images", parameter("boolean", false)}},
              {{"patterns", port("pattern_collection")}, {"count", port("scalar")}}, {}),
         single_graph_frequent},
        {card("temporal-motifs", "temporal_motif_mining",
              "Count graph patterns with ordered edge events",
              "Exact native structural matching and injective event assignments. Rational UTC "
              "timestamps, acyclic partial order, inclusive duration limit, optional temporal "
              "inducedness and typed predicates. Event tuples in query-edge input order identify "
              "occurrences. Counts and vertex participation remain complete when instance lists "
              "are capped.",
              {{"temporal_motif", parameter("object", nullptr, true)},
               {"maximum_duration_seconds", parameter("number", nullptr, true)},
               {"allow_equal_timestamps", parameter("boolean", false)},
               {"temporal_induced", parameter("boolean", false)},
               {"list_instances", parameter("boolean", false)},
               {"result_limit", positive(nullptr, true)}},
              {{"instances", port("temporal_occurrence_collection")}}, {}),
         temporal_motifs},
        {card("knn-graph", "knn_graph_construction", "Connect nearby feature vectors",
              "Euclidean, squared Euclidean or cosine k-nearest-neighbor graphs with self-exclusion and typed vector IDs. "
              "Exact exhaustive search is the default. Approximate search must be requested explicitly. FAISS offers CPU HNSW, GPU IVF-Flat and GPU CAGRA. cuVS offers GPU IVF-Flat, CAGRA, NN-Descent graph construction and GPU-built HNSW with CPU queries. "
              "Directed, union or mutual symmetrization. Cosine rejects zero vectors. Distances are recomputed from original features.",
              {{"k", parameter("integer", nullptr, true)},
               {"distance",
                choice("squared_euclidean", {"squared_euclidean", "euclidean", "cosine"})},
               {"search_mode", choice("exact", {"exact", "approximate"})},
               {"symmetrization", choice("directed", {"directed", "union", "mutual"})}},
              {{"graph", port("graph")}, {"neighbors", port("neighbor_lists")}}, {cuvs_backend, faiss_backend, cagra_backend, hnsw_backend, faiss_gpu_ivf, faiss_gpu_cagra, descent_backend}),
         nullptr, knn_graph},
        {card(
             "hypergraph-partitioning", "hypergraph_partitioning",
             "Partition hyperedges directly with bounded vertex weights",
             "Exact native enumeration of nonempty parts, optimizing weighted cut-net or "
             "connectivity-minus-one without graph projection. Exact rational vertex and hyperedge "
             "weights, decimal imbalance tolerance and upper part-weight bound. Certified "
             "infeasibility when no partition qualifies; exponential search obeys work budgets. "
             "Explicit FastPartitioner refines a round-robin partition with one GPU cut-net pass "
             "on unit weights. Explicit gHyPart runs UVM bipartitioning on even unit inputs without "
             "isolates. Explicit AxonCUDA optimizes connectivity minus one on larger unit inputs "
             "using Mt-KaHyPar initialization and CUDA refinement. All GPU methods require nonempty "
             "parts satisfying the exact balance bound.",
             {{"num_parts", parameter("integer", nullptr, true)},
              {"imbalance_tolerance", real(0.03, 0)},
              {"objective", choice("cut_net", {"cut_net", "connectivity_minus_one"})},
              {"solution_quality", choice("exact", {"exact", "approximate"})}},
             {{"partition", port("vertex_partition")}}, {mt_backend, kahypar_backend}),
         nullptr, hypergraph_partitioning},
        {card("subgraph-isomorphism", "subgraph_isomorphism",
              "Find matches for a supplied graph pattern",
              "Exact native induced or non-induced injective matching, preserving direction, loops "
              "and parallel multiplicities. Declarative typed vertex and edge predicates; distinct "
              "query edges must match distinct data edges. Capped mapping collections are "
              "explicitly incomplete.",
              {{"query_graph", parameter("object", nullptr, true)},
               {"induced", parameter("boolean", false)},
               {"vertex_predicates", parameter("array", json::array{})},
               {"edge_predicates", parameter("array", json::array{})},
               {"result_limit", positive(nullptr, true)}},
              {{"matches", port("vertex_mappings")}}, {}),
         subgraph_isomorphism},
        {card("motif-counting", "graph_motif_counting", "Count supplied motifs and directed triads",
              "Exact structural embeddings with explicit occurrence identity: all mappings or "
              "unique vertex-set and image-edge classes. Preserve direction; simple projections "
              "discard loops, duplicate edges and weights. Non-induced motifs on the same vertex "
              "set can be distinct instances. Counts remain complete when lists are capped. Connected patterns are the default. "
              "The igraph and NetworkX census profiles accept all 16 induced directed triads with allow_disconnected_triads=true.",
              {{"motifs", parameter("array", nullptr, true)},
               {"allow_disconnected_triads", parameter("boolean", false)},
               {"induced", parameter("boolean", false)},
               {"occurrence_identity",
                choice("unique_vertex_set_and_mapping_class",
                       {"unique_vertex_set_and_mapping_class", "all_embeddings"})},
               {"list_instances", parameter("boolean", false)},
               {"result_limit_per_motif", positive(nullptr, true)}},
              {{"counts", port("table")}, {"instances", port("motif_instances")}}, {}),
         motif_counting},
        {card("graphlet-counting", "graphlet_counting",
              "Count connected induced graph shapes and vertex roles",
              "Native isomorphism classification against the complete connected undirected graph "
              "atlas for sizes two through seven. Static atlas IDs and exact automorphism orbits "
              "are embedded; Python is not required. Discard loops and duplicate edges, ignore "
              "weights. Counts and optional orbit participation stay complete when memberships are "
              "capped.",
              {{"graphlet_sizes", parameter("array", nullptr, true)},
               {"include_orbit_counts", parameter("boolean", false)},
               {"list_instances", parameter("boolean", false)},
               {"result_limit_per_graphlet", positive(nullptr, true)}},
              {{"counts", port("table")}, {"instances", port("graphlet_instances")}}, {orca_backend}),
         graphlet_counting},
        {card("group-steiner-tree", "group_steiner_tree",
              "Connect representatives of every required group",
              "Exact bounded vertex-subset optimization with a minimum spanning tree for each "
              "feasible induced subgraph. Covers every group and required vertex, allowing "
              "overlapping representatives. Undirected nonnegative weighted input, loops removed, "
              "cheapest original parallel edge retained. Reports exact rational cost or certified "
              "infeasibility.",
              {{"groups", parameter("array", nullptr, true)},
               {"required_vertices", parameter("array", nullptr, false, true)},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"vertices", port("vertex_set")}, {"edges", port("edge_set")}}, {}),
         group_steiner},
        {card("network-alignment", "network_alignment",
              "Align two graphs while conserving edges and supplied similarities",
              "Exact bounded global injective assignment covering every vertex of the smaller "
              "graph. Maximize topology_weight times conserved edge value plus pair priors. "
              "Direction must match. Drop loops and collapse unweighted or sum nonnegative "
              "weighted parallel edges. Weighted conservation is the minimum of paired normalized "
              "edge weights.",
              {{"other_graph", parameter("object", nullptr, true)},
               {"alignment_mode", choice("global_one_to_one", {"global_one_to_one"})},
               {"node_similarity_prior", parameter("array", nullptr, false, true)},
               {"topology_weight", real(1, 0)},
               {"weight_mode", weights},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"mapping", port("cross_graph_mapping")}}, {}),
         network_alignment},
        {card("influence-maximization", "influence_maximization",
              "Choose seeds that maximize expected diffusion",
              "Exact rational live-edge and seed-set enumeration for independent cascade or "
              "random-threshold LT. Fixed LT thresholds use progressive activation, including "
              "spontaneous activation at zero. Directed input, explicit probabilities, loops "
              "removed. Parallel IC probabilities combine by independent failure; LT weights sum "
              "with incoming mass at most one. Exponential work is bounded; no sampling claims.",
              {{"diffusion_model", parameter("string", nullptr, true)},
               {"seed_set_size", parameter("integer", nullptr, true)},
               {"vertex_thresholds", parameter("array", nullptr, false, true)}},
              {{"vertices", port("vertex_set")}, {"spread", port("scalar")}}, {}),
         influence_maximization},
        {card("null-model-significance", "null_model_significance_testing",
              "Compare a statistic with a random graph ensemble",
              "Uniform G(n,m), or uniform stub pairing conditioned on simplicity and exact degree "
              "invariants. Dense fixed-degree graphs use complement sampling. Preserve direction, "
              "discard loops and collapse duplicates. Statistics: triangles, directed triangles, "
              "k-cliques, density or a supplied-partition modularity. Report every sample, "
              "population standard deviation and declared empirical tail; no hidden pseudocount. Explicit NetworkX double_edge_swap restarts from the observed undirected graph for m successful swaps per sample, without a uniformity guarantee. The non_randomness statistic checks each spectral score against the largest k eigenvalues.",
              {{"null_model", choice("degree_preserving_configuration",
                                     {"degree_preserving_configuration", "erdos_renyi", "double_edge_swap"})},
               {"statistic_definition", parameter("object", nullptr, true)},
               {"observed_value", parameter("number", nullptr, false, true)},
               {"sample_count", parameter("integer", nullptr, true)},
               {"random_seed", seed},
               {"tail", choice("greater", {"greater", "less", "two_sided_about_null_mean"})},
               {"max_randomization_attempts", positive(100000)},
               {"return_randomized_edges", parameter("boolean", false)}},
              {{"samples", port("numeric_sample")}}, {}),
         null_significance},
        {card("persistent-homology", "persistent_homology",
              "Track connected components and holes across edge thresholds",
              "Exact persistence of a flag complex over a declared prime field. "
              "Vertices start at zero; include cofaces needed to compute deaths in requested "
              "dimensions. Undirected input; reject loops, require nonnegative weights, keep "
              "minimum parallel filtration. Optional cutoff marks unpaired intervals "
              "right-censored.",
              {{"max_homology_dimension", parameter("integer", 1)},
               {"max_filtration", parameter("number", nullptr, false, true)},
               {"field_prime", parameter("integer", 2)}},
              {{"intervals", port("persistence_intervals")}}, {}),
         persistent_homology},
        {card("seeded-local-community", "seeded_local_community_detection",
              "Find a community around required seeds",
              "Heuristic personalized-PageRank degree-normalized sweep with required seeds first. "
              "Returns the lowest defined weighted conductance among feasible prefixes. Exact "
              "cut/volume recomputation, no global-optimum claim. Undirected input; reject loops, "
              "sum nonnegative parallel weights. If all conductance denominators vanish, return "
              "the seeds. Explicit method_parameters.method=networkit_pagerank_nibble selects upstream push/sweep, with no maximum_volume and a postcondition requiring every seed.",
              {{"seeds", parameter("array", nullptr, true)},
               {"maximum_volume", parameter("number", nullptr, false, true)},
               {"method_parameters", parameter("object", json::object{})},
               {"solution_quality", choice("heuristic", {"heuristic"})}},
              {{"vertices", port("vertex_set")}}, {}),
         seeded_local_community},
        {card("force-directed-layout", "graph_layout_force_directed",
              "Compute a force-directed network drawing",
              "Native Fruchterman-Reingold iterations in two or three dimensions. Explicit 0.01 "
              "distance regularization, linear cooling from one tenth of the maximum coordinate "
              "span, no final rescaling. Recompute matching potential and uncooled force residual; "
              "no drawing optimality claim. Project direction, drop loops, collapse unweighted or "
              "sum weighted parallels.",
              {{"dimensions", parameter("integer", 2)},
               {"force_model", choice("fruchterman_reingold", {"fruchterman_reingold", "kamada_kawai", "forceatlas2"})},
               {"weight_mode", weights},
               {"iterations", parameter("integer", 50)},
               {"random_seed", parameter("integer", 0)},
               {"initial_positions", parameter("array", nullptr, false, true)},
               {"optimal_distance", parameter("number", nullptr, false, true)},
               {"force_tolerance", real(1e-6, 0)},
               {"solution_quality", choice("approximate", {"approximate", "converged"})}},
              {{"positions", port("vertex_positions")}}, {}),
         force_layout},
        {card("laplacian-eigenpairs", "graph_laplacian_eigenpairs",
              "Compute Laplacian eigenvalues and eigenvectors",
              "Native LAPACK symmetric eigensolver with independently recomputed absolute residual "
              "and orthogonality checks. Combinatorial or symmetric-normalized Laplacian, "
              "including isolates. Undirected input; reject loops and negative weights, sum "
              "parallel weights. Dense solver uses work budgets; no iteration parameter.",
              {{"num_eigenpairs", parameter("integer", nullptr, true)},
               {"laplacian", choice("combinatorial", {"combinatorial", "symmetric_normalized"})},
               {"selection", choice("smallest", {"smallest", "largest"})},
               {"tolerance", real(1e-6, 0)}},
              {{"eigenpairs", port("eigenpairs")}}, {}),
         laplacian_eigenpairs},
        {card("graph-signal-denoising", "graph_signal_denoising",
              "Smooth noisy measurements over a graph",
              "Minimize half squared signal error plus Laplacian quadratic, weighted total "
              "variation, or explicit graph-trend penalty. CPU solvers cover all regularizers. "
              "Gunrock supports scalar order-zero penalties on GPU. Tolerance bounds the "
              "objective gap with a separate L2 solution-error bound. Undirected input, no "
              "loops, nonnegative summed parallel weights.",
              {{"observed_signal", parameter("array", nullptr, true)},
               {"regularizer", choice("total_variation", {"total_variation", "trend_filtering",
                                                          "laplacian_quadratic"})},
               {"regularization_strength", parameter("number", nullptr, true)},
               {"difference_order", parameter("integer", 0)},
               {"tolerance", real(1e-6, 0)},
               {"max_iterations", positive(1000)}},
              {{"signal", port("vertex_signal")}}, {}),
         signal_denoising},
        {card("simrank", "simrank_vertex_similarity",
              "Compare vertices by the similarity of their neighbors",
              "Native float64 SimRank fixed-point iteration with a recomputed contraction error "
              "bound. Incoming or undirected-projection neighborhoods; drop loops and duplicates, "
              "ignore weights. Single-source output excludes itself. Top-k ports explicitly "
              "disclose omitted pairs.",
              {{"similarity_measure", choice("simrank", {"simrank", "panther"})},
               {"path_length", positive(5)}, {"random_seed", parameter("integer", 0)},
               {"query_mode", parameter("string", nullptr, true)},
               {"source_vertex", parameter("vertex_id", nullptr, false, true)},
               {"target_vertex", parameter("vertex_id", nullptr, false, true)},
               {"decay_factor", real(0.8, 0, 1)},
               {"direction_mode", choice("incoming", {"incoming", "undirected_projection"})},
               {"top_k", positive(nullptr, true)},
               {"solution_quality", choice("exact", {"exact", "approximate"})},
               {"convergence_tolerance", real(1e-6, 0)},
               {"max_iterations", positive(1000)}},
              {{"pairs", port("pair_scores")}}, {}),
         simrank},
        {card("widest-paths", "widest_paths", "Find the greatest bottleneck capacity from a source",
              "Exact max-min capacities with a predecessor witness, preserving direction. Every "
              "edge needs nonnegative capacity; loops discarded and largest parallel capacity "
              "wins. Zero is reachable. Source infinity and unreachable nulls have distinct flags.",
              {{"source_vertex", parameter("vertex_id", nullptr, true)}},
              {{"paths", port("widest_path_tree")}}, {}),
         widest_paths},
        {card("top-k-critical-paths", "top_k_critical_paths_dag",
              "Find the highest-cost paths through a DAG",
              "Exact rational k-best DAG paths, retaining parallel edge identities and negative "
              "weights. Omitted sources and sinks select zero-in/out-degree vertices. A zero-edge "
              "path is included when a source is also a sink. Finishing top-k does not imply the "
              "path collection is exhaustive.",
              {{"k", parameter("integer", nullptr, true)},
               {"sources", parameter("array", nullptr, false, true)},
               {"sinks", parameter("array", nullptr, false, true)}},
              {{"paths", port("path_set")}}, {}),
         critical_paths},
        {card("temporal-paths", "temporal_fastest_paths",
              "Find earliest arrivals or fastest journeys through timed events",
              "Exact rational time-expanded shortest paths. Directed event input; every edge needs "
              "a timestamp and nonnegative duration attribute. Waiting is allowed. Fastest "
              "duration excludes waiting before initial departure. Inclusive ready time and "
              "deadline preserve distinct parallel events.",
              {{"source", parameter("vertex_id", nullptr, true)},
               {"ready_time", parameter("number", nullptr, true)},
               {"deadline", parameter("number", nullptr, false, true)},
               {"objective", choice("fastest_duration", {"fastest_duration", "earliest_arrival"})},
               {"duration_attribute", parameter("string", "duration")}},
              {{"paths", port("temporal_path_table")}}, {}),
         temporal_paths},
        {card("bounded-paths-cycles", "hop_constrained_cycle_path_enumeration",
              "Enumerate bounded simple paths or cycles",
              "Exact directed simple edge paths and cycles up to max_hops. Drop loops; collapse to "
              "first parallel edge or retain identities. Optional strict chronological order "
              "applies after canonical cycle rotation. A result cap retains the shortest sequences "
              "while the total count remains exhaustive.",
              {{"task", parameter("string", nullptr, true)},
               {"source", parameter("vertex_id", nullptr, false, true)},
               {"target", parameter("vertex_id", nullptr, false, true)},
               {"anchor_edge", parameter("vertex_id", nullptr, false, true)},
               {"max_hops", parameter("integer", nullptr, true)},
               {"result_limit", positive(nullptr, true)},
               {"chronological_order_required", parameter("boolean", false)},
               {"parallel_edge_policy", choice("collapse_first", {"collapse_first", "preserve"})}},
              {{"sequences", port("edge_sequence_collection")}}, {}),
         bounded_paths_cycles},
        {card("community-detection", "community_detection", "Divide a network into communities",
              "Undirected modularity or constant Potts objective. Exact mode enumerates partitions "
              "with rational objectives; heuristic mode uses seeded positive-gain vertex moves and "
              "makes no global-optimum claim. Drop loops and collapse unweighted or sum weighted "
              "parallel edges. CPM is internal edge weight minus resolution times within-part "
              "vertex pairs. Explicit label_propagation instead calls an upstream label-propagation method and reports "
              "modularity as a diagnostic, without a modularity-optimization claim. Explicit louvain and leiden use NetworKit or cuGraph. "
              "Explicit ecg uses cuGraph in heuristic modularity mode; explicit walktrap uses the pinned igraph random-walk hierarchy. ECG reports diagnostic modularity on original weights. Explicit infomap uses the two-level map equation "
              "and returns independently checked codelength_bits. Explicit spectral uses a normalized-cut spectral relaxation and kmeans; modularity is diagnostic only, with no balance or global-optimum guarantee."
              " Explicit degree_corrected_sbm infers a degree-corrected stochastic block model using graph-tool. It reports the description length in nats and diagnostic modularity.",
              {{"quality_function", choice("modularity", {"modularity", "constant_potts_model", "balanced_cut"})},
               {"resolution", real(1, 0)},
               {"weight_mode", weights},
               {"solution_quality", choice("heuristic", {"exact", "heuristic"})},
               {"seed", parameter("integer", 0)},
               {"method", choice("objective_optimization", {"objective_optimization", "label_propagation", "louvain", "leiden", "ecg", "infomap", "asynchronous_fluid", "girvan_newman", "spectral", "walktrap", "degree_corrected_sbm"})},
               {"label_propagation_iterations", positive(1000)},
               {"num_communities", parameter("integer", nullptr, false, true)}},
              {{"partition", port("vertex_partition")}, {"groups", port("vertex_groups")}},
              {networkit_backend("networkit-label-propagation-lpa", "approximate"), lagraph_backend("approximate"), infomap_backend,
               extension_backend("libcugraph-ensemble-clustering-ecg", "approximate"),
               extension_backend("libcugraph-leiden-community-detection", "approximate"),
               extension_backend("libcugraph-louvain-modularity-optimization", "approximate")}),
         community_detection},
        {card("balanced-partitioning", "balanced_graph_partitioning",
              "Split a graph into balanced groups with few crossing edges",
              "Exact bounded partition search with nonempty parts and both lower and upper balance "
              "limits. Undirected input, nonnegative edge weights, loop removal and duplicate "
              "collapse or weighted sum. Normalized cut sums each part boundary divided by its "
              "declared balance size. Decimal-rational imbalance tolerance; exact objective and "
              "infeasibility certificates.",
              {{"num_parts", parameter("integer", nullptr, true)},
               {"balance_mode", choice("vertex_count", {"vertex_count", "vertex_weight"})},
               {"vertex_weights", parameter("array", nullptr, false, true)},
               {"imbalance_tolerance", real(0.03, 0)},
               {"edge_weight_mode", weights},
               {"objective", choice("edge_cut", {"edge_cut", "normalized_cut"})},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"partition", port("vertex_partition")}, {"groups", port("vertex_groups")}}, {metis_backend, kahip_backend, kaminpar_backend}),
         balanced_partitioning},
        {card("signed-balance", "signed_network_structural_balance",
              "Check balance or minimize frustrated connections",
              "Exact signed parity balance test and bounded rational frustration minimization. "
              "Every edge type is positive or negative. Undirected input; drop loops, reject "
              "contradictory parallel signs and collapse unweighted or sum weighted parallels. "
              "Zero-cost violations still make the network structurally unbalanced.",
              {{"task", parameter("string", nullptr, true)},
               {"weight_mode", weights},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"partition", port("vertex_partition")}}, {}),
         signed_balance},
        {card("densest-subgraph", "densest_subgraph",
              "Find the region with the most edges or cliques per vertex",
              "Exact induced k-clique count divided by vertex count. Weighted density is defined "
              "for clique_order=2, summing parallel weights. Undirected input; loops discarded. "
              "Native rational maximum-weight closure for minimum_vertices=1; bounded exhaustive "
              "cardinality search otherwise.",
              {{"clique_order", positive(2)},
               {"minimum_vertices", positive(1)},
               {"weight_mode", weights},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"vertices", port("vertex_set")}}, {}),
         densest_subgraph},
        {card("densest-k-subgraph", "densest_k_subgraph",
              "Find exactly k vertices with the greatest internal edge value",
              "Exact bounded cardinality search. Sum parallel nonnegative weights, discard loops, "
              "require undirected input. An approximate request receives the stronger exact result "
              "when search completes.",
              {{"k", parameter("integer", nullptr, true)},
               {"weight_mode", weights},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"vertices", port("vertex_set")}}, {}),
         densest_k_subgraph},
        {card("k-plex", "maximal_k_plex_counting", "Count maximal k-plex vertex sets",
              "Count inclusion-maximal sets S with internal degree at least |S|-k at every vertex. "
              "Undirected simple projection, loops dropped, parallel edges collapsed and weights ignored. "
              "Count only; 2<=k<=8 and minimum_size>=2*k-1. Upstream GPU search includes exact CPU fallback. "
              "A maximal-set antichain bound must fit the upstream 64-bit counter.",
              {{"k", parameter("integer", nullptr, true)}, {"minimum_size", parameter("integer", nullptr, true)}},
              {{"count",port("scalar")}}, {fork_backend("cuplex")}, false), kplex_count},
        {card("quasi-cliques", "quasi_clique_mining",
              "Find groups meeting a minimum internal-degree fraction",
              "Exact gamma quasi-cliques on an undirected simple projection. Thresholds use "
              "decimal-rational gamma; maximality is relative to all qualifying sets within the "
              "size bounds. Search is bounded by work and output budgets.",
              {{"gamma", parameter("number", nullptr, true)},
               {"minimum_size", parameter("integer", nullptr, true)},
               {"maximum_size", positive(nullptr, true)},
               {"maximal_only", parameter("boolean", true)}},
              {{"groups", port("vertex_groups")}}, {fork_backend("fastqc")}),
         quasi_cliques},
        {card("maximal-bicliques", "maximal_biclique_enumeration",
              "Find completely connected groups across two sides",
              "Exact inclusion-maximal bicliques with nonempty sides. Supply both disjoint partitions "
              "covering every vertex, or omit both to use every vertex's attributes.side=left|right. "
              "Undirected input; loops discarded and duplicate edges "
              "collapsed. Capped memberships are marked incomplete.",
              {{"left_partition", parameter("array", nullptr)},
               {"right_partition", parameter("array", nullptr)},
               {"minimum_left_size", positive(1)},
               {"minimum_right_size", positive(1)},
               {"result_limit", positive(nullptr, true)}},
              {{"bicliques", port("bipartite_groups")}}, {}),
         maximal_bicliques},
        {card("butterfly-counting", "butterfly_counting_bipartite",
              "Count four-way connections between two sides",
              "Exact 2-by-2 biclique counts, participation and alpha/beta cores. Every vertex "
              "requires attributes.side=left|right. Reject directed input, loops and same-side "
              "edges; collapse duplicates. Core thresholds explicitly use degree or butterfly "
              "participation.",
              {{"mode", choice("count", {"count", "per_vertex", "per_edge", "alpha_beta_core"})},
               {"alpha", positive(nullptr, true)},
               {"beta", positive(nullptr, true)},
               {"core_measure",
                choice("butterfly_participation", {"butterfly_participation", "degree"})},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"count", port("scalar")},
               {"scores", port("vertex_scores")},
               {"edges", port("edge_scores")},
               {"cores", port("vertex_groups")}},
              {}),
         butterflies},
        {card("transitive-closure", "transitive_closure_reachability",
              "Find which places can reach each other",
              "Exact reflexive reachability: every vertex reaches itself by a zero-length path. "
              "Preserve graph direction, ignore weights, loops and duplicates. Count-only closure "
              "has a complete scalar and incomplete pair-list port.",
              {{"query_mode", choice("full_transitive_closure",
                                     {"single_pair", "batch_pairs", "full_transitive_closure"})},
               {"query_pairs", parameter("array", nullptr, false, true)},
               {"enumerate_closure_edges", parameter("boolean", true)}},
              {{"pairs", port("table")}, {"count", port("scalar")}}, {}),
         transitive_closure},
        {card("overlapping-communities", "overlapping_community_detection",
              "Find overlapping tightly connected groups",
              "Find overlapping groups by exact k-clique percolation or explicit SNAP BigCLAM affiliation learning. Use an undirected simple projection, discarding loops, duplicates and weights. Unassigned vertices are outside all extracted groups before display filtering.",
              {{"method", choice("clique_percolation", {"clique_percolation", "bigclam"})},
               {"k", parameter("integer", nullptr, false, true)},
               {"community_count", positive(nullptr, true)},
               {"minimum_community_size", positive(1)},
               {"include_unassigned_vertices", parameter("boolean", true)}},
              {{"groups", port("vertex_groups")}}, {}),
         overlapping_communities},
        {card("breadth-first-search", "breadth_first_search",
              "Connections within a number of steps",
              "Minimum hop distances with explicit independent or nearest-source searches. "
              "Preserve direction; discard loops and collapse duplicate arcs; weights are ignored. "
              "IDs are signed int64 or strings.",
              {{"sources", parameter("array", nullptr, true)},
               {"source_mode", source_mode},
               {"depth_limit", depth},
               {"return_predecessors", parameter("boolean", true)}},
              {{"vertices", port("vertex_set")}, {"distances", port("table")}}, gpu),
         bfs},
        {card("triangle-counting", "triangle_counting_listing", "Count or list triangles",
              "Count three-vertex cliques of an undirected graph. Discard loops and collapse "
              "duplicate edges; weights are ignored. GPU enumeration uses native CPU "
              "materialization with count verification. The cuGraph vertex-count profile also "
              "returns per-vertex triangle counts in its complete scores port. The explicit per-edge "
              "profile returns original edge support and derives the global count from its sum; listing is unsupported.",
              {{"mode", mode}, {"result_limit", limit}},
              {{"count", port("scalar")}, {"groups", port("vertex_groups")},
               {"scores", port("vertex_scores")}, {"edge_scores", port("edge_scores")}},
              {extension_backend("libcugraph-vertex-triangle-counting", "exact"),
               json::object{{"id", "tot"},
                            {"device", "gpu"},
                            {"compiled", original_triangles_compiled("tot")}},
               json::object{{"id", "wetric"},
                            {"device", "gpu"},
                            {"compiled", original_triangles_compiled("wetric")}}}),
         triangles},
        {card("single-source-shortest-paths", "single_source_shortest_paths",
              "Shortest weighted paths from one vertex",
              "Nonnegative lengths by default; explicit weight_policy=allow_negative enables "
              "Bellman-Ford and rejects source-reachable negative cycles. Preserve direction, "
              "drop loops and keep minimum parallel length. CPU returns exact rational costs "
              "over admitted binary64 weights; GPU returns float64 costs. Cutoff is inclusive "
              "and filters final distances after solving.",
              {{"source", parameter("vertex_id", nullptr, true)},
               {"cutoff", parameter("number", nullptr, false, true)},
               {"weight_policy", choice("nonnegative", {"nonnegative", "allow_negative"})},
               {"return_predecessors", parameter("boolean", true)}},
              {{"distances", port("vertex_scores")}}, shortest_path_backends),
         shortest_paths},
        {card("many-source-shortest-paths", "many_source_shortest_paths",
              "Shortest paths between selected vertex sets",
              "Selected origins and destinations, or all vertices for null. Nonnegative lengths, "
              "minimum parallel length and preserved direction; CPU exact costs and GPU float64 "
              "costs. Explicit weight_policy=allow_negative is supported by the Python Johnson backend; "
              "negative cycles are rejected.",
              {{"origins", parameter("array", nullptr, false, true)},
               {"destinations", parameter("array", nullptr, false, true)},
               {"weight_mode", choice("edge_weight", {"edge_weight", "unweighted"})},
               {"weight_policy", choice("nonnegative", {"nonnegative", "allow_negative"})}},
              {{"distances", port("table")}}, gpu),
         many_shortest_paths},
        {card("spanning-tree-forest", "spanning_tree_forest", "Minimum or maximum spanning forest",
              "Undirected weighted forests with isolates retained. Negative lengths are allowed. "
              "Keep minimum or maximum parallel weights according to the objective; discard loops. "
              "Explicit random_uniform or random_product samples a connected spanning tree through "
              "NetworkX; seed controls replay and no optimization is claimed.",
              {{"objective", choice("minimum", {"minimum", "maximum", "random_uniform", "random_product"})},
               {"require_connected", parameter("boolean", false)}, {"seed", parameter("integer", 0)}},
              {{"vertices", port("vertex_set")}, {"edges", port("edge_set")}}, gpu),
         spanning_forest},
        {card("connected-components", "connected_components", "Connected vertex groups",
              "Weak or strong connectivity. Weak mode uses an undirected projection; strong mode "
              "preserves direction. Loops, duplicate edges and weights do not affect membership.",
              {{"connectivity_mode",
                choice("weakly_connected", {"weakly_connected", "strongly_connected"})}},
              {{"groups", port("vertex_groups")}}, gpu),
         components},
        {card("topological-sort", "topological_sort", "Order a directed acyclic graph",
              "Return a deterministic topological order. Reject directed cycles, including "
              "self-loops. Duplicate arcs collapse; weights are ignored.",
              {}, {{"vertices", port("vertex_set")}}, {}),
         topological},
        {card("pagerank", "centrality_influential_node_mining", "PageRank influence scores",
              "Directed random-walk scores with uniform restart and dangling distribution. Drop "
              "loops, sum parallel weights and independently verify the fixed-point residual.",
              {{"ranking_model", choice("pagerank", {"pagerank", "birank"})},
               {"alpha", real(0.85, 0, 1)},
               {"tolerance", real(1e-9, 0)},
               {"max_iterations", positive(1000)},
               {"weight_mode", weights}},
              {{"scores", port("vertex_scores")}}, gpu),
         pagerank},
        {card("degree-centrality", "centrality_influential_node_mining",
              "Rank vertices by their number of connections",
              "Exact degree scores with outgoing, incoming, both or undirected-projection "
              "semantics. Drop loops, collapse duplicate edges and ignore weights. Optional "
              "normalization divides by n-1; isolates score zero.",
              {{"normalized", parameter("boolean", true)},
               {"normalization", choice("standard", {"standard", "bipartite"})},
               {"direction_mode",
                choice("outgoing", {"outgoing", "incoming", "both", "undirected_projection"})}},
              {{"scores", port("vertex_scores")}}, spectral_gpu),
         degree_centrality},
        {card("betweenness-centrality", "centrality_influential_node_mining",
              "Rank vertices that connect shortest paths",
              "By default, all-source betweenness excluding endpoints. Preserve direction, drop loops and keep "
              "minimum parallel length. CPU supports exact rational scores and strictly positive "
              "weighted paths; GPU profiles use unweighted paths with declared floating-point "
              "arithmetic. Explicit sample_size selects a source-sampling estimate with disclosed source IDs and no confidence guarantee. Explicit bipartite normalization uses unweighted NetworkX paths with at least two vertices per declared side. Explicit sampling_method=kadabra uses checked adaptive pair sampling with the networkit-kadabra backend.",
              {{"normalized", parameter("boolean", true)}, {"weight_mode", weights},
               {"normalization", choice("standard", {"standard", "bipartite"})},
               {"sampling_method", choice("standard", {"standard", "kadabra"})},
               {"sample_size", positive(nullptr, true)}, {"random_seed", parameter("integer", 42)},
               {"sources", parameter("array", nullptr, false, true)},
               {"targets", parameter("array", nullptr, false, true)}},
              {{"scores", port("vertex_scores")}}, betweenness_backends),
         betweenness},
        {card("eigenvector-centrality", "centrality_influential_node_mining",
              "Rank vertices by eigenvector centrality",
              "Nonnegative principal eigenvector scores from incoming or outgoing connections, or an undirected projection. Drop loops and zero-weight arcs; sum parallel strengths (unit strengths when unweighted). Return L2-normalized float64 scores with restored typed IDs and a checked eigenvector residual. The all-ones initialization defines the choice when the dominant eigenspace is not unique; nonconvergence fails.",
              {{"direction_mode", choice("incoming", {"incoming", "outgoing", "undirected_projection"})},
               {"weight_mode", weights}, {"tolerance", real(1e-9, 0)}, {"max_iterations", positive(1000, true)}},
              {{"scores", port("vertex_scores")}}, spectral_networkit, false), eigenvector_centrality},
        {card("katz-centrality", "centrality_influential_node_mining",
              "Rank vertices by attenuated walk influence",
              "Default Katz scores solve z=alpha A-transpose z+beta with positive uniform beta. Explicit neighbor_offset adds alpha A-transpose 1 to that baseline. Alpha must remain below the inverse spectral radius. Incoming, outgoing or undirected projection; drop loops and zero-weight arcs and sum parallel strengths. Return L2-normalized float64 scores with restored typed IDs and a checked residual; nonconvergence fails.",
              {{"alpha", real(.1, 0, 1)}, {"beta", real(1, 0)},
               {"direction_mode", choice("incoming", {"incoming", "outgoing", "undirected_projection"})},
               {"weight_mode", weights}, {"tolerance", real(1e-9, 0)}, {"max_iterations", positive(1000, true)},
               {"baseline_mode", choice("uniform", {"uniform", "neighbor_offset"})}},
              {{"scores", port("vertex_scores")}}, spectral_networkit, false), katz_centrality},
        {card("closeness-centrality", "centrality_influential_node_mining",
              "Rank vertices by closeness",
              "Compute full closeness by default using incoming, outgoing or undirected-projection distances. Drop loops and keep minimum positive parallel lengths. Wasserman-Faust normalization handles unreachable vertices and gives isolates zero. Standard normalization requires connected input. For top_k, NetworKit TopCloseness requires a connected unweighted undirected graph or projection. Explicit ranked Boost and NetworkX backends also support directed and weighted distances by scoring every vertex. Return exactly k IDs with ties ordered by typed vertex ID. Explicit bipartite normalization uses unweighted NetworkX path lengths, declared sides and reachability correction.",
              {{"direction_mode", choice("incoming", {"incoming", "outgoing", "undirected_projection"})},
               {"weight_mode", weights}, {"normalization", choice("wasserman_faust", {"wasserman_faust", "standard", "bipartite"})},
               {"top_k", positive(nullptr, true)}},
              {{"scores", port("vertex_scores")}}, closeness_backends, false), closeness_centrality},
        {card("harmonic-centrality", "centrality_influential_node_mining",
              "Rank vertices by harmonic centrality",
              "Sum reciprocal positive shortest-path distances along incoming/outgoing arcs or an undirected projection. Drop loops and retain minimum parallel length; unreachable vertices contribute zero. Optional normalization divides by n-1. Preserve typed IDs and isolates.",
              {{"direction_mode", choice("incoming", {"incoming", "outgoing", "undirected_projection"})},
               {"weight_mode", weights}, {"normalized", parameter("boolean", false)}},
              {{"scores", port("vertex_scores")}}, networkit_exact, false), harmonic_centrality},
        {card("eccentricity-diameter-radius", "eccentricity_diameter_radius",
              "Measure graph distances and their extremes",
              "Exact finite hop eccentricities, diameter, radius, centers and periphery. Choose outgoing/incoming traversal or undirected projection; drop loops, collapse duplicates and ignore weights. Unreachable vertices are omitted from each maximum, isolates score zero, and empty extrema are null. Preserve typed IDs.",
              {{"direction_mode", choice("outgoing", {"incoming", "outgoing", "undirected_projection"})},
               {"weight_mode", choice("unweighted", {"unweighted"})}},
              {{"eccentricities", port("vertex_scores")}, {"diameter", port("scalar")},
               {"radius", port("scalar")}, {"centers", port("vertex_set")}, {"periphery", port("vertex_set")}},
              networkit_exact, false), eccentricity_diameter_radius},
        {card("local-clustering-coefficient", "local_clustering_coefficient",
              "Measure neighbor clustering and transitivity",
              "Exact unweighted triangle, square clustering, or generalized-degree counts on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Degree below two scores zero; average over all vertices, including zeros. Return global transitivity, using zero for an empty denominator, with typed IDs.",
              {{"mode", choice("triangle", {"triangle", "square", "generalized_degree"})},
               {"direction_mode", choice("undirected_projection", {"undirected_projection"})},
               {"weight_mode", choice("unweighted", {"unweighted"})}},
              {{"scores", port("vertex_scores")}, {"transitivity", port("scalar")},
               {"average_clustering", port("scalar")}, {"generalized_degree", port("table")}}, clustering_backends, false), local_clustering_coefficient},
        {card("hits", "hits_hubs_authorities", "Rank hubs and authorities",
              "Two mutually reinforcing HITS score vectors on unweighted topology. Preserve directed arcs and use both arcs for undirected edges; drop loops, collapse parallel edges and ignore weights. Return L1-normalized hub and authority vectors with restored typed IDs and a checked residual. Empty input returns empty vectors; a nonempty edgeless graph is unsupported.",
              {{"tolerance", real(1e-9, 0)}, {"max_iterations", positive(1000)}},
              {{"hubs", port("vertex_scores")}, {"authorities", port("vertex_scores")}}, spectral_gpu, false), hits},
        {card("personalized-pagerank", "personalized_pagerank_rwr",
              "Restart walks around seed vertices",
              "Seeded PageRank with explicit direction, weight and dangling policies. Full score "
              "port stays complete when the displayed ranking is filtered or capped.",
              {{"seed_vertices", parameter("array", nullptr, true)},
               {"restart_probability", real(0.15, 0, 1)},
               {"direction_mode",
                choice("outgoing", {"outgoing", "incoming", "undirected_projection"})},
               {"weight_mode", weights},
               {"dangling_policy",
                choice("redistribute_to_seeds",
                       {"redistribute_to_seeds", "redistribute_uniformly", "self_loop"})},
               {"convergence_tolerance", real(1e-9, 0)},
               {"max_iterations", positive(1000)},
               {"exclude_seeds_from_output", parameter("boolean", false)},
               {"top_k", positive(nullptr, true)}},
              {{"scores", port("vertex_scores")}}, gpu),
         personalized_pagerank},
        {card("link-prediction", "link_prediction",
              "Score potential links from local neighborhoods or global walks",
              "Undirected topology with loops, duplicate arcs and weights ignored. Use local CPU scores, cuGraph neighborhood similarity or explicit NetworKit truncated Katz and rooted PageRank. Candidate limits apply before top_k. Capped output is incomplete.",
              {{"scoring_measure",
                choice("jaccard",
                       {"jaccard", "common_neighbors", "adamic_adar", "resource_allocation",
                        "preferential_attachment", "sorensen", "overlap", "cosine", "community_common_neighbors", "community_resource_allocation", "within_inter_cluster",
                        "katz_index", "rooted_pagerank"})},
               {"method_parameters", parameter("object", json::object{})},
               {"candidate_pairs", parameter("array", nullptr, false, true)},
               {"exclude_existing_edges", parameter("boolean", true)},
               {"top_k", positive(nullptr, true)}},
              {{"pairs", port("table")}}, link_backends),
         link_prediction},
        {card("maximal-independent-set", "maximal_independent_set",
              "Find a non-conflicting group that cannot be extended",
              "Find a maximal independent set and verify independence and maximality. Use undirected simple projection, drop loops, collapse duplicates, ignore weights and preserve isolates. The default is greedy. Explicit ligra-luby uses randomized priorities. No maximum-size claim.",
              {{"random_seed", seed}}, {{"vertices", port("vertex_set")}}, cpp_gpu),
         maximal_independent},
        {card("vertex-coloring", "vertex_coloring", "Assign different colors to nearby vertices",
              "Proper greedy distance-1 or distance-2 coloring; no minimum-color claim. Undirected "
              "simple projection with isolates preserved. GPU colors the native C++ constructed "
              "distance conflict graph.",
              {{"distance", parameter("integer", 1)}, {"random_seed", seed}},
              {{"colors", port("table")}}, cpp_gpu),
         vertex_coloring},
        {card("random-walks", "random_walk_generation", "Generate walks from chosen vertices",
              "Uniform, weighted or node2vec walks with length measured in transitions. Preserve "
              "direction and loops. Uniform walks collapse parallel neighbors; weighted walks sum "
              "parallel weights. CPU probabilities use exact rational arithmetic. Repeated starts "
              "produce separate walks.",
              {{"start_vertices", parameter("array", nullptr, true)},
               {"length", parameter("integer", nullptr, true)},
               {"walk_model", choice("uniform", {"uniform", "weighted", "node2vec"})},
               {"p", real(1, 0)},
               {"q", real(1, 0)},
               {"random_seed", seed}},
              {{"walks", port("walk_sample")}}, gpu),
         random_walks},
        {card("neighborhood-sampling", "neighborhood_sampling",
              "Sample connections around starting vertices",
              "Outgoing edge-instance sampling with hop and seed-batch provenance. Support uniform "
              "or exact weighted draws, replacement, typed fanouts and inclusive time cutoff. "
              "Fanout -1 includes every eligible edge, including zero-weight edges; loops and "
              "parallel identities are retained.",
              {{"seeds", parameter("array", nullptr, true)},
               {"fanouts", parameter("array", nullptr, true)},
               {"replacement", parameter("boolean", false)},
               {"sampling_model", choice("uniform", {"uniform", "weighted"})},
               {"edge_type_fanouts", parameter("object", nullptr, false, true)},
               {"time_cutoff", parameter("number", nullptr, false, true)},
               {"random_seed", seed}},
              {{"edges", port("edge_sample")}, {"vertices", port("vertex_set")}}, {}),
         neighborhood_sampling},
        {card("induced-subgraph", "induced_subgraph_ego_extraction",
              "Extract a graph around selected vertices",
              "Exact induced or ego subgraph, preserving typed IDs, edge instances and properties. "
              "Ego radius includes all vertices within that distance. Direction affects discovery "
              "only; output retains original edge direction. GPU ego discovery uses libcugraph BFS "
              "with native materialization.",
              {{"mode", parameter("string", nullptr, true)},
               {"vertices_or_seeds", parameter("array", nullptr, true)},
               {"radius", parameter("integer", 1)},
               {"direction_mode",
                choice("outgoing", {"outgoing", "incoming", "undirected_projection"})}},
              {{"graph", port("graph")}, {"vertices", port("vertex_set")}}, gpu),
         induced_subgraph},
        {card("max-flow-min-cut", "max_flow_min_cut",
              "Find capacity and bottlenecks between two places",
              "Exact rational flow and cut certificate. Sum parallel capacities, discard loops and "
              "treat undirected edges as two directed arcs. Optional vertex capacities use typed "
              "{vertex,capacity} records and include explicitly limited terminals. Mixed cuts "
              "return original edge IDs plus cut vertices.",
              {{"source", parameter("vertex_id", nullptr, true)},
               {"sink", parameter("vertex_id", nullptr, true)},
               {"capacity_mode", choice("edge_weight", {"edge_weight", "unit_capacity"})},
               {"return_cut_side", parameter("boolean", true)},
               {"vertex_capacities", parameter("array", nullptr, false, true)},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"value", port("scalar")}, {"vertices", port("vertex_set")}},
              original_optimization_backends("max-flow-min-cut")),
         max_flow},
        {card("weighted-matching", "general_graph_weighted_matching",
              "Find the highest-value non-conflicting pairs",
              "Maximum-weight matching objective on an undirected graph, with no cardinality "
              "constraint. Exact mode requires an optimum; explicit approximate mode permits a "
              "feasible heuristic witness without an optimality claim. Require nonnegative weights; "
              "discard loops and keep the largest "
              "parallel weight. Preserve selected original edge IDs and return exact rational "
              "totals over admitted binary64 weights. Zero-weight edges may be omitted.",
              {{"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"edges", port("edge_set")}}, {}),
         weighted_matching},
        {card("bipartite-matching", "bipartite_matching_assignment",
              "Match items on two sides by count, value or cost",
              "Exact cardinality, weight or cost matching with attributes.side=left|right on every "
              "vertex. Reject same-side edges and loops; keep the best parallel edge. Weighted "
              "objectives require explicit weights. Without required smaller-side coverage, empty "
              "matching may be optimal. Infeasible coverage has no witness port.",
              {{"objective", parameter("string", nullptr, true)},
               {"weight_mode", weights},
               {"perfect_matching_required", parameter("boolean", false)},
               {"solution_quality", choice("exact", {"exact", "approximate"})}},
              {{"edges", port("edge_set")}}, original_optimization_backends("bipartite-matching")),
         bipartite_matching},
        {card("maximal-cliques", "maximal_clique_enumeration",
              "Find complete groups that cannot be extended",
              "Exact maximal cliques in an undirected simple projection. Drop loops and duplicate edges and ignore weights. The optional hybrid G-ThinkerCG backend returns checked memberships. Count-based GPU backends use bounded native materialization. Capped collections indicate completeness.",
              {{"minimum_clique_size", positive(1)}, {"result_limit", positive(nullptr, true)}},
              {{"groups", port("vertex_groups")}}, original_mining_backends("maximal-cliques")),
         maximal_cliques},
        {card("maximum-clique", "maximum_clique", "Find the largest fully connected group",
              "Exact maximum clique, optionally all tied optima. Undirected simple projection; "
              "loops, duplicate edges and weights ignored. Original GPU witnesses are checked by "
              "native coloring or exact search; ties use native materialization. Explicit vertex_weight "
              "uses supplied integer vertex_weights with the Python NetworkX optimizer; return_all_ties "
              "must be false and edge weights remain ignored.",
              {{"return_all_ties", parameter("boolean", false)},
               {"objective", choice("cardinality", {"cardinality", "vertex_weight"})},
               {"vertex_weights", parameter("array", nullptr, false, true)}},
              {{"groups", port("vertex_groups")}, {"vertices", port("vertex_set")}},
              original_mining_backends("maximum-clique")),
         maximum_clique},
        {card("k-cliques", "k_clique_counting_enumeration",
              "Count or list complete groups of a chosen size",
              "Exact count for k>=2 with no upper k bound on CPU. Undirected simple projection; "
              "loops, duplicate edges and weights ignored. GPU counts require supported k and a "
              "uint64 count bound. Counts remain complete when memberships are capped.",
              {{"k", parameter("integer", nullptr, true)},
               {"mode", mode},
               {"result_limit", positive(nullptr, true)}},
              {{"groups", port("vertex_groups")}, {"count", port("scalar")}},
              original_mining_backends("k-cliques")),
         k_cliques},
        {card("biconnected-components", "biconnected_components",
              "Find fragile connections and cut vertices",
              "Exact vertex-biconnected edge blocks, bridges and articulation vertices. Undirected "
              "input; loops discarded and parallel edges collapsed. Every normalized edge keeps "
              "its first original ID and all source edge IDs.",
              {},
              {{"groups", port("vertex_groups")},
               {"vertices", port("vertex_set")},
               {"edges", port("edge_set")}},
              {}),
         biconnected},
        {card("k-truss", "k_truss_decomposition", "Find connections supported by triangles",
              "Complete edge truss numbers using the k-2 support convention, plus optional k-truss "
              "selection. Undirected simple projection, weights ignored. First original edge IDs "
              "represent collapsed edges; source IDs are retained.",
              {{"requested_k", parameter("integer", nullptr, false, true)}},
              {{"edges", port("edge_set")}}, gpu),
         truss},
        {card("k-core", "k_core_decomposition", "Find the well-connected core",
              "Exact core numbers and optional selected vertices. Undirected simple projection; "
              "loops, duplicate edges and weights ignored. Isolates have core number zero. Explicit "
              "onion mode returns peeling layers; corona mode selects degree-k vertices in the k-core. "
              "The Python NetworkX profile supplies these distinct modes.",
              {{"requested_k", parameter("integer", nullptr, false, true)},
               {"mode", choice("core", {"core", "onion", "corona"})}},
              {{"scores", port("vertex_scores")}, {"vertices", port("vertex_set")}}, core_backends),
         core_numbers},
        {card("maximum-independent-set", "maximum_independent_set",
              "Find the largest non-conflicting group",
              "Maximum independent set with exact default or explicit heuristic mode. Undirected "
              "simple projection; loops, duplicate edges and weights ignored. Exact complement "
              "search is bounded; heuristic output never certifies optimality.",
              {{"mode", choice("exact", {"exact", "heuristic"})},
               {"time_limit_seconds", real(60.0, 0.000001)}, {"seed", parameter("integer", 0)}},
              {{"vertices", port("vertex_set")}}, independent_backends),
         maximum_independent_set},
        {card("minimum-vertex-cover", "minimum_vertex_cover",
              "Cover every connection with as few vertices as possible",
              "Exact minimum vertex cover or decision against k by default. NetworkX provides an "
              "explicit local-ratio 2-approximation. Dynamic-MIS provides an explicit learned "
              "heuristic with a checked cover and no optimality guarantee. Undirected input with "
              "parallel edges collapsed and weights ignored. Dynamic-MIS rejects self-loops. "
              "Native complement construction and search are bounded.",
              {{"mode", choice("exact", {"exact", "decision", "approximate", "heuristic"})},
               {"k", parameter("integer", nullptr, false, true)}},
              {{"vertices", port("vertex_set")}}, original_mining_backends("maximum-clique")),
         minimum_vertex_cover}};
    result.push_back({card("graph-isomorphism-canonical-labeling","graph_isomorphism_canonical_labeling",
        "Compare graphs and compute canonical labels",
        "Exact tree or rooted-tree comparison and explicit general isomorphism or canonical_labeling through pinned nauty, Traces (undirected only) or igraph BLISS. "
        "Default tree mode requires nonempty undirected trees. Drop loops, collapse parallel edges, ignore weights and edge labels; "
        "optionally preserve vertex type labels. Canonical IDs use a backend/version namespace; mappings retain typed IDs.",
        {{"mode",choice("tree",{"tree","rooted_tree","canonical_labeling","isomorphism"})},
         {"other_graph",parameter("object",nullptr,false,true)},
         {"root",parameter("vertex_id",nullptr,false,true)}, {"other_root",parameter("vertex_id",nullptr,false,true)},
         {"label_semantics",choice("unlabeled",{"unlabeled","vertex_type"})}},
        {{"isomorphic",port("scalar")},{"mapping",port("cross_graph_mapping")},
         {"canonical_graph",port("graph")},{"canonical_mapping",port("cross_graph_mapping")}}, {nauty_backend,igraph_backend("igraph"),traces_backend},false),nauty_similarity});
    result.push_back({card("current-flow-centrality","current_flow_centrality","Current-flow centrality","Exact numerical current-flow betweenness or closeness on a connected simple undirected graph with positive conductances. Drop loops and sum parallel conductances; restore typed vertex IDs. Reject disconnected inputs.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "betweenness", "choices": ["betweenness", "closeness"], "nullable": false}, "normalized": {"kind": "boolean", "required": false, "description": "", "default": true, "nullable": false}, "weight_mode": {"kind": "string", "required": false, "description": "", "default": "unweighted", "choices": ["unweighted", "edge_weight"], "nullable": false}})json").as_object(),json::parse(R"json({"scores": {"type": "vertex_scores", "availability": "runtime_checked"}})json").as_object(),json::array{networkit_backend("networkit","exact")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return networkit_remaining("current-flow-centrality",g,a,b,w);}});
    result.push_back({card("resistance-distance","resistance_distance","Resistance distance and Kemeny constant","Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance is defined by the Laplacian pseudoinverse. Compute Kemeny from the transition spectrum or explicitly select networkit-kemeny for checked stationary weighting of pairwise commute times. Restore typed endpoint IDs.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "resistance", "choices": ["resistance", "kemeny"], "nullable": false}, "pairs": {"kind": "array", "required": false, "description": "", "default": null, "nullable": true}})json").as_object(),json::parse(R"json({"pairs": {"type": "table", "availability": "runtime_checked"}, "value": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{networkit_backend("networkit","exact")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return networkit_remaining("resistance-distance",g,a,b,w);}});
    result.push_back({card("dynamic-graph-updates","dynamic_graph_updates","Incrementally update connectivity or centrality","Apply an ordered batch of edge insertions/deletions to a simple graph and return the initial state plus every incremental state. Preserve all typed IDs. Connectivity uses original dynamic weak/undirected components; undirected unweighted betweenness supports insertions only and returns unnormalized unordered-pair scores. Drop initial loops and collapse parallel edges; reject ineffective updates and update loops. No dynamic PageRank implementation is claimed.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "nullable": false, "default": "connected_components", "choices": ["connected_components", "weakly_connected_components", "betweenness"]}, "updates": {"kind": "array", "required": true, "nullable": false}})json").as_object(),json::parse(R"json({"states": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{networkit_backend("networkit","exact")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return networkit_remaining("dynamic-graph-updates",g,a,b,w);}});
    result.push_back({card("effective-diameter","effective_diameter","Estimate an effective hop radius","Estimate the mean per-vertex hop radius that reaches a requested fraction of vertices on a connected undirected graph. NetworKit uses stochastic ANF sketches without an accuracy certificate. Drop loops, collapse parallel edges and ignore weights.",
      json::parse(R"json({"ratio": {"kind": "number", "required": false, "nullable": false, "default": 0.9, "minimum": 0, "maximum": 1}, "sketches": {"kind": "integer", "required": false, "nullable": false, "default": 64, "minimum": 1, "maximum": 256}, "extra_bits": {"kind": "integer", "required": false, "nullable": false, "default": 7, "minimum": 1, "maximum": 16}, "seed": {"kind": "integer", "required": false, "nullable": false, "default": 0, "minimum": 0}, "method": {"kind": "string", "required": false, "nullable": false, "default": "anf", "choices": ["anf"]}})json").as_object(),json::parse(R"json({"value": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{networkit_backend("networkit","approximate")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return networkit_remaining("effective-diameter",g,a,b,w);}});
    result.push_back({card("graph-generators","graph_generators","Random graph generators","Seeded graph generation ignores input topology and creates integer IDs 0..n-1. The default erdos_renyi uses independent probability trials. Explicit erdos_renyi_gnm requests exactly gnm_edges distinct nonloop edges, directed or undirected. Use 2..4096 vertices and 0..8192 edges within the simple graph capacity. NetworkX calls gnm_random_graph. GAPBS retains the first distinct nonloop pairs from its bounded uniform stream on power-of-two orders with seed 27491095. Barabasi-Albert and LFR retain their controls. R-MAT draws n*rmat_edge_factor edges on power-of-two orders using four quadrant probabilities. Simple removes loops and duplicates, preserve retains every R-MAT draw. No cross-backend graph identity guarantee.",
      json::parse(R"json({"model": {"kind": "string", "required": false, "description": "", "default": "erdos_renyi", "choices": ["erdos_renyi", "barabasi_albert", "lfr", "rmat", "erdos_renyi_gnm"], "nullable": false}, "n": {"kind": "integer", "required": true, "description": "", "minimum": 0, "nullable": false}, "probability": {"kind": "number", "required": false, "description": "", "minimum": 0, "maximum": 1, "default": 0.1, "nullable": false}, "attachment_edges": {"kind": "integer", "required": false, "description": "", "minimum": 1, "default": 1, "nullable": false}, "directed": {"kind": "boolean", "required": false, "description": "", "default": false, "nullable": false}, "seed": {"kind": "integer", "required": false, "description": "", "minimum": 0, "default": 0, "nullable": false}, "tau1": {"kind": "number", "required": false, "description": "", "minimum": 1, "default": 3.0, "nullable": false}, "tau2": {"kind": "number", "required": false, "description": "", "minimum": 1, "default": 1.5, "nullable": false}, "mixing": {"kind": "number", "required": false, "description": "", "minimum": 0, "maximum": 1, "default": 0.1, "nullable": false}, "average_degree": {"kind": "number", "required": false, "description": "", "minimum": 1, "default": 5.0, "nullable": false}, "min_community": {"kind": "integer", "required": false, "description": "", "minimum": 1, "default": 20, "nullable": false}, "max_iterations": {"kind": "integer", "required": false, "description": "", "minimum": 1, "default": 500, "nullable": false}, "rmat_edge_factor": {"kind": "integer", "required": false, "description": "", "default": 16, "nullable": false, "minimum": 1}, "rmat_probabilities": {"kind": "array", "required": false, "description": "", "default": [0.57, 0.19, 0.19, 0.05], "nullable": false}, "rmat_scramble": {"kind": "boolean", "required": false, "description": "", "default": true, "nullable": false}, "rmat_edge_policy": {"kind": "string", "required": false, "description": "", "default": "simple", "nullable": false, "choices": ["simple", "preserve"]}, "gnm_edges": {"kind": "integer", "required": false, "description": "", "minimum": 0, "maximum": 8192, "default": null, "nullable": true}})json").as_object(),json::parse(R"json({"graph": {"type": "graph", "availability": "runtime_checked"}, "groups": {"type": "vertex_groups", "availability": "runtime_checked"}})json").as_object(),json::array{networkit_backend("networkit","exact"),extension_backend("libcugraph","approximate")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int d,Work&w){if(b=="networkit")return networkit_remaining("graph-generators",g,a,b,w);if(b=="gapbs")return gapbs_extension("graph-generators",g,a,b,w);return cugraph_next_extension("graph-generators",g,a,b,d,w);}});
    result.push_back({card("dynamic-triangle-counting", "triangle_counting_listing",
                          "Update triangle counts after an edge batch",
                          "Exact deletion-before-insertion batch on an undirected simple graph. "
                          "Reject repeated updates, absent deletions and existing insertions; preserve "
                          "external IDs. EDTC GPU counts are checked against bounded native materialization.",
                          {{"updates", parameter("array", nullptr, true)},
                           {"list_changed_instances", parameter("boolean", false)},
                           {"result_limit", positive(nullptr, true)}},
                          {{"count", port("scalar")}, {"deleted", port("vertex_groups")},
                           {"inserted", port("vertex_groups")}}, {}), dynamic_triangles});
    result.push_back({card("maximal-biclique-counting", "maximal_biclique_enumeration",
                          "Count all maximal bicliques",
                          "Count nonempty maximal bicliques with attributes.side=left|right on every "
                          "vertex. Undirected simple projection. MBE-GPU count is checked against "
                          "bounded native enumeration; no size filtering.", {},
                          {{"count", port("scalar")}}, {}), maximal_biclique_count});
    result.push_back({card("dominator-tree","dominator_tree","Dominator tree","Exact immediate dominators on directed unweighted topology. Drop loops and collapse parallel arcs. The start dominates itself; unreachable vertices have null immediate dominators. Restore every typed vertex ID.",
      json::parse(R"json({"source": {"kind": "vertex_id", "required": true, "description": "", "nullable": false}})json").as_object(),json::parse(R"json({"dominators": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{boost_backend("boost"),igraph_backend("igraph")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return b=="igraph"?igraph_extension("dominator-tree",g,a,w):boost_extension("dominator-tree",g,a,b,w);}});
    result.push_back({card("negative-cycles-min-mean-cycle","negative_cycles_min_mean_cycle","Negative-cycle detection and minimum-mean cycles","Exact negative-cycle detection in a weighted graph. Drop loops, retain minimum parallel weights and treat undirected edges as opposite arcs. Detection profiles may support a source-reachable negative witness. Explicit LEMON Karp and Howard profiles instead optimize the global cycle mean. They return a closed minimizing cycle even for a nonnegative mean, or a null minimum_mean on acyclic input. The detected flag always reports whether a negative cycle exists.",
      json::parse(R"json({"source": {"kind": "vertex_id", "required": false, "description": "", "default": null, "nullable": true}})json").as_object(),json::parse(R"json({"detected": {"type": "scalar", "availability": "runtime_checked"}, "minimum_mean": {"type": "scalar", "availability": "runtime_checked"}, "cycle": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{boost_backend("boost"),lemon_extension_backend("lemon","Exact binary64 rational global detection; optional source-reachable witness; no minimum-mean-cycle optimization")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return b.rfind("lemon",0)==0?lemon_extension("negative-cycles-min-mean-cycle",g,a,b,w):boost_extension("negative-cycles-min-mean-cycle",g,a,b,w);}});
    result.push_back({card("transitive-reduction-condensation","transitive_reduction_condensation","Transitive reduction and condensation","Exact transitive reduction of a DAG, or strongly connected component condensation of a directed graph. Drop loops, collapse parallel arcs and ignore weights. Reduction restores original typed IDs. Condensation creates component:<index> IDs and returns a complete original-vertex mapping to them.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "reduction", "choices": ["reduction", "condensation"], "nullable": false}})json").as_object(),json::parse(R"json({"graph": {"type": "graph", "availability": "runtime_checked"}, "mapping": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{boost_backend("boost")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return boost_extension("transitive-reduction-condensation",g,a,b,w);}});
    result.push_back({card("global-min-cut","global_min_cut","Global minimum cuts","Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "edge", "choices": ["edge", "all_vertex"], "nullable": false}, "weight_mode": {"kind": "string", "required": false, "description": "", "default": "unweighted", "choices": ["unweighted", "edge_weight"], "nullable": false}})json").as_object(),json::parse(R"json({"value": {"type": "scalar", "availability": "runtime_checked"}, "groups": {"type": "vertex_groups", "availability": "runtime_checked"}})json").as_object(),json::array{boost_backend("boost"),lemon_extension_backend("lemon","Edge cuts only; nonnegative integral capacities <=1000000 each, sum<2^40; Nagamochi-Ibaraki, not Stoer-Wagner")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return b=="lemon"?lemon_extension("global-min-cut",g,a,b,w):boost_extension("global-min-cut",g,a,b,w);}});
    const json::object flowcutter_backend{
      {"id","flowcutter"},{"device","cpu"},{"compiled",flowcutter_compiled()},
      {"runtime","native"},{"language","C++"},{"library","FlowCutter PACE 2017"},
      {"source","https://github.com/kit-algo/flow-cutter-pace17"},
      {"source_commit","7f94541b0119284ea9322d528cef420e041539b6"},{"license","BSD-2-Clause"},
      {"quality","approximate"},{"limits",{{"max_vertices",512},{"max_edges",10000},
       {"parameters",{{"mode",{{"choices",json::array{"flowcutter","min_degree","min_shortcut"}}}}}}}}};
    result.push_back({card("treewidth-tree-decomposition","treewidth_tree_decomposition",
      "Tree decomposition and chordality","Compute a tree decomposition of a simple undirected graph or test chordality. NetworkX supports minimum fill, minimum degree and exact chordal recognition. FlowCutter supports one partition round, minimum degree or minimum shortcut. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound. Bags restore typed IDs and tree edges address bag indices.",
      {{"mode",choice("min_fill",{"min_fill","min_degree","chordal","flowcutter","min_shortcut"})}},
      {{"width",port("scalar")},{"bags",port("vertex_groups")},{"tree_edges",port("table")},{"chordal",port("scalar")}},
      {flowcutter_backend},false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return flowcutter_decomposition(g,a,w);}});
    const json::object planarity_backend{
      {"id","planarity-suite"},{"device","cpu"},{"compiled",planarity_suite_compiled()},
      {"runtime","native"},{"language","C"},{"library","Edge Addition Planarity Suite"},
      {"source","https://github.com/graph-algorithms/edge-addition-planarity-suite"},
      {"source_commit","cca46aad4d41eec5da24e3f0f0bca1126ff4d047"},{"license","BSD-3-Clause"},
      {"quality","exact"},{"limits",{{"max_vertices",100000},{"max_edges",1000000},
       {"projection","simple undirected"},{"certificate","original integrity check and original numbering"}}}};
    result.push_back({card("planarity","planarity","Planarity and planar embedding","Exact planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.",
      json::parse(R"json({"counterexample": {"kind": "boolean", "required": false, "description": "", "default": false, "nullable": false}})json").as_object(),json::parse(R"json({"planar": {"type": "scalar", "availability": "runtime_checked"}, "embedding": {"type": "table", "availability": "runtime_checked"}, "counterexample": {"type": "edge_set", "availability": "runtime_checked"}})json").as_object(),json::array{boost_backend("boost"),planarity_backend},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){
        return b=="planarity-suite" ? edge_addition_planarity(g,a,w) : boost_extension("planarity",g,a,b,w);
      }});
    auto boost_rcm=boost_backend("boost");boost_rcm["quality"]="approximate";
    auto window = positive(nullptr, true);
    window["maximum"] = 4096;
    auto gorder_profile = json::object{{"id", "gorder"}, {"device", "cpu"}, {"compiled", gorder_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "Gorder"}, {"quality", "approximate"},
        {"license", "MIT"}, {"source", "https://github.com/datourat/Gorder"},
        {"source_commit", "7ccdfe9315641525dd3e4c445b208ad010260dd6"},
        {"limits", json::object{{"scope", "Explicit CPU backend gorder and method=gorder, window 1..4096 (default 5). Simple undirected projection, 2..4096 vertices and at most 131072 simple edges. Original reverse Cuthill-McKee initialization then GorderGreedy. No improvement guarantee."}}}};
    result.push_back({card("graph-reordering","graph_reordering","Reorder graph vertices",
      "Return a complete vertex permutation and inverse position mapping for a declared reordering heuristic. Reverse Cuthill-McKee and explicit Gorder use the simple undirected projection. Drop loops, collapse reciprocal and parallel edges and ignore weights. Gorder refines an RCM initialization with a sliding window of five by default. Report before/after adjacency bandwidth without claiming minimum bandwidth or guaranteed improvement. Preserve typed original IDs.",
      {{"method",choice("rcm",{"rcm", "gorder"})}, {"window", window}},{{"ordering",port("table")},{"mapping",port("table")},{"bandwidth",port("scalar")}},json::array{boost_rcm, gorder_profile},false),
      +[](const Graph& g, const json::object& a, const std::string& b, int, Work& w) {
        if (b == "gorder") return gorder(g, a, w);
        auto parameters = a;
        if (parameters.contains("window") && parameters.at("window").is_null()) parameters.erase("window");
        return boost_extension("graph-reordering", g, parameters, b, w);
      }});
    result.push_back({card("eulerian-path","eulerian_path","Eulerian path and eulerization","Exact Hierholzer Eulerian path/circuit or undirected unweighted eulerization. Drop loops, collapse parallel input edges and ignore weights. Path/circuit requires the upstream Eulerian connectivity and degree conditions. Eulerization duplicates existing edges using minimum-cardinality augmentation, returning a multigraph with typed IDs.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "path", "choices": ["path", "circuit", "eulerize"], "nullable": false}, "source": {"kind": "vertex_id", "required": false, "description": "", "default": null, "nullable": true}})json").as_object(),json::parse(R"json({"edges": {"type": "table", "availability": "runtime_checked"}, "graph": {"type": "graph", "availability": "runtime_checked"}})json").as_object(),json::array{lemon_extension_backend("lemon","Path/circuit only; eulerize augmentation unavailable")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return lemon_extension("eulerian-path",g,a,b,w);}});
    result.push_back({card("disjoint-paths","disjoint_paths","Disjoint paths","Exact maximum collection of internally vertex-disjoint or edge-disjoint source-to-target paths in simple unweighted directed or undirected topology. Drop loops, collapse parallel edges, preserve path order and typed IDs. Distinct existing endpoints are required.",
      json::parse(R"json({"source": {"kind": "vertex_id", "required": true, "description": "", "nullable": false}, "target": {"kind": "vertex_id", "required": true, "description": "", "nullable": false}, "mode": {"kind": "string", "required": false, "description": "", "default": "vertex", "choices": ["vertex", "edge"], "nullable": false}})json").as_object(),json::parse(R"json({"paths": {"type": "path_set", "availability": "runtime_checked"}, "count": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{lemon_extension_backend("lemon","Unweighted vertex/edge disjoint paths via original Suurballe; vertex mode uses unit node splitting")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return lemon_extension("disjoint-paths",g,a,b,w);}});
    result.push_back({card("gomory-hu-tree","gomory_hu_tree","Gomory-Hu cut tree","Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected nonnegative-capacity graph. Drop loops and sum parallel edge weights, using unit capacity when absent. Preserve all typed IDs; empty input is unsupported. Tree edge weights are pairwise cut values.",
      json::parse(R"json({})json").as_object(),json::parse(R"json({"tree": {"type": "graph", "availability": "runtime_checked"}})json").as_object(),json::array{lemon_extension_backend("lemon","Nonnegative integer capacities <=1000000 each; total<2^40")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return lemon_extension("gomory-hu-tree",g,a,b,w);}});
    result.push_back({card("traveling-salesperson", "traveling_salesperson", "Approximate traveling salesperson",
      "Approximate tours on connected undirected nonnegative weighted topology. NetworkX supports Christofides, greedy, simulated annealing and threshold accepting. OR-Tools supports Christofides, 2-opt and guided local search. Drop loops and retain minimum parallel length. Solve the complete shortest-path metric closure and expand its tour to original edges, so repeated original vertices are allowed. No global-optimum claim.",
      {{"method", choice("christofides", {"christofides", "greedy", "two_opt", "guided_local_search", "simulated_annealing", "threshold_accepting"})},
       {"cycle", parameter("boolean", true)}}, {{"route", port("table")}, {"weight", port("scalar")}}, {}, false),
      +[](const Graph& g, const json::object& a, const std::string&, int, Work& w) { return ortools_tsp(g, a, w); }});
    result.push_back({card("min-cost-flow","min_cost_flow","Minimum-cost flow","Exact integer minimum-cost flow by network simplex or cost scaling on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.",
      json::parse(R"json({"demands": {"kind": "array", "required": true, "description": "", "nullable": false}})json").as_object(),json::parse(R"json({"cost": {"type": "scalar", "availability": "runtime_checked"}, "flows": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{lemon_extension_backend("lemon","Integral costs/capacities/demands with absolute value<=1000000; objective bound<2^50; rejects parallel arcs"),lemon_extension_backend("lemon-cost-scaling","Integral costs/capacities/demands with absolute value<=1000000; objective bound<2^50; rejects parallel arcs")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return b == "ortools" ? ortools_flow(g, a, w) : lemon_extension("min-cost-flow",g,a,b,w);}});
    result.push_back({card("min-spanning-arborescence","min_spanning_arborescence","Minimum spanning arborescence","Exact Edmonds minimum or maximum spanning arborescence of a directed weighted graph. Drop loops, keep minimum or maximum parallel edge weight for the selected objective, and allow negative weights. The root is selected by the solver; no fixed-root claim. Reject infeasible inputs; preserve typed IDs.",
      json::parse(R"json({"objective": {"kind": "string", "required": false, "description": "", "default": "minimum", "choices": ["minimum", "maximum"], "nullable": false}})json").as_object(),json::parse(R"json({"graph": {"type": "graph", "availability": "runtime_checked"}, "weight": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{lemon_extension_backend("lemon","Exact binary64 rational weights; original solver evaluated at every root; <=256 vertices/4096 input edges",256,4096)},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){return lemon_extension("min-spanning-arborescence",g,a,b,w);}});
    result.push_back({card("edge-betweenness-centrality","edge_betweenness_centrality","Edge betweenness centrality","Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.",
      json::parse(R"json({"normalized": {"kind": "boolean", "required": false, "description": "", "default": true, "nullable": false}, "weight_mode": {"kind": "string", "required": false, "description": "", "default": "unweighted", "choices": ["unweighted", "edge_weight"], "nullable": false}})json").as_object(),json::parse(R"json({"scores": {"type": "edge_scores", "availability": "runtime_checked"}})json").as_object(),networkit_exact,false),
      +[](const Graph&g,const json::object&a,const std::string&b,int d,Work&w){if(b=="libcugraph")return cugraph_next_extension("edge-betweenness-centrality",g,a,b,d,w);return networkit_extension("edge-betweenness-centrality",g,a,w);}});
    result.push_back({card("degree-assortativity-distribution","degree_assortativity_distribution","Degree distribution and assortativity","Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "histogram", "choices": ["histogram", "assortativity", "mixing_matrix", "s_metric"], "nullable": false}})json").as_object(),json::parse(R"json({"value": {"type": "scalar", "availability": "runtime_checked"}, "rows": {"type": "table", "availability": "runtime_checked"}})json").as_object(),networkit_exact,false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return networkit_extension("degree-assortativity-distribution",g,a,w);}});
    result.push_back({card("group-centrality","group_centrality","Group centrality","Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "closeness", "choices": ["closeness", "betweenness", "degree", "greedy_betweenness"], "nullable": false}, "vertices": {"kind": "array", "required": false, "description": "", "default": [], "nullable": false}, "k": {"kind": "integer", "required": false, "description": "", "minimum": 1, "default": 1, "nullable": false}, "normalized": {"kind": "boolean", "required": false, "description": "", "default": true, "nullable": false}, "weight_mode": {"kind": "string", "required": false, "description": "", "default": "unweighted", "choices": ["unweighted", "edge_weight"], "nullable": false}})json").as_object(),json::parse(R"json({"value": {"type": "scalar", "availability": "runtime_checked"}, "vertices": {"type": "vertex_set", "availability": "runtime_checked"}})json").as_object(),networkit_exact,false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return networkit_extension("group-centrality",g,a,w);}});
    result.push_back({card("community-quality-metrics","community_quality_metrics","Community quality metrics","Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition. Explicit modularity, edge_cut and ratio_cut modes return only the named original upstream partition metric; they require a complete partition. Backend-specific supported metrics are declared.",
      json::parse(R"json({"mode": {"kind": "string", "required": false, "description": "", "default": "partition", "choices": ["partition", "cut", "modularity", "edge_cut", "ratio_cut"], "nullable": false}, "partition": {"kind": "array", "required": false, "description": "", "default": [], "nullable": false}, "vertices": {"kind": "array", "required": false, "description": "", "default": [], "nullable": false}, "resolution": {"kind": "number", "required": false, "description": "", "minimum": 0, "default": 1.0, "nullable": false}, "weight_mode": {"kind": "string", "required": false, "description": "", "default": "unweighted", "choices": ["unweighted", "edge_weight"], "nullable": false}})json").as_object(),json::parse(R"json({"metrics": {"type": "table", "availability": "runtime_checked"}})json").as_object(),networkit_exact,false),
      +[](const Graph&g,const json::object&a,const std::string&b,int d,Work&w){if(b=="libcugraph" || b=="libcugraph-cut-statistics")return cugraph_next_extension("community-quality-metrics",g,a,b,d,w);return networkit_extension("community-quality-metrics",g,a,w);}});
    result.push_back({card("structural-holes","structural_holes","Structural holes",
      "Burt constraint and effective size on a simple graph. Preserve direction, drop loops and sum parallel nonnegative strengths. Undefined isolate scores are null; typed IDs are preserved.",
      {{"mode",choice("constraint",{"constraint","effective_size"})},{"weight_mode",weights}},
      {{"scores",port("vertex_scores")}},json::array{igraph_backend("igraph")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int,Work&w){
        return b == "igraph-effective-size" ? igraph_effective_size(g,a,w)
                                            : igraph_extension("structural-holes",g,a,w);
      }});
    result.push_back({card("negative-edge-sampling","negative_edge_sampling","Negative edge sampling","Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.",
      json::parse(R"json({"count": {"kind": "integer", "required": true, "description": "", "minimum": 0, "nullable": false}, "seed": {"kind": "integer", "required": false, "description": "", "minimum": 0, "default": 0, "nullable": false}, "distribution": {"kind": "string", "required": false, "description": "", "default": "uniform", "choices": ["uniform", "upstream"], "nullable": false}})json").as_object(),json::parse(R"json({"pairs": {"type": "table", "availability": "runtime_checked"}, "count": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{extension_backend("libcugraph","approximate")},false),
      +[](const Graph&g,const json::object&a,const std::string&b,int d,Work&w){return cugraph_next_extension("negative-edge-sampling",g,a,b,d,w);}});
    const auto gbbs_backend=[](const char* quality="exact") {return json::object{{"id","gbbs"},{"device","cpu"},{"compiled",gbbs_compiled()},
      {"runtime","native"},{"language","C++"},{"library","GBBS"},{"quality",quality},{"license","MIT"},
      {"source","https://github.com/ParAlg/gbbs"},{"source_commit","dbd1dcad582c0a316c5ba0d5524319d596dd82da"}};};
    auto spanner_profile = gbbs_backend("approximate");
    spanner_profile["explicit_backend_required"] = true;
    spanner_profile["limits"] = json::parse(R"json({"max_vertices":512,"max_edges":8192,"threads":1,"parameters":{"seed":{"choices":[0]},"stretch":{"minimum":1,"maximum":512},"weight_mode":{"choices":["unweighted"]}},"scope":"Original GBBS MPXV15 with beta=log(n)/(2*stretch), Parlay seed 0 and unit lengths. Requires 2..512 undirected vertices, up to 8192 records and stretch 1..512. Reject unless all normalized input edges have paths within the stretch bound. Keep the first record ID per retained pair. No minimum-size claim."})json").as_object();
    auto spanner_seed = parameter("integer", 0);
    spanner_seed["minimum"] = 0;
    auto spanner_card = card("graph-spanners", "graph_spanners", "Graph spanner",
        "Return a spanner on the original vertices of an undirected graph. Drop loops and collapse parallel edges. NetworkX uses seeded Baswana-Sen with minimum nonnegative parallel lengths. Explicit GBBS MPXV15 uses unit lengths and checks each edge against the requested stretch. Neither minimizes the number of edges.",
        {{"stretch", positive(3)}, {"seed", spanner_seed}, {"weight_mode", weights}},
        {{"graph", port("graph")}}, {spanner_profile}, false);
    spanner_card["quality"] = "approximate";
    result.push_back({std::move(spanner_card),
        +[](const Graph& g, const json::object& a, const std::string&, int, Work& w) {
          return gbbs_extension("graph-spanners", g, a, w);
        }});
    const auto ppscan_profile = json::object{{"id", "ppscan"}, {"device", "cpu"}, {"compiled", ppscan_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "ppSCAN"}, {"quality", "exact"},
        {"license", "MIT AND Zlib AND BSL-1.0"}, {"source", "https://github.com/RapidsAtHKUST/ppSCAN"},
        {"source_commit", "691b39309da1c6b5df46b264b5a300a35d644f70"},
        {"limits", json::object{{"scope", "Explicit ppscan backend, 1..4096 undirected vertices and at most 131072 normalized edges. Epsilon must map to a hundredth in (0,1] with the same float32 cutoff on every endpoint degree pair. Use closed mu minus one for ppSCAN. All border memberships and isolates retained. Single-thread pool."}}}};
    result.push_back({card("structural-clustering-scan","structural_clustering_scan","Structural similarity clustering","SCAN structural-similarity clusters on simple undirected topology. Drop loops and collapse parallel edges; ignore weights. Compare closed-neighborhood cosine similarity at the float32 threshold. Preserve all original memberships of border vertices, including overlaps. Unassigned vertices are reported without inventing a hub/outlier classification. GBBS uses naive SCAN. Explicit ppSCAN uses hundredths and checks that its integer cutoffs agree with the float32 comparisons.",
      json::parse(R"json({"mu": {"kind": "integer", "required": false, "nullable": false, "default": 2}, "epsilon": {"kind": "number", "required": false, "nullable": false, "default": 0.7}})json").as_object(),json::parse(R"json({"groups": {"type": "vertex_groups", "availability": "runtime_checked"}, "membership": {"type": "table", "availability": "runtime_checked"}, "unassigned": {"type": "vertex_set", "availability": "runtime_checked"}})json").as_object(),json::array{gbbs_backend("exact"),ppscan_profile},false),
      +[](const Graph& g, const json::object& a, const std::string& b, int, Work& w) {
        return b == "ppscan" ? ppscan(g, a, w) : gbbs_extension("structural-clustering-scan", g, a, w);
      }});
    result.push_back({card("low-diameter-decomposition","low_diameter_decomposition","Low-diameter decomposition","Random-shift MPX low-diameter decomposition on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return a complete vertex partition and upstream cluster roots with typed IDs. beta trades cluster diameter against boundary edges; asymptotic randomized bounds are not a certified per-instance diameter or cut guarantee. Upstream fixed default random stream has no public seed control.",
      json::parse(R"json({"beta": {"kind": "number", "required": false, "nullable": false, "default": 0.2}})json").as_object(),json::parse(R"json({"groups": {"type": "vertex_groups", "availability": "runtime_checked"}, "membership": {"type": "table", "availability": "runtime_checked"}})json").as_object(),json::array{gbbs_backend("approximate")},false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return gbbs_extension("low-diameter-decomposition",g,a,w);}});
    result.push_back({card("degeneracy-ordering","degeneracy_ordering","Degeneracy ordering","Return a complete degeneracy-bounded peeling order and its maximum number of later neighbors on a simple undirected graph. Drop loops, collapse parallel edges, ignore weights, and preserve isolated vertices and typed IDs. GBBS uses original Julienne bucket peeling; it is not the CSV-named sequential Matula-Beck implementation. Tied vertices may be emitted in any valid order.",
      json::parse(R"json({})json").as_object(),json::parse(R"json({"ordering": {"type": "table", "availability": "runtime_checked"}, "degeneracy": {"type": "scalar", "availability": "runtime_checked"}})json").as_object(),json::array{gbbs_backend("exact")},false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return gbbs_extension("degeneracy-ordering",g,a,w);}});
    result.push_back({card("maximal-matching","maximal_matching","Maximal matching","Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.",{},{{"edges",port("edge_set")},{"size",port("scalar")}},json::array{gbbs_backend()},false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return gbbs_extension("maximal-matching",g,a,w);}});
    result.push_back({card("distance-oracle","distance_oracle","Indexed shortest-path distance queries","Build an original static distance index and answer an ordered batch of unweighted shortest-path queries on undirected topology. Drop loops, collapse parallel edges and ignore weights. Preserve typed source and target IDs; unreachable distance is null and diagonal distance is zero. The index is shared within one request and is not exported. Backend size bounds are explicit.",
      {{"pairs",parameter("array",nullptr,true)}},{{"distances",port("table")}},
      json::array{json::object{{"id","pll"},{"device","cpu"},{"compiled",pll_compiled()},
        {"runtime","native"},{"language","C++"},{"library","Pruned Landmark Labeling"},{"quality","exact"},{"license","BSD-3-Clause"},
        {"source","https://github.com/iwiwi/pruned-landmark-labeling"},{"source_commit","1fd136a12c7a073ac686d197a2397cd36e975973"},
        {"limits",json::object{{"scope","n<=98 and <=10000 pairs. Original INF8=100 rejects distance>=98; the vertex bound guarantees all finite distances<=97. x86 SSE worker, one-request index lifetime."}}}}},false),
      +[](const Graph&g,const json::object&a,const std::string&,int,Work&w){return pll_extension(g,a,w);}});
    auto cut_seed = parameter("integer", 0);
    cut_seed["minimum"] = 0;
    result.push_back({card("maximum-cut", "maximum_cut", "Approximate maximum cut",
      "Approximate a maximum-weight cut of an undirected graph. Drop loops, treat missing weights as one and sum parallel edges. Keep signed weights and isolates. Return both vertex sides with original typed IDs and the recomputed crossing weight. The seeded one_exchange method uses the selected library’s single-vertex local search. NetworkX also supports randomized partitioning and MQLib supports Burer2002 rank-two search. No optimality certificate or approximation ratio is supplied.",
      {{"method", choice("one_exchange", {"one_exchange", "randomized", "burer2002"})},
       {"seed", cut_seed}},
      {{"groups", port("vertex_groups")}, {"value", port("scalar")}},
      json::array{json::object{{"id", "mqlib"}, {"device", "cpu"}, {"compiled", mqlib_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "MQLib"}, {"license", "MIT"},
          {"quality", "approximate"}, {"source", "https://github.com/MQLib/MQLib"},
          {"source_commit", "585496274af5abb0849d0d47e135496b4688680b"},
          {"limits", json::object{{"scope", "1..512 vertices, at most 32768 edges, integral weights of magnitude up to 1000000. One report from Baseline or Burer2002."}}}}}, false),
      +[](const Graph& g, const json::object& a, const std::string&, int, Work& w) {
        return mqlib_max_cut(g, a, w);
      }});
    const auto hac_backend = [](bool gbbs) {
      return json::object{
          {"id", gbbs ? "gbbs-parhac" : "parhac"}, {"device", "cpu"},
          {"compiled", gbbs ? gbbs_parhac_compiled() : parhac_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"quality", "approximate"},
          {"library", gbbs ? "GBBS parallel average linkage" : "ParHAC on Aspen and CPAM"},
          {"source", gbbs ? "https://github.com/ParAlg/gbbs" : "https://github.com/ParAlg/ParHAC"},
          {"source_commit", gbbs ? graphmine_gbbs_parhac::pin : graphmine_gbbs_parhac::aspen_pin},
          {"license", gbbs ? "MIT" : "LicenseRef-No-Redistribution-Grant"},
          {"explicit_backend_required", true},
          {"limits", json::object{{"max_vertices", graphmine_gbbs_parhac::max_vertices},
            {"max_edges", graphmine_gbbs_parhac::max_edges}, {"threads", 1},
            {"scope", "Explicit CPU graph HAC on 2..128 connected undirected vertices and at most 16384 edge records. Drop loops, take the strongest parallel tie and use unweighted unit ties or normalized similarities in [1/4096,4096]. Missing pairs contribute zero. One Parlay thread and epsilon 0.01. Replay every merge against the original binary64 similarities. Reject if any chosen average is less than 10/11 of the best available average. No exact HAC or global optimum claim."}}}};
    };
    result.push_back({card("graph-hac", "graph_hac", "Cluster vertices by average-linkage graph HAC",
      "Build a binary hierarchy by approximate average-linkage clustering on a connected undirected graph. Use unit ties or edge weights as similarities. Drop loops and keep the strongest parallel edge. Missing pairs have similarity zero. Return typed leaves and merges in upstream order, with realized and best available average similarities. Each merge must achieve at least 10/11 of the best available average.",
      {{"weight_mode", weights}},
      {{"leaves", port("table")}, {"merges", port("table")}, {"root", port("scalar")}},
      json::array{hac_backend(true), hac_backend(false)}, false), graph_hac});
    auto nucleus_r = parameter("integer", 3);
    nucleus_r["minimum"] = 2;
    nucleus_r["maximum"] = 4;
    auto nucleus_s = parameter("integer", 4);
    nucleus_s["minimum"] = 3;
    nucleus_s["maximum"] = 5;
    result.push_back({card("nucleus-decomposition", "nucleus_decomposition", "Find dense groups by peeling cliques",
      "Assign a nucleus number to every r-clique using support from s-cliques, with 2 ≤ r < s ≤ 5. Use an undirected graph, drop loops, collapse parallel edges and ignore weights. Return initial supports, exact nucleus numbers and connected nuclei at the requested positive threshold or the highest positive level. Preserve typed vertex IDs.",
      {{"r", nucleus_r}, {"s", nucleus_s}, {"requested_k", positive(nullptr, true)}},
      {{"cliques", port("table")}, {"nuclei", port("vertex_groups")}, {"maximum", port("scalar")}},
      json::array{json::object{{"id", "arb-nucleus"}, {"device", "cpu"}, {"compiled", arb_nucleus_compiled()},
        {"runtime", "native"}, {"language", "C++"}, {"library", "Arb-Nucleus"}, {"quality", "exact"},
        {"source", "https://github.com/jeshi96/arb-nucleus-decomp"}, {"source_commit", graphmine_arb_nucleus::pin},
        {"license", "MIT"}, {"limits", json::object{{"max_vertices", graphmine_arb_nucleus::max_vertices},
          {"scope", "Exact Arb-Nucleus peeling on up to 24 undirected vertices with 2 ≤ r < s ≤ 5. Single-level table, degree ordering and one Parlay worker. All r-cliques, including zero-support rows. Threshold groups use intact s-cliques."}}}}}, false), arb_nucleus});
    result.push_back({card("set-cover", "set_cover", "Choose sets that cover every element",
      "Select a small collection of sets covering a nonempty universe. Supply an undirected bipartite membership graph with attributes.side equal to left for sets and right for elements. Every element needs an incident set. Ignore weights, drop loops and collapse duplicate memberships. Return selected set IDs, cardinality and a certified multiplicative bound.", {}, {{"vertices", port("vertex_set")}}, json::array{gbbs_backend("approximate")}, false),
      gbbs_set_cover});
    auto salsa_iterations = positive(512);
    salsa_iterations["maximum"] = graphmine_gunrock_legacy::max_iterations;
    result.push_back({card("salsa", "salsa", "Rank hubs and authorities by SALSA walks",
      "Compute two stationary score vectors for stochastic approach for link-structure analysis (SALSA). Start uniformly over vertices with outgoing links for hubs and incoming links for authorities. Preserve directed arcs, expand undirected edges in both directions, drop loops, collapse parallel arcs and ignore weights. Return all typed IDs and zero for inactive roles. Each vector has unit mass and a checked L1 error against its component-wise stationary distribution. Reject edgeless input and unconverged results.",
      {{"tolerance", real(1e-9, 1e-12, 1e-5)}, {"max_iterations", salsa_iterations}},
      {{"hubs", port("vertex_scores")}, {"authorities", port("vertex_scores")}}, {}, false), gunrock_salsa});
    const auto nested_schemas = json::parse(native_parameter_schemas_json).as_object();
    for (auto& definition : result) {
      auto& metadata=definition.metadata;
      const auto id=string(metadata.at("id"),"problem");
      auto& backends=metadata.at("backends").as_array();
      if(id=="breadth-first-search" || id=="single-source-shortest-paths" || id=="connected-components" || id=="triangle-counting" || id=="pagerank" || id=="graph-generators") {
        const char* limits = id=="graph-generators" ? "Original GAPBS GenerateEL(false) for R-MAT or GenerateEL(true) for fixed-edge Erdos-Renyi with explicit simple normalization. Fixed seed 27491095, power-of-two n. R-MAT allows n<=65536 and at most 1000000 draws, fixed [.57,.19,.19,.05] and scrambling. For erdos_renyi_gnm use 2..4096 vertices and 0..8192 edges. Take the first m distinct nonloop pairs from n*ceil((24*m+64)/n) uniform draws or reject. No independent-probability G(n,p), Barabasi-Albert or LFR in this profile."
          : id=="single-source-shortest-paths" ? "Nonnegative integer weights; n*max_weight < 2^29; nonnegative policy only."
          : id=="connected-components" ? "Weak connectivity only; original Afforest kernel."
          : id=="triangle-counting" ? "Undirected count mode only; no triangle listing."
          : id=="pagerank" ? "Unweighted simple graphs without dangling vertices; alpha=0.85; tolerance>=1e-6; float32 solver with checked residual."
          : "Independent or nearest-source searches; unchanged direction-optimizing kernel per source.";
        backends.push_back(json::object{{"id","gapbs"},{"device","cpu"},{"compiled",gapbs_compiled()},
          {"runtime","native"},{"language","C++"},{"library","GAPBS"},{"quality","exact"},{"license","BSD-3-Clause"},
          {"source","https://github.com/sbeamer/gapbs"},{"source_commit","941462c7c42e786e4e006a9211b0576ef78d23f7"},{"limits",json::object{{"scope",limits}}}});
      }
      if (id == "betweenness-centrality")
        backends.push_back(json::object{{"id", "gapbs"}, {"device", "cpu"}, {"compiled", gapbs_bc_compiled()},
            {"runtime", "native"}, {"language", "C++"}, {"library", "GAPBS"}, {"quality", "exact"},
            {"license", "BSD-3-Clause"}, {"source", "https://github.com/sbeamer/gapbs"},
            {"source_commit", gapbs_source_commit}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit CPU selection. Unweighted all-source Brandes on 1..64 vertices, directed or undirected. Remove loops, collapse parallel arcs, ignore weights and preserve isolates. Original float32 dependencies with float64 aggregation and normalization. No weighted or sampled requests."},
                {"parameters", json::object{
                    {"weight_mode", json::object{{"choices", json::array{"unweighted"}}}}}}}}});
      if(id=="connected-components") {
        auto sv=backends.back().as_object(); sv["id"]="gapbs-shiloach-vishkin";
        sv["limits"]=json::object{{"scope","Weak connectivity through unchanged Shiloach-Vishkin kernel."}};
        backends.push_back(std::move(sv));
      }
      if(id=="densest-subgraph")backends.push_back(gbbs_backend("approximate"));
      if (id == "hits")
        backends.push_back(json::object{{"id", "gunrock-hits"}, {"device", "gpu"},
            {"compiled", gunrock_hits_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Gunrock"}, {"quality", "exact"}, {"license", "Apache-2.0"},
            {"source", "https://github.com/gunrock/gunrock"}, {"source_commit", graphmine_gunrock_hits::pin},
            {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit legacy Gunrock HITS on 2..64 vertices with at least one non-loop arc, tolerance 1e-12..1e-6 and 1..10000 iterations. Outputs require unit L1 masses, a checked two-vector residual and an independent dominant singular-value bound. Oscillating or prematurely stopped scores fail closed."},
                {"min_vertices", 2}, {"max_vertices", 64},
                {"parameters", json::object{
                    {"tolerance", json::object{{"minimum", 1e-12}, {"maximum", 1e-6}}},
                    {"max_iterations", json::object{{"minimum", 1}, {"maximum", 10000}}}}}}}});
      if (id == "graph-signal-denoising")
        backends.push_back(json::object{{"id", "gunrock-gtf"}, {"device", "gpu"},
            {"compiled", gunrock_gtf_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Gunrock"}, {"quality", "exact"}, {"license", "Apache-2.0"},
            {"source", "https://github.com/gunrock/gunrock"}, {"source_commit", graphmine_gunrock_gtf::pin},
            {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit Gunrock CUDA graph trend filtering, order zero or weighted total variation. Scalar signal magnitudes at most 64. Requires 2..64 undirected vertices, no loops, nonnegative summed parallel weights, 1..256 positive effective edge penalties in [0.0001,64], and max_iterations at least the vertex count. Each returned signal must meet the requested primal-dual gap."},
                {"min_vertices", 2}, {"max_vertices", 64}, {"max_positive_edges", 256},
                {"parameters", json::object{
                    {"regularizer", json::object{{"choices", json::array{"total_variation", "trend_filtering"}}}},
                    {"difference_order", json::object{{"choices", json::array{0}}}}}}}}});
      if (id == "k-truss")
        backends.push_back(json::object{{"id", "hornet-ktruss"}, {"device", "gpu"},
            {"compiled", hornet_ktruss_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "cuStinger KTruss (Hornet history)"}, {"quality", "exact"}, {"license", "BSD-3-Clause"},
            {"source", "https://github.com/hornet-gt/hornet"}, {"source_commit", graphmine_hornet_ktruss::pin},
            {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit historical KTruss GPU solver from hornet-gt/hornet at its 2017 cuStinger revision. Undirected graphs with 2..64 vertices and 1..256 distinct nonloop edges. Ignore weights and loops, bundle parallel edges and return all truss numbers and the optional requested_k selection. Check support and deletion batches independently."},
                                    {"min_vertices", 2}, {"max_vertices", 64}, {"max_normalized_edges", 256}}}});
      if (id == "k-truss")
        backends.push_back(json::object{{"id", "gbbs"}, {"device", "cpu"},
            {"compiled", gbbs_ktruss_compiled()}, {"runtime", "native"}, {"language", "C++"},
            {"library", "GBBS"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/ParAlg/gbbs"}, {"source_commit", graphmine_gbbs_ktruss::pin},
            {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit CPU KTruss_ht at the pre-removal GBBS revision. Undirected simple projection of up to 128 vertices and 4096 edges. Return every original edge bundle, exact support levels plus two and optional k-truss selection."},
                                    {"max_vertices", 128}, {"max_simple_edges", 4096}}}});
      if(id=="k-core" || id=="triangle-counting" || id=="maximal-independent-set")backends.push_back(gbbs_backend());
      if(id=="persistent-homology") {
        for(const auto gpu:{false,true})backends.push_back(json::object{{"id",gpu?"ripserpp":"ripser"},{"device",gpu?"gpu":"cpu"},
          {"compiled",gpu?ripserpp_compiled():ripser_compiled()},{"runtime","native"},{"language",gpu?"CUDA/C++":"C++"},
          {"library",gpu?"Ripser++":"Ripser"},{"quality","exact"},{"license",gpu?"MIT AND LGPL-3.0-or-later AND Apache-2.0 AND BSD-3-Clause":"MIT"},
          {"source",gpu?"https://github.com/simonzhang00/ripser-plusplus":"https://github.com/Ripser/ripser"},
          {"source_commit",gpu?"30243c0c752de26d7fdf6e41f08bf7b840ca4744":"01add51ff64aaf40889483260cc5c3b7d0f2a1e7"},
          {"limits",json::object{{"scope",gpu?"2..64 vertices; dimensions0..2; field2; integral filtration/cutoff0..1000000; original printed essential intervals":"2..64 vertices; dimensions0..2; prime fields2..251; integral filtration/cutoff0..1000000"}}}});
      }
      if(id=="structural-clustering-scan")metadata["quality"]="numerical";
      if(id=="low-diameter-decomposition")metadata["quality"]="approximate";
      if(id=="connected-components" || id=="k-truss" || id=="betweenness-centrality" || id=="pagerank" || id=="triangle-counting" || id=="maximal-independent-set") {
        auto b=lagraph_backend("exact");
        const char* scope=id=="k-truss"?"AllKTruss; at most512 vertices and100000 simple edges."
          :id=="betweenness-centrality"?"All-source unweighted float64 Brandes; at most2048 vertices; no sampling/subsets."
          :id=="pagerank"?"Unweighted uniform outgoing transitions; float32 original API with independent residual; tolerance>=1e-6. Dangling vertices supported."
          :id=="triangle-counting"?"Count mode only; unchanged LAGraph_TriangleCount."
          :id=="connected-components"?"Weak components through original FastSV; Afforest is not claimed."
          :"Original Luby-variant maximal independent set; no maximum-size claim.";
        b["limits"]=json::object{{"scope",scope}};backends.push_back(std::move(b));
      }
      if (id == "maximal-independent-set")
        backends.push_back(json::object{{"id", "ligra-luby"}, {"device", "cpu"},
            {"compiled", ligra_luby_compiled()}, {"runtime", "native"}, {"language", "C++"},
            {"library", "Ligra"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/jshun/ligra"}, {"source_commit", graphmine_ligra_luby::pin},
            {"explicit_backend_required", true}, {"limits", json::object{{"scope", "Explicit sequential CPU Ligra Luby on 0..4096 undirected vertices and up to 65536 input edges. Drop loops, collapse parallel pairs, ignore weights and preserve isolates. Edgeless inputs use the unique full-set base case. Use a uint32 seed or null. Replay depends on the C library rand implementation. Check independence and maximality and reject failed certificates. No maximum-size guarantee."}}}});
      if (id == "connected-components") {
        namespace wire = graphmine_ligra_components;
        for (const auto* method : {wire::bfs, wire::propagation, wire::shortcut})
          backends.push_back(json::object{{"id", method}, {"device", "cpu"},
              {"compiled", ligra_components_compiled()}, {"runtime", "native"}, {"language", "C++"},
              {"library", "Ligra"}, {"quality", "exact"}, {"license", "MIT"},
              {"source", "https://github.com/jshun/ligra"}, {"source_commit", wire::pin},
              {"explicit_backend_required", true},
              {"limits", json::object{
                  {"scope", "Explicit CPU weak components on 1..4096 vertices and up to 65536 records. Take the undirected projection, drop loops, collapse parallel edges and ignore weights. Verify each group is connected and each edge stays inside a group."},
                  {"max_vertices", wire::max_vertices}, {"max_edges", wire::max_edges},
                  {"threads", 1}, {"solver", wire::solver(method)},
                  {"parameters", json::object{{"connectivity_mode",
                      json::object{{"choices", json::array{"weakly_connected"}}}}}}}}});
      }
      if (id == "breadth-first-search")
        backends.push_back(json::object{{"id", "ligra"}, {"device", "cpu"}, {"compiled", ligra_compiled()},
          {"runtime", "native"}, {"language", "C++"}, {"library", "Ligra"}, {"quality", "exact"}, {"license", "MIT"},
          {"source", "https://github.com/jshun/ligra"}, {"source_commit", "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"},
          {"limits", json::object{{"scope", "Explicit sequential Ligra direction-optimizing BFS. 1..64 sources, up to 1000000 vertices, 8000000 normalized arcs, 2000000 source-vertex pairs and 16000000 source-arc pairs. Full search per source, then depth projection and optional nearest-source merge."}}}});
      if(id=="triangle-counting")backends.push_back(json::object{{"id","ligra"},{"device","cpu"},{"compiled",ligra_compiled()},
        {"runtime","native"},{"language","C++"},{"library","Ligra"},{"quality","exact"},{"license","MIT"},
        {"source","https://github.com/jshun/ligra"},{"source_commit","8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"},
        {"limits",json::object{{"scope","Unchanged triangle CLI, count mode only, undirected projection, at most1000000 vertices; sequential build."}}}});
      if(id=="community-detection") {backends.push_back(extension_backend("libcugraph-spectral-modularity","approximate"));backends.push_back(extension_backend("libcugraph-spectral-balanced-cut","approximate"));}
      const auto add_cugraph_cpp = [&](const char* backend, const char* quality, const char* scope) {
        auto b = extension_backend(backend, quality);
        b["compiled"] = cugraph_cpp_compiled() && cugraph_extension_compiled();
        b["limits"] = json::object{{"scope", scope}};
        backends.push_back(std::move(b));
      };
      if (id == "community-quality-metrics") {
        auto b = extension_backend("libcugraph-cut-statistics", "exact");
        b["compiled"] = cugraph_extension_compiled() && cugraph_cpp_compiled();
        b["explicit_backend_required"] = true;
        b["limits"] = json::object{{"scope", "Explicit cuGraph cut or partition mode on undirected graphs of 2..2048 vertices and up to 65536 records with at least one non-loop edge. Resolution 1, at most 256 groups. Original clustering edge cuts and out-weight sums normalized to subset conductance, unweighted coverage and performance. Original modularity for partitions with positive total strength. Nonnegative finite weights, weighted cut and strength checks within 1e-10 relative error, modularity within 1e-9 absolute error."}};
        backends.push_back(std::move(b));
      }
      if (id == "bounded-paths-cycles") {
        auto b = extension_backend("libcugraph-simple-cycles", "exact");
        b["compiled"] = cugraph_extension_compiled() && cugraph_cycles_compiled();
        b["source_commit"] = "5931900cf6be7063cf855ef230fa14d4216b61de";
        b["explicit_backend_required"] = true;
        b["limits"] = json::object{{"scope", "Explicit cuGraph elementary cycles on 2..64 directed vertices, 1..65536 records with at least one non-loop arc and 1..10 hops. Supports all three cycle tasks, strict chronology, parallel edge IDs and result caps. Conservative upper bound of 500000 simple vertex prefixes and at most 200000 edge cycles before anchor and time filters. No source-target paths."}};
        backends.push_back(std::move(b));
      }
      if (id == "local-clustering-coefficient" || id == "graph-generators") {
        const bool local = id == "local-clustering-coefficient";
        auto b = extension_backend(local ? "libcugraph" : "libcugraph-erdos-renyi",
                                   local ? "exact" : "approximate");
        b["compiled"] = cugraph_extension_compiled() && (local || cugraph_cpp_compiled());
        b["explicit_backend_required"] = true;
        b["limits"] = json::object{{"scope", local
            ? "Exact triangle clustering from cuGraph per-vertex triangle counts and degrees. Simple undirected projection with ignored weights, loops removed, parallel edges collapsed, at most 65536 vertices and 1000000 input edges. Average includes zeros. No square or generalized-degree mode."
            : "Original cuGraph G(n,p) with 1..512 vertices, float32 probability and seed 0..2147483646. Drop loops and keep only the strict upper triangle for undirected output. R-MAT remains separate. Barabasi-Albert and LFR remain open in cuGraph."}};
        backends.push_back(std::move(b));
      }
      if (id == "breadth-first-search")
        add_cugraph_cpp("libcugraph-multi-source-bfs", "exact", "Explicit multi-source bfs with 2..64 distinct sources, at most 65536 source-vertex pairs and 524288 copied simple arcs. Nearest or independent distances, optional depth and predecessors.");
      if (id == "topological-sort")
        backends.push_back(json::object{{"id", "topogpu"}, {"device", "gpu"},
            {"compiled", topogpu_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "TopoGPU"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/seravee08/GPU-Computation-of-Persistent-Homology-for-Image-Data"},
            {"source_commit", graphmine_topogpu::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit TopoGPU 2D topological ordering. Directed acyclic input with 1..1089 vertices and up to 8192 edge records. In canonical vertex order, each edge must be a horizontal or vertical step for one common row-major width and height of at most 33 each. Trailing cells are isolated padding. Drop duplicate arcs and ignore weights. Reject cycles before launch. The unchanged CUDA kernel runs in one lane. Verify the permutation, inverse and every arc. Order only."},
                {"max_vertices", graphmine_topogpu::area}, {"max_edges", graphmine_topogpu::max_edges},
                {"direction", "directed"}, {"parameters", json::object{}}}}});
      if (id == "topological-sort")
        add_cugraph_cpp("libcugraph", "exact", "Directed acyclic graph with 1..65536 vertices and at most 131072 simple arcs. Longest dependency levels starting at zero, ties in input vertex order.");
      if (id == "weighted-matching")
        add_cugraph_cpp("libcugraph", "approximate", "Explicit approximate solution on nonnegative weighted undirected input, at most 65536 vertices and 1..65536 simple edges. Positive order ranks preserve equal offers. Original IDs and exact objective, no optimality certificate.");
      if (id == "graph-coarsening")
        add_cugraph_cpp("libcugraph", "exact", "Supplied integer cluster assignment only. Undirected loop-free input, at most 65536 vertices and 1..131072 original edges. Exact sums by binary digits, binary64 projection may round.");
      if (id == "bipartite-matching")
        backends.push_back(json::object{{"id", "matchmaker2"}, {"device", "gpu"},
            {"compiled", matchmaker2_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Matchmaker2"}, {"quality", "exact"}, {"license", "GPL-3.0-or-later"},
            {"source", "http://tda.gatech.edu/software/matchmaker2/index.html"},
            {"source_commit", graphmine_matchmaker2::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit original Matchmaker2 APFB_GPUBFS with empty initial matching and one CUDA thread. Exact unweighted maximum_cardinality on 1..256 vertices per side and up to 8192 distinct edges. Collapse parallel edges to the first original ID. Require mutual pairs and an equal-size vertex cover before returning a result. Perfect matching covers the smaller side."},
                {"parameters", json::object{{"objective", json::object{{"const", "maximum_cardinality"}}},
                                            {"weight_mode", json::object{{"const", "unweighted"}}},
                                            {"solution_quality", json::object{{"const", "exact"}}}}}}}});
      if(id=="neighbors" || id=="triangle-counting" || id=="bipartite-matching") {
        const auto name=id=="neighbors"?"libcugraph-k-hop":id=="triangle-counting"?"libcugraph-per-edge-triangle":"libcugraph-hungarian";
        auto b=extension_backend(name,"exact");b["compiled"]=cugraph_cpp_compiled() && cugraph_extension_compiled();
        // Keep automatic fallback for costs and assignments outside hungarian-cuda's domain.
        if (id == "bipartite-matching") b["explicit_backend_required"] = true;
        b["limits"]=json::object{{"scope",id=="neighbors"?"hops=1 only; filtered out/in/both normalization; <=2048 vertices/65536 edges":id=="triangle-counting"?"count mode with per-edge support; simple undirected normalization; <=2048 vertices/65536 edges":"Complete balanced bipartite1..64 per side; exact minimum_cost perfect assignment; integer costs[-10000,10000]"}};
        backends.push_back(b);
      }
      if(id=="neighborhood-sampling") {auto b=extension_backend("libcugraph-temporal","stochastic");b["limits"]=json::object{{"scope","Directed simple loop-free, one seed/one hop, uniform without replacement, explicit inclusive int32-second cutoff; preserves original edge IDs; <=2048 vertices/65536 edges"}};backends.push_back(b);}
      if (id == "overlapping-communities") {
        metadata["quality"] = "parameter_dependent";
        auto& options = metadata.at("parameters").as_object();
        options.at("k").as_object()["minimum"] = 2;
        options.at("k").as_object()["description"] = "Required only for clique percolation.";
        options.at("community_count").as_object()["maximum"] = 32;
        options.at("community_count").as_object()["description"] = "Required number of BigCLAM factors, at most the number of vertices.";
        backends.front().as_object()["quality"] = "exact";
        backends.push_back(json::object{{"id", "snap"}, {"device", "cpu"}, {"compiled", snap_compiled()},
            {"runtime", "native"}, {"language", "C++"}, {"library", "SNAP BigCLAM"},
            {"quality", "learned_estimate"}, {"source", "https://github.com/snap-stanford/snap"},
            {"source_commit", "6924a035aabd1ce0a547b94e995e142f29eb5040"}, {"license", "BSD-3-Clause"},
            {"limits", json::object{{"scope", "Explicit bigclam. 3..512 vertices and at most 10000 edges. 1..min(n,32) factors."}}}});
      }
      if (id == "hypergraph-partitioning")
        backends.push_back(json::object{{"id", "axoncuda"}, {"device", "gpu"},
            {"compiled", axoncuda_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "AxonCUDA"}, {"quality", "approximate"}, {"license", "MIT"},
            {"source", "https://github.com/EMJzero/AxonCUDA"},
            {"source_commit", graphmine_axoncuda::pin},
            {"limits", json::object{{"scope", "Explicit approximate connectivity_minus_one with unit weights and 2..16 nonempty parts. 8192..32768 vertices without isolates, 1..65536 nets of size 2..32, up to 262144 pins and 64 nets per vertex. Tolerance 0.01..0.25 in whole percentage points. Requires actual CUDA refinement after Mt-KaHyPar initialization. Reject skipped refinement, invalid partitions, metric disagreement or excess weight."},
                {"parameters", json::object{{"num_parts", json::object{{"minimum",2},{"maximum",16}}},
                    {"objective", json::object{{"choices",json::array{"connectivity_minus_one"}}}},
                    {"imbalance_tolerance", json::object{{"minimum",0.01},{"maximum",0.25}}},
                    {"solution_quality", json::object{{"choices",json::array{"approximate"}},{"requires_explicit_value",true}}}}}}}});
      if (id == "hypergraph-partitioning")
        backends.push_back(json::object{{"id", "ghypart"}, {"device", "gpu"},
            {"compiled", ghypart_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "gHyPart"}, {"quality", "approximate"}, {"license", "NOASSERTION"},
            {"source", "https://github.com/zlwu92/gHyPart_TACO"},
            {"source_commit", graphmine_ghypart::pin},
            {"limits", json::object{{"scope", "Explicit approximate GPU bipartitioning with gHyPart UVM. Even 8..4096 unit vertices, no isolates, 1..8192 unit nets, size 2..32 and at most 32768 pins. Tolerance 0..0.5. Cut-net equals connectivity minus one for two parts. Reject empty parts, cut disagreement and exact balance violations. No optimality or infeasibility guarantee."},
                {"parameters", json::object{{"num_parts", json::object{{"minimum",2},{"maximum",2}}},
                    {"objective", json::object{{"choices",json::array{"cut_net","connectivity_minus_one"}}}},
                    {"imbalance_tolerance", json::object{{"minimum",0},{"maximum",0.5}}},
                    {"solution_quality", json::object{{"choices",json::array{"approximate"}},{"requires_explicit_value",true}}}}}}}});
      if (id == "hypergraph-partitioning")
        backends.push_back(json::object{{"id", "fastpartitioner"}, {"device", "gpu"},
            {"compiled", fastpartitioner_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "FastPartitioner"}, {"quality", "approximate"}, {"license", "MIT"},
            {"source", "https://github.com/sparcityeu/FastPartitioner"},
            {"source_commit", graphmine_fastpartitioner::pin},
            {"limits", json::object{{"scope", "Explicit approximate cut_net refinement with unit weights, 2..32 nonempty parts, at most 4096 vertices, 8192 hyperedges, 32768 pins and 32 members per net. One serial GPU lane avoids conflicting in-place updates. One pass from an index round-robin labeling. Reject empty parts or exact balance violations. No optimality or infeasibility guarantee."},
                {"parameters", json::object{{"num_parts", json::object{{"minimum",2},{"maximum",32}}},
                    {"objective", json::object{{"choices",json::array{"cut_net"}}}},
                    {"solution_quality", json::object{{"choices",json::array{"approximate"}},{"requires_explicit_value",true}}}}}}}});
      if (id == "random-walks" || id == "neighborhood-sampling") {
        const bool walk = id == "random-walks";
        json::object supported;
        if (walk) {
          supported["length"] = json::object{{"minimum", 1}, {"maximum", 64}};
          supported["walk_model"] = json::object{{"choices", json::array{"uniform", "weighted"}}};
        } else {
          supported["replacement"] = json::object{{"choices", json::array{true}}, {"requires_explicit_value", true}};
        }
        backends.push_back(json::object{{"id", "skywalker"}, {"device", "gpu"},
            {"compiled", skywalker_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Skywalker"}, {"quality", "stochastic"}, {"license", "NOASSERTION"},
            {"source", "https://github.com/sjtu-SAIL-lab/Skywalker"},
            {"source_commit", graphmine_skywalker::pin}, {"limits", json::object{
                {"scope", walk ? "Explicit Skywalker offline alias walks. Uniform or weighted, 1..64 transitions. Preserve repeats, loops, directed sinks and exact parallel-weight sums. Uniform collapses parallel neighbors. At most 4096 vertices, 4096 starts and 32 positive choices per row. Require degree times each probability to be a multiple of 1/65536 with at most one value below one and one above. Check exact table mass before finite-precision CUDA draws. Seed selects one of 4096 thread offsets. Reject upper-endpoint draws."
                               : "Explicit Skywalker offline alias sampling. One fanout 1..64, replacement=true, uniform or weighted. Optional time cutoff. Every seed needs positive eligible mass. No per-type fanouts. Retain loops and parallel edge IDs. At most 4096 vertices, 4096 starts and 32 positive choices per row. Require degree times each probability to be a multiple of 1/65536 with at most one value below one and one above. Check exact table mass before finite-precision CUDA draws. Seed selects one of 4096 thread offsets. Reject upper-endpoint draws."},
                {"parameters", supported}}}});
      }
      if (id == "random-walks" || id == "neighborhood-sampling") {
        const bool walk = id == "random-walks";
        json::object supported;
        if (walk) {
          supported["length"] = json::object{{"minimum", 1}, {"maximum", 64}};
          supported["walk_model"] = json::object{{"choices", json::array{"uniform", "weighted"}}};
        } else {
          supported["replacement"] = json::object{{"choices", json::array{true}}, {"requires_explicit_value", true}};
        }
        backends.push_back(json::object{{"id", "c-saw"}, {"device", "gpu"},
            {"compiled", csaw_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "C-SAW"}, {"quality", "stochastic"}, {"license", "NOASSERTION"},
            {"source", "https://github.com/concept-inversion/C-SAW"},
            {"source_commit", graphmine_csaw::pin}, {"limits", json::object{
                {"scope", walk ? "Explicit C-SAW single-frontier random walks. Uniform or weighted, 1..64 transitions. Retain loops, collapse parallel neighbors for uniform or sum parallel weights for weighted. Preserve repeated starts and stop at sinks. Up to 4096 vertices, 2000 starts and 16 positive choices per active row. Require one eligible arc overall. Each row is uniform or has probabilities in units of 1/65536. Check the original cache lookup at every cumulative boundary before float32 CUDA draws."
                               : "Explicit C-SAW one-hop sampling with replacement and one fanout of 1..64. Uniform or weighted with optional inclusive time cutoff. Each seed needs at least one eligible choice. Preserve edge IDs and loops. No per-type fanouts. Up to 4096 vertices, 2000 starts and 16 positive choices per active row. Require one eligible arc overall. Each row is uniform or has probabilities in units of 1/65536. Check the original cache lookup at every cumulative boundary before float32 CUDA draws."},
                {"parameters", supported}}}});
      }
      if (id == "random-walks" || id == "neighborhood-sampling") {
        const bool walk = id == "random-walks";
        json::object supported;
        if (walk) {
          supported["length"] = json::object{{"minimum", 1}, {"maximum", 100}};
          supported["walk_model"] = json::object{{"choices", json::array{"uniform", "weighted"}}};
        } else {
          supported["sampling_model"] = json::object{{"choices", json::array{"uniform"}}};
          supported["replacement"] = json::object{{"choices", json::array{true}}, {"requires_explicit_value", true}};
        }
        backends.push_back(json::object{{"id", "nextdoor"}, {"device", "gpu"},
            {"compiled", nextdoor_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "NextDoor"}, {"quality", "stochastic"}, {"license", "NOASSERTION"},
            {"source", "https://github.com/plasma-umass/NextDoor"},
            {"source_commit", graphmine_nextdoor::pin}, {"limits", json::object{
                {"scope", walk ? "Explicit NextDoor DeepWalk. Uniform or weighted walks of 1..100 transitions. Collapse parallel neighbors for uniform walks or sum weights for weighted walks. Positive sums must be representable in float32 between 1/65536 and 65536. Preserve repeats and sinks. At most 4096 vertices, 4096 starts and 128 eligible choices per active row. At least one eligible arc. Seed selects one of 65536 original CUDA stream offsets. Finite-precision draws."
                               : "Explicit NextDoor K-hop. Uniform first hop with replacement, return a prefix of 1..25 of the 25 draws per seed. Optional inclusive time cutoff. Require an eligible outgoing edge at every seed. No per-type fanouts. Preserve loops and parallel edge identities. At most 4096 vertices, 4096 starts and 128 eligible choices per active row. At least one eligible arc. Seed selects one of 65536 original CUDA stream offsets. Finite-precision draws."},
                {"parameters", supported}}}});
      }
      if (id == "maximal-cliques" || id == "quasi-cliques") {
        const bool mce = id == "maximal-cliques";
        auto solver = fork_backend(mce ? "gthinker-mce" : "quickplus");
#if !defined(GRAPHMINE_GTHINKER_ENUMERATION)
        solver["compiled"] = false;
#endif
        solver["source"] = "git@github.com:yanlab19870714/cugraph-gthinker.git";
        solver["limits"] = json::object{{"scope", mce
            ? "Explicit hybrid CPU and GPU enumeration on the undirected simple projection of at most 24 vertices. Read original vertex batches and check membership equality against bounded native enumeration before applying the result limit. Worker scheduling can assign all nontrivial results to one processor."
            : "Explicit Quick+ GPU search on at most 16 vertices. Require gamma in [0.5,1], maximal_only=true, minimum_size>=2 and no restrictive upper bound. Reject threshold rounding differences and incomplete filtering. Verify all memberships with bounded exact enumeration."}};
        backends.push_back(std::move(solver));
      }
      if (id == "maximal-bicliques")
        backends.push_back(json::object{{"id", "mbe-gpu-bitset"}, {"device", "gpu"},
            {"compiled", mbe_gpu_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "MBE-GPU"}, {"quality", "exact"}, {"license", "NOASSERTION"},
            {"source", "https://github.com/fhxu00/MBE-GPU"},
            {"source_commit", graphmine_mbe_gpu::pin},
            {"limits", json::object{{"scope", "Explicit GPU bitmap enumeration on an undirected bipartite graph. After removing loops, duplicate edges and isolated vertices, at most 16 vertices on the smaller side and 128 on the larger. Both partitions may be supplied or inferred from side attributes. Minimum sizes and result limits apply after enumeration. Full membership and two-sided closure checks."}}}});
      if (id == "weighted-matching")
        backends.push_back(json::object{{"id", "suitor"}, {"device", "cpu"},
            {"compiled", suitor_compiled()}, {"runtime", "native"}, {"language", "C++"},
            {"library", "ECP-ExaGraph bMatching"}, {"quality", "approximate"},
            {"source", "https://github.com/ECP-ExaGraph/bMatching"}, {"license", "BSD-3-Clause"},
            {"source_commit", graphmine_suitor::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit approximate matching with original bSuitorBPQD on one CPU thread, b=1 at every vertex. Undirected, 2..4096 vertices and 1..65536 simple edges. Drop loops, keep the heaviest parallel weight and omit zero offers. Positive integer ranks preserve comparisons and ties. Verify mutual partners, original weights and a half-approximation certificate on every result."},
                {"parameters", json::object{{"solution_quality", json::object{
                  {"choices", json::array{"approximate"}}, {"requires_explicit_value", true}}}}}}}});
      if (id == "weighted-matching")
        backends.push_back(json::object{{"id", "matchbox-suitor"}, {"device", "cpu"},
            {"compiled", matchbox_suitor_compiled()}, {"runtime", "native"}, {"language", "C/C++"},
            {"library", "PNNL MatchboxMT"}, {"quality", "approximate"},
            {"source", "https://github.com/ECP-ExaGraph/sumac"}, {"license", "GPL-2.0-or-later"},
            {"source_commit", graphmine_matchbox_suitor::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit CPU MatchboxMT serial Suitor. Select solution_quality=approximate on an undirected graph with 2..4096 vertices and 1..65536 simple edges. Drop loops and keep the heaviest parallel record. Rank positive weights in exact order with earlier retained input positions winning ties. Zero offers are ignored. Require mutual partners and verify a half-approximation certificate in original weights."},
                {"parameters", json::object{{"solution_quality", json::object{
                  {"choices", json::array{"approximate"}}, {"requires_explicit_value", true}}}}}}}});
      if (id == "weighted-matching")
        backends.push_back(json::object{{"id", "bootcmatchg"}, {"device", "gpu"},
            {"compiled", bootcmatchg_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "BootCMatchG"}, {"quality", "approximate"}, {"license", "MIT"},
            {"source", "https://github.com/bootcmatch/BootCMatchG"},
            {"source_commit", graphmine_bootcmatchg::pin},
            {"limits", json::object{{"scope", "Explicit solution_quality=approximate on undirected weighted graphs. Up to 4096 vertices and 1..65536 simple edges. Keep the heaviest parallel edge and discard loops. Zero offers are ignored. Returned pairs must satisfy the original-edge half-approximation certificate. No optimality claim."}}}});
      if (id == "node-embedding")
        backends.push_back(json::object{{"id", "graphvite"}, {"device", "gpu"},
            {"compiled", graphvite_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "GraphVite"}, {"quality", "learned_estimate"},
            {"license", "Apache-2.0 AND BSD-3-Clause"},
            {"source", "https://github.com/DeepGraphLearning/graphvite"},
            {"source_commit", graphmine_graphvite::pin},
            {"limits", json::object{{"scope", "Explicit graphvite_sgns loss on an undirected graph. LINE, DeepWalk or node2vec. Two embedding tables with sampled diagnostics."}}}});
      if (id == "entity-resolution")
        backends.push_back(json::object{{"id", "hyperblocker"}, {"device", "gpu"},
            {"compiled", hyperblocker_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "HyperBlocker"}, {"quality", "exact"}, {"license", "LicenseRef-No-Redistribution-Grant"},
            {"source", "https://github.com/hsiaoko/HyperBlocker-VLDB2025"},
            {"source_commit", graphmine_hyperblocker::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit exact task=blocking on 1..256 records. Up to 16 rules of 1..16 eq predicates each. Scalar fields with at most 512 encoded bytes. Unicode normalization and missing optional fields use the native contract. Input edges are ignored. No resolution or clustering."},
                {"parameters", json::object{
                    {"task", json::object{{"choices", json::array{"blocking"}}}},
                    {"solution_quality", json::object{{"choices", json::array{"exact"}}}},
                    {"clustering_policy", json::object{{"choices", json::array{"connected_components"}}}}}}}}});
      if (id == "spectral-sparsification")
        backends.push_back(json::object{{"id", "dygrass"}, {"device", "gpu"},
            {"compiled", dygrass_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "dyGRASS"}, {"quality", "approximate"}, {"license", "MIT"},
            {"source", "https://github.com/Feng-Research/dyGRASS"},
            {"source_commit", graphmine_dygrass::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit GPU dynamic_updates on two connected undirected graphs with the same 3..64 vertex IDs. Supply a weighted initial sparsifier and 1..32 ordered insertions or deletions. Positive simple edges, weights in [0.0001,10000], fixed random_seed=0. Verify final all-direction spectral distortion numerically and enforce the edge budget. No fallback when a deletion walk misses."},
                {"parameters", json::object{
                    {"mode", json::object{{"choices", json::array{"dynamic_updates"}}}},
                    {"random_seed", json::object{{"choices", json::array{0}}}}}}}}});
      if (id == "subgraph-isomorphism")
        backends.push_back(json::object{{"id", "sgmgpu"}, {"device", "gpu"},
            {"compiled", sgmgpu_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "SubgraphMatchGPU"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/guowentian/SubgraphMatchGPU"},
            {"source_commit", graphmine_sgmgpu::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit GPU, simple undirected non-induced matching. Connected 2..6 vertex query, up to 64 host vertices and at most 65536 possible injections. No vertex or edge predicates. Full original GPSM device tuples, optional output limit and independent verification of all mappings."},
                {"parameters", json::object{{"induced", json::object{{"choices", json::array{false}}}}}}}}});
      if (id == "subgraph-isomorphism")
        backends.push_back(json::object{{"id", "egsm"}, {"device", "gpu"},
            {"compiled", egsm_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "EGSM"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/RapidsAtHKUST/EGSM"},
            {"source_commit", graphmine_egsm::pin}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit GPU, simple undirected non-induced matching. Connected 2..5 vertex query, up to 64 host vertices and at most 65536 possible injections. Unlabeled or one whole-query label/type equality on present strings. No edge predicates. Typed ordered mappings with optional result limit and complete native verification."},
                {"parameters", json::object{{"induced", json::object{{"choices", json::array{false}}}}}}}}});
      if (id == "group-steiner-tree")
        backends.push_back(json::object{{"id", "vlsi-steiner"}, {"device", "gpu"},
            {"compiled", vlsi_steiner_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "VLSI Steiner"}, {"quality", "approximate"},
            {"license", "LicenseRef-No-Redistribution-Grant"},
            {"source", "https://github.com/yosephbasileal/group-steiner-vlsi-routing-gpu"},
            {"source_commit", GM_VLSI_PIN}, {"explicit_backend_required", true},
            {"limits", json::object{{"scope", "Explicit approximate quality. Connected undirected graphs of 3..64 vertices, normalized positive integer edge weights up to 10000, and 2..16 disjoint demands, fewer than the number of vertices. Required vertices become singleton demands and satisfy their groups. Single-rank two-star heuristic with CUDA metric closure and original CPU Prim. No approximation ratio."},
                {"parameters", json::object{{"solution_quality", json::object{{"choices", json::array{"approximate"}}}}}}}}});
      if (id == "group-steiner-tree")
        backends.push_back(json::object{{"id", "gpusteiner"}, {"device", "gpu"},
            {"compiled", gpusteiner_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "gpuSteiner"}, {"quality", "approximate"},
            {"license", "MIT AND LicenseRef-IIIT-H-Educational"},
            {"source", "https://github.com/mrprajesh/gpuSteiner"},
            {"source_commit", graphmine_gpusteiner::pin},
            {"limits", json::object{{"scope", "Explicit approximate quality and singleton groups. 2..64 connected terminals and bounded positive integer weights. Educational use only."}}}});
      if (id == "biconnected-components")
        backends.push_back(json::object{{"id", "fast-bcc-on-gpus"}, {"device", "gpu"},
            {"compiled", fast_bcc_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Fast-BCC-Filter"}, {"quality", "exact"},
            {"license", "LicenseRef-No-Redistribution-Grant"},
            {"source", "https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs"},
            {"source_commit", graphmine_fast_bcc::pin},
            {"limits", json::object{{"scope", "Private research build. Undirected, 1..65536 vertices, 1..524288 normalized edges. Independent host verification."}}}});
      if (id == "widest-paths" || id == "graph-coarsening") {
        const char* scope = id == "widest-paths"
            ? "Explicit capacities. Up to 4096 vertices and 131072 normalized arcs."
            : "Supplied partition. Up to 1024 vertices and 32768 normalized edges with a 52-bit encoded total.";
        backends.push_back(json::object{{"id", "nvgraph"}, {"device", "gpu"},
            {"compiled", nvgraph_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "nvGRAPH"}, {"quality", "exact"}, {"license", "Apache-2.0"},
            {"source", "https://github.com/rapidsai/nvgraph"},
            {"source_commit", graphmine_nvgraph::pin},
            {"limits", json::object{{"scope", scope}}}});
      }
      if (id == "force-directed-layout")
        backends.push_back(json::object{{"id", "gpugraphlayout"}, {"device", "gpu"},
            {"compiled", gpu_layout_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "GPUGraphLayout"}, {"quality", "approximate"},
            {"license", "AGPL-3.0-only AND LicenseRef-Texas-State-Barnes-Hut"},
            {"source", "https://github.com/govertb/GPUGraphLayout"},
            {"source_commit", graphmine_gpu_layout::pin},
            {"limits", json::object{{"scope", "Research only. Explicit 2D unweighted ForceAtlas2 with Barnes-Hut and direct force verification."}}}});
      if(id=="force-directed-layout")backends.push_back(extension_backend("libcugraph-forceatlas2","approximate"));
      if(id=="edge-betweenness-centrality" || id=="community-quality-metrics")backends.push_back(extension_backend("libcugraph","exact"));
      if(id=="graph-generators" || id=="negative-edge-sampling")metadata["quality"]="approximate";
      if(id=="group-centrality") metadata["quality"]="approximate"; // Shared card also contains greedy Python modes.
      if(id=="community-detection") {
        backends.push_back(igraph_backend("igraph-greedy-modularity-clauset","approximate"));
        backends.push_back(igraph_backend("igraph-girvan-newman-edge","approximate"));
        backends.push_back(igraph_backend("igraph-walktrap","approximate"));
      }
      if(id=="motif-counting")backends.push_back(igraph_backend("igraph"));
      if (id == "structural-holes") {
        auto effective = igraph_backend("igraph-effective-size");
        effective["explicit_backend_required"] = true;
        effective["limits"] = json::object{{"scope", "Explicit igraph-effective-size with mode=effective_size on a simple undirected unweighted projection. Up to 4096 vertices and 32768 records. Discard loops, collapse parallel records and ignore weights. Derive exact effective size from original igraph degrees and adjacent triangle counts. Check each degree and local clustering coefficient. Null for isolates. No standalone igraph effective size function."},
            {"direction", "undirected"}, {"max_vertices", 4096}, {"max_edges", 32768},
            {"parameters", json::object{{"mode", json::object{{"choices", json::array{"effective_size"}}}},
                                        {"weight_mode", json::object{{"choices", json::array{"unweighted"}}}}}}};
        backends.push_back(std::move(effective));
      }
      if (id == "motif-counting")
        backends.push_back(json::object{{"id", "peregrine"}, {"device", "cpu"},
            {"compiled", peregrine_compiled()}, {"runtime", "native"}, {"language", "C++"},
            {"library", "Peregrine"}, {"quality", "exact"}, {"license", "GPL-3.0-only AND LGPL-3.0-only AND Apache-2.0"},
            {"source", "https://github.com/pdclab/peregrine"}, {"source_commit", graphmine_peregrine::pin},
            {"limits", json::object{{"scope", "Explicit undirected Peregrine with at most 48 non-isolated input vertices. Connected unlabelled motifs with 2..5 vertices. Drop loops and duplicate edges and ignore weights. Induced and non-induced, unique image-edge classes or all embeddings. Count fully, listing at most 65536 mappings per motif."}, {"parameters", json::object{
              {"allow_disconnected_triads", json::object{{"choices", json::array{false}}}}}}}}});
      if(id=="pagerank" || id=="seeded-local-community")backends.push_back(networkit_backend("networkit",id=="seeded-local-community"?"approximate":"exact"));
      if(id=="single-source-shortest-paths") {backends.push_back(networkit_backend("networkit-astar","exact"));backends.push_back(networkit_backend("networkit-bidirectional-dijkstra","exact"));}
      if (id == "maximum-cut") metadata["quality"] = "approximate";
      if(id=="effective-diameter")metadata["quality"]="approximate";
      if(id=="k-core") backends.push_back(networkit_backend("networkit","exact"));
      if (id == "current-flow-centrality") {
        auto current = networkit_backend("networkit-current-flow", "exact");
        current["explicit_backend_required"] = true;
        current["limits"] = json::object{{"scope", "Explicit networkit-current-flow for betweenness on connected undirected graphs with 3..32 vertices and at most 8192 edge records. Drop loops, sum parallel positive conductances and require normalized conductances in [1e-6,1e6]. Unit conductance per record in unweighted mode. NetworKit LAMG and weighted incidence products supply the currents. Half the absolute incident sum, excluding both endpoints, per unordered pair. Optional normalization by (n-1)(n-2)/2. Reject any absolute error certificate above 1e-6. A derived statistic from original NetworKit solvers."},
            {"threads", 1}, {"max_vertices", 32}, {"max_edges", 8192}, {"parameters", json::object{
                {"mode", json::object{{"choices", json::array{"betweenness"}}}}}}};
        backends.push_back(std::move(current));
      }
      if (id == "resistance-distance") {
        auto kemeny = networkit_backend("networkit-kemeny", "exact");
        kemeny["explicit_backend_required"] = true;
        kemeny["limits"] = json::object{{"scope", "Explicit networkit-kemeny with mode=kemeny and no pairs on a connected undirected graph with 2..32 vertices. Drop loops and sum positive parallel conductances in binary64. Merged conductances in [1e-6,1e6]. Stationary weighting of pairwise commute times from NetworKit LAMG with a requested relative residual of 1e-14, with an exact residual check and absolute error at most 1e-6 for the normalized input. No standalone upstream Kemeny routine."},
            {"max_vertices", 32}, {"parameters", json::object{
              {"mode", json::object{{"const", "kemeny"}}}, {"pairs", json::object{{"const", nullptr}}}}}};
        backends.push_back(std::move(kemeny));
      }
      if (id == "betweenness-centrality") {
        auto kadabra = networkit_backend("networkit-kadabra", "approximate");
        kadabra["explicit_backend_required"] = true;
        kadabra["limits"] = json::object{{"scope", "Explicit networkit-kadabra on simple undirected unweighted topology with 4..64 vertices, connected, noncomplete and one shortest path per vertex pair. Drop loops and collapse parallel edges. Adaptive pair samples with original error 0.005 and delta 0.01. Report only estimates within 0.01 normalized absolute error at every vertex against original all-source Brandes. No confidence or speed guarantee. Use the separate networkit-sampled-betweenness backend for fixed sample sizes."}};
        backends.push_back(std::move(kadabra));
        auto sampled = networkit_backend("networkit-sampled-betweenness", "approximate");
        sampled["explicit_backend_required"] = true;
        sampled["limits"] = json::object{{"scope", "Explicit networkit-sampled-betweenness with sampling_method=standard, unweighted paths on 3..64 directed or undirected vertices, at most 8192 input records and 2..n sampled sources. Drop loops, collapse parallels and ignore weights. NetworKit samples without replacement. Two original Betweenness runs isolate those source contributions by adding one incoming-free copy per draw. Report the typed source IDs. Check scaled estimates within absolute 1e-9 of exact arithmetic for those sources. No bound against all-source scores or speed guarantee. With k=n return numerical all-source scores."},
            {"threads", 1}, {"max_vertices", 64}, {"max_edges", 8192}, {"parameters", json::object{
                {"sampling_method", json::object{{"choices", json::array{"standard"}}}},
                {"sample_size", json::object{{"minimum", 2}, {"maximum", 64}, {"nullable", false}}},
                {"normalization", json::object{{"choices", json::array{"standard"}}}},
                {"weight_mode", json::object{{"choices", json::array{"unweighted"}}}},
                {"sources", json::object{{"const", nullptr}}}, {"targets", json::object{{"const", nullptr}}}}}};
        backends.push_back(std::move(sampled));
      }
      if(id=="betweenness-centrality") backends.push_back(networkit_backend("networkit-brandes-betweenness","exact"));
      if(id=="community-detection") backends.push_back(networkit_backend("networkit-louvain-leiden-networkit","approximate"));
      if(id=="many-source-shortest-paths") { backends.push_back(boost_backend("boost-johnson-s-all")); backends.push_back(boost_backend("boost-floyd-warshall")); }
      if(id=="single-source-shortest-paths") backends.push_back(boost_backend("boost-bidirectional-dijkstra-point"));
      if (id == "connected-components")
        backends.push_back(json::object{{"id", "ecl-cc"}, {"device", "gpu"},
            {"compiled", ecl_cc_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "ECL-CC"}, {"quality", "exact"}, {"license", "BSD-3-Clause"},
            {"source", "https://userweb.cs.txstate.edu/~burtscher/research/ECL-CC/"},
            {"source_commit", graphmine_ecl::cc_pin},
            {"limits", json::object{{"scope", "Explicit weak connectivity on the undirected projection, up to 1000000 vertices and 8000000 normalized arcs. Connected groups and edge coverage checked."}}}});
      if (id == "minimum-vertex-cover") {
        const auto add_cover = [&](const char* name, const char* library, const char* license,
                                   const char* source, const char* pin, bool compiled) {
          backends.push_back(json::object{{"id", name}, {"device", "gpu"}, {"compiled", compiled},
              {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", library},
              {"quality", "exact"}, {"license", license}, {"source", source}, {"source_commit", pin},
              {"limits", json::object{{"scope", "Explicit single-GPU local-stack branch and bound. Exact optimum and decision against k via the optimum. Undirected 1..32 vertices, no loops, collapse duplicate edges and ignore weights. Two blocks with one lane each at initial depth one. Restore a cover through residual GPU calls and verify its optimality with the bounded native complement search."}}}});
        };
        add_cover("component-mvc", "Component-aware MVC", "MIT",
                  "https://github.com/HusseinAmro/component-aware-vertex-cover-gpu",
                  graphmine_gpu_cover::component_pin, component_mvc_compiled());
        add_cover("parallel-mvc", "Parallel MVC", "NOASSERTION",
                  "https://github.com/pky00/Parallel-Vertex-Cover-Algorithms-on-GPUs",
                  graphmine_gpu_cover::parallel_pin, parallel_mvc_compiled());
      }
      if (id == "maximal-independent-set" || id == "spanning-tree-forest") {
        const bool mis = id == "maximal-independent-set";
        json::object limits{{"scope", mis ? "Explicit single-lane CUDA research run. Undirected input with 1..4096 vertices and up to 65536 normalized arcs. Drop loops and collapse duplicate edges. Ignore weights and use fixed upstream xorshift priorities. Verify maximality including isolates. No maximum-cardinality claim." : "Explicit single-lane CUDA research run. Undirected input with 1..4096 vertices and up to 65536 normalized arcs. Drop loops and collapse duplicate edges. Require a non-loop edge. Rank finite binary64 weights with endpoint tie breaking for minimum or maximum, retaining the better parallel edge. Check all selected original edges and the cycle property."}};
        if (mis)
          limits["parameters"] = json::object{{"random_seed", json::object{{"choices", json::array{nullptr}}}}};
        backends.push_back(json::object{{"id", mis ? "galois-mis" : "galois-mst"}, {"device", "gpu"},
            {"compiled", galois_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Galois"}, {"quality", "exact"}, {"license", "BSD-3-Clause"},
            {"source", "https://github.com/IntelligentSoftwareSystems/Galois"},
            {"source_commit", graphmine_galois::pin}, {"limits", limits}});
      }
      if (id == "maximal-independent-set")
        backends.push_back(json::object{{"id", "mg-mis"}, {"device", "gpu"},
            {"compiled", mg_mis_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "MG-MIS"}, {"quality", "exact"}, {"license", "BSD-3-Clause"},
            {"source", "https://github.com/burtscher/MG-MIS"},
            {"source_commit", graphmine_mg_mis::pin},
            {"limits", json::object{{"scope", "Explicit MG-MIS single-device execution on undirected graphs with 1..1000000 vertices and at most 8000000 normalized arcs. Drop loops, ignore weights and collapse duplicate edges. Use original hash priorities without a user seed. Verify independence and maximality including isolates. No maximum-cardinality or multi-GPU claim."},
                {"parameters", json::object{{"random_seed", json::object{{"choices", json::array{nullptr}}}}}}}}});
      if (id == "maximal-independent-set")
        backends.push_back(json::object{{"id", "ecl-mis"}, {"device", "gpu"},
            {"compiled", ecl_mis_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "ECL-MIS"}, {"quality", "exact"}, {"license", "LicenseRef-Texas-State-ECL-MIS"},
            {"source", "https://userweb.cs.txstate.edu/~mb92/research/ECL-MIS/"},
            {"source_commit", graphmine_ecl::mis_pin},
            {"limits", json::object{{"scope", "Explicit undirected maximal independent set, at most 256 vertices. Original degree-based priorities. No random seed and no maximum-cardinality guarantee. Independence and maximality checked."}}}});
      if (id == "signed-balance")
        backends.push_back(json::object{{"id", "graphbplus"}, {"device", "gpu"},
            {"compiled", graphbplus_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "graphB+"}, {"quality", "approximate"}, {"license", "BSD-3-Clause"},
            {"source", "https://github.com/burtscher/graphBplus"},
            {"source_commit", "85dc76604835484d9cbc0f12b243c9c290737e75"},
            {"limits", json::object{{"scope", "One original GPU tree with checked edge signs and spanning certificate. Exact balance decision or explicit approximate frustration with additive gap bound. Undirected input, 2..1024 vertices, at most 65536 normalized edges."}}}});
      if (id == "signed-balance")
        backends.push_back(json::object{{"id", "ecl-sgb"}, {"device", "gpu"},
            {"compiled", ecl_sgb_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "ECL-SGB"}, {"quality", "approximate"}, {"license", "BSD-3-Clause"},
            {"source", "https://github.com/burtscher/ECL-SGB"},
            {"source_commit", "230b2e8b7e82a39e7e627424a77ae724f7f8a92c"},
            {"limits", json::object{{"scope", "One original GPU tree with checked edge signs and spanning certificate. Exact balance decision or explicit approximate frustration with additive gap bound. Undirected input, 2..1024 vertices, at most 65536 normalized edges."}}}});
      if (id == "single-graph-frequent-subgraphs") {
        for (auto key : {graphmine_graphminer::scalable, graphmine_graphminer::pangolin})
          backends.push_back(json::object{{"id", key}, {"device", "gpu"},
              {"compiled", graphminer_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
              {"library", "GraphMiner"}, {"quality", "exact"}, {"license", "MIT"},
              {"source", "https://github.com/chenxuhao/GraphMiner"}, {"source_commit", graphmine_graphminer::pin},
              {"explicit_backend_required", true},
              {"limits", json::object{{"scope", "Explicit minimum-image GPU mining. 2..64 undirected vertices, 1..256 normalized edges and at most six distinct string labels or types. Include single vertices, edges and non-induced wedges. Use max_pattern_edges 1 or 2. Induced mode requires maximum 1. Reject loops. Optional parallel collapse, canonical patterns and typed host image sets."},
                  {"min_vertices", 2}, {"max_vertices", 64}, {"max_normalized_edges", 256}, {"max_vertex_labels", 6},
                  {"parameters", json::object{{"max_pattern_edges", json::object{{"choices", json::array{1, 2}}}}}}}}});
      }
      if (id == "graphlet-counting") {
        for (auto key : {graphmine_graphminer::scalable, graphmine_graphminer::pangolin})
          backends.push_back(json::object{{"id", key}, {"device", "gpu"},
              {"compiled", graphminer_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
              {"library", "GraphMiner"}, {"quality", "exact"}, {"license", "MIT"},
              {"source", "https://github.com/chenxuhao/GraphMiner"},
              {"source_commit", graphmine_graphminer::pin},
              {"limits", json::object{{"scope", "Explicit GPU selection. Connected induced graphlet counts on undirected graphs through 256 vertices, sizes three and four. Drop loops and collapse parallel edges. No instances or vertex orbits."}}}});
      }
      if (id == "many-source-shortest-paths") {
        backends.push_back(json::object{{"id", "cuda-floyd-warshall"}, {"device", "gpu"},
            {"compiled", cuda_floyd_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "cuda-floyd_warshall"}, {"quality", "exact"}, {"license", "MIT"},
            {"source", "https://github.com/MTB90/cuda-floyd_warshall"},
            {"source_commit", graphmine_cuda_floyd::pin},
            {"limits", json::object{{"scope", "Explicit GPU selection. Blocked matrix with 1..512 vertices. Unit or nonnegative integer costs with n*max_cost < 2^29. Requested rows certified before destination filtering."}}}});
      }
      static const std::map<std::string, std::pair<std::string, std::string>> hornet_profiles{
          {"k-core", {"exact", "Explicit GPU selection. Undirected core mode with 2..256 vertices and at least one nonloop edge. Collapse parallel edges, ignore weights, retain isolates. Supports requested_k. Verify every core number with the GPU removal order and neighbor counts."}},
          {"breadth-first-search", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Atomic top-down BFS with one source. Edge inequalities and tight predecessors checked."}},
          {"single-source-shortest-paths", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Positive integral weights with n*n*max_cost <= 262144. Isolated worklist padding. Edge bounds and tight predecessors checked."}},
          {"connected-components", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Weak connectivity only. At most 30 vertices. Isolated worklist padding, labels checked for connected groups and edge coverage."}},
          {"betweenness-centrality", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Unweighted, all sources, at most 64 vertices. Sum double-precision upstream dependencies from one-way entry vertices. No sampling."}},
          {"triangle-counting", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Undirected count mode. Sum intersection bins and divide by six. No per-vertex attribution."}},
      };
      if (const auto profile = hornet_profiles.find(id); profile != hornet_profiles.end()) {
        const auto& [quality, scope] = profile->second;
        backends.push_back(json::object{{"id", "hornet"}, {"device", "gpu"}, {"compiled", hornet_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "Hornet"}, {"quality", quality},
            {"license", "BSD-3-Clause"}, {"source", "https://github.com/hornet-gt/hornet"},
            {"source_commit", graphmine_hornet::pin}, {"limits", json::object{{"scope", scope}}}});
        if (id == "k-core") {
          auto& profile = backends.back().as_object();
          profile["explicit_backend_required"] = true;
          profile.at("limits").as_object()["parameters"] =
              json::object{{"mode", json::object{{"choices", json::array{"core"}}}}};
        }
      }
      static const std::map<std::string, std::pair<std::string, std::string>> gardenia_profiles{
          {"spanning-tree-forest", {"exact", "Explicit GPU selection. Minimum or maximum spanning forest on 2..256 undirected vertices with at least one nonloop edge. Preserve finite binary64 priorities and break ties by endpoint indices. Retain isolates, drop loops, collapse parallel edges to objective-best cost. One CUDA block. Verify every selected and omitted edge."}},
          {"breadth-first-search", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. One source, worklist BFS with certified levels and tight predecessors."}},
          {"single-source-shortest-paths", {"exact", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Bellman-Ford with positive integer costs, n*max_cost < 1000000000. Edge bounds and tight predecessors checked."}},
          {"vertex-coloring", {"approximate", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. Undirected distance 1, maximum degree 127, worklist first-fit and conflict resolution. No seed or minimum-color guarantee."}},
      };
      if (const auto profile = gardenia_profiles.find(id); profile != gardenia_profiles.end()) {
        const auto& [quality, scope] = profile->second;
        backends.push_back(json::object{{"id", "gardenia"}, {"device", "gpu"}, {"compiled", gardenia_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "GARDENIA"}, {"quality", quality},
            {"license", "MIT"}, {"source", "https://github.com/chenxuhao/gardenia"},
            {"source_commit", graphmine_gardenia::pin}, {"limits", json::object{{"scope", scope}}}});
        if (id == "spanning-tree-forest") {
          auto& profile = backends.back().as_object();
          profile["explicit_backend_required"] = true;
          profile.at("limits").as_object()["parameters"] =
              json::object{{"objective", json::object{{"choices", json::array{"minimum", "maximum"}}}}};
        }
      }
      static const std::map<std::string, std::pair<std::string, std::string>> graphblast_profiles{
          {"breadth-first-search", {"exact", "Single source, directed or undirected. Verified levels and tight predecessors."}},
          {"single-source-shortest-paths", {"exact", "Positive integral costs, n*max_cost <= 2^24. Tight incoming witnesses and edge bounds."}},
          {"connected-components", {"exact", "Weak connectivity, checked on the undirected projection."}},
          {"personalized-pagerank", {"approximate", "One seed, undirected simple unweighted topology without isolates. Restart in (0,1), tolerance >= 1e-6, <=100000 iterations. Checked mass and fixed-point residual."}},
          {"triangle-counting", {"exact", "Undirected count only, original lower-triangle preparation."}},
          {"maximal-independent-set", {"exact", "Undirected, nonnegative int32 seed. Verified maximality and independence."}},
          {"vertex-coloring", {"approximate", "Undirected distance-1 coloring, nonnegative int32 seed. Verified proper coloring."}},
      };
      if (id == "seeded-local-community")
        backends.push_back(json::object{{"id", "graphblast"}, {"device", "gpu"}, {"compiled", graphblast_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "GraphBLAST"},
            {"quality", "approximate"}, {"explicit_backend_required", true},
            {"license", "Apache-2.0"}, {"source", "https://github.com/gunrock/graphblast"},
            {"source_commit", graphmine_graphblast::pin},
            {"limits", json::object{{"scope", "Explicit composite profile. Original GPU diffusion and the existing GraphMine CPU conductance sweep with a volume cap. One required seed on 2..2048 undirected vertices, up to 65536 unit edges and no loops, parallel edges or isolates. Damping alpha in (0,1) and at most 100000 iterations. No standalone upstream community solver. Required tolerance of at least 1e-6 for float32 diffusion."}}}});
      if (const auto profile = graphblast_profiles.find(id); profile != graphblast_profiles.end()) {
        const auto& [quality, scope] = profile->second;
        backends.push_back(json::object{{"id", "graphblast"}, {"device", "gpu"}, {"compiled", graphblast_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "GraphBLAST"}, {"quality", quality},
            {"license", "Apache-2.0"}, {"source", "https://github.com/gunrock/graphblast"},
            {"source_commit", graphmine_graphblast::pin},
            {"limits", json::object{{"scope", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. " + scope}}}});
      }
      static const std::map<std::string, std::pair<std::string, std::string>> ortools_profiles{
          {"traveling-salesperson", {"approximate", "Explicit CPU selection. 2..128 connected undirected vertices, nonnegative integer lengths <=1000000. Metric closure, expanded walks. 2-opt uses greedy descent. Guided local search uses a 150 ms time limit. No optimality claim."}},
          {"min-cost-flow", {"exact", "Explicit CPU selection. 1..4096 vertices, <=65536 simple directed arcs, absolute costs, demands and capacities <=1000000, sum(capacity * abs(cost)) < 2^50. Cost scaling only."}},
          {"bipartite-matching", {"exact", "Explicit CPU selection. Complete balanced bipartite graphs, 1..128 vertices per side. Exact perfect matching with integral weights in [-1000000,1000000]. Hungarian algorithm only."}}};
      if (const auto profile = ortools_profiles.find(id); profile != ortools_profiles.end()) {
        const auto& [quality, scope] = profile->second;
        backends.push_back(json::object{{"id", "ortools"}, {"device", "cpu"}, {"compiled", ortools_compiled()},
            {"runtime", "native"}, {"language", "C++"}, {"library", "OR-Tools"}, {"quality", quality},
            {"license", "Apache-2.0"}, {"source", "https://github.com/google/or-tools"},
            {"source_commit", graphmine_ortools::pin}, {"limits", json::object{{"scope", scope}}}});
        if (id == "traveling-salesperson") metadata["quality"] = "approximate";
      }
      if (id == "connected-components" || id == "salsa") {
        const bool rank = id == "salsa";
        if (rank) metadata["quality"] = "numerical";
        const auto* rev = rank ? graphmine_gunrock_legacy::salsa_pin : graphmine_gunrock_legacy::cc_pin;
        const auto* scope = rank ? "Explicit GPU selection. SALSA with uniform active roles, double precision. 2..128 vertices, n..4096 normalized arcs, 1..4096 iterations. L1 stationary error per role from 1e-12 through 1e-5."
                                 : "Explicit GPU selection. Weak connectivity only. 2..2048 vertices and 1..131072 normalized symmetric arcs. Original filtered hooking and pointer jumping. Every component is checked.";
        backends.push_back(json::object{{"id", "gunrock-legacy"}, {"device", "gpu"},
            {"compiled", gunrock_legacy_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "Gunrock"}, {"quality", "exact"}, {"license", "Apache-2.0"},
            {"source", "https://github.com/gunrock/gunrock"}, {"source_commit", rev},
            {"limits", json::object{{"scope", scope}}}});
      }
      static const std::map<std::string, std::pair<std::string, std::string>> gunrock_profiles{
          {"breadth-first-search", {"exact", "One source. Directed or undirected, verified levels, optional predecessors and depth limit."}},
          {"single-source-shortest-paths", {"exact", "Positive integral lengths with n*max_cost < 2^53. Verified tight predecessors and edge bounds."}},
          {"spanning-tree-forest", {"exact", "Connected simple projection, integral weights up to 1000000 in magnitude. Original selected CSR edges. Minimum or maximum via sign change."}},
          {"k-core", {"exact", "Core numbers and optional requested_k on undirected simple topology. Isolates retained."}},
          {"betweenness-centrality", {"exact", "Unweighted all-source Brandes up to 96 vertices. Float64 accumulation, directed or undirected normalization and no endpoints."}},
          {"pagerank", {"exact", "Float64 scores, float32 dangling sum and stopping statistic. Unit-mass scaling after a raw drift check. Positive damping below 1, tolerance >= 1e-12, nonzero weights in [1e-12,1e12]. Checked residual and mass."}},
          {"personalized-pagerank", {"approximate", "One seed, unit transitions, positive outdegree and restart in (0,1). Checked mass and residual, tolerance >= 1e-12."}},
          {"triangle-counting", {"exact", "Undirected count only. Upstream enactor with full vertex input, per-vertex counts and verified incidence sum."}},
          {"vertex-coloring", {"approximate", "Undirected distance 1 with original deterministic Thrust priorities. No seed argument. Verified proper coloring."}},
          {"graph-geolocation", {"approximate", "Explicit gunrock_spatial_median, fixed seeds, undirected unit strengths and no adjacent unknowns. Iteration controls 1..1000. No convergence claim."}},
      };
      if (id == "seeded-local-community")
        backends.push_back(json::object{{"id", "gunrock"}, {"device", "gpu"}, {"compiled", gunrock_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "Gunrock"},
            {"quality", "approximate"}, {"explicit_backend_required", true},
            {"license", "Apache-2.0"}, {"source", "https://github.com/gunrock/gunrock"},
            {"source_commit", graphmine_gunrock::pin},
            {"limits", json::object{{"scope", "Explicit composite profile. Original GPU diffusion and the existing GraphMine CPU conductance sweep with a volume cap. One required seed on 2..2048 undirected vertices, up to 65536 unit edges and no loops, parallel edges or isolates. Damping alpha in (0,1) and at most 100000 iterations. No standalone upstream community solver. Tolerance of at least 1e-12 for float64 diffusion."}}}});
      if (const auto profile = gunrock_profiles.find(id); profile != gunrock_profiles.end()) {
        const auto& [quality, scope] = profile->second;
        backends.push_back(json::object{{"id", "gunrock"}, {"device", "gpu"}, {"compiled", gunrock_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "Gunrock"}, {"quality", quality},
            {"license", "Apache-2.0"}, {"source", "https://github.com/gunrock/gunrock"},
            {"source_commit", graphmine_gunrock::pin},
            {"limits", json::object{{"scope", "Explicit GPU selection. 2..2048 vertices and 1..131072 normalized arcs. " + scope}}}});
      }
      if(id=="force-directed-layout") { auto b=boost_backend("boost");b["quality"]="approximate";backends.push_back(b); }
      if(id=="subgraph-isomorphism" || id=="bounded-paths-cycles" || id=="bipartite-matching") backends.push_back(boost_backend("boost"));
      if (id == "max-flow-min-cut")
        backends.push_back(json::object{{"id", "wbpr"}, {"device", "gpu"},
            {"compiled", wbpr_compiled()}, {"runtime", "native"}, {"language", "CUDA/C++"},
            {"library", "WBPR"}, {"quality", "exact"}, {"license", "GPL-3.0-only"},
            {"source", "https://github.com/NTUDDSNLab/WBPR"},
            {"source_commit", graphmine_wbpr::pin},
            {"limits", json::object{{"scope", "Explicit WBPR reversed-CSR warp-based push-relabel. Up to 128 vertices and 4096 directed arcs after parallel aggregation and loop removal. Nonnegative integral capacities, total normalized arc capacity at most 1e9 and each vertex limit at most 1e9. One cooperative warp. Recover only positive preflow paths carrying the reported sink value and certify the mixed cut with exact arithmetic."}}}});
      if (id == "negative-cycles-min-mean-cycle") {
        for (auto name : {"lemon-karp-mmc", "lemon-howard-mmc"}) {
          auto b = lemon_extension_backend(name, "Global minimum-mean cycle with a closed witness and exact rational mean. Source must be null. Normalized weights must be multiples of 1/1024 with magnitude at most 1e6. Howard rejects the iteration limit.", 512, 32768);
          b["explicit_backend_required"] = true;
          backends.push_back(std::move(b));
        }
      }
      if (id == "max-flow-min-cut") {
        auto b = boost_backend("boost-boykov-kolmogorov");
        b["explicit_backend_required"] = true;
        b["limits"] = json::object{{"scope", "Exact maximum flow and cut on nonnegative integral capacities. Each vertex capacity and total directed arc capacity plus one must be below 2^50."}};
        backends.push_back(std::move(b));
      }
      if(id=="max-flow-min-cut") { backends.push_back(boost_backend("boost-dinic-edmonds-karp")); backends.push_back(boost_backend("boost-push-relabel")); backends.push_back(lemon_flow_backend("lemon-dinic-edmonds-karp")); backends.push_back(lemon_flow_backend("lemon-push-relabel")); }
    }
    for (auto& definition : result) {
      auto& metadata = definition.metadata;
      const auto id = string(metadata.at("id"), "problem");
      for (const auto& backend : original_extension_backends(id))
        metadata.at("backends").as_array().push_back(backend);
      auto& parameters = metadata.at("parameters").as_object();
      if (id == "influence-maximization") {
        metadata.at("backends").as_array().push_back(json::object{
            {"id", "ripples-tim-plus"}, {"device", "cpu"}, {"compiled", ripples_compiled()},
            {"runtime", "native"}, {"language", "C++"}, {"library", "Ripples TIM+"},
            {"quality", "approximate"}, {"license", "LicenseRef-Ripples"},
            {"source", "https://github.com/pnnl/ripples"}, {"source_commit", ripples_source_commit},
            {"limits", json::object{{"scope", "Explicit solution_quality=heuristic. Original sequential TIM+ with independent cascade or random linear thresholds. Directed graphs with 2..128 vertices, 1..8 seeds and k<n, nonempty normalized arcs. Separate 1..4096-simulation holdout with uint32 random seed. An early full-coverage result with fewer than k seeds is rejected. No approximation guarantee."},
                {"parameters", json::object{{"seed_set_size", json::object{{"minimum",1},{"maximum",8}}},
                    {"sample_count", json::object{{"minimum",1},{"maximum",4096}}},
                    {"random_seed", json::object{{"minimum",0},{"maximum",4294967295ULL}}},
                    {"solution_quality", json::object{{"choices",json::array{"heuristic"}},{"requires_explicit_value",true}}}}}}}});
        metadata.at("backends").as_array().push_back(json::object{
            {"id", "curipples"}, {"device", "gpu"}, {"compiled", curipples_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "cuRipples"},
            {"quality", "approximate"}, {"license", "LicenseRef-Ripples"},
            {"source", "https://github.com/pnnl/ripples"}, {"source_commit", ripples_source_commit},
            {"limits", json::object{{"scope", "Explicit solution_quality=heuristic. One CUDA reverse-sampling worker, original parallel IMM host seed selection and separate CPU holdout simulation. Directed graphs with 2..256 vertices for independent cascade or 2..8 for random linear thresholds. Up to 16 seeds, fewer than the vertex count. Exact float32 normalized probabilities. No fixed thresholds, multi-GPU claim or approximation guarantee."},
                {"parameters", json::object{{"seed_set_size", json::object{{"minimum",1},{"maximum",16}}},
                    {"sample_count", json::object{{"minimum",1},{"maximum",4096}}},
                    {"random_seed", json::object{{"minimum",0},{"maximum",4294967295ULL}}},
                    {"solution_quality", json::object{{"choices",json::array{"heuristic"}},{"requires_explicit_value",true}}}}}}}});
        metadata.at("backends").as_array().push_back(json::object{
            {"id", "gim"}, {"device", "gpu"}, {"compiled", gim_compiled()},
            {"runtime", "native"}, {"language", "CUDA/C++"}, {"library", "gIM"},
            {"quality", "approximate"}, {"license", "GPL-3.0"},
            {"source", "https://github.com/LIS-Laboratory/gim"}, {"source_commit", graphmine_gim::pin},
            {"limits", json::object{{"scope", "Explicit solution_quality=heuristic. Directed probabilities on 2..32 vertices. Random linear threshold with 1..min(n-1,8) seeds, or single-seed independent cascade with at least one positive arc. Float32 seed selection, exactly representable probabilities after parallel composition. At most 4096 live-edge states. Adaptive RR count and no sample_count or fixed thresholds. Exact rational spread for the returned seeds only. No optimality or approximation guarantee."},
                {"parameters", json::object{{"seed_set_size", json::object{{"minimum",1},{"maximum",8}}},
                    {"random_seed", json::object{{"minimum",0},{"maximum",4294967295ULL}}},
                    {"solution_quality", json::object{{"choices",json::array{"heuristic"}},{"requires_explicit_value",true}}}}}}}});

        metadata.at("backends").as_array().push_back(json::object{{"id","ripples-imm"},{"device","cpu"},{"compiled",ripples_compiled()},
          {"runtime","native"},{"language","C++"},{"library","Ripples IMM"},{"quality","approximate"},
          {"license","LicenseRef-Ripples"},{"source","https://github.com/pnnl/ripples"},{"source_commit","82b20dc261ea8d097ecd31c2d2ad07c218abc488"}});
        parameters["solution_quality"] = choice("exact", {"exact", "heuristic"});
        parameters["sample_count"] = positive(256);
        parameters["random_seed"] = parameter("integer", 42);
        metadata["description"] = "Choose seeds by exact optimization or request a heuristic explicitly. SuperFuser handles independent cascade. Ripples CPU IMM, TIM+ and cuRipples support independent cascade and random linear thresholds with holdout spread estimation. gIM uses GPU sampling to choose seeds and exact live-edge evaluation for their spread. Heuristics certify no approximation ratio.";
        metadata["quality"] = "parameter_dependent";
        metadata["gpu_limitations"] = json::array{"SuperFuser: solution_quality=heuristic, "
            "independent_cascade, explicit probabilities, sample_count a multiple of 32 in [32,65536]",
            "gIM: heuristic, 2..32 vertices, single-seed IC or random LT with up to eight seeds, at most 4096 live-edge states and exact float32 probabilities. Adaptive RR sampling.",
            "cuRipples: one GPU sampling worker, IC up to 256 vertices or LT up to 8, CPU maximum coverage and separate holdout estimation."};
      }
      if (id == "personalized-pagerank") {
        parameters["solution_quality"] = choice("numerical", {"numerical", "approximate"});
        parameters["epsilon"] = real(.01, .01, .5);
        parameters["random_seed"] = parameter("integer", 42);
      }
      if (id == "community-detection")
        metadata["gpu_limitations"] = json::array{"Unweighted heuristic modularity; seed=0; "
            "gLeiden resolution=1, parallel backends support positive resolution; no exact or CPM GPU profile"};
      if (id == "quasi-cliques")
        metadata["gpu_limitations"] = json::array{"cuQC: gamma in [0.5,1], minimum_size>=2, "
            "maximal_only=true, no maximum_size; GPU memberships checked by bounded CPU enumeration",
            "Explicit Quick+ GPU search on at most 16 vertices. Require gamma in [0.5,1], maximal_only=true, minimum_size>=2 and no restrictive upper bound. Reject threshold rounding differences and incomplete filtering. Verify all memberships with bounded exact enumeration."};
      if (id == "maximal-bicliques")
        metadata["gpu_limitations"] = json::array{"cuMBE: uncapped materialization; GPU memberships checked by bounded CPU enumeration",
            "MBE-GPU bitmap search requires at most 16 by 128 non-isolated vertices in either orientation"};
      if (id == "motif-counting")
        metadata["gpu_limitations"] = json::array{"Connected undirected 3/4-vertex motifs; "
            "graphminer/dumato require induced=true; graphset requires induced=false; "
            "GPU count with bounded CPU materialization"};
      if (id == "subgraph-isomorphism")
        metadata["gpu_limitations"] = json::array{"gMatch: simple undirected non-induced graphs, connected query <=16 vertices, "
            "data <=32767 vertices; no predicates or result_limit; bounded CPU materialization",
            "SubgraphMatchGPU: simple undirected non-induced query of order 2..6, host through 64 vertices, "
            "at most 65536 injections and no predicates",
            "EGSM: simple undirected non-induced query of order 2..5, host through 64 vertices, "
            "at most 65536 injections and optional label or type equality"};
      if (id == "temporal-motifs")
        metadata["gpu_limitations"] = json::array{"Everest/Mayura: ordered A->B, B->C, A->C; "
            "strict integer timestamps and integral duration; no temporal inducedness or predicates; "
            "GPU count with bounded CPU materialization"};
      if (id == "densest-subgraph")
        metadata["gpu_limitations"] = json::array{"CDS: unweighted, minimum_vertices=1; exact objective checked by native CPU"};
      if (id == "group-steiner-tree")
        metadata["gpu_limitations"] = json::array{"GPU4GST: explicit nonnegative integer weights; "
            "at most 16 groups including required singleton vertices; native optimum verification",
            "gpuSteiner requires approximate quality, singleton groups, 2..64 connected terminals and positive integer weights",
            "VLSI Steiner requires approximate quality, 3..64 connected vertices, 2..16 disjoint demands "
            "fewer than the vertex count, and positive integer weights up to 10000"};
      if (id == "transitive-closure")
        metadata["gpu_limitations"] = json::array{"GDlog: directed, at most 1024 vertices; GPU pairs checked by native reachability"};
      if (nested_schemas.contains(id)) {
        auto& parameters = metadata.at("parameters").as_object();
        for (const auto& schema : nested_schemas.at(id).as_object())
          if (parameters.contains(schema.key()))
            parameters.at(schema.key()).as_object()["json_schema"] = schema.value();
      }
      if (id == "frequent-subgraphs") metadata["input_kind"] = "graph_collection";
      if (id == "graph-learning") metadata["input_kind"] = "graph_collection";
      if (id == "hypergraph-partitioning") metadata["input_kind"] = "hypergraph";
      if (id == "hypergraph-node-learning") metadata["input_kind"] = "hypergraph";
      if (id == "node-embedding" || id == "knowledge-graph-embedding" || id == "node-learning" ||
          id == "graph-learning" || id == "hypergraph-node-learning" || id == "graph-condensation")
        metadata["quality"] = "learned_estimate";
      if (id == "graph-geolocation") metadata["quality"] = "heuristic";
      if (id == "knn-graph") {
        metadata["input_kind"] = "feature_vectors";
        metadata["quality"] = "numerical";
      }
      if (id == "graph-anomalies") metadata["quality"] = "numerical";
      if (id == "graph-coarsening") metadata["quality"] = "parameter_dependent";
      if (id == "spectral-sparsification") metadata["quality"] = "heuristic";
      if (id == "vertex-coloring") {
        metadata["quality"] = "heuristic";
        metadata.at("parameters").as_object().at("distance").as_object()["choices"] =
            json::array{1, 2};
      }
      if (id == "random-walks" || id == "neighborhood-sampling") metadata["quality"] = "stochastic";
      if (id == "random-walks")
        metadata["gpu_limitations"] =
            json::array{"Uniform and weighted models; node2vec uses exact native CPU",
                        "Dense allocation must fit the output budget; positive normalized weights "
                        "must not underflow float64"};
      if (id == "random-walks")
        metadata.at("parameters").as_object().at("length").as_object()["minimum"] = 0;
      if (id == "induced-subgraph") {
        metadata.at("parameters").as_object().at("mode").as_object()["choices"] =
            json::array{"induced", "ego"};
        metadata.at("parameters").as_object().at("radius").as_object()["minimum"] = 0;
        metadata["gpu_limitations"] =
            json::array{"GPU ego discovery; explicit induced selection uses native CPU"};
      }
      if (id == "bipartite-matching")
        metadata.at("parameters").as_object().at("objective").as_object()["choices"] =
            json::array{"maximum_cardinality", "maximum_weight", "minimum_cost"};
      if (id == "max-flow-min-cut")
        metadata["gpu_limitations"] = json::array{
            "ecl-maxflow: nonnegative integral normalized capacities with total <=1e9; no vertex "
            "capacities",
            "ecl-maxflow: at most 1M vertices and 10M input edges with exact flow and cut certification",
            "wbpr: at most 128 vertices, 4096 normalized arcs and nonnegative integer capacities. "
            "Total normalized capacity and each supplied vertex capacity must be at most 1e9."};
      if (id == "bipartite-matching")
        metadata["gpu_limitations"] = json::array{
            "hungarian-cuda: minimum-cost perfect assignment, complete equal sides, at most 64 per "
            "side",
            "Every input cost must be an integer in [0,999]; native C++ verifies the optimum"};
      if (id == "k-cliques") {
        metadata.at("parameters").as_object().at("k").as_object()["minimum"] = 2;
        metadata["gpu_limitations"] = json::array{
            "graphset: k=3..6; gamma: k=3..7; kcgpu: k=3..10; k larger than vertex count returns "
            "zero",
            "A forward-subset count bound must fit uint64"};
      }
      if (id == "maximal-cliques")
        metadata["gpu_limitations"] = json::array{"GPU count plus bounded native materialization",
                                                  "A forward-subset count bound must fit uint64",
                                                  "Explicit hybrid CPU and GPU enumeration on the undirected simple projection of at most 24 vertices. Read original vertex batches and check membership equality against bounded native enumeration before applying the result limit. Worker scheduling can assign all nontrivial results to one processor."};
      if (id == "k-truss")
        metadata.at("parameters").as_object().at("requested_k").as_object()["minimum"] = 2;
      if (id == "k-core")
        metadata.at("parameters").as_object().at("requested_k").as_object()["minimum"] = 0;
      if (id == "minimum-vertex-cover")
        metadata.at("parameters").as_object().at("k").as_object()["minimum"] = 0;
      if (id == "set-cover" || id == "treewidth-tree-decomposition" || id == "graph-hac")
        metadata["quality"] = "approximate";
      if (id == "maximum-independent-set" || id == "minimum-vertex-cover") {
        metadata["quality"] = "backend_dependent";
        for (auto& item : metadata.at("backends").as_array()) {
          auto& profile = item.as_object();
          const bool kamis = profile.at("id").as_string() == "kamis";
          json::array modes = kamis ? json::array{"heuristic"} : json::array{"exact"};
          if (id == "minimum-vertex-cover") modes.push_back("decision");
          if (!profile.contains("limits")) profile["limits"] = json::object{};
          auto& limits = profile.at("limits").as_object();
          if (!limits.contains("parameters")) limits["parameters"] = json::object{};
          limits.at("parameters").as_object()["mode"] = json::object{{"choices", std::move(modes)}};
        }
      }
      if (id == "community-detection") metadata["quality"] = "parameter_dependent";
      if (id == "seeded-local-community" || id == "force-directed-layout" || id == "graph-reordering")
        metadata["quality"] = "heuristic";
      if (id == "null-model-significance") metadata["quality"] = "statistical_estimate";
      if (id == "pagerank" || id == "personalized-pagerank" || id == "link-prediction" ||
          id == "simrank" || id == "laplacian-eigenpairs" || id == "graph-signal-denoising" ||
          id == "eigenvector-centrality" || id == "katz-centrality" || id == "hits")
        metadata["quality"] = "numerical";
      if (id == "single-source-shortest-paths" || id == "many-source-shortest-paths")
        metadata["quality"] = "backend_dependent";
      if (id == "betweenness-centrality") {
        metadata["quality"] = "backend_dependent";
        metadata["gpu_limitations"] =
            json::array{"Unweighted paths only",
                        "Original turbo-bc supports undirected graphs and uses float32 "
                        "accumulation; libcugraph supports either direction",
                        "Shortest-path counts must fit signed int32; larger inputs receive bounded "
                        "CPU admission checks"};
      }
      if (id == "personalized-pagerank")
        metadata["quality"] = "parameter_dependent";
      if (id == "personalized-pagerank")
        metadata["gpu_limitations"] =
            json::array{"Custom uniform dangling redistribution uses the CPU profile",
                        "kPAR: solution_quality=approximate, one seed, restart_probability=0.2, "
                        "unweighted outgoing directed edges, dangling mass to seeds; epsilon is a "
                        "sampling parameter, no certified convergence tolerance; random_seed<=INT32_MAX"};
      if (id == "link-prediction")
        metadata["gpu_limitations"] = json::array{"Each dedicated cuGraph backend requires its declared scoring_measure"};
      if (id == "single-source-shortest-paths" || id == "many-source-shortest-paths")
        metadata["gpu_limitations"] = json::array{
            "Path cost bounds must fit float64; integral costs beyond 2^53 require CPU"};
    }
    return result;
  }();
  return registry;
}
}  // namespace

json::array problem_cards() {
  json::array output;
  for (const auto& definition : definitions()) output.push_back(definition.metadata);
  return output;
}
const json::object& problem_card(const std::string& problem) {
  for (const auto& definition : definitions())
    if (definition.metadata.at("id").as_string() == problem) return definition.metadata;
  throw Failure("unsupported_problem", "No native runtime integration for " + problem);
}
NativeAlgorithm problem_handler(const std::string& problem) {
  for (const auto& definition : definitions())
    if (definition.metadata.at("id").as_string() == problem && definition.handler)
      return definition.handler;
  throw Failure("unsupported_problem", "No native runtime integration for " + problem);
}
NativeInputAlgorithm input_problem_handler(const std::string& problem) {
  for (const auto& definition : definitions())
    if (definition.metadata.at("id").as_string() == problem && definition.input_handler)
      return definition.input_handler;
  throw Failure("unsupported_problem", "No native structured-input integration for " + problem);
}

json::object catalog() {
  auto result = json::parse(taxonomy_json).as_object();
  const auto cards = problem_cards();
  require(problem_families().size() == cards.size(),
          "Family taxonomy contains an unknown native problem");
  // Family and problem display order comes directly from the shared taxonomy.
  for (auto& topic : result.at("topics").as_array()) {
    json::array problems;
    std::string family;
    for (const auto& op : cards) {
      if (op.as_object().at("topic_id") == topic.as_object().at("id")) {
        problems.push_back(op.as_object().at("id"));
        const auto assigned = string(op.as_object().at("family"), "family");
        require(family.empty() || family == assigned,
                "Native topic has problems in different families");
        family = assigned;
      }
    }
    if (!family.empty()) topic.as_object()["family"] = family;
    topic.as_object()["problems"] = problems;
  }
  result["problems"] = cards;
  result["abi_version"] = 2;
  result["implementation_sha256"] = implementation_sha256;
  result["python_runtime_required"] = false;
  result["file_readers"] = json::array{
      json::object{{"id", "libcudf-csv"}, {"compiled", cudf_compiled()}, {"device", "gpu"}}};
  result["table_projection"] =
      json::object{{"command", "project_graph"},
                   {"profile", "native-table-projection-v1"},
                   {"inline_tables", true},
                   {"csv_files", cudf_compiled()},
                   {"joins", "explicit many-to-one; required, inner or left"},
                   {"duplicates", json::array{"preserve", "reject", "sum", "min", "max", "count"}},
                   {"time_window", "integer timestamp; start inclusive, end exclusive"},
                   {"python_runtime_required", false}};
  return result;
}
}  // namespace graphmine::runtime
