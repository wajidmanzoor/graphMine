#pragma once

#include "function/gds/rec_joins.h"
#include "planner/operator/logical_operator.h"

namespace lbug {
namespace planner {

class LogicalRecursiveExtend final : public LogicalOperator {
    static constexpr LogicalOperatorType operatorType_ = LogicalOperatorType::RECURSIVE_EXTEND;

public:
    LogicalRecursiveExtend(std::unique_ptr<function::RJAlgorithm> function,
        const function::RJBindData& bindData, binder::expression_vector resultColumns)
        : LogicalOperator{operatorType_}, function{std::move(function)}, bindData{bindData},
          resultColumns{std::move(resultColumns)}, limitNum{common::INVALID_LIMIT} {}

    void computeFlatSchema() override;
    void computeFactorizedSchema() override;

    void setFunction(std::unique_ptr<function::RJAlgorithm> func) { function = std::move(func); }
    const function::RJAlgorithm& getFunction() const { return *function; }

    const function::RJBindData& getBindData() const { return bindData; }
    function::RJBindData& getBindDataUnsafe() { return bindData; }

    void setResultColumns(binder::expression_vector exprs) { resultColumns = std::move(exprs); }
    binder::expression_vector getResultColumns() const { return resultColumns; }

    void setLimitNum(common::offset_t num) { limitNum = num; }
    common::offset_t getLimitNum() const { return limitNum; }

    bool hasInputNodeMask() const { return hasInputNodeMask_; }
    void setInputNodeMask() { hasInputNodeMask_ = true; }

    bool hasOutputNodeMask() const { return hasOutputNodeMask_; }
    void setOutputNodeMask() { hasOutputNodeMask_ = true; }

    bool hasNodePredicate() const { return !children.empty(); }

    // Conjuncts of the path node predicate that call an expensive function such as llm(). They
    // are judged during the search, only on the nodes about to be extended, instead of on the
    // whole node table by the node predicate pipeline.
    void setLazyPathNodePredicates(std::shared_ptr<binder::Expression> node,
        binder::expression_vector predicates) {
        pathNode = std::move(node);
        lazyPathNodePredicates = std::move(predicates);
    }
    std::shared_ptr<binder::Expression> getPathNode() const { return pathNode; }
    const binder::expression_vector& getLazyPathNodePredicates() const {
        return lazyPathNodePredicates;
    }

    // Conjuncts of the path relationship predicate that call an expensive function. They are
    // judged in batches, for all edges a search level is about to follow, instead of while
    // scanning the edges of one frontier node.
    void setLazyPathRelPredicates(binder::expression_vector predicates) {
        lazyPathRelPredicates = std::move(predicates);
    }
    const binder::expression_vector& getLazyPathRelPredicates() const {
        return lazyPathRelPredicates;
    }

    // Conjuncts on consecutive relationships (they use previous(r)), judged per search level for
    // pairs of edges (G3 step 2).
    void setLazyPathRelPairPredicates(binder::expression_vector predicates) {
        lazyPathRelPairPredicates = std::move(predicates);
    }
    const binder::expression_vector& getLazyPathRelPairPredicates() const {
        return lazyPathRelPairPredicates;
    }

    // Expensive predicates on the output node, judged only on the nodes the search reaches.
    void addLazyOutputNodePredicate(std::shared_ptr<binder::Expression> predicate) {
        lazyOutputNodePredicates.push_back(std::move(predicate));
    }
    const binder::expression_vector& getLazyOutputNodePredicates() const {
        return lazyOutputNodePredicates;
    }

    std::string getExpressionsForPrinting() const override;

    std::unique_ptr<LogicalOperator> copy() override {
        auto result =
            std::make_unique<LogicalRecursiveExtend>(function->copy(), bindData, resultColumns);
        result->limitNum = limitNum;
        result->hasInputNodeMask_ = hasInputNodeMask_;
        result->hasOutputNodeMask_ = hasOutputNodeMask_;
        result->pathNode = pathNode;
        result->lazyPathNodePredicates = lazyPathNodePredicates;
        result->lazyPathRelPredicates = lazyPathRelPredicates;
        result->lazyPathRelPairPredicates = lazyPathRelPairPredicates;
        result->lazyOutputNodePredicates = lazyOutputNodePredicates;
        return result;
    }

    // The recursive extend (a variable-length join or a shortest path search) below op whose
    // output node has the given internal ID, looking only through operators that keep or drop
    // rows independently of each other, so that dropping a row earlier does not change the
    // result; null if there is none. An expensive predicate on that node can then be judged only
    // for the nodes the search reaches (SemanticPathPruningOptimizer).
    static LogicalRecursiveExtend* findRecursiveExtendProducing(LogicalOperator* op,
        const binder::Expression& nodeID);

private:
    std::unique_ptr<function::RJAlgorithm> function;
    function::RJBindData bindData;
    binder::expression_vector resultColumns;

    common::offset_t limitNum; // TODO: remove this once recursive extend is pipelined.

    bool hasInputNodeMask_ = false;
    bool hasOutputNodeMask_ = false;

    std::shared_ptr<binder::Expression> pathNode = nullptr;
    binder::expression_vector lazyPathNodePredicates;
    binder::expression_vector lazyPathRelPredicates;
    binder::expression_vector lazyPathRelPairPredicates;
    binder::expression_vector lazyOutputNodePredicates;
};

} // namespace planner
} // namespace lbug
