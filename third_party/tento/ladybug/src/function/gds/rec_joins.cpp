#include "function/gds/rec_joins.h"

#include "processor/operator/lazy_node_predicate.h"

namespace lbug {
namespace function {

RJBindData::RJBindData(const RJBindData& other) {
    graphEntry = other.graphEntry.copy();
    nodeInput = other.nodeInput;
    nodeOutput = other.nodeOutput;
    lowerBound = other.lowerBound;
    upperBound = other.upperBound;
    semantic = other.semantic;
    extendDirection = other.extendDirection;
    flipPath = other.flipPath;
    writePath = other.writePath;
    directionExpr = other.directionExpr;
    lengthExpr = other.lengthExpr;
    pathNodeIDsExpr = other.pathNodeIDsExpr;
    pathEdgeIDsExpr = other.pathEdgeIDsExpr;
    weightPropertyExpr = other.weightPropertyExpr;
    weightOutputExpr = other.weightOutputExpr;
    stateExpr = other.stateExpr;
    stateUpdate = other.stateUpdate;
    statePredicates = other.statePredicates;
    stateRel = other.stateRel;
    stateNode = other.stateNode;
    initialState = other.initialState;
}

PathsOutputWriterInfo RJBindData::getPathWriterInfo() const {
    auto info = PathsOutputWriterInfo();
    info.semantic = semantic;
    info.lowerBound = lowerBound;
    info.flipPath = flipPath;
    info.writeEdgeDirection = writePath && extendDirection == common::ExtendDirection::BOTH;
    info.writePath = writePath;
    return info;
}

SPPathFilter::SPPathFilter(const processor::RecursiveExtendSharedState& sharedState,
    const FrontierPair* frontierPair)
    : nodeMask{sharedState.getPathNodeMaskMap()},
      nodePredicate{sharedState.getLazyPathNodePredicate()},
      relPredicate{sharedState.getLazyPathRelPredicate()}, frontierPair{frontierPair} {}

bool SPPathFilter::canExtend(common::nodeID_t nodeID) const {
    // Iteration 1 extends the source, which is not an intermediate node.
    if (frontierPair->getCurrentIter() <= 1) {
        return true;
    }
    if (nodePredicate != nullptr) {
        // Judged with the mask as prefilter.
        return nodePredicate->passes(nodeID);
    }
    return nodeMask == nullptr || nodeMask->valid(nodeID);
}

bool SPPathFilter::isValidRel(common::relID_t relID) const {
    return relPredicate == nullptr || relPredicate->passes(relID);
}

} // namespace function
} // namespace lbug
