#include "processor/operator/projection.h"

#include <algorithm>

#include "binder/expression/expression_util.h"
#include "function/llm/llm_runtime.h"
#include "processor/execution_context.h"

using namespace lbug::common;
using namespace lbug::evaluator;

namespace lbug {
namespace processor {

std::string ProjectionPrintInfo::toString() const {
    std::string result = "Expressions: ";
    result += binder::ExpressionUtil::toString(expressions);
    if (scoreLimitNum != INVALID_LIMIT) {
        // A separate comma-separated parameter, so the plan printer shows it on its own line.
        result += ", stops after " + std::to_string(scoreLimitNum) + " rows with score " +
                  std::to_string(bestScore);
    }
    return result;
}

std::unordered_map<std::string, std::string> Projection::getExtraProfilerAttributes() const {
    std::vector<const evaluator::ExpressionEvaluator*> evaluators;
    for (auto& evaluator : info.evaluators) {
        evaluators.push_back(evaluator.get());
    }
    return getLlmUsageAttribute(evaluators);
}

void Projection::initLocalStateInternal(ResultSet* resultSet, ExecutionContext* context) {
    for (auto i = 0u; i < info.evaluators.size(); ++i) {
        auto& expressionEvaluator = *info.evaluators[i];
        expressionEvaluator.init(*resultSet, context->clientContext);
        auto [dataChunkPos, vectorPos] = info.exprsOutputPos[i];
        auto dataChunk = resultSet->dataChunks[dataChunkPos];
        dataChunk->valueVectors[vectorPos] = expressionEvaluator.resultVector;
    }
    if (info.scoreLimit.has_value()) {
        scoreState = info.evaluators[info.scoreLimit->evaluatorIdx]->resultVector->state;
    }
}

void Projection::evaluateAll() {
    for (auto& evaluator : info.evaluators) {
        evaluator->evaluate();
    }
}

uint64_t Projection::countBestScores() const {
    auto& scoreLimit = *info.scoreLimit;
    auto& scores = *info.evaluators[scoreLimit.evaluatorIdx]->resultVector;
    uint64_t numBest = 0;
    scoreState->getSelVector().forEach([&](auto pos) {
        if (scores.isNull(pos)) {
            // NULL is the largest value: first under DESC, last under ASC.
            numBest += scoreLimit.isDescending;
            return;
        }
        const auto score = scores.getValue<int64_t>(pos);
        numBest += scoreLimit.isDescending ? score >= scoreLimit.bestScore :
                                             score <= scoreLimit.bestScore;
    });
    return numBest;
}

void Projection::takeNullInputRows() {
    auto& scoreEvaluator = *info.evaluators[info.scoreLimit->evaluatorIdx];
    {
        function::llm::LlmNullInputProbe probe;
        scoreEvaluator.evaluate();
    }
    auto& scores = *scoreEvaluator.resultVector;
    auto numKept = 0u;
    for (auto pos : inputPositions) {
        if (scores.isNull(pos)) {
            scoredPositions.push_back(pos);
        } else {
            inputPositions[numKept++] = pos;
        }
    }
    inputPositions.resize(numKept);
}

// The counterpart of Filter::selectUntilLimit for the single sort key llm_score(...) of an
// ORDER BY ... LIMIT k. Instead of scoring the whole vector (up to 2048 rows, i.e. 128 model
// requests of 16 rows), score slices of it and stop as soon as k rows sort first (see
// ProjectionScoreLimit): the sort above cannot put any other row before them. The rows after the
// last slice are dropped, since the LIMIT would not use them. The rows scored by then all go on
// to the sort.
//
// The slices are drawn from the vector in a shuffled order: rows with the best score often arrive
// together (the posts of one author), and a random sample shows the vector's rate of such rows
// from the first slice on. One slice is evaluated at a time across all threads, sized from the
// rate seen so far (FilterLimitState::beginSlice).
bool Projection::evaluateUntilScoreLimit() {
    auto& scoreLimit = *info.scoreLimit;
    auto& limitState = *scoreLimit.state;
    auto& scoreEvaluator = *info.evaluators[scoreLimit.evaluatorIdx];
    auto& selVector = scoreState->getSelVectorUnsafe();
    inputPositions.clear();
    selVector.forEach([&](auto pos) { inputPositions.push_back(pos); });
    scoredPositions.clear();
    if (scoreLimit.isDescending) {
        // The rows with a NULL input have a NULL score, which sorts first: they always go on.
        takeNullInputRows();
        limitState.numSelected.fetch_add(scoredPositions.size());
    }
    if (scoreState->isFlat()) {
        // One row per vector: serializing threads would mean one model request at a time, so
        // evaluate concurrently and only stop once enough rows sort first.
        if (!inputPositions.empty()) {
            if (limitState.isSatisfied()) {
                return false;
            }
            evaluateAll();
            limitState.numSelected.fetch_add(countBestScores());
            return true;
        }
        // A NULL input: the score is NULL without the model.
        evaluateAll();
        return true;
    }
    FilterLimitState::shuffle(inputPositions);
    for (size_t start = 0; start < inputPositions.size();) {
        const auto sliceSize = limitState.beginSlice();
        if (sliceSize == 0) {
            break;
        }
        const auto end = std::min<uint64_t>(inputPositions.size(), start + sliceSize);
        auto buffer = selVector.getMutableBuffer();
        for (auto i = start; i < end; ++i) {
            buffer[i - start] = inputPositions[i];
        }
        // The rows of a slice are evaluated in their order in the vector.
        std::sort(buffer.begin(), buffer.begin() + (end - start));
        selVector.setToFiltered(end - start);
        uint64_t numBest = 0;
        try {
            scoreEvaluator.evaluate();
            numBest = countBestScores();
        } catch (...) {
            // Let the threads waiting for this slice go on (and fail on their own).
            limitState.endSlice(0, 0);
            throw;
        }
        for (auto i = start; i < end; ++i) {
            scoredPositions.push_back(inputPositions[i]);
        }
        limitState.endSlice(end - start, numBest);
        start = end;
    }
    std::sort(scoredPositions.begin(), scoredPositions.end());
    auto buffer = selVector.getMutableBuffer();
    for (auto i = 0u; i < scoredPositions.size(); ++i) {
        buffer[i] = scoredPositions[i];
    }
    selVector.setToFiltered(scoredPositions.size());
    if (scoredPositions.empty()) {
        return false;
    }
    // The other expressions, for the rows that go on. The scores are already in their vector:
    // those of the rows with a NULL input were set to NULL by takeNullInputRows.
    for (auto i = 0u; i < info.evaluators.size(); ++i) {
        if (i != scoreLimit.evaluatorIdx) {
            info.evaluators[i]->evaluate();
        }
    }
    return true;
}

bool Projection::getNextTuplesInternal(ExecutionContext* context) {
    restoreMultiplicity();
    if (info.scoreLimit.has_value()) {
        do {
            restoreSelVector(*scoreState);
            if (!info.scoreLimit->isDescending && info.scoreLimit->state->isSatisfied()) {
                // Enough rows have the bottom score, in this or another thread. Under DESC the
                // projection goes on reading, for the rows with a NULL input.
                return false;
            }
            if (!children[0]->getNextTuple(context)) {
                return false;
            }
            saveMultiplicity();
            saveSelVector(*scoreState);
        } while (!evaluateUntilScoreLimit());
    } else {
        if (!children[0]->getNextTuple(context)) {
            return false;
        }
        saveMultiplicity();
        evaluateAll();
    }
    if (!info.discardedChunkIndices.empty()) {
        resultSet->multiplicity *=
            resultSet->getNumTuplesWithoutMultiplicity(info.discardedChunkIndices);
    }
    // The if statement is added to avoid the cost of calculating numTuples when metric is disabled.
    if (metrics->numOutputTuple.enabled) [[unlikely]] {
        if (info.activeChunkIndices.empty()) {
            // In COUNT(*) case we are projecting away everything and only track multiplicity
            metrics->numOutputTuple.increase(resultSet->multiplicity);
        } else {
            metrics->numOutputTuple.increase(resultSet->getNumTuples(info.activeChunkIndices));
        }
    }
    return true;
}

} // namespace processor
} // namespace lbug
