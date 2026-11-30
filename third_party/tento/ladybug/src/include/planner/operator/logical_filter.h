#pragma once

#include "binder/expression/expression.h"
#include "planner/operator/logical_operator.h"

namespace lbug {
namespace planner {

struct LogicalFilterPrintInfo final : OPPrintInfo {
    std::shared_ptr<binder::Expression> expression;
    common::offset_t limitNum;
    bool limitInInputOrder;
    LogicalFilterPrintInfo(std::shared_ptr<binder::Expression> expression,
        common::offset_t limitNum, bool limitInInputOrder = false)
        : expression{std::move(expression)}, limitNum{limitNum},
          limitInInputOrder{limitInInputOrder} {}
    std::string toString() const override {
        if (limitNum == common::INVALID_LIMIT) {
            return expression->toString();
        }
        return expression->toString() + ", stops after " + std::to_string(limitNum) + " rows" +
               (limitInInputOrder ? " in order" : "");
    }
};

class LogicalFilter final : public LogicalOperator {
public:
    LogicalFilter(std::shared_ptr<binder::Expression> expression,
        std::shared_ptr<LogicalOperator> child, common::cardinality_t cardinality = 0)
        : LogicalOperator{LogicalOperatorType::FILTER, std::move(child), cardinality},
          expression{std::move(expression)} {}

    inline void computeFactorizedSchema() override { copyChildSchema(0); }
    inline void computeFlatSchema() override { copyChildSchema(0); }

    f_group_pos_set getGroupsPosToFlatten();

    inline std::string getExpressionsForPrinting() const override {
        return LogicalFilterPrintInfo(expression, limitNum, limitInInputOrder).toString();
    }

    inline std::shared_ptr<binder::Expression> getPredicate() const { return expression; }

    f_group_pos getGroupPosToSelect() const;

    // Set by LimitPushDownOptimizer on a predicate that calls an expensive function (e.g. llm())
    // when only row-preserving operators separate it from a LIMIT: the filter may stop once this
    // many rows have passed it, because the LIMIT above uses no more.
    void setLimitNum(common::offset_t num) { limitNum = num; }
    bool hasLimitNum() const { return limitNum != common::INVALID_LIMIT; }
    common::offset_t getLimitNum() const { return limitNum; }

    // Whether the rows reach the filter in an order the query asked for (an ORDER BY below it).
    // Then the filter judges them in that order, so that the LIMIT keeps the first rows that
    // pass. Otherwise which rows a LIMIT keeps is arbitrary, and the filter judges the rows of a
    // vector in a shuffled order, so that rows that pass together (e.g. the posts of one author
    // after a join) do not mislead its estimate of the pass rate (processor::Filter).
    void setLimitInInputOrder(bool inOrder) { limitInInputOrder = inOrder; }
    bool isLimitInInputOrder() const { return limitInInputOrder; }

    std::unique_ptr<OPPrintInfo> getPrintInfo() const override {
        return std::make_unique<LogicalFilterPrintInfo>(expression, limitNum, limitInInputOrder);
    }

    inline std::unique_ptr<LogicalOperator> copy() override {
        auto result = make_unique<LogicalFilter>(expression, children[0]->copy(), cardinality);
        result->limitNum = limitNum;
        result->limitInInputOrder = limitInInputOrder;
        return result;
    }

private:
    std::shared_ptr<binder::Expression> expression;
    common::offset_t limitNum = common::INVALID_LIMIT;
    bool limitInInputOrder = false;
};

} // namespace planner
} // namespace lbug
