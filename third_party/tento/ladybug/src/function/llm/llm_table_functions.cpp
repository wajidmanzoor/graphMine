#include "binder/binder.h"
#include "common/exception/binder.h"
#include "function/llm/llm_answer_store.h"
#include "function/llm/llm_functions.h"
#include "function/table/bind_data.h"
#include "function/table/bind_input.h"
#include "function/table/simple_table_function.h"
#include "main/client_context.h"
#include "main/database.h"
#include "processor/execution_context.h"

using namespace lbug::common;

namespace lbug {
namespace function {

namespace {

// ----------------------------- llm_generate -----------------------------

struct LlmGenerateBindData final : TableFuncBindData {
    std::shared_ptr<llm::LlmRuntime> runtime;

    LlmGenerateBindData(binder::expression_vector columns, std::shared_ptr<llm::LlmRuntime> runtime)
        : TableFuncBindData{std::move(columns), 0 /* known once the model has answered */},
          runtime{std::move(runtime)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<LlmGenerateBindData>(columns, runtime);
    }
};

struct LlmGenerateSharedState final : SimpleTableFuncSharedState {
    std::vector<std::vector<std::unique_ptr<Value>>> rows;

    explicit LlmGenerateSharedState(std::vector<std::vector<std::unique_ptr<Value>>> generatedRows)
        : SimpleTableFuncSharedState{generatedRows.size()}, rows{std::move(generatedRows)} {}
};

std::unique_ptr<TableFuncBindData> bindGenerate(const main::ClientContext* context,
    const TableFuncBindInput* input) {
    auto model = input->getLiteralVal<std::string>(0);
    auto prompt = llm::LlmPromptTemplate::parse(input->getLiteralVal<std::string>(1));
    if (!prompt.inputs.empty()) {
        throw BinderException("llm_generate: the prompt must not contain {{...}} inputs.");
    }
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-const-cast): macro lookup binds an expression.
    auto clientContext = const_cast<main::ClientContext*>(context);
    auto config =
        llm::resolveModelConfig(clientContext, input->binder->getExpressionBinder(), model);
    config.loadApiKey();
    std::vector<std::string> columnNames;
    std::vector<LogicalType> columnTypes;
    for (auto& output : prompt.outputs) {
        columnNames.push_back(output.name);
        columnTypes.push_back(output.type.copy());
    }
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    auto runtime = std::make_shared<llm::LlmRuntime>(std::move(config), std::move(prompt),
        llm::LlmTaskKind::ROW);
    return std::make_unique<LlmGenerateBindData>(std::move(columns), std::move(runtime));
}

// The model is called when the query runs, not when it is bound, so EXPLAIN costs nothing.
std::unique_ptr<TableFuncSharedState> initGenerateSharedState(
    const TableFuncInitSharedStateInput& input) {
    auto bindData = input.bindData->constPtrCast<LlmGenerateBindData>();
    return std::make_unique<LlmGenerateSharedState>(bindData->runtime->generate());
}

offset_t generateTableFunc(const TableFuncMorsel& morsel, const TableFuncInput& input,
    DataChunk& output) {
    auto sharedState = input.sharedState->ptrCast<LlmGenerateSharedState>();
    const auto numRows = morsel.endOffset - morsel.startOffset;
    for (auto i = 0u; i < numRows; ++i) {
        auto& row = sharedState->rows[morsel.startOffset + i];
        for (auto c = 0u; c < row.size() && c < output.getNumValueVectors(); ++c) {
            auto& vector = output.getValueVectorMutable(c);
            if (row[c]->isNull()) {
                vector.setNull(i, true);
            } else {
                vector.setNull(i, false);
                vector.copyFromValue(i, *row[c]);
            }
        }
    }
    return numRows;
}

// ------------------------------ llm_usage -------------------------------

struct LlmUsageBindData final : TableFuncBindData {
    LlmUsageBindData(binder::expression_vector columns, row_idx_t numRows)
        : TableFuncBindData{std::move(columns), numRows} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<LlmUsageBindData>(columns, numRows);
    }
};

std::unique_ptr<TableFuncBindData> bindUsage(const main::ClientContext* /*context*/,
    const TableFuncBindInput* input) {
    std::vector<std::string> columnNames = {"calls", "input_rows", "llm_rows", "cache_hits",
        "failed_rows", "prompt_tokens", "completion_tokens", "stored_hits", "request_chars",
        "request_images", "http_requests", "completed_rows", "retry_requests", "retry_rows"};
    std::vector<LogicalType> columnTypes;
    for (auto i = 0u; i < columnNames.size(); ++i) {
        columnTypes.push_back(LogicalType::INT64());
    }
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return std::make_unique<LlmUsageBindData>(std::move(columns), 1 /* one row */);
}

// Reports and resets the counters, so each call covers the statements since the previous one.
offset_t usageTableFunc(const TableFuncMorsel& /*morsel*/, const TableFuncInput& /*input*/,
    DataChunk& output) {
    auto& stats = llm::LlmUsageStats::get();
    const auto inputRows = stats.inputRows.exchange(0);
    const auto llmRows = stats.llmRows.exchange(0);
    const std::vector<uint64_t> values = {stats.calls.exchange(0), inputRows, llmRows,
        inputRows >= llmRows ? inputRows - llmRows : 0, stats.failedRows.exchange(0),
        stats.promptTokens.exchange(0), stats.completionTokens.exchange(0),
        stats.storedHits.exchange(0), stats.requestChars.exchange(0),
        stats.requestImages.exchange(0), stats.httpRequests.exchange(0),
        stats.completedRows.exchange(0), stats.retryRequests.exchange(0),
        stats.retryRows.exchange(0)};
    for (auto c = 0u; c < values.size() && c < output.getNumValueVectors(); ++c) {
        output.getValueVectorMutable(c).setValue<int64_t>(0, static_cast<int64_t>(values[c]));
    }
    return 1;
}

// --------------------------- semantic_selectivity ---------------------------

struct SemanticSelectivityBindData final : TableFuncBindData {
    std::vector<main::SemanticSelectivityEstimate> estimates;

    SemanticSelectivityBindData(binder::expression_vector columns,
        std::vector<main::SemanticSelectivityEstimate> estimates)
        : TableFuncBindData{std::move(columns), estimates.size()},
          estimates{std::move(estimates)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<SemanticSelectivityBindData>(columns, estimates);
    }
};

std::unique_ptr<TableFuncBindData> bindSemanticSelectivity(const main::ClientContext* context,
    const TableFuncBindInput* input) {
    std::vector<std::string> columnNames = {"predicate", "condition", "tables", "samples", "passed",
        "model_estimate", "selectivity", "input_tokens"};
    std::vector<LogicalType> columnTypes;
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::DOUBLE());
    columnTypes.push_back(LogicalType::DOUBLE());
    columnTypes.push_back(LogicalType::DOUBLE());
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return std::make_unique<SemanticSelectivityBindData>(std::move(columns),
        context->getDatabase()->getSemanticSelectivities());
}

offset_t semanticSelectivityTableFunc(const TableFuncMorsel& morsel, const TableFuncInput& input,
    DataChunk& output) {
    auto& estimates = input.bindData->constPtrCast<SemanticSelectivityBindData>()->estimates;
    const auto numRows = morsel.endOffset - morsel.startOffset;
    for (auto i = 0u; i < numRows; ++i) {
        auto& estimate = estimates[morsel.startOffset + i];
        output.getValueVectorMutable(0).setValue(i, estimate.predicate);
        output.getValueVectorMutable(1).setValue(i, estimate.condition);
        output.getValueVectorMutable(2).setValue(i, estimate.tables);
        output.getValueVectorMutable(3).setValue<int64_t>(i,
            static_cast<int64_t>(estimate.numJudged));
        output.getValueVectorMutable(4).setValue<int64_t>(i,
            static_cast<int64_t>(estimate.numPassed));
        output.getValueVectorMutable(5).setNull(i, !estimate.modelEstimate.has_value());
        if (estimate.modelEstimate.has_value()) {
            output.getValueVectorMutable(5).setValue<double>(i, estimate.modelEstimate.value());
        }
        output.getValueVectorMutable(6).setValue<double>(i, estimate.selectivity);
        output.getValueVectorMutable(7).setNull(i, !estimate.inputTokens.has_value());
        if (estimate.inputTokens.has_value()) {
            output.getValueVectorMutable(7).setValue<double>(i, estimate.inputTokens.value());
        }
    }
    return numRows;
}

// ------------------- llm_answers / llm_clear_answers / llm_compact_answers -------------------

struct LlmAnswersBindData final : TableFuncBindData {
    std::vector<llm::LlmAnswerStoreSummary> summaries;

    LlmAnswersBindData(binder::expression_vector columns,
        std::vector<llm::LlmAnswerStoreSummary> summaries)
        : TableFuncBindData{std::move(columns), summaries.size()},
          summaries{std::move(summaries)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<LlmAnswersBindData>(columns, summaries);
    }
};

// One row per question whose answers are kept.
std::unique_ptr<TableFuncBindData> bindAnswers(const main::ClientContext* context,
    const TableFuncBindInput* input) {
    std::vector<std::string> columnNames = {"question", "model", "instruction", "answers",
        "oldest", "newest", "path"};
    std::vector<LogicalType> columnTypes;
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::TIMESTAMP());
    columnTypes.push_back(LogicalType::TIMESTAMP());
    columnTypes.push_back(LogicalType::STRING());
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return std::make_unique<LlmAnswersBindData>(std::move(columns),
        context->getDatabase()->getLlmAnswerStore()->summarize());
}

offset_t answersTableFunc(const TableFuncMorsel& morsel, const TableFuncInput& input,
    DataChunk& output) {
    auto& summaries = input.bindData->constPtrCast<LlmAnswersBindData>()->summaries;
    auto& path = input.context->clientContext->getDatabase()->getLlmAnswerStore()->getPath();
    const auto numRows = morsel.endOffset - morsel.startOffset;
    auto setString = [&](uint32_t column, uint32_t row, const std::string& value) {
        auto& vector = output.getValueVectorMutable(column);
        vector.setNull(row, value.empty());
        if (!value.empty()) {
            vector.setValue(row, value);
        }
    };
    auto setTime = [&](uint32_t column, uint32_t row, uint64_t seconds) {
        auto& vector = output.getValueVectorMutable(column);
        vector.setNull(row, seconds == 0);
        if (seconds != 0) {
            vector.setValue<timestamp_t>(row, timestamp_t(static_cast<int64_t>(seconds) *
                                                          Interval::MICROS_PER_SEC));
        }
    };
    for (auto i = 0u; i < numRows; ++i) {
        auto& summary = summaries[morsel.startOffset + i];
        // Answers kept by version 1 of the file format have no question.
        setString(0, i, summary.questionID);
        setString(1, i, summary.question.model);
        setString(2, i, summary.question.instruction);
        output.getValueVectorMutable(3).setValue<int64_t>(i,
            static_cast<int64_t>(summary.numAnswers));
        setTime(4, i, summary.oldest);
        setTime(5, i, summary.newest);
        setString(6, i, path);
    }
    return numRows;
}

enum class AnswerMaintenance : uint8_t { CLEAR_ALL, CLEAR_SOME, COMPACT };

struct LlmAnswerMaintenanceBindData final : TableFuncBindData {
    AnswerMaintenance action;
    std::string questionIDOrModel;
    uint64_t maxAge;

    LlmAnswerMaintenanceBindData(binder::expression_vector columns, AnswerMaintenance action,
        std::string questionIDOrModel, uint64_t maxAge)
        : TableFuncBindData{std::move(columns), 1 /* one row */}, action{action},
          questionIDOrModel{std::move(questionIDOrModel)}, maxAge{maxAge} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<LlmAnswerMaintenanceBindData>(columns, action, questionIDOrModel,
            maxAge);
    }
};

std::unique_ptr<TableFuncBindData> bindAnswerMaintenance(const main::ClientContext* context,
    const TableFuncBindInput* input, AnswerMaintenance action) {
    std::string target;
    if (action == AnswerMaintenance::CLEAR_SOME) {
        target = input->getLiteralVal<std::string>(0);
    }
    std::vector<std::string> columnNames = {"removed"};
    std::vector<LogicalType> columnTypes;
    columnTypes.push_back(LogicalType::INT64());
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return std::make_unique<LlmAnswerMaintenanceBindData>(std::move(columns), action,
        std::move(target), context->getClientConfig()->llmAnswerMaxAge);
}

// The work is done when the query runs, not when it is bound, so EXPLAIN changes nothing.
offset_t answerMaintenanceTableFunc(const TableFuncMorsel& /*morsel*/,
    const TableFuncInput& input, DataChunk& output) {
    auto bindData = input.bindData->constPtrCast<LlmAnswerMaintenanceBindData>();
    auto store = input.context->clientContext->getDatabase()->getLlmAnswerStore();
    uint64_t removed = 0;
    switch (bindData->action) {
    case AnswerMaintenance::CLEAR_ALL:
        removed = store->clear();
        break;
    case AnswerMaintenance::CLEAR_SOME:
        removed = store->clear(bindData->questionIDOrModel);
        break;
    case AnswerMaintenance::COMPACT:
        removed = store->compact(bindData->maxAge);
        break;
    }
    output.getValueVectorMutable(0).setValue<int64_t>(0, static_cast<int64_t>(removed));
    return 1;
}

std::unique_ptr<TableFunction> answerFunction(const char* name,
    std::vector<LogicalTypeID> parameterTypes, table_func_bind_t bindFunc,
    simple_internal_table_func tableFunc) {
    auto function = std::make_unique<TableFunction>(name, std::move(parameterTypes));
    function->tableFunc = SimpleTableFunc::getTableFunc(tableFunc);
    function->bindFunc = std::move(bindFunc);
    function->initSharedStateFunc = SimpleTableFunc::initSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    return function;
}

} // namespace

function_set LlmAnswersFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(answerFunction(name, {}, bindAnswers, answersTableFunc));
    return functionSet;
}

function_set LlmClearAnswersFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(answerFunction(name, {},
        [](const main::ClientContext* context, const TableFuncBindInput* input) {
            return bindAnswerMaintenance(context, input, AnswerMaintenance::CLEAR_ALL);
        },
        answerMaintenanceTableFunc));
    functionSet.push_back(answerFunction(name, {LogicalTypeID::STRING},
        [](const main::ClientContext* context, const TableFuncBindInput* input) {
            return bindAnswerMaintenance(context, input, AnswerMaintenance::CLEAR_SOME);
        },
        answerMaintenanceTableFunc));
    return functionSet;
}

function_set LlmCompactAnswersFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(answerFunction(name, {},
        [](const main::ClientContext* context, const TableFuncBindInput* input) {
            return bindAnswerMaintenance(context, input, AnswerMaintenance::COMPACT);
        },
        answerMaintenanceTableFunc));
    return functionSet;
}

function_set SemanticSelectivityFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name, std::vector<LogicalTypeID>{});
    function->tableFunc = SimpleTableFunc::getTableFunc(semanticSelectivityTableFunc);
    function->bindFunc = bindSemanticSelectivity;
    function->initSharedStateFunc = SimpleTableFunc::initSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    functionSet.push_back(std::move(function));
    return functionSet;
}

function_set LlmGenerateFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name,
        std::vector{LogicalTypeID::STRING, LogicalTypeID::STRING});
    function->tableFunc = SimpleTableFunc::getTableFunc(generateTableFunc);
    function->bindFunc = bindGenerate;
    function->initSharedStateFunc = initGenerateSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    functionSet.push_back(std::move(function));
    return functionSet;
}

function_set LlmUsageFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name, std::vector<LogicalTypeID>{});
    function->tableFunc = SimpleTableFunc::getTableFunc(usageTableFunc);
    function->bindFunc = bindUsage;
    function->initSharedStateFunc = SimpleTableFunc::initSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    functionSet.push_back(std::move(function));
    return functionSet;
}

} // namespace function
} // namespace lbug
