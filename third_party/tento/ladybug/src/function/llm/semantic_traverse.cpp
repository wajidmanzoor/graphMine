#include <algorithm>
#include <cctype>
#include <format>
#include <map>
#include <set>

#include "binder/binder.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression_binder.h"
#include "binder/expression_visitor.h"
#include "binder/query/reading_clause/bound_table_function_call.h"
#include "catalog/catalog_entry/node_table_catalog_entry.h"
#include "common/exception/binder.h"
#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "common/types/value/nested.h"
#include "expression_evaluator/expression_evaluator.h"
#include "expression_evaluator/expression_evaluator_utils.h"
#include "function/gds/gds.h"
#include "function/llm/llm_functions.h"
#include "function/llm/llm_runtime.h"
#include "function/table/bind_input.h"
#include "function/table/optional_params.h"
#include "function/table/table_function.h"
#include "parser/expression/parsed_function_expression.h"
#include "parser/expression/parsed_literal_expression.h"
#include "planner/operator/logical_plan.h"
#include "planner/planner.h"
#include "processor/execution_context.h"
#include "processor/expression_mapper.h"
#include "processor/operator/lazy_node_predicate.h"
#include "processor/operator/step_evaluator.h"
#include "processor/result/result_set_descriptor.h"
#include "storage/buffer_manager/memory_manager.h"
#include "storage/storage_manager.h"
#include "storage/table/node_table.h"
#include "transaction/transaction.h"

using namespace lbug::binder;
using namespace lbug::common;
using namespace lbug::processor;

namespace lbug {
namespace function {

// CALL semantic_traverse(graph, sources, model, prompt [, max_depth, width, direction,
// initial_state, source_table]) (G3 step 3): a search from the source nodes that carries a state
// written by the model. For each state (node, state text) and each edge of the node, the model
// reads the prompt with {{state}}, {{node}} (the node the edge reaches), {{rel}} (the edge, also
// start_node(rel), end_node(rel)) and {{source}}, and answers the new {state STRING} and whether
// to go on, {keep BOOLEAN}; a state listed in drop_states also ends the branch. States of the same source at the same node with the same text (case
// and spacing ignored) are merged, at most `width` per node, the first ones kept.

namespace {

struct MaxDepth {
    static constexpr const char* NAME = "max_depth";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 3;
    static void validate(int64_t value) {
        if (value < 1 || value > 32) {
            throw BinderException("semantic_traverse: max_depth must be between 1 and 32.");
        }
    }
};

struct Width {
    static constexpr const char* NAME = "width";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 4;
    static void validate(int64_t value) {
        if (value < 1) {
            throw BinderException("semantic_traverse: width must be a positive integer.");
        }
    }
};

struct Direction {
    static constexpr const char* NAME = "direction";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::STRING;
    static constexpr const char* DEFAULT_VALUE = "fwd";
    static void validate(std::string value) {
        auto lower = StringUtils::getLower(value);
        if (lower != "fwd" && lower != "bwd" && lower != "both") {
            throw BinderException("semantic_traverse: direction must be 'fwd', 'bwd' or 'both'.");
        }
    }
};

struct InitialState {
    static constexpr const char* NAME = "initial_state";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::STRING;
    static constexpr const char* DEFAULT_VALUE = "";
};

struct SourceTable {
    static constexpr const char* NAME = "source_table";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::STRING;
    static constexpr const char* DEFAULT_VALUE = "";
};

std::string normalizeState(const std::string& text);

struct TraverseOptionalParams final : public OptionalParams {
    // drop_states := [...]: states that end a branch (compared like merged states).
    std::shared_ptr<Expression> dropStatesParam;
    std::vector<std::string> dropStates;
    OptionalParam<MaxDepth> maxDepth;
    OptionalParam<Width> width;
    OptionalParam<Direction> direction;
    OptionalParam<InitialState> initialState;
    OptionalParam<SourceTable> sourceTable;

    TraverseOptionalParams() = default;

    explicit TraverseOptionalParams(const expression_vector& params) {
        for (auto& param : params) {
            auto name = StringUtils::getLower(param->getAlias());
            if (name == MaxDepth::NAME) {
                maxDepth = OptionalParam<MaxDepth>(param);
            } else if (name == Width::NAME) {
                width = OptionalParam<Width>(param);
            } else if (name == Direction::NAME) {
                direction = OptionalParam<Direction>(param);
            } else if (name == InitialState::NAME) {
                initialState = OptionalParam<InitialState>(param);
            } else if (name == SourceTable::NAME) {
                sourceTable = OptionalParam<SourceTable>(param);
            } else if (name == "drop_states") {
                dropStatesParam = param;
            } else {
                throw BinderException("semantic_traverse: unknown optional parameter " +
                                      param->getAlias() + ".");
            }
        }
    }

    void evaluateParams(main::ClientContext* context) override {
        maxDepth.evaluateParam(context);
        width.evaluateParam(context);
        direction.evaluateParam(context);
        initialState.evaluateParam(context);
        sourceTable.evaluateParam(context);
        dropStates.clear();
        if (dropStatesParam != nullptr) {
            auto value = evaluator::ExpressionEvaluatorUtils::evaluateConstantExpression(
                dropStatesParam, context);
            if (value.getDataType().getLogicalTypeID() != LogicalTypeID::LIST) {
                throw BinderException("semantic_traverse: drop_states must be a list of strings.");
            }
            for (auto i = 0u; i < NestedVal::getChildrenSize(&value); ++i) {
                auto child = NestedVal::getChildVal(&value, i);
                if (!child->isNull()) {
                    dropStates.push_back(normalizeState(child->toString()));
                }
            }
        }
    }

    std::unique_ptr<OptionalParams> copy() override {
        return std::make_unique<TraverseOptionalParams>(*this);
    }
};

struct TraverseBindData final : public GDSBindData {
    // The primary keys of the source nodes and their table.
    std::vector<Value> sourceKeys;
    catalog::TableCatalogEntry* sourceEntry = nullptr;
    // The variables the prompt can use, and the bound llm() call.
    std::shared_ptr<Expression> stateVar;
    std::shared_ptr<Expression> node;
    std::shared_ptr<Expression> source;
    std::shared_ptr<Expression> rel;
    std::shared_ptr<Expression> llmCall;
    bool usesSource = false;

    TraverseBindData(GDSBindData base) : GDSBindData{std::move(base)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<TraverseBindData>(*this);
    }
};

// Whether expr uses the variable itself, rather than only its properties.
bool usesItself(const Expression& expr, const Expression& variable) {
    if (expr.expressionType == ExpressionType::PATTERN &&
        expr.getUniqueName() == variable.getUniqueName()) {
        return true;
    }
    for (auto& child : expr.getChildren()) {
        if (usesItself(*child, variable)) {
            return true;
        }
    }
    return false;
}

std::unique_ptr<TableFuncBindData> bindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    if (!input->yieldVariables.empty()) {
        throw BinderException("semantic_traverse: YIELD is not supported; use RETURN with AS.");
    }
    auto graphName = input->getLiteralVal<std::string>(0);
    auto model = input->getLiteralVal<std::string>(2);
    auto prompt = input->getLiteralVal<std::string>(3);
    auto params = std::make_unique<TraverseOptionalParams>(input->optionalParamsLegacy);
    params->evaluateParams(context);
    auto graphEntry = GDSFunction::bindGraphEntry(*context, graphName);
    auto nodeEntries = graphEntry.getNodeEntries();
    std::vector<catalog::TableCatalogEntry*> relEntries;
    for (auto& relInfo : graphEntry.relInfos) {
        relEntries.push_back(relInfo.entry);
    }
    // The table of the sources.
    catalog::TableCatalogEntry* sourceEntry = nullptr;
    auto sourceTable = params->sourceTable.getParamVal();
    if (sourceTable.empty()) {
        if (nodeEntries.size() != 1) {
            throw BinderException("semantic_traverse: the graph has several node tables; name the "
                                  "table of the sources with source_table := '...'.");
        }
        sourceEntry = nodeEntries[0];
    } else {
        for (auto* entry : nodeEntries) {
            if (StringUtils::caseInsensitiveEquals(entry->getName(), sourceTable)) {
                sourceEntry = entry;
            }
        }
        if (sourceEntry == nullptr) {
            throw BinderException(
                "semantic_traverse: node table " + sourceTable + " is not in the graph.");
        }
    }
    // The sources: a list of primary keys of that table.
    auto pkType = sourceEntry->constCast<catalog::NodeTableCatalogEntry>()
                      .getPrimaryKeyDefinition()
                      .getType()
                      .copy();
    auto expressionBinder = input->binder->getExpressionBinder();
    auto keysExpr = expressionBinder->implicitCastIfNecessary(input->getParam(1),
        LogicalType::LIST(pkType.copy()));
    auto keys = evaluator::ExpressionEvaluatorUtils::evaluateConstantExpression(keysExpr, context);
    std::vector<Value> sourceKeys;
    for (auto i = 0u; i < NestedVal::getChildrenSize(&keys); ++i) {
        auto child = NestedVal::getChildVal(&keys, i);
        if (!child->isNull()) {
            sourceKeys.push_back(*child);
        }
    }
    if (sourceKeys.empty()) {
        throw BinderException("semantic_traverse: the second argument must be a non-empty list of "
                              "primary keys of the source nodes.");
    }
    // The prompt, bound in a scope of its own: {{state}}, {{node}}, {{rel}}, {{source}}.
    auto promptTemplate = llm::LlmPromptTemplate::parse(prompt);
    auto hasOutput = [&](const std::string& name, LogicalTypeID type) {
        for (auto& output : promptTemplate.outputs) {
            if (StringUtils::caseInsensitiveEquals(output.name, name)) {
                if (output.type.getLogicalTypeID() != type) {
                    throw BinderException(std::format(
                        "semantic_traverse: the output {{{}}} of the prompt must be {}.", name,
                        LogicalTypeUtils::toString(type)));
                }
                return true;
            }
        }
        return false;
    };
    if (!hasOutput("state", LogicalTypeID::STRING)) {
        throw BinderException("semantic_traverse: the prompt must have the output {state STRING}, "
                              "the new state (and may have {keep BOOLEAN}).");
    }
    hasOutput("keep", LogicalTypeID::BOOL);
    for (auto& output : promptTemplate.outputs) {
        if (!StringUtils::caseInsensitiveEquals(output.name, "state") &&
            !StringUtils::caseInsensitiveEquals(output.name, "keep")) {
            throw BinderException("semantic_traverse: the prompt's outputs can only be {state "
                                  "STRING} and {keep BOOLEAN}.");
        }
    }
    auto promptBinder = Binder(context);
    auto stateVar = promptBinder.createVariable("state", LogicalType::STRING());
    auto node = promptBinder.createQueryNode("node", nodeEntries);
    promptBinder.addToScope("node", node);
    auto source = promptBinder.createQueryNode("source", nodeEntries);
    promptBinder.addToScope("source", source);
    auto rel = promptBinder.createNonRecursiveQueryRel("rel", relEntries, nullptr /* srcNode */,
        nullptr /* dstNode */, RelDirectionType::SINGLE, {});
    promptBinder.addToScope("rel", rel);
    auto call = std::make_unique<parser::ParsedFunctionExpression>(LlmFunction::name,
        std::make_unique<parser::ParsedLiteralExpression>(Value(LogicalType::STRING(), model), "'" + model + "'"),
        std::make_unique<parser::ParsedLiteralExpression>(Value(LogicalType::STRING(), prompt), "'" + prompt + "'"),
        "llm(...)");
    auto llmCall = promptBinder.getExpressionBinder()->bindExpression(*call);
    if (usesItself(*llmCall, *rel)) {
        throw BinderException("semantic_traverse: pass the edge as {{rel, INC}} (with its "
                              "endpoints) or {{rel, EXC}}, or its properties.");
    }
    auto varNames = DependentVarNameCollector();
    varNames.visit(llmCall);
    // Outputs: the node reached, then the source (see getLogicalPlan), the depth and the state.
    auto nodeOutput = GDSFunction::bindNodeOutput(*input, nodeEntries, "node", 1);
    auto sourceOutput = GDSFunction::bindNodeOutput(*input, nodeEntries, "source", 0);
    expression_vector columns;
    columns.push_back(sourceOutput->constCast<NodeExpression>().getInternalID());
    columns.push_back(nodeOutput->constCast<NodeExpression>().getInternalID());
    columns.push_back(input->binder->createVariable("depth", LogicalType::INT64()));
    columns.push_back(input->binder->createVariable("state", LogicalType::STRING()));
    auto base = GDSBindData(std::move(columns), std::move(graphEntry),
        expression_vector{nodeOutput, sourceOutput});
    auto bindData = std::make_unique<TraverseBindData>(std::move(base));
    bindData->optionalParams = std::move(params);
    bindData->sourceKeys = std::move(sourceKeys);
    bindData->sourceEntry = sourceEntry;
    bindData->stateVar = stateVar;
    bindData->node = node;
    bindData->source = source;
    bindData->rel = rel;
    bindData->llmCall = llmCall;
    bindData->usesSource = varNames.getVarNames().contains(source->getUniqueName());
    return bindData;
}

// Lower case, single spaces, no surrounding spaces: the key under which states merge.
std::string normalizeState(const std::string& text) {
    std::string result;
    for (auto c : text) {
        if (std::isspace(static_cast<unsigned char>(c))) {
            if (!result.empty() && result.back() != ' ') {
                result += ' ';
            }
        } else {
            result += static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
    }
    while (!result.empty() && result.back() == ' ') {
        result.pop_back();
    }
    return result;
}

// Evaluates the bound llm() call for batches of steps (several vectors at a time, see
// processor::StepEvaluator).
class StepJudge {
public:
    struct Step : processor::StepEvaluator::Step {
        size_t stateIdx = 0;
    };
    struct Answer {
        bool valid = false;
        std::string state;
        bool keep = false;
    };

    StepJudge(main::ClientContext* context, const TraverseBindData& bindData)
        : evaluator{context, bindData.llmCall, bindData.stateVar, bindData.rel, bindData.node,
              bindData.source} {
        auto& type = bindData.llmCall->getDataType();
        if (type.getLogicalTypeID() == LogicalTypeID::STRUCT) {
            stateField = StructType::getFieldIdx(type, "state");
            keepField = StructType::getFieldIdx(type, "keep");
        }
    }

    const std::vector<std::string>& getScanProperties() const {
        return evaluator.getScanProperties();
    }

    // Answers for the steps, in order.
    std::vector<Answer> judge(const std::vector<Step*>& steps) {
        std::vector<const processor::StepEvaluator::Step*> pointers(steps.begin(), steps.end());
        auto values = evaluator.evaluate(pointers);
        std::vector<Answer> result;
        for (auto& value : values) {
            Answer answer;
            if (value != nullptr && !value->isNull()) {
                const Value* stateOut = value.get();
                const Value* keepOut = nullptr;
                if (stateField != INVALID_STRUCT_FIELD_IDX) {
                    stateOut = NestedVal::getChildVal(value.get(), stateField);
                    if (keepField != INVALID_STRUCT_FIELD_IDX) {
                        keepOut = NestedVal::getChildVal(value.get(), keepField);
                    }
                }
                if (!stateOut->isNull()) {
                    answer.valid = true;
                    answer.state = stateOut->getValue<std::string>();
                    answer.keep =
                        keepOut == nullptr || (!keepOut->isNull() && keepOut->getValue<bool>());
                }
            }
            result.push_back(std::move(answer));
        }
        return result;
    }

private:
    processor::StepEvaluator evaluator;
    struct_field_idx_t stateField = INVALID_STRUCT_FIELD_IDX;
    struct_field_idx_t keepField = INVALID_STRUCT_FIELD_IDX;
};

offset_t tableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto clientContext = input.context->clientContext;
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto mm = storage::MemoryManager::Get(*clientContext);
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = sharedState->graph.get();
    auto& bindData = *input.bindData->constPtrCast<TraverseBindData>();
    auto& params = bindData.optionalParams->constCast<TraverseOptionalParams>();
    auto maxDepth = params.maxDepth.getParamVal();
    auto width = static_cast<size_t>(params.width.getParamVal());
    auto directionName = StringUtils::getLower(params.direction.getParamVal());
    auto direction = directionName == "bwd"  ? ExtendDirection::BWD :
                     directionName == "both" ? ExtendDirection::BOTH :
                                               ExtendDirection::FWD;
    // The source nodes, by primary key.
    auto tableID = bindData.sourceEntry->getTableID();
    auto nodeTable = storage::StorageManager::Get(*clientContext)
                         ->getTable(tableID)
                         ->ptrCast<storage::NodeTable>();
    auto pkType = bindData.sourceEntry->constCast<catalog::NodeTableCatalogEntry>()
                      .getPrimaryKeyDefinition()
                      .getType()
                      .copy();
    auto keyVector = ValueVector(pkType.copy(), mm);
    keyVector.state = DataChunkState::getSingleValueDataChunkState();
    struct State {
        nodeID_t sourceID;
        nodeID_t nodeID;
        int64_t depth;
        std::string text;
    };
    std::vector<State> states;
    std::map<std::pair<nodeID_t, nodeID_t>, std::vector<std::string>> merged;
    std::set<nodeID_t> seenSources;
    for (auto& key : bindData.sourceKeys) {
        keyVector.copyFromValue(0, key);
        offset_t offset = 0;
        if (!nodeTable->lookupPK(transaction, &keyVector, 0, offset)) {
            throw RuntimeException("semantic_traverse: no " + bindData.sourceEntry->getName() +
                                   " node has the primary key " + key.toString() + ".");
        }
        auto sourceID = nodeID_t{offset, tableID};
        if (!seenSources.insert(sourceID).second) {
            continue;
        }
        auto text = params.initialState.getParamVal();
        states.push_back({sourceID, sourceID, 0, text});
        merged[{sourceID, sourceID}].push_back(normalizeState(text));
    }
    auto judge = StepJudge(clientContext, bindData);
    auto scans = EdgeScans(*graph, direction, judge.getScanProperties());
    // Answers by (state, edge, node reached[, source]), shared by all sources.
    std::map<std::tuple<std::string, relID_t, nodeID_t, nodeID_t>, StepJudge::Answer> answers;
    std::vector<size_t> frontier(states.size());
    for (auto i = 0u; i < frontier.size(); ++i) {
        frontier[i] = i;
    }
    for (int64_t depth = 1; depth <= maxDepth && !frontier.empty(); ++depth) {
        std::vector<std::unique_ptr<StepJudge::Step>> steps;
        for (auto stateIdx : frontier) {
            auto& state = states[stateIdx];
            scans.forEachEdge(state.nodeID, [&](auto nbrNodeIDs, auto propertyVectors, auto i,
                                                bool fwd) {
                auto step = std::make_unique<StepJudge::Step>();
                step->stateIdx = stateIdx;
                step->state = state.text;
                step->source = state.sourceID;
                step->node = nbrNodeIDs[i];
                step->relID = propertyVectors[0]->template getValue<relID_t>(i);
                step->src = fwd ? state.nodeID : nbrNodeIDs[i];
                step->dst = fwd ? nbrNodeIDs[i] : state.nodeID;
                for (auto k = 0u; k < judge.getScanProperties().size(); ++k) {
                    step->values.push_back(propertyVectors[k]->getAsValue(i));
                }
                steps.push_back(std::move(step));
            });
        }
        auto keyOf = [&](const StepJudge::Step& step) {
            return std::make_tuple(normalizeState(step.state), step.relID, step.node,
                bindData.usesSource ? step.source : nodeID_t{0, 0});
        };
        std::vector<StepJudge::Step*> toJudge;
        std::set<std::tuple<std::string, relID_t, nodeID_t, nodeID_t>> asked;
        for (auto& step : steps) {
            auto key = keyOf(*step);
            if (!answers.contains(key) && asked.insert(key).second) {
                toJudge.push_back(step.get());
            }
        }
        auto judged = judge.judge(toJudge);
        for (auto i = 0u; i < toJudge.size(); ++i) {
            answers[keyOf(*toJudge[i])] = judged[i];
        }
        std::vector<size_t> next;
        for (auto& step : steps) {
            auto& answer = answers.at(keyOf(*step));
            if (!answer.valid || !answer.keep) {
                continue;
            }
            auto normalized = normalizeState(answer.state);
            if (std::find(params.dropStates.begin(), params.dropStates.end(), normalized) !=
                params.dropStates.end()) {
                continue;
            }
            auto& texts = merged[{step->source, step->node}];
            if (texts.size() >= width ||
                std::find(texts.begin(), texts.end(), normalized) != texts.end()) {
                continue;
            }
            texts.push_back(normalized);
            next.push_back(states.size());
            states.push_back({step->source, step->node, depth, answer.state});
        }
        frontier = std::move(next);
    }
    // Every state reached by at least one step.
    auto sourceVector = ValueVector(LogicalType::INTERNAL_ID(), mm);
    auto nodeVector = ValueVector(LogicalType::INTERNAL_ID(), mm);
    auto depthVector = ValueVector(LogicalType::INT64(), mm);
    auto stateVector = ValueVector(LogicalType::STRING(), mm);
    std::vector<ValueVector*> vectors{&sourceVector, &nodeVector, &depthVector, &stateVector};
    for (auto vector : vectors) {
        vector->state = DataChunkState::getSingleValueDataChunkState();
    }
    auto localTable = sharedState->factorizedTablePool.claimLocalTable(mm);
    for (auto& state : states) {
        if (state.depth == 0) {
            continue;
        }
        sourceVector.setValue<nodeID_t>(0, state.sourceID);
        nodeVector.setValue<nodeID_t>(0, state.nodeID);
        depthVector.setValue<int64_t>(0, state.depth);
        stateVector.setValue<std::string>(0, state.text);
        localTable->append(vectors);
        stateVector.resetAuxiliaryBuffer();
    }
    sharedState->factorizedTablePool.returnLocalTable(localTable);
    sharedState->factorizedTablePool.mergeLocalTables();
    return 0;
}

// The GDS plan joins the properties of the first output node (node); then those of the source.
void getLogicalPlan(planner::Planner* planner, const BoundReadingClause& readingClause,
    expression_vector predicates, planner::LogicalPlan& plan) {
    GDSFunction::getLogicalPlan(planner, readingClause, {}, plan);
    auto& call = readingClause.constCast<BoundTableFunctionCall>();
    auto bindData = call.getBindData()->constPtrCast<GDSBindData>();
    auto sourceOutput = bindData->output[1]->ptrCast<NodeExpression>();
    planner->getCardinliatyEstimatorUnsafe().init(*sourceOutput);
    auto scanPlan = planner->getNodePropertyScanPlan(*sourceOutput);
    if (!scanPlan.isEmpty()) {
        planner->appendHashJoin(expression_vector{sourceOutput->getInternalID()}, JoinType::INNER,
            plan, scanPlan, plan);
    }
    if (!predicates.empty()) {
        planner->appendFilters(predicates, plan);
    }
}

} // namespace

function_set SemanticTraverseFunction::getFunctionSet() {
    function_set result;
    auto func = std::make_unique<TableFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::STRING, LogicalTypeID::ANY,
            LogicalTypeID::STRING, LogicalTypeID::STRING});
    func->bindFunc = bindFunc;
    func->tableFunc = tableFunc;
    func->initSharedStateFunc = GDSFunction::initSharedState;
    func->initLocalStateFunc = TableFunction::initEmptyLocalState;
    func->canParallelFunc = [] { return false; };
    func->getLogicalPlanFunc = getLogicalPlan;
    func->getPhysicalPlanFunc = GDSFunction::getPhysicalPlan;
    result.push_back(std::move(func));
    return result;
}

} // namespace function
} // namespace lbug
