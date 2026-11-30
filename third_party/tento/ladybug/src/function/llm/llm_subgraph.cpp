#include <algorithm>
#include <functional>
#include <map>
#include <set>

#include "common/assert.h"
#include "common/exception/binder.h"
#include "common/types/value/nested.h"
#include "common/types/value/node.h"
#include "common/types/value/recursive_rel.h"
#include "common/types/value/rel.h"
#include "function/llm/llm_functions.h"
#include "function/scalar_function.h"

using namespace lbug::common;

namespace lbug {
namespace function {

namespace {

using id_key_t = std::pair<table_id_t, offset_t>;

id_key_t idKey(const Value* idValue) {
    auto id = idValue->getValue<internalID_t>();
    return {id.tableID, id.offset};
}

bool isListOf(const LogicalType& type, LogicalTypeID childID) {
    return type.getLogicalTypeID() == LogicalTypeID::LIST &&
           ListType::getChildType(type).getLogicalTypeID() == childID;
}

LogicalType subgraphType(const LogicalType& nodesType, const LogicalType& relsType) {
    std::vector<StructField> fields;
    fields.emplace_back(llm::SUBGRAPH_NODES, nodesType.copy());
    fields.emplace_back(llm::SUBGRAPH_RELS, relsType.copy());
    return LogicalType::STRUCT(std::move(fields));
}

void appendChildren(const Value& list, std::vector<const Value*>& values) {
    for (auto i = 0u; i < NestedVal::getChildrenSize(&list); ++i) {
        auto child = NestedVal::getChildVal(&list, i);
        if (!child->isNull()) {
            values.push_back(child);
        }
    }
}

// The induced subgraph of the nodes: nodes and relationships deduplicated and sorted by internal
// id, keeping only the relationships whose endpoints are among the nodes.
std::unique_ptr<Value> makeSubgraph(const LogicalType& type, const std::vector<const Value*>& nodes,
    const std::vector<const Value*>& rels) {
    std::map<id_key_t, const Value*> nodeByID;
    for (auto node : nodes) {
        nodeByID.emplace(idKey(NodeVal::getNodeIDVal(node)), node);
    }
    std::map<id_key_t, const Value*> relByID;
    for (auto rel : rels) {
        if (nodeByID.contains(idKey(RelVal::getSrcNodeIDVal(rel))) &&
            nodeByID.contains(idKey(RelVal::getDstNodeIDVal(rel)))) {
            relByID.emplace(idKey(RelVal::getIDVal(rel)), rel);
        }
    }
    std::vector<std::unique_ptr<Value>> nodeValues;
    for (auto& [id, node] : nodeByID) {
        nodeValues.push_back(node->copy());
    }
    std::vector<std::unique_ptr<Value>> relValues;
    for (auto& [id, rel] : relByID) {
        relValues.push_back(rel->copy());
    }
    std::vector<std::unique_ptr<Value>> children;
    children.push_back(
        std::make_unique<Value>(StructType::getFieldType(type, 0).copy(), std::move(nodeValues)));
    children.push_back(
        std::make_unique<Value>(StructType::getFieldType(type, 1).copy(), std::move(relValues)));
    return std::make_unique<Value>(type.copy(), std::move(children));
}

// The paths merged into one subgraph in path order (llm_path_agg). The paths are sorted by the
// internal ids of their nodes and relationships, so that the same set of paths gives the same input
// however the group was collected, and that paths with a common start follow each other. Then
// every node and relationship is listed once, where a path first visits it. For the reply chains
// under a post this is the thread in depth-first order.
std::unique_ptr<Value> makePathGraph(const LogicalType& type, std::vector<const Value*> paths) {
    auto elements = [](const Value* list) {
        std::vector<const Value*> values;
        appendChildren(*list, values);
        return values;
    };
    struct OrderedPath {
        std::vector<id_key_t> key;
        std::vector<const Value*> nodes;
        std::vector<const Value*> rels;
    };
    std::vector<OrderedPath> ordered;
    for (auto path : paths) {
        OrderedPath entry;
        entry.nodes = elements(RecursiveRelVal::getNodes(path));
        entry.rels = elements(RecursiveRelVal::getRels(path));
        for (auto i = 0u; i < std::max(entry.nodes.size(), entry.rels.size()); ++i) {
            if (i < entry.nodes.size()) {
                entry.key.push_back(idKey(NodeVal::getNodeIDVal(entry.nodes[i])));
            }
            if (i < entry.rels.size()) {
                entry.key.push_back(idKey(RelVal::getIDVal(entry.rels[i])));
            }
        }
        ordered.push_back(std::move(entry));
    }
    std::sort(ordered.begin(), ordered.end(),
        [](const OrderedPath& a, const OrderedPath& b) { return a.key < b.key; });
    std::set<id_key_t> seenNodes, seenRels;
    std::vector<std::unique_ptr<Value>> nodeValues, relValues;
    for (auto& path : ordered) {
        for (auto i = 0u; i < std::max(path.nodes.size(), path.rels.size()); ++i) {
            if (i < path.nodes.size() &&
                seenNodes.insert(idKey(NodeVal::getNodeIDVal(path.nodes[i]))).second) {
                nodeValues.push_back(path.nodes[i]->copy());
            }
            if (i < path.rels.size() &&
                seenRels.insert(idKey(RelVal::getIDVal(path.rels[i]))).second) {
                relValues.push_back(path.rels[i]->copy());
            }
        }
    }
    std::vector<std::unique_ptr<Value>> children;
    children.push_back(
        std::make_unique<Value>(StructType::getFieldType(type, 0).copy(), std::move(nodeValues)));
    children.push_back(
        std::make_unique<Value>(StructType::getFieldType(type, 1).copy(), std::move(relValues)));
    return std::make_unique<Value>(type.copy(), std::move(children));
}

std::unique_ptr<FunctionBindData> bindNodesRels(const ScalarBindFuncInput& input) {
    auto& nodesType = input.arguments[0]->getDataType();
    auto& relsType = input.arguments[1]->getDataType();
    if (!isListOf(nodesType, LogicalTypeID::NODE)) {
        throw BinderException("subgraph: the first argument must be a list of nodes, not " +
                              nodesType.toString() + ".");
    }
    if (!isListOf(relsType, LogicalTypeID::REL)) {
        throw BinderException("subgraph: the second argument must be a list of relationships, "
                              "not " +
                              relsType.toString() + ".");
    }
    std::vector<LogicalType> paramTypes;
    paramTypes.push_back(nodesType.copy());
    paramTypes.push_back(relsType.copy());
    return std::make_unique<FunctionBindData>(std::move(paramTypes),
        subgraphType(nodesType, relsType));
}

std::unique_ptr<FunctionBindData> bindPaths(const ScalarBindFuncInput& input) {
    auto& pathsType = input.arguments[0]->getDataType();
    if (!isListOf(pathsType, LogicalTypeID::RECURSIVE_REL)) {
        throw BinderException("subgraph: the argument must be a list of paths, or a list of nodes "
                              "and a list of relationships, not " +
                              pathsType.toString() + ".");
    }
    auto& pathType = ListType::getChildType(pathsType);
    std::vector<LogicalType> paramTypes;
    paramTypes.push_back(pathsType.copy());
    return std::make_unique<FunctionBindData>(std::move(paramTypes),
        subgraphType(StructType::getFieldType(pathType, 0), StructType::getFieldType(pathType, 1)));
}

using row_builder_t = std::function<std::unique_ptr<Value>(const std::vector<const Value*>&)>;

// Evaluates the function row by row: NULL when the first argument is NULL, otherwise the value
// that build makes from the arguments (NULL arguments after the first as nullptr).
void execRows(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, const row_builder_t& build) {
    result.resetAuxiliaryBuffer();
    for (sel_t i = 0; i < resultSelVector->getSelSize(); ++i) {
        auto resultPos = (*resultSelVector)[i];
        std::vector<std::unique_ptr<Value>> args;
        for (auto p = 0u; p < params.size(); ++p) {
            auto pos = (*paramSelVectors[p])[params[p]->state->isFlat() ? 0 : i];
            args.push_back(params[p]->isNull(pos) ? nullptr : params[p]->getAsValue(pos));
        }
        if (args[0] == nullptr) {
            result.setNull(resultPos, true);
            continue;
        }
        std::vector<const Value*> argPtrs;
        for (auto& arg : args) {
            argPtrs.push_back(arg.get());
        }
        result.setNull(resultPos, false);
        result.copyFromValue(resultPos, *build(argPtrs));
    }
}

void execNodesRels(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* /*dataPtr*/) {
    execRows(params, paramSelVectors, result, resultSelVector, [&](const auto& args) {
        std::vector<const Value*> nodes, rels;
        appendChildren(*args[0], nodes);
        // A NULL list of relationships is an empty one: collect() over an OPTIONAL MATCH that
        // found no relationship gives NULL.
        if (args[1] != nullptr) {
            appendChildren(*args[1], rels);
        }
        return makeSubgraph(result.dataType, nodes, rels);
    });
}

void execPaths(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* /*dataPtr*/) {
    execRows(params, paramSelVectors, result, resultSelVector, [&](const auto& args) {
        std::vector<const Value*> paths, nodes, rels;
        appendChildren(*args[0], paths);
        for (auto path : paths) {
            appendChildren(*RecursiveRelVal::getNodes(path), nodes);
            appendChildren(*RecursiveRelVal::getRels(path), rels);
        }
        return makeSubgraph(result.dataType, nodes, rels);
    });
}

// The node set of llm_sg_agg(n, model, prompt): a subgraph without relationships. Its list of
// relationships is always empty, so its element type does not matter.
std::unique_ptr<FunctionBindData> bindNodes(const ScalarBindFuncInput& input) {
    auto& nodesType = input.arguments[0]->getDataType();
    DASSERT(isListOf(nodesType, LogicalTypeID::NODE));
    std::vector<LogicalType> paramTypes;
    paramTypes.push_back(nodesType.copy());
    return std::make_unique<FunctionBindData>(std::move(paramTypes),
        subgraphType(nodesType, LogicalType::LIST(LogicalType::INT64())));
}

void execNodes(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* /*dataPtr*/) {
    execRows(params, paramSelVectors, result, resultSelVector, [&](const auto& args) {
        std::vector<const Value*> nodes;
        appendChildren(*args[0], nodes);
        return makeSubgraph(result.dataType, nodes, {});
    });
}

void execPathGraph(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* /*dataPtr*/) {
    execRows(params, paramSelVectors, result, resultSelVector, [&](const auto& args) {
        std::vector<const Value*> paths;
        appendChildren(*args[0], paths);
        return makePathGraph(result.dataType, std::move(paths));
    });
}

std::unique_ptr<FunctionBindData> bindKeep(const ScalarBindFuncInput& input) {
    auto& subgraph = input.arguments[0]->getDataType();
    DASSERT(llm::isSubgraphType(subgraph));
    std::vector<StructField> fields;
    fields.emplace_back(llm::SUBGRAPH_NODES, StructType::getFieldType(subgraph, 0).copy());
    fields.emplace_back(llm::SUBGRAPH_RELS, StructType::getFieldType(subgraph, 1).copy());
    fields.emplace_back(llm::SUBGRAPH_KEEP, LogicalType::LIST(LogicalType::STRING()));
    std::vector<LogicalType> paramTypes;
    paramTypes.push_back(subgraph.copy());
    paramTypes.push_back(LogicalType::LIST(LogicalType::STRING()));
    return std::make_unique<FunctionBindData>(std::move(paramTypes),
        LogicalType::STRUCT(std::move(fields)));
}

void execKeep(const std::vector<std::shared_ptr<ValueVector>>& params,
    const std::vector<SelectionVector*>& paramSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* /*dataPtr*/) {
    execRows(params, paramSelVectors, result, resultSelVector, [&](const auto& args) {
        std::vector<std::unique_ptr<Value>> children;
        children.push_back(NestedVal::getChildVal(args[0], 0)->copy());
        children.push_back(NestedVal::getChildVal(args[0], 1)->copy());
        children.push_back(
            args[1] == nullptr ?
                Value::createNullValue(StructType::getFieldType(result.dataType, 2)).copy() :
                args[1]->copy());
        return std::make_unique<Value>(result.dataType.copy(), std::move(children));
    });
}

} // namespace

function_set SubgraphFunction::getFunctionSet() {
    function_set functionSet;
    auto nodesRels = std::make_unique<ScalarFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::LIST, LogicalTypeID::LIST}, LogicalTypeID::STRUCT,
        execNodesRels);
    nodesRels->bindFunc = bindNodesRels;
    functionSet.push_back(std::move(nodesRels));
    auto paths = std::make_unique<ScalarFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::LIST}, LogicalTypeID::STRUCT, execPaths);
    paths->bindFunc = bindPaths;
    functionSet.push_back(std::move(paths));
    return functionSet;
}

function_set LlmSubgraphKeepFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<ScalarFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRUCT, LogicalTypeID::LIST},
        LogicalTypeID::STRUCT, execKeep);
    function->bindFunc = bindKeep;
    functionSet.push_back(std::move(function));
    return functionSet;
}

function_set LlmNodeGraphFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<ScalarFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::LIST}, LogicalTypeID::STRUCT, execNodes);
    function->bindFunc = bindNodes;
    functionSet.push_back(std::move(function));
    return functionSet;
}

function_set LlmPathGraphFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<ScalarFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::LIST}, LogicalTypeID::STRUCT, execPathGraph);
    function->bindFunc = bindPaths;
    functionSet.push_back(std::move(function));
    return functionSet;
}

} // namespace function
} // namespace lbug
