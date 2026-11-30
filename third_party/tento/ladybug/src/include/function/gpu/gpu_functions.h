#pragma once

#include "function/function.h"

namespace lbug {
namespace function {

// CALL gpu_info() RETURN *: whether this build has CUDA, and the visible CUDA devices.
struct GpuInfoFunction {
    static constexpr const char* name = "GPU_INFO";

    static function_set getFunctionSet();
};

// CALL gpu_page_rank('G', dampingFactor := 0.85, maxIterations := 20, tolerance := 1e-7,
//     normalizeInitial := true, backend := 'auto', device := 0) RETURN node, rank
struct GpuPageRankFunction {
    static constexpr const char* name = "GPU_PAGE_RANK";

    static function_set getFunctionSet();
};

// CALL gpu_wcc('G') RETURN node, group_id: weakly connected components (edges in both
// directions); group_id is the smallest node index of the component.
struct GpuWccFunction {
    static constexpr const char* name = "GPU_WCC";

    static function_set getFunctionSet();
};

// CALL gpu_scc('G') RETURN node, group_id: strongly connected components.
struct GpuSccFunction {
    static constexpr const char* name = "GPU_SCC";

    static function_set getFunctionSet();
};

// CALL gpu_k_core('G') RETURN node, k_degree: core numbers (K_CORE_DECOMPOSITION semantics).
struct GpuKCoreFunction {
    static constexpr const char* name = "GPU_K_CORE";

    static function_set getFunctionSet();
};

// CALL gpu_triangle_count('G') RETURN node, triangles: triangles through each node of the simple
// undirected graph (direction, parallel edges and self-loops ignored).
struct GpuTriangleCountFunction {
    static constexpr const char* name = "GPU_TRIANGLE_COUNT";

    static function_set getFunctionSet();
};

// CALL gpu_personalized_page_rank('G', [offset, ...], dampingFactor := 0.85, maxIterations := 20,
//     tolerance := 1e-7, sourceTable := '...') RETURN node, rank: PageRank whose teleportation
// (and initial rank) is spread over the source nodes, given as offsets in sourceTable.
struct GpuPersonalizedPageRankFunction {
    static constexpr const char* name = "GPU_PERSONALIZED_PAGE_RANK";

    static function_set getFunctionSet();
};

// CALL gpu_betweenness('G', samples := 0, undirected := false) RETURN node, centrality.
struct GpuBetweennessFunction {
    static constexpr const char* name = "GPU_BETWEENNESS";

    static function_set getFunctionSet();
};

// CALL gpu_louvain('G', maxPhases := 20, maxIterations := 20) RETURN node, louvain_id.
struct GpuLouvainFunction {
    static constexpr const char* name = "GPU_LOUVAIN";

    static function_set getFunctionSet();
};

} // namespace function
} // namespace lbug
