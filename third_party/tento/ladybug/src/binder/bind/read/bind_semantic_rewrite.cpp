#include "binder/binder.h"
#include "binder/expression/literal_expression.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression/scalar_function_expression.h"
#include "binder/expression_visitor.h"
#include "binder/query/query_graph.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/index_catalog_entry.h"
#include "catalog/catalog_entry/table_catalog_entry.h"
#include "common/exception/exception.h"
#include "common/string_utils.h"
#include "common/types/value/nested.h"
#include "function/gds/rec_joins.h"
#include "function/llm/llm_functions.h"
#include "function/llm/llm_rewrite.h"
#include "main/client_context.h"
#include "parser/expression/parsed_function_expression.h"
#include "parser/expression/parsed_lambda_expression.h"
#include "parser/expression/parsed_literal_expression.h"
#include "parser/expression/parsed_variable_expression.h"
#include "parser/parser.h"
#include "parser/query/regular_query.h"
#include "storage/storage_manager.h"
#include "storage/table/table.h"
#include "transaction/transaction.h"
#include <format>

using namespace lbug::common;
using namespace lbug::parser;
using namespace lbug::function;

namespace lbug {
namespace binder {

namespace {

// Names given to pattern variables inside the rewritten prompts; the model sees them as input
// names.
constexpr const char* PATH_START = "path_start";
constexpr const char* PATH_END = "path_end";
constexpr const char* PATH_NODE = "path_node";
constexpr const char* PATH_EDGE = "path_edge";
constexpr const char* PATH_REL = "path_rel";

// The llm() call of a predicate WHERE llm(...) whose prompt has a single BOOLEAN output.
const ScalarFunctionExpression* asBooleanLlmCall(const Expression& expr) {
    if (expr.expressionType != ExpressionType::FUNCTION ||
        expr.getDataType().getLogicalTypeID() != LogicalTypeID::BOOL) {
        return nullptr;
    }
    auto& call = expr.constCast<ScalarFunctionExpression>();
    if (call.getFunction().name != LlmCallFunction::name || call.getNumChildren() < 3) {
        return nullptr;
    }
    return &call;
}

std::string literalString(const Expression& expr) {
    return expr.constCast<LiteralExpression>().getValue().getValue<std::string>();
}

std::unique_ptr<ParsedExpression> parsedLiteral(const std::string& text) {
    return std::make_unique<ParsedLiteralExpression>(Value(text), text);
}

// llm() with the configuration of the original call.
std::unique_ptr<ParsedExpression> parsedLlm(const std::string& configJson,
    const std::string& prompt) {
    return std::make_unique<ParsedFunctionExpression>(LlmConfiguredFunction::name,
        parsedLiteral(configJson), parsedLiteral(prompt), prompt);
}

std::string condition(const std::string& question, const std::string& input) {
    return question + " {{" + input + "}} {yes BOOLEAN}";
}

std::string describeProperties(const NodeOrRelExpression& pattern) {
    std::string result;
    for (auto& property : pattern.getPropertyExpressions()) {
        auto& propertyExpr = property->constCast<PropertyExpression>();
        auto name = propertyExpr.getPropertyName();
        if (propertyExpr.isInternalID() || name.starts_with("_")) {
            continue;
        }
        result += (result.empty() ? "" : ", ") + name + " " + property->getDataType().toString();
    }
    return result.empty() ? "no properties" : "properties " + result;
}

std::string describeLabels(const NodeOrRelExpression& pattern) {
    std::string result;
    for (auto entry : pattern.getEntries()) {
        result += (result.empty() ? "" : " or ") + entry->getName();
    }
    return result;
}

std::string describeNode(const NodeExpression& node) {
    return "a node with label " + describeLabels(node) + " and " + describeProperties(node);
}

std::vector<std::string> relPropertyNames(const RelExpression& rel) {
    std::vector<std::string> result;
    for (auto& property : rel.getPropertyExpressions()) {
        auto& propertyExpr = property->constCast<PropertyExpression>();
        auto name = propertyExpr.getPropertyName();
        if (!propertyExpr.isInternalID() && !name.starts_with("_")) {
            result.push_back(name);
        }
    }
    return result;
}

std::string describeInput(const std::string& placeholder, const Expression& input) {
    if (input.expressionType == ExpressionType::PATTERN &&
        input.getDataType().getLogicalTypeID() == LogicalTypeID::NODE) {
        return "`" + placeholder + "` (" + describeNode(input.constCast<NodeExpression>()) + ")";
    }
    return "`" + placeholder + "` (" + input.getDataType().toString() + ")";
}

// The query graph of the pattern a node belongs to, or -1.
int64_t queryGraphOf(const QueryGraphCollection& collection, const std::string& nodeName) {
    for (auto i = 0u; i < collection.getNumQueryGraphs(); ++i) {
        if (collection.getQueryGraph(i)->containsQueryNode(nodeName)) {
            return i;
        }
    }
    return -1;
}

// How a planner question describes input i of a prompt; join decomposition and the kNN check use
// the same words.
std::string describeJoinInput(const function::llm::LlmPromptTemplate& prompt, size_t i,
    const Expression& input) {
    return prompt.isImageInput(i) ?
               "`" + prompt.inputNames[i] + "` (an image; the model sees the picture itself)" :
               describeInput(prompt.inputs[i], input);
}

// A literal in Cypher syntax, or nullopt for a type this does not write.
std::optional<std::string> cypherLiteral(const Value& value) {
    if (value.isNull()) {
        return "NULL";
    }
    switch (value.getDataType().getLogicalTypeID()) {
    case LogicalTypeID::BOOL:
        return value.getValue<bool>() ? "true" : "false";
    case LogicalTypeID::INT64:
    case LogicalTypeID::INT32:
    case LogicalTypeID::INT16:
    case LogicalTypeID::INT8:
    case LogicalTypeID::UINT64:
    case LogicalTypeID::UINT32:
    case LogicalTypeID::UINT16:
    case LogicalTypeID::UINT8:
    case LogicalTypeID::DOUBLE:
    case LogicalTypeID::FLOAT:
        return value.toString();
    case LogicalTypeID::STRING: {
        std::string result = "'";
        for (auto c : value.getValue<std::string>()) {
            if (c == '\\' || c == '\'') {
                result += '\\';
            }
            result += c;
        }
        return result + "'";
    }
    case LogicalTypeID::LIST: {
        std::string result = "[";
        for (auto i = 0u; i < NestedVal::getChildrenSize(&value); ++i) {
            auto child = cypherLiteral(*NestedVal::getChildVal(&value, i));
            if (!child) {
                return std::nullopt;
            }
            result += (i == 0 ? "" : ", ") + *child;
        }
        return result + "]";
    }
    default:
        return std::nullopt;
    }
}

// A cheap condition on one node, written back as Cypher with the node called `alias`, for the
// filter query of a kNN search (2026-11-15). Covers what conditions of a WHERE on one node
// usually hold (properties, literals, comparisons, AND / OR / NOT, IS NULL, IN, scalar functions
// such as size()); nullopt for anything else, which is then applied after the search only.
std::optional<std::string> cypherOf(const Expression& expr, const std::string& nodeName,
    const std::string& alias) {
    auto join = [&](const std::string& separator) -> std::optional<std::string> {
        std::string result;
        for (auto i = 0u; i < expr.getNumChildren(); ++i) {
            auto child = cypherOf(*expr.getChild(i), nodeName, alias);
            if (!child) {
                return std::nullopt;
            }
            result += (i == 0 ? "" : separator) + *child;
        }
        return result;
    };
    auto infix = [&](const std::string& op) -> std::optional<std::string> {
        auto inner = join(" " + op + " ");
        return inner ? std::optional<std::string>("(" + *inner + ")") : std::nullopt;
    };
    switch (expr.expressionType) {
    case ExpressionType::PROPERTY: {
        auto& property = expr.constCast<PropertyExpression>();
        if (property.getVariableName() != nodeName || property.isInternalID()) {
            return std::nullopt;
        }
        return alias + ".`" + property.getPropertyName() + "`";
    }
    case ExpressionType::LITERAL:
        return cypherLiteral(expr.constCast<LiteralExpression>().getValue());
    case ExpressionType::EQUALS:
        return infix("=");
    case ExpressionType::NOT_EQUALS:
        return infix("<>");
    case ExpressionType::GREATER_THAN:
        return infix(">");
    case ExpressionType::GREATER_THAN_EQUALS:
        return infix(">=");
    case ExpressionType::LESS_THAN:
        return infix("<");
    case ExpressionType::LESS_THAN_EQUALS:
        return infix("<=");
    case ExpressionType::AND:
        return infix("AND");
    case ExpressionType::OR:
        return infix("OR");
    case ExpressionType::XOR:
        return infix("XOR");
    case ExpressionType::NOT: {
        auto inner = join("");
        return inner ? std::optional<std::string>("(NOT " + *inner + ")") : std::nullopt;
    }
    case ExpressionType::IS_NULL:
    case ExpressionType::IS_NOT_NULL: {
        auto inner = join("");
        return inner ? std::optional<std::string>(
                           "(" + *inner +
                           (expr.expressionType == ExpressionType::IS_NULL ? " IS NULL)" :
                                                                             " IS NOT NULL)")) :
                       std::nullopt;
    }
    case ExpressionType::FUNCTION: {
        auto name = expr.constCast<ScalarFunctionExpression>().getFunction().name;
        if (name.starts_with("CAST") || ExpressionVisitor::isExpensive(expr)) {
            return std::nullopt;
        }
        if (name == "LIST_CONTAINS" && expr.getNumChildren() == 2) {
            auto list = cypherOf(*expr.getChild(0), nodeName, alias);
            auto item = cypherOf(*expr.getChild(1), nodeName, alias);
            return list && item ? std::optional<std::string>("(" + *item + " IN " + *list + ")") :
                                  std::nullopt;
        }
        auto args = join(", ");
        if (!args) {
            return std::nullopt;
        }
        return name == "LIST_CREATION" ? "[" + *args + "]" : name + "(" + *args + ")";
    }
    default:
        return std::nullopt;
    }
}

// Whether expr is the identity of a node: the node itself, its internal id or its primary key.
bool isIdentityOf(const Expression& expr, const NodeExpression& node) {
    if (expr.expressionType == ExpressionType::PATTERN) {
        return expr.getUniqueName() == node.getUniqueName();
    }
    if (expr.expressionType != ExpressionType::PROPERTY) {
        return false;
    }
    auto& property = expr.constCast<PropertyExpression>();
    return property.getVariableName() == node.getUniqueName() &&
           (property.isInternalID() || property.isPrimaryKey(node.getEntry(0)->getTableID()));
}

// Whether a conjunct of the WHERE says a <> b for the two nodes (a <> b, id(a) <> id(b), or the
// same primary key on both sides).
bool excludesEqualNodes(const std::shared_ptr<Expression>& where, const NodeExpression& a,
    const NodeExpression& b) {
    for (auto& conjunct : where->splitOnAND()) {
        if (conjunct->expressionType != ExpressionType::NOT_EQUALS ||
            conjunct->getNumChildren() != 2) {
            continue;
        }
        auto& left = *conjunct->getChild(0);
        auto& right = *conjunct->getChild(1);
        if ((isIdentityOf(left, a) && isIdentityOf(right, b)) ||
            (isIdentityOf(left, b) && isIdentityOf(right, a))) {
            return true;
        }
    }
    return false;
}

// A Cypher string literal (double quotes) holding text, for a parameter of a generated call.
std::string cypherString(const std::string& text) {
    std::string result = "\"";
    for (auto c : text) {
        if (c == '\\' || c == '"') {
            result += '\\';
        }
        result += c;
    }
    return result + "\"";
}

} // namespace

std::shared_ptr<Expression> Binder::bindWithAliases(const ParsedExpression& parsedExpression,
    const std::vector<std::pair<std::string, std::shared_ptr<Expression>>>& aliases) {
    auto prevScope = saveScope();
    for (auto& [name, expr] : aliases) {
        addToScope(name, expr);
    }
    std::shared_ptr<Expression> result;
    try {
        result = expressionBinder.bindExpression(parsedExpression);
    } catch (...) {
        restoreScope(std::move(prevScope));
        throw;
    }
    restoreScope(std::move(prevScope));
    return result;
}

// WHERE llm('... {{p}} ...') for p = (a)-[f*l..u]->(b): asks the model whether the question can be
// split into conditions on a, on b, on every (or some) intermediate node and on every
// relationship. If so, the conditions on a and b, and the "some intermediate node" condition,
// replace the predicate in WHERE, while the "every intermediate node" and "every relationship"
// conditions become node and relationship predicates of f, which the path search judges only for
// the nodes and edges it reaches (M3 phase 2).
std::shared_ptr<Expression> Binder::tryDecomposePathPredicate(const Expression& predicate) {
    auto call = asBooleanLlmCall(predicate);
    if (call == nullptr || call->getNumChildren() != 3) {
        return nullptr;
    }
    auto path = call->getChild(2);
    if (path->expressionType != ExpressionType::PATH || path->getNumChildren() != 3 ||
        !ExpressionUtil::isNodePattern(*path->getChild(0)) ||
        !ExpressionUtil::isRecursiveRelPattern(*path->getChild(1)) ||
        !ExpressionUtil::isNodePattern(*path->getChild(2))) {
        return nullptr;
    }
    auto start = path->getChild(0);
    auto end = path->getChild(2);
    auto recursiveRel = std::static_pointer_cast<RelExpression>(path->getChild(1));
    auto recursiveInfo = recursiveRel->getRecursiveInfoUnsafe();
    for (auto name : {PATH_START, PATH_END, PATH_NODE, PATH_EDGE, PATH_REL}) {
        if (scope.contains(name)) {
            return nullptr;
        }
    }
    auto configJson = literalString(*call->getChild(0));
    auto prompt = function::llm::LlmPromptTemplate::parse(literalString(*call->getChild(1)));
    if (prompt.hasImageInputs()) {
        return nullptr;
    }
    auto& bindData = *recursiveInfo->bindData;
    auto description = "`" + prompt.inputNames[0] + "` is a path with " +
                       std::to_string(bindData.lowerBound) + " to " +
                       std::to_string(bindData.upperBound) +
                       " relationships, serialized as an alternating JSON list of nodes and "
                       "relationships. Its start node is " +
                       describeNode(start->constCast<NodeExpression>()) +
                       "; its intermediate nodes are " +
                       describeNode(*recursiveInfo->node) + "; its end node is " +
                       describeNode(end->constCast<NodeExpression>()) +
                       "; its relationships have type " + describeLabels(*recursiveInfo->rel) +
                       " and " + describeProperties(*recursiveInfo->rel) + ".";
    auto decomposition = function::llm::decomposePathPredicate(
        function::llm::LlmModelConfig::fromJson(configJson), prompt.instruction, description);
    if (!decomposition) {
        return nullptr;
    }
    auto relProperties = relPropertyNames(*recursiveInfo->rel);
    if (!decomposition->edges.empty() && relProperties.empty()) {
        // A relationship without properties gives the model nothing to judge.
        return nullptr;
    }
    // Bind every new predicate before changing anything, so that a failure leaves the query as
    // written.
    expression_vector whereParts;
    std::shared_ptr<Expression> nodePredicate, relPredicate;
    try {
        if (!decomposition->start.empty()) {
            whereParts.push_back(bindWithAliases(
                *parsedLlm(configJson, condition(decomposition->start, PATH_START)),
                {{PATH_START, start}}));
        }
        if (!decomposition->end.empty()) {
            whereParts.push_back(
                bindWithAliases(*parsedLlm(configJson, condition(decomposition->end, PATH_END)),
                    {{PATH_END, end}}));
        }
        if (!decomposition->intermediate.empty() && !decomposition->intermediateAny) {
            nodePredicate = bindWithAliases(
                *parsedLlm(configJson, condition(decomposition->intermediate, PATH_NODE)),
                {{PATH_NODE, recursiveInfo->node}});
        }
        if (!decomposition->intermediate.empty() && decomposition->intermediateAny) {
            // any(path_node IN nodes(path_rel) WHERE llm(... {{path_node}} ...))
            auto nodes = std::make_unique<ParsedFunctionExpression>("NODES",
                std::make_unique<ParsedVariableExpression>(PATH_REL, PATH_REL),
                std::string("nodes(") + PATH_REL + ")");
            auto lambda = std::make_unique<ParsedLambdaExpression>(
                std::vector<std::string>{PATH_NODE},
                parsedLlm(configJson, condition(decomposition->intermediate, PATH_NODE)),
                PATH_NODE);
            auto any = ParsedFunctionExpression("ANY", std::move(nodes), std::move(lambda), "ANY");
            whereParts.push_back(bindWithAliases(any, {{PATH_REL, recursiveRel}}));
        }
        if (!decomposition->edges.empty()) {
            std::string projection;
            for (auto& name : relProperties) {
                projection += (projection.empty() ? "." : ", .") + name;
            }
            relPredicate = bindWithAliases(*parsedLlm(configJson,
                                               condition(decomposition->edges,
                                                   std::string(PATH_EDGE) + " {" + projection +
                                                       "}")),
                {{PATH_EDGE, recursiveInfo->rel}});
        }
    } catch (Exception&) {
        return nullptr;
    }
    if (nodePredicate != nullptr) {
        recursiveInfo->nodePredicate = expressionBinder.combineBooleanExpressions(
            ExpressionType::AND, recursiveInfo->nodePredicate, nodePredicate);
    }
    if (relPredicate != nullptr) {
        recursiveInfo->relPredicate = expressionBinder.combineBooleanExpressions(
            ExpressionType::AND, recursiveInfo->relPredicate, relPredicate);
        // The search scans with the predicate of the graph entry, which binding filled in before.
        for (auto& relInfo : bindData.graphEntry.relInfos) {
            relInfo.predicate = recursiveInfo->relPredicate;
        }
    }
    std::shared_ptr<Expression> result = nullptr;
    for (auto& part : whereParts) {
        result = expressionBinder.combineBooleanExpressions(ExpressionType::AND, result, part);
    }
    return result != nullptr ? result :
                               expressionBinder.createLiteralExpression(Value::createValue(true));
}

// Whether a relationship of the pattern joins the two nodes directly.
static bool directlyJoined(const QueryGraph& queryGraph, const std::string& a,
    const std::string& b) {
    for (auto& rel : queryGraph.getQueryRels()) {
        auto src = rel->getSrcNodeName(), dst = rel->getDstNodeName();
        if ((src == a && dst == b) || (src == b && dst == a)) {
            return true;
        }
    }
    return false;
}

// WHERE llm('... {{a.x}} ... {{b.y}} ...') for pattern nodes a and b: asks the model whether the
// question amounts to comparing a value extracted from a alone with one extracted from b alone.
// If so, the predicate becomes lower(llm(extract from a)) = lower(llm(extract from b)), which asks
// the model once per distinct a and once per distinct b instead of once per pair (the calls of one
// llm expression share a cache), and which the optimizer turns into a hash join on the extracted
// values when a and b are in different patterns of the MATCH.
//
// 2026-11-16 (SemBench Movie's pairs of reviews of one film): also
// - a difference, lower(...) <> lower(...), when the answer is yes exactly when the two values
//   differ ("one review is positive and the other negative") and the values form a closed list;
//   no hash join then, but still one call per distinct node instead of one per pair;
// - a closed list that a row may fall outside ("other": a mixed review is in no pair of "both
//   positive or both negative"); each side's answer then counts only if it is in the list (NULL
//   otherwise), as for a difference always;
// - two nodes of one pattern that no relationship joins directly, e.g. two reviews of one film,
//   (r1)-[:REVIEWS]->(m)<-[:REVIEWS]-(r2): through a third node the pairs grow as the product of
//   its fan-outs (65,024 pairs of 256 reviews). Along one relationship there are about as many
//   pairs as nodes on its larger side (a review has one film), so splitting would save little and
//   cost a planner question; those predicates are left as they are.
std::shared_ptr<Expression> Binder::tryDecomposeJoinPredicate(const Expression& predicate,
    const QueryGraphCollection& queryGraphCollection) {
    auto call = asBooleanLlmCall(predicate);
    if (call == nullptr) {
        return nullptr;
    }
    auto prompt = function::llm::LlmPromptTemplate::parse(literalString(*call->getChild(1)));
    // An image input ({{x, IMAGE}}) stays an image in the extraction prompts (2026-11-15).
    if (prompt.inputs.size() < 2) {
        return nullptr;
    }
    // Every input must depend on one pattern node; there must be two such nodes, in different
    // patterns of the MATCH or not joined directly in one.
    std::vector<std::string> variables;
    std::vector<std::string> inputVariable;
    for (auto i = 0u; i < prompt.inputs.size(); ++i) {
        auto collector = DependentVarNameCollector();
        collector.visit(call->getChild(2 + i));
        auto names = collector.getVarNames();
        if (names.size() != 1) {
            return nullptr;
        }
        auto name = *names.begin();
        inputVariable.push_back(name);
        if (std::find(variables.begin(), variables.end(), name) == variables.end()) {
            variables.push_back(name);
        }
    }
    if (variables.size() != 2) {
        return nullptr;
    }
    auto leftGraph = queryGraphOf(queryGraphCollection, variables[0]);
    auto rightGraph = queryGraphOf(queryGraphCollection, variables[1]);
    if (leftGraph < 0 || rightGraph < 0 ||
        (leftGraph == rightGraph &&
            directlyJoined(*queryGraphCollection.getQueryGraph(leftGraph), variables[0],
                variables[1]))) {
        return nullptr;
    }
    std::string leftInputs, rightInputs, leftPlaceholders, rightPlaceholders;
    // The inputs of each side with the side's variable written as $ (e.g. "$.image,IMAGE"), and
    // whether both sides read the same properties of the same tables.
    std::string leftShape, rightShape;
    auto sameShape = true;
    for (auto i = 0u; i < prompt.inputs.size(); ++i) {
        auto described = describeJoinInput(prompt, i, *call->getChild(2 + i));
        auto placeholder = "{{" + prompt.inputs[i] + "}}";
        auto isLeft = inputVariable[i] == variables[0];
        auto node = queryGraphCollection.getQueryGraph(isLeft ? leftGraph : rightGraph)
                        ->getQueryNode(inputVariable[i]);
        auto reference = function::llm::LlmInputReference::parse(prompt.inputs[i]);
        const auto& name = node->getVariableName();
        if (reference && reference->base == name) {
            reference->base = "$";
        } else if (reference && reference->base.starts_with(name + ".")) {
            reference->base = "$" + reference->base.substr(name.size());
        } else {
            sameShape = false;
        }
        auto shape = reference ? reference->toString() + ";" : std::string();
        if (isLeft) {
            leftInputs += (leftInputs.empty() ? "" : ", ") + described;
            leftPlaceholders += " " + placeholder;
            leftShape += shape;
        } else {
            rightInputs += (rightInputs.empty() ? "" : ", ") + described;
            rightPlaceholders += " " + placeholder;
            rightShape += shape;
        }
    }
    auto tablesOf = [&](int64_t graph, const std::string& variable) {
        auto ids = queryGraphCollection.getQueryGraph(graph)->getQueryNode(variable)->getTableIDs();
        std::sort(ids.begin(), ids.end());
        return ids;
    };
    sameShape = sameShape && leftShape == rightShape &&
                tablesOf(leftGraph, variables[0]) == tablesOf(rightGraph, variables[1]);
    auto configJson = literalString(*call->getChild(0));
    auto decomposition = function::llm::decomposeJoinPredicate(
        function::llm::LlmModelConfig::fromJson(configJson), prompt.instruction, leftInputs,
        rightInputs, prompt.hasImageInputs());
    if (!decomposition) {
        return nullptr;
    }
    std::string values;
    for (auto& value : decomposition->values) {
        values += (values.empty() ? "" : "; ") + value;
    }
    auto valuesClause =
        values.empty() ? "" :
        decomposition->other ?
                         " Answer with the one of: " + values +
                             " that fits best, or none if none of them fits at all." :
                         " Answer with exactly one of: " + values + ".";
    auto extract = [&](const std::string& instruction, const std::string& placeholders) {
        return std::make_unique<ParsedFunctionExpression>("LOWER",
            parsedLlm(configJson,
                instruction + placeholders + valuesClause + " {value STRING}"),
            "LOWER");
    };
    // When both sides read the same properties of the same tables (a self-join such as "same
    // kind and colour"), both use the left instruction (2026-11-15). The model writes one
    // instruction per side, and two wordings may label the same picture differently: the two
    // extractions then disagree on equal inputs, and the same image is asked twice. With one
    // instruction the two calls are the same question up to variable names, so they share one
    // runtime (shareRuntime): each value is asked once and gets one answer on both sides.
    const auto& rightInstruction = sameShape ? decomposition->left : decomposition->right;
    // With a closed list that a row may fall outside (other), and always for a difference, each
    // side compares its value as one of the list, NULL when the answer is not in it:
    // list_extract([NULL, 'v1', ...], list_position(['v1', ...], value) + 1). An answer outside the
    // list ("none", "mixed", a stray spelling) then satisfies neither = nor <>, where as a string
    // it would differ from every listed value. (Not nullif(..., 0): it is rewritten into a CASE
    // that evaluates the llm() call twice.) Plain equality keeps comparing the strings.
    auto byList = decomposition->notEqual || decomposition->other;
    auto listOf = [&](bool leadingNull) {
        parsed_expr_vector items;
        if (leadingNull) {
            items.push_back(std::make_unique<ParsedLiteralExpression>(Value::createNullValue(),
                "NULL"));
        }
        for (auto& v : decomposition->values) {
            items.push_back(parsedLiteral(StringUtils::getLower(v)));
        }
        return std::make_unique<ParsedFunctionExpression>("", "LIST_CREATION", std::move(items),
            "LIST_CREATION", false, std::vector<std::string>{});
    };
    auto side = [&](std::unique_ptr<ParsedExpression> value) -> std::unique_ptr<ParsedExpression> {
        if (!byList) {
            return value;
        }
        auto position = std::make_unique<ParsedFunctionExpression>("LIST_POSITION",
            listOf(false), std::move(value), "LIST_POSITION");
        auto index = std::make_unique<ParsedFunctionExpression>("+", std::move(position),
            std::make_unique<ParsedLiteralExpression>(Value(static_cast<int64_t>(1)), "1"), "+");
        return std::make_unique<ParsedFunctionExpression>("LIST_EXTRACT", listOf(true),
            std::move(index), "LIST_EXTRACT");
    };
    auto comparison = ParsedExpression(
        decomposition->notEqual ? ExpressionType::NOT_EQUALS : ExpressionType::EQUALS,
        side(extract(decomposition->left, leftPlaceholders)),
        side(extract(rightInstruction, rightPlaceholders)), decomposition->notEqual ? "<>" : "=");
    try {
        return expressionBinder.bindExpression(comparison);
    } catch (Exception&) {
        return nullptr;
    }
}

// The only HNSW index of a table, or nullptr if it has none or several.
static catalog::IndexCatalogEntry* soleHnswIndex(const catalog::Catalog& catalog,
    const transaction::Transaction* transaction, table_id_t tableID) {
    catalog::IndexCatalogEntry* result = nullptr;
    for (auto* index : catalog.getIndexEntries(transaction, tableID)) {
        if (index->getIndexType() != "HNSW" || index->getPropertyIDs().size() != 1) {
            continue;
        }
        if (result != nullptr) {
            return nullptr;
        }
        result = index;
    }
    return result;
}

std::unique_ptr<BoundReadingClause> Binder::tryKnnJoinCandidates(
    const BoundGraphPattern& boundGraphPattern, const BinderScope& scopeBefore) {
    static constexpr const char* KNN_JOIN = "VECTOR_KNN_JOIN";
    const auto k = clientContext->getClientConfig()->semanticJoinKnn;
    if (k == 0 || boundGraphPattern.where == nullptr) {
        return nullptr;
    }
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto catalog = catalog::Catalog::Get(*clientContext);
    if (!catalog->containsFunction(transaction, KNN_JOIN)) {
        return nullptr; // The vector extension is not loaded.
    }
    auto& collection = boundGraphPattern.queryGraphCollection;
    // Only a MATCH of two lone nodes, which the call can replace.
    if (collection.getNumQueryGraphs() != 2) {
        return nullptr;
    }
    for (auto i = 0u; i < 2; ++i) {
        auto queryGraph = collection.getQueryGraph(i);
        if (queryGraph->getNumQueryNodes() != 1 || queryGraph->getNumQueryRels() != 0) {
            return nullptr;
        }
    }
    for (auto& conjunct : boundGraphPattern.where->splitOnAND()) {
        auto call = asBooleanLlmCall(*conjunct);
        if (call == nullptr || call->getNumChildren() < 4) {
            continue;
        }
        // As for join decomposition: every input depends on one of two pattern nodes, which are
        // in different patterns of the MATCH.
        std::vector<std::string> variables;
        bool qualifies = true;
        for (auto i = 2u; i < call->getNumChildren() && qualifies; ++i) {
            auto collector = DependentVarNameCollector();
            collector.visit(call->getChild(i));
            auto names = collector.getVarNames();
            qualifies = names.size() == 1;
            if (qualifies &&
                std::find(variables.begin(), variables.end(), *names.begin()) == variables.end()) {
                variables.push_back(*names.begin());
            }
        }
        if (!qualifies || variables.size() != 2) {
            continue;
        }
        auto graphs = std::array{queryGraphOf(collection, variables[0]),
            queryGraphOf(collection, variables[1])};
        if (graphs[0] < 0 || graphs[1] < 0 || graphs[0] == graphs[1]) {
            continue;
        }
        std::array<std::shared_ptr<NodeExpression>, 2> nodes;
        std::array<catalog::IndexCatalogEntry*, 2> indexes{};
        std::array<uint64_t, 2> numRows{};
        for (auto j = 0u; j < 2; ++j) {
            nodes[j] = collection.getQueryGraph(graphs[j])->getQueryNode(variables[j]);
            // A node of one table that this MATCH introduces (the call yields it).
            if (nodes[j]->getNumEntries() != 1 || nodes[j]->getVariableName().empty() ||
                scopeBefore.contains(nodes[j]->getVariableName())) {
                qualifies = false;
                break;
            }
            auto tableID = nodes[j]->getEntry(0)->getTableID();
            indexes[j] = soleHnswIndex(*catalog, transaction, tableID);
            if (indexes[j] == nullptr) {
                qualifies = false;
                break;
            }
            numRows[j] = storage::StorageManager::Get(*clientContext)
                             ->getTable(tableID)
                             ->getNumTotalRows(transaction);
        }
        if (!qualifies) {
            continue;
        }
        auto propertyOf = [&](size_t j) -> const PropertyDefinition& {
            return nodes[j]->getEntry(0)->getProperty(indexes[j]->getPropertyIDs()[0]);
        };
        // Vectors of the same type: taken to be in the same space (the same embedding model).
        if (propertyOf(0).getType() != propertyOf(1).getType()) {
            continue;
        }
        // Whether kNN candidates suit this semantic predicate (2026-11-15). The structure allows
        // them for any predicate on the two nodes, but the k nearest pairs hold most answers only
        // when the predicate judges how well two contents match as a whole ("fits", "looks
        // alike"); for an attribute read off each side ("the same brand") they missed half or
        // more, while every pair would have been judged without the setting. One planner
        // question, cached per process like join decomposition; no answer means every pair.
        if (clientContext->getClientConfig()->semanticJoinKnnCheck) {
            auto prompt =
                function::llm::LlmPromptTemplate::parse(literalString(*call->getChild(1)));
            if (prompt.inputs.size() + 2 != call->getNumChildren()) {
                continue;
            }
            std::array<std::string, 2> inputsOf;
            for (auto i = 0u; i < prompt.inputs.size(); ++i) {
                auto collector = DependentVarNameCollector();
                collector.visit(call->getChild(2 + i));
                auto side = *collector.getVarNames().begin() == variables[0] ? 0u : 1u;
                inputsOf[side] += (inputsOf[side].empty() ? "" : ", ") +
                                  describeJoinInput(prompt, i, *call->getChild(2 + i));
            }
            if (!function::llm::knnCandidatesSuitable(
                    function::llm::LlmModelConfig::fromJson(literalString(*call->getChild(0))),
                    prompt.instruction, inputsOf[0], inputsOf[1], prompt.hasImageInputs())) {
                continue;
            }
        }
        // The source: the side that the WHERE filters with conditions of its own (no llm()),
        // since only its nodes that pass them keep their candidates; with both or neither, the
        // smaller table (one search per node).
        std::array<bool, 2> filtered{};
        for (auto& other : boundGraphPattern.where->splitOnAND()) {
            if (ExpressionVisitor::isExpensive(*other)) {
                continue;
            }
            auto collector = DependentVarNameCollector();
            collector.visit(other);
            auto names = collector.getVarNames();
            for (auto j = 0u; j < 2; ++j) {
                filtered[j] = filtered[j] || (names.size() == 1 && names.contains(variables[j]));
            }
        }
        const auto src = filtered[0] != filtered[1] ? (filtered[0] ? 0u : 1u) :
                         numRows[0] <= numRows[1] ? 0u :
                                                    1u;
        const auto dst = 1u - src;
        // A self-join (2026-11-15): a node is its own nearest neighbour. When the WHERE rules the
        // pair (a, a) out (a <> b, id(a) <> id(b), a.key <> b.key), the search leaves the node
        // out and keeps k others. Otherwise (a, a) is a pair of the MATCH like any other: it stays
        // a candidate, and the search takes k + 1 so that each node still gets k others.
        const bool sameTable =
            nodes[0]->getEntry(0)->getTableID() == nodes[1]->getEntry(0)->getTableID();
        const bool excludeSelf =
            sameTable && excludesEqualNodes(boundGraphPattern.where, *nodes[0], *nodes[1]);
        const auto searchK = sameTable && !excludeSelf ? k + 1 : k;
        // The WHERE's cheap conditions on one side go into the search as a filter query of that
        // side (2026-11-15). Applied after the search, as before, they dropped candidates: the
        // nearest nodes of the whole table that fail them leave fewer than k per source (W23 at
        // k = 10 kept 45 of 350). Conditions that cannot be written back stay after the search.
        std::array<std::string, 2> filters;
        for (auto j = 0u; j < 2; ++j) {
            std::string conditions;
            for (auto& other : boundGraphPattern.where->splitOnAND()) {
                if (ExpressionVisitor::isExpensive(*other)) {
                    continue;
                }
                auto collector = DependentVarNameCollector();
                collector.visit(other);
                auto names = collector.getVarNames();
                if (names.size() != 1 || !names.contains(variables[j])) {
                    continue;
                }
                if (auto text = cypherOf(*other, nodes[j]->getUniqueName(), "n")) {
                    conditions += (conditions.empty() ? "" : " AND ") + *text;
                }
            }
            if (!conditions.empty()) {
                filters[j] = std::format("MATCH (n:`{}`) WHERE {} RETURN n",
                    nodes[j]->getEntry(0)->getName(), conditions);
            }
        }
        auto sourceFilter = filters[src];
        const auto& targetFilter = filters[dst];
        // One filter for one table: with different conditions on the two sides of a self-join,
        // the target's, which decides the candidates.
        if (sameTable && !targetFilter.empty() && sourceFilter != targetFilter) {
            sourceFilter.clear();
        }
        auto callQuery = [&](bool withFilters) {
            std::string options;
            if (sameTable) {
                options += std::format(", exclude_self := {}", excludeSelf ? "true" : "false");
            }
            if (withFilters && !sourceFilter.empty()) {
                options += ", source_filter := " + cypherString(sourceFilter);
            }
            if (withFilters && !targetFilter.empty()) {
                options += ", target_filter := " + cypherString(targetFilter);
            }
            return std::format(
                "CALL {}('{}', '{}', '{}', '{}', {}{}) YIELD src AS `{}`, dst AS `{}`, distance AS "
                "`_knn_distance_{}_{}` RETURN *",
                KNN_JOIN, nodes[src]->getEntry(0)->getName(), propertyOf(src).getName(),
                nodes[dst]->getEntry(0)->getName(), indexes[dst]->getIndexName(), searchK,
                options, nodes[src]->getVariableName(), nodes[dst]->getVariableName(),
                nodes[src]->getVariableName(), nodes[dst]->getVariableName());
        };
        // A filter that does not bind (a function written back under a name the parser does not
        // take) leaves its conditions after the search.
        for (auto withFilters : {true, false}) {
            try {
                auto statements = Parser::parseQuery(callQuery(withFilters));
                auto& regularQuery = statements[0]->constCast<RegularQuery>();
                return bindInQueryCall(*regularQuery.getSingleQuery(0)->getReadingClause(0));
            } catch (Exception&) {
                continue;
            }
        }
        return nullptr;
    }
    return nullptr;
}

void Binder::rewriteSemanticPredicates(BoundGraphPattern& boundGraphPattern) {
    auto config = clientContext->getClientConfig();
    if (boundGraphPattern.where == nullptr ||
        (!config->semanticPathDecomposition && !config->semanticJoinDecomposition) ||
        !ExpressionVisitor::isExpensive(*boundGraphPattern.where)) {
        return;
    }
    auto changed = false;
    std::shared_ptr<Expression> where = nullptr;
    for (auto& conjunct : boundGraphPattern.where->splitOnAND()) {
        std::shared_ptr<Expression> rewritten = nullptr;
        if (config->semanticPathDecomposition) {
            rewritten = tryDecomposePathPredicate(*conjunct);
        }
        if (rewritten == nullptr && config->semanticJoinDecomposition) {
            rewritten = tryDecomposeJoinPredicate(*conjunct,
                boundGraphPattern.queryGraphCollection);
        }
        changed |= rewritten != nullptr;
        auto part = rewritten != nullptr ? rewritten : conjunct;
        if (ExpressionUtil::isBoolLiteral(*part) && ExpressionUtil::getLiteralValue<bool>(*part)) {
            continue;
        }
        where = expressionBinder.combineBooleanExpressions(ExpressionType::AND, where, part);
    }
    if (changed) {
        boundGraphPattern.where = where;
    }
}

} // namespace binder
} // namespace lbug
