#include "function/llm/llm_functions.h"

#include <algorithm>

#include "binder/binder.h"
#include "binder/expression/aggregate_function_expression.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression/scalar_function_expression.h"
#include "binder/expression_binder.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/function_catalog_entry.h"
#include "catalog/catalog_entry/node_table_catalog_entry.h"
#include "catalog/catalog_entry/rel_group_catalog_entry.h"
#include "common/exception/binder.h"
#include "common/string_utils.h"
#include "common/types/blob.h"
#include "common/types/string_t.h"
#include "common/types/value/nested.h"
#include "expression_evaluator/expression_evaluator_utils.h"
#include "function/aggregate_function.h"
#include "function/built_in_function_utils.h"
#include "function/rewrite_function.h"
#include "function/scalar_function.h"
#include "function/scalar_macro_function.h"
#include "function/struct/vector_struct_functions.h"
#include "main/client_context.h"
#include "main/database.h"
#include "parser/expression/parsed_function_expression.h"
#include "parser/expression/parsed_property_expression.h"
#include "parser/expression/parsed_variable_expression.h"
#include "transaction/transaction.h"

using namespace lbug::common;
using namespace lbug::binder;

namespace lbug {
namespace function {

namespace {

std::string getStringLiteral(const std::shared_ptr<Expression>& expr, main::ClientContext* context,
    const std::string& functionName, const std::string& argumentName) {
    if (expr->expressionType != ExpressionType::LITERAL ||
        expr->getDataType().getLogicalTypeID() != LogicalTypeID::STRING) {
        throw BinderException(
            functionName + ": the " + argumentName + " argument must be a string literal.");
    }
    auto value = evaluator::ExpressionEvaluatorUtils::evaluateConstantExpression(expr, context);
    if (value.isNull()) {
        throw BinderException(functionName + ": the " + argumentName + " must not be NULL.");
    }
    return value.getValue<std::string>();
}

uint64_t getUintSetting(main::ClientContext* context, const std::string& name) {
    return context->getCurrentSetting(name).getValue<uint64_t>();
}

void applyModelValue(llm::LlmModelConfig& config, const Value& value, const std::string& name) {
    const auto& type = value.getDataType();
    if (type.getLogicalTypeID() == LogicalTypeID::STRING) {
        config.model = value.getValue<std::string>();
        return;
    }
    if (type.getLogicalTypeID() != LogicalTypeID::STRUCT) {
        throw BinderException("llm: macro " + name +
                              " must return a model id string or a STRUCT such as "
                              "{model: 'google/gemini-2.5-flash'}.");
    }
    auto fieldNames = StructType::getFieldNames(type);
    for (auto i = 0u; i < fieldNames.size(); ++i) {
        auto child = NestedVal::getChildVal(&value, i);
        if (child->isNull()) {
            continue;
        }
        auto key = StringUtils::getLower(fieldNames[i]);
        auto text = child->toString();
        try {
            if (key == "model") {
                config.model = text;
            } else if (key == "base_url") {
                config.baseURL = text;
            } else if (key == "temperature") {
                config.temperature = std::stod(text);
            } else if (key == "batch_size") {
                config.batchSize = std::stoull(text);
            } else if (key == "threads") {
                config.numThreads = std::stoull(text);
            } else if (key == "max_calls") {
                config.maxCalls = std::stoull(text);
            } else if (key == "timeout_ms") {
                config.timeoutMS = std::stoull(text);
            } else {
                throw BinderException("llm: unknown field '" + fieldNames[i] +
                                      "' in model configuration " + name + ".");
            }
        } catch (const std::logic_error&) {
            throw BinderException(
                "llm: invalid value '" + text + "' for " + fieldNames[i] + " in " + name + ".");
        }
    }
}

// Binds the var / var.prop part of a placeholder as if it had been written in the query.
std::shared_ptr<Expression> bindPropertyChain(ExpressionBinder& expressionBinder,
    const std::string& reference) {
    auto path = llm::LlmInputPath::parse(reference);
    DASSERT(path.has_value());
    std::unique_ptr<parser::ParsedExpression> parsed =
        std::make_unique<parser::ParsedVariableExpression>(path->variable, path->variable);
    for (auto it = path->functions.rbegin(); it != path->functions.rend(); ++it) {
        auto raw = *it + "(" + parsed->getRawName() + ")";
        parsed = std::make_unique<parser::ParsedFunctionExpression>(*it, std::move(parsed), raw);
    }
    for (auto& property : path->properties) {
        auto raw = parsed->getRawName() + "." + property;
        parsed =
            std::make_unique<parser::ParsedPropertyExpression>(property, std::move(parsed), raw);
    }
    return expressionBinder.bindExpression(*parsed);
}

// {__llm_id: internal id, label: table name, <primary key>: value} for an endpoint of a
// relationship input. Tables the relationship cannot connect to are ignored, so an unlabeled ()
// next to [e:FLIGHT] still counts as an Airport. When the endpoint may be in several node tables,
// the label is the node's label and there is one field per primary key name of those tables; the
// fields of the other tables are NULL and left out of the JSON (M5 phase 1). nullptr when a
// primary key is named like one of the other fields or cannot be bound for all tables.
std::shared_ptr<Expression> bindEndpoint(ExpressionBinder& expressionBinder,
    const NodeExpression& node, const std::unordered_set<table_id_t>& connectedTableIDs) {
    std::vector<catalog::NodeTableCatalogEntry*> entries;
    for (auto* candidate : node.getEntries()) {
        if (connectedTableIDs.contains(candidate->getTableID())) {
            entries.push_back(candidate->ptrCast<catalog::NodeTableCatalogEntry>());
        }
    }
    if (entries.empty()) {
        return nullptr;
    }
    if (entries.size() > 1) {
        auto label = node.getLabelExpression();
        if (label == nullptr) {
            return nullptr;
        }
        expression_vector children{node.getInternalID(), label};
        std::vector<std::string> names{llm::REL_INPUT_ENDPOINT_ID, "label"};
        for (auto* entry : entries) {
            auto primaryKey = entry->getPrimaryKeyName();
            if (primaryKey == "label" || primaryKey == llm::REL_INPUT_ENDPOINT_ID) {
                return nullptr;
            }
            if (std::find(names.begin(), names.end(), primaryKey) != names.end()) {
                continue;
            }
            try {
                children.push_back(expressionBinder.bindNodeOrRelPropertyExpression(node,
                    primaryKey));
            } catch (Exception&) {
                return nullptr;
            }
            names.push_back(primaryKey);
        }
        return expressionBinder.bindScalarFunctionExpression(children, StructPackFunctions::name,
            names);
    }
    auto entry = entries[0];
    auto primaryKey = entry->getPrimaryKeyName();
    if (primaryKey == "label" || primaryKey == llm::REL_INPUT_ENDPOINT_ID) {
        return nullptr;
    }
    expression_vector children{node.getInternalID(),
        expressionBinder.createLiteralExpression(Value::createValue(entry->getName())),
        expressionBinder.bindNodeOrRelPropertyExpression(node, primaryKey)};
    return expressionBinder.bindScalarFunctionExpression(children, StructPackFunctions::name,
        {llm::REL_INPUT_ENDPOINT_ID, "label", primaryKey});
}

// The type and the properties of a relationship, without its endpoints ({{r, EXC}}): a struct
// serialized like a relationship (llm::REL_INPUT_TYPE). Unlike the relationship value, it can be
// built while a search scans edges, from the relationship's ID and properties. The ID also makes
// the struct depend on the relationship when the type is a literal and there are no properties.
std::shared_ptr<Expression> bindRelStruct(ExpressionBinder& expressionBinder,
    const RelExpression& rel) {
    auto label = rel.getLabelExpression();
    expression_vector children{
        label != nullptr ? label : expressionBinder.createLiteralExpression(""),
        rel.getInternalID()};
    std::vector<std::string> names{llm::REL_INPUT_TYPE, llm::REL_INPUT_ENDPOINT_ID};
    for (auto& property : rel.getProjectedPropertyExpressions()) {
        auto name = property->getPropertyName();
        if (name == InternalKeyword::ID || name == InternalKeyword::SRC ||
            name == InternalKeyword::DST || name == InternalKeyword::LABEL) {
            continue;
        }
        children.push_back(property);
        names.push_back(name);
    }
    return expressionBinder.bindScalarFunctionExpression(children, StructPackFunctions::name,
        names);
}

// {{r, INC}} for the relationship of a recursive pattern's predicate: the relationship struct
// with the labels and primary keys of the stored source and destination of the scanned edge,
// read through the relationship's hidden scan endpoints (created here on first use).
std::shared_ptr<Expression> bindScannedRelWithEndpoints(ExpressionBinder& expressionBinder,
    RelExpression& rel, const std::string& text) {
    expressionBinder.getBinder()->bindScanEndpoints(rel);
    auto src = bindEndpoint(expressionBinder, *rel.getScanSrcNode(),
        rel.getScanSrcNode()->getTableIDsSet());
    auto dst = bindEndpoint(expressionBinder, *rel.getScanDstNode(),
        rel.getScanDstNode()->getTableIDsSet());
    if (src == nullptr || dst == nullptr) {
        throw BinderException("llm: {{" + text + "}}: the endpoints of " +
                              rel.getVariableName() +
                              " cannot be written (a primary key is named label, or keys of the "
                              "same name have different types). Use {{" +
                              rel.getVariableName() + ", EXC}}.");
    }
    return expressionBinder.bindScalarFunctionExpression(
        expression_vector{bindRelStruct(expressionBinder, rel), src, dst},
        StructPackFunctions::name, {llm::REL_INPUT_REL, llm::REL_INPUT_SRC, llm::REL_INPUT_DST});
}

// Binds a {{...}} placeholder. {{var {.a, .b}}} becomes a struct of just those properties. A
// single relationship is wrapped with its endpoints (llm::REL_INPUT_REL) so that the model sees
// which nodes it connects, not just their internal ids; {{r, EXC}} leaves them out, and {{r, INC}}
// requires them, also for the relationship of a recursive pattern's predicate.
std::shared_ptr<Expression> bindInputReference(ExpressionBinder& expressionBinder,
    const std::string& text) {
    auto reference = llm::LlmInputReference::parse(text);
    DASSERT(reference.has_value());
    auto base = bindPropertyChain(expressionBinder, reference->base);
    auto typeID = base->getDataType().getLogicalTypeID();
    auto isRelVariable =
        typeID == LogicalTypeID::REL && base->expressionType == ExpressionType::PATTERN;
    if (reference->image) {
        if (!reference->projection.empty()) {
            throw BinderException("llm: {{" + text + "}}: IMAGE applies to a single value, not to "
                                                     "a list of properties.");
        }
        if (typeID != LogicalTypeID::STRING && typeID != LogicalTypeID::BLOB) {
            throw BinderException("llm: {{" + text + "}}: an image input must be a STRING (a " +
                                  "file path, a file:// or http(s) URL, or a base64 data URI) " +
                                  "or a BLOB, but " + reference->base + " is " +
                                  base->getDataType().toString() + ".");
        }
        return base;
    }
    if (reference->endpoints != llm::LlmRelEndpoints::DEFAULT) {
        if (!isRelVariable) {
            throw BinderException("llm: {{" + text + "}}: INC and EXC apply to a relationship " +
                                  "variable, which " + reference->base + " is not.");
        }
        if (!reference->projection.empty()) {
            throw BinderException("llm: {{" + text +
                                  "}}: INC and EXC apply to a whole relationship, not to a list "
                                  "of its properties.");
        }
    }
    if (!reference->projection.empty() && llm::isSubgraphType(base->getDataType())) {
        // The listed properties of the subgraph's nodes and relationships.
        std::vector<std::unique_ptr<Value>> names;
        for (auto& property : reference->projection) {
            names.push_back(std::make_unique<Value>(LogicalType::STRING(), property));
        }
        auto list = expressionBinder.createLiteralExpression(
            Value(LogicalType::LIST(LogicalType::STRING()), std::move(names)));
        return expressionBinder.bindScalarFunctionExpression(expression_vector{base, list},
            LlmSubgraphKeepFunction::name);
    }
    if (!reference->projection.empty()) {
        expression_vector children;
        for (auto& property : reference->projection) {
            if (typeID == LogicalTypeID::NODE || typeID == LogicalTypeID::REL) {
                children.push_back(
                    expressionBinder.bindNodeOrRelPropertyExpression(*base, property));
            } else if (typeID == LogicalTypeID::STRUCT) {
                children.push_back(expressionBinder.bindStructPropertyExpression(base, property));
            } else {
                throw BinderException("llm: {{" + text + "}} lists properties of " +
                                      reference->base +
                                      ", which is not a node, relationship or struct.");
            }
        }
        return expressionBinder.bindScalarFunctionExpression(children, StructPackFunctions::name,
            reference->projection);
    }
    if (!isRelVariable) {
        return base;
    }
    auto& rel = base->cast<RelExpression>();
    if (reference->endpoints == llm::LlmRelEndpoints::EXCLUDE) {
        return bindRelStruct(expressionBinder, rel);
    }
    // The relationship of a recursive pattern's predicate, (r, n | WHERE ...), has no endpoints
    // in the pattern. Used as a whole without an option, it is a binder error (see
    // Binder::createRecursiveQueryRel).
    if (rel.getSrcNode() == nullptr || rel.getDstNode() == nullptr) {
        if (reference->endpoints == llm::LlmRelEndpoints::INCLUDE) {
            return bindScannedRelWithEndpoints(expressionBinder, rel, text);
        }
        return base;
    }
    // The node tables each endpoint can be in, given the (source, destination) table pairs of the
    // relationship tables. Both orientations count: the serialization compares internal ids to
    // find the stored source.
    auto patternSrcIDs = rel.getSrcNode()->getTableIDsSet();
    auto patternDstIDs = rel.getDstNode()->getTableIDsSet();
    std::unordered_set<table_id_t> srcTableIDs, dstTableIDs;
    for (auto* entry : rel.getEntries()) {
        for (auto& info : entry->constCast<catalog::RelGroupCatalogEntry>().getRelEntryInfos()) {
            auto from = info.nodePair.srcTableID;
            auto to = info.nodePair.dstTableID;
            if (patternSrcIDs.contains(from) && patternDstIDs.contains(to)) {
                srcTableIDs.insert(from);
                dstTableIDs.insert(to);
            }
            if (patternSrcIDs.contains(to) && patternDstIDs.contains(from)) {
                srcTableIDs.insert(to);
                dstTableIDs.insert(from);
            }
        }
    }
    auto src = bindEndpoint(expressionBinder, *rel.getSrcNode(), srcTableIDs);
    auto dst = bindEndpoint(expressionBinder, *rel.getDstNode(), dstTableIDs);
    if (src != nullptr && dst != nullptr) {
        return expressionBinder.bindScalarFunctionExpression(expression_vector{base, src, dst},
            StructPackFunctions::name,
            {llm::REL_INPUT_REL, llm::REL_INPUT_SRC, llm::REL_INPUT_DST});
    }
    if (reference->endpoints == llm::LlmRelEndpoints::INCLUDE) {
        throw BinderException("llm: {{" + text + "}}: the endpoints of " + reference->base +
                              " cannot be written (a primary key is named label, or keys of the "
                              "same name have different types). Use {{" + reference->base +
                              ", EXC}}.");
    }
    return base;
}

// Makes the bound llm expression use the runtime of an earlier llm expression in the same
// statement that asks the same question, so that both share one cache (defined below).
void shareRuntime(ExpressionBinder& expressionBinder, main::ClientContext* context,
    const std::shared_ptr<Expression>& expression, const std::string& configJson,
    const llm::LlmPromptTemplate& prompt, llm::LlmTaskKind kind);

std::shared_ptr<Expression> bindCollect(main::ClientContext* context,
    std::shared_ptr<Expression> child) {
    auto transaction = transaction::Transaction::Get(*context);
    auto entry =
        catalog::Catalog::Get(*context)->getFunctionEntry(transaction, CollectFunction::name);
    std::vector<LogicalType> childTypes;
    childTypes.push_back(child->getDataType().copy());
    auto function = BuiltInFunctionsUtils::matchAggregateFunction(CollectFunction::name, childTypes,
        false /* isDistinct */, entry->ptrCast<catalog::FunctionCatalogEntry>())
                        ->copy();
    expression_vector children{std::move(child)};
    if (function.paramRewriteFunc) {
        function.paramRewriteFunc(children);
    }
    std::unique_ptr<FunctionBindData> bindData;
    if (function.bindFunc) {
        auto bindInput =
            ScalarBindFuncInput{children, &function, context, std::vector<std::string>{}};
        bindData = function.bindFunc(bindInput);
    } else {
        bindData = std::make_unique<FunctionBindData>(LogicalType(function.returnTypeID));
    }
    auto uniqueName = AggregateFunctionExpression::getUniqueName(function.name, children, false);
    return std::make_shared<AggregateFunctionExpression>(std::move(function), std::move(bindData),
        std::move(children), uniqueName);
}

std::shared_ptr<Expression> bindLlm(const RewriteFunctionBindInput& input,
    const llm::LlmModelConfig& config, const std::string& promptText) {
    auto* context = input.context;
    auto* expressionBinder = input.expressionBinder;
    auto prompt = llm::LlmPromptTemplate::parse(promptText);
    expression_vector children;
    children.push_back(
        expressionBinder->createLiteralExpression(Value::createValue(config.toJson())));
    children.push_back(expressionBinder->createLiteralExpression(Value::createValue(promptText)));
    for (auto& reference : prompt.inputs) {
        children.push_back(bindInputReference(*expressionBinder, reference));
    }
    auto result = expressionBinder->bindScalarFunctionExpression(children, LlmCallFunction::name);
    shareRuntime(*expressionBinder, context, result, config.toJson(), prompt,
        llm::LlmTaskKind::ROW);
    return result;
}

std::shared_ptr<Expression> rewriteLlm(const RewriteFunctionBindInput& input) {
    auto model = getStringLiteral(input.arguments[0], input.context, "llm", "model");
    auto promptText = getStringLiteral(input.arguments[1], input.context, "llm", "prompt");
    return bindLlm(input, llm::resolveModelConfig(input.context, input.expressionBinder, model),
        promptText);
}

// An integer literal argument of llm_score.
int64_t getIntegerLiteral(const std::shared_ptr<Expression>& expr,
    ExpressionBinder* expressionBinder, main::ClientContext* context,
    const std::string& functionName, const std::string& argumentName) {
    if (expr->expressionType != ExpressionType::LITERAL ||
        !LogicalTypeUtils::isIntegral(expr->getDataType().getLogicalTypeID())) {
        throw BinderException(
            functionName + ": the " + argumentName + " argument must be an integer literal.");
    }
    auto value = evaluator::ExpressionEvaluatorUtils::evaluateConstantExpression(
        expressionBinder->implicitCast(expr, LogicalType::INT64()), context);
    if (value.isNull()) {
        throw BinderException(functionName + ": the " + argumentName + " must not be NULL.");
    }
    return value.getValue<int64_t>();
}

void setScoreRange(const std::shared_ptr<Expression>& expression, int64_t low, int64_t high);

// llm_score(model, prompt[, low, high]) -> the _llm_call of
// llm(model, '<prompt> Answer with an integer {score INT64} from <low> to <high>, ...').
std::shared_ptr<Expression> rewriteLlmScore(const RewriteFunctionBindInput& input) {
    auto model = getStringLiteral(input.arguments[0], input.context, "llm_score", "model");
    auto promptText = getStringLiteral(input.arguments[1], input.context, "llm_score", "prompt");
    int64_t low = LlmScoreFunction::DEFAULT_LOW;
    int64_t high = LlmScoreFunction::DEFAULT_HIGH;
    if (input.arguments.size() == 4) {
        low = getIntegerLiteral(input.arguments[2], input.expressionBinder, input.context,
            "llm_score", "low");
        high = getIntegerLiteral(input.arguments[3], input.expressionBinder, input.context,
            "llm_score", "high");
    }
    if (low >= high) {
        throw BinderException("llm_score: the scale must have low < high, got " +
                              std::to_string(low) + " and " + std::to_string(high) + ".");
    }
    auto scoredPrompt = promptText + " Answer with an integer {score INT64} from " +
                        std::to_string(low) + " to " + std::to_string(high) + ", where " +
                        std::to_string(low) + " is the least and " + std::to_string(high) +
                        " is the most.";
    // The score is the only output: a prompt with {name TYPE} placeholders of its own is a
    // mistake.
    if (llm::LlmPromptTemplate::parse(scoredPrompt).outputs.size() != 1) {
        throw BinderException("llm_score: the prompt must not contain {name TYPE} outputs; the "
                              "score is the output. Write what to rate and the {{...}} inputs.");
    }
    auto result =
        bindLlm(input, llm::resolveModelConfig(input.context, input.expressionBinder, model),
            scoredPrompt);
    setScoreRange(result, low, high);
    return result;
}

std::shared_ptr<Expression> rewriteLlmConfigured(const RewriteFunctionBindInput& input) {
    auto configJson = getStringLiteral(input.arguments[0], input.context, "llm", "configuration");
    auto promptText = getStringLiteral(input.arguments[1], input.context, "llm", "prompt");
    return bindLlm(input, llm::LlmModelConfig::fromJson(configJson), promptText);
}

std::shared_ptr<Expression> rewriteLlmAgg(const RewriteFunctionBindInput& input) {
    auto* context = input.context;
    auto* expressionBinder = input.expressionBinder;
    auto model = getStringLiteral(input.arguments[1], context, "llm_agg", "model");
    auto promptText = getStringLiteral(input.arguments[2], context, "llm_agg", "prompt");
    auto prompt = llm::LlmPromptTemplate::parse(promptText);
    if (!prompt.inputs.empty()) {
        throw BinderException("llm_agg: the prompt must not contain {{...}} inputs; the values to "
                              "aggregate are passed as the first argument.");
    }
    auto config = llm::resolveModelConfig(context, expressionBinder, model);
    expression_vector children;
    children.push_back(
        expressionBinder->createLiteralExpression(Value::createValue(config.toJson())));
    children.push_back(expressionBinder->createLiteralExpression(Value::createValue(promptText)));
    children.push_back(bindCollect(context, input.arguments[0]));
    auto result =
        expressionBinder->bindScalarFunctionExpression(children, LlmAggCallFunction::name);
    shareRuntime(*expressionBinder, context, result, config.toJson(), prompt,
        llm::LlmTaskKind::AGGREGATE);
    return result;
}

// The shared part of the graph aggregates' rewrites: checks the model, the prompt and the optional
// list of properties (arguments from modelIdx on) and binds the call on the group's graph.
std::shared_ptr<Expression> bindGraphAgg(const RewriteFunctionBindInput& input,
    llm::LlmTaskKind kind, std::shared_ptr<Expression> graph, size_t modelIdx,
    const char* callFunctionName) {
    auto* context = input.context;
    auto* expressionBinder = input.expressionBinder;
    const std::string functionName = llm::taskKindInfo(kind).functionName;
    auto model = getStringLiteral(input.arguments[modelIdx], context, functionName, "model");
    auto promptText =
        getStringLiteral(input.arguments[modelIdx + 1], context, functionName, "prompt");
    auto prompt = llm::LlmPromptTemplate::parse(promptText);
    if (!prompt.inputs.empty()) {
        throw BinderException(functionName +
                              ": the prompt must not contain {{...}} inputs; what to aggregate is "
                              "passed in the first argument(s). To send only some properties, "
                              "list their names in a last argument, such as ['name'].");
    }
    if (input.arguments.size() > modelIdx + 2) {
        auto& properties = input.arguments[modelIdx + 2];
        auto& type = properties->getDataType();
        auto childID = type.getLogicalTypeID() == LogicalTypeID::LIST ?
                           ListType::getChildType(type).getLogicalTypeID() :
                           LogicalTypeID::ANY;
        if (type.getLogicalTypeID() != LogicalTypeID::LIST ||
            (childID != LogicalTypeID::STRING && childID != LogicalTypeID::ANY)) {
            throw BinderException(functionName +
                                  ": the properties argument must be a list of property names, "
                                  "such as ['name'], not " +
                                  type.toString() + ".");
        }
        graph = expressionBinder->bindScalarFunctionExpression(
            expression_vector{std::move(graph), properties}, LlmSubgraphKeepFunction::name);
    }
    auto config = llm::resolveModelConfig(context, expressionBinder, model);
    expression_vector children;
    children.push_back(
        expressionBinder->createLiteralExpression(Value::createValue(config.toJson())));
    children.push_back(expressionBinder->createLiteralExpression(Value::createValue(promptText)));
    children.push_back(std::move(graph));
    auto result = expressionBinder->bindScalarFunctionExpression(children, callFunctionName);
    shareRuntime(*expressionBinder, context, result, config.toJson(), prompt, kind);
    return result;
}

// llm_sg_agg(node, rel, model, prompt[, properties]) and llm_sg_agg(node, model, prompt[,
// properties]) -> _llm_sg_agg_call(config, prompt, subgraph(collect(node), collect(rel))).
std::shared_ptr<Expression> rewriteLlmSgAgg(const RewriteFunctionBindInput& input) {
    auto* context = input.context;
    auto* expressionBinder = input.expressionBinder;
    const bool hasRel =
        input.arguments[1]->getDataType().getLogicalTypeID() == LogicalTypeID::REL;
    auto nodes = bindCollect(context, input.arguments[0]);
    auto graph = hasRel ? expressionBinder->bindScalarFunctionExpression(
                              expression_vector{nodes, bindCollect(context, input.arguments[1])},
                              SubgraphFunction::name) :
                          expressionBinder->bindScalarFunctionExpression(expression_vector{nodes},
                              LlmNodeGraphFunction::name);
    return bindGraphAgg(input, llm::LlmTaskKind::SUBGRAPH_AGGREGATE, std::move(graph),
        hasRel ? 2 : 1, LlmSgAggCallFunction::name);
}

// llm_path_agg(path, model, prompt[, properties]) ->
// _llm_path_agg_call(config, prompt, _llm_path_graph(collect(path))).
std::shared_ptr<Expression> rewriteLlmPathAgg(const RewriteFunctionBindInput& input) {
    auto& path = input.arguments[0];
    if (path->expressionType == ExpressionType::PATTERN) {
        // A recursive relationship variable lists only the nodes between its relationships, so
        // the relationships at both ends would have no endpoint to refer to.
        throw BinderException("llm_path_agg: " + path->toString() +
                              " is a relationship variable. Name the path, as in MATCH p = "
                              "(a)-[*1..3]->(b), and pass p.");
    }
    auto graph = input.expressionBinder->bindScalarFunctionExpression(
        expression_vector{bindCollect(input.context, path)}, LlmPathGraphFunction::name);
    return bindGraphAgg(input, llm::LlmTaskKind::PATH_AGGREGATE, std::move(graph), 1,
        LlmPathAggCallFunction::name);
}

struct LlmCallBindData final : FunctionBindData {
    std::shared_ptr<llm::LlmRuntime> runtime;
    // The scale of an llm_score() call: its INT64 answers are clamped to [low, high].
    std::optional<std::pair<int64_t, int64_t>> scoreRange;

    LlmCallBindData(std::vector<LogicalType> paramTypes, LogicalType resultType,
        std::shared_ptr<llm::LlmRuntime> runtime,
        std::optional<std::pair<int64_t, int64_t>> scoreRange = std::nullopt)
        : FunctionBindData{std::move(paramTypes), std::move(resultType)},
          runtime{std::move(runtime)}, scoreRange{scoreRange} {}

    // Every evaluator copy (one per thread) shares the runtime, hence its cache.
    std::unique_ptr<FunctionBindData> copy() const override {
        return std::make_unique<LlmCallBindData>(LogicalType::copy(paramTypes), resultType.copy(),
            runtime, scoreRange);
    }

    std::vector<std::pair<std::string, uint64_t>> getProfileCounters() const override {
        auto& usage = runtime->getUsage();
        return {{"calls", usage.calls.load()}, {"input_rows", usage.inputRows.load()},
            {"rows_sent", usage.llmRows.load()}, {"stored_hits", usage.storedHits.load()},
            {"failed_rows", usage.failedRows.load()},
            {"prompt_tokens", usage.promptTokens.load()},
            {"completion_tokens", usage.completionTokens.load()},
            {"request_images", usage.requestImages.load()},
            {"wait_ms", runtime->getWaitMicros() / 1000}};
    }
};

void setScoreRange(const std::shared_ptr<Expression>& expression, int64_t low, int64_t high) {
    DASSERT(expression->expressionType == ExpressionType::FUNCTION);
    auto bindData = expression->constCast<ScalarFunctionExpression>().getBindData();
    static_cast<LlmCallBindData*>(bindData)->scoreRange = std::make_pair(low, high);
}

void shareRuntime(ExpressionBinder& expressionBinder, main::ClientContext* context,
    const std::shared_ptr<Expression>& expression, const std::string& configJson,
    const llm::LlmPromptTemplate& prompt, llm::LlmTaskKind kind) {
    if (!context->getClientConfig()->llmShareCache ||
        expression->expressionType != ExpressionType::FUNCTION) {
        return;
    }
    // The same question: same model configuration, same prompt up to variable names (inputs are
    // numbered by first use), same output types and same input types.
    std::string key = std::string("llm|") + llm::taskKindInfo(kind).key + "|" + configJson + "|" +
                      prompt.canonicalInstruction;
    for (auto& output : prompt.outputs) {
        key += "|" + output.name + ":" + output.type.toString();
    }
    for (auto i = 2u; i < expression->getNumChildren(); ++i) {
        key += "|" + expression->getChild(i)->getDataType().toString();
    }
    auto bindData = expression->constCast<ScalarFunctionExpression>().getBindData();
    auto& runtime = static_cast<LlmCallBindData*>(bindData)->runtime;
    auto& shared = expressionBinder.getSharedFunctionState();
    auto it = shared.find(key);
    if (it == shared.end()) {
        shared.emplace(key, runtime);
    } else {
        runtime = std::static_pointer_cast<llm::LlmRuntime>(it->second);
    }
}

std::unique_ptr<FunctionBindData> bindLlmCall(const ScalarBindFuncInput& input,
    llm::LlmTaskKind kind) {
    const std::string functionName = llm::taskKindInfo(kind).functionName;
    if (input.arguments.size() < 2) {
        throw BinderException(functionName + ": missing model configuration or prompt.");
    }
    auto config = llm::LlmModelConfig::fromJson(
        getStringLiteral(input.arguments[0], input.context, functionName, "model configuration"));
    config.loadApiKey();
    auto prompt = llm::LlmPromptTemplate::parse(
        getStringLiteral(input.arguments[1], input.context, functionName, "prompt"));
    if (kind != llm::LlmTaskKind::ROW) {
        // The single input of an aggregate: the group's values, subgraph or merged paths.
        prompt.inputs = {llm::taskKindInfo(kind).inputName};
        prompt.inputNames = {llm::taskKindInfo(kind).inputName};
        prompt.imageInputs = {false};
    }
    if (input.arguments.size() - 2 != prompt.inputs.size()) {
        throw BinderException(functionName + ": expected " + std::to_string(prompt.inputs.size()) +
                              " input(s) for the prompt placeholders.");
    }
    std::vector<LogicalType> paramTypes;
    for (auto& argument : input.arguments) {
        paramTypes.push_back(argument->getDataType().copy());
    }
    auto resultType = prompt.getResultType();
    auto runtime = std::make_shared<llm::LlmRuntime>(std::move(config), std::move(prompt), kind);
    if (input.context->getClientConfig()->llmPersistentCache) {
        runtime->setAnswerStore(input.context->getDatabase()->getLlmAnswerStore(),
            input.context->getClientConfig()->llmAnswerMaxAge);
    }
    return std::make_unique<LlmCallBindData>(std::move(paramTypes), std::move(resultType),
        std::move(runtime));
}

} // namespace

std::shared_ptr<llm::LlmRuntime> LlmCallFunction::getRuntime(const FunctionBindData* bindData) {
    auto llmBindData = dynamic_cast<const LlmCallBindData*>(bindData);
    return llmBindData == nullptr ? nullptr : llmBindData->runtime;
}

std::optional<std::pair<int64_t, int64_t>> LlmCallFunction::getScoreRange(
    const Expression& expression) {
    if (expression.expressionType != ExpressionType::FUNCTION) {
        return std::nullopt;
    }
    auto functionExpression = dynamic_cast<const ScalarFunctionExpression*>(&expression);
    if (functionExpression == nullptr) {
        return std::nullopt;
    }
    auto llmBindData = dynamic_cast<const LlmCallBindData*>(functionExpression->getBindData());
    return llmBindData == nullptr ? std::nullopt : llmBindData->scoreRange;
}

namespace {

// Reads the serialized template inputs (parameters 2..n) of one row. Returns false if any input
// is NULL, in which case the row is not sent to the model and its result is NULL. An image input
// ({{x, IMAGE}}) is read into `images` and serialized as its hash.
bool readRow(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::function<sel_t(size_t)>& getPos, std::vector<std::string>& row,
    llm::LlmRuntime& runtime, llm::LlmImages& images) {
    const bool graphAggregate = llm::isGraphAggregate(runtime.getKind());
    for (auto p = 2u; p < params.size(); ++p) {
        auto pos = getPos(p);
        if (params[p]->isNull(pos)) {
            return false;
        }
        if (runtime.getPrompt().isImageInput(p - 2)) {
            if (llm::LlmNullInputProbe::isActive()) {
                // Only whether the row has a NULL input is asked: no need to read the image.
                row.emplace_back();
            } else if (params[p]->dataType.getLogicalTypeID() == LogicalTypeID::BLOB) {
                row.push_back(runtime.imageInput(
                    params[p]->getValue<blob_t>(pos).value.getAsString(), true /* isBytes */,
                    images));
            } else {
                row.push_back(runtime.imageInput(
                    params[p]->getValue<string_t>(pos).getAsString(), false /* isBytes */,
                    images));
            }
            continue;
        }
        auto value = params[p]->getAsValue(pos);
        // The graph of llm_sg_agg and llm_path_agg has a serialization of its own.
        auto json = graphAggregate && llm::isSubgraphType(value->getDataType()) ?
                        llm::graphAggregateToJson(*value) :
                        llm::valueToJson(*value);
        if (json == "null") {
            return false;
        }
        row.push_back(std::move(json));
    }
    return true;
}

void execLlmCall(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* dataPtr) {
    auto& bindData = *reinterpret_cast<LlmCallBindData*>(dataPtr);
    auto& runtime = *bindData.runtime;
    result.resetAuxiliaryBuffer();
    std::vector<std::vector<std::string>> rows;
    std::vector<sel_t> rowPositions;
    llm::LlmImages images;
    for (sel_t i = 0; i < resultSelVector->getSelSize(); ++i) {
        auto resultPos = (*resultSelVector)[i];
        std::vector<std::string> row;
        auto getPos = [&](size_t p) {
            return (*paramSelVectors[p])[params[p]->state->isFlat() ? 0 : i];
        };
        if (!readRow(params, getPos, row, runtime, images)) {
            result.setNull(resultPos, true);
            continue;
        }
        rows.push_back(std::move(row));
        rowPositions.push_back(resultPos);
    }
    if (llm::LlmNullInputProbe::isActive()) {
        // Only which rows are NULL for want of an input is asked for.
        for (auto pos : rowPositions) {
            result.setNull(pos, false);
        }
        return;
    }
    auto values = runtime.resolve(rows, &images);
    for (auto k = 0u; k < values.size(); ++k) {
        auto pos = rowPositions[k];
        if (values[k]->isNull()) {
            result.setNull(pos, true);
        } else {
            result.setNull(pos, false);
            result.copyFromValue(pos, *values[k]);
            if (bindData.scoreRange.has_value()) {
                // A model may answer outside the scale it was given; the early stop of
                // ORDER BY llm_score(...) LIMIT k relies on no score beating the best one.
                auto [low, high] = *bindData.scoreRange;
                result.setValue<int64_t>(pos, std::clamp(result.getValue<int64_t>(pos), low, high));
            }
        }
    }
}

// Filter fast path. Keeps the positions whose answer is true; rows with NULL inputs or NULL
// answers are dropped.
bool selectLlmCall(const std::vector<std::shared_ptr<ValueVector>>& params,
    SelectionVector& selVector, void* dataPtr) {
    auto& runtime = *reinterpret_cast<LlmCallBindData*>(dataPtr)->runtime;
    ValueVector* driver = nullptr;
    for (auto p = 2u; p < params.size(); ++p) {
        if (!params[p]->state->isFlat()) {
            driver = params[p].get();
            break;
        }
    }
    // Copy the candidate positions first: selVector may alias the driver's selection vector.
    std::vector<sel_t> positions;
    if (driver != nullptr) {
        driver->state->getSelVector().forEach([&](auto pos) { positions.push_back(pos); });
    } else {
        positions.push_back(0);
    }
    std::vector<std::vector<std::string>> rows;
    std::vector<size_t> rowIndices;
    llm::LlmImages images;
    for (auto k = 0u; k < positions.size(); ++k) {
        std::vector<std::string> row;
        auto getPos = [&](size_t p) {
            return params[p]->state->isFlat() ? params[p]->state->getSelVector()[0] : positions[k];
        };
        if (readRow(params, getPos, row, runtime, images)) {
            rows.push_back(std::move(row));
            rowIndices.push_back(k);
        }
    }
    auto values = runtime.resolve(rows, &images);
    std::vector<bool> isSelected(positions.size(), false);
    for (auto j = 0u; j < values.size(); ++j) {
        auto& value = *values[j];
        isSelected[rowIndices[j]] = !value.isNull() &&
                                    value.getDataType().getLogicalTypeID() == LogicalTypeID::BOOL &&
                                    value.getValue<bool>();
    }
    if (driver == nullptr) {
        return isSelected[0];
    }
    auto buffer = selVector.getMutableBuffer();
    sel_t numSelected = 0;
    for (auto k = 0u; k < positions.size(); ++k) {
        if (isSelected[k]) {
            buffer[numSelected++] = positions[k];
        }
    }
    selVector.setSelSize(numSelected);
    return numSelected > 0;
}

std::unique_ptr<ScalarFunction> makeCallFunction(const char* name, llm::LlmTaskKind kind) {
    auto function =
        std::make_unique<ScalarFunction>(name, std::vector<LogicalTypeID>{LogicalTypeID::ANY},
            LogicalTypeID::ANY, execLlmCall, selectLlmCall);
    function->bindFunc = [kind](
                             const ScalarBindFuncInput& input) { return bindLlmCall(input, kind); };
    function->isVarLength = true;
    function->isExpensive = true;
    return function;
}

} // namespace

namespace llm {

LlmModelConfig resolveModelConfig(main::ClientContext* context, ExpressionBinder* expressionBinder,
    const std::string& model) {
    LlmModelConfig config;
    config.model = model;
    config.baseURL = context->getCurrentSetting("llm_base_url").getValue<std::string>();
    config.batchSize = getUintSetting(context, "llm_batch_size");
    config.numThreads = getUintSetting(context, "llm_threads");
    config.maxCalls = getUintSetting(context, "llm_max_calls");
    config.timeoutMS = getUintSetting(context, "llm_timeout_ms");
    config.batchOrder = context->getCurrentSetting("llm_batch_order").getValue<std::string>();
    config.sharedContext = context->getCurrentSetting("llm_shared_context").getValue<bool>();
    config.batchTokens = getUintSetting(context, "llm_batch_tokens");
    config.batchImages = getUintSetting(context, "llm_batch_images");
    config.planTimeoutMS = getUintSetting(context, "llm_plan_timeout_ms");
    if (expressionBinder != nullptr) {
        auto transaction = transaction::Transaction::Get(*context);
        auto catalog = catalog::Catalog::Get(*context);
        for (auto& candidate : {model, StringUtils::getUpper(model)}) {
            if (!catalog->containsMacro(transaction, candidate)) {
                continue;
            }
            auto macro = catalog->getScalarMacroFunction(transaction, candidate);
            if (macro->getNumArgs() != 0) {
                throw BinderException(
                    "llm: macro " + model + " must take no arguments to be used as a model.");
            }
            auto bound = expressionBinder->bindExpression(*macro->expression);
            auto value =
                evaluator::ExpressionEvaluatorUtils::evaluateConstantExpression(bound, context);
            applyModelValue(config, value, model);
            break;
        }
    }
    if (config.model.empty()) {
        throw BinderException("llm: the model must not be empty.");
    }
    return config;
}

} // namespace llm

function_set LlmFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRING, LogicalTypeID::STRING}, rewriteLlm));
    return functionSet;
}

function_set LlmScoreFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRING, LogicalTypeID::STRING},
        rewriteLlmScore));
    functionSet.push_back(std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRING, LogicalTypeID::STRING,
            LogicalTypeID::INT64, LogicalTypeID::INT64},
        rewriteLlmScore));
    return functionSet;
}

function_set LlmConfiguredFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRING, LogicalTypeID::STRING},
        rewriteLlmConfigured));
    return functionSet;
}

function_set LlmAggFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::ANY, LogicalTypeID::STRING,
            LogicalTypeID::STRING},
        rewriteLlmAgg));
    return functionSet;
}

function_set LlmSgAggFunction::getFunctionSet() {
    function_set functionSet;
    using ids = std::vector<LogicalTypeID>;
    for (auto& parameterTypeIDs :
        {ids{LogicalTypeID::NODE, LogicalTypeID::REL, LogicalTypeID::STRING, LogicalTypeID::STRING},
            ids{LogicalTypeID::NODE, LogicalTypeID::REL, LogicalTypeID::STRING,
                LogicalTypeID::STRING, LogicalTypeID::LIST},
            ids{LogicalTypeID::NODE, LogicalTypeID::STRING, LogicalTypeID::STRING},
            ids{LogicalTypeID::NODE, LogicalTypeID::STRING, LogicalTypeID::STRING,
                LogicalTypeID::LIST}}) {
        functionSet.push_back(
            std::make_unique<RewriteFunction>(name, parameterTypeIDs, rewriteLlmSgAgg));
    }
    return functionSet;
}

function_set LlmPathAggFunction::getFunctionSet() {
    function_set functionSet;
    using ids = std::vector<LogicalTypeID>;
    for (auto& parameterTypeIDs :
        {ids{LogicalTypeID::RECURSIVE_REL, LogicalTypeID::STRING, LogicalTypeID::STRING},
            ids{LogicalTypeID::RECURSIVE_REL, LogicalTypeID::STRING, LogicalTypeID::STRING,
                LogicalTypeID::LIST}}) {
        functionSet.push_back(
            std::make_unique<RewriteFunction>(name, parameterTypeIDs, rewriteLlmPathAgg));
    }
    return functionSet;
}

function_set LlmSgAggCallFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(makeCallFunction(name, llm::LlmTaskKind::SUBGRAPH_AGGREGATE));
    return functionSet;
}

function_set LlmPathAggCallFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(makeCallFunction(name, llm::LlmTaskKind::PATH_AGGREGATE));
    return functionSet;
}

function_set LlmCallFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(makeCallFunction(name, llm::LlmTaskKind::ROW));
    return functionSet;
}

function_set LlmAggCallFunction::getFunctionSet() {
    function_set functionSet;
    functionSet.push_back(makeCallFunction(name, llm::LlmTaskKind::AGGREGATE));
    return functionSet;
}

} // namespace function
} // namespace lbug
