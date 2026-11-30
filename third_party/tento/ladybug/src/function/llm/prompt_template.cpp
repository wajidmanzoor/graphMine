#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <map>
#include <optional>
#include <unordered_set>

#include "common/exception/binder.h"
#include "common/string_utils.h"
#include "common/types/value/nested.h"
#include "common/types/value/node.h"
#include "common/types/value/recursive_rel.h"
#include "common/types/value/rel.h"
#include "function/llm/llm_runtime.h"
#include "llm_json.h"

using namespace lbug::common;

namespace lbug {
namespace function {
namespace llm {

static std::string trim(const std::string& str) {
    return StringUtils::rtrim(StringUtils::ltrim(str));
}

static bool isIdentifier(const std::string& str) {
    if (str.empty() || !(std::isalpha(static_cast<unsigned char>(str[0])) || str[0] == '_')) {
        return false;
    }
    return std::all_of(str.begin(), str.end(),
        [](char c) { return std::isalnum(static_cast<unsigned char>(c)) || c == '_'; });
}

std::optional<LlmInputPath> LlmInputPath::parse(const std::string& raw) {
    LlmInputPath result;
    // Leading functions: fn(fn(var)).prop...
    std::string text;
    for (auto c : raw) {
        if (!std::isspace(static_cast<unsigned char>(c))) {
            text += c;
        }
    }
    size_t pos = 0;
    while (true) {
        auto open = text.find('(', pos);
        auto dot = text.find('.', pos);
        if (open == std::string::npos || (dot != std::string::npos && dot < open)) {
            break;
        }
        auto name = StringUtils::getLower(text.substr(pos, open - pos));
        if (std::find(FUNCTIONS.begin(), FUNCTIONS.end(), name) == FUNCTIONS.end()) {
            return std::nullopt;
        }
        result.functions.push_back(name);
        pos = open + 1;
    }
    // The variable, then the closing parentheses of the functions, then the properties.
    auto end = pos;
    while (end < text.size() && text[end] != '.' && text[end] != ')') {
        ++end;
    }
    result.variable = text.substr(pos, end - pos);
    if (!isIdentifier(result.variable)) {
        return std::nullopt;
    }
    pos = end;
    for (auto i = 0u; i < result.functions.size(); ++i) {
        if (pos >= text.size() || text[pos] != ')') {
            return std::nullopt;
        }
        ++pos;
    }
    if (pos == text.size()) {
        return result;
    }
    if (text[pos] != '.') {
        return std::nullopt;
    }
    auto rest = text.substr(pos + 1);
    size_t start = 0;
    while (true) {
        auto next = rest.find('.', start);
        auto part = rest.substr(start, next == std::string::npos ? std::string::npos : next - start);
        if (!isIdentifier(part)) {
            return std::nullopt;
        }
        result.properties.push_back(part);
        if (next == std::string::npos) {
            return result;
        }
        start = next + 1;
    }
}

std::string LlmInputPath::toString() const {
    auto result = variable;
    for (auto it = functions.rbegin(); it != functions.rend(); ++it) {
        result = *it + "(" + result + ")";
    }
    for (auto& property : properties) {
        result += "." + property;
    }
    return result;
}

std::string LlmInputReference::toString() const {
    auto result = base;
    if (!projection.empty()) {
        result += "{";
        for (auto i = 0u; i < projection.size(); ++i) {
            result += (i > 0 ? ",." : ".") + projection[i];
        }
        result += "}";
    }
    if (image) {
        return result + ",IMAGE";
    }
    switch (endpoints) {
    case LlmRelEndpoints::INCLUDE:
        return result + ",INC";
    case LlmRelEndpoints::EXCLUDE:
        return result + ",EXC";
    default:
        return result;
    }
}

std::optional<LlmInputReference> LlmInputReference::parse(const std::string& raw) {
    LlmInputReference result;
    // An option after the last comma outside the property list.
    auto text = raw;
    auto optionComma = text.rfind(',');
    if (optionComma != std::string::npos && text.find('}', optionComma) == std::string::npos) {
        auto option = StringUtils::getUpper(trim(text.substr(optionComma + 1)));
        if (option == "INC") {
            result.endpoints = LlmRelEndpoints::INCLUDE;
        } else if (option == "EXC") {
            result.endpoints = LlmRelEndpoints::EXCLUDE;
        } else if (option == "IMAGE") {
            result.image = true;
        } else {
            return std::nullopt;
        }
        text = trim(text.substr(0, optionComma));
    }
    auto open = text.find('{');
    auto path = LlmInputPath::parse(trim(text.substr(0, open)));
    if (!path.has_value()) {
        return std::nullopt;
    }
    result.base = path->toString();
    if (open == std::string::npos) {
        return result;
    }
    auto list = trim(text.substr(open));
    if (list.size() < 2 || list.back() != '}') {
        return std::nullopt;
    }
    auto inside = list.substr(1, list.size() - 2);
    size_t start = 0;
    while (true) {
        auto comma = inside.find(',', start);
        auto item = trim(inside.substr(start, comma == std::string::npos ? comma : comma - start));
        if (item.size() < 2 || item[0] != '.') {
            return std::nullopt;
        }
        auto name = trim(item.substr(1));
        if (!isIdentifier(name) || std::find(result.projection.begin(), result.projection.end(),
                                       name) != result.projection.end()) {
            return std::nullopt;
        }
        result.projection.push_back(name);
        if (comma == std::string::npos) {
            return result;
        }
        start = comma + 1;
    }
}

// The end of the {{...}} placeholder starting at begin, i.e. the position of its closing "}}".
// Braces inside the placeholder (a property list) are matched first.
static size_t findPlaceholderEnd(const std::string& raw, size_t begin) {
    uint64_t depth = 0;
    for (auto i = begin + 2; i < raw.size(); ++i) {
        if (raw[i] == '{') {
            ++depth;
        } else if (raw[i] == '}') {
            if (depth > 0) {
                --depth;
            } else if (i + 1 < raw.size() && raw[i + 1] == '}') {
                return i;
            }
        }
    }
    return std::string::npos;
}

// The comma-separated parts of a field list, splitting only outside parentheses and angle brackets.
static std::vector<std::string> splitTopLevel(const std::string& text) {
    std::vector<std::string> parts;
    int depth = 0;
    std::string current;
    for (auto c : text) {
        if (c == '(' || c == '<') {
            ++depth;
        } else if (c == ')' || c == '>') {
            --depth;
        }
        if (c == ',' && depth == 0) {
            parts.push_back(trim(current));
            current.clear();
        } else {
            current += c;
        }
    }
    parts.push_back(trim(current));
    return parts;
}

static std::optional<LogicalType> parseOutputType(const std::string& text);

// STRUCT(name TYPE, ...): an object with those fields, each of an output type other than a STRUCT
// (one level of nesting, so that a list of objects stays easy to UNWIND).
static std::optional<LogicalType> parseStructType(const std::string& text) {
    auto open = text.find('(');
    if (open == std::string::npos || text.back() != ')' ||
        StringUtils::getUpper(trim(text.substr(0, open))) != "STRUCT") {
        return std::nullopt;
    }
    std::vector<StructField> fields;
    for (auto& part : splitTopLevel(text.substr(open + 1, text.size() - open - 2))) {
        auto space = part.find_first_of(" \t\n");
        if (space == std::string::npos) {
            return std::nullopt;
        }
        auto name = part.substr(0, space);
        auto type = parseOutputType(part.substr(space));
        if (!isIdentifier(name) || !type.has_value() ||
            type->getLogicalTypeID() == LogicalTypeID::STRUCT ||
            (type->getLogicalTypeID() == LogicalTypeID::LIST &&
                ListType::getChildType(*type).getLogicalTypeID() == LogicalTypeID::STRUCT)) {
            return std::nullopt;
        }
        for (auto& field : fields) {
            if (StringUtils::caseInsensitiveEquals(field.getName(), name)) {
                return std::nullopt;
            }
        }
        fields.emplace_back(name, std::move(*type));
    }
    return LogicalType::STRUCT(std::move(fields));
}

static std::optional<LogicalType> parseOutputType(const std::string& text) {
    auto trimmed = trim(text);
    if (StringUtils::getUpper(trimmed).starts_with("STRUCT")) {
        if (trimmed.ends_with("[]")) {
            auto child = parseStructType(trim(trimmed.substr(0, trimmed.size() - 2)));
            return child ? std::optional{LogicalType::LIST(std::move(*child))} : std::nullopt;
        }
        return parseStructType(trimmed);
    }
    auto upper = StringUtils::getUpper(trimmed);
    if (upper.size() > 2 && upper.ends_with("[]")) {
        auto child = parseOutputType(upper.substr(0, upper.size() - 2));
        if (!child || child->getLogicalTypeID() == LogicalTypeID::LIST) {
            return std::nullopt;
        }
        return LogicalType::LIST(std::move(*child));
    }
    if (upper.starts_with("LIST<") && upper.ends_with(">")) {
        auto child = parseOutputType(upper.substr(5, upper.size() - 6));
        if (!child || child->getLogicalTypeID() == LogicalTypeID::LIST) {
            return std::nullopt;
        }
        return LogicalType::LIST(std::move(*child));
    }
    if (upper == "STRING" || upper == "VARCHAR" || upper == "TEXT") {
        return LogicalType::STRING();
    }
    if (upper == "BOOL" || upper == "BOOLEAN") {
        return LogicalType::BOOL();
    }
    if (upper == "INT" || upper == "INT64" || upper == "INTEGER" || upper == "BIGINT") {
        return LogicalType::INT64();
    }
    if (upper == "DOUBLE" || upper == "FLOAT" || upper == "REAL" || upper == "NUMBER") {
        return LogicalType::DOUBLE();
    }
    return std::nullopt;
}

LlmPromptTemplate LlmPromptTemplate::parse(const std::string& raw) {
    LlmPromptTemplate result;
    result.raw = raw;
    // The instruction as literal text interleaved with references to inputs, which are named once
    // all inputs are known.
    std::vector<std::pair<std::string, std::optional<size_t>>> pieces;
    std::vector<LlmInputReference> references;
    size_t i = 0;
    while (i < raw.size()) {
        if (raw.compare(i, 2, "{{") == 0) {
            auto end = findPlaceholderEnd(raw, i);
            if (end == std::string::npos) {
                throw BinderException("llm: unterminated '{{' in prompt: " + raw);
            }
            auto text = trim(raw.substr(i + 2, end - i - 2));
            auto reference = LlmInputReference::parse(text);
            if (!reference.has_value()) {
                throw BinderException("llm: invalid input placeholder '{{" + text +
                                      "}}'. Expected {{variable}}, {{variable.property}}, "
                                      "{{variable {.property, ...}}} or, for a relationship, "
                                      "{{variable, INC}} / {{variable, EXC}}; for an image, "
                                      "{{variable.property, IMAGE}}; in place of a variable, "
                                      "start_node(r), end_node(r) or previous(r).");
            }
            auto name = reference->toString();
            auto it = std::find(result.inputs.begin(), result.inputs.end(), name);
            if (it == result.inputs.end()) {
                result.inputs.push_back(name);
                result.imageInputs.push_back(reference->image);
                references.push_back(std::move(*reference));
                it = result.inputs.end() - 1;
            }
            pieces.emplace_back("", it - result.inputs.begin());
            i = end + 2;
            continue;
        }
        if (raw[i] == '{') {
            auto end = raw.find('}', i + 1);
            if (end != std::string::npos) {
                auto inside = trim(raw.substr(i + 1, end - i - 1));
                auto space = inside.find_first_of(" \t\n");
                if (space != std::string::npos) {
                    auto name = inside.substr(0, space);
                    auto type = parseOutputType(inside.substr(space));
                    // Braces that do not look like {name TYPE} are kept as literal prompt text.
                    if (isIdentifier(name) && type.has_value()) {
                        for (auto& output : result.outputs) {
                            if (output.name == name) {
                                throw BinderException(
                                    "llm: duplicate output placeholder '" + name + "'.");
                            }
                        }
                        result.outputs.emplace_back(name, std::move(*type));
                        pieces.emplace_back("`" + name + "`", std::nullopt);
                        i = end + 1;
                        continue;
                    }
                }
            }
        }
        pieces.emplace_back(std::string(1, raw[i]), std::nullopt);
        ++i;
    }
    // An input is shown to the model under its reference without the property list, unless
    // another input has the same one.
    for (auto& reference : references) {
        auto numSameBase = std::count_if(references.begin(), references.end(),
            [&](const LlmInputReference& other) { return other.base == reference.base; });
        result.inputNames.push_back(numSameBase > 1 ? reference.toString() : reference.base);
    }
    for (auto& [literal, input] : pieces) {
        if (!input.has_value()) {
            result.instruction += literal;
            result.canonicalInstruction += literal;
            continue;
        }
        auto& reference = result.inputs[*input];
        auto variableEnd = reference.find_first_of(".{,");
        result.instruction += "`" + result.inputNames[*input] + "`";
        result.canonicalInstruction +=
            "`$" + std::to_string(*input + 1) +
            (variableEnd == std::string::npos ? "" : reference.substr(variableEnd)) + "`";
    }
    if (result.outputs.empty()) {
        result.outputs.emplace_back("result", LogicalType::STRING());
    }
    return result;
}

LogicalType LlmPromptTemplate::getResultType() const {
    if (outputs.size() == 1) {
        return outputs[0].type.copy();
    }
    std::vector<StructField> fields;
    for (auto& output : outputs) {
        fields.emplace_back(output.name, output.type.copy());
    }
    return LogicalType::STRUCT(std::move(fields));
}

bool LlmPromptTemplate::hasImageInputs() const {
    return std::find(imageInputs.begin(), imageInputs.end(), true) != imageInputs.end();
}

LlmPromptTemplate LlmPromptTemplate::copy() const {
    LlmPromptTemplate result;
    result.raw = raw;
    result.instruction = instruction;
    result.inputs = inputs;
    result.imageInputs = imageInputs;
    result.inputNames = inputNames;
    result.canonicalInstruction = canonicalInstruction;
    for (auto& output : outputs) {
        result.outputs.push_back(output.copy());
    }
    return result;
}

bool LlmModelConfig::isMock() const {
    return model == "mock" || model.starts_with("mock:");
}

void LlmModelConfig::loadApiKey() {
    for (auto* name : {"OPENROUTER_API_KEY", "LLM_API_KEY"}) {
        if (const char* value = std::getenv(name)) { // NOLINT(*-mt-unsafe)
            if (*value != '\0') {
                apiKey = value;
                return;
            }
        }
    }
    if (!isMock()) {
        throw BinderException("llm: no API key found for model '" + model +
                              "'. Set OPENROUTER_API_KEY (or LLM_API_KEY) in the environment of "
                              "the process running Ladybug.");
    }
}

std::string LlmModelConfig::toJson() const {
    return "{\"model\":" + jsonQuote(model) + ",\"base_url\":" + jsonQuote(baseURL) +
           ",\"temperature\":" + std::to_string(temperature) +
           ",\"batch_size\":" + std::to_string(batchSize) +
           ",\"threads\":" + std::to_string(numThreads) +
           ",\"max_calls\":" + std::to_string(maxCalls) +
           ",\"timeout_ms\":" + std::to_string(timeoutMS) +
           // G4 fields only when set, so that the default configuration keeps the text it had
           // (plans and sampling seeds derive from it).
           (batchOrder != "arrival" ? ",\"batch_order\":" + jsonQuote(batchOrder) : "") +
           (sharedContext ? ",\"shared_context\":true" : "") +
           (batchTokens > 0 ? ",\"batch_tokens\":" + std::to_string(batchTokens) : "") +
           (batchImages != 4 ? ",\"batch_images\":" + std::to_string(batchImages) : "") +
           (planTimeoutMS != 20000 ? ",\"plan_timeout_ms\":" + std::to_string(planTimeoutMS) :
                                     "") +
           "}";
}

static uint64_t getUint(yyjson_val* val, uint64_t defaultValue) {
    if (val == nullptr || !yyjson_is_num(val)) {
        return defaultValue;
    }
    auto num = yyjson_get_num(val);
    return num < 0 ? defaultValue : static_cast<uint64_t>(num);
}

LlmModelConfig LlmModelConfig::fromJson(const std::string& json) {
    auto doc = yyjson_read(json.c_str(), json.size(), 0);
    if (doc == nullptr) {
        throw BinderException("llm: malformed model configuration.");
    }
    auto root = yyjson_doc_get_root(doc);
    LlmModelConfig config;
    if (auto model = yyjson_get_str(yyjson_obj_get(root, "model"))) {
        config.model = model;
    }
    if (auto baseURL = yyjson_get_str(yyjson_obj_get(root, "base_url"))) {
        config.baseURL = baseURL;
    }
    if (auto temperature = yyjson_obj_get(root, "temperature"); yyjson_is_num(temperature)) {
        config.temperature = yyjson_get_num(temperature);
    }
    config.batchSize = getUint(yyjson_obj_get(root, "batch_size"), config.batchSize);
    config.numThreads = getUint(yyjson_obj_get(root, "threads"), config.numThreads);
    config.maxCalls = getUint(yyjson_obj_get(root, "max_calls"), config.maxCalls);
    config.timeoutMS = getUint(yyjson_obj_get(root, "timeout_ms"), config.timeoutMS);
    if (auto order = yyjson_get_str(yyjson_obj_get(root, "batch_order"))) {
        config.batchOrder = order;
    }
    if (auto shared = yyjson_obj_get(root, "shared_context"); yyjson_is_bool(shared)) {
        config.sharedContext = yyjson_get_bool(shared);
    }
    config.batchTokens = getUint(yyjson_obj_get(root, "batch_tokens"), config.batchTokens);
    config.batchImages = getUint(yyjson_obj_get(root, "batch_images"), config.batchImages);
    config.planTimeoutMS =
        getUint(yyjson_obj_get(root, "plan_timeout_ms"), config.planTimeoutMS);
    yyjson_doc_free(doc);
    return config;
}

std::string jsonQuote(const std::string& str) {
    std::string result;
    result.reserve(str.size() + 2);
    result += '"';
    for (unsigned char c : str) {
        switch (c) {
        case '"':
            result += "\\\"";
            break;
        case '\\':
            result += "\\\\";
            break;
        case '\n':
            result += "\\n";
            break;
        case '\r':
            result += "\\r";
            break;
        case '\t':
            result += "\\t";
            break;
        case '\b':
            result += "\\b";
            break;
        case '\f':
            result += "\\f";
            break;
        default:
            if (c < 0x20) {
                static constexpr char hex[] = "0123456789abcdef";
                result += "\\u00";
                result += hex[c >> 4];
                result += hex[c & 0xF];
            } else {
                result += static_cast<char>(c);
            }
        }
    }
    result += '"';
    return result;
}

static std::string propertiesToJson(
    const std::vector<std::pair<std::string, std::unique_ptr<Value>>>& properties) {
    std::string result = "{";
    for (auto& [name, property] : properties) {
        if (property->isNull()) {
            continue;
        }
        result += (result.size() > 1 ? "," : "") + jsonQuote(name) + ":" + valueToJson(*property);
    }
    return result + "}";
}

static std::string labelText(const Value* label) {
    return label == nullptr || label->isNull() ? "" : label->toString();
}

static std::string nodeToJson(const Value& node) {
    return "{\"label\":" + jsonQuote(labelText(NodeVal::getLabelVal(&node))) +
           ",\"properties\":" + propertiesToJson(NodeVal::getProperties(&node)) + "}";
}

// extraFields: further members (each starting with a comma) placed after "type".
static std::string relToJson(const Value& rel, const std::string& extraFields) {
    return "{\"type\":" + jsonQuote(labelText(RelVal::getLabelVal(&rel))) + extraFields +
           ",\"properties\":" + propertiesToJson(RelVal::getProperties(&rel)) + "}";
}

// A relationship struct built by the binder (see REL_INPUT_TYPE).
static bool isRelStruct(const LogicalType& type) {
    return type.getLogicalTypeID() == LogicalTypeID::STRUCT && StructType::getNumFields(type) > 0 &&
           StructType::getFieldNames(type)[0] == REL_INPUT_TYPE;
}

static std::string relStructToJson(const Value& rel, const std::string& extraFields) {
    auto names = StructType::getFieldNames(rel.getDataType());
    std::string properties = "{";
    for (auto i = 1u; i < names.size(); ++i) {
        auto property = NestedVal::getChildVal(&rel, i);
        if (names[i] == REL_INPUT_ENDPOINT_ID || property->isNull()) {
            continue;
        }
        properties += (properties.size() > 1 ? "," : "") + jsonQuote(names[i]) + ":" +
                      valueToJson(*property);
    }
    return "{\"type\":" + jsonQuote(labelText(NestedVal::getChildVal(&rel, 0))) + extraFields +
           ",\"properties\":" + properties + "}}";
}

static internalID_t nodeIDOf(const Value* idValue) {
    return idValue->getValue<internalID_t>();
}

// A path as its nodes and relationships in path order. Each relationship says whether it points
// along the path ("forward") or against it ("backward"). Named paths list all nodes; a recursive
// relationship variable lists only the nodes between its relationships.
static std::string pathToJson(const Value& path) {
    auto nodes = RecursiveRelVal::getNodes(&path);
    auto rels = RecursiveRelVal::getRels(&path);
    auto numNodes = NestedVal::getChildrenSize(nodes);
    auto numRels = NestedVal::getChildrenSize(rels);
    auto node = [&](uint32_t i) { return NestedVal::getChildVal(nodes, i); };
    auto rel = [&](uint32_t i) { return NestedVal::getChildVal(rels, i); };
    auto relWithDirection = [&](uint32_t i, const Value* before, const Value* after) {
        auto src = nodeIDOf(RelVal::getSrcNodeIDVal(rel(i)));
        bool forward = before != nullptr ? src == nodeIDOf(NodeVal::getNodeIDVal(before)) :
                       after != nullptr  ? src != nodeIDOf(NodeVal::getNodeIDVal(after)) :
                                           true;
        return relToJson(*rel(i),
            std::string(",\"direction\":") + (forward ? "\"forward\"" : "\"backward\""));
    };
    std::string result = "[";
    auto append = [&](const std::string& item) { result += (result.size() > 1 ? "," : "") + item; };
    if (numNodes == numRels + 1) {
        for (auto i = 0u; i < numNodes; ++i) {
            append(nodeToJson(*node(i)));
            if (i < numRels) {
                append(relWithDirection(i, node(i), nullptr));
            }
        }
    } else if (numNodes + 1 == numRels) {
        for (auto i = 0u; i < numRels; ++i) {
            append(relWithDirection(i, i > 0 ? node(i - 1) : nullptr,
                i < numNodes ? node(i) : nullptr));
            if (i < numNodes) {
                append(nodeToJson(*node(i)));
            }
        }
    } else {
        for (auto i = 0u; i < numNodes; ++i) {
            append(nodeToJson(*node(i)));
        }
        for (auto i = 0u; i < numRels; ++i) {
            append(relToJson(*rel(i), ""));
        }
    }
    return result + "]";
}

// An endpoint struct built by the binder (see REL_INPUT_SRC): every field but the internal id,
// and but the NULL primary keys of the tables the endpoint is not in.
static std::string endpointToJson(const Value& endpoint) {
    auto names = StructType::getFieldNames(endpoint.getDataType());
    std::string result = "{";
    for (auto i = 0u; i < names.size(); ++i) {
        if (names[i] == REL_INPUT_ENDPOINT_ID || NestedVal::getChildVal(&endpoint, i)->isNull()) {
            continue;
        }
        result += (result.size() > 1 ? "," : "") + jsonQuote(names[i]) + ":" +
                  valueToJson(*NestedVal::getChildVal(&endpoint, i));
    }
    return result + "}";
}

static bool isRelInput(const LogicalType& type) {
    auto names = StructType::getFieldNames(type);
    return names.size() == 3 && names[0] == REL_INPUT_REL && names[1] == REL_INPUT_SRC &&
           names[2] == REL_INPUT_DST;
}

static std::string relInputToJson(const Value& value) {
    auto rel = NestedVal::getChildVal(&value, 0);
    if (rel->isNull()) {
        return "null";
    }
    auto src = NestedVal::getChildVal(&value, 1);
    auto dst = NestedVal::getChildVal(&value, 2);
    if (isRelStruct(rel->getDataType())) {
        return relStructToJson(*rel,
            ",\"from\":" + valueToJson(*src) + ",\"to\":" + valueToJson(*dst));
    }
    // The pattern's endpoints are not the stored source and destination for an undirected
    // pattern, so compare internal ids.
    auto relSrc = nodeIDOf(RelVal::getSrcNodeIDVal(rel));
    bool forward = src->isNull() || relSrc == nodeIDOf(NestedVal::getChildVal(src, 0));
    auto from = forward ? src : dst;
    auto to = forward ? dst : src;
    return relToJson(*rel, ",\"from\":" + valueToJson(*from) + ",\"to\":" + valueToJson(*to));
}

bool isSubgraphType(const LogicalType& type) {
    if (type.getLogicalTypeID() != LogicalTypeID::STRUCT) {
        return false;
    }
    auto names = StructType::getFieldNames(type);
    return (names.size() == 2 || names.size() == 3) && names[0] == SUBGRAPH_NODES &&
           names[1] == SUBGRAPH_RELS;
}

// A subgraph as its nodes, each with a local reference ("n0", "n1", ... in node order), and its
// relationships, whose "from" and "to" are those references in the stored direction. With a
// SUBGRAPH_KEEP list, only the listed properties are written.
static std::string subgraphToJson(const Value& value) {
    auto nodes = NestedVal::getChildVal(&value, 0);
    auto rels = NestedVal::getChildVal(&value, 1);
    std::unordered_set<std::string> keep;
    auto filter =
        NestedVal::getChildrenSize(&value) > 2 && !NestedVal::getChildVal(&value, 2)->isNull();
    if (filter) {
        auto names = NestedVal::getChildVal(&value, 2);
        for (auto i = 0u; i < NestedVal::getChildrenSize(names); ++i) {
            keep.insert(NestedVal::getChildVal(names, i)->toString());
        }
    }
    auto properties = [&](std::vector<std::pair<std::string, std::unique_ptr<Value>>> all) {
        if (filter) {
            std::erase_if(all,
                [&](const auto& property) { return !keep.contains(property.first); });
        }
        return propertiesToJson(all);
    };
    std::map<std::pair<table_id_t, offset_t>, std::string> refs;
    auto refOf = [&](const Value* idValue) {
        auto id = nodeIDOf(idValue);
        auto it = refs.find({id.tableID, id.offset});
        return it == refs.end() ? std::string() : it->second;
    };
    std::string result = "{\"nodes\":[";
    for (auto i = 0u; i < NestedVal::getChildrenSize(nodes); ++i) {
        auto node = NestedVal::getChildVal(nodes, i);
        if (node->isNull()) {
            continue;
        }
        auto id = nodeIDOf(NodeVal::getNodeIDVal(node));
        auto ref = "n" + std::to_string(refs.size());
        refs.emplace(std::make_pair(id.tableID, id.offset), ref);
        result += (refs.size() > 1 ? "," : "") + std::string("{\"ref\":") + jsonQuote(ref) +
                  ",\"label\":" + jsonQuote(labelText(NodeVal::getLabelVal(node))) +
                  ",\"properties\":" + properties(NodeVal::getProperties(node)) + "}";
    }
    result += "],\"edges\":[";
    auto numEdges = 0u;
    for (auto i = 0u; i < NestedVal::getChildrenSize(rels); ++i) {
        auto rel = NestedVal::getChildVal(rels, i);
        if (rel->isNull()) {
            continue;
        }
        auto from = refOf(RelVal::getSrcNodeIDVal(rel));
        auto to = refOf(RelVal::getDstNodeIDVal(rel));
        if (from.empty() || to.empty()) {
            continue;
        }
        result += (numEdges++ > 0 ? "," : "") + std::string("{\"type\":") +
                  jsonQuote(labelText(RelVal::getLabelVal(rel))) + ",\"from\":" + jsonQuote(from) +
                  ",\"to\":" + jsonQuote(to) +
                  ",\"properties\":" + properties(RelVal::getProperties(rel)) + "}";
    }
    return result + "]}";
}

// A subgraph as the graph aggregates send it (llm_sg_agg, llm_path_agg). It says the same as
// subgraphToJson in fewer characters, because here the structure is most of the request (a thread
// of short messages): a node is {"ref":..,"label":..,<its properties>}, and the relationships are
// grouped by type, each a [from, to] pair of node references in the stored direction, with the
// relationship's properties as a third element when it has any to send. Nodes, and the
// relationships of a type, keep the order of the value.
std::string graphAggregateToJson(const Value& value) {
    auto nodes = NestedVal::getChildVal(&value, 0);
    auto rels = NestedVal::getChildVal(&value, 1);
    std::unordered_set<std::string> keep;
    auto filter =
        NestedVal::getChildrenSize(&value) > 2 && !NestedVal::getChildVal(&value, 2)->isNull();
    if (filter) {
        auto names = NestedVal::getChildVal(&value, 2);
        for (auto i = 0u; i < NestedVal::getChildrenSize(names); ++i) {
            keep.insert(NestedVal::getChildVal(names, i)->toString());
        }
    }
    auto select = [&](std::vector<std::pair<std::string, std::unique_ptr<Value>>> all) {
        std::erase_if(all, [&](const auto& property) {
            return property.second->isNull() || (filter && !keep.contains(property.first));
        });
        return all;
    };
    std::map<std::pair<table_id_t, offset_t>, std::string> refs;
    std::string result = "{\"nodes\":[";
    for (auto i = 0u; i < NestedVal::getChildrenSize(nodes); ++i) {
        auto node = NestedVal::getChildVal(nodes, i);
        if (node->isNull()) {
            continue;
        }
        auto id = nodeIDOf(NodeVal::getNodeIDVal(node));
        auto ref = "n" + std::to_string(refs.size());
        refs.emplace(std::make_pair(id.tableID, id.offset), ref);
        auto properties = select(NodeVal::getProperties(node));
        // A property called ref or label would hide the node's own: then keep them apart.
        bool nested = std::any_of(properties.begin(), properties.end(),
            [](const auto& property) { return property.first == "ref" || property.first == "label"; });
        auto propertiesJson = propertiesToJson(properties);
        result += (refs.size() > 1 ? "," : "") + std::string("{\"ref\":") + jsonQuote(ref) +
                  ",\"label\":" + jsonQuote(labelText(NodeVal::getLabelVal(node)));
        if (nested) {
            result += ",\"properties\":" + propertiesJson;
        } else if (propertiesJson.size() > 2) {
            result += "," + propertiesJson.substr(1, propertiesJson.size() - 2);
        }
        result += "}";
    }
    result += "],\"edges\":{";
    // Relationship types in the order of their first relationship.
    std::vector<std::pair<std::string, std::string>> byType;
    for (auto i = 0u; i < NestedVal::getChildrenSize(rels); ++i) {
        auto rel = NestedVal::getChildVal(rels, i);
        if (rel->isNull()) {
            continue;
        }
        auto src = nodeIDOf(RelVal::getSrcNodeIDVal(rel));
        auto dst = nodeIDOf(RelVal::getDstNodeIDVal(rel));
        auto from = refs.find({src.tableID, src.offset});
        auto to = refs.find({dst.tableID, dst.offset});
        if (from == refs.end() || to == refs.end()) {
            continue;
        }
        auto type = labelText(RelVal::getLabelVal(rel));
        auto it = std::find_if(byType.begin(), byType.end(),
            [&](const auto& entry) { return entry.first == type; });
        if (it == byType.end()) {
            byType.emplace_back(type, "");
            it = std::prev(byType.end());
        }
        auto properties = select(RelVal::getProperties(rel));
        it->second += (it->second.empty() ? "" : ",") + std::string("[") + jsonQuote(from->second) +
                      "," + jsonQuote(to->second) +
                      (properties.empty() ? "" : "," + propertiesToJson(properties)) + "]";
    }
    for (auto i = 0u; i < byType.size(); ++i) {
        result += (i > 0 ? "," : "") + jsonQuote(byType[i].first) + ":[" + byType[i].second + "]";
    }
    return result + "}}";
}

std::string valueToJson(const Value& value) {
    if (value.isNull()) {
        return "null";
    }
    const auto& type = value.getDataType();
    switch (type.getLogicalTypeID()) {
    case LogicalTypeID::BOOL:
        return value.getValue<bool>() ? "true" : "false";
    case LogicalTypeID::SERIAL:
    case LogicalTypeID::INT64:
    case LogicalTypeID::INT32:
    case LogicalTypeID::INT16:
    case LogicalTypeID::INT8:
    case LogicalTypeID::UINT64:
    case LogicalTypeID::UINT32:
    case LogicalTypeID::UINT16:
    case LogicalTypeID::UINT8:
    case LogicalTypeID::INT128:
        return value.toString();
    case LogicalTypeID::DOUBLE:
    case LogicalTypeID::FLOAT: {
        auto num = type.getLogicalTypeID() == LogicalTypeID::DOUBLE ?
                       value.getValue<double>() :
                       static_cast<double>(value.getValue<float>());
        return std::isfinite(num) ? value.toString() : jsonQuote(value.toString());
    }
    case LogicalTypeID::LIST:
    case LogicalTypeID::ARRAY: {
        std::string result = "[";
        auto numChildren = NestedVal::getChildrenSize(&value);
        for (auto i = 0u; i < numChildren; ++i) {
            if (i > 0) {
                result += ",";
            }
            result += valueToJson(*NestedVal::getChildVal(&value, i));
        }
        return result + "]";
    }
    case LogicalTypeID::NODE:
        return nodeToJson(value);
    case LogicalTypeID::REL:
        return relToJson(value, "");
    case LogicalTypeID::RECURSIVE_REL:
        return pathToJson(value);
    case LogicalTypeID::STRUCT: {
        if (isRelInput(type)) {
            return relInputToJson(value);
        }
        if (isSubgraphType(type)) {
            return subgraphToJson(value);
        }
        if (isRelStruct(type)) {
            return relStructToJson(value, "");
        }
        if (StructType::getNumFields(type) > 0 &&
            StructType::getFieldNames(type)[0] == REL_INPUT_ENDPOINT_ID) {
            return endpointToJson(value);
        }
        std::string result = "{";
        auto names = StructType::getFieldNames(type);
        for (auto i = 0u; i < names.size(); ++i) {
            if (i > 0) {
                result += ",";
            }
            result += jsonQuote(names[i]) + ":" + valueToJson(*NestedVal::getChildVal(&value, i));
        }
        return result + "}";
    }
    default:
        return jsonQuote(value.toString());
    }
}

std::string typeToJsonSchema(const LogicalType& type) {
    switch (type.getLogicalTypeID()) {
    case LogicalTypeID::BOOL:
        return R"({"type":"boolean"})";
    case LogicalTypeID::INT64:
        return R"({"type":"integer"})";
    case LogicalTypeID::DOUBLE:
        return R"({"type":"number"})";
    case LogicalTypeID::LIST:
        return R"({"type":"array","items":)" + typeToJsonSchema(ListType::getChildType(type)) + "}";
    case LogicalTypeID::STRUCT: {
        std::string properties, required;
        for (auto& field : StructType::getFields(type)) {
            properties += (properties.empty() ? "" : ",") + jsonQuote(field.getName()) + ":" +
                          typeToJsonSchema(field.getType());
            required += (required.empty() ? "" : ",") + jsonQuote(field.getName());
        }
        return R"({"type":"object","properties":{)" + properties + R"(},"required":[)" +
               required + R"(],"additionalProperties":false})";
    }
    default:
        return R"({"type":"string"})";
    }
}

std::string typeToPromptName(const LogicalType& type) {
    switch (type.getLogicalTypeID()) {
    case LogicalTypeID::STRUCT: {
        std::string fields;
        for (auto& field : StructType::getFields(type)) {
            fields += (fields.empty() ? "" : ", ") + std::string("`") + field.getName() + "` (" +
                      typeToPromptName(field.getType()) + ")";
        }
        return "object with " + fields;
    }
    case LogicalTypeID::BOOL:
        return "boolean";
    case LogicalTypeID::INT64:
        return "integer";
    case LogicalTypeID::DOUBLE:
        return "number";
    case LogicalTypeID::LIST:
        return "array of " + typeToPromptName(ListType::getChildType(type)) + "s";
    default:
        return "string";
    }
}

static std::unique_ptr<Value> nullOf(const LogicalType& type) {
    return std::make_unique<Value>(Value::createNullValue(type));
}

std::unique_ptr<Value> jsonToValue(yyjson_val* val, const LogicalType& type) {
    if (val == nullptr || yyjson_is_null(val)) {
        return nullOf(type);
    }
    switch (type.getLogicalTypeID()) {
    case LogicalTypeID::BOOL: {
        if (yyjson_is_bool(val)) {
            return std::make_unique<Value>(yyjson_get_bool(val));
        }
        if (yyjson_is_num(val)) {
            return std::make_unique<Value>(yyjson_get_num(val) != 0);
        }
        if (yyjson_is_str(val)) {
            auto str = StringUtils::getLower(trim(yyjson_get_str(val)));
            if (str == "true" || str == "yes" || str == "y" || str == "1") {
                return std::make_unique<Value>(true);
            }
            if (str == "false" || str == "no" || str == "n" || str == "0") {
                return std::make_unique<Value>(false);
            }
        }
        return nullOf(type);
    }
    case LogicalTypeID::INT64: {
        if (yyjson_is_sint(val)) {
            return std::make_unique<Value>(static_cast<int64_t>(yyjson_get_sint(val)));
        }
        if (yyjson_is_uint(val)) {
            return std::make_unique<Value>(static_cast<int64_t>(yyjson_get_uint(val)));
        }
        if (yyjson_is_real(val)) {
            return std::make_unique<Value>(
                static_cast<int64_t>(std::llround(yyjson_get_real(val))));
        }
        if (yyjson_is_str(val)) {
            // Accept answers such as "about 42" or "$1,200" by reading the first number.
            std::string digits;
            for (const char* c = yyjson_get_str(val); *c != '\0'; ++c) {
                if (std::isdigit(static_cast<unsigned char>(*c)) || (*c == '-' && digits.empty())) {
                    digits += *c;
                } else if (*c == ',' && !digits.empty()) {
                    continue;
                } else if (!digits.empty() && digits != "-") {
                    break;
                }
            }
            if (!digits.empty() && digits != "-") {
                return std::make_unique<Value>(
                    static_cast<int64_t>(std::strtoll(digits.c_str(), nullptr, 10)));
            }
        }
        return nullOf(type);
    }
    case LogicalTypeID::DOUBLE: {
        if (yyjson_is_num(val)) {
            return std::make_unique<Value>(yyjson_get_num(val));
        }
        if (yyjson_is_str(val)) {
            const char* str = yyjson_get_str(val);
            char* end = nullptr;
            auto num = std::strtod(str, &end);
            if (end != str) {
                return std::make_unique<Value>(num);
            }
        }
        return nullOf(type);
    }
    case LogicalTypeID::LIST: {
        const auto& childType = ListType::getChildType(type);
        std::vector<std::unique_ptr<Value>> children;
        if (yyjson_is_arr(val)) {
            size_t idx = 0, max = 0;
            yyjson_val* child = nullptr;
            yyjson_arr_foreach(val, idx, max, child) {
                children.push_back(jsonToValue(child, childType));
            }
        } else {
            children.push_back(jsonToValue(val, childType));
        }
        return std::make_unique<Value>(type.copy(), std::move(children));
    }
    case LogicalTypeID::STRUCT: {
        if (!yyjson_is_obj(val)) {
            return nullOf(type);
        }
        std::vector<std::unique_ptr<Value>> children;
        for (auto& field : StructType::getFields(type)) {
            children.push_back(jsonToValue(yyjson_obj_get(val, field.getName().c_str()),
                field.getType()));
        }
        return std::make_unique<Value>(type.copy(), std::move(children));
    }
    default: {
        if (yyjson_is_str(val)) {
            return std::make_unique<Value>(Value::createValue(std::string(yyjson_get_str(val))));
        }
        size_t len = 0;
        char* text = yyjson_val_write(val, 0, &len);
        if (text == nullptr) {
            return nullOf(type);
        }
        auto result = std::make_unique<Value>(Value::createValue(std::string(text, len)));
        free(text); // NOLINT(*-no-malloc)
        return result;
    }
    }
}

yyjson_doc* parseModelReply(const std::string& reply) {
    auto start = reply.find_first_of("{[");
    if (start == std::string::npos) {
        return nullptr;
    }
    auto close = reply[start] == '{' ? '}' : ']';
    auto end = reply.find_last_of(close);
    if (end == std::string::npos || end < start) {
        return nullptr;
    }
    auto text = reply.substr(start, end - start + 1);
    return yyjson_read(text.c_str(), text.size(), 0);
}

} // namespace llm
} // namespace function
} // namespace lbug
