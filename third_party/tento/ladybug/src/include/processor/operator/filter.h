#pragma once

#include <atomic>
#include <condition_variable>
#include <mutex>
#include <vector>

#include "expression_evaluator/expression_evaluator.h"
#include "processor/operator/filtering_operator.h"
#include "processor/operator/physical_operator.h"

namespace lbug {
namespace processor {

struct FilterPrintInfo final : OPPrintInfo {
    std::shared_ptr<binder::Expression> expression;
    // Rows after which the filter stops (see FilterLimitState); INVALID_LIMIT if it never does.
    uint64_t limitNum;
    // Whether it then judges the rows in the order they arrive (FilterLimitState::inInputOrder).
    bool limitInInputOrder;

    explicit FilterPrintInfo(std::shared_ptr<binder::Expression> expression,
        uint64_t limitNum = common::INVALID_LIMIT, bool limitInInputOrder = false)
        : expression{std::move(expression)}, limitNum{limitNum},
          limitInInputOrder{limitInInputOrder} {}

    std::string toString() const override;

    std::unique_ptr<OPPrintInfo> copy() const override {
        return std::unique_ptr<FilterPrintInfo>(new FilterPrintInfo(*this));
    }

private:
    FilterPrintInfo(const FilterPrintInfo& other)
        : OPPrintInfo{other}, expression{other.expression}, limitNum{other.limitNum},
          limitInInputOrder{other.limitInInputOrder} {}
};

// Shared by all copies of a Filter that may stop early because a LIMIT above it uses at most
// limitNum of its rows (see planner::LogicalFilter::getLimitNum). Set on predicates that call an
// expensive function such as llm(). A Projection that computes the single sort key
// llm_score(...) of an ORDER BY ... LIMIT uses it the same way; the rows that "pass" are then
// the rows with the best score (see ProjectionScoreLimit).
struct FilterLimitState {
    // Rows the LIMIT above uses at most (skip + limit).
    uint64_t limitNum;
    // Smallest slice of input rows to evaluate at once, e.g. the rows of one model request.
    uint64_t minSliceSize;
    // The share of rows assumed to pass before any row has been evaluated; it sizes the first
    // slice. One half for a predicate. For a score on a scale of n values, 1/n: the rows that
    // count are those with one particular value of the scale.
    double initialPassRate;
    // Whether the slices of a vector follow the order of its rows. They do when that order is one
    // the query asked for (an ORDER BY below the filter): the LIMIT then keeps the first rows
    // that pass. Otherwise which rows the LIMIT keeps is arbitrary, and the slices are drawn from
    // the vector in a shuffled order (see Filter::selectUntilLimit).
    bool inInputOrder;
    // Rows that passed the filter in all threads during the current execution.
    std::atomic<uint64_t> numSelected = 0;
    // The fields below are guarded by mtx. Threads evaluate one slice at a time, so that a slice
    // can be sized from the pass rate seen so far.
    std::mutex mtx;
    std::condition_variable sliceDone;
    bool isSliceInProgress = false;
    // Rows evaluated so far in all threads.
    uint64_t numEvaluated = 0;
    // The size beginSlice gave the previous slice; 0 before the first slice.
    uint64_t lastSliceSize = 0;

    FilterLimitState(uint64_t limitNum, uint64_t minSliceSize, bool inInputOrder = false,
        double initialPassRate = 0.5)
        : limitNum{limitNum}, minSliceSize{minSliceSize}, initialPassRate{initialPassRate},
          inInputOrder{inInputOrder} {}

    bool isSatisfied() const { return numSelected.load() >= limitNum; }

    void reset() {
        std::lock_guard lck{mtx};
        numSelected.store(0);
        isSliceInProgress = false;
        numEvaluated = 0;
        lastSliceSize = 0;
    }

    // Waits until no other thread evaluates a slice, then claims the next one and returns its
    // size, or 0 if enough rows have passed.
    uint64_t beginSlice();
    void endSlice(uint64_t numRowsEvaluated, uint64_t numRowsSelected);

    // A fixed pseudo-random order of the positions: the same for the same number of rows, in
    // every execution and on every platform.
    static void shuffle(std::vector<common::sel_t>& positions);
};

class Filter final : public PhysicalOperator, public SelVectorOverWriter {
    static constexpr PhysicalOperatorType type_ = PhysicalOperatorType::FILTER;

public:
    Filter(std::unique_ptr<evaluator::ExpressionEvaluator> expressionEvaluator,
        uint32_t dataChunkToSelectPos, std::unique_ptr<PhysicalOperator> child, uint32_t id,
        std::unique_ptr<OPPrintInfo> printInfo,
        std::shared_ptr<FilterLimitState> limitState = nullptr)
        : PhysicalOperator{type_, std::move(child), id, std::move(printInfo)},
          expressionEvaluator{std::move(expressionEvaluator)},
          dataChunkToSelectPos(dataChunkToSelectPos), limitState{std::move(limitState)} {}

    void initGlobalStateInternal(ExecutionContext* /*context*/) override {
        // Runs once per execution, so a re-executed cached plan starts counting from zero.
        if (limitState != nullptr) {
            limitState->reset();
        }
    }

    void initLocalStateInternal(ResultSet* resultSet, ExecutionContext* context) override;

    bool getNextTuplesInternal(ExecutionContext* context) override;

    std::unordered_map<std::string, std::string> getExtraProfilerAttributes() const override;

    std::unique_ptr<PhysicalOperator> copy() override {
        return make_unique<Filter>(expressionEvaluator->copy(), dataChunkToSelectPos,
            children[0]->copy(), id, printInfo->copy(), limitState);
    }

private:
    // Evaluates the predicate on growing slices of the selected rows until limitState is satisfied.
    bool selectUntilLimit();

private:
    std::unique_ptr<evaluator::ExpressionEvaluator> expressionEvaluator;
    uint32_t dataChunkToSelectPos;
    std::shared_ptr<common::DataChunkState> state;
    std::shared_ptr<FilterLimitState> limitState;
    // Scratch space of selectUntilLimit.
    std::vector<common::sel_t> inputPositions;
    std::vector<common::sel_t> selectedPositions;
};

struct NodeLabelFilterInfo {
    DataPos nodeVectorPos;
    std::unordered_set<common::table_id_t> nodeLabelSet;

    NodeLabelFilterInfo(const DataPos& nodeVectorPos,
        std::unordered_set<common::table_id_t> nodeLabelSet)
        : nodeVectorPos{nodeVectorPos}, nodeLabelSet{std::move(nodeLabelSet)} {}
    NodeLabelFilterInfo(const NodeLabelFilterInfo& other)
        : nodeVectorPos{other.nodeVectorPos}, nodeLabelSet{other.nodeLabelSet} {}

    std::unique_ptr<NodeLabelFilterInfo> copy() const {
        return std::make_unique<NodeLabelFilterInfo>(*this);
    }
};

class NodeLabelFiler final : public PhysicalOperator, public SelVectorOverWriter {
    static constexpr PhysicalOperatorType type_ = PhysicalOperatorType::FILTER;

public:
    NodeLabelFiler(std::unique_ptr<NodeLabelFilterInfo> info,
        std::unique_ptr<PhysicalOperator> child, uint32_t id,
        std::unique_ptr<OPPrintInfo> printInfo)
        : PhysicalOperator{type_, std::move(child), id, std::move(printInfo)},
          info{std::move(info)}, nodeIDVector{nullptr} {}

    void initLocalStateInternal(ResultSet* resultSet_, ExecutionContext* context) override;

    bool getNextTuplesInternal(ExecutionContext* context) override;

    std::unique_ptr<PhysicalOperator> copy() final {
        return std::make_unique<NodeLabelFiler>(info->copy(), children[0]->copy(), id,
            printInfo->copy());
    }

private:
    std::unique_ptr<NodeLabelFilterInfo> info;
    common::ValueVector* nodeIDVector;
};

} // namespace processor
} // namespace lbug
