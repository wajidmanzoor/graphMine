#pragma once

#include "binder/expression/expression.h"
#include "common/enums/extend_direction.h"
#include "common/enums/path_semantic.h"
#include "function/gds/gds_state.h"
#include "graph/graph_entry.h"
#include "processor/operator/recursive_extend_shared_state.h"
#include "rj_output_writer.h"

namespace lbug {
namespace function {

struct RJBindData {
    graph::NativeGraphEntry graphEntry;

    std::shared_ptr<binder::Expression> nodeInput = nullptr;
    std::shared_ptr<binder::Expression> nodeOutput = nullptr;
    // For any form of shortest path lower bound must always be 1.
    // If lowerBound equals to 0, an empty path with source node only will be returned.
    uint16_t lowerBound = 0;
    uint16_t upperBound = 0;
    common::PathSemantic semantic = common::PathSemantic::WALK;

    common::ExtendDirection extendDirection = common::ExtendDirection::FWD;

    bool flipPath = false; // See PathsOutputWriterInfo::flipPath for comments.
    bool writePath = true;

    std::shared_ptr<binder::Expression> directionExpr = nullptr;
    std::shared_ptr<binder::Expression> lengthExpr = nullptr;
    std::shared_ptr<binder::Expression> pathNodeIDsExpr = nullptr;
    std::shared_ptr<binder::Expression> pathEdgeIDsExpr = nullptr;

    std::shared_ptr<binder::Expression> weightPropertyExpr = nullptr;
    std::shared_ptr<binder::Expression> weightOutputExpr = nullptr;

    // A state written at every relationship of a path, (r, n | STATE s = ... INITIAL ...)
    // (G3 step 4). stateExpr is s, also the output column with the state at the end of the path;
    // stateUpdate computes the next state from s (the state before the relationship), stateRel
    // (the relationship) and stateNode (the node it reaches); statePredicates are the conjuncts on
    // the new state.
    std::shared_ptr<binder::Expression> stateExpr = nullptr;
    std::shared_ptr<binder::Expression> stateUpdate = nullptr;
    binder::expression_vector statePredicates;
    std::shared_ptr<binder::Expression> stateRel = nullptr;
    std::shared_ptr<binder::Expression> stateNode = nullptr;
    std::string initialState;

    bool hasState() const { return stateExpr != nullptr; }

    explicit RJBindData(graph::NativeGraphEntry graphEntry) : graphEntry{std::move(graphEntry)} {}
    RJBindData(const RJBindData& other);

    PathsOutputWriterInfo getPathWriterInfo() const;
};

// What a shortest path search may follow. Like in a variable-length join, the node predicate
// applies to the intermediate nodes only, so a node failing it is still reached (and can be the end
// of a path) but is not extended; the source is always extended. Nodes must be in the path node
// mask (the cheap part of the predicate) and pass its expensive part, and edges must pass the
// expensive part of the relationship predicate. The search judges the expensive parts before each
// iteration, for the nodes and edges the iteration extends (see RecursiveExtend).
class SPPathFilter {
public:
    SPPathFilter(const processor::RecursiveExtendSharedState& sharedState,
        const FrontierPair* frontierPair);

    bool canExtend(common::nodeID_t nodeID) const;
    // Whether the scans read the relationship ID for the relationship predicate.
    bool hasRelPredicate() const { return relPredicate != nullptr; }
    bool isValidRel(common::relID_t relID) const;

private:
    common::NodeOffsetMaskMap* nodeMask;
    const processor::LazyNodePredicate* nodePredicate;
    const processor::LazyRelPredicate* relPredicate;
    const FrontierPair* frontierPair;
};

class RJAlgorithm {
public:
    virtual ~RJAlgorithm() = default;

    virtual std::string getFunctionName() const = 0;
    virtual binder::expression_vector getResultColumns(const RJBindData& bindData) const = 0;

    virtual std::unique_ptr<GDSComputeState> getComputeState(processor::ExecutionContext* context,
        const RJBindData& bindData, processor::RecursiveExtendSharedState* sharedState) = 0;
    virtual std::unique_ptr<RJOutputWriter> getOutputWriter(processor::ExecutionContext* context,
        const RJBindData& bindData, GDSComputeState& computeState, common::nodeID_t sourceNodeID,
        processor::RecursiveExtendSharedState* sharedState) = 0;

    virtual std::unique_ptr<RJAlgorithm> copy() const = 0;
};

} // namespace function
} // namespace lbug
