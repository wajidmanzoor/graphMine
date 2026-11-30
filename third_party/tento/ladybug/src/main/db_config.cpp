#include "main/db_config.h"

#include "common/string_utils.h"
#include "main/database.h"
#include "main/settings.h"

using namespace lbug::common;

namespace lbug {
namespace main {

#define GET_CONFIGURATION(_PARAM)                                                                  \
    {_PARAM::name, _PARAM::inputType, _PARAM::setContext, _PARAM::getSetting}

static ConfigurationOption options[] = { // NOLINT(cert-err58-cpp):
    GET_CONFIGURATION(ThreadsSetting), GET_CONFIGURATION(TimeoutSetting),
    GET_CONFIGURATION(WarningLimitSetting), GET_CONFIGURATION(VarLengthExtendMaxDepthSetting),
    GET_CONFIGURATION(SparseFrontierThresholdSetting), GET_CONFIGURATION(EnableSemiMaskSetting),
    GET_CONFIGURATION(DisableMapKeyCheck), GET_CONFIGURATION(EnableZoneMapSetting),
    GET_CONFIGURATION(HomeDirectorySetting), GET_CONFIGURATION(FileSearchPathSetting),
    GET_CONFIGURATION(ProgressBarSetting), GET_CONFIGURATION(RecursivePatternSemanticSetting),
    GET_CONFIGURATION(RecursivePatternFactorSetting), GET_CONFIGURATION(EnableMVCCSetting),
    GET_CONFIGURATION(CheckpointThresholdSetting), GET_CONFIGURATION(AutoCheckpointSetting),
    GET_CONFIGURATION(ForceCheckpointClosingDBSetting),
    GET_CONFIGURATION(EnableDefaultHashIndexSetting), GET_CONFIGURATION(SpillToDiskSetting),
    GET_CONFIGURATION(PKValidatorSpillThresholdSetting), GET_CONFIGURATION(EnableOptimizerSetting),
    GET_CONFIGURATION(EnableInternalCatalogSetting),
    GET_CONFIGURATION(EnablePackedPathExtendSetting),
    GET_CONFIGURATION(EnableCachedPreparedStatementSetting),
    GET_CONFIGURATION(EnableSubNodeGroupMorselsSetting), GET_CONFIGURATION(LlmBaseURLSetting),
    GET_CONFIGURATION(LlmBatchSizeSetting), GET_CONFIGURATION(LlmThreadsSetting),
    GET_CONFIGURATION(LlmBatchOrderSetting), GET_CONFIGURATION(LlmSharedContextSetting),
    GET_CONFIGURATION(LlmBatchTokensSetting), GET_CONFIGURATION(LlmBatchImagesSetting),
    GET_CONFIGURATION(LlmMaxCallsSetting), GET_CONFIGURATION(LlmTimeoutSetting),
    GET_CONFIGURATION(LlmPlanTimeoutSetting),
    GET_CONFIGURATION(SemanticPlacementSetting), GET_CONFIGURATION(SemanticBatchingSetting),
    GET_CONFIGURATION(SemanticLimitSetting), GET_CONFIGURATION(LlmShareCacheSetting),
    GET_CONFIGURATION(SemanticPathPruningSetting),
    GET_CONFIGURATION(SemanticPathDecompositionSetting),
    GET_CONFIGURATION(SemanticJoinDecompositionSetting), GET_CONFIGURATION(SemanticJoinKnnSetting),
    GET_CONFIGURATION(SemanticJoinKnnCheckSetting),
    GET_CONFIGURATION(SemanticSelectivitySamplesSetting),
    GET_CONFIGURATION(SemanticInputCostSetting),
    GET_CONFIGURATION(SemanticSelectivityAskModelSetting),
    GET_CONFIGURATION(LlmPersistentCacheSetting), GET_CONFIGURATION(LlmAnswerMaxAgeSetting)};

DBConfig::DBConfig(const SystemConfig& systemConfig)
    : bufferPoolSize{systemConfig.bufferPoolSize}, maxNumThreads{systemConfig.maxNumThreads},
      enableCompression{systemConfig.enableCompression}, readOnly{systemConfig.readOnly},
      maxDBSize{systemConfig.maxDBSize}, enableMultiWrites{systemConfig.enableMultiWrites},
      autoCheckpoint{systemConfig.autoCheckpoint},
      checkpointThreshold{systemConfig.checkpointThreshold},
      forceCheckpointOnClose{systemConfig.forceCheckpointOnClose},
      throwOnWalReplayFailure(systemConfig.throwOnWalReplayFailure),
      enableChecksums(systemConfig.enableChecksums),
      enableDefaultHashIndex{systemConfig.enableDefaultHashIndex}, enableSpillingToDisk{true} {
#if defined(__APPLE__)
    this->threadQos = systemConfig.threadQos;
#endif
}

ConfigurationOption* DBConfig::getOptionByName(const std::string& optionName) {
    auto lOptionName = optionName;
    StringUtils::toLower(lOptionName);
    for (auto& internalOption : options) {
        if (internalOption.name == lOptionName) {
            return &internalOption;
        }
    }
    return nullptr;
}

bool DBConfig::isDBPathInMemory(const std::string& dbPath) {
    return dbPath.empty() || dbPath == ":memory:";
}

} // namespace main
} // namespace lbug
