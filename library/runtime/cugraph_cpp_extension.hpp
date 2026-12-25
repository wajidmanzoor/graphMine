#pragma once
#include "internal.hpp"
namespace graphmine::runtime {
std::vector<double> cugraph_weight_sums(const WeightedGraph&, int, Work&);
bool cugraph_cycles_compiled() noexcept;
MiningGraph cugraph_cycles(const MiningGraph&, std::optional<VertexIndex>, std::int32_t, int, Work&);
std::pair<std::vector<std::int32_t>, std::vector<std::int32_t>> cugraph_gnp(
    std::int32_t, float, std::uint64_t, int, Work&);
std::vector<VertexIndex> cugraph_one_hop(const MiningGraph&,bool,VertexIndex,int,Work&);
std::vector<std::tuple<VertexIndex,VertexIndex,std::uint32_t>> cugraph_edge_triangles(const MiningGraph&,int,Work&);
std::vector<std::int32_t> cugraph_dense_assignment(const std::vector<std::int32_t>&,std::size_t,int,Work&);

// Source-major replicas for the one-source-per-component cuGraph BFS contract.
std::vector<Search> cugraph_multi_bfs(const MiningGraph&, bool, const std::vector<VertexIndex>&,
                                       std::optional<std::uint64_t>, int, Work&);
std::vector<std::int32_t> cugraph_dag_levels(const MiningGraph&, int, Work&);
struct CuWeightedArc { std::int32_t from, to; double weight; };
std::pair<std::vector<std::int32_t>, double> cugraph_match(
    std::size_t, const std::vector<CuWeightedArc>&, int, Work&);
std::vector<CuWeightedArc> cugraph_contract(
    const std::vector<std::int32_t>&, const std::vector<CuWeightedArc>&, int, Work&);
}
