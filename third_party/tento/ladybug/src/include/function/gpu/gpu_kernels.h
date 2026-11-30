#pragma once

// Interface between the GPU procedures (C++20, Ladybug headers) and their compute kernels
// (CUDA). It uses only the standard library, so the CUDA sources never include Ladybug headers and
// the procedures never include CUDA headers. Each kernel has a CPU reference implementation with
// the same semantics: it runs when Ladybug is built without CUDA (backend := 'cpu' or 'auto') and
// is what the GPU results are tested against.

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace lbug {
namespace gpu {

// A graph in compressed sparse row form over dense vertex indices [0, numVertices).
struct CsrView {
    uint64_t numVertices = 0;
    const uint64_t* offsets = nullptr;   // numVertices + 1 entries
    const uint32_t* neighbors = nullptr; // offsets[numVertices] entries

    uint64_t numEdges() const { return numVertices == 0 ? 0 : offsets[numVertices]; }
};

struct DeviceInfo {
    int32_t id = 0;
    std::string name;
    uint64_t totalMemoryBytes = 0;
    int32_t computeMajor = 0;
    int32_t computeMinor = 0;
    int32_t multiprocessors = 0;
};

// Whether this build was compiled with the CUDA kernels (CMake option LBUG_ENABLE_GPU).
bool isBuiltWithCuda();
// CUDA devices visible to the process (empty without CUDA). Throws std::runtime_error on a CUDA
// error other than "no device".
std::vector<DeviceInfo> listDevices();

struct PageRankParams {
    double dampingFactor = 0.85;
    double tolerance = 1e-7;
    int64_t maxIterations = 20;
    double initialValue = 1.0;
};

struct PageRankStats {
    int64_t iterations = 0;
    double lastDiff = 0;
};

// PageRank in pull form over the in-edges of each vertex, with the semantics of the algo
// extension's PAGE_RANK: every active vertex starts at initialValue, and each iteration computes
//   next[v] = dampingFactor * sum_{u in in(v)} cur[u] / outDegree[u] + (1 - dampingFactor) * init
// The rank of dangling vertices is not redistributed. Iterations run while the iteration counter,
// starting at 1, is below maxIterations, and stop early once the L1 difference between two
// iterations is below the tolerance. Inactive vertices (active[v] == 0; `active` may be null for
// "all active") have no edges, are not counted in the difference and end with rank 0.
// The final ranks are written to `ranks` (numVertices entries).
// Personalized PageRank: with a `teleport` vector (numVertices entries, summing to 1 over the
// sources), vertex v starts at teleport[v] and its constant term is (1 - d) * teleport[v]
// instead of the uniform initialValue; everything else is unchanged. Null means uniform.
PageRankStats pageRankCuda(int32_t device, const CsrView& inEdges, const uint32_t* outDegrees,
    const uint8_t* active, const double* teleport, const PageRankParams& params, double* ranks);
PageRankStats pageRankCpu(const CsrView& inEdges, const uint32_t* outDegrees,
    const uint8_t* active, const double* teleport, const PageRankParams& params, double* ranks);

// Weakly connected components over a symmetric graph (every edge in both directions). Writes
// the smallest vertex index of each vertex's component. A vertex without edges is its own
// component.
void wccCuda(int32_t device, const CsrView& undirected, uint32_t* component);
void wccCpu(const CsrView& undirected, uint32_t* component);

// Strongly connected components of a directed graph, given both its out-edges and in-edges.
// Writes the smallest vertex index of each vertex's component.
void sccCuda(int32_t device, const CsrView& out, const CsrView& in, uint32_t* component);
void sccCpu(const CsrView& out, const CsrView& in, uint32_t* component);
// Tarjan on the subgraph induced by the vertices with include[v] != 0 (null: all); only those
// vertices get a component. The GPU implementation finishes with it once its rounds stall.
void sccCpuSubset(const CsrView& out, const uint8_t* include, uint32_t* component);

// Core numbers with the algo extension's K_CORE_DECOMPOSITION semantics: the degree of a vertex
// counts its out-edges and in-edges, parallel edges included and a self-loop twice. Starting at
// k = 0, vertices whose remaining degree is <= k get core number k and are removed (each of their
// edges decrements the degree of the other endpoint), until none is left; then k grows by one.
// Inactive vertices (no edges, active[v] == 0) are skipped and get 0.
void kCoreCuda(int32_t device, const CsrView& out, const CsrView& in, const uint8_t* active,
    uint32_t* core);
void kCoreCpu(const CsrView& out, const CsrView& in, const uint8_t* active, uint32_t* core);

// Betweenness centrality (Brandes) of a simple graph given as out-adjacency (directed, or every
// edge in both directions for an undirected graph), unweighted and not normalized. Shortest paths
// from each source in `sources` are accumulated; every score is multiplied by `scale` (use
// numVertices / numSources when sampling, and 0.5 more for an undirected graph).
void betweennessCuda(int32_t device, const CsrView& out, const std::vector<uint32_t>& sources,
    double scale, double* centrality);
void betweennessCpu(const CsrView& out, const std::vector<uint32_t>& sources, double scale,
    double* centrality);

// ---------------------------------------------------------------------------------------------
// Louvain community detection on a simple undirected graph (the algo extension's LOUVAIN
// parameters: maxPhases, maxIterations). Each phase runs a synchronous local-moving pass, then
// merges every community into one vertex of a weighted graph for the next phase. Weights are
// integers, so all sums are exact and the CPU and GPU make the same decisions.
//
// Local moving starts from singleton communities. In iteration i every vertex v, using the
// assignment of iteration i - 1, looks at the communities C of its neighbors (self-loops
// excluded) with k(v, C) = total edge weight to C, and computes
//   gain(C) = k(v, C) - k(v) * tot(C) / 2m       (tot(cur) without v for its own community)
// where k(v) is v's weighted degree, tot(C) the sum of k over C and 2m the sum of all k. In even
// iterations v may only move to a smaller community id, in odd ones only to a larger one (so two
// vertices cannot keep swapping); it moves to the community with the largest gain if that gain
// exceeds staying, ties going to the smallest id. The pass ends after maxIterations or two
// iterations in a row without a move. A phase without any move ends the algorithm.

struct LouvainParams {
    int64_t maxPhases = 20;
    int64_t maxIterations = 20;
};

// A weighted symmetric graph: each undirected edge appears in both lists; a self-loop entry holds
// the weight inside a merged community.
struct WeightedGraph {
    std::vector<uint64_t> offsets{0};
    std::vector<uint32_t> neighbors;
    std::vector<uint64_t> weights;

    uint64_t numVertices() const { return offsets.size() - 1; }
};

// One local-moving pass: writes each vertex's final community, labeled by a vertex index.
using LouvainLocalMove = std::function<void(const WeightedGraph& graph, int64_t maxIterations,
    std::vector<uint32_t>& community)>;

// Runs the phases with `localMove` and writes community ids 0..k-1.
void louvainDriver(const CsrView& simpleUndirected, const LouvainParams& params,
    const LouvainLocalMove& localMove, uint32_t* community);
void louvainLocalMoveCpu(const WeightedGraph& graph, int64_t maxIterations,
    std::vector<uint32_t>& community);
void louvainCuda(int32_t device, const CsrView& simpleUndirected, const LouvainParams& params,
    uint32_t* community);
void louvainCpu(const CsrView& simpleUndirected, const LouvainParams& params, uint32_t* community);

// Triangles through each vertex of a simple undirected graph (sorted adjacency lists, every edge
// in both directions, no self-loops, no parallel edges).
void triangleCountCuda(int32_t device, const CsrView& simpleUndirected, uint64_t* triangles);
void triangleCountCpu(const CsrView& simpleUndirected, uint64_t* triangles);

} // namespace gpu
} // namespace lbug
