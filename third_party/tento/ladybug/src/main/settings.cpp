#include "main/settings.h"

#include "common/assert.h"
#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "common/task_system/progress_bar.h"
#include "main/attached_database.h"
#include "main/client_context.h"
#include "main/database.h"
#include "main/database_manager.h"
#include "main/db_config.h"
#include "storage/buffer_manager/buffer_manager.h"
#include "storage/buffer_manager/memory_manager.h"
#include "storage/storage_utils.h"
#include <format>

namespace lbug {
namespace main {

namespace {

void setDefaultHashIndexEnabledOnStorageManagers(ClientContext* context, bool enabled) {
    context->getDatabase()->getStorageManager()->setDefaultHashIndexEnabled(enabled);
    auto* databaseManager = context->getDatabase()->getDatabaseManager();
    for (auto* graphCatalog : databaseManager->getGraphs()) {
        if (auto* storageManager = graphCatalog->getStorageManager()) {
            storageManager->setDefaultHashIndexEnabled(enabled);
        }
    }
    for (auto* attachedDatabase : databaseManager->getAttachedDatabases()) {
        if (auto* attachedLbugDatabase = dynamic_cast<AttachedLbugDatabase*>(attachedDatabase)) {
            attachedLbugDatabase->getStorageManager()->setDefaultHashIndexEnabled(enabled);
        }
    }
}

} // namespace

void ThreadsSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->numThreads = parameter.getValue<uint64_t>();
}

common::Value ThreadsSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->numThreads);
}

void WarningLimitSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->warningLimit = parameter.getValue<uint64_t>();
}

common::Value WarningLimitSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->warningLimit);
}

void TimeoutSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->timeoutInMS = parameter.getValue<uint64_t>();
}

common::Value TimeoutSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->timeoutInMS);
}

void ProgressBarSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enableProgressBar = parameter.getValue<bool>();
    common::ProgressBar::Get(*context)->toggleProgressBarPrinting(parameter.getValue<bool>());
}

common::Value ProgressBarSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->enableProgressBar);
}

void VarLengthExtendMaxDepthSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->varLengthMaxDepth = parameter.getValue<int64_t>();
}

common::Value VarLengthExtendMaxDepthSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->varLengthMaxDepth);
}

void SparseFrontierThresholdSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->sparseFrontierThreshold = parameter.getValue<int64_t>();
}

common::Value SparseFrontierThresholdSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->sparseFrontierThreshold);
}

void EnableSemiMaskSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enableSemiMask = parameter.getValue<bool>();
}

common::Value EnableSemiMaskSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->enableSemiMask);
}

void DisableMapKeyCheck::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->disableMapKeyCheck = parameter.getValue<bool>();
}

common::Value DisableMapKeyCheck::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->disableMapKeyCheck);
}

void EnableZoneMapSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enableZoneMap = parameter.getValue<bool>();
}

common::Value EnableZoneMapSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->enableZoneMap);
}

void HomeDirectorySetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->homeDirectory = parameter.getValue<std::string>();
}

common::Value HomeDirectorySetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->homeDirectory);
}

void FileSearchPathSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->fileSearchPath = parameter.getValue<std::string>();
}

common::Value FileSearchPathSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->fileSearchPath);
}

void RecursivePatternSemanticSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    const auto input = parameter.getValue<std::string>();
    context->getClientConfigUnsafe()->recursivePatternSemantic =
        common::PathSemanticUtils::fromString(input);
}

common::Value RecursivePatternSemanticSetting::getSetting(const ClientContext* context) {
    const auto result =
        common::PathSemanticUtils::toString(context->getClientConfig()->recursivePatternSemantic);
    return common::Value::createValue(result);
}

void RecursivePatternFactorSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->recursivePatternCardinalityScaleFactor =
        parameter.getValue<std::int64_t>();
}

common::Value RecursivePatternFactorSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(
        context->getClientConfig()->recursivePatternCardinalityScaleFactor);
}

void EnableMVCCSetting::setContext(ClientContext* context, const common::Value& parameter) {
    DASSERT(parameter.getDataType().getLogicalTypeID() == common::LogicalTypeID::BOOL);
    // TODO: This is a temporary solution to make tests of multiple write transactions easier.
    context->getDBConfigUnsafe()->enableMultiWrites = parameter.getValue<bool>();
}

common::Value EnableMVCCSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getDBConfig()->enableMultiWrites);
}

void CheckpointThresholdSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getDBConfigUnsafe()->checkpointThreshold = parameter.getValue<int64_t>();
}

common::Value CheckpointThresholdSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getDBConfig()->checkpointThreshold);
}

void AutoCheckpointSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getDBConfigUnsafe()->autoCheckpoint = parameter.getValue<bool>();
}

common::Value AutoCheckpointSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getDBConfig()->autoCheckpoint);
}

void ForceCheckpointClosingDBSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getDBConfigUnsafe()->forceCheckpointOnClose = parameter.getValue<bool>();
}

common::Value ForceCheckpointClosingDBSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getDBConfig()->forceCheckpointOnClose);
}

void EnableDefaultHashIndexSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    const auto enabled = parameter.getValue<bool>();
    context->getDBConfigUnsafe()->enableDefaultHashIndex = enabled;
    setDefaultHashIndexEnabledOnStorageManagers(context, enabled);
}

common::Value EnableDefaultHashIndexSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getDBConfig()->enableDefaultHashIndex);
}

void EnableOptimizerSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enablePlanOptimizer = parameter.getValue<bool>();
}

common::Value EnableOptimizerSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->enablePlanOptimizer);
}

void EnableInternalCatalogSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enableInternalCatalog = parameter.getValue<bool>();
}

common::Value EnableInternalCatalogSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->enableInternalCatalog);
}

void EnablePackedPathExtendSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->enablePackedPathExtend = parameter.getValue<bool>();
}

common::Value EnablePackedPathExtendSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->enablePackedPathExtend);
}

CachedPreparedStatementScope CachedPreparedStatementScopeUtils::fromString(const std::string& str) {
    auto normalizedStr = common::StringUtils::getUpper(str);
    if (normalizedStr == "READS") {
        return CachedPreparedStatementScope::READS;
    }
    if (normalizedStr == "WRITES") {
        return CachedPreparedStatementScope::WRITES;
    }
    if (normalizedStr == "BOTH") {
        return CachedPreparedStatementScope::BOTH;
    }
    if (normalizedStr == "NONE") {
        return CachedPreparedStatementScope::NONE;
    }
    throw common::RuntimeException(
        std::format("Cannot parse {} as a cached prepared statement scope. "
                    "Supported inputs are [READS, WRITES, BOTH, NONE]",
            str));
}

std::string CachedPreparedStatementScopeUtils::toString(CachedPreparedStatementScope scope) {
    switch (scope) {
    case CachedPreparedStatementScope::READS:
        return "READS";
    case CachedPreparedStatementScope::WRITES:
        return "WRITES";
    case CachedPreparedStatementScope::BOTH:
        return "BOTH";
    case CachedPreparedStatementScope::NONE:
        return "NONE";
    default:
        UNREACHABLE_CODE;
    }
}

SubNodeGroupMorselScope SubNodeGroupMorselScopeUtils::fromString(const std::string& str) {
    auto normalizedStr = common::StringUtils::getUpper(str);
    if (normalizedStr == "READS") {
        return SubNodeGroupMorselScope::READS;
    }
    if (normalizedStr == "WRITES") {
        return SubNodeGroupMorselScope::WRITES;
    }
    if (normalizedStr == "BOTH") {
        return SubNodeGroupMorselScope::BOTH;
    }
    if (normalizedStr == "NONE") {
        return SubNodeGroupMorselScope::NONE;
    }
    throw common::RuntimeException(std::format("Cannot parse {} as a sub-node-group morsel scope. "
                                               "Supported inputs are [READS, WRITES, BOTH, NONE]",
        str));
}

std::string SubNodeGroupMorselScopeUtils::toString(SubNodeGroupMorselScope scope) {
    switch (scope) {
    case SubNodeGroupMorselScope::READS:
        return "READS";
    case SubNodeGroupMorselScope::WRITES:
        return "WRITES";
    case SubNodeGroupMorselScope::BOTH:
        return "BOTH";
    case SubNodeGroupMorselScope::NONE:
        return "NONE";
    default:
        UNREACHABLE_CODE;
    }
}

void EnableCachedPreparedStatementSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->cachedPreparedStatementScope =
        CachedPreparedStatementScopeUtils::fromString(parameter.getValue<std::string>());
}

common::Value EnableCachedPreparedStatementSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(CachedPreparedStatementScopeUtils::toString(
        context->getClientConfig()->cachedPreparedStatementScope));
}

void EnableSubNodeGroupMorselsSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->subNodeGroupMorselScope =
        SubNodeGroupMorselScopeUtils::fromString(parameter.getValue<std::string>());
}

common::Value EnableSubNodeGroupMorselsSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(SubNodeGroupMorselScopeUtils::toString(
        context->getClientConfig()->subNodeGroupMorselScope));
}

void SpillToDiskSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getDBConfigUnsafe()->enableSpillingToDisk = parameter.getValue<bool>();
    const auto& dbConfig = *context->getDBConfig();
    std::string spillPath;
    if (dbConfig.enableSpillingToDisk) {
        if (context->isInMemory()) {
            throw common::RuntimeException(
                "Cannot set spill_to_disk to true for an in-memory database!");
        }
        if (!context->canExecuteWriteQuery()) {
            throw common::RuntimeException(
                "Cannot set spill_to_disk to true for a read only database!");
        }
        spillPath = storage::StorageUtils::getTmpFilePath(context->getDatabasePath());
    } else {
        // Set path to empty will disable spiller.
        spillPath = "";
    }
    storage::MemoryManager::Get(*context)->getBufferManager()->resetSpiller(spillPath);
}

common::Value SpillToDiskSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getDBConfig()->enableSpillingToDisk);
}

void PKValidatorSpillThresholdSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->pkValidatorSpillThreshold = parameter.getValue<uint64_t>();
}

common::Value PKValidatorSpillThresholdSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->pkValidatorSpillThreshold);
}

static uint64_t getPositiveUint(const common::Value& parameter, const char* name) {
    auto value = parameter.getValue<uint64_t>();
    if (value == 0) {
        throw common::RuntimeException(std::string(name) + " must be at least 1.");
    }
    return value;
}

void LlmBaseURLSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmBaseURL = parameter.getValue<std::string>();
}

common::Value LlmBaseURLSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->llmBaseURL);
}

void LlmBatchSizeSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmBatchSize = getPositiveUint(parameter, name);
}

common::Value LlmBatchSizeSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmBatchSize);
}

void LlmBatchOrderSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    auto value = common::StringUtils::getLower(parameter.getValue<std::string>());
    if (value != "arrival" && value != "sort" && value != "cluster") {
        throw common::RuntimeException(
            "llm_batch_order must be 'arrival', 'sort' or 'cluster'.");
    }
    context->getClientConfigUnsafe()->llmBatchOrder = value;
}

common::Value LlmBatchOrderSetting::getSetting(const ClientContext* context) {
    return common::Value::createValue(context->getClientConfig()->llmBatchOrder);
}

void LlmSharedContextSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmSharedContext = parameter.getValue<bool>();
}

common::Value LlmSharedContextSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmSharedContext);
}

void LlmBatchTokensSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmBatchTokens = parameter.getValue<uint64_t>();
}

common::Value LlmBatchTokensSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmBatchTokens);
}

void LlmBatchImagesSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmBatchImages = getPositiveUint(parameter, name);
}

common::Value LlmBatchImagesSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmBatchImages);
}

void LlmThreadsSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmNumThreads = getPositiveUint(parameter, name);
}

common::Value LlmThreadsSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmNumThreads);
}

void LlmMaxCallsSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmMaxCalls = getPositiveUint(parameter, name);
}

common::Value LlmMaxCallsSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmMaxCalls);
}

void LlmPlanTimeoutSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmPlanTimeoutInMS = getPositiveUint(parameter, name);
}

common::Value LlmPlanTimeoutSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmPlanTimeoutInMS);
}

void LlmTimeoutSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmTimeoutInMS = getPositiveUint(parameter, name);
}

common::Value LlmTimeoutSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmTimeoutInMS);
}

SemanticPlacement SemanticPlacementUtils::fromString(const std::string& str) {
    auto normalizedStr = common::StringUtils::getUpper(str);
    if (normalizedStr == "PUSHDOWN") {
        return SemanticPlacement::PUSHDOWN;
    }
    if (normalizedStr == "PULLUP") {
        return SemanticPlacement::PULLUP;
    }
    if (normalizedStr == "COST") {
        return SemanticPlacement::COST;
    }
    throw common::RuntimeException(std::format(
        "Cannot parse {} as a semantic placement. Supported inputs are [PUSHDOWN, PULLUP, COST]",
        str));
}

std::string SemanticPlacementUtils::toString(SemanticPlacement placement) {
    switch (placement) {
    case SemanticPlacement::PUSHDOWN:
        return "PUSHDOWN";
    case SemanticPlacement::PULLUP:
        return "PULLUP";
    case SemanticPlacement::COST:
        return "COST";
    default:
        UNREACHABLE_CODE;
    }
}

void SemanticPlacementSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticPlacement =
        SemanticPlacementUtils::fromString(parameter.getValue<std::string>());
}

common::Value SemanticPlacementSetting::getSetting(const ClientContext* context) {
    return common::Value(
        SemanticPlacementUtils::toString(context->getClientConfig()->semanticPlacement));
}

void SemanticBatchingSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticBatching = parameter.getValue<bool>();
}

common::Value SemanticBatchingSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticBatching);
}

void SemanticLimitSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticLimit = parameter.getValue<bool>();
}

common::Value SemanticLimitSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticLimit);
}

void LlmShareCacheSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmShareCache = parameter.getValue<bool>();
}

common::Value LlmShareCacheSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmShareCache);
}

void SemanticPathDecompositionSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticPathDecomposition = parameter.getValue<bool>();
}

common::Value SemanticPathDecompositionSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticPathDecomposition);
}

void SemanticJoinKnnSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticJoinKnn = parameter.getValue<uint64_t>();
}

common::Value SemanticJoinKnnSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticJoinKnn);
}

void SemanticJoinKnnCheckSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticJoinKnnCheck = parameter.getValue<bool>();
}

common::Value SemanticJoinKnnCheckSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticJoinKnnCheck);
}

void SemanticJoinDecompositionSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticJoinDecomposition = parameter.getValue<bool>();
}

common::Value SemanticJoinDecompositionSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticJoinDecomposition);
}

void SemanticSelectivitySamplesSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticSelectivitySamples = parameter.getValue<uint64_t>();
}

common::Value SemanticSelectivitySamplesSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticSelectivitySamples);
}

void SemanticInputCostSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticInputCost = parameter.getValue<uint64_t>();
}

common::Value SemanticInputCostSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticInputCost);
}

void SemanticSelectivityAskModelSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticSelectivityAskModel = parameter.getValue<bool>();
}

common::Value SemanticSelectivityAskModelSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticSelectivityAskModel);
}

void LlmAnswerMaxAgeSetting::setContext(ClientContext* context, const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmAnswerMaxAge = parameter.getValue<uint64_t>();
}

common::Value LlmAnswerMaxAgeSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmAnswerMaxAge);
}

void LlmPersistentCacheSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->llmPersistentCache = parameter.getValue<bool>();
}

common::Value LlmPersistentCacheSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->llmPersistentCache);
}

void SemanticPathPruningSetting::setContext(ClientContext* context,
    const common::Value& parameter) {
    parameter.validateType(inputType);
    context->getClientConfigUnsafe()->semanticPathPruning = parameter.getValue<bool>();
}

common::Value SemanticPathPruningSetting::getSetting(const ClientContext* context) {
    return common::Value(context->getClientConfig()->semanticPathPruning);
}

} // namespace main
} // namespace lbug
