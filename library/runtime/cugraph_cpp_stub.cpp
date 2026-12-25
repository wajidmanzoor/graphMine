#include "internal.hpp"
#include "cugraph_cpp_extension.hpp"
namespace graphmine::runtime {
std::pair<std::vector<std::int32_t>, std::vector<std::int32_t>> cugraph_gnp(
    std::int32_t, float, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph C++ graph generators are disabled");
}
bool cugraph_cpp_compiled() noexcept { return false; }
std::vector<double> cugraph_weight_sums(const WeightedGraph&, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph vertex strengths are disabled");
}
bool cugraph_cycles_compiled() noexcept { return false; }
MiningGraph cugraph_cycles(const MiningGraph&, std::optional<VertexIndex>, std::int32_t, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph elementary cycles are disabled");
}
std::vector<VertexIndex> cugraph_maximal_independent(const MiningGraph&, std::uint64_t, int,
                                                     Work&) {
  throw Failure("backend_unavailable", "The libcugraph C++ interface is not linked in this build");
}
std::vector<std::uint32_t> cugraph_vertex_coloring(const MiningGraph&, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "The libcugraph C++ interface is not linked in this build");
}
}  // namespace graphmine::runtime

namespace graphmine::runtime {
std::vector<VertexIndex> cugraph_one_hop(const MiningGraph&,bool,VertexIndex,int,Work&){throw Failure("backend_unavailable","cuGraph C++ interface is not linked");}
std::vector<std::tuple<VertexIndex,VertexIndex,std::uint32_t>> cugraph_edge_triangles(const MiningGraph&,int,Work&){throw Failure("backend_unavailable","cuGraph C++ interface is not linked");}
std::vector<std::int32_t> cugraph_dense_assignment(const std::vector<std::int32_t>&,std::size_t,int,Work&){throw Failure("backend_unavailable","cuGraph C++ interface is not linked");}
}

namespace graphmine::runtime {
std::vector<Search> cugraph_multi_bfs(const MiningGraph&, bool, const std::vector<VertexIndex>&,
                                       std::optional<std::uint64_t>, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph C++ multi-source BFS is disabled");
}
std::vector<std::int32_t> cugraph_dag_levels(const MiningGraph&, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph C++ topological sort is disabled");
}
std::pair<std::vector<std::int32_t>, double> cugraph_match(
    std::size_t, const std::vector<CuWeightedArc>&, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph C++ matching is disabled");
}
std::vector<CuWeightedArc> cugraph_contract(
    const std::vector<std::int32_t>&, const std::vector<CuWeightedArc>&, int, Work&) {
  throw Failure("backend_unavailable", "cuGraph C++ coarsening is disabled");
}
}
