#pragma once

#include <optional>

#include "binder/expression/expression.h"
#include "expression_evaluator/expression_evaluator.h"
#include "processor/operator/filter.h"
#include "processor/operator/filtering_operator.h"
#include "processor/operator/physical_operator.h"

namespace lbug {
namespace processor {

struct ProjectionPrintInfo final : OPPrintInfo {
    binder::expression_vector expressions;
    // Rows with the best score after which the projection stops (see ProjectionScoreLimit);
    // INVALID_LIMIT if it never does.
    uint64_t scoreLimitNum;
    int64_t bestScore;

    explicit ProjectionPrintInfo(binder::expression_vector expressions,
        uint64_t scoreLimitNum = common::INVALID_LIMIT, int64_t bestScore = 0)
        : expressions{std::move(expressions)}, scoreLimitNum{scoreLimitNum},
          bestScore{bestScore} {}

    std::string toString() const override;

    std::unique_ptr<OPPrintInfo> copy() const override {
        return std::unique_ptr<ProjectionPrintInfo>(new ProjectionPrintInfo(*this));
    }

private:
    ProjectionPrintInfo(const ProjectionPrintInfo& other)
        : OPPrintInfo{other}, expressions{other.expressions}, scoreLimitNum{other.scoreLimitNum},
          bestScore{other.bestScore} {}
};

// ORDER BY llm_score(...) LIMIT k (see planner::LogicalProjection::ScoreLimit): the projection
// computes the score, the single sort key, in slices and stops asking the model once enough rows
// sort first, since no other row can sort before them.
//
// Under ASC the rows that sort first are those with the bottom score of the scale; a NULL score
// sorts last. Under DESC they are the rows with a NULL score, NULL being the largest value, and
// then those with the top score. A score is NULL when an input is NULL, which the projection
// finds without the model (function::llm::LlmNullInputProbe). So under DESC, after the stop, it
// still reads the rest of its input and passes the rows with a NULL input on: they sort before
// the rows it has scored. The result is then a correct answer to the query whether or not the
// projection stops early. (A score is also NULL when the model fails on a row, which nothing
// can foresee.)
struct ProjectionScoreLimit {
    // The evaluator of the score among ProjectionInfo::evaluators.
    common::idx_t evaluatorIdx;
    // The score of the scale that sorts first, and whether the sort is descending.
    int64_t bestScore;
    bool isDescending;
    // Shared by all copies of the projection; its limitNum is skip + limit, and the rows it
    // counts as selected are the rows that sort first.
    std::shared_ptr<FilterLimitState> state;
};

struct ProjectionInfo {
    std::vector<std::unique_ptr<evaluator::ExpressionEvaluator>> evaluators;
    std::vector<DataPos> exprsOutputPos;
    std::unordered_set<common::idx_t> activeChunkIndices;
    std::unordered_set<common::idx_t> discardedChunkIndices;
    std::optional<ProjectionScoreLimit> scoreLimit;

    ProjectionInfo() = default;
    EXPLICIT_COPY_DEFAULT_MOVE(ProjectionInfo);

    void addEvaluator(std::unique_ptr<evaluator::ExpressionEvaluator> evaluator,
        const DataPos& outputPos) {
        evaluators.push_back(std::move(evaluator));
        exprsOutputPos.push_back(outputPos);
        activeChunkIndices.insert(outputPos.dataChunkPos);
    }

private:
    ProjectionInfo(const ProjectionInfo& other)
        : evaluators{copyVector(other.evaluators)}, exprsOutputPos{other.exprsOutputPos},
          activeChunkIndices{other.activeChunkIndices},
          discardedChunkIndices{other.discardedChunkIndices}, scoreLimit{other.scoreLimit} {}
};

class Projection final : public PhysicalOperator, public SelVectorOverWriter {
    static constexpr PhysicalOperatorType type_ = PhysicalOperatorType::PROJECTION;

public:
    Projection(ProjectionInfo info, std::unique_ptr<PhysicalOperator> child, physical_op_id id,
        std::unique_ptr<OPPrintInfo> printInfo)
        : PhysicalOperator(type_, std::move(child), id, std::move(printInfo)),
          info{std::move(info)}, prevMultiplicity{1} {}

    void initGlobalStateInternal(ExecutionContext* /*context*/) override {
        // Runs once per execution, so a re-executed cached plan starts counting from zero.
        if (info.scoreLimit.has_value()) {
            info.scoreLimit->state->reset();
        }
    }

    void initLocalStateInternal(ResultSet* resultSet, ExecutionContext* context) override;

    bool getNextTuplesInternal(ExecutionContext* context) override;

    std::unordered_map<std::string, std::string> getExtraProfilerAttributes() const override;

    std::unique_ptr<PhysicalOperator> copy() override {
        return std::make_unique<Projection>(info.copy(), children[0]->copy(), id,
            printInfo->copy());
    }

private:
    void saveMultiplicity() { prevMultiplicity = resultSet->multiplicity; }

    void restoreMultiplicity() { resultSet->multiplicity = prevMultiplicity; }

    void evaluateAll();
    // Evaluates the score on growing slices of the rows until info.scoreLimit is satisfied, then
    // the other expressions on the rows scored. Returns false if no row is left to pass on.
    bool evaluateUntilScoreLimit();
    // The rows of the score's current selection that sort first.
    uint64_t countBestScores() const;
    // Moves the rows of inputPositions whose score is NULL for want of an input to
    // scoredPositions, without asking the model.
    void takeNullInputRows();

private:
    ProjectionInfo info;
    uint64_t prevMultiplicity;
    // The state of the score's vector, whose selection evaluateUntilScoreLimit narrows.
    std::shared_ptr<common::DataChunkState> scoreState;
    // Scratch space of evaluateUntilScoreLimit.
    std::vector<common::sel_t> inputPositions;
    std::vector<common::sel_t> scoredPositions;
};

} // namespace processor
} // namespace lbug
