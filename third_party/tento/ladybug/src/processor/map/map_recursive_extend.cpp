#include "binder/binder.h"
#include "binder/expression/expression_util.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression_visitor.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/table_catalog_entry.h"
#include "graph/on_disk_graph.h"
#include "planner/operator/extend/logical_recursive_extend.h"
#include "planner/operator/sip/logical_semi_masker.h"
#include "processor/operator/lazy_node_predicate.h"
#include "processor/operator/recursive_extend.h"
#include "processor/operator/step_evaluator.h"
#include "processor/plan_mapper.h"
#include "storage/storage_manager.h"
#include "transaction/transaction.h"

using namespace lbug::planner;
using namespace lbug::graph;
using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace processor {

std::unique_ptr<NodeOffsetMaskMap> createNodeOffsetMaskMap(const Expression& expr,
    PlanMapper* mapper) {
    auto& node = expr.constCast<NodeExpression>();
    auto maskMap = std::make_unique<NodeOffsetMaskMap>();
    for (auto tableID : node.getTableIDs()) {
        maskMap->addMask(tableID, mapper->createSemiMask(tableID));
    }
    return maskMap;
}

std::unique_ptr<PhysicalOperator> PlanMapper::mapRecursiveExtend(
    const LogicalOperator* logicalOperator) {
    auto& extend = logicalOperator->constCast<LogicalRecursiveExtend>();
    auto& bindData = extend.getBindData();
    auto columns = extend.getResultColumns();
    auto tableSchema = createFlatFTableSchema(columns, *extend.getSchema());
    auto table = std::make_shared<FactorizedTable>(storage::MemoryManager::Get(*clientContext),
        tableSchema.copy());
    auto graph = std::make_unique<OnDiskGraph>(clientContext, bindData.graphEntry.copy());
    auto sharedState =
        std::make_shared<RecursiveExtendSharedState>(table, std::move(graph), extend.getLimitNum());
    if (extend.hasInputNodeMask()) {
        sharedState->setInputNodeMask(createNodeOffsetMaskMap(*bindData.nodeInput, this));
    }
    if (extend.hasOutputNodeMask()) {
        sharedState->setOutputNodeMask(createNodeOffsetMaskMap(*bindData.nodeOutput, this));
    }
    if (!extend.getLazyPathNodePredicates().empty()) {
        sharedState->setLazyPathNodePredicate(LazyNodePredicate::create(clientContext,
            *extend.getPathNode(), extend.getLazyPathNodePredicates()));
    }
    if (!extend.getLazyPathRelPredicates().empty()) {
        auto collector = PropertyExprCollector();
        for (auto& predicate : extend.getLazyPathRelPredicates()) {
            collector.visit(predicate);
        }
        // The stored endpoints of the scanned edges, if a predicate passes the relationship to
        // llm() with them ({{r, INC}}).
        std::shared_ptr<Expression> srcNode, dstNode;
        if (!bindData.graphEntry.relInfos.empty()) {
            auto& rel = bindData.graphEntry.relInfos[0].nodeOrRel->constCast<RelExpression>();
            srcNode = rel.getScanSrcNode();
            dstNode = rel.getScanDstNode();
        }
        // A predicate may also use an endpoint as a whole ({{start_node(r)}}), which is
        // evaluated from its internal ID and properties.
        auto properties = collector.getPropertyExprs();
        for (auto& endpoint : {srcNode, dstNode}) {
            if (endpoint != nullptr) {
                properties.push_back(endpoint->constCast<NodeExpression>().getInternalID());
            }
        }
        sharedState->setLazyPathRelPredicate(
            std::make_shared<LazyRelPredicate>(clientContext, extend.getLazyPathRelPredicates(),
                ExpressionUtil::removeDuplication(properties), srcNode, dstNode));
    }
    if (!extend.getLazyPathRelPairPredicates().empty()) {
        auto& rel = bindData.graphEntry.relInfos[0].nodeOrRel->constCast<RelExpression>();
        auto collector = PropertyExprCollector();
        for (auto& predicate : extend.getLazyPathRelPairPredicates()) {
            collector.visit(predicate);
        }
        auto properties = collector.getPropertyExprs();
        // Whole endpoints are evaluated from their internal IDs and properties.
        for (auto* r : std::vector<const RelExpression*>{&rel, rel.getPreviousRel().get()}) {
            properties.push_back(r->getInternalID());
            for (auto& endpoint : {r->getScanSrcNode(), r->getScanDstNode()}) {
                if (endpoint != nullptr) {
                    properties.push_back(endpoint->getInternalID());
                }
            }
        }
        sharedState->setLazyPathRelPairPredicate(std::make_shared<LazyRelPairPredicate>(
            clientContext, extend.getLazyPathRelPairPredicates(),
            ExpressionUtil::removeDuplication(properties), rel, *rel.getPreviousRel(),
            bindData.flipPath));
    }
    if (!extend.getLazyOutputNodePredicates().empty()) {
        sharedState->setLazyOutputNodePredicate(LazyNodePredicate::create(clientContext,
            *bindData.nodeOutput, extend.getLazyOutputNodePredicates()));
    }
    if (bindData.hasState()) {
        sharedState->setPathState(std::make_shared<PathState>(clientContext, bindData));
    }
    auto printInfo = std::make_unique<RecursiveExtendPrintInfo>(extend.getExpressionsForPrinting());
    auto recursiveExtend = std::make_unique<RecursiveExtend>(extend.getFunction().copy(), bindData,
        sharedState, getOperatorID(), std::move(printInfo));
    // Map node predicate pipeline
    if (extend.hasNodePredicate()) {
        addOperatorMapping(logicalOperator, recursiveExtend.get());
        sharedState->setPathNodeMask(std::make_unique<NodeOffsetMaskMap>());
        auto maskMap = sharedState->getPathNodeMaskMap();
        DASSERT(extend.getNumChildren() == 1);
        auto logicalRoot = extend.getChild(0);
        DASSERT(logicalRoot->getNumChildren() == 1 &&
                logicalRoot->getChild(0)->getOperatorType() == LogicalOperatorType::SEMI_MASKER);
        auto logicalSemiMasker = logicalRoot->getChild(0)->ptrCast<LogicalSemiMasker>();
        logicalSemiMasker->addTarget(logicalOperator);
        for (auto tableID : logicalSemiMasker->getNodeTableIDs()) {
            maskMap->addMask(tableID, createSemiMask(tableID));
        }
        auto root = mapOperator(logicalRoot.get());
        recursiveExtend->addChild(std::move(root));
        eraseOperatorMapping(logicalOperator);
    }
    logicalOpToPhysicalOpMap.insert({logicalOperator, recursiveExtend.get()});
    physical_op_vector_t children;
    children.push_back(std::move(recursiveExtend));
    return createFTableScanAligned(columns, extend.getSchema(), table, DEFAULT_VECTOR_CAPACITY,
        std::move(children));
}

} // namespace processor
} // namespace lbug
