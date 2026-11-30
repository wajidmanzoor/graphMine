#pragma once

#include "common/types/value/value.h"

namespace lbug {
namespace main {

struct ThreadsSetting {
    static constexpr auto name = "threads";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct WarningLimitSetting {
    static constexpr auto name = "warning_limit";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct TimeoutSetting {
    static constexpr auto name = "timeout";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct ProgressBarSetting {
    static constexpr auto name = "progress_bar";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct VarLengthExtendMaxDepthSetting {
    static constexpr auto name = "var_length_extend_max_depth";
    static constexpr auto inputType = common::LogicalTypeID::INT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SparseFrontierThresholdSetting {
    static constexpr auto name = "sparse_frontier_threshold";
    static constexpr auto inputType = common::LogicalTypeID::INT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableSemiMaskSetting {
    static constexpr auto name = "enable_semi_mask";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct DisableMapKeyCheck {
    static constexpr auto name = "disable_map_key_check";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableZoneMapSetting {
    static constexpr auto name = "enable_zone_map";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct HomeDirectorySetting {
    static constexpr auto name = "home_directory";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct FileSearchPathSetting {
    static constexpr auto name = "file_search_path";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct RecursivePatternSemanticSetting {
    static constexpr auto name = "recursive_pattern_semantic";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct RecursivePatternFactorSetting {
    static constexpr auto name = "recursive_pattern_factor";
    static constexpr auto inputType = common::LogicalTypeID::INT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableMVCCSetting {
    static constexpr auto name = "debug_enable_multi_writes";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct CheckpointThresholdSetting {
    static constexpr auto name = "checkpoint_threshold";
    static constexpr auto inputType = common::LogicalTypeID::INT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct AutoCheckpointSetting {
    static constexpr auto name = "auto_checkpoint";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct ForceCheckpointClosingDBSetting {
    static constexpr auto name = "force_checkpoint_on_close";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableDefaultHashIndexSetting {
    static constexpr auto name = "enable_default_hash_index";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SpillToDiskSetting {
    static constexpr auto name = "spill_to_disk";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct PKValidatorSpillThresholdSetting {
    static constexpr auto name = "pk_validator_spill_threshold";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableOptimizerSetting {
    static constexpr auto name = "enable_plan_optimizer";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableInternalCatalogSetting {
    static constexpr auto name = "enable_internal_catalog";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnablePackedPathExtendSetting {
    static constexpr auto name = "enable_packed_path_extend";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableCachedPreparedStatementSetting {
    static constexpr auto name = "enable_cached_prepared_statement";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    // One of [READS, WRITES, BOTH, NONE] (case-insensitive): which statement kinds may
    // reuse a cached physical plan when a parameterized prepared statement is re-executed.
    // Safety valve for latent plan-cache state-reuse bugs; NONE disables the optimization.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct EnableSubNodeGroupMorselsSetting {
    static constexpr auto name = "enable_sub_node_group_morsels";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    // One of [READS, WRITES, BOTH, NONE] (case-insensitive): which statement kinds may
    // split node groups into sub-node-group morsels. Safety valve for latent bugs in
    // the sub-morsel path; NONE disables the optimization.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmBaseURLSetting {
    static constexpr auto name = "llm_base_url";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmBatchSizeSetting {
    static constexpr auto name = "llm_batch_size";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

// G4: how rows are ordered into batches, whether a batch lists shared values once, and a token
// budget per batch.
struct LlmBatchOrderSetting {
    static constexpr auto name = "llm_batch_order";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmSharedContextSetting {
    static constexpr auto name = "llm_shared_context";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmBatchTokensSetting {
    static constexpr auto name = "llm_batch_tokens";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmBatchImagesSetting {
    static constexpr auto name = "llm_batch_images";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmThreadsSetting {
    static constexpr auto name = "llm_threads";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmMaxCallsSetting {
    static constexpr auto name = "llm_max_calls";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmPlanTimeoutSetting {
    static constexpr auto name = "llm_plan_timeout_ms";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmTimeoutSetting {
    static constexpr auto name = "llm_timeout_ms";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticPlacementSetting {
    static constexpr auto name = "semantic_placement";
    static constexpr auto inputType = common::LogicalTypeID::STRING;
    // One of [PUSHDOWN, PULLUP] (case-insensitive): where predicates that call expensive
    // functions such as llm() are placed. PUSHDOWN keeps the default placement.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticBatchingSetting {
    static constexpr auto name = "semantic_batching";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // When an expensive expression such as llm() would see one flat row per call, materialize
    // its input first and scan it back in vectors, so each call gets a whole batch.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticLimitSetting {
    static constexpr auto name = "semantic_limit";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // Under a LIMIT, a predicate that calls an expensive function such as llm() stops once enough
    // rows passed it, and such projections are computed after ORDER BY/LIMIT.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmShareCacheSetting {
    static constexpr auto name = "llm_share_cache";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // llm() expressions of one statement that ask the same question share their answers.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticPathDecompositionSetting {
    static constexpr auto name = "semantic_path_decomposition";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // An llm() predicate on a whole path is split into conditions on its nodes and relationships
    // when the model says it can be.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticJoinKnnSetting {
    static constexpr auto name = "semantic_join_knn";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    // k > 0: an llm() predicate on nodes of two tables that join decomposition leaves alone is
    // judged only on candidate pairs, each node of the smaller table with its k nearest nodes of
    // the other in their HNSW indexes (VECTOR_KNN_JOIN). 0: off.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticJoinKnnCheckSetting {
    static constexpr auto name = "semantic_join_knn_check";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // With semantic_join_knn = k, ask the model at plan time whether the pairs that pass the
    // semantic predicate are mostly pairs whose contents are near in the embedding space; kNN
    // candidates are used only if it says so (otherwise every pair is judged). false: use them
    // whenever the structure allows, without asking.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticJoinDecompositionSetting {
    static constexpr auto name = "semantic_join_decomposition";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // An llm() predicate on two unconnected pattern nodes is split into extracting a value from
    // each and comparing them when the model says it can be.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticSelectivitySamplesSetting {
    static constexpr auto name = "semantic_selectivity_samples";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    // How many random nodes an llm() predicate on one node is judged for at plan time to estimate
    // its selectivity; 0 turns the estimation off.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticInputCostSetting {
    static constexpr auto name = "semantic_input_cost";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    // What one input of an llm() predicate of average size costs the planner, in rows of join
    // work (G2). A faster or cheaper model makes graph work matter more.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticSelectivityAskModelSetting {
    static constexpr auto name = "semantic_selectivity_ask_model";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // When (almost) no sampled node passes an llm() predicate, the model is asked what fraction of
    // the rows it keeps, within the range the sample allows.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmAnswerMaxAgeSetting {
    static constexpr auto name = "llm_answer_max_age";
    static constexpr auto inputType = common::LogicalTypeID::UINT64;
    // Kept answers older than this many seconds are asked again; 0 keeps them forever.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct LlmPersistentCacheSetting {
    static constexpr auto name = "llm_persistent_cache";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // Model answers are kept across statements (in a file next to the database) and reused.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

struct SemanticPathPruningSetting {
    static constexpr auto name = "semantic_path_pruning";
    static constexpr auto inputType = common::LogicalTypeID::BOOL;
    // Expensive predicates on the intermediate and end nodes of a variable-length path are
    // evaluated only on the nodes the path search reaches.
    static void setContext(ClientContext* context, const common::Value& parameter);
    static common::Value getSetting(const ClientContext* context);
};

} // namespace main
} // namespace lbug
