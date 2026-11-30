#include "main/client_context.h"
#include "planner/operator/logical_projection.h"
#include "processor/expression_mapper.h"
#include "processor/operator/projection.h"
#include "processor/plan_mapper.h"

using namespace lbug::planner;

namespace lbug {
namespace processor {

std::unique_ptr<PhysicalOperator> PlanMapper::mapProjection(
    const LogicalOperator* logicalOperator) {
    auto& logicalProjection = logicalOperator->constCast<LogicalProjection>();
    auto outSchema = logicalProjection.getSchema();
    auto inSchema = logicalProjection.getChild(0)->getSchema();
    auto prevOperator = mapOperator(logicalOperator->getChild(0).get());
    auto info = ProjectionInfo();
    info.discardedChunkIndices = logicalProjection.getDiscardedGroupsPos();
    auto exprMapper = ExpressionMapper(inSchema);
    for (auto& expr : logicalProjection.getExpressionsToProject()) {
        info.addEvaluator(exprMapper.getEvaluator(expr), getDataPos(*expr, *outSchema));
    }
    auto printInfo =
        std::make_unique<ProjectionPrintInfo>(logicalProjection.getExpressionsToProject());
    if (logicalProjection.hasScoreLimit()) {
        auto& scoreLimit = logicalProjection.getScoreLimit();
        auto expressions = logicalProjection.getExpressionsToProject();
        for (auto i = 0u; i < expressions.size(); ++i) {
            if (expressions[i]->getUniqueName() != scoreLimit.score->getUniqueName()) {
                continue;
            }
            // Start with at least one model request's worth of rows, and with as many rows as
            // would hold the rows needed if every score of the scale were as frequent.
            info.scoreLimit = ProjectionScoreLimit{i, scoreLimit.bestScore,
                scoreLimit.isDescending,
                std::make_shared<FilterLimitState>(scoreLimit.limitNum,
                    std::max<uint64_t>(1, clientContext->getClientConfig()->llmBatchSize),
                    false /* inInputOrder */,
                    1.0 / static_cast<double>(std::max<uint64_t>(1, scoreLimit.numScores)))};
            printInfo = std::make_unique<ProjectionPrintInfo>(expressions, scoreLimit.limitNum,
                scoreLimit.bestScore);
            break;
        }
    }
    return make_unique<Projection>(std::move(info), std::move(prevOperator), getOperatorID(),
        std::move(printInfo));
}

} // namespace processor
} // namespace lbug
