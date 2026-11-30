#pragma once

#include "function/llm/llm_answer_store.h"
#include "function/llm/llm_image.h"
#include "yyjson.h"
#include <array>
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <future>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

#include "common/copy_constructors.h"
#include "common/types/types.h"
#include "common/types/value/value.h"

namespace lbug {
namespace main {
class ClientContext;
}
namespace function {
namespace llm {

struct LlmOutputField {
    std::string name;
    common::LogicalType type;

    LlmOutputField(std::string name, common::LogicalType type)
        : name{std::move(name)}, type{std::move(type)} {}
    LlmOutputField copy() const { return LlmOutputField{name, type.copy()}; }
};

// Whether a relationship input carries its endpoints: {{r, INC}} or {{r, EXC}}; DEFAULT for
// {{r}} (M5 phase 3).
enum class LlmRelEndpoints : uint8_t { DEFAULT, INCLUDE, EXCLUDE };

// The base of an input placeholder: a variable, optionally inside functions that give a node or
// relationship of it (start_node(e), end_node(e), previous(e)), then optionally a property chain, e.g.
// "m.plot" or "start_node(e).content".
struct LlmInputPath {
    static constexpr std::array<const char*, 3> FUNCTIONS = {"start_node", "end_node", "previous"};

    // Outermost first.
    std::vector<std::string> functions;
    std::string variable;
    std::vector<std::string> properties;

    // Without whitespace, function names in lower case.
    std::string toString() const;
    static std::optional<LlmInputPath> parse(const std::string& text);
};

// An input placeholder: {{var}}, {{var.prop}} (property chains are allowed) or
// {{var {.prop1, .prop2}}}, which passes only the listed properties of a node, relationship or
// struct. A relationship may be followed by an option: {{r, INC}} or {{r, EXC}}. {{x, IMAGE}}
// sends the image that x (a STRING path, URL or data URI, or a BLOB) holds, as an image part.
struct LlmInputReference {
    // var or var.prop chain.
    std::string base;
    // The listed properties of a {{var {.prop1, .prop2}}} placeholder, empty otherwise.
    std::vector<std::string> projection;
    LlmRelEndpoints endpoints = LlmRelEndpoints::DEFAULT;
    bool image = false;

    // Without whitespace, e.g. "n{.name,.allergens}", "r,INC" or "p.file,IMAGE".
    std::string toString() const;
    static std::optional<LlmInputReference> parse(const std::string& text);
};

// A prompt such as 'is the {sentiment STRING} of {{r.text}} positive or negative'.
// {{...}} placeholders are inputs (see LlmInputReference); {name TYPE} placeholders are outputs,
// where TYPE is STRING, BOOL/BOOLEAN, INT64/INTEGER, DOUBLE or LIST<one of those>.
struct LlmPromptTemplate {
    std::string raw;
    // The raw text with every placeholder replaced by its (back-quoted) name.
    std::string instruction;
    // The input references (LlmInputReference::toString), in order of first use.
    std::vector<std::string> inputs;
    // The names the model sees for the inputs: the reference without its property list, or the
    // whole reference when two inputs would otherwise get the same name.
    std::vector<std::string> inputNames;
    // The instruction with every input written as its position and properties only (e.g.
    // `$1.code`), so that prompts differing only in variable names compare equal.
    std::string canonicalInstruction;
    std::vector<LlmOutputField> outputs;
    // Whether each input is an image ({{x, IMAGE}}), in the order of `inputs`.
    std::vector<bool> imageInputs;

    static LlmPromptTemplate parse(const std::string& raw);

    bool isImageInput(size_t i) const { return i < imageInputs.size() && imageInputs[i]; }
    bool hasImageInputs() const;

    // A single output yields that output's type; several outputs yield a STRUCT.
    common::LogicalType getResultType() const;
    LlmPromptTemplate copy() const;
};

struct LlmModelConfig {
    // An OpenAI-compatible model id (e.g. google/gemini-2.5-flash), or "mock"/"mock:<name>" for
    // the offline deterministic model used by tests.
    std::string model;
    std::string baseURL;
    std::string apiKey;
    double temperature = 0;
    uint64_t batchSize = 16;
    uint64_t numThreads = 64;
    uint64_t maxCalls = 1000;
    uint64_t timeoutMS = 120000;
    // Timeout of a question the planner asks the model itself (a rewrite, a selectivity
    // estimate): such a question is retried once and then skipped, so that a request the
    // provider never answers cannot stall planning for minutes (see llm_rewrite.cpp).
    uint64_t planTimeoutMS = 20000;
    // Attempts after the first for a request that fails or times out. Not serialized.
    uint32_t maxRetries = 3;
    // G4: "arrival", "sort" or "cluster" (see LlmRuntime::makeBatches), shared values listed once
    // per request, and a token budget per batch (0: none).
    std::string batchOrder = "arrival";
    bool sharedContext = false;
    uint64_t batchTokens = 0;
    // Distinct images ({{x, IMAGE}} inputs) one request carries at most: 4 by default (user,
    // 2026-11-15), as with more images in one reply the model wrote less about each.
    uint64_t batchImages = 4;

    bool isMock() const;
    // Reads the key from OPENROUTER_API_KEY (or LLM_API_KEY). Throws for a non-mock model when
    // neither is set. The key is never serialized into plans.
    void loadApiKey();
    // Serialized form carried as the first argument of the internal call functions.
    std::string toJson() const;
    static LlmModelConfig fromJson(const std::string& json);
};

// Process-wide counters reported (and reset) by CALL llm_usage().
struct LlmUsageStats {
    std::atomic<uint64_t> calls{0};
    std::atomic<uint64_t> httpRequests{0};
    std::atomic<uint64_t> retryRequests{0};
    std::atomic<uint64_t> retryRows{0};
    std::atomic<uint64_t> completedRows{0};
    std::atomic<uint64_t> inputRows{0};
    std::atomic<uint64_t> llmRows{0};
    std::atomic<uint64_t> failedRows{0};
    std::atomic<uint64_t> promptTokens{0};
    std::atomic<uint64_t> completionTokens{0};
    // Inputs answered from the persistent answer store (LlmAnswerStore), without the model.
    std::atomic<uint64_t> storedHits{0};
    // Characters of the rows (and shared values) in the requests built, also for mock models.
    std::atomic<uint64_t> requestChars{0};
    // Images in the requests built (an image several rows of a request share counts once), also
    // for mock models.
    std::atomic<uint64_t> requestImages{0};

    static LlmUsageStats& get();
};

// Model requests in flight to one endpoint, over every llm expression, statement and thread of the
// process. A runtime sends a request only while fewer than its llm_threads are in flight, so that
// the setting bounds a query's requests together, as a provider's rate limit does, however many
// llm expressions the query evaluates at once (G2).
class LlmRequestSlots {
public:
    static LlmRequestSlots& get(const std::string& baseURL);

    // Waits until fewer than `limit` requests are in flight, then counts one more.
    void acquire(uint64_t limit);
    void release();

private:
    std::mutex mtx;
    std::condition_variable requestDone;
    uint64_t numInFlight = 0;
};

enum class LlmTaskKind : uint8_t {
    // One result per input row; the inputs are the template's {{...}} placeholders.
    ROW = 0,
    // One result per group; the single input is the list of all values in the group.
    AGGREGATE = 1,
    // One result per group; the single input is the group's subgraph: its distinct nodes and the
    // relationships among them (llm_sg_agg).
    SUBGRAPH_AGGREGATE = 2,
    // One result per group; the single input is the group's paths merged into one graph, in the
    // order in which the paths visit their nodes and relationships (llm_path_agg).
    PATH_AGGREGATE = 3,
};

// What tells the kinds apart in keys, messages and errors: the function the user wrote, a short key
// and the name of the single input field of an aggregate.
struct LlmTaskKindInfo {
    const char* functionName;
    const char* key;
    const char* inputName;
};

inline LlmTaskKindInfo taskKindInfo(LlmTaskKind kind) {
    switch (kind) {
    case LlmTaskKind::AGGREGATE:
        return {"llm_agg", "agg", "values"};
    case LlmTaskKind::SUBGRAPH_AGGREGATE:
        return {"llm_sg_agg", "sgagg", "graph"};
    case LlmTaskKind::PATH_AGGREGATE:
        return {"llm_path_agg", "pathagg", "paths"};
    default:
        return {"llm", "row", ""};
    }
}

inline bool isGraphAggregate(LlmTaskKind kind) {
    return kind == LlmTaskKind::SUBGRAPH_AGGREGATE || kind == LlmTaskKind::PATH_AGGREGATE;
}

// While one is alive on a thread, llm() calls on that thread only look their inputs up: an input
// already answered (in the expression's cache or the answer store) gets its answer, any other
// input gets NULL without asking the model, and nothing counts in llm_usage(). The planner uses it
// to estimate how many of a predicate's inputs are already answered (M5 phase 2).
class LlmAnswerProbe {
public:
    LlmAnswerProbe();
    ~LlmAnswerProbe();
    DELETE_COPY_AND_MOVE(LlmAnswerProbe);

    static LlmAnswerProbe* current();
    void record(bool answered, uint64_t inputChars) {
        numInputs++;
        numAnswered += answered;
        numInputChars += inputChars;
    }
    uint64_t getNumInputs() const { return numInputs; }
    uint64_t getNumAnswered() const { return numAnswered; }
    // Characters of the serialized inputs looked up, for the planner's estimate of their tokens.
    uint64_t getNumInputChars() const { return numInputChars; }

private:
    LlmAnswerProbe* previous;
    uint64_t numInputs = 0;
    uint64_t numAnswered = 0;
    uint64_t numInputChars = 0;
};

// While one is alive on a thread, the row-wise llm calls (llm(), llm_score()) on that thread do
// not ask the model and count nothing: a row with a NULL input gets NULL, as always, and every
// other row is marked not NULL with an unspecified value. The projection that stops early under
// ORDER BY llm_score(...) DESC LIMIT k uses it to find the rows whose score is NULL without the
// model: NULL sorts first under DESC, so those rows must reach the sort even after the stop.
class LlmNullInputProbe {
public:
    LlmNullInputProbe();
    ~LlmNullInputProbe();
    DELETE_COPY_AND_MOVE(LlmNullInputProbe);

    static bool isActive();
};

// Shared by every thread and every evaluator copy of one bound llm expression. Deduplicates
// identical inputs, caches results, packs rows into batched requests and sends them concurrently.
class LlmRuntime {
public:
    LlmRuntime(LlmModelConfig config, LlmPromptTemplate prompt, LlmTaskKind kind);

    // Each row holds the JSON-serialized values of the template inputs. The returned values have
    // the template's result type; a null value means the model gave no usable answer. The image
    // inputs of the rows (imageInput) are in `images`.
    std::vector<std::unique_ptr<common::Value>> resolve(
        const std::vector<std::vector<std::string>>& rows, LlmImages* images = nullptr);

    // The serialized input of an image ({{x, IMAGE}}), {"image":"sha256:..."}, whose bytes are
    // added to `images`: `data` is the image's bytes (a BLOB) or its source (a path, URL or data
    // URI). A source the expression has hashed before is not read again until a request needs it.
    std::string imageInput(const std::string& data, bool isBytes, LlmImages& images);

    // Asks the model to produce a relation whose columns are the template outputs.
    std::vector<std::vector<std::unique_ptr<common::Value>>> generate();

    // One free-form request outside of row batching, e.g. a planner question (llm_rewrite.h).
    // Counts against llm_max_calls and llm_usage() like any other request. Images (label and
    // image) follow the user message.
    std::string ask(const std::string& systemMessage, const std::string& userMessage,
        const std::string& responseSchema,
        const std::vector<std::pair<std::string, const LlmImage*>>& images = {});

    // Answers are looked up in, and new ones added to, this store (M3 phase 5); with
    // maxAgeSeconds > 0, older answers are asked again (M5 phase 1).
    void setAnswerStore(std::shared_ptr<LlmAnswerStore> store, uint64_t maxAgeSeconds = 0);

    const LlmPromptTemplate& getPrompt() const { return prompt; }
    const LlmModelConfig& getConfig() const { return config; }

    // What this runtime (one llm expression) did, for PROFILE output; the process-wide totals
    // are in LlmUsageStats.
    const LlmUsageStats& getUsage() const { return usage; }
    LlmTaskKind getKind() const { return kind; }
    // Time threads spent in resolve() waiting for model answers, summed over threads.
    uint64_t getWaitMicros() const { return waitMicros.load(); }

private:
    struct RowRequest {
        std::string key;
        const std::vector<std::string>* inputs;
        // The images of the call the row came from (resolve), if the prompt has image inputs.
        const LlmImages* images = nullptr;
    };
    // An image of a request: its label in the rows ("[image 3]") and its bytes.
    using RequestImages = std::vector<std::pair<std::string, const LlmImage*>>;

    // resolve() under an LlmAnswerProbe.
    std::vector<std::unique_ptr<common::Value>> lookUp(
        const std::vector<std::vector<std::string>>& rows, LlmAnswerProbe& probe);
    std::vector<std::unique_ptr<common::Value>> callBatch(const std::vector<RowRequest>& batch);
    // Sends the batches while fewer than config.numThreads requests to the endpoint are in flight
    // (LlmRequestSlots); a request starts as soon as another one finishes.
    std::vector<std::vector<std::unique_ptr<common::Value>>> callBatches(
        const std::vector<std::vector<RowRequest>>& batches);
    std::vector<std::unique_ptr<common::Value>> requestBatch(const std::vector<RowRequest>& batch,
        bool retry = false);
    // G4: the rows to ask, grouped into batches (indices into misses), in the order
    // config.batchOrder gives, cut at config.batchSize rows and config.batchTokens tokens.
    std::vector<std::vector<size_t>> makeBatches(const std::vector<RowRequest>& misses) const;
    // With images, the user message is followed by each image's label and the image itself, then
    // by afterImages (appended to the message when there are no images).
    std::string complete(const std::string& systemMessage, const std::string& userMessage,
        const std::string& responseSchema, const RequestImages& images = {},
        const std::string& afterImages = "", uint64_t retryRows = 0);
    // The hashes of the image inputs of a row, in input order (empty for a prompt without any).
    std::vector<std::string> imageHashes(const std::vector<std::string>& inputs) const;
    void reserveCalls(uint64_t numCalls);
    // An answer from its output object ({"<output>": ..., ...}), as the model replies for a row;
    // null if the object has none of the outputs.
    std::unique_ptr<common::Value> outputsFromJson(yyjson_val* object) const;
    // The output object of an answer, the inverse of outputsFromJson.
    std::string outputsToJson(const common::Value& value) const;
    // The response schema of a request of rows: {"results":[{"id":..., <outputs>}]}.
    std::string rowSchema() const;

private:
    LlmModelConfig config;
    LlmPromptTemplate prompt;
    LlmTaskKind kind;
    std::mutex mtx;
    std::unordered_map<std::string, std::unique_ptr<common::Value>> cache;
    // Inputs some thread is asking the model for right now. A thread that meets one of them waits
    // for that answer instead of asking again (a null answer means the model gave none).
    std::unordered_map<std::string, std::shared_future<std::shared_ptr<const common::Value>>>
        inFlight;
    LlmRequestSlots& requestSlots;
    std::atomic<uint64_t> numCalls{0};
    std::atomic<bool> useResponseSchema{true};
    LlmUsageStats usage;
    std::atomic<uint64_t> waitMicros{0};
    std::shared_ptr<LlmAnswerStore> answerStore;
    // The hash of every image source (a path or URL) the expression has read.
    std::mutex imageMtx;
    std::unordered_map<std::string, std::string> imageHashBySource;
    // What the question is, apart from its inputs: model, endpoint, temperature, task kind,
    // canonical instruction and outputs. Settings that do not change the question (batch size,
    // threads, limits) are left out.
    std::string answerKeyPrefix;
    std::string answerQuestionID;
    LlmQuestionInfo answerQuestion;
    uint64_t answerMaxAge = 0;
};

// JSON text for a value, used both in prompts and as the dedup/cache key. A node becomes
// {"label": ..., "properties": {...}}, a relationship {"type": ..., "properties": {...}}, and a
// path the list of its nodes and relationships in path order, each relationship with its direction.
// Internal ids are left out and NULL properties are skipped.
std::string valueToJson(const common::Value& value);

// Field names of the struct the binder puts around a relationship input whose endpoints are each
// in a single node table, so that the relationship is serialized with "from" and "to" (the
// endpoints' labels and primary keys). The endpoint structs carry the node's internal id in
// REL_INPUT_ENDPOINT_ID, used only to tell which endpoint is the source.
inline constexpr const char* REL_INPUT_REL = "__llm_rel";
inline constexpr const char* REL_INPUT_SRC = "__llm_src";
inline constexpr const char* REL_INPUT_DST = "__llm_dst";
inline constexpr const char* REL_INPUT_ENDPOINT_ID = "__llm_id";
// First field of the struct the binder builds for a relationship without its endpoints ({{r,
// EXC}}, and the relationship of {{r, INC}} in a recursive pattern's predicate): the type, then
// the relationship's internal id (REL_INPUT_ENDPOINT_ID, left out of the JSON), then its
// properties. It is serialized like a relationship. In a REL_INPUT_REL struct
// whose relationship is such a struct, REL_INPUT_SRC and REL_INPUT_DST are the stored source and
// destination.
inline constexpr const char* REL_INPUT_TYPE = "__llm_type";

// Field names of a subgraph value (subgraph(), G1): its nodes and its relationships, each
// deduplicated and sorted by internal id, with only the relationships whose endpoints are among the
// nodes. _llm_subgraph_keep(g, names) adds SUBGRAPH_KEEP, the only properties to serialize. A
// subgraph is serialized as {"nodes":[{"ref":"n0",...}],"edges":[{"type":...,"from":"n0",...}]}.
inline constexpr const char* SUBGRAPH_NODES = "__llm_subgraph_nodes";
inline constexpr const char* SUBGRAPH_RELS = "__llm_subgraph_rels";
inline constexpr const char* SUBGRAPH_KEEP = "__llm_subgraph_keep";

bool isSubgraphType(const common::LogicalType& type);
// A subgraph value as llm_sg_agg and llm_path_agg send it:
// {"nodes":[{"ref":"n0","label":..,<properties>}],"edges":{"<type>":[["n0","n1"],...]}}.
std::string graphAggregateToJson(const common::Value& value);

} // namespace llm
} // namespace function
} // namespace lbug
