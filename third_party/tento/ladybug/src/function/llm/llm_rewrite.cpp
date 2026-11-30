#include "function/llm/llm_rewrite.h"

#include <algorithm>

#include <mutex>
#include <unordered_map>

#include "common/string_utils.h"
#include "llm_json.h"

using namespace lbug::common;

namespace lbug {
namespace function {
namespace llm {

namespace {

constexpr const char* REWRITE_SYSTEM_MESSAGE =
    "You help a database query optimizer rewrite predicates that a language model evaluates. A "
    "rewrite is allowed only if it gives the same answer as the original predicate for every "
    "possible input; when in doubt, answer that the predicate cannot be decomposed. Reply with "
    "JSON only.";

// The reason comes first, so that the model explains before it decides.
constexpr const char* PATH_SCHEMA =
    R"({"type":"object","properties":{"reason":{"type":"string"},)"
    R"("decomposable":{"type":"boolean"},)"
    R"("start":{"type":["string","null"]},"end":{"type":["string","null"]},)"
    R"("intermediate":{"type":["string","null"]},)"
    R"("intermediate_quantifier":{"type":["string","null"]},"edges":{"type":["string","null"]}},)"
    R"("required":["reason","decomposable","start","end","intermediate",)"
    R"("intermediate_quantifier","edges"],"additionalProperties":false})";

constexpr const char* JOIN_SCHEMA =
    R"({"type":"object","properties":{"reason":{"type":"string"},)"
    R"("comparison":{"type":"string","enum":["equal","not equal","less than","greater than",)"
    R"("other"]},"decomposable":{"type":"boolean"},)"
    R"("left":{"type":["string","null"]},"right":{"type":["string","null"]},)"
    R"("values":{"type":["array","null"],"items":{"type":"string"}},)"
    R"("other":{"type":"boolean"}},)"
    R"("required":["reason","comparison","decomposable","left","right","values","other"],)"
    R"("additionalProperties":false})";

// At most this many allowed values are copied into the extraction prompts.
constexpr size_t MAX_VALUES = 50;

constexpr const char* KNN_SCHEMA =
    R"({"type":"object","properties":{"reason":{"type":"string"},)"
    R"("knn_suitable":{"type":"boolean"}},"required":["reason","knn_suitable"],)"
    R"("additionalProperties":false})";

// Unlike the rewrites, kNN candidates are an approximation the query asked for (semantic_join_knn);
// the question is whether it fits this predicate, not whether it is exact.
constexpr const char* KNN_SYSTEM_MESSAGE =
    "You help a database query optimizer choose how to evaluate a condition that a language model "
    "checks for pairs of rows. Reply with JSON only.";

struct RewriteCache {
    std::mutex mtx;
    std::unordered_map<std::string, std::optional<PathDecomposition>> paths;
    std::unordered_map<std::string, std::optional<JoinDecomposition>> joins;
    std::unordered_map<std::string, bool> knn;
};

RewriteCache& getCache() {
    static RewriteCache cache;
    return cache;
}

// A model-written condition becomes the instruction of an llm() prompt, where braces would start
// placeholders or output declarations.
std::string cleanText(std::string text) {
    for (auto& c : text) {
        if (c == '{') {
            c = '(';
        } else if (c == '}') {
            c = ')';
        }
    }
    auto begin = text.find_first_not_of(" \t\r\n");
    if (begin == std::string::npos) {
        return "";
    }
    auto end = text.find_last_not_of(" \t\r\n");
    return text.substr(begin, end - begin + 1);
}

std::string getString(yyjson_val* obj, const char* key) {
    auto val = yyjson_obj_get(obj, key);
    return yyjson_is_str(val) ? cleanText(yyjson_get_str(val)) : "";
}

constexpr const char* ESTIMATE_SYSTEM_MESSAGE =
    "You help a database query optimizer estimate how many rows a condition keeps. The condition "
    "is a question a language model answers about each row. Reply with JSON only.";

constexpr const char* FRACTION_SCHEMA =
    R"({"type":"object","properties":{"reason":{"type":"string"},"fraction":{"type":"number"}},)"
    R"("required":["reason","fraction"],"additionalProperties":false})";

// Asks one planner question; nullopt if the request fails.
std::optional<std::string> ask(const LlmModelConfig& config, const std::string& userMessage,
    const std::string& schema, bool& failed,
    const char* systemMessage = REWRITE_SYSTEM_MESSAGE) {
    auto modelConfig = config;
    modelConfig.loadApiKey();
    // A planner question is one short request. If the provider does not answer it in time, try
    // once more, then plan without the answer: with the timeout and the retries of the queries'
    // own requests, one request that is never answered held planning up for minutes.
    modelConfig.timeoutMS = std::min(modelConfig.timeoutMS, modelConfig.planTimeoutMS);
    modelConfig.maxRetries = 1;
    LlmRuntime runtime(std::move(modelConfig), LlmPromptTemplate::parse("rewrite {answer STRING}"),
        LlmTaskKind::ROW);
    try {
        return runtime.ask(systemMessage, userMessage, schema);
    } catch (std::exception&) {
        failed = true;
        return std::nullopt;
    }
}

bool contains(const std::string& text, const std::string& word) {
    return StringUtils::getLower(text).find(word) != std::string::npos;
}

// "mock:decompose": fixed answers for regression tests, decided by words in the instruction.
std::optional<PathDecomposition> mockPathDecomposition(const std::string& instruction) {
    PathDecomposition result;
    if (contains(instruction, "every node")) {
        result.start = result.end = result.intermediate = "Is this node ok?";
    } else if (contains(instruction, "every stop after the start")) {
        result.end = result.intermediate = "Is this node ok?";
    } else if (contains(instruction, "some node")) {
        result.intermediate = "Is this node ok?";
        result.intermediateAny = true;
    }
    if (contains(instruction, "every edge")) {
        result.edges = "Is this relationship ok?";
    }
    if (result.start.empty() && result.end.empty() && result.intermediate.empty() &&
        result.edges.empty()) {
        return std::nullopt;
    }
    return result;
}

std::optional<JoinDecomposition> mockJoinDecomposition(const std::string& instruction) {
    // "opposite": a pair kept when the two values differ (2026-11-16), with the closed list of
    // values that a difference needs; a row whose key is in neither (the mock answers with the
    // first word of its text) is in no pair.
    if (contains(instruction, " opposite ")) {
        return JoinDecomposition{"Extract the key of this row.", "Extract the key.",
            {"red", "blue"}, true /* notEqual */, true /* other */};
    }
    if (!contains(instruction, " same ")) {
        return std::nullopt;
    }
    // Two wordings, as a model writes them: a self-join must still ask each input once.
    return JoinDecomposition{"Extract the key of this row.", "Extract the key.", {}};
}

std::optional<PathDecomposition> askPathDecomposition(const LlmModelConfig& config,
    const std::string& instruction, const std::string& pathDescription, bool& failed) {
    if (config.isMock()) {
        return config.model == "mock:decompose" ? mockPathDecomposition(instruction) :
                                                  std::nullopt;
    }
    std::string message =
        "A graph query keeps a path only if a language model answers yes to this question about "
        "the whole path:\n\n\"" +
        instruction + "\"\n\nThe path input " + pathDescription +
        "\n\nCan this question be answered exactly by checking conditions on single parts of the "
        "path, combined with AND?\n"
        "- start: a condition on the start node only\n"
        "- end: a condition on the end node only\n"
        "- intermediate: a condition that every intermediate node must satisfy "
        "(intermediate_quantifier \"all\"), or that at least one intermediate node must satisfy "
        "(\"any\")\n"
        "- edges: a condition that every relationship must satisfy\n"
        "The intermediate nodes are the nodes strictly between the start node and the end node; "
        "they include neither of them. A condition that must also hold for the start or the end "
        "node has to be given as start or end as well.\n"
        "Use null for a part the question puts no condition on. Write each condition as a "
        "self-contained yes/no question about one node (or one relationship); it will be asked "
        "together with that node's JSON, by the same language model, which may use its own "
        "knowledge. Answer decomposable=false if the question depends on the "
        "path as a whole, for example on its length, on the order of the stops, or on comparing "
        "stops with each other.\n\n"
        "Reply with {\"reason\": a short explanation, \"decomposable\": true or false, "
        "\"start\": ..., \"end\": ..., \"intermediate\": ..., \"intermediate_quantifier\": "
        "\"all\", \"any\" or null, \"edges\": ...}.";
    auto reply = ask(config, message, PATH_SCHEMA, failed);
    if (!reply) {
        return std::nullopt;
    }
    auto doc = parseModelReply(*reply);
    if (doc == nullptr) {
        return std::nullopt;
    }
    auto root = yyjson_doc_get_root(doc);
    std::optional<PathDecomposition> result;
    if (yyjson_is_true(yyjson_obj_get(root, "decomposable"))) {
        PathDecomposition decomposition;
        decomposition.start = getString(root, "start");
        decomposition.end = getString(root, "end");
        decomposition.intermediate = getString(root, "intermediate");
        decomposition.intermediateAny =
            StringUtils::getLower(getString(root, "intermediate_quantifier")) == "any";
        decomposition.edges = getString(root, "edges");
        if (!decomposition.start.empty() || !decomposition.end.empty() ||
            !decomposition.intermediate.empty() || !decomposition.edges.empty()) {
            result = std::move(decomposition);
        }
    }
    yyjson_doc_free(doc);
    return result;
}

// For a predicate on images (2026-11-15): asked to decide "exactly", Haiku 5.5 refused to split
// "do both images show the same kind of object in the same colour" because borderline pictures
// may be labelled differently, although the pairwise question has the same borderline cases. With
// this paragraph it split that question (into "<kind>|<colour>") and still refused "do they look
// alike" and "does the image fit this description".
constexpr const char* IMAGE_DECOMPOSITION_NOTE =
    "\n\nSome inputs are images. A question about images is itself a visual judgement of each "
    "picture, and pictures at the boundary of a category or a colour can be judged either way, by "
    "this question as by any other; that alone does not make a decomposition inexact. For images, "
    "answer decomposable=true when the question asks whether the two pictures share attributes "
    "that can be read off each picture on its own (such as the kind of object and its colour), "
    "and false when it compares the pictures in another way (such as whether they look alike, or "
    "which is larger). Each side's instruction then names the attributes to read off its own "
    "picture, and \"values\" lists the labels to choose from when that is possible, so that both "
    "sides use the same labels.";

std::optional<JoinDecomposition> askJoinDecomposition(const LlmModelConfig& config,
    const std::string& instruction, const std::string& leftInputs, const std::string& rightInputs,
    bool imageInputs, bool& failed) {
    if (config.isMock()) {
        return config.model == "mock:decompose" ? mockJoinDecomposition(instruction) :
                                                  std::nullopt;
    }
    std::string message =
        "A database query keeps a pair of rows only if a language model answers yes to this "
        "question about them:\n\n\"" +
        instruction + "\"\n\nThe inputs from the first row are: " + leftInputs +
        ".\nThe inputs from the second row are: " + rightInputs +
        ".\n\nAsking this question for every pair is expensive. Can its answer be decided exactly "
        "by computing one value from the first row's inputs alone and one value from the second "
        "row's inputs alone, and checking whether the two values are equal? Each value will be "
        "computed by the same language model, which may use its own knowledge (for example \"In "
        "which country is the airport with this IATA code?\" for one side and \"What is the "
        "standard English name of this country?\" for the other). If so, write for each side a "
        "self-contained instruction that computes the value from the side's inputs (given to it "
        "as JSON); both instructions must produce values in the same form, so that equal values "
        "mean the same thing. If the value can take only a limited number of forms (at most 50), "
        "list them in \"values\" so that both sides use exactly the same spelling; otherwise use "
        "null. In \"comparison\", say how the answer depends on the two values: \"equal\" if "
        "it is yes exactly when they are equal, \"not equal\" if it is yes exactly when they "
        "differ; otherwise \"less than\", \"greater than\" or \"other\". Answer "
        "decomposable=false unless the comparison is \"equal\" or \"not equal\", e.g. for \"is "
        "the first older than the second\" (less than) or \"are they similar\" (other). "
        "\"not equal\" needs \"values\": a closed list in which any two different values make "
        "the answer yes (e.g. [\"positive\", \"negative\"] for \"one is positive and the other "
        "is negative\"). Set \"other\" to true if a row can fit none of the listed values and "
        "such a row makes the answer no for every pair it is in (e.g. a mixed or neutral review, "
        "for \"one is positive and the other is negative\" as for \"both are positive or both "
        "are negative\"): such a row then gets no value, and no pair with it is kept. The "
        "question itself judges a row by the value it leans to (a review that is positive on the "
        "whole counts as positive), so write each instruction to give a row the value that fits "
        "it best, and no value only if none of the values fits it at all. Otherwise set "
        "\"other\" to false; if a value outside the list could still make the answer yes, list "
        "it too, or answer decomposable=false." +
        std::string(imageInputs ? IMAGE_DECOMPOSITION_NOTE : "") +
        "\n\nReply with {\"reason\": a short explanation, \"comparison\": ..., \"decomposable\": "
        "true or false, \"left\": ..., \"right\": ..., \"values\": [...] or null, \"other\": "
        "true or false}.";
    auto reply = ask(config, message, JOIN_SCHEMA, failed);
    if (!reply) {
        return std::nullopt;
    }
    auto doc = parseModelReply(*reply);
    if (doc == nullptr) {
        return std::nullopt;
    }
    auto root = yyjson_doc_get_root(doc);
    std::optional<JoinDecomposition> result;
    // Equality, or (2026-11-16) a difference over a closed list of values; other comparisons
    // are not decomposed, whatever "decomposable" says.
    auto comparison = yyjson_obj_get(root, "comparison");
    const auto comparisonText =
        yyjson_is_str(comparison) ? std::string(yyjson_get_str(comparison)) : std::string();
    if (yyjson_is_true(yyjson_obj_get(root, "decomposable")) &&
        (comparisonText == "equal" || comparisonText == "not equal")) {
        JoinDecomposition decomposition;
        decomposition.notEqual = comparisonText == "not equal";
        decomposition.left = getString(root, "left");
        decomposition.right = getString(root, "right");
        auto values = yyjson_obj_get(root, "values");
        if (yyjson_is_arr(values) && yyjson_arr_size(values) <= MAX_VALUES) {
            size_t idx = 0, max = 0;
            yyjson_val* value = nullptr;
            yyjson_arr_foreach(values, idx, max, value) {
                if (yyjson_is_str(value)) {
                    decomposition.values.push_back(cleanText(yyjson_get_str(value)));
                }
            }
        }
        // A difference of free-form values says nothing: two spellings of one value differ.
        const auto closedValues = decomposition.values.size() >= 2;
        // "Fits none of the values" needs values; without them the answer is inconsistent.
        decomposition.other = yyjson_is_true(yyjson_obj_get(root, "other"));
        if (!decomposition.left.empty() && !decomposition.right.empty() &&
            (!decomposition.notEqual || closedValues) &&
            (!decomposition.other || !decomposition.values.empty())) {
            result = std::move(decomposition);
        }
    }
    yyjson_doc_free(doc);
    return result;
}

// "mock:decompose" says kNN suits questions with these words; the other mock models keep the
// behaviour from before the check (candidates whenever the structure allows).
bool mockKnnSuitable(const LlmModelConfig& config, const std::string& instruction) {
    if (config.model != "mock:decompose") {
        return true;
    }
    return contains(instruction, "look alike") || contains(instruction, "fit");
}

bool askKnnSuitable(const LlmModelConfig& config, const std::string& instruction,
    const std::string& leftInputs, const std::string& rightInputs, bool imageInputs,
    bool& failed) {
    if (config.isMock()) {
        return mockKnnSuitable(config, instruction);
    }
    std::string message =
        "A database query keeps a pair of rows only if a language model answers yes to this "
        "question about them:\n\n\"" +
        instruction + "\"\n\nThe inputs from the first row are: " + leftInputs +
        ".\nThe inputs from the second row are: " + rightInputs +
        ".\n\nEach row also has an embedding: a vector that an embedding model computed from the "
        "row's content" +
        std::string(imageInputs ? " (for an image, from what the picture shows as a whole)" : "") +
        ", so that rows with similar content get nearby vectors. Asking the question for every "
        "pair is expensive. Instead, the optimizer can take for each row of one side only the few "
        "rows of the other side whose embeddings are nearest to it, and ask the question only "
        "about those pairs; a pair that is not among the nearest is never asked and counts as "
        "no.\n\nWould the nearest rows contain most of the pairs for which the answer is yes? "
        "Answer knn_suitable=true when the question judges how well the two contents match as a "
        "whole: whether one describes, depicts or fits the other, whether they look or sound "
        "alike, whether they are about the same topic, or whether they show or name the same "
        "individual thing. Answer knn_suitable=false when the answer depends on a specific "
        "attribute that has to be read off each row and compared, for example the same author, "
        "the same year or the same number of items: rows that agree on such an attribute are "
        "often not similar overall, and rows that are similar overall often differ in it. Answer "
        "false as well for an order or a difference (older, larger, cheaper), and when in "
        "doubt.\n\nReply with {\"reason\": a short explanation, \"knn_suitable\": true or "
        "false}.";
    auto reply = ask(config, message, KNN_SCHEMA, failed, KNN_SYSTEM_MESSAGE);
    if (!reply) {
        return false;
    }
    auto doc = parseModelReply(*reply);
    if (doc == nullptr) {
        return false;
    }
    auto result = yyjson_is_true(yyjson_obj_get(yyjson_doc_get_root(doc), "knn_suitable"));
    yyjson_doc_free(doc);
    return result;
}

std::string cacheKey(const LlmModelConfig& config, const std::string& instruction,
    const std::string& a, const std::string& b) {
    return config.toJson() + "\n" + instruction + "\n" + a + "\n" + b;
}

} // namespace

bool knnCandidatesSuitable(const LlmModelConfig& config, const std::string& instruction,
    const std::string& leftInputs, const std::string& rightInputs, bool imageInputs) {
    auto& cache = getCache();
    auto key = cacheKey(config, instruction, leftInputs, rightInputs);
    {
        std::unique_lock lck{cache.mtx};
        auto it = cache.knn.find(key);
        if (it != cache.knn.end()) {
            return it->second;
        }
    }
    auto failed = false;
    auto result =
        askKnnSuitable(config, instruction, leftInputs, rightInputs, imageInputs, failed);
    // A failed request means "not suitable" now and is asked again next time.
    if (!failed) {
        std::unique_lock lck{cache.mtx};
        cache.knn.emplace(key, result);
    }
    return result;
}

std::optional<PathDecomposition> decomposePathPredicate(const LlmModelConfig& config,
    const std::string& instruction, const std::string& pathDescription) {
    auto& cache = getCache();
    auto key = cacheKey(config, instruction, pathDescription, "");
    {
        std::unique_lock lck{cache.mtx};
        auto it = cache.paths.find(key);
        if (it != cache.paths.end()) {
            return it->second;
        }
    }
    auto failed = false;
    auto result = askPathDecomposition(config, instruction, pathDescription, failed);
    // A failed request is asked again next time.
    if (!failed) {
        std::unique_lock lck{cache.mtx};
        cache.paths.emplace(key, result);
    }
    return result;
}

std::optional<JoinDecomposition> decomposeJoinPredicate(const LlmModelConfig& config,
    const std::string& instruction, const std::string& leftInputs, const std::string& rightInputs,
    bool imageInputs) {
    auto& cache = getCache();
    auto key = cacheKey(config, instruction, leftInputs, rightInputs);
    {
        std::unique_lock lck{cache.mtx};
        auto it = cache.joins.find(key);
        if (it != cache.joins.end()) {
            return it->second;
        }
    }
    auto failed = false;
    auto result =
        askJoinDecomposition(config, instruction, leftInputs, rightInputs, imageInputs, failed);
    if (!failed) {
        std::unique_lock lck{cache.mtx};
        cache.joins.emplace(key, result);
    }
    return result;
}

std::optional<double> estimateSelectivity(const LlmModelConfig& config,
    const std::string& instruction, const std::string& rowDescription, uint64_t numRows) {
    if (config.isMock()) {
        return std::nullopt;
    }
    auto message =
        "A database query keeps a row only if a language model answers yes to this question "
        "about it:\n\n\"" +
        instruction + "\"\n\nThe rows are " + rowDescription + ". There are " +
        std::to_string(numRows) +
        " of them. From what you know about such rows, estimate how many of them are kept, and "
        "give it as a fraction of all rows (a number between 0 and 1; e.g. 0.001 if about one "
        "row in a thousand is kept). Think about the actual number of rows that can satisfy the "
        "question.\n\n"
        "Reply with {\"reason\": a short explanation, \"fraction\": the estimate}.";
    auto failed = false;
    auto reply = ask(config, message, FRACTION_SCHEMA, failed, ESTIMATE_SYSTEM_MESSAGE);
    if (!reply) {
        return std::nullopt;
    }
    auto doc = parseModelReply(*reply);
    if (doc == nullptr) {
        return std::nullopt;
    }
    std::optional<double> result;
    auto fraction = yyjson_obj_get(yyjson_doc_get_root(doc), "fraction");
    if (yyjson_is_num(fraction) && yyjson_get_num(fraction) >= 0 &&
        yyjson_get_num(fraction) <= 1) {
        result = yyjson_get_num(fraction);
    }
    yyjson_doc_free(doc);
    return result;
}

} // namespace llm
} // namespace function
} // namespace lbug
