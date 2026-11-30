#pragma once

#include "binder/expression/expression.h"
#include "binder/expression/expression_util.h"
#include "planner/operator/logical_operator.h"

namespace lbug {
namespace planner {

class LBUG_API LogicalProjection : public LogicalOperator {
    static constexpr LogicalOperatorType type_ = LogicalOperatorType::PROJECTION;

public:
    LogicalProjection(binder::expression_vector expressions, std::shared_ptr<LogicalOperator> child)
        : LogicalOperator{type_, std::move(child)}, expressions{std::move(expressions)} {}

    void computeFactorizedSchema() override;
    void computeFlatSchema() override;

    std::string getExpressionsForPrinting() const override {
        auto result = binder::ExpressionUtil::toString(expressions);
        if (hasScoreLimit()) {
            result += ", stops after " + std::to_string(scoreLimit.limitNum) +
                      " rows with score " + std::to_string(scoreLimit.bestScore);
        }
        return result;
    }

    binder::expression_vector getExpressionsToProject() const { return expressions; }
    void setExpressionsToProject(const binder::expression_vector& expressions) {
        this->expressions = expressions;
    }

    std::unordered_set<uint32_t> getDiscardedGroupsPos() const;

    // Set by LimitPushDownOptimizer for ORDER BY llm_score(...) LIMIT k: the projection that
    // computes the score may stop once limitNum rows have the best score of the scale, because no
    // other row can come before them. The rows it has not scored by then are dropped.
    struct ScoreLimit {
        // The llm_score() expression, one of the expressions to project; null if not set.
        std::shared_ptr<binder::Expression> score;
        // Rows the LIMIT above uses at most (skip + limit).
        common::offset_t limitNum = common::INVALID_LIMIT;
        // The score that sorts first: the top of the scale for DESC, the bottom for ASC.
        int64_t bestScore = 0;
        // The number of values of the scale (high - low + 1).
        uint64_t numScores = 1;
        // DESC. NULL sorts as the largest value, so under DESC a NULL score also sorts first.
        bool isDescending = true;
    };
    void setScoreLimit(ScoreLimit limit) { scoreLimit = std::move(limit); }
    bool hasScoreLimit() const { return scoreLimit.score != nullptr; }
    const ScoreLimit& getScoreLimit() const { return scoreLimit; }

    std::unique_ptr<LogicalOperator> copy() override {
        auto result = make_unique<LogicalProjection>(expressions, children[0]->copy());
        result->scoreLimit = scoreLimit;
        return result;
    }

private:
    binder::expression_vector expressions;
    ScoreLimit scoreLimit;
};

} // namespace planner
} // namespace lbug
