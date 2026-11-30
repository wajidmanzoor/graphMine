#pragma once

#include "common/counter.h"
#include "common/mask.h"
#include "graph/graph.h"
#include "processor/result/factorized_table_pool.h"

namespace lbug {
namespace processor {

class LazyNodePredicate;
class LazyRelPredicate;
class LazyRelPairPredicate;
class PathState;

struct RecursiveExtendSharedState {
    std::unique_ptr<graph::Graph> graph;
    std::unique_ptr<common::LimitCounter> counter = nullptr;

    RecursiveExtendSharedState(std::shared_ptr<FactorizedTable> fTable,
        std::unique_ptr<graph::Graph> graph, common::offset_t limitNumber)
        : graph{std::move(graph)}, factorizedTablePool{std::move(fTable)} {
        if (limitNumber != common::INVALID_LIMIT) {
            counter = std::make_unique<common::LimitCounter>(limitNumber);
        }
    }

    // Re-arm the state for another execution of a cached physical plan: drop the rows
    // accumulated in the factorized table pool, the limit counter and the answers of the lazy
    // node predicates of the previous execution. The node offset masks don't need resetting
    // here: the semi masker that fills them replaces their contents wholesale on every execution.
    void resetForReuse();

    void setInputNodeMask(std::unique_ptr<common::NodeOffsetMaskMap> maskMap) {
        inputNodeMask = std::move(maskMap);
    }
    common::NodeOffsetMaskMap* getInputNodeMaskMap() const { return inputNodeMask.get(); }

    void setOutputNodeMask(std::unique_ptr<common::NodeOffsetMaskMap> maskMap) {
        outputNodeMask = std::move(maskMap);
    }
    common::NodeOffsetMaskMap* getOutputNodeMaskMap() const { return outputNodeMask.get(); }

    void setPathNodeMask(std::unique_ptr<common::NodeOffsetMaskMap> maskMap) {
        pathNodeMask = std::move(maskMap);
    }
    common::NodeOffsetMaskMap* getPathNodeMaskMap() const { return pathNodeMask.get(); }

    // Expensive predicate on the intermediate nodes of a path, judged during the search.
    void setLazyPathNodePredicate(std::shared_ptr<LazyNodePredicate> predicate) {
        lazyPathNodePredicate = std::move(predicate);
    }
    LazyNodePredicate* getLazyPathNodePredicate() const { return lazyPathNodePredicate.get(); }

    // Expensive predicate on the output node, judged for the reached nodes after the search.
    void setLazyOutputNodePredicate(std::shared_ptr<LazyNodePredicate> predicate) {
        lazyOutputNodePredicate = std::move(predicate);
    }
    LazyNodePredicate* getLazyOutputNodePredicate() const { return lazyOutputNodePredicate.get(); }

    // Expensive predicate on the relationships of a path, judged per search level.
    void setLazyPathRelPredicate(std::shared_ptr<LazyRelPredicate> predicate) {
        lazyPathRelPredicate = std::move(predicate);
    }
    LazyRelPredicate* getLazyPathRelPredicate() const { return lazyPathRelPredicate.get(); }

    // Condition on consecutive relationships of a path, judged per search level for pairs.
    void setLazyPathRelPairPredicate(std::shared_ptr<LazyRelPairPredicate> predicate) {
        lazyPathRelPairPredicate = std::move(predicate);
    }
    LazyRelPairPredicate* getLazyPathRelPairPredicate() const {
        return lazyPathRelPairPredicate.get();
    }

    // The state of the pattern, (r, n | STATE s = ...), if it has one (G3 step 4).
    void setPathState(std::shared_ptr<PathState> state) { pathState = std::move(state); }
    PathState* getPathState() const { return pathState.get(); }

    bool exceedLimit() const { return !(counter == nullptr) && counter->exceedLimit(); }

public:
    FactorizedTablePool factorizedTablePool;

private:
    std::unique_ptr<common::NodeOffsetMaskMap> inputNodeMask = nullptr;
    std::unique_ptr<common::NodeOffsetMaskMap> outputNodeMask = nullptr;
    std::unique_ptr<common::NodeOffsetMaskMap> pathNodeMask = nullptr;
    std::shared_ptr<LazyNodePredicate> lazyPathNodePredicate = nullptr;
    std::shared_ptr<LazyNodePredicate> lazyOutputNodePredicate = nullptr;
    std::shared_ptr<LazyRelPredicate> lazyPathRelPredicate = nullptr;
    std::shared_ptr<LazyRelPairPredicate> lazyPathRelPairPredicate = nullptr;
    std::shared_ptr<PathState> pathState = nullptr;
};

} // namespace processor
} // namespace lbug
