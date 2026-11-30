#include "function/llm/llm_runtime.h"
#include "function/llm/graphmine_contract.h"

#include <algorithm>
#include <chrono>
#include <future>
#include <thread>
#include <unordered_set>

#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "extension/extension.h"
#include "httplib.h"
#include "llm_json.h"
#include <format>

using namespace lbug::common;

namespace lbug {
namespace function {
namespace llm {

LlmUsageStats& LlmUsageStats::get() {
    static LlmUsageStats stats;
    return stats;
}

LlmRequestSlots& LlmRequestSlots::get(const std::string& baseURL) {
    static std::mutex mtx;
    static std::unordered_map<std::string, std::unique_ptr<LlmRequestSlots>> slotsByURL;
    std::lock_guard lck{mtx};
    auto& slots = slotsByURL[baseURL];
    if (slots == nullptr) {
        slots = std::make_unique<LlmRequestSlots>();
    }
    return *slots;
}

void LlmRequestSlots::acquire(uint64_t limit) {
    std::unique_lock lck{mtx};
    requestDone.wait(lck, [&] { return numInFlight < std::max<uint64_t>(1, limit); });
    numInFlight++;
}

void LlmRequestSlots::release() {
    {
        std::lock_guard lck{mtx};
        numInFlight--;
    }
    // Waiters have different limits: the one a free slot lets through may not be the first.
    requestDone.notify_all();
}

namespace {


constexpr const char* ROW_SYSTEM_MESSAGE =
    "You are a precise data-processing function running inside a graph database query. Apply "
    "the instruction to every input row independently and reply with one JSON object only, "
    "with no explanations or code fences.";

constexpr const char* GENERATE_SYSTEM_MESSAGE =
    "You are a precise data-generation function running inside a graph database query. Reply "
    "with one JSON object only, with no explanations or code fences.";

std::string joinKey(const std::vector<std::string>& inputs) {
    std::string key = "[";
    for (auto i = 0u; i < inputs.size(); ++i) {
        if (i > 0) {
            key += ",";
        }
        key += inputs[i];
    }
    return key + "]";
}

// The input fields of a row as the model sees them: "<input name>":<input>, comma-separated.
std::string inputFields(const LlmPromptTemplate& prompt, const std::vector<std::string>& inputs) {
    std::string fields;
    for (auto j = 0u; j < prompt.inputNames.size(); ++j) {
        fields += (j > 0 ? "," : "") + jsonQuote(prompt.inputNames[j]) + ":" + inputs[j];
    }
    return fields;
}

// G4: values of the inputs at least this long once serialized can be shared by the rows of a batch.
constexpr size_t MIN_SHARED_CHARS = 32;

// Whether a provider took a response schema (structured outputs) for a model, remembered for the
// process. Providers reject schemas they find too complex: Anthropic models on OpenRouter answered
// a schema of 15 object-list outputs with HTTP 400 "The compiled grammar is too large" (2026-11-15).
// The request is then sent again without the schema; a large schema not tried yet is tried with one
// request before the others go out, so that they do not all fail the same way at once.
enum class SchemaSupport : uint8_t { UNKNOWN, ACCEPTED, REJECTED };
constexpr size_t LARGE_SCHEMA_CHARS = 2000;
std::mutex schemaSupportMtx;
std::unordered_map<std::string, SchemaSupport> schemaSupport;

std::string schemaKey(const LlmModelConfig& config, const std::string& schema) {
    return config.model + "\n" + config.baseURL + "\n" + schema;
}

SchemaSupport getSchemaSupport(const std::string& key) {
    std::lock_guard lck{schemaSupportMtx};
    auto it = schemaSupport.find(key);
    return it == schemaSupport.end() ? SchemaSupport::UNKNOWN : it->second;
}

void setSchemaSupport(const std::string& key, SchemaSupport support) {
    std::lock_guard lck{schemaSupportMtx};
    schemaSupport[key] = support;
}

// What an image is taken to cost in a request, in tokens, for llm_batch_tokens: providers count
// from about 260 (Gemini) to about 1,600 (Claude, a large image).
constexpr uint64_t IMAGE_TOKENS = 1000;

std::string writeJson(yyjson_val* val) {
    size_t len = 0;
    char* text = yyjson_val_write(val, 0, &len);
    std::string result = text == nullptr ? "" : std::string(text, len);
    free(text); // NOLINT(*-no-malloc)
    return result;
}

void collectValues(yyjson_val* val, std::vector<std::string>& out) {
    auto text = writeJson(val);
    if (text.size() < MIN_SHARED_CHARS) {
        return; // Its parts are shorter still.
    }
    out.push_back(std::move(text));
    if (yyjson_is_obj(val)) {
        size_t idx = 0, max = 0;
        yyjson_val *key = nullptr, *child = nullptr;
        yyjson_obj_foreach(val, idx, max, key, child) {
            collectValues(child, out);
        }
    } else if (yyjson_is_arr(val)) {
        size_t idx = 0, max = 0;
        yyjson_val* child = nullptr;
        yyjson_arr_foreach(val, idx, max, child) {
            collectValues(child, out);
        }
    }
}

// The footprint of a row: the JSON values of its inputs, at any depth, at least
// MIN_SHARED_CHARS long once serialized, each once (G4).
std::vector<std::string> footprint(const std::vector<std::string>& inputs) {
    std::vector<std::string> result;
    for (auto& input : inputs) {
        auto doc = yyjson_read(input.c_str(), input.size(), 0);
        if (doc == nullptr) {
            if (input.size() >= MIN_SHARED_CHARS) {
                result.push_back(input);
            }
            continue;
        }
        collectValues(yyjson_doc_get_root(doc), result);
        yyjson_doc_free(doc);
    }
    std::sort(result.begin(), result.end());
    result.erase(std::unique(result.begin(), result.end()), result.end());
    return result;
}

// An input with the values listed in `shared` (from the outside in) replaced by their names; a
// shared value gets its name ("@1", "@2", ...) on first use and is appended to `listed`.
std::string rewriteShared(yyjson_val* val, const std::unordered_map<std::string, uint64_t>& counts,
    std::unordered_map<std::string, std::string>& names,
    std::vector<std::pair<std::string, std::string>>& listed) {
    auto text = writeJson(val);
    if (text.size() >= MIN_SHARED_CHARS) {
        auto it = counts.find(text);
        if (it != counts.end() && it->second >= 2) {
            auto [name, isNew] = names.try_emplace(text);
            if (isNew) {
                name->second = "@" + std::to_string(listed.size() + 1);
                listed.emplace_back(name->second, text);
            }
            return jsonQuote(name->second);
        }
    }
    if (yyjson_is_obj(val)) {
        std::string result = "{";
        size_t idx = 0, max = 0;
        yyjson_val *key = nullptr, *child = nullptr;
        yyjson_obj_foreach(val, idx, max, key, child) {
            result += (idx > 0 ? "," : "") + writeJson(key) + ":" +
                      rewriteShared(child, counts, names, listed);
        }
        return result + "}";
    }
    if (yyjson_is_arr(val)) {
        std::string result = "[";
        size_t idx = 0, max = 0;
        yyjson_val* child = nullptr;
        yyjson_arr_foreach(val, idx, max, child) {
            result += (idx > 0 ? "," : "") + rewriteShared(child, counts, names, listed);
        }
        return result + "]";
    }
    return text;
}

std::string describeFields(const std::vector<LlmOutputField>& fields) {
    std::string result;
    for (auto i = 0u; i < fields.size(); ++i) {
        if (i > 0) {
            result += ", ";
        }
        result += "`" + fields[i].name + "` (" + typeToPromptName(fields[i].type) + ")";
    }
    return result;
}

std::string objectSchema(const std::vector<LlmOutputField>& fields, bool withId) {
    std::string properties = withId ? R"("id":{"type":"integer"})" : "";
    std::string required = withId ? R"("id")" : "";
    for (auto& field : fields) {
        if (!properties.empty()) {
            properties += ",";
            required += ",";
        }
        properties += jsonQuote(field.name) + ":" + typeToJsonSchema(field.type);
        required += jsonQuote(field.name);
    }
    return R"({"type":"object","properties":{)" + properties + R"(},"required":[)" + required +
           R"(],"additionalProperties":false})";
}

std::string arraySchema(const std::string& key, const std::string& itemSchema) {
    return R"({"type":"object","properties":{)" + jsonQuote(key) + R"(:{"type":"array","items":)" +
           itemSchema + R"(}},"required":[)" + jsonQuote(key) +
           R"(],"additionalProperties":false})";
}

std::string snippet(const std::string& text) {
    return text.size() <= 300 ? text : text.substr(0, 300) + "...";
}

// ---------------------------------------------------------------------------
// Offline deterministic model ("mock" / "mock:<name>") used by tests.
// ---------------------------------------------------------------------------

// Plain text of one serialized input: strings are unquoted, lists are joined with spaces.
std::string mockText(const std::string& inputJson, size_t& numValues) {
    numValues = 1;
    auto doc = yyjson_read(inputJson.c_str(), inputJson.size(), 0);
    if (doc == nullptr) {
        return inputJson;
    }
    auto root = yyjson_doc_get_root(doc);
    std::string text;
    auto append = [&](yyjson_val* val) {
        if (!text.empty()) {
            text += " ";
        }
        if (yyjson_is_str(val)) {
            text += yyjson_get_str(val);
        } else {
            size_t len = 0;
            char* raw = yyjson_val_write(val, 0, &len);
            text.append(raw, len);
            free(raw); // NOLINT(*-no-malloc)
        }
    };
    if (yyjson_is_arr(root)) {
        numValues = yyjson_arr_size(root);
        size_t idx = 0, max = 0;
        yyjson_val* child = nullptr;
        yyjson_arr_foreach(root, idx, max, child) {
            append(child);
        }
    } else {
        append(root);
    }
    yyjson_doc_free(doc);
    return text;
}

std::vector<std::string> mockWords(const std::string& text) {
    std::vector<std::string> words;
    std::string current;
    for (unsigned char c : text) {
        if (std::isalnum(c)) {
            current += static_cast<char>(std::tolower(c));
        } else if (!current.empty()) {
            words.push_back(std::move(current));
            current.clear();
        }
    }
    if (!current.empty()) {
        words.push_back(std::move(current));
    }
    return words;
}

bool mockIsNegative(const std::vector<std::string>& words) {
    static const std::vector<std::string> negativeWords = {"bad", "awful", "terrible", "worst",
        "hate", "crash", "crashed", "boring", "negative", "broken"};
    return std::any_of(words.begin(), words.end(), [](const std::string& word) {
        return std::find(negativeWords.begin(), negativeWords.end(), word) != negativeWords.end();
    });
}

// The mock answer of a graph aggregate (llm_sg_agg, llm_path_agg) to a STRING output: the size of
// the graph it was sent.
std::string mockGraphSize(const std::string& graphJson) {
    size_t numNodes = 0, numEdges = 0;
    if (auto doc = yyjson_read(graphJson.c_str(), graphJson.size(), 0); doc != nullptr) {
        auto root = yyjson_doc_get_root(doc);
        numNodes = yyjson_arr_size(yyjson_obj_get(root, "nodes"));
        // The relationships are grouped by type.
        size_t idx = 0, max = 0;
        yyjson_val* type = nullptr;
        yyjson_val* edges = nullptr;
        yyjson_obj_foreach(yyjson_obj_get(root, "edges"), idx, max, type, edges) {
            numEdges += yyjson_arr_size(edges);
        }
        yyjson_doc_free(doc);
    }
    return std::to_string(numNodes) + " nodes, " + std::to_string(numEdges) + " edges";
}

std::string mockFieldJson(const LlmOutputField& field, const std::string& text, size_t numValues,
    bool isAggregate) {
    auto words = mockWords(text);
    switch (field.type.getLogicalTypeID()) {
    case LogicalTypeID::BOOL:
        return mockIsNegative(words) ? "true" : "false";
    case LogicalTypeID::INT64:
        return std::to_string(text.size());
    case LogicalTypeID::DOUBLE:
        return std::to_string(words.size()) + ".5";
    case LogicalTypeID::STRUCT: {
        // Each field as if it were an output of its own.
        std::string result = "{";
        for (auto& child : StructType::getFields(field.type)) {
            result += (result.size() > 1 ? "," : "") + jsonQuote(child.getName()) + ":" +
                      mockFieldJson(LlmOutputField{child.getName(), child.getType().copy()}, text,
                          numValues, isAggregate);
        }
        return result + "}";
    }
    case LogicalTypeID::LIST: {
        auto childID = ListType::getChildType(field.type).getLogicalTypeID();
        std::string result = "[";
        if (childID == LogicalTypeID::STRUCT) {
            // One object per word, made from that word.
            auto child = LlmOutputField{field.name, ListType::getChildType(field.type).copy()};
            for (auto i = 0u; i < words.size(); ++i) {
                result += (i > 0 ? "," : "") + mockFieldJson(child, words[i], 1, isAggregate);
            }
            return result + "]";
        }
        if (childID != LogicalTypeID::BOOL) {
            for (auto i = 0u; i < words.size(); ++i) {
                if (i > 0) {
                    result += ",";
                }
                result += childID == LogicalTypeID::STRING ? jsonQuote(words[i]) :
                                                             std::to_string(words[i].size());
            }
        }
        return result + "]";
    }
    default:
        if (isAggregate) {
            return jsonQuote(std::to_string(numValues) + " values");
        }
        return jsonQuote(words.empty() ? "" : words[0]);
    }
}

struct Endpoint {
    std::string schemeHostPort;
    std::string path;
};

Endpoint parseEndpoint(const std::string& url) {
    auto schemeEnd = url.find("://");
    if (schemeEnd == std::string::npos) {
        throw RuntimeException(
            "llm: llm_base_url must start with http:// or https://, got '" + url + "'.");
    }
    auto hostEnd = url.find('/', schemeEnd + 3);
    Endpoint endpoint;
    endpoint.schemeHostPort = url.substr(0, hostEnd);
    endpoint.path = hostEnd == std::string::npos ? "" : url.substr(hostEnd);
    while (!endpoint.path.empty() && endpoint.path.back() == '/') {
        endpoint.path.pop_back();
    }
    return endpoint;
}

// Returns the assistant message of an OpenAI-compatible chat completion and records token usage,
// both process-wide and for the runtime that sent the request.
std::string extractContent(const std::string& body, LlmUsageStats& runtimeUsage) {
    auto doc = yyjson_read(body.c_str(), body.size(), 0);
    if (doc == nullptr) {
        return "";
    }
    auto root = yyjson_doc_get_root(doc);
    if (auto error = yyjson_obj_get(root, "error"); error != nullptr) {
        auto message = yyjson_get_str(yyjson_obj_get(error, "message"));
        std::string detail = message != nullptr ? message : snippet(body);
        yyjson_doc_free(doc);
        throw RuntimeException("llm: model API returned an error: " + detail);
    }
    auto& stats = LlmUsageStats::get();
    if (auto usage = yyjson_obj_get(root, "usage"); usage != nullptr) {
        auto promptTokens = yyjson_obj_get(usage, "prompt_tokens");
        auto completionTokens = yyjson_obj_get(usage, "completion_tokens");
        if (yyjson_is_num(promptTokens)) {
            stats.promptTokens += static_cast<uint64_t>(yyjson_get_num(promptTokens));
            runtimeUsage.promptTokens += static_cast<uint64_t>(yyjson_get_num(promptTokens));
        }
        if (yyjson_is_num(completionTokens)) {
            stats.completionTokens += static_cast<uint64_t>(yyjson_get_num(completionTokens));
            runtimeUsage.completionTokens +=
                static_cast<uint64_t>(yyjson_get_num(completionTokens));
        }
    }
    std::string content;
    auto choice = yyjson_arr_get(yyjson_obj_get(root, "choices"), 0);
    auto message = yyjson_obj_get(choice, "message");
    if (auto text = yyjson_get_str(yyjson_obj_get(message, "content"))) {
        content = text;
    }
    yyjson_doc_free(doc);
    return content;
}

} // namespace

LlmRuntime::LlmRuntime(LlmModelConfig config, LlmPromptTemplate prompt, LlmTaskKind kind)
    : config{std::move(config)}, prompt{std::move(prompt)}, kind{kind},
      requestSlots{LlmRequestSlots::get(this->config.baseURL)} {}

void LlmRuntime::setAnswerStore(std::shared_ptr<LlmAnswerStore> store, uint64_t maxAgeSeconds) {
    answerStore = std::move(store);
    answerMaxAge = maxAgeSeconds;
    answerKeyPrefix = config.model + "\n" + config.baseURL + "\n" +
                      std::to_string(config.temperature) + "\n" +
                      taskKindInfo(kind).key + "\n" + prompt.canonicalInstruction + graphmineCacheIdentity();
    std::string outputs;
    for (auto& output : prompt.outputs) {
        answerKeyPrefix += "\n" + output.name + ":" + output.type.toString();
        outputs += (outputs.empty() ? "" : ", ") + output.name + " " + output.type.toString();
    }
    answerQuestionID = LlmAnswerStore::makeQuestionID(answerKeyPrefix);
    answerQuestion = LlmQuestionInfo{config.model,
        (kind == LlmTaskKind::ROW ? std::string() :
                                    std::string(taskKindInfo(kind).functionName) + ": ") +
            prompt.canonicalInstruction + " -> " + outputs};
}

std::string LlmRuntime::ask(const std::string& systemMessage, const std::string& userMessage,
    const std::string& responseSchema,
    const std::vector<std::pair<std::string, const LlmImage*>>& images) {
    reserveCalls(1);
    LlmUsageStats::get().requestImages += images.size();
    usage.requestImages += images.size();
    return complete(systemMessage, userMessage, responseSchema, images);
}

void LlmRuntime::reserveCalls(uint64_t numCallsToReserve) {
    auto previous = numCalls.fetch_add(numCallsToReserve);
    if (previous + numCallsToReserve > config.maxCalls) {
        throw RuntimeException(std::format(
            "llm: this query needs more than llm_max_calls={} model calls for one llm expression. "
            "Raise the limit with CALL llm_max_calls=<n>.",
            config.maxCalls));
    }
}

static thread_local LlmAnswerProbe* currentProbe = nullptr;

LlmAnswerProbe::LlmAnswerProbe() : previous{currentProbe} {
    currentProbe = this;
}

LlmAnswerProbe::~LlmAnswerProbe() {
    currentProbe = previous;
}

static thread_local uint32_t nullInputProbeDepth = 0;

LlmNullInputProbe::LlmNullInputProbe() {
    nullInputProbeDepth++;
}

LlmNullInputProbe::~LlmNullInputProbe() {
    nullInputProbeDepth--;
}

bool LlmNullInputProbe::isActive() {
    return nullInputProbeDepth > 0;
}

LlmAnswerProbe* LlmAnswerProbe::current() {
    return currentProbe;
}

std::vector<std::unique_ptr<Value>> LlmRuntime::lookUp(
    const std::vector<std::vector<std::string>>& rows, LlmAnswerProbe& probe) {
    const auto resultType = prompt.getResultType();
    std::vector<std::unique_ptr<Value>> results;
    std::lock_guard lck{mtx};
    for (auto& row : rows) {
        auto key = joinKey(row);
        std::unique_ptr<Value> value;
        if (auto it = cache.find(key); it != cache.end()) {
            value = it->second->copy();
        } else if (answerStore != nullptr) {
            if (auto stored = answerStore->get(LlmAnswerStore::makeKey(answerKeyPrefix, key),
                    answerMaxAge)) {
                if (auto doc = yyjson_read(stored->c_str(), stored->size(), 0); doc != nullptr) {
                    value = outputsFromJson(yyjson_doc_get_root(doc));
                    yyjson_doc_free(doc);
                }
            }
        }
        if (value != nullptr && value->isNull()) {
            value = nullptr;
        }
        probe.record(value != nullptr, key.size());
        results.push_back(value != nullptr ?
                              std::move(value) :
                              std::make_unique<Value>(Value::createNullValue(resultType)));
    }
    return results;
}

std::vector<std::unique_ptr<Value>> LlmRuntime::resolve(
    const std::vector<std::vector<std::string>>& rows, LlmImages* images) {
    if (auto probe = LlmAnswerProbe::current()) {
        return lookUp(rows, *probe);
    }
    const auto start = std::chrono::steady_clock::now();
    auto& stats = LlmUsageStats::get();
    stats.inputRows += rows.size();
    usage.inputRows += rows.size();
    std::vector<std::unique_ptr<Value>> results(rows.size());
    // Deduplicate identical inputs and answer what we already know from the cache.
    std::unordered_map<std::string, std::vector<size_t>> positionsByKey;
    std::vector<RowRequest> misses;
    // One promise per miss, fulfilled for the threads that wait on the same input.
    std::vector<std::promise<std::shared_ptr<const Value>>> missPromises;
    // Inputs another thread is already asking for.
    std::vector<std::pair<std::string, std::shared_future<std::shared_ptr<const Value>>>> waits;
    const auto resultType = prompt.getResultType();
    {
        std::lock_guard lck{mtx};
        for (auto i = 0u; i < rows.size(); ++i) {
            auto key = joinKey(rows[i]);
            if (auto it = cache.find(key); it != cache.end()) {
                results[i] = it->second->copy();
                continue;
            }
            if (answerStore != nullptr) {
                // An answer an earlier statement (or process) got for this input.
                if (auto stored = answerStore->get(LlmAnswerStore::makeKey(answerKeyPrefix, key),
                        answerMaxAge)) {
                    auto doc = yyjson_read(stored->c_str(), stored->size(), 0);
                    if (doc != nullptr) {
                        // Stored as the row's output object, as the model gives it.
                        auto value = outputsFromJson(yyjson_doc_get_root(doc));
                        yyjson_doc_free(doc);
                        if (value != nullptr && !value->isNull()) {
                            stats.storedHits++;
                            usage.storedHits++;
                            results[i] = value->copy();
                            cache.emplace(key, std::move(value));
                            continue;
                        }
                    }
                }
            }
            auto [entry, isNew] = positionsByKey.try_emplace(key);
            entry->second.push_back(i);
            if (!isNew) {
                continue;
            }
            if (auto it = inFlight.find(key); it != inFlight.end()) {
                waits.emplace_back(key, it->second);
                continue;
            }
            misses.push_back(RowRequest{key, &rows[i], images});
            missPromises.emplace_back();
            inFlight.emplace(key, missPromises.back().get_future().share());
        }
    }
    if (!misses.empty()) {
        stats.llmRows += misses.size();
        usage.llmRows += misses.size();
        // Indices into misses, one list per batch (G4: ordered and cut by makeBatches).
        const auto members = makeBatches(misses);
        std::vector<std::vector<RowRequest>> batches;
        for (auto& batchMembers : members) {
            auto& batch = batches.emplace_back();
            for (auto m : batchMembers) {
                batch.push_back(misses[m]);
            }
        }
        std::vector<std::vector<std::unique_ptr<Value>>> batchResults(batches.size());
        try {
            // The images of the rows to ask that were known only by their source.
            if (images != nullptr && prompt.hasImageInputs()) {
                for (auto& miss : misses) {
                    for (auto& hash : imageHashes(*miss.inputs)) {
                        images->load(hash);
                    }
                }
            }
            reserveCalls(batches.size());
            batchResults = callBatches(batches);
        } catch (...) {
            // Waiting threads fail with the same error.
            std::lock_guard lck{mtx};
            for (auto m = 0u; m < misses.size(); ++m) {
                missPromises[m].set_exception(std::current_exception());
                inFlight.erase(misses[m].key);
            }
            throw;
        }
        std::vector<std::pair<std::string, std::string>> newAnswers;
        {
            std::lock_guard lck{mtx};
            for (auto b = 0u; b < batches.size(); ++b) {
                for (auto k = 0u; k < batches[b].size(); ++k) {
                    const auto m = members[b][k];
                    auto& value = batchResults[b][k];
                    inFlight.erase(misses[m].key);
                    if (value == nullptr) {
                        stats.failedRows++;
                        usage.failedRows++;
                        missPromises[m].set_value(nullptr);
                        continue;
                    }
                    for (auto pos : positionsByKey.at(batches[b][k].key)) {
                        results[pos] = value->copy();
                    }
                    missPromises[m].set_value(std::shared_ptr<const Value>(value->copy()));
                    if (answerStore != nullptr && !value->isNull()) {
                        newAnswers.emplace_back(
                            LlmAnswerStore::makeKey(answerKeyPrefix, batches[b][k].key),
                            outputsToJson(*value));
                    }
                    cache.emplace(batches[b][k].key, std::move(value));
                }
            }
        }
        if (answerStore != nullptr && !graphmineStrict()) {
            answerStore->put(answerQuestionID, answerQuestion, newAnswers);
        }
    }
    // Only after sending our own requests: the threads we wait for may wait on ours as well.
    for (auto& [key, answer] : waits) {
        auto& value = answer.get();
        if (value == nullptr) {
            continue;
        }
        for (auto pos : positionsByKey.at(key)) {
            results[pos] = value->copy();
        }
    }
    for (auto& result : results) {
        if (result == nullptr) {
            result = std::make_unique<Value>(Value::createNullValue(resultType));
        }
    }
    if (!misses.empty() || !waits.empty()) {
        waitMicros += std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - start)
                          .count();
    }
    return results;
}

std::string LlmRuntime::imageInput(const std::string& data, bool isBytes, LlmImages& images) {
    if (isBytes) {
        auto hash = imageHash(data);
        if (images.get(hash) == nullptr) {
            images.add(hash, makeImage(data, "a BLOB image input"));
        }
        return imageInputJson(hash);
    }
    // A data URI is its own bytes: it is not worth remembering.
    const bool isDataURI = data.starts_with("data:");
    if (!isDataURI) {
        std::lock_guard lck{imageMtx};
        if (auto it = imageHashBySource.find(data); it != imageHashBySource.end()) {
            images.addSource(it->second, data);
            return imageInputJson(it->second);
        }
    }
    auto bytes = readImageSource(data);
    auto hash = imageHash(bytes);
    if (images.get(hash) == nullptr) {
        images.add(hash, makeImage(bytes, isDataURI ? "a data URI image input" : "'" + data + "'"));
    }
    if (!isDataURI) {
        std::lock_guard lck{imageMtx};
        imageHashBySource.emplace(data, hash);
    }
    return imageInputJson(hash);
}

std::vector<std::string> LlmRuntime::imageHashes(const std::vector<std::string>& inputs) const {
    std::vector<std::string> hashes;
    if (kind != LlmTaskKind::ROW) {
        return hashes;
    }
    for (auto j = 0u; j < inputs.size(); ++j) {
        if (prompt.isImageInput(j)) {
            if (auto hash = imageHashOf(inputs[j])) {
                hashes.push_back(std::move(*hash));
            }
        }
    }
    return hashes;
}

std::vector<std::vector<size_t>> LlmRuntime::makeBatches(
    const std::vector<RowRequest>& misses) const {
    const auto n = misses.size();
    const auto batchSize = std::max<uint64_t>(1, config.batchSize);
    const auto batchOrder = StringUtils::getLower(config.batchOrder);
    std::vector<size_t> order;
    if (batchOrder == "sort" || batchOrder == "cluster") {
        // Footprints, and the values at least two rows share.
        std::vector<std::vector<std::string>> footprints(n);
        std::unordered_map<std::string, std::vector<size_t>> rowsOf;
        for (auto i = 0u; i < n; ++i) {
            footprints[i] = footprint(*misses[i].inputs);
            for (auto& value : footprints[i]) {
                rowsOf[value].push_back(i);
            }
        }
        std::erase_if(rowsOf, [](auto& entry) { return entry.second.size() < 2; });
        if (batchOrder == "sort") {
            // Group rows by the longest value they share with another row, groups in the order
            // they first appear; rows sharing nothing keep their order, after the groups.
            std::unordered_map<std::string, size_t> groupOf;
            std::vector<size_t> group(n, SIZE_MAX);
            for (auto i = 0u; i < n; ++i) {
                const std::string* key = nullptr;
                for (auto& value : footprints[i]) {
                    if (rowsOf.contains(value) && (key == nullptr || value.size() > key->size())) {
                        key = &value;
                    }
                }
                if (key != nullptr) {
                    group[i] = groupOf.try_emplace(*key, groupOf.size()).first->second;
                }
            }
            order.resize(n);
            for (auto i = 0u; i < n; ++i) {
                order[i] = i;
            }
            std::stable_sort(order.begin(), order.end(),
                [&](size_t a, size_t b) { return group[a] < group[b]; });
        } else {
            // Greedy: seed a batch with the first row not placed yet, then add the row sharing
            // the most characters with what the batch has; fill up in arrival order.
            std::vector<bool> placed(n, false);
            size_t nextArrival = 0;
            while (order.size() < n) {
                while (placed[nextArrival]) {
                    ++nextArrival;
                }
                std::unordered_map<size_t, uint64_t> score;
                std::unordered_set<std::string> values;
                auto place = [&](size_t i) {
                    placed[i] = true;
                    score.erase(i);
                    order.push_back(i);
                    for (auto& value : footprints[i]) {
                        auto it = rowsOf.find(value);
                        if (it == rowsOf.end() || !values.insert(value).second) {
                            continue;
                        }
                        for (auto r : it->second) {
                            if (!placed[r]) {
                                score[r] += value.size();
                            }
                        }
                    }
                };
                place(nextArrival);
                for (auto k = 1u; k < batchSize && order.size() < n; ++k) {
                    size_t best = SIZE_MAX;
                    for (auto& [r, s] : score) {
                        if (best == SIZE_MAX || s > score.at(best) ||
                            (s == score.at(best) && r < best)) {
                            best = r;
                        }
                    }
                    if (best == SIZE_MAX) {
                        while (placed[nextArrival]) {
                            ++nextArrival;
                        }
                        best = nextArrival;
                    }
                    place(best);
                }
            }
        }
    } else {
        order.resize(n);
        for (auto i = 0u; i < n; ++i) {
            order[i] = i;
        }
    }
    // Cut into batches of at most batchSize rows, at most batchImages distinct images and, with a
    // budget, about batchTokens tokens (4 characters each; with shared context an input value
    // repeated in the batch counts once; an image counts IMAGE_TOKENS once per batch).
    std::vector<std::vector<size_t>> batches;
    std::unordered_set<std::string> inBatch;
    std::unordered_set<std::string> imagesInBatch;
    uint64_t batchChars = 0;
    const auto maxImages = std::max<uint64_t>(1, config.batchImages);
    for (auto i : order) {
        auto rowImages = imageHashes(*misses[i].inputs);
        std::sort(rowImages.begin(), rowImages.end());
        rowImages.erase(std::unique(rowImages.begin(), rowImages.end()), rowImages.end());
        uint64_t rowChars = 0;
        for (auto& input : *misses[i].inputs) {
            if (!config.sharedContext || !inBatch.contains(input)) {
                rowChars += input.size();
            }
        }
        uint64_t newImages = 0;
        for (auto& hash : rowImages) {
            newImages += !imagesInBatch.contains(hash);
        }
        rowChars += newImages * IMAGE_TOKENS * 4;
        const bool full = !batches.empty() &&
                          (batches.back().size() >= batchSize ||
                              (config.batchTokens > 0 &&
                                  (batchChars + rowChars) / 4 > config.batchTokens) ||
                              imagesInBatch.size() + newImages > maxImages);
        if (batches.empty() || full) {
            batches.emplace_back();
            inBatch.clear();
            imagesInBatch.clear();
            batchChars = 0;
            rowChars = rowImages.size() * IMAGE_TOKENS * 4;
            for (auto& input : *misses[i].inputs) {
                rowChars += input.size();
            }
        }
        batches.back().push_back(i);
        batchChars += rowChars;
        imagesInBatch.insert(rowImages.begin(), rowImages.end());
        if (config.sharedContext) {
            inBatch.insert(misses[i].inputs->begin(), misses[i].inputs->end());
        }
    }
    return batches;
}

std::vector<std::vector<std::unique_ptr<Value>>> LlmRuntime::callBatches(
    const std::vector<std::vector<RowRequest>>& batches) {
    std::vector<std::vector<std::unique_ptr<Value>>> results(batches.size());
    const auto maxInFlight = std::max<uint64_t>(1, config.numThreads);
    size_t firstParallel = 0;
    const auto schema = rowSchema();
    if (batches.size() > 1 && !config.isMock() && useResponseSchema.load() &&
        schema.size() >= LARGE_SCHEMA_CHARS &&
        getSchemaSupport(schemaKey(config, schema)) == SchemaSupport::UNKNOWN) {
        // A large schema the provider has not seen yet: one request first (see SchemaSupport).
        requestSlots.acquire(maxInFlight);
        try {
            results[0] = callBatch(batches[0]);
        } catch (...) {
            requestSlots.release();
            throw;
        }
        requestSlots.release();
        firstParallel = 1;
    }
    std::atomic<size_t> nextBatch{firstParallel};
    std::atomic<bool> failed{false};
    // Workers take the next batch as soon as they are done with one, instead of waves that wait
    // for their slowest request. A request needs one of the endpoint's slots, which other threads
    // and other llm expressions share.
    auto work = [&]() {
        while (!failed.load()) {
            const auto b = nextBatch.fetch_add(1);
            if (b >= batches.size()) {
                return;
            }
            requestSlots.acquire(maxInFlight);
            try {
                results[b] = callBatch(batches[b]);
            } catch (...) {
                requestSlots.release();
                failed.store(true);
                throw;
            }
            requestSlots.release();
        }
    };
    const auto numWorkers = std::min<size_t>(batches.size() - firstParallel, maxInFlight);
    std::vector<std::future<void>> workers;
    for (auto w = 0u; w < numWorkers; ++w) {
        workers.push_back(std::async(std::launch::async, work));
    }
    std::exception_ptr error;
    for (auto& worker : workers) {
        try {
            worker.get();
        } catch (...) {
            if (error == nullptr) {
                error = std::current_exception();
            }
        }
    }
    if (error != nullptr) {
        std::rethrow_exception(error);
    }
    if (graphmineStrict()) {
        for (const auto& batch : results) {
            for (const auto& value : batch) {
                if (value == nullptr || value->isNull()) {
                    throw RuntimeException("graphmine_invalid_response");
                }
            }
        }
    }
    return results;
}

std::vector<std::unique_ptr<Value>> LlmRuntime::callBatch(const std::vector<RowRequest>& batch) {
    auto results = requestBatch(batch);
    if (graphmineStrict()) {
        // Retry only invalid inputs, once, including single-row requests and typed NULLs.
        // requestBatch/complete retain strict JSON, admission and the process-wide budget.
        std::vector<size_t> missing;
        std::vector<RowRequest> retry;
        for (size_t k = 0; k < batch.size(); ++k) {
            if (results[k] == nullptr || results[k]->isNull()) {
                missing.push_back(k);
                retry.push_back(batch[k]);
            }
        }
        if (!retry.empty()) {
            reserveCalls(1);
            auto retried = requestBatch(retry, true);
            for (size_t i = 0; i < missing.size(); ++i) {
                results[missing[i]] = std::move(retried[i]);
            }
        }
        for (const auto& value : results) {
            if (value == nullptr || value->isNull()) {
                throw RuntimeException("graphmine_invalid_response");
            }
        }
        return results;
    }
    if (batch.size() <= 1) {
        return results;
    }
    // Rows the model skipped or garbled in the batched reply are retried together first, with a
    // few rows of the batch that were answered, so that the model still sees other rows: an input
    // can need them, e.g. an airport given only by its code is taken for an IATA code when other
    // codes are around and mostly misjudged alone. The extra rows' new answers are dropped. When
    // every row is missing (e.g. a garbled reply) the batch is simply sent again. Rows still
    // missing are then retried one at a time.
    static constexpr size_t NUM_CONTEXT_ROWS = 3;
    std::vector<size_t> missing, answered;
    for (auto k = 0u; k < batch.size(); ++k) {
        (results[k] == nullptr ? missing : answered).push_back(k);
    }
    if (missing.empty()) {
        return results;
    }
    std::vector<RowRequest> retry;
    for (auto k : missing) {
        retry.push_back(batch[k]);
    }
    for (auto i = 0u; i < std::min(NUM_CONTEXT_ROWS, answered.size()); ++i) {
        retry.push_back(batch[answered[i]]);
    }
    reserveCalls(1);
    auto retried = requestBatch(retry);
    for (auto i = 0u; i < missing.size(); ++i) {
        results[missing[i]] = std::move(retried[i]);
    }
    for (auto k : missing) {
        if (results[k] == nullptr) {
            reserveCalls(1);
            auto single = requestBatch({batch[k]});
            results[k] = std::move(single[0]);
        }
    }
    return results;
}

std::vector<std::unique_ptr<Value>> LlmRuntime::requestBatch(const std::vector<RowRequest>& batch,
    bool retry) {
    const bool isAggregate = kind != LlmTaskKind::ROW;
    // The images of the request, each once, labelled "[image 1]", "[image 2]", ... in order of
    // first use; a row gives its image inputs as those labels.
    RequestImages requestImages;
    std::vector<std::vector<std::string>> shownInputs;
    const bool withImages = !isAggregate && prompt.hasImageInputs();
    if (withImages) {
        std::unordered_map<std::string, std::string> labels;
        for (auto& row : batch) {
            auto& shown = shownInputs.emplace_back(*row.inputs);
            for (auto j = 0u; j < shown.size(); ++j) {
                auto hash = prompt.isImageInput(j) ? imageHashOf(shown[j]) : std::nullopt;
                if (!hash.has_value()) {
                    continue;
                }
                auto [label, isNew] = labels.try_emplace(*hash);
                if (isNew) {
                    label->second = "[image " + std::to_string(labels.size()) + "]";
                    auto image = row.images != nullptr ? row.images->get(*hash) : nullptr;
                    if (image == nullptr) {
                        throw RuntimeException("llm: the image " + *hash + " was not loaded.");
                    }
                    requestImages.emplace_back(label->second, image);
                }
                shown[j] = jsonQuote(label->second);
            }
        }
    }
    // The inputs of a row as the request writes them.
    auto inputsOf = [&](size_t k) -> const std::vector<std::string>& {
        return withImages ? shownInputs[k] : *batch[k].inputs;
    };
    LlmUsageStats::get().requestImages += requestImages.size();
    usage.requestImages += requestImages.size();
    // The rows of the request; with shared context (G4), values several rows share are listed
    // once and the rows name them.
    std::string sharedSection;
    std::string rowsText;
    {
        auto toRowsText = [&](const std::vector<std::string>& fields) {
            std::string text = "Rows:\n[";
            for (auto k = 0u; k < batch.size(); ++k) {
                text += (k > 0 ? ",\n" : "") + std::string(R"({"id":)") + std::to_string(k) +
                        (fields[k].empty() ? "" : ",") + fields[k] + "}";
            }
            return text + "]";
        };
        std::vector<std::string> plainFields(batch.size());
        for (auto k = 0u; k < batch.size(); ++k) {
            plainFields[k] = inputFields(prompt, inputsOf(k));
        }
        rowsText = toRowsText(plainFields);
        std::vector<std::string> fields(batch.size());
        if (config.sharedContext && !isAggregate && batch.size() > 1) {
            std::unordered_map<std::string, uint64_t> counts;
            for (auto k = 0u; k < batch.size(); ++k) {
                for (auto& value : footprint(inputsOf(k))) {
                    counts[value]++;
                }
            }
            std::unordered_map<std::string, std::string> names;
            std::vector<std::pair<std::string, std::string>> listed;
            for (auto k = 0u; k < batch.size(); ++k) {
                auto& inputs = inputsOf(k);
                for (auto j = 0u; j < prompt.inputNames.size(); ++j) {
                    auto doc = yyjson_read(inputs[j].c_str(), inputs[j].size(), 0);
                    auto value = inputs[j];
                    if (doc != nullptr) {
                        value = rewriteShared(yyjson_doc_get_root(doc), counts, names, listed);
                        yyjson_doc_free(doc);
                    }
                    fields[k] += (j > 0 ? "," : "") + jsonQuote(prompt.inputNames[j]) + ":" + value;
                }
            }
            if (!listed.empty()) {
                sharedSection = "Shared values (a string such as \"@1\" in a row stands for the "
                                "shared value with that key):\n{";
                for (auto i = 0u; i < listed.size(); ++i) {
                    sharedSection += (i > 0 ? ",\n" : "") + jsonQuote(listed[i].first) + ":" +
                                     listed[i].second;
                }
                sharedSection += "}\n\n";
                // Only when it makes the request shorter: the listing has a cost of its own.
                auto sharedRowsText = toRowsText(fields);
                if (sharedSection.size() + sharedRowsText.size() < rowsText.size()) {
                    rowsText = std::move(sharedRowsText);
                } else {
                    sharedSection.clear();
                }
            }
        }
        LlmUsageStats::get().requestChars += sharedSection.size() + rowsText.size();
        usage.requestChars += sharedSection.size() + rowsText.size();
    }
    std::string reply;
    if (config.isMock()) {
        LlmUsageStats::get().calls++;
        usage.calls++;
        // "mock:drop" leaves the last row of a request with several rows out of its reply and
        // gives no answer to a request with a single row, to test how missing rows are retried.
        const bool drop = config.model == "mock:drop";
        reply = R"({"results":[)";
        auto numReplied = 0u;
        for (auto k = 0u; k < batch.size(); ++k) {
            if (drop && (batch.size() == 1 || k + 1 == batch.size())) {
                continue;
            }
            std::string text;
            size_t numValues = 0;
            for (auto& input : *batch[k].inputs) {
                size_t count = 0;
                auto inputText = mockText(input, count);
                text += (text.empty() ? "" : " ") + inputText;
                numValues += count;
            }
            reply += (numReplied++ > 0 ? "," : "") + std::string(R"({"id":)") + std::to_string(k);
            for (auto& field : prompt.outputs) {
                // "mock:echo" answers STRING outputs with the serialized inputs themselves, so
                // tests can check what the model would be sent (for a group, its input fields
                // as they appear in the request).
                bool echo = config.model == "mock:echo" &&
                            field.type.getLogicalTypeID() == LogicalTypeID::STRING;
                auto echoed = isAggregate ? "{" + inputFields(prompt, *batch[k].inputs) + "}" :
                                            joinKey(*batch[k].inputs);
                // A graph aggregate answers a STRING output with the size of its graph.
                bool graphSize = isGraphAggregate(kind) && !echo &&
                                 field.type.getLogicalTypeID() == LogicalTypeID::STRING;
                reply += "," + jsonQuote(field.name) + ":" +
                         (echo      ? jsonQuote(echoed) :
                          graphSize ? jsonQuote(mockGraphSize((*batch[k].inputs)[0])) :
                                      mockFieldJson(field, text, numValues, isAggregate));
            }
            reply += "}";
        }
        reply += "]}";
    } else {
        std::string message = "Instruction: " + prompt.instruction + "\n\n";
        if (kind == LlmTaskKind::SUBGRAPH_AGGREGATE) {
            message +=
                "Every row is one group. Its input field `graph` is the subgraph of that group. "
                "`nodes` lists its nodes, each with a reference `ref` that is local to the row, "
                "its `label` and its properties. `edges` lists the relationships among those "
                "nodes by relationship type, each as [from, to], two node references, followed by "
                "the relationship's properties if it has any.\n";
        } else if (kind == LlmTaskKind::PATH_AGGREGATE) {
            message +=
                "Every row is one group. Its input field `paths` is all paths of that group merged "
                "into one graph, so that a node or relationship several paths share is listed "
                "once. `nodes` lists the nodes in the order in which the paths visit them from "
                "their start, each with a reference `ref` that is local to the row, its `label` "
                "and its properties. `edges` lists the relationships by relationship type, each as "
                "[from, to], two node references, followed by the relationship's properties if it "
                "has any.\n";
        } else if (isAggregate) {
            message +=
                "Every row is one group. Its input field `values` is the list of all values in "
                "that group.\n";
        } else if (prompt.inputs.empty()) {
            message += "Rows carry no input fields; answer the instruction once per row.\n";
        } else {
            message += "Every row provides the input field(s): ";
            for (auto i = 0u; i < prompt.inputNames.size(); ++i) {
                message += (i > 0 ? ", `" : "`") + prompt.inputNames[i] + "`";
            }
            message += ".\n";
            if (!requestImages.empty()) {
                std::string imageFields;
                for (auto j = 0u; j < prompt.inputNames.size(); ++j) {
                    if (prompt.isImageInput(j)) {
                        imageFields += (imageFields.empty() ? "`" : ", `") +
                                       prompt.inputNames[j] + "`";
                    }
                }
                message += "The input field(s) " + imageFields +
                           " are images: a row gives each as a label such as \"[image 1]\", and "
                           "the images follow the rows, each right after its label. Rows with "
                           "the same label have the same image.\n";
            }
        }
        message += "For every row, produce the output field(s): " + describeFields(prompt.outputs) +
                   ".\n\n" + sharedSection + rowsText;
        const std::string replyFormat =
            "Reply with {\"results\":[{\"id\":<row id>, ...output fields}]} containing "
            "exactly one result per row and keeping each row's id.";
        if (requestImages.empty()) {
            message += "\n\n" + replyFormat;
        }
        reply = complete(ROW_SYSTEM_MESSAGE, message, rowSchema(), requestImages,
            requestImages.empty() ? "" : "\n" + replyFormat, retry ? batch.size() : 0);
    }

    std::vector<std::unique_ptr<Value>> results(batch.size());
    auto doc = parseModelReply(reply);
    if (doc == nullptr) {
        return results;
    }
    auto root = yyjson_doc_get_root(doc);
    auto array = yyjson_is_arr(root) ? root : yyjson_obj_get(root, "results");
    if (yyjson_is_arr(array)) {
        size_t idx = 0, max = 0;
        yyjson_val* item = nullptr;
        yyjson_arr_foreach(array, idx, max, item) {
            if (!yyjson_is_obj(item)) {
                continue;
            }
            auto rowIdx = idx;
            if (auto id = yyjson_obj_get(item, "id");
                yyjson_is_num(id) && yyjson_get_num(id) >= 0) {
                rowIdx = static_cast<size_t>(yyjson_get_num(id));
            }
            if (rowIdx >= batch.size() || results[rowIdx] != nullptr) {
                continue;
            }
            results[rowIdx] = outputsFromJson(item);
        }
    }
    yyjson_doc_free(doc);
    // Commit each validated batch before another request can fail or be killed.
    if (graphmineStrict()) {
        std::vector<std::pair<std::string, std::string>> completed;
        for (size_t i = 0; i < results.size(); ++i) {
            if (results[i] != nullptr && !results[i]->isNull()) {
                LlmUsageStats::get().completedRows++;
                usage.completedRows++;
                if (answerStore != nullptr) {
                    completed.emplace_back(LlmAnswerStore::makeKey(answerKeyPrefix, batch[i].key),
                        outputsToJson(*results[i]));
                }
            }
        }
        if (answerStore != nullptr) { answerStore->put(answerQuestionID, answerQuestion, completed); }
    }
    return results;
}

std::string LlmRuntime::rowSchema() const {
    return arraySchema("results", objectSchema(prompt.outputs, true /* withId */));
}

std::unique_ptr<Value> LlmRuntime::outputsFromJson(yyjson_val* object) const {
    if (prompt.outputs.size() == 1) {
        auto field = yyjson_obj_get(object, prompt.outputs[0].name.c_str());
        return field != nullptr ? jsonToValue(field, prompt.outputs[0].type) : nullptr;
    }
    std::vector<std::unique_ptr<Value>> children;
    bool hasAnyField = false;
    for (auto& output : prompt.outputs) {
        auto field = yyjson_obj_get(object, output.name.c_str());
        hasAnyField |= field != nullptr;
        children.push_back(jsonToValue(field, output.type));
        if (graphmineStrict() && (children.back() == nullptr || children.back()->isNull())) {
            return nullptr;
        }
    }
    if (!hasAnyField) {
        return nullptr;
    }
    return std::make_unique<Value>(prompt.getResultType(), std::move(children));
}

std::string LlmRuntime::outputsToJson(const Value& value) const {
    if (prompt.outputs.size() == 1) {
        return "{" + jsonQuote(prompt.outputs[0].name) + ":" + valueToJson(value) + "}";
    }
    // A struct of the outputs, which valueToJson writes as an object of its fields.
    return valueToJson(value);
}

std::vector<std::vector<std::unique_ptr<Value>>> LlmRuntime::generate() {
    reserveCalls(1);
    std::string reply;
    if (config.isMock()) {
        LlmUsageStats::get().calls++;
        usage.calls++;
        reply = R"({"rows":[)";
        for (auto i = 1u; i <= 3; ++i) {
            reply += (i > 1 ? ",{" : "{");
            for (auto f = 0u; f < prompt.outputs.size(); ++f) {
                auto& field = prompt.outputs[f];
                std::string value;
                switch (field.type.getLogicalTypeID()) {
                case LogicalTypeID::BOOL:
                    value = i % 2 == 1 ? "true" : "false";
                    break;
                case LogicalTypeID::INT64:
                    value = std::to_string(i);
                    break;
                case LogicalTypeID::DOUBLE:
                    value = std::to_string(i) + ".5";
                    break;
                case LogicalTypeID::LIST:
                    value = "[]";
                    break;
                default:
                    value = jsonQuote(field.name + "_" + std::to_string(i));
                }
                reply += (f > 0 ? "," : "") + jsonQuote(field.name) + ":" + value;
            }
            reply += "}";
        }
        reply += "]}";
    } else {
        auto message = "Instruction: " + prompt.instruction +
                       "\n\nReturn every row that answers the instruction. Each row has the "
                       "field(s): " +
                       describeFields(prompt.outputs) +
                       ".\nReply with {\"rows\":[{...fields}]} and nothing else.";
        reply = complete(GENERATE_SYSTEM_MESSAGE, message,
            arraySchema("rows", objectSchema(prompt.outputs, false /* withId */)));
    }
    std::vector<std::vector<std::unique_ptr<Value>>> rows;
    auto doc = parseModelReply(reply);
    if (doc == nullptr) {
        throw RuntimeException(
            "llm_generate: the model reply is not valid JSON: " + snippet(reply));
    }
    auto root = yyjson_doc_get_root(doc);
    auto array = yyjson_is_arr(root) ? root : yyjson_obj_get(root, "rows");
    if (yyjson_is_arr(array)) {
        size_t idx = 0, max = 0;
        yyjson_val* item = nullptr;
        yyjson_arr_foreach(array, idx, max, item) {
            if (!yyjson_is_obj(item)) {
                continue;
            }
            std::vector<std::unique_ptr<Value>> row;
            for (auto& output : prompt.outputs) {
                row.push_back(jsonToValue(yyjson_obj_get(item, output.name.c_str()), output.type));
            }
            rows.push_back(std::move(row));
        }
    }
    yyjson_doc_free(doc);
    return rows;
}

std::string LlmRuntime::complete(const std::string& systemMessage, const std::string& userMessage,
    const std::string& responseSchema, const RequestImages& images, const std::string& afterImages,
    uint64_t retryRows) {
    // A plain message, or text, then each image after its label, then the text after the images.
    std::string userContent;
    if (images.empty()) {
        userContent = jsonQuote(userMessage + afterImages);
    } else {
        userContent = R"([{"type":"text","text":)" + jsonQuote(userMessage) + "}";
        for (auto& [label, image] : images) {
            userContent += R"(,{"type":"text","text":)" + jsonQuote(label) +
                           R"(},{"type":"image_url","image_url":{"url":"data:)" +
                           image->mimeType + ";base64," + image->base64 + "\"}}";
        }
        if (!afterImages.empty()) {
            userContent += R"(,{"type":"text","text":)" + jsonQuote(afterImages) + "}";
        }
        userContent += "]";
    }
    auto endpoint = parseEndpoint(config.baseURL);
    const bool isHttps = config.baseURL.starts_with("https://");
#ifndef CPPHTTPLIB_OPENSSL_SUPPORT
    if (isHttps) {
        throw RuntimeException("llm: this build of Ladybug has no HTTPS support.");
    }
#endif
    httplib::Client client(endpoint.schemeHostPort);
#ifdef CPPHTTPLIB_OPENSSL_SUPPORT
    if (isHttps) {
        if (auto caCertPath = extension::ExtensionUtils::getCaCertPath()) {
            client.set_ca_cert_path(caCertPath->caCertFilePath, caCertPath->caCertDirPath);
        }
    }
#endif
#ifdef SO_NOSIGPIPE
    // Writing to a connection the server has closed raises SIGPIPE on macOS, which would kill the
    // whole process; with this option the write fails instead and the request is retried below.
    client.set_socket_options([](socket_t sock) {
        httplib::default_socket_options(sock);
        int on = 1;
        setsockopt(sock, SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof(on));
    });
#endif
    client.set_connection_timeout(30, 0);
    client.set_read_timeout(static_cast<time_t>(config.timeoutMS / 1000),
        static_cast<time_t>((config.timeoutMS % 1000) * 1000));
    client.set_write_timeout(60, 0);
    httplib::Headers headers = {{"Authorization", "Bearer " + config.apiKey},
        {"HTTP-Referer", "https://github.com/LadybugDB/ladybug"},
        {"X-Title", "Ladybug semantic operators"}};
    const auto path = endpoint.path + "/chat/completions";
    auto& stats = LlmUsageStats::get();
    uint32_t attempt = 0;
    std::string lastError;
    const auto supportKey = schemaKey(config, responseSchema);
    if (graphmineStrict() && responseSchema.empty()) {
        throw RuntimeException("graphmine_schema_required");
    }
    while (true) {
        const bool withSchema = graphmineStrict() || (useResponseSchema.load() && !responseSchema.empty() &&
                                getSchemaSupport(supportKey) != SchemaSupport::REJECTED);
        std::string body =
            "{\"model\":" + jsonQuote(config.model) +
            ",\"temperature\":" + std::to_string(config.temperature) +
            ",\"messages\":[{\"role\":\"system\",\"content\":" + jsonQuote(systemMessage) +
            "},{\"role\":\"user\",\"content\":" + userContent + "}]";
        if (withSchema) {
            body +=
                R"(,"response_format":{"type":"json_schema","json_schema":{"name":"llm_result","strict":true,"schema":)" +
                responseSchema + "}}";
        }
        if (graphmineStrict()) {
            body += R"(,"chat_template_kwargs":{"enable_thinking":false},"max_tokens":4096)";
            const auto priority = std::getenv("GRAPHMINE_TENTO_PRIORITY");
            if (priority != nullptr) {
                if (std::string(priority) != "5") {
                    throw RuntimeException("graphmine_invalid_priority");
                }
                body += R"(,"priority":5)";
            }
        }
        body += "}";
        graphmineReserveRequest();
        GraphmineAdmission admission;
        admission.begin(config.baseURL, body);
        stats.httpRequests++;
        usage.httpRequests++;
        if (retryRows > 0) {
            stats.retryRequests++;
            usage.retryRequests++;
            stats.retryRows += retryRows;
            usage.retryRows += retryRows;
        }
        stats.calls++;
        usage.calls++;
        auto res = client.Post(path, headers, body, "application/json");
        admission.finish(res ? res->status : 0, res ? res->body : "");
        if (res && res->status == 200) {
            if (withSchema) {
                setSchemaSupport(supportKey, SchemaSupport::ACCEPTED);
            }
            return extractContent(res->body, usage);
        }
        if (res) {
            const auto status = res->status;
            if (status == 400 && withSchema && graphmineStrict()) {
                throw RuntimeException("graphmine_schema_rejected");
            }
            if (status == 400 && withSchema) {
                // The model may not support structured outputs, or not a schema this large; the
                // prompt itself asks for JSON.
                setSchemaSupport(supportKey, SchemaSupport::REJECTED);
                useResponseSchema = false;
                continue;
            }
            if (status != 429 && status < 500) {
                throw RuntimeException(std::format("llm: request to {} failed with HTTP {}: {}",
                    config.baseURL, status, snippet(res->body)));
            }
            lastError = std::format("HTTP {}: {}", status, snippet(res->body));
        } else {
            lastError = httplib::to_string(res.error());
        }
        // A transient failure (a rate limit, HTTP 429; a server error, 5xx; or a dropped
        // connection, as a shared server often does under load) can last a minute or more (a
        // requests-per-minute window, a cap on requests in flight shared with other clients, a
        // restarting server): try up to 8 times in all, waiting 1 s doubling up to 32 s, with
        // jitter so that requests refused together do not come back together. The proxy through
        // which the baselines of the evaluation reach the models retries the same way.
        const auto maxAttempts = std::max<uint32_t>(config.maxRetries + 1, 8u);
        if (++attempt >= maxAttempts) {
            throw RuntimeException(std::format("llm: request to {} failed after {} attempts: {}",
                config.baseURL, attempt, lastError));
        }
        auto waitMs = 1000u << std::min<uint32_t>(attempt - 1, 5u);
        waitMs += static_cast<uint32_t>(
            std::hash<std::thread::id>{}(std::this_thread::get_id()) % 1000u);
        std::this_thread::sleep_for(std::chrono::milliseconds(waitMs));
    }
}

} // namespace llm
} // namespace function
} // namespace lbug
