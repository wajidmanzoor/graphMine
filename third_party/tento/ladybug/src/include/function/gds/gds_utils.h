#pragma once

#include <functional>

#include "catalog/catalog_entry/table_catalog_entry.h"
#include "common/enums/extend_direction.h"
#include "gds_state.h"

namespace lbug {
namespace function {

class LBUG_API GDSUtils {
public:
    // Run edge compute for graph algorithms
    static void runAlgorithmEdgeCompute(processor::ExecutionContext* context,
        GDSComputeState& compState, graph::Graph* graph, common::ExtendDirection extendDirection,
        uint64_t maxIteration);
    // Run edge compute for full text search
    static void runFTSEdgeCompute(processor::ExecutionContext* context, GDSComputeState& compState,
        graph::Graph* graph, common::ExtendDirection extendDirection,
        const std::vector<std::string>& propertiesToScan);
    // Run edge compute for recursive join. If given, prepareIteration runs before each iteration
    // extends the current frontier, and may remove nodes from it.
    static void runRecursiveJoinEdgeCompute(processor::ExecutionContext* context,
        GDSComputeState& compState, graph::Graph* graph, common::ExtendDirection extendDirection,
        uint64_t maxIteration, common::NodeOffsetMaskMap* outputNodeMask,
        const std::vector<std::string>& propertiesToScan,
        const std::function<void(FrontierPair&)>& prepareIteration = nullptr);

    // Run vertex compute without property scan
    static void runVertexCompute(processor::ExecutionContext* context, GDSDensityState densityState,
        graph::Graph* graph, VertexCompute& vc);
    // Run vertex compute with property scan
    static void runVertexCompute(processor::ExecutionContext* context, GDSDensityState densityState,
        graph::Graph* graph, VertexCompute& vc, const std::vector<std::string>& propertiesToScan);
    // Run vertex compute on specific table with property scan
    static void runVertexCompute(processor::ExecutionContext* context, GDSDensityState densityState,
        graph::Graph* graph, VertexCompute& vc, catalog::TableCatalogEntry* entry,
        const std::vector<std::string>& propertiesToScan);
};

} // namespace function
} // namespace lbug
