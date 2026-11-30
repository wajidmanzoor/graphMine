#include "processor/operator/step_evaluator.h"

#include <algorithm>
#include <atomic>
#include <future>

#include "binder/expression/expression_util.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression_visitor.h"
#include "common/constants.h"
#include "common/exception/runtime.h"
#include "expression_evaluator/expression_evaluator.h"
#include "function/gds/rec_joins.h"
#include "processor/expression_mapper.h"
#include "processor/operator/lazy_node_predicate.h"
#include "processor/result/result_set_descriptor.h"
#include "storage/buffer_manager/memory_manager.h"

using namespace lbug::binder;
using namespace lbug::common;
using namespace lbug::storage;

namespace lbug {
namespace processor {

void runChunks(size_t numChunks, size_t maxWorkers,
    const std::function<void(size_t worker, size_t chunk)>& work) {
    const auto numWorkers = std::min(numChunks, std::max<size_t>(1, maxWorkers));
    if (numWorkers <= 1) {
        for (size_t chunk = 0; chunk < numChunks; ++chunk) {
            work(0, chunk);
        }
        return;
    }
    std::atomic<size_t> nextChunk{0};
    std::atomic<bool> failed{false};
    auto run = [&](size_t worker) {
        while (!failed.load()) {
            const auto chunk = nextChunk.fetch_add(1);
            if (chunk >= numChunks) {
                return;
            }
            try {
                work(worker, chunk);
            } catch (...) {
                failed.store(true);
                throw;
            }
        }
    };
    std::vector<std::future<void>> others;
    for (size_t worker = 1; worker < numWorkers; ++worker) {
        others.push_back(std::async(std::launch::async, run, worker));
    }
    std::exception_ptr error;
    try {
        run(0);
    } catch (...) {
        error = std::current_exception();
    }
    for (auto& other : others) {
        try {
            other.get();
        } catch (...) {
            if (error == nullptr) {
                error = std::current_exception();
            }
        }
    }
    if (error != nullptr) {
        std::rethrow_exception(error);
    }
}

// The vectors and the evaluator of one thread.
struct StepEvaluator::Worker {
    struct NodeSlot {
        expression_vector properties;
        std::vector<ValueVector*> vectors;
        std::unique_ptr<NodePropertyReader> reader;
    };

    std::unique_ptr<ResultSet> resultSet;
    ValueVector* stateVector = nullptr;
    // The vector of each property, in the order of StepEvaluator::properties.
    std::vector<ValueVector*> vectors;
    // By Owner; the properties of a node other than its internal ID are read from its table.
    NodeSlot slots[5];
    std::unique_ptr<evaluator::ExpressionEvaluator> evaluator;

    void evaluate(const std::vector<PropertyInfo>& properties,
        const std::vector<const Step*>& steps, size_t begin, size_t end,
        std::vector<std::unique_ptr<Value>>& results) {
        const auto numSteps = end - begin;
        std::vector<nodeID_t> ids[5];
        for (auto i = 0u; i < numSteps; ++i) {
            auto& step = *steps[begin + i];
            if (stateVector != nullptr) {
                stateVector->setNull(i, false);
                stateVector->setValue<std::string>(i, step.state);
            }
            const nodeID_t idOf[] = {nodeID_t{}, step.node, step.source, step.src, step.dst};
            for (auto k = 0u; k < properties.size(); ++k) {
                auto& info = properties[k];
                if (info.owner == Owner::REL) {
                    auto& value = *step.values[info.scanIdx];
                    vectors[k]->setNull(i, value.isNull());
                    if (!value.isNull()) {
                        vectors[k]->copyFromValue(i, value);
                    }
                } else if (info.isInternalID) {
                    vectors[k]->setValue<nodeID_t>(i, idOf[static_cast<uint8_t>(info.owner)]);
                    vectors[k]->setNull(i, false);
                }
            }
            for (auto owner = 1u; owner < 5; ++owner) {
                if (slots[owner].reader != nullptr) {
                    ids[owner].push_back(idOf[owner]);
                }
            }
        }
        for (auto owner = 1u; owner < 5; ++owner) {
            if (slots[owner].reader != nullptr) {
                slots[owner].reader->read(ids[owner], slots[owner].vectors);
            }
        }
        resultSet->getDataChunk(0)->state->getSelVectorUnsafe().setToUnfiltered(numSteps);
        evaluator->evaluate();
        auto result = evaluator->resultVector.get();
        // An expression that reads none of the vectors (e.g. a constant) has one value.
        const auto isFlat = result->state->isFlat();
        for (auto i = 0u; i < numSteps; ++i) {
            auto pos = isFlat ? result->state->getSelVector()[0] : i;
            if (!result->isNull(pos)) {
                results[begin + i] = result->getAsValue(pos);
            }
        }
        if (stateVector != nullptr) {
            stateVector->resetAuxiliaryBuffer();
        }
        for (auto vector : vectors) {
            vector->resetAuxiliaryBuffer();
        }
    }
};

StepEvaluator::StepEvaluator(main::ClientContext* context, std::shared_ptr<Expression> expression,
    std::shared_ptr<Expression> state, std::shared_ptr<Expression> rel,
    std::shared_ptr<Expression> node, std::shared_ptr<Expression> source)
    : context{context}, expression{std::move(expression)}, state{std::move(state)} {
    auto& relExpr = rel->constCast<RelExpression>();
    variables = {nullptr, node, source, relExpr.getScanSrcNode(), relExpr.getScanDstNode()};
    auto collector = PropertyExprCollector();
    collector.visit(this->expression);
    auto exprs = collector.getPropertyExprs();
    // A node or relationship used as a whole is evaluated from its internal ID and properties.
    if (relExpr.hasPropertyExpression(InternalKeyword::ID)) {
        exprs.push_back(relExpr.getInternalID());
    }
    for (auto& variable : variables) {
        if (variable != nullptr) {
            exprs.push_back(variable->constCast<NodeExpression>().getInternalID());
        }
    }
    scanProperties.push_back(InternalKeyword::ID);
    schema.createGroup();
    if (this->state != nullptr) {
        schema.insertToGroupAndScope(this->state, 0);
    }
    for (auto& expr : ExpressionUtil::removeDuplication(exprs)) {
        if (this->state != nullptr && *expr == *this->state) {
            continue;
        }
        auto& property = expr->constCast<PropertyExpression>();
        auto info = PropertyInfo{expr, Owner::REL, property.isInternalID(), 0};
        if (property.getVariableName() == relExpr.getUniqueName()) {
            if (!info.isInternalID) {
                auto name = property.getPropertyName();
                auto it = std::find(scanProperties.begin(), scanProperties.end(), name);
                info.scanIdx = it - scanProperties.begin();
                if (it == scanProperties.end()) {
                    scanProperties.push_back(name);
                }
            }
        } else {
            auto found = false;
            for (auto owner = 1u; owner < variables.size(); ++owner) {
                if (variables[owner] != nullptr &&
                    property.getVariableName() == variables[owner]->getUniqueName()) {
                    info.owner = static_cast<Owner>(owner);
                    found = true;
                }
            }
            if (!found) {
                throw RuntimeException("Cannot evaluate " + this->expression->toString() +
                                       " for the steps of a search: it reads " + expr->toString() +
                                       ".");
            }
        }
        schema.insertToGroupAndScope(expr, 0);
        properties.push_back(std::move(info));
    }
}

StepEvaluator::~StepEvaluator() = default;

std::unique_ptr<StepEvaluator::Worker> StepEvaluator::createWorker() {
    auto worker = std::make_unique<Worker>();
    auto descriptor = ResultSetDescriptor(&schema);
    worker->resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
    worker->resultSet->getDataChunk(0)->state->setToUnflat();
    auto vectorOf = [&](const Expression& expr) {
        return worker->resultSet->getValueVector(DataPos(schema.getExpressionPos(expr))).get();
    };
    if (state != nullptr) {
        worker->stateVector = vectorOf(*state);
    }
    for (auto& info : properties) {
        auto vector = vectorOf(*info.property);
        worker->vectors.push_back(vector);
        if (info.owner != Owner::REL && !info.isInternalID) {
            auto& slot = worker->slots[static_cast<uint8_t>(info.owner)];
            slot.properties.push_back(info.property);
            slot.vectors.push_back(vector);
        }
    }
    for (auto owner = 1u; owner < variables.size(); ++owner) {
        auto& slot = worker->slots[owner];
        if (!slot.properties.empty()) {
            slot.reader =
                std::make_unique<NodePropertyReader>(context, *variables[owner], slot.properties);
        }
    }
    worker->evaluator = ExpressionMapper(&schema).getEvaluator(expression);
    worker->evaluator->init(*worker->resultSet, context);
    return worker;
}

std::vector<std::unique_ptr<Value>> StepEvaluator::evaluate(
    const std::vector<const Step*>& steps) {
    std::vector<std::unique_ptr<Value>> results(steps.size());
    const auto numChunks =
        (steps.size() + DEFAULT_VECTOR_CAPACITY - 1) / DEFAULT_VECTOR_CAPACITY;
    const auto numWorkers = std::min<size_t>(numChunks, LAZY_EVALUATION_WORKERS);
    while (workers.size() < numWorkers) {
        workers.push_back(createWorker());
    }
    runChunks(numChunks, numWorkers, [&](size_t worker, size_t chunk) {
        const auto begin = chunk * DEFAULT_VECTOR_CAPACITY;
        const auto end = std::min<size_t>(steps.size(), begin + DEFAULT_VECTOR_CAPACITY);
        workers[worker]->evaluate(properties, steps, begin, end, results);
    });
    return results;
}

void StepEvaluator::resetForReuse() {
    // The scan states of the readers belong to the transaction of the previous execution.
    workers.clear();
}

// The conjuncts on the state, judged for one state text at a time.
struct PathState::Conditions {
    planner::Schema schema;
    std::unique_ptr<ResultSet> resultSet;
    ValueVector* stateVector = nullptr;
    std::vector<std::unique_ptr<evaluator::ExpressionEvaluator>> evaluators;

    Conditions(main::ClientContext* context, const std::shared_ptr<Expression>& state,
        const expression_vector& predicates) {
        schema.createGroup();
        schema.insertToGroupAndScope(state, 0);
        auto descriptor = ResultSetDescriptor(&schema);
        resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
        resultSet->getDataChunk(0)->state->setToUnflat();
        stateVector = resultSet->getValueVector(DataPos(schema.getExpressionPos(*state))).get();
        auto mapper = ExpressionMapper(&schema);
        for (auto& predicate : predicates) {
            auto evaluator = mapper.getEvaluator(predicate);
            evaluator->init(*resultSet, context);
            evaluators.push_back(std::move(evaluator));
        }
    }
};

size_t PathState::KeyHash::operator()(const Key& key) const {
    auto h = std::hash<uint64_t>()(key.state);
    h = h * 31 + std::hash<uint64_t>()(key.relID.offset);
    h = h * 31 + std::hash<uint64_t>()(key.relID.tableID);
    h = h * 31 + std::hash<uint64_t>()(key.node.offset);
    return h * 31 + std::hash<uint64_t>()(key.node.tableID);
}

PathState::PathState(main::ClientContext* context, const function::RJBindData& bindData)
    : initialText{bindData.initialState} {
    update = std::make_unique<StepEvaluator>(context, bindData.stateUpdate, bindData.stateExpr,
        bindData.stateRel, bindData.stateNode, nullptr /* source */);
    if (!bindData.statePredicates.empty()) {
        conditions =
            std::make_unique<Conditions>(context, bindData.stateExpr, bindData.statePredicates);
    }
}

PathState::~PathState() = default;

PathState::state_t PathState::intern(const std::string& text, std::vector<state_t>& newStates) {
    auto [it, inserted] = numbers.try_emplace(text, static_cast<state_t>(texts.size()));
    if (inserted) {
        texts.push_back(text);
        passing.push_back(true);
        newStates.push_back(it->second);
    }
    return it->second;
}

void PathState::judge(const std::vector<state_t>& states) {
    if (conditions == nullptr) {
        return;
    }
    auto& selVector = conditions->resultSet->getDataChunk(0)->state->getSelVectorUnsafe();
    for (size_t begin = 0; begin < states.size(); begin += DEFAULT_VECTOR_CAPACITY) {
        const auto numStates = std::min<size_t>(DEFAULT_VECTOR_CAPACITY, states.size() - begin);
        for (auto i = 0u; i < numStates; ++i) {
            conditions->stateVector->setNull(i, false);
            conditions->stateVector->setValue<std::string>(i, texts[states[begin + i]]);
            passing[states[begin + i]] = false;
        }
        selVector.setToUnfiltered(numStates);
        auto hasSelected = true;
        for (auto& evaluator : conditions->evaluators) {
            if (!evaluator->select(selVector, true /* shouldSetSelVectorToFiltered */)) {
                hasSelected = false;
                break;
            }
        }
        if (hasSelected) {
            for (auto i = 0u; i < selVector.getSelSize(); ++i) {
                passing[states[begin + selVector[i]]] = true;
            }
        }
        conditions->stateVector->resetAuxiliaryBuffer();
    }
}

PathState::state_t PathState::getInitialState() {
    std::vector<state_t> newStates;
    auto state = intern(initialText, newStates);
    judge(newStates);
    return state;
}

void PathState::resolve(std::vector<StepEvaluator::Step>& steps,
    const std::vector<state_t>& before) {
    std::vector<const StepEvaluator::Step*> pointers;
    for (auto& step : steps) {
        pointers.push_back(&step);
    }
    auto values = update->evaluate(pointers);
    std::vector<state_t> newStates;
    for (auto i = 0u; i < steps.size(); ++i) {
        auto next = INVALID_STATE;
        if (values[i] != nullptr && !values[i]->isNull()) {
            next = intern(values[i]->getValue<std::string>(), newStates);
        }
        answers[Key{before[i], steps[i].relID, steps[i].node}] = next;
    }
    judge(newStates);
}

void PathState::resetForReuse() {
    update->resetForReuse();
    texts.clear();
    numbers.clear();
    passing.clear();
    answers.clear();
}

} // namespace processor
} // namespace lbug
