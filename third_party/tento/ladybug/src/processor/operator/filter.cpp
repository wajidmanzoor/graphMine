#include "processor/operator/filter.h"

#include <algorithm>
#include <cmath>

#include "binder/expression/expression.h" // IWYU pragma: keep
#include "processor/execution_context.h"

using namespace lbug::common;

namespace lbug {
namespace processor {

std::string FilterPrintInfo::toString() const {
    if (limitNum == INVALID_LIMIT) {
        return expression->toString();
    }
    // A separate comma-separated parameter, so the plan printer shows it on its own line.
    return expression->toString() + ", stops after " + std::to_string(limitNum) + " rows" +
           (limitInInputOrder ? " in order" : "");
}

std::unordered_map<std::string, std::string> Filter::getExtraProfilerAttributes() const {
    return getLlmUsageAttribute({expressionEvaluator.get()});
}

void Filter::initLocalStateInternal(ResultSet* resultSet, ExecutionContext* context) {
    expressionEvaluator->init(*resultSet, context->clientContext);
    if (dataChunkToSelectPos == INVALID_DATA_CHUNK_POS) {
        // Filter a constant expression. Ideally we should fold all such expression at compile time.
        // But there are many edge cases, so we keep this code path for robustness.
        state = DataChunkState::getSingleValueDataChunkState();
    } else {
        state = resultSet->dataChunks[dataChunkToSelectPos]->state;
    }
}

bool Filter::getNextTuplesInternal(ExecutionContext* context) {
    bool hasAtLeastOneSelectedValue = false;
    do {
        restoreSelVector(*state);
        if (limitState != nullptr && limitState->isSatisfied()) {
            // Enough rows passed, in this or another thread, for the LIMIT above.
            return false;
        }
        if (!children[0]->getNextTuple(context)) {
            return false;
        }
        saveSelVector(*state);
        hasAtLeastOneSelectedValue =
            limitState == nullptr ?
                expressionEvaluator->select(state->getSelVectorUnsafe(), !state->isFlat()) :
                selectUntilLimit();
    } while (!hasAtLeastOneSelectedValue);
    metrics->numOutputTuple.increase(state->getSelVector().getSelSize());
    return true;
}

uint64_t FilterLimitState::beginSlice() {
    std::unique_lock lck{mtx};
    // The slice in progress may already bring enough rows: wait for it instead of evaluating more.
    sliceDone.wait(lck, [&] { return !isSliceInProgress || numSelected.load() >= limitNum; });
    const auto selected = numSelected.load();
    if (selected >= limitNum) {
        return 0;
    }
    const auto numMissing = limitNum - selected;
    uint64_t size = 0;
    if (numEvaluated == 0) {
        // No pass rate yet: assume initialPassRate (half of the rows, for a predicate).
        size = static_cast<uint64_t>(
            std::ceil(static_cast<double>(numMissing) / initialPassRate));
    } else {
        // Similar rows often come together (e.g. the reviews of one movie after a join, the posts
        // of one author), so the pass rate of the first slices can be far off, and a slice sized
        // by it alone can be many times what is needed, sent all at once. So a slice is at most
        // twice the previous one: the rows evaluated in total stay within about twice the rows
        // needed. (Until November 2026 the bound was twice all rows evaluated so far, which
        // triples the total with every slice.)
        const auto maxSize = 2 * std::max(lastSliceSize, minSliceSize);
        if (selected == 0) {
            size = maxSize;
        } else {
            // The rows still needed at the pass rate seen so far, with a margin of 50%.
            const auto passRate =
                static_cast<double>(selected) / static_cast<double>(numEvaluated);
            size =
                static_cast<uint64_t>(std::ceil(1.5 * static_cast<double>(numMissing) / passRate));
            size = std::min(size, maxSize);
        }
    }
    size = std::max(size, minSliceSize);
    lastSliceSize = size;
    isSliceInProgress = true;
    return size;
}

void FilterLimitState::endSlice(uint64_t numRowsEvaluated, uint64_t numRowsSelected) {
    {
        std::lock_guard lck{mtx};
        numSelected.fetch_add(numRowsSelected);
        numEvaluated += numRowsEvaluated;
        isSliceInProgress = false;
    }
    sliceDone.notify_all();
}

// Fisher-Yates with a xorshift generator.
void FilterLimitState::shuffle(std::vector<sel_t>& positions) {
    uint64_t x = 0x9E3779B97F4A7C15ULL;
    for (auto i = positions.size(); i > 1; --i) {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        std::swap(positions[i - 1], positions[x % i]);
    }
}

// Instead of the whole vector (up to 2048 rows, i.e. 128 model requests of 16 rows), evaluate
// slices: first twice the rows still missing (at least minSliceSize), then as many rows as the pass
// rate seen so far says are still needed (see FilterLimitState::beginSlice), and stop as soon as
// enough rows have passed. One slice is
// evaluated at a time across all threads; the model requests of a slice still run concurrently in
// the runtime. The rows after the last slice are dropped: the LIMIT above would not use them.
//
// The slices are drawn from the vector in a shuffled order, unless the rows come in an order the
// query asked for (FilterLimitState::inInputOrder). Rows that pass often arrive together, e.g.
// the posts of one author after a join that brings each author's posts in a row. Slices that
// follow the order of the rows then see a pass rate far from the vector's, need several rounds to
// reach the rows that pass, and overshoot when they do. A slice of the shuffled order is a random
// sample of the vector, whatever its order, so the first slices already see its pass rate. Which
// rows a LIMIT without an ORDER BY keeps is arbitrary; the rows the filter lets through keep
// their order in the vector.
bool Filter::selectUntilLimit() {
    auto& selVector = state->getSelVectorUnsafe();
    if (state->isFlat()) {
        // One row per vector: serializing threads would mean one model request at a time, so
        // evaluate concurrently and only stop once enough rows have passed.
        auto isSelected = expressionEvaluator->select(selVector, false /* setToFiltered */);
        if (isSelected) {
            limitState->numSelected.fetch_add(1);
        }
        return isSelected;
    }
    inputPositions.clear();
    selVector.forEach([&](auto pos) { inputPositions.push_back(pos); });
    if (!limitState->inInputOrder) {
        FilterLimitState::shuffle(inputPositions);
    }
    selectedPositions.clear();
    for (size_t start = 0; start < inputPositions.size();) {
        const auto sliceSize = limitState->beginSlice();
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
        try {
            expressionEvaluator->select(selVector, true /* setToFiltered */);
        } catch (...) {
            // Let the threads waiting for this slice go on (and fail on their own).
            limitState->endSlice(0, 0);
            throw;
        }
        for (auto i = 0u; i < selVector.getSelSize(); ++i) {
            selectedPositions.push_back(selVector[i]);
        }
        limitState->endSlice(end - start, selVector.getSelSize());
        start = end;
    }
    std::sort(selectedPositions.begin(), selectedPositions.end());
    auto buffer = selVector.getMutableBuffer();
    for (auto i = 0u; i < selectedPositions.size(); ++i) {
        buffer[i] = selectedPositions[i];
    }
    selVector.setToFiltered(selectedPositions.size());
    return !selectedPositions.empty();
}

void NodeLabelFiler::initLocalStateInternal(ResultSet* /*resultSet_*/,
    ExecutionContext* /*context*/) {
    nodeIDVector = resultSet->getValueVector(info->nodeVectorPos).get();
}

bool NodeLabelFiler::getNextTuplesInternal(ExecutionContext* context) {
    sel_t numSelectValue = 0;
    do {
        restoreSelVector(*nodeIDVector->state);
        if (!children[0]->getNextTuple(context)) {
            return false;
        }
        saveSelVector(*nodeIDVector->state);
        numSelectValue = 0;
        auto buffer = nodeIDVector->state->getSelVectorUnsafe().getMutableBuffer();
        for (auto i = 0u; i < nodeIDVector->state->getSelVector().getSelSize(); ++i) {
            auto pos = nodeIDVector->state->getSelVector()[i];
            buffer[numSelectValue] = pos;
            numSelectValue +=
                info->nodeLabelSet.contains(nodeIDVector->getValue<nodeID_t>(pos).tableID);
        }
        nodeIDVector->state->getSelVectorUnsafe().setToFiltered();
    } while (numSelectValue == 0);
    nodeIDVector->state->getSelVectorUnsafe().setSelSize(numSelectValue);
    metrics->numOutputTuple.increase(nodeIDVector->state->getSelVector().getSelSize());
    return true;
}

} // namespace processor
} // namespace lbug
