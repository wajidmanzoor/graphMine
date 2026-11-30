#pragma once

#include <cstdint>
#include <string>

#include "common/enums/path_semantic.h"

namespace lbug {
namespace main {

// Scope of statements for which the cached-physical-plan fast path (see
// CachedPreparedStatement::physicalPlanCache) may be used when a parameterized prepared
// statement is re-executed. This is a safety valve for latent state-reuse bugs in the plan
// cache: setting it to READS, WRITES or NONE trades the optimization for protection.
enum class CachedPreparedStatementScope {
    READS = 0,  // cache and reuse plans of read-only statements only
    WRITES = 1, // cache and reuse plans of write statements only
    BOTH = 2,   // cache and reuse plans of reads and writes
    NONE = 3,   // disable plan caching entirely (re-map the plan on every execution)
};

struct CachedPreparedStatementScopeUtils {
    // Parses one of [READS, WRITES, BOTH, NONE] (case-insensitive); throws a
    // RuntimeException otherwise. Defined in settings.cpp.
    static CachedPreparedStatementScope fromString(const std::string& str);
    static std::string toString(CachedPreparedStatementScope scope);
};

// Scope of statements for which node groups are split into sub-node-group morsels
// (see ScanNodeTableSharedState). Safety valve for latent bugs in the sub-morsel path:
// setting it to WRITES, BOTH or NONE trades the optimization for protection.
// READS (default) keeps the fast path for read-only statements only.
enum class SubNodeGroupMorselScope {
    READS = 0,  // split morsels for read-only statements only
    WRITES = 1, // split morsels for write statements only
    BOTH = 2,   // split morsels for reads and writes
    NONE = 3,   // disable sub-node-group morsels entirely
};

struct SubNodeGroupMorselScopeUtils {
    // Parses one of [READS, WRITES, BOTH, NONE] (case-insensitive); throws a
    // RuntimeException otherwise. Defined in settings.cpp.
    static SubNodeGroupMorselScope fromString(const std::string& str);
    static std::string toString(SubNodeGroupMorselScope scope);
};

// Where the planner places a predicate that calls an expensive function such as llm()
// (see function::ScalarFunction::isExpensive).
enum class SemanticPlacement {
    PUSHDOWN = 0, // like any other predicate: as early as possible, usually on the node scan
    PULLUP = 1,   // after all joins of its MATCH pattern
    COST = 2,     // whichever of the two sends fewer distinct inputs to the function
};

struct SemanticPlacementUtils {
    // Parses one of [PUSHDOWN, PULLUP, COST] (case-insensitive); throws a RuntimeException
    // otherwise. Defined in settings.cpp.
    static SemanticPlacement fromString(const std::string& str);
    static std::string toString(SemanticPlacement placement);
};

struct ClientConfigDefault {
    // 0 means timeout is disabled by default.
    static constexpr uint64_t TIMEOUT_IN_MS = 0;
    static constexpr uint32_t VAR_LENGTH_MAX_DEPTH = 30;
    static constexpr uint64_t SPARSE_FRONTIER_THRESHOLD = 1000;
    static constexpr bool ENABLE_SEMI_MASK = true;
    static constexpr bool ENABLE_ZONE_MAP = true;
    static constexpr bool ENABLE_PROGRESS_BAR = false;
    static constexpr uint64_t SHOW_PROGRESS_AFTER = 1000;
    static constexpr common::PathSemantic RECURSIVE_PATTERN_SEMANTIC = common::PathSemantic::WALK;
    static constexpr uint32_t RECURSIVE_PATTERN_FACTOR = 100;
    static constexpr bool DISABLE_MAP_KEY_CHECK = true;
    static constexpr uint64_t WARNING_LIMIT = 8 * 1024;
    static constexpr bool ENABLE_PLAN_OPTIMIZER = true;
    static constexpr bool ENABLE_INTERNAL_CATALOG = false;
    static constexpr bool ENABLE_PACKED_PATH_EXTEND = false;
    // Statement kinds for which the cached-physical-plan fast path is enabled.
    // BOTH preserves the historical behaviour (all parameterized statements).
    static constexpr CachedPreparedStatementScope CACHED_PREPARED_STATEMENT_SCOPE =
        CachedPreparedStatementScope::BOTH;
    // Statement kinds for which node groups are split into sub-node-group morsels.
    // READS keeps the optimization for read-only statements while disabling it for writes.
    static constexpr SubNodeGroupMorselScope SUB_NODE_GROUP_MORSEL_SCOPE =
        SubNodeGroupMorselScope::READS;
    // Memory budget (in bytes) for the in-memory primary-key uniqueness buffer used when COPY-ing
    // into a primary-key node table that has no hash index. Once the buffer exceeds this budget it
    // is sorted and spilled to disk as a sorted run; cross-run duplicates are detected during a
    // streaming merge in finalize(). 0 disables spilling (unbounded in-memory buffer, legacy
    // behaviour) which may OOM on tables larger than RAM.
    static constexpr uint64_t PK_VALIDATOR_SPILL_THRESHOLD = 8ull * 1024 * 1024 * 1024;
    // Semantic (LLM) operators: OpenAI-compatible endpoint and request shaping.
    static constexpr const char* LLM_BASE_URL = "https://openrouter.ai/api/v1";
    static constexpr uint64_t LLM_BATCH_SIZE = 16;
    static constexpr uint64_t LLM_NUM_THREADS = 64;
    static constexpr const char* LLM_BATCH_ORDER = "arrival";
    static constexpr bool LLM_SHARED_CONTEXT = false;
    static constexpr uint64_t LLM_BATCH_TOKENS = 0;
    static constexpr uint64_t LLM_BATCH_IMAGES = 4;
    static constexpr uint64_t LLM_MAX_CALLS = 1000;
    static constexpr uint64_t LLM_TIMEOUT_IN_MS = 120000;
    static constexpr uint64_t LLM_PLAN_TIMEOUT_IN_MS = 20000;
    static constexpr SemanticPlacement SEMANTIC_PLACEMENT = SemanticPlacement::COST;
    static constexpr bool SEMANTIC_BATCHING = true;
    static constexpr bool SEMANTIC_LIMIT = true;
    static constexpr bool LLM_SHARE_CACHE = true;
    static constexpr bool SEMANTIC_PATH_PRUNING = true;
    static constexpr bool SEMANTIC_PATH_DECOMPOSITION = true;
    static constexpr bool SEMANTIC_JOIN_DECOMPOSITION = true;
    static constexpr uint64_t SEMANTIC_JOIN_KNN = 0;
    static constexpr bool SEMANTIC_JOIN_KNN_CHECK = true;
    static constexpr uint64_t SEMANTIC_SELECTIVITY_SAMPLES = 32;
    static constexpr uint64_t SEMANTIC_INPUT_COST = 10000;
    static constexpr bool SEMANTIC_SELECTIVITY_ASK_MODEL = true;
    static constexpr bool LLM_PERSISTENT_CACHE = true;
    static constexpr uint64_t LLM_ANSWER_MAX_AGE = 0;
};

struct ClientConfig {
    // System home directory.
    std::string homeDirectory;
    // File search path.
    std::string fileSearchPath;
    // If using semi mask in join.
    bool enableSemiMask = ClientConfigDefault::ENABLE_SEMI_MASK;
    // If using zone map in scan.
    bool enableZoneMap = ClientConfigDefault::ENABLE_ZONE_MAP;
    // Number of threads for execution.
    uint64_t numThreads = 1;
    // Timeout (milliseconds).
    uint64_t timeoutInMS = ClientConfigDefault::TIMEOUT_IN_MS;
    // Variable length maximum depth.
    uint32_t varLengthMaxDepth = ClientConfigDefault::VAR_LENGTH_MAX_DEPTH;
    // Threshold determines when to switch from sparse frontier to dense frontier
    uint64_t sparseFrontierThreshold = ClientConfigDefault::SPARSE_FRONTIER_THRESHOLD;
    // If using progress bar.
    bool enableProgressBar = ClientConfigDefault::ENABLE_PROGRESS_BAR;
    // time before displaying progress bar
    uint64_t showProgressAfter = ClientConfigDefault::SHOW_PROGRESS_AFTER;
    // Semantic for recursive pattern, can be either WALK, TRAIL, ACYCLIC
    common::PathSemantic recursivePatternSemantic = ClientConfigDefault::RECURSIVE_PATTERN_SEMANTIC;
    // Scale factor for recursive pattern cardinality estimation.
    uint32_t recursivePatternCardinalityScaleFactor = ClientConfigDefault::RECURSIVE_PATTERN_FACTOR;
    // Maximum number of cached warnings
    uint64_t warningLimit = ClientConfigDefault::WARNING_LIMIT;
    bool disableMapKeyCheck = ClientConfigDefault::DISABLE_MAP_KEY_CHECK;
    // If enable plan optimizer
    bool enablePlanOptimizer = ClientConfigDefault::ENABLE_PLAN_OPTIMIZER;
    // If use internal catalog during binding
    bool enableInternalCatalog = ClientConfigDefault::ENABLE_INTERNAL_CATALOG;
    // If planning packed sibling path extensions.
    bool enablePackedPathExtend = ClientConfigDefault::ENABLE_PACKED_PATH_EXTEND;
    // Memory budget (bytes) for the no-hash-index COPY primary-key validator before it spills
    // sorted runs to disk. See ClientConfigDefault::PK_VALIDATOR_SPILL_THRESHOLD.
    uint64_t pkValidatorSpillThreshold = ClientConfigDefault::PK_VALIDATOR_SPILL_THRESHOLD;
    // Which statement kinds may reuse a cached physical plan when a parameterized prepared
    // statement is re-executed. See CachedPreparedStatementScope for the safety rationale.
    CachedPreparedStatementScope cachedPreparedStatementScope =
        ClientConfigDefault::CACHED_PREPARED_STATEMENT_SCOPE;
    // Which statement kinds may split node groups into sub-node-group morsels.
    // See SubNodeGroupMorselScope for the safety rationale.
    SubNodeGroupMorselScope subNodeGroupMorselScope =
        ClientConfigDefault::SUB_NODE_GROUP_MORSEL_SCOPE;
    // Base URL of the OpenAI-compatible chat completions API used by llm functions.
    std::string llmBaseURL = ClientConfigDefault::LLM_BASE_URL;
    // Rows packed into one model request.
    uint64_t llmBatchSize = ClientConfigDefault::LLM_BATCH_SIZE;
    // G4: how the rows to ask are ordered before they are cut into batches ("arrival", "sort",
    // "cluster"), whether a request lists values shared by several rows once, and the estimated
    // tokens of a batch's rows (0: no limit, only llmBatchSize).
    std::string llmBatchOrder = ClientConfigDefault::LLM_BATCH_ORDER;
    bool llmSharedContext = ClientConfigDefault::LLM_SHARED_CONTEXT;
    uint64_t llmBatchTokens = ClientConfigDefault::LLM_BATCH_TOKENS;
    uint64_t llmBatchImages = ClientConfigDefault::LLM_BATCH_IMAGES;
    // Model requests of one llm expression in flight at once, over all threads.
    uint64_t llmNumThreads = ClientConfigDefault::LLM_NUM_THREADS;
    // Upper bound on model requests per llm expression, as a cost guard.
    uint64_t llmMaxCalls = ClientConfigDefault::LLM_MAX_CALLS;
    // Read timeout of one model request (milliseconds).
    uint64_t llmTimeoutInMS = ClientConfigDefault::LLM_TIMEOUT_IN_MS;
    // Timeout of the questions the planner itself asks the model (rewrites, selectivity).
    uint64_t llmPlanTimeoutInMS = ClientConfigDefault::LLM_PLAN_TIMEOUT_IN_MS;
    // Placement of predicates that call expensive functions such as llm().
    SemanticPlacement semanticPlacement = ClientConfigDefault::SEMANTIC_PLACEMENT;
    // Re-batch flat rows before an expensive expression so each call gets a whole vector.
    bool semanticBatching = ClientConfigDefault::SEMANTIC_BATCHING;
    // Under a LIMIT, stop expensive predicates once enough rows passed and compute expensive
    // projections only for the rows the LIMIT keeps.
    bool semanticLimit = ClientConfigDefault::SEMANTIC_LIMIT;
    // llm() expressions of one statement that ask the same question (same model configuration,
    // prompt up to variable names, and input types) share one runtime, hence one cache.
    bool llmShareCache = ClientConfigDefault::LLM_SHARE_CACHE;
    // Expensive predicates on the nodes of a variable-length path are evaluated only on the nodes
    // the path search reaches, instead of on the whole node table before the search.
    bool semanticPathPruning = ClientConfigDefault::SEMANTIC_PATH_PRUNING;
    // Before planning, ask the model once whether an llm() predicate on a whole path can be split
    // into conditions on its nodes and relationships, and rewrite it if so.
    bool semanticPathDecomposition = ClientConfigDefault::SEMANTIC_PATH_DECOMPOSITION;
    // Before planning, ask the model once whether an llm() predicate on two unconnected pattern
    // nodes can be split into extracting a value from each and comparing them; rewrite it if so.
    bool semanticJoinDecomposition = ClientConfigDefault::SEMANTIC_JOIN_DECOMPOSITION;
    uint64_t semanticJoinKnn = ClientConfigDefault::SEMANTIC_JOIN_KNN;
    // With semanticJoinKnn > 0, ask the model at plan time whether kNN candidates suit the
    // semantic predicate before using them.
    bool semanticJoinKnnCheck = ClientConfigDefault::SEMANTIC_JOIN_KNN_CHECK;
    // Before planning, judge an llm() predicate on one node for this many random nodes of its
    // table to estimate its selectivity; 0 uses the fixed default selectivity.
    uint64_t semanticSelectivitySamples = ClientConfigDefault::SEMANTIC_SELECTIVITY_SAMPLES;
    // When (almost) no sampled node passes, ask the model what fraction of the rows pass.
    bool semanticSelectivityAskModel = ClientConfigDefault::SEMANTIC_SELECTIVITY_ASK_MODEL;
    // semantic_placement = cost: what one llm() input of the reference size (see PlannerKnobs)
    // costs, in rows of join work. Even batched and sent concurrently, a model call takes
    // milliseconds per input, the time to process thousands of rows.
    uint64_t semanticInputCost = ClientConfigDefault::SEMANTIC_INPUT_COST;
    // Keep llm() and llm_agg() answers across statements in the database's answer store, and
    // reuse them.
    bool llmPersistentCache = ClientConfigDefault::LLM_PERSISTENT_CACHE;
    // Kept answers older than this many seconds are asked again; 0 keeps them forever.
    uint64_t llmAnswerMaxAge = ClientConfigDefault::LLM_ANSWER_MAX_AGE;
};

} // namespace main
} // namespace lbug
