#include "processor/operator/recursive_extend.h"

#include "common/types/internal_id_util.h"

#include <algorithm>
#include <set>
#include <tuple>

#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "catalog/catalog_entry/rel_group_catalog_entry.h"
#include "common/exception/interrupt.h"
#include "common/task_system/progress_bar.h"
#include "function/gds/auxiliary_state/path_auxiliary_state.h"
#include "function/gds/compute.h"
#include "function/gds/gds_function_collection.h"
#include "function/gds/gds_utils.h"
#include "main/client_context.h"
#include "processor/execution_context.h"
#include "processor/operator/lazy_node_predicate.h"
#include "processor/operator/step_evaluator.h"
#include "processor/result/factorized_table.h"
#include "storage/storage_manager.h"
#include "storage/table/node_table.h"
#include "transaction/transaction.h"

using namespace lbug::common;
using namespace lbug::binder;
using namespace lbug::function;

namespace lbug {
namespace processor {

void RecursiveExtendSharedState::resetForReuse() {
    if (counter != nullptr) {
        counter->reset();
    }
    factorizedTablePool.resetForReuse();
    if (lazyPathNodePredicate != nullptr) {
        lazyPathNodePredicate->resetForReuse();
    }
    if (lazyOutputNodePredicate != nullptr) {
        lazyOutputNodePredicate->resetForReuse();
    }
    if (lazyPathRelPredicate != nullptr) {
        lazyPathRelPredicate->resetForReuse();
    }
    if (lazyPathRelPairPredicate != nullptr) {
        lazyPathRelPairPredicate->resetForReuse();
    }
    if (pathState != nullptr) {
        pathState->resetForReuse();
    }
}

// All recursive join computation have the same vertex compute. This vertex compute writes
// result (could be dst, length or path) from a dst node ID to given source node ID.
class RJVertexCompute : public VertexCompute {
public:
    RJVertexCompute(storage::MemoryManager* mm, RecursiveExtendSharedState* sharedState,
        std::unique_ptr<RJOutputWriter> writer, table_id_set_t nbrTableIDSet)
        : mm{mm}, sharedState{sharedState}, writer{std::move(writer)},
          nbrTableIDSet{std::move(nbrTableIDSet)} {
        localFT = sharedState->factorizedTablePool.claimLocalTable(mm);
    }
    ~RJVertexCompute() override { sharedState->factorizedTablePool.returnLocalTable(localFT); }

    bool beginOnTable(table_id_t tableID) override {
        // Nbr node table IDs might be different from graph node table IDs
        // See comment below in RecursiveExtend::executeInternal.
        if (!nbrTableIDSet.contains(tableID)) {
            return false;
        }
        writer->beginWriting(tableID);
        return true;
    }

    void vertexCompute(offset_t startOffset, offset_t endOffset, table_id_t tableID) override {
        for (auto i = startOffset; i < endOffset; ++i) {
            if (sharedState->exceedLimit()) {
                return;
            }
            auto nodeID = nodeID_t{i, tableID};
            writer->write(*localFT, nodeID, sharedState->counter.get());
        }
    }

    void vertexCompute(table_id_t tableID) override {
        writer->write(*localFT, tableID, sharedState->counter.get());
    }

    std::unique_ptr<VertexCompute> copy() override {
        return std::make_unique<RJVertexCompute>(mm, sharedState, writer->copy(), nbrTableIDSet);
    }

private:
    storage::MemoryManager* mm;
    // Shared state storing ftables to materialize output.
    RecursiveExtendSharedState* sharedState;
    FactorizedTable* localFT;
    std::unique_ptr<RJOutputWriter> writer;
    table_id_set_t nbrTableIDSet;
};

static double getRJProgress(offset_t totalNumNodes, offset_t completedNumNodes) {
    if (totalNumNodes == 0) {
        return 0;
    }
    return (double)completedNumNodes / totalNumNodes;
}

static bool requireRelID(const RJAlgorithm& function,
    const RecursiveExtendSharedState& sharedState) {
    // The edge computes check the edges a relationship predicate judged by their IDs.
    if (sharedState.getLazyPathRelPredicate() != nullptr ||
        sharedState.getLazyPathRelPairPredicate() != nullptr) {
        return true;
    }
    if (function.getFunctionName() == WeightedSPPathsFunction::name ||
        function.getFunctionName() == SingleSPPathsFunction::name ||
        function.getFunctionName() == AllSPPathsFunction::name ||
        function.getFunctionName() == AllWeightedSPPathsFunction::name ||
        function.getFunctionName() == VarLenJoinsFunction::name) {
        return true;
    }
    return false;
}

static bool canUseFunctionalChainFastPath(const RJAlgorithm& function, const RJBindData& bindData,
    RecursiveExtendSharedState* sharedState) {
    if (function.getFunctionName() != VarLenJoinsFunction::name ||
        bindData.extendDirection != ExtendDirection::FWD || bindData.writePath ||
        bindData.semantic != PathSemantic::WALK || sharedState->getPathNodeMaskMap() != nullptr ||
        sharedState->getLazyPathNodePredicate() != nullptr ||
        sharedState->getLazyOutputNodePredicate() != nullptr ||
        sharedState->getLazyPathRelPredicate() != nullptr ||
        sharedState->getLazyPathRelPairPredicate() != nullptr) {
        return false;
    }
    const auto inputTableIDs = bindData.nodeInput->constCast<NodeExpression>().getTableIDs();
    const auto outputTableIDs = bindData.nodeOutput->constCast<NodeExpression>().getTableIDs();
    if (inputTableIDs.size() != 1 || outputTableIDs.size() != 1 ||
        inputTableIDs[0] != outputTableIDs[0]) {
        return false;
    }
    const auto relInfos = sharedState->graph->getRelInfos(inputTableIDs[0]);
    if (relInfos.size() != 1) {
        return false;
    }
    const auto& relInfo = relInfos[0];
    const auto* relGroup = relInfo.relGroupEntry->ptrCast<catalog::RelGroupCatalogEntry>();
    return relInfo.srcTableID == inputTableIDs[0] && relInfo.dstTableID == inputTableIDs[0] &&
           relGroup->getNumRelTables() == 1;
}

static void appendFunctionalChainRows(FactorizedTable& localTable,
    const std::vector<ValueVector*>& vectors, SelectionVector& selVector, uint64_t& numRows) {
    if (numRows == 0) {
        return;
    }
    selVector.setToUnfiltered(numRows);
    localTable.append(vectors);
    numRows = 0;
}

static bool tryExecuteFunctionalChainFastPath(ExecutionContext* context,
    const RJAlgorithm& function, const RJBindData& bindData,
    RecursiveExtendSharedState* sharedState) {
    if (!canUseFunctionalChainFastPath(function, bindData, sharedState)) {
        return false;
    }
    auto clientContext = context->clientContext;
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto graph = sharedState->graph.get();
    const auto nodeTableID = bindData.nodeInput->constCast<NodeExpression>().getTableIDs()[0];
    const auto maxOffset = graph->getMaxOffset(transaction, nodeTableID);
    const auto relInfo = graph->getRelInfos(nodeTableID)[0];

    std::vector<offset_t> nextOffsets(maxOffset, INVALID_OFFSET);
    auto relScanState = graph->prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
        nodeTableID, {} /* propertyColumnIDs */);
    auto isFunctionalChain = true;
    for (offset_t offset = 0; offset < maxOffset; ++offset) {
        const auto srcNodeID = nodeID_t{offset, nodeTableID};
        for (auto chunk : graph->scanFwd(srcNodeID, *relScanState)) {
            chunk.forEach([&](auto neighbors, auto, auto i) {
                const auto nbr = neighbors[i];
                if (nbr.tableID != nodeTableID || nbr.offset >= maxOffset) {
                    return;
                }
                if (nextOffsets[offset] != INVALID_OFFSET) {
                    isFunctionalChain = false;
                    return;
                }
                nextOffsets[offset] = nbr.offset;
            });
        }
        if (!isFunctionalChain) {
            return false;
        }
    }

    auto mm = storage::MemoryManager::Get(*clientContext);
    auto localTable = sharedState->factorizedTablePool.claimLocalTable(mm);
    auto state = std::make_shared<DataChunkState>(DEFAULT_VECTOR_CAPACITY);
    auto srcVector = std::make_unique<ValueVector>(LogicalType::INTERNAL_ID(), mm, state);
    auto dstVector = std::make_unique<ValueVector>(LogicalType::INTERNAL_ID(), mm, state);
    auto lengthVector = std::make_unique<ValueVector>(LogicalType::UINT16(), mm, state);
    std::vector<ValueVector*> vectors{srcVector.get(), dstVector.get(), lengthVector.get()};
    auto& selVector = state->getSelVectorUnsafe();
    uint64_t numRows = 0;

    auto outputMask = sharedState->getOutputNodeMaskMap();
    if (outputMask != nullptr) {
        outputMask->pin(nodeTableID);
    }
    const auto outputNodeAllowed = [&](offset_t offset) {
        if (outputMask == nullptr || !outputMask->hasPinnedMask() ||
            !outputMask->getPinnedMask()->isEnabled()) {
            return true;
        }
        return outputMask->getPinnedMask()->isMasked(offset);
    };
    const auto appendRow = [&](nodeID_t srcNodeID, nodeID_t dstNodeID, uint16_t length) {
        if (!outputNodeAllowed(dstNodeID.offset)) {
            return false;
        }
        srcVector->setValue<nodeID_t>(numRows, srcNodeID);
        dstVector->setValue<nodeID_t>(numRows, dstNodeID);
        lengthVector->setValue<uint16_t>(numRows, length);
        ++numRows;
        if (numRows == DEFAULT_VECTOR_CAPACITY) {
            appendFunctionalChainRows(*localTable, vectors, selVector, numRows);
        }
        if (sharedState->counter != nullptr) {
            sharedState->counter->increase(1);
            return sharedState->counter->exceedLimit();
        }
        return false;
    };

    auto inputNodeMaskMap = sharedState->getInputNodeMaskMap();
    auto nodeTable = storage::StorageManager::Get(*clientContext)
                         ->getTable(nodeTableID)
                         ->ptrCast<storage::NodeTable>();
    const auto visitSource = [&](offset_t offset) {
        const auto srcNodeID = nodeID_t{offset, nodeTableID};
        if (bindData.lowerBound == 0 && appendRow(srcNodeID, srcNodeID, 0)) {
            return true;
        }
        auto nextOffset = nextOffsets[offset];
        auto length = 1u;
        for (; length < bindData.lowerBound && nextOffset != INVALID_OFFSET; ++length) {
            nextOffset = nextOffsets[nextOffset];
        }
        for (; length <= bindData.upperBound && nextOffset != INVALID_OFFSET; ++length) {
            if (appendRow(srcNodeID, nodeID_t{nextOffset, nodeTableID}, length)) {
                return true;
            }
            nextOffset = nextOffsets[nextOffset];
        }
        return false;
    };
    if (inputNodeMaskMap != nullptr && inputNodeMaskMap->containsTableID(nodeTableID) &&
        inputNodeMaskMap->getOffsetMask(nodeTableID)->isEnabled()) {
        auto mask = inputNodeMaskMap->getOffsetMask(nodeTableID);
        for (const auto offset : mask->range(0, maxOffset)) {
            if (visitSource(offset)) {
                break;
            }
        }
    } else {
        for (offset_t offset = 0; offset < maxOffset; ++offset) {
            if (!nodeTable->isVisible(transaction, offset)) {
                continue;
            }
            if (visitSource(offset)) {
                break;
            }
        }
    }
    appendFunctionalChainRows(*localTable, vectors, selVector, numRows);
    sharedState->factorizedTablePool.returnLocalTable(localTable);
    sharedState->factorizedTablePool.mergeLocalTables();
    return true;
}

// Scans of every relationship table of a graph in a search direction, by the node table they
// extend from, without properties.
class NbrScanner {
public:
    NbrScanner(graph::Graph& graph, ExtendDirection direction) : graph{graph} {
        for (auto tableID : graph.getNodeTableIDs()) {
            for (auto& relInfo : graph.getRelInfos(tableID)) {
                if (direction != ExtendDirection::BWD) {
                    scans[relInfo.srcTableID].push_back({true,
                        graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                            relInfo.dstTableID, {} /* relProperties */)});
                }
                if (direction != ExtendDirection::FWD) {
                    scans[relInfo.dstTableID].push_back({false,
                        graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                            relInfo.srcTableID, {} /* relProperties */)});
                }
            }
        }
    }

    // Calls f with every neighbour of every node (with repeats).
    template<typename F>
    void forEachNbr(const std::vector<nodeID_t>& nodeIDs, F&& f) {
        auto visit = [&](auto neighbors, auto, auto i) { f(neighbors[i]); };
        for (auto& nodeID : nodeIDs) {
            auto it = scans.find(nodeID.tableID);
            if (it == scans.end()) {
                continue;
            }
            for (auto& scan : it->second) {
                if (scan.fwd) {
                    for (auto chunk : graph.scanFwd(nodeID, *scan.state)) {
                        chunk.forEach(visit);
                    }
                } else {
                    for (auto chunk : graph.scanBwd(nodeID, *scan.state)) {
                        chunk.forEach(visit);
                    }
                }
            }
        }
    }

private:
    struct Scan {
        bool fwd;
        std::unique_ptr<graph::NbrScanState> state;
    };
    graph::Graph& graph;
    table_id_map_t<std::vector<Scan>> scans;
};

// Whether a node may be written as the end of a path: it is in a table of the output node and in
// the output node mask, if there is one.
static bool isPossibleOutputNode(nodeID_t nodeID, const table_id_set_t& outputTableIDs,
    const NodeOffsetMaskMap* outputNodeMask) {
    if (!outputTableIDs.contains(nodeID.tableID)) {
        return false;
    }
    if (outputNodeMask == nullptr || !outputNodeMask->containsTableID(nodeID.tableID)) {
        return true;
    }
    auto mask = outputNodeMask->getOffsetMask(nodeID.tableID);
    return !mask->isEnabled() || mask->isMasked(nodeID.offset);
}

static bool isShortestPath(const RJAlgorithm& function) {
    return function.getFunctionName() != VarLenJoinsFunction::name;
}

// The nodes the next iteration of a search extends, i.e. the ones reached in the previous
// iteration, sorted so that batches of model requests do not depend on hash order.
static std::vector<nodeID_t> getCurrentFrontierNodes(FrontierPair& frontierPair,
    const graph::Graph& graph, transaction::Transaction* transaction) {
    std::vector<nodeID_t> result;
    for (auto tableID : graph.getNodeTableIDs()) {
        frontierPair.pinCurrentFrontier(tableID);
        if (frontierPair.getState() == GDSDensityState::SPARSE) {
            for (auto offset : frontierPair.getActiveNodesOnCurrentFrontier()) {
                result.push_back(nodeID_t{offset, tableID});
            }
        } else {
            auto maxOffset = graph.getMaxOffset(transaction, tableID);
            for (offset_t offset = 0; offset < maxOffset; ++offset) {
                if (frontierPair.isActiveOnCurrentFrontier(offset)) {
                    result.push_back(nodeID_t{offset, tableID});
                }
            }
        }
    }
    std::sort(result.begin(), result.end());
    return result;
}

// The nodes the output writer may write a path to after a search from sourceNodeID: nodes in the
// output node mask that were reached by a path no shorter than the lower bound, and the source
// itself if empty paths are allowed.
static std::vector<nodeID_t> getReachedOutputNodes(BaseBFSGraph& bfsGraph, nodeID_t sourceNodeID,
    const RJBindData& bindData, const graph::Graph& graph,
    transaction::Transaction* transaction, const NodeOffsetMaskMap* outputNodeMask) {
    auto inOutputNodeMask = [&](nodeID_t nodeID) {
        if (outputNodeMask == nullptr || !outputNodeMask->containsTableID(nodeID.tableID)) {
            return true;
        }
        auto mask = outputNodeMask->getOffsetMask(nodeID.tableID);
        return !mask->isEnabled() || mask->isMasked(nodeID.offset);
    };
    auto reachedWithinBounds = [&](ParentList* parent) {
        for (; parent != nullptr; parent = parent->getNextPtr()) {
            if (parent->getIter() >= bindData.lowerBound) {
                return true;
            }
        }
        return false;
    };
    std::vector<nodeID_t> result;
    auto graphTableIDs = graph.getNodeTableIDs();
    auto outputTableIDs = bindData.nodeOutput->constCast<NodeExpression>().getTableIDsSet();
    for (auto tableID : graphTableIDs) {
        if (!outputTableIDs.contains(tableID)) {
            continue;
        }
        bfsGraph.pinTableID(tableID);
        auto addIfReached = [&](offset_t offset, ParentList* parent) {
            auto nodeID = nodeID_t{offset, tableID};
            if (reachedWithinBounds(parent) && inOutputNodeMask(nodeID)) {
                result.push_back(nodeID);
            }
        };
        if (auto sparseGraph = dynamic_cast<SparseBFSGraph*>(&bfsGraph)) {
            for (auto& [offset, parent] : sparseGraph->getCurrentData()) {
                addIfReached(offset, parent);
            }
        } else {
            auto maxOffset = graph.getMaxOffset(transaction, tableID);
            for (offset_t offset = 0; offset < maxOffset; ++offset) {
                addIfReached(offset, bfsGraph.getParentListHead(offset));
            }
        }
    }
    if (bindData.lowerBound == 0 && outputTableIDs.contains(sourceNodeID.tableID) &&
        inOutputNodeMask(sourceNodeID)) {
        result.push_back(sourceNodeID);
    }
    std::sort(result.begin(), result.end());
    return result;
}

// The source nodes of the per-source searches, in the order executeInternal visits them.
static std::vector<nodeID_t> getSourceNodes(main::ClientContext* clientContext,
    const RJBindData& bindData, const RecursiveExtendSharedState& sharedState) {
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto graph = sharedState.graph.get();
    auto inputNodeMaskMap = sharedState.getInputNodeMaskMap();
    auto inputNodeTableIDSet = bindData.nodeInput->constCast<NodeExpression>().getTableIDsSet();
    std::vector<nodeID_t> result;
    for (auto tableID : graph->getNodeTableIDs()) {
        if (!inputNodeTableIDSet.contains(tableID)) {
            continue;
        }
        auto maxOffset = graph->getMaxOffset(transaction, tableID);
        if (inputNodeMaskMap && inputNodeMaskMap->getOffsetMask(tableID)->isEnabled()) {
            for (auto offset : inputNodeMaskMap->getOffsetMask(tableID)->range(0, maxOffset)) {
                result.push_back(nodeID_t{offset, tableID});
            }
        } else {
            auto nodeTable = storage::StorageManager::Get(*clientContext)
                                 ->getTable(tableID)
                                 ->ptrCast<storage::NodeTable>();
            for (offset_t offset = 0; offset < maxOffset; ++offset) {
                if (nodeTable->isVisible(transaction, offset)) {
                    result.push_back(nodeID_t{offset, tableID});
                }
            }
        }
    }
    return result;
}

// Judge the lazy predicates for all sources at once, before the per-source searches. A search
// from all sources together that extends only the nodes passing the path node predicate reaches,
// at each level, exactly the union of what the per-source searches reach at that level: each
// per-source frontier is the neighbourhood of the passing part of the previous one, and union
// distributes over both. So judging these sets asks the model about the same nodes as the
// per-source searches, but in one round of requests per level instead of one per source and
// level. The per-source searches then find every answer already stored.
// A shortest path search from a source s judges a node X before extending it, when X is less than
// the upper bound away from s through passing nodes, which is when X is in one of these levels
// below the last one.
static void judgeLazyPredicatesForAllSources(main::ClientContext* clientContext,
    const RJAlgorithm& function, const RJBindData& bindData,
    RecursiveExtendSharedState& sharedState, const std::vector<nodeID_t>& sources) {
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto graph = sharedState.graph.get();
    auto pathNodePredicate = sharedState.getLazyPathNodePredicate();
    auto outputNodePredicate = sharedState.getLazyOutputNodePredicate();
    auto pathRelPredicate = sharedState.getLazyPathRelPredicate();
    auto pairPredicate = sharedState.getLazyPathRelPairPredicate();
    // With a condition on consecutive edges, the passing edges that reached each node of the
    // current level: a node follows an edge only after one of them that the pair passes.
    internal_id_map_t<std::vector<relID_t>> reachedBy;
    auto shortestPath = isShortestPath(function);
    auto outputNodeMask = sharedState.getOutputNodeMaskMap();
    auto outputTableIDs = bindData.nodeOutput->constCast<NodeExpression>().getTableIDsSet();
    auto nbrScanner = NbrScanner(*graph, bindData.extendDirection);
    table_id_map_t<std::vector<bool>> inLevel;
    for (auto tableID : graph->getNodeTableIDs()) {
        inLevel[tableID].assign(graph->getMaxOffset(transaction, tableID), false);
    }
    std::vector<nodeID_t> outputCandidates;
    if (bindData.lowerBound == 0) {
        outputCandidates = sources;
    }
    auto toExtend = sources;
    for (auto level = 1u; level <= bindData.upperBound && !toExtend.empty(); ++level) {
        std::vector<nodeID_t> reached;
        auto addReached = [&](nodeID_t nbrNodeID) {
            auto marks = inLevel.find(nbrNodeID.tableID);
            if (marks == inLevel.end() || nbrNodeID.offset >= marks->second.size() ||
                marks->second[nbrNodeID.offset]) {
                return;
            }
            marks->second[nbrNodeID.offset] = true;
            reached.push_back(nbrNodeID);
        };
        if (pairPredicate != nullptr) {
            if (pathRelPredicate != nullptr) {
                pathRelPredicate->resolve(*graph, toExtend, bindData.extendDirection);
            }
            std::vector<LazyRelPairPredicate::Step> steps;
            if (level == 1) {
                steps = pairPredicate->scanSteps(*graph, toExtend, bindData.extendDirection,
                    pathRelPredicate);
            } else {
                std::vector<std::pair<nodeID_t, std::vector<relID_t>>> nodes;
                for (auto& nodeID : toExtend) {
                    auto it = reachedBy.find(nodeID);
                    nodes.emplace_back(nodeID,
                        it != reachedBy.end() ? it->second : std::vector<relID_t>{});
                }
                pairPredicate->resolve(*graph, nodes, bindData.extendDirection, pathRelPredicate,
                    &steps);
            }
            internal_id_map_t<std::vector<relID_t>> nextReachedBy;
            for (auto& [nodeID, relID, nbrNodeID] : steps) {
                if (level > 1) {
                    auto& reaching = reachedBy[nodeID];
                    if (std::none_of(reaching.begin(), reaching.end(),
                            [&](relID_t first) { return pairPredicate->passes(first, relID); })) {
                        continue;
                    }
                }
                nextReachedBy[nbrNodeID].push_back(relID);
                addReached(nbrNodeID);
            }
            reachedBy = std::move(nextReachedBy);
        } else if (pathRelPredicate != nullptr) {
            // Judge the edges of this level for all sources at once, then follow the passing ones.
            std::vector<std::pair<relID_t, nodeID_t>> edges;
            pathRelPredicate->resolve(*graph, toExtend, bindData.extendDirection, &edges);
            for (auto& [relID, nbrNodeID] : edges) {
                if (pathRelPredicate->passes(relID)) {
                    addReached(nbrNodeID);
                }
            }
        } else {
            nbrScanner.forEachNbr(toExtend, addReached);
        }
        for (auto& nodeID : reached) {
            inLevel.at(nodeID.tableID)[nodeID.offset] = false;
        }
        std::sort(reached.begin(), reached.end());
        if (level >= bindData.lowerBound) {
            outputCandidates.insert(outputCandidates.end(), reached.begin(), reached.end());
        }
        if (level == bindData.upperBound) {
            break;
        }
        if (pathNodePredicate == nullptr) {
            // A shortest path search does not extend nodes outside the path node mask either.
            auto mask = sharedState.getPathNodeMaskMap();
            if (shortestPath && mask != nullptr) {
                std::erase_if(reached, [&](nodeID_t nodeID) { return !mask->valid(nodeID); });
            }
            toExtend = std::move(reached);
            continue;
        }
        pathNodePredicate->resolve(reached, sharedState.getPathNodeMaskMap());
        toExtend.clear();
        for (auto& nodeID : reached) {
            if (pathNodePredicate->passes(nodeID)) {
                toExtend.push_back(nodeID);
            }
        }
    }
    if (outputNodePredicate == nullptr) {
        return;
    }
    // The same candidates the per-source searches would collect (see getReachedOutputNodes).
    std::sort(outputCandidates.begin(), outputCandidates.end());
    outputCandidates.erase(std::unique(outputCandidates.begin(), outputCandidates.end()),
        outputCandidates.end());
    std::erase_if(outputCandidates, [&](nodeID_t nodeID) {
        return !isPossibleOutputNode(nodeID, outputTableIDs, outputNodeMask);
    });
    outputNodePredicate->resolve(outputCandidates);
}

// The paths of a pattern with a state, (r, n | STATE s = <update> ...), from a group of sources
// (G3 step 4). A path has a state at each node: the initial state at the source, and after each
// edge what the update gives for (the state before the edge, the edge, the node it reaches). The
// search extends path prefixes level by level, for all sources together, and asks the update once
// per distinct (state, edge, node) of a level, in batches. A prefix whose new state fails the
// conditions on the state ends there. The conditions on intermediate nodes and on relationships,
// the end node mask and the end node predicate apply as in a search without a state.
class StatePathSearch {
    static constexpr uint32_t NO_PARENT = UINT32_MAX;

    // A path from a source: its last node and edge, and the prefix before that edge.
    struct Prefix {
        nodeID_t node;
        relID_t rel;
        uint32_t parent;
        uint32_t source;
        PathState::state_t state;
        bool fwd;
    };
    // An edge a node can follow, with the values of the properties the update reads.
    struct ScannedEdge {
        relID_t relID;
        nodeID_t nbr;
        bool fwd;
        std::vector<std::unique_ptr<Value>> values;
    };

public:
    StatePathSearch(main::ClientContext* clientContext, const RJBindData& bindData,
        RecursiveExtendSharedState& sharedState)
        : clientContext{clientContext}, bindData{bindData}, sharedState{sharedState},
          graph{*sharedState.graph}, pathState{*sharedState.getPathState()},
          scans{graph, bindData.extendDirection, pathState.getScanProperties()},
          outputTableIDs{bindData.nodeOutput->constCast<NodeExpression>().getTableIDsSet()} {
        auto mm = storage::MemoryManager::Get(*clientContext);
        localTable = sharedState.factorizedTablePool.claimLocalTable(mm);
        auto addVector = [&](LogicalType type) {
            auto vector = std::make_unique<ValueVector>(std::move(type), mm);
            vector->state = DataChunkState::getSingleValueDataChunkState();
            vectors.push_back(vector.get());
            ownedVectors.push_back(std::move(vector));
            return vectors.back();
        };
        // The result columns of a variable-length join (see VarLenJoinsAlgorithm), then the state.
        srcVector = addVector(LogicalType::INTERNAL_ID());
        dstVector = addVector(LogicalType::INTERNAL_ID());
        lengthVector = addVector(LogicalType::UINT16());
        if (bindData.writePath) {
            if (bindData.extendDirection == ExtendDirection::BOTH) {
                directionVector = addVector(LogicalType::LIST(LogicalType::BOOL()));
            }
            pathNodeIDsVector = addVector(LogicalType::LIST(LogicalType::INTERNAL_ID()));
            pathEdgeIDsVector = addVector(LogicalType::LIST(LogicalType::INTERNAL_ID()));
        }
        stateVector = addVector(LogicalType::STRING());
    }

    ~StatePathSearch() { sharedState.factorizedTablePool.returnLocalTable(localTable); }

    void run(const std::vector<nodeID_t>& sources) {
        prefixes.clear();
        auto initial = pathState.getInitialState();
        if (!pathState.passes(initial)) {
            return;
        }
        std::vector<uint32_t> frontier;
        for (auto& source : sources) {
            frontier.push_back(prefixes.size());
            prefixes.push_back(Prefix{source, relID_t{}, NO_PARENT,
                static_cast<uint32_t>(prefixes.size()), initial, true});
        }
        if (bindData.lowerBound == 0 && !write(frontier)) {
            return;
        }
        for (auto level = 1u; level <= bindData.upperBound && !frontier.empty(); ++level) {
            if (clientContext->interrupted()) {
                throw InterruptException{};
            }
            frontier = extend(frontier, level);
            if (level >= bindData.lowerBound && !write(frontier)) {
                return;
            }
        }
    }

private:
    // The prefixes one edge longer than the given ones, which have level - 1 edges.
    std::vector<uint32_t> extend(std::vector<uint32_t> frontier, uint32_t level) {
        // The end nodes of the prefixes become intermediate nodes: they must pass the conditions
        // on intermediate nodes. The sources (level 1) are not intermediate nodes.
        if (level >= 2) {
            auto mask = sharedState.getPathNodeMaskMap();
            auto nodes = distinctNodes(frontier);
            auto predicate = sharedState.getLazyPathNodePredicate();
            if (predicate != nullptr) {
                predicate->resolve(nodes, mask);
            }
            std::erase_if(frontier, [&](uint32_t idx) {
                auto nodeID = prefixes[idx].node;
                if (mask != nullptr &&
                    !(mask->containsTableID(nodeID.tableID) && mask->valid(nodeID))) {
                    return true;
                }
                if (predicate != nullptr && !predicate->passes(nodeID)) {
                    return true;
                }
                return !canExtendAcyclic(idx);
            });
        }
        auto nodes = distinctNodes(frontier);
        auto relPredicate = sharedState.getLazyPathRelPredicate();
        if (relPredicate != nullptr) {
            relPredicate->resolve(graph, nodes, bindData.extendDirection);
        }
        internal_id_map_t<std::vector<ScannedEdge>> edgesOf;
        for (auto& nodeID : nodes) {
            auto& edges = edgesOf[nodeID];
            scans.forEachEdge(nodeID, [&](auto nbrNodeIDs, auto propertyVectors, auto i,
                                          bool fwd) {
                auto relID = propertyVectors[0]->template getValue<relID_t>(i);
                if (relPredicate != nullptr && !relPredicate->passes(relID)) {
                    return;
                }
                ScannedEdge edge;
                edge.relID = relID;
                edge.nbr = nbrNodeIDs[i];
                edge.fwd = fwd;
                for (auto k = 0u; k < pathState.getScanProperties().size(); ++k) {
                    edge.values.push_back(propertyVectors[k]->getAsValue(i));
                }
                edges.push_back(std::move(edge));
            });
        }
        // The steps of this level, and the ones whose new state is not known yet, each once.
        std::vector<std::pair<uint32_t, const ScannedEdge*>> candidates;
        std::vector<StepEvaluator::Step> steps;
        std::vector<PathState::state_t> before;
        std::set<std::tuple<PathState::state_t, relID_t, nodeID_t>> asked;
        for (auto idx : frontier) {
            auto& prefix = prefixes[idx];
            for (auto& edge : edgesOf.at(prefix.node)) {
                if (bindData.semantic == PathSemantic::TRAIL && usesEdge(idx, edge.relID)) {
                    continue;
                }
                candidates.emplace_back(idx, &edge);
                if (pathState.isResolved(prefix.state, edge.relID, edge.nbr) ||
                    !asked.emplace(prefix.state, edge.relID, edge.nbr).second) {
                    continue;
                }
                StepEvaluator::Step step;
                step.state = pathState.getText(prefix.state);
                step.relID = edge.relID;
                step.src = edge.fwd ? prefix.node : edge.nbr;
                step.dst = edge.fwd ? edge.nbr : prefix.node;
                step.node = edge.nbr;
                for (auto& value : edge.values) {
                    step.values.push_back(value->copy());
                }
                steps.push_back(std::move(step));
                before.push_back(prefix.state);
            }
        }
        pathState.resolve(steps, before);
        std::vector<uint32_t> next;
        for (auto& [idx, edge] : candidates) {
            auto state = pathState.next(prefixes[idx].state, edge->relID, edge->nbr);
            if (state == PathState::INVALID_STATE || !pathState.passes(state)) {
                continue;
            }
            next.push_back(prefixes.size());
            prefixes.push_back(
                Prefix{edge->nbr, edge->relID, idx, prefixes[idx].source, state, edge->fwd});
        }
        return next;
    }

    // Writes the given prefixes as paths, if their last node can be the end of one. False once
    // the LIMIT is reached.
    bool write(const std::vector<uint32_t>& frontier) {
        auto outputNodeMask = sharedState.getOutputNodeMaskMap();
        std::vector<uint32_t> toWrite;
        for (auto idx : frontier) {
            if (isPossibleOutputNode(prefixes[idx].node, outputTableIDs, outputNodeMask)) {
                toWrite.push_back(idx);
            }
        }
        auto predicate = sharedState.getLazyOutputNodePredicate();
        if (predicate != nullptr) {
            predicate->resolve(distinctNodes(toWrite));
        }
        for (auto idx : toWrite) {
            if (predicate != nullptr && !predicate->passes(prefixes[idx].node)) {
                continue;
            }
            writePath(idx);
            if (sharedState.counter != nullptr) {
                sharedState.counter->increase(1);
                if (sharedState.counter->exceedLimit()) {
                    return false;
                }
            }
        }
        return true;
    }

    void writePath(uint32_t idx) {
        // The prefixes of the path, from the first edge to the last.
        std::vector<uint32_t> chain;
        for (auto i = idx; prefixes[i].parent != NO_PARENT; i = prefixes[i].parent) {
            chain.push_back(i);
        }
        std::reverse(chain.begin(), chain.end());
        auto length = chain.size();
        srcVector->setValue<nodeID_t>(0, prefixes[prefixes[idx].source].node);
        dstVector->setValue<nodeID_t>(0, prefixes[idx].node);
        lengthVector->setValue<uint16_t>(0, length);
        if (bindData.writePath) {
            auto addList = [](ValueVector* vector, uint64_t size) {
                vector->resetAuxiliaryBuffer();
                vector->setValue(0, ListVector::addList(vector, size));
                return ListVector::getDataVector(vector);
            };
            auto nodeIDs = addList(pathNodeIDsVector, length > 1 ? length - 1 : 0);
            auto edgeIDs = addList(pathEdgeIDsVector, length);
            auto directions = directionVector != nullptr ? addList(directionVector, length) :
                                                           nullptr;
            for (auto i = 0u; i < length; ++i) {
                auto& prefix = prefixes[chain[i]];
                edgeIDs->setValue(i, prefix.rel);
                if (directions != nullptr) {
                    directions->setValue(i, prefix.fwd);
                }
                if (i + 1 < length) {
                    nodeIDs->setValue(i, prefix.node);
                }
            }
        }
        stateVector->resetAuxiliaryBuffer();
        stateVector->setValue<std::string>(0, pathState.getText(prefixes[idx].state));
        localTable->append(vectors);
    }

    std::vector<nodeID_t> distinctNodes(const std::vector<uint32_t>& frontier) const {
        std::vector<nodeID_t> result;
        for (auto idx : frontier) {
            result.push_back(prefixes[idx].node);
        }
        std::sort(result.begin(), result.end());
        result.erase(std::unique(result.begin(), result.end()), result.end());
        return result;
    }

    bool usesEdge(uint32_t idx, relID_t relID) const {
        for (auto i = idx; prefixes[i].parent != NO_PARENT; i = prefixes[i].parent) {
            if (prefixes[i].rel == relID) {
                return true;
            }
        }
        return false;
    }

    // ACYCLIC: whether the prefix can get another edge. The rule is the one of a search without a
    // state (PathsOutputWriter::isAppendAcyclic), so that a state does not change which paths a
    // pattern has: the intermediate nodes of a path are pairwise distinct, its source and
    // destination are not checked. Another edge makes the last node of the prefix an intermediate
    // node, so it must differ from the intermediate nodes before it (not from the source).
    bool canExtendAcyclic(uint32_t idx) const {
        if (bindData.semantic != PathSemantic::ACYCLIC || prefixes[idx].parent == NO_PARENT) {
            return true;
        }
        for (auto i = prefixes[idx].parent; prefixes[i].parent != NO_PARENT;
             i = prefixes[i].parent) {
            if (prefixes[i].node == prefixes[idx].node) {
                return false;
            }
        }
        return true;
    }

private:
    main::ClientContext* clientContext;
    const RJBindData& bindData;
    RecursiveExtendSharedState& sharedState;
    graph::Graph& graph;
    PathState& pathState;
    EdgeScans scans;
    table_id_set_t outputTableIDs;
    std::vector<Prefix> prefixes;
    FactorizedTable* localTable;
    std::vector<std::unique_ptr<ValueVector>> ownedVectors;
    std::vector<ValueVector*> vectors;
    ValueVector* srcVector = nullptr;
    ValueVector* dstVector = nullptr;
    ValueVector* lengthVector = nullptr;
    ValueVector* directionVector = nullptr;
    ValueVector* pathNodeIDsVector = nullptr;
    ValueVector* pathEdgeIDsVector = nullptr;
    ValueVector* stateVector = nullptr;
};

void RecursiveExtend::executeWithState(ExecutionContext* context) {
    auto clientContext = context->clientContext;
    auto sources = getSourceNodes(clientContext, bindData, *sharedState);
    {
        auto search = StatePathSearch(clientContext, bindData, *sharedState);
        // Without a LIMIT all sources are searched together, so that each level asks the model in
        // one round. With a LIMIT, groups of sources that double in size: few sources may give
        // enough paths.
        size_t groupSize = sharedState->counter == nullptr ? sources.size() : 1;
        for (size_t begin = 0; begin < sources.size() && !sharedState->exceedLimit();) {
            auto end = std::min(sources.size(), begin + groupSize);
            search.run(std::vector<nodeID_t>(sources.begin() + begin, sources.begin() + end));
            begin = end;
            groupSize *= 2;
        }
    }
    sharedState->factorizedTablePool.mergeLocalTables();
}

void RecursiveExtend::executeInternal(ExecutionContext* context) {
    if (bindData.hasState()) {
        executeWithState(context);
        return;
    }
    if (tryExecuteFunctionalChainFastPath(context, *function, bindData, sharedState.get())) {
        return;
    }
    auto clientContext = context->clientContext;
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto progressBar = ProgressBar::Get(*clientContext);
    auto graph = sharedState->graph.get();
    auto inputNodeMaskMap = sharedState->getInputNodeMaskMap();
    offset_t totalNumNodes = 0;
    if (inputNodeMaskMap != nullptr) {
        totalNumNodes = inputNodeMaskMap->getNumMaskedNode();
    } else {
        for (auto& tableID : graph->getNodeTableIDs()) {
            auto nodeTable = storage::StorageManager::Get(*clientContext)
                                 ->getTable(tableID)
                                 ->ptrCast<storage::NodeTable>();
            auto maxOffset = graph->getMaxOffset(transaction, tableID);
            for (auto offset = 0u; offset < maxOffset; ++offset) {
                totalNumNodes += nodeTable->isVisible(transaction, offset);
            }
        }
    }
    if ((sharedState->getLazyPathNodePredicate() != nullptr ||
            sharedState->getLazyOutputNodePredicate() != nullptr ||
            sharedState->getLazyPathRelPredicate() != nullptr ||
            sharedState->getLazyPathRelPairPredicate() != nullptr) &&
        sharedState->counter == nullptr) {
        // With a LIMIT the per-source searches may stop early, so judging for all sources up
        // front could ask about nodes no search needs.
        auto sources = getSourceNodes(clientContext, bindData, *sharedState);
        if (sources.size() > 1) {
            judgeLazyPredicatesForAllSources(clientContext, *function, bindData, *sharedState,
                sources);
        }
    }
    std::vector<std::string> propertyNames;
    if (requireRelID(*function, *sharedState)) {
        propertyNames.push_back(InternalKeyword::ID);
    }
    if (bindData.weightPropertyExpr != nullptr) {
        propertyNames.push_back(
            bindData.weightPropertyExpr->ptrCast<PropertyExpression>()->getPropertyName());
    }
    offset_t completedNumNodes = 0;
    auto inputNodeTableIDSet = bindData.nodeInput->constCast<NodeExpression>().getTableIDsSet();
    for (auto& tableID : graph->getNodeTableIDs()) {
        // Input node table IDs could be different from graph node table IDs, e.g.
        // Given schema, student-knows->student, teacher-knows->teacher
        // MATCH (a:student)-[e*knows]->(b:student)
        // the graph node table IDs will include both student and teacher.
        if (!inputNodeTableIDSet.contains(tableID)) {
            continue;
        }
        auto calcFunc = [tableID, propertyNames, graph, context, transaction, this](
                            offset_t offset) {
            auto clientContext = context->clientContext;
            auto computeState = function->getComputeState(context, bindData, sharedState.get());
            auto sourceNodeID = nodeID_t{offset, tableID};
            computeState->initSource(sourceNodeID);
            std::function<void(FrontierPair&)> prepareIteration = nullptr;
            auto pathNodePredicate = sharedState->getLazyPathNodePredicate();
            auto pathRelPredicate = sharedState->getLazyPathRelPredicate();
            auto pairPredicate = sharedState->getLazyPathRelPairPredicate();
            auto outputNodePredicate = sharedState->getLazyOutputNodePredicate();
            auto shortestPath = isShortestPath(*function);
            // Shortest path searches: the nodes reached so far, for the output node predicate, and
            // the nodes the last iteration extended.
            std::vector<nodeID_t> reachedNodes;
            std::vector<nodeID_t> lastExtended;
            auto collectReached = shortestPath && outputNodePredicate != nullptr;
            if (pathNodePredicate != nullptr || pathRelPredicate != nullptr ||
                pairPredicate != nullptr || collectReached) {
                prepareIteration = [&](FrontierPair& frontierPair) {
                    auto nodeIDs = getCurrentFrontierNodes(frontierPair, *graph, transaction);
                    auto iter = frontierPair.getCurrentIter();
                    if (collectReached && iter >= 2) {
                        reachedNodes.insert(reachedNodes.end(), nodeIDs.begin(), nodeIDs.end());
                    }
                    // Before iteration i extends the nodes reached in iteration i - 1, judge them
                    // and drop the ones that fail: they are then not intermediate nodes of any
                    // path, but they stay reached, so they can still be the end of one. Iteration
                    // 1 extends the source, which is not an intermediate node. A shortest path
                    // search reaches each node once, so its edge compute checks the answers of
                    // the nodes it extends instead (SPPathFilter).
                    if (pathNodePredicate != nullptr && iter >= 2) {
                        pathNodePredicate->resolve(nodeIDs, sharedState->getPathNodeMaskMap());
                        std::erase_if(nodeIDs, [&](nodeID_t nodeID) {
                            if (pathNodePredicate->passes(nodeID)) {
                                return false;
                            }
                            if (!shortestPath) {
                                frontierPair.removeFromCurrentFrontier(nodeID);
                            }
                            return true;
                        });
                    } else if (shortestPath && iter >= 2) {
                        if (auto mask = sharedState->getPathNodeMaskMap()) {
                            std::erase_if(nodeIDs,
                                [&](nodeID_t nodeID) { return !mask->valid(nodeID); });
                        }
                    }
                    // Then judge, in one batch, the edges the remaining nodes are about to follow;
                    // the edge compute skips the ones that fail.
                    if (pathRelPredicate != nullptr) {
                        pathRelPredicate->resolve(*graph, nodeIDs, bindData.extendDirection);
                    }
                    // And the pairs (edge that reached a node in the previous iteration, edge it
                    // is about to follow); the edge compute follows an edge only after a reaching
                    // edge that the pair passes.
                    if (pairPredicate != nullptr && iter >= 2) {
                        auto bfsGraph = computeState->auxiliaryState->ptrCast<PathAuxiliaryState>()
                                            ->getBFSGraphManager()
                                            ->getCurrentGraph();
                        std::vector<std::pair<nodeID_t, std::vector<relID_t>>> nodes;
                        for (auto& nodeID : nodeIDs) {
                            std::vector<relID_t> reaching;
                            for (auto parent = bfsGraph->getParentListHead(nodeID);
                                 parent != nullptr; parent = parent->getNextPtr()) {
                                if (parent->getIter() == iter - 1) {
                                    reaching.push_back(parent->getEdgeID());
                                }
                            }
                            nodes.emplace_back(nodeID, std::move(reaching));
                        }
                        pairPredicate->resolve(*graph, nodes, bindData.extendDirection,
                            pathRelPredicate);
                    }
                    lastExtended = std::move(nodeIDs);
                };
            }
            GDSUtils::runRecursiveJoinEdgeCompute(context, *computeState, graph,
                bindData.extendDirection, bindData.upperBound, sharedState->getOutputNodeMaskMap(),
                propertyNames, prepareIteration);
            if (collectReached) {
                // The nodes the last iteration reached are the neighbours of the nodes it
                // extended, through passing edges. Judge all reached end nodes at once, so the
                // writer only looks answers up.
                if (pathRelPredicate != nullptr) {
                    std::vector<std::pair<relID_t, nodeID_t>> edges;
                    pathRelPredicate->resolve(*graph, lastExtended, bindData.extendDirection,
                        &edges);
                    for (auto& [relID, nbrNodeID] : edges) {
                        if (pathRelPredicate->passes(relID)) {
                            reachedNodes.push_back(nbrNodeID);
                        }
                    }
                } else {
                    NbrScanner(*graph, bindData.extendDirection)
                        .forEachNbr(lastExtended,
                            [&](nodeID_t nbrNodeID) { reachedNodes.push_back(nbrNodeID); });
                }
                auto outputTableIDs =
                    bindData.nodeOutput->constCast<NodeExpression>().getTableIDsSet();
                std::sort(reachedNodes.begin(), reachedNodes.end());
                reachedNodes.erase(std::unique(reachedNodes.begin(), reachedNodes.end()),
                    reachedNodes.end());
                std::erase_if(reachedNodes, [&](nodeID_t nodeID) {
                    return nodeID == sourceNodeID ||
                           !isPossibleOutputNode(nodeID, outputTableIDs,
                               sharedState->getOutputNodeMaskMap());
                });
                outputNodePredicate->resolve(reachedNodes);
            } else if (outputNodePredicate != nullptr) {
                // Judge all reached end nodes at once, so the writer only looks answers up.
                auto bfsGraph = computeState->auxiliaryState->ptrCast<PathAuxiliaryState>()
                                    ->getBFSGraphManager()
                                    ->getCurrentGraph();
                outputNodePredicate->resolve(getReachedOutputNodes(*bfsGraph, sourceNodeID,
                    bindData, *graph, transaction, sharedState->getOutputNodeMaskMap()));
            }
            auto writer = function->getOutputWriter(context, bindData, *computeState, sourceNodeID,
                sharedState.get());
            auto vertexCompute = std::make_unique<RJVertexCompute>(
                storage::MemoryManager::Get(*clientContext), sharedState.get(), writer->copy(),
                bindData.nodeOutput->constCast<NodeExpression>().getTableIDsSet());
            GDSUtils::runVertexCompute(context, computeState->frontierPair->getState(), graph,
                *vertexCompute);
        };
        auto maxOffset = graph->getMaxOffset(transaction, tableID);
        if (inputNodeMaskMap && inputNodeMaskMap->getOffsetMask(tableID)->isEnabled()) {
            for (const auto& offset :
                inputNodeMaskMap->getOffsetMask(tableID)->range(0, maxOffset)) {
                calcFunc(offset);
                progressBar->updateProgress(context->queryID,
                    getRJProgress(totalNumNodes, completedNumNodes++));
                if (sharedState->exceedLimit()) {
                    break;
                }
            }
        } else {
            auto nodeTable = storage::StorageManager::Get(*clientContext)
                                 ->getTable(tableID)
                                 ->ptrCast<storage::NodeTable>();
            for (auto offset = 0u; offset < maxOffset; ++offset) {
                if (!nodeTable->isVisible(transaction, offset)) {
                    continue;
                }
                calcFunc(offset);
                progressBar->updateProgress(context->queryID,
                    getRJProgress(totalNumNodes, completedNumNodes++));
                if (sharedState->exceedLimit()) {
                    break;
                }
            }
        }
    }
    sharedState->factorizedTablePool.mergeLocalTables();
}

} // namespace processor
} // namespace lbug
