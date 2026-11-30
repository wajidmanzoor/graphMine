#pragma once

#include <functional>
#include <string>
#include <unordered_map>
#include <vector>

#include "binder/expression/expression.h"
#include "common/types/value/value.h"
#include "planner/operator/schema.h"

namespace lbug {
namespace main {
class ClientContext;
} // namespace main
namespace function {
struct RJBindData;
} // namespace function

namespace processor {

// Calls work(worker, chunk) for every chunk in [0, numChunks), on up to maxWorkers threads at a
// time; worker, in [0, min(numChunks, maxWorkers)), identifies the thread. With one chunk the call
// is made on the calling thread. Rethrows the first exception.
//
// Evaluating an expression that calls llm() one vector (2,048 rows) after the other makes every
// vector wait for its slowest model request before the next vector sends any. Evaluating several
// vectors at once keeps the request slots of the endpoint busy (see LlmRequestSlots).
void runChunks(size_t numChunks, size_t maxWorkers,
    const std::function<void(size_t worker, size_t chunk)>& work);

// How many vectors a lazy evaluation works on at a time.
static constexpr size_t LAZY_EVALUATION_WORKERS = 8;

// Evaluates an expression for the steps of a search: an edge the search may follow, with the state
// it would be followed in, the node it reaches and the source of the search. Used for the state of
// a recursive pattern, (r, n | STATE s = ...), and by semantic_traverse (G3 steps 3 and 4).
class StepEvaluator {
public:
    struct Step {
        std::string state;
        common::relID_t relID;
        // The stored endpoints of the edge.
        common::nodeID_t src;
        common::nodeID_t dst;
        // The node the edge reaches, and the source of the search (if the expression reads it).
        common::nodeID_t node;
        common::nodeID_t source;
        // The scanned properties of the edge, in the order of getScanProperties().
        std::vector<std::unique_ptr<common::Value>> values;
    };

    // The expression may read state (any expression standing for the current state; can be null),
    // the properties of rel (a relationship variable) and of its hidden scan endpoints, of node and
    // of source (node variables; source can be null).
    StepEvaluator(main::ClientContext* context, std::shared_ptr<binder::Expression> expression,
        std::shared_ptr<binder::Expression> state, std::shared_ptr<binder::Expression> rel,
        std::shared_ptr<binder::Expression> node, std::shared_ptr<binder::Expression> source);
    ~StepEvaluator();

    // The relationship properties a scan must read for the steps: the internal ID first.
    const std::vector<std::string>& getScanProperties() const { return scanProperties; }

    // The value of the expression for each step, in order.
    std::vector<std::unique_ptr<common::Value>> evaluate(const std::vector<const Step*>& steps);

    // Drop the scan states, for another execution of a cached plan.
    void resetForReuse();

private:
    struct Worker;
    // What a property the expression reads is a property of.
    enum class Owner : uint8_t { REL = 0, NODE = 1, SOURCE = 2, SRC = 3, DST = 4 };
    struct PropertyInfo {
        std::shared_ptr<binder::Expression> property;
        Owner owner;
        bool isInternalID;
        // For a relationship property, its position in scanProperties.
        uint64_t scanIdx;
    };

    std::unique_ptr<Worker> createWorker();

private:
    main::ClientContext* context;
    std::shared_ptr<binder::Expression> expression;
    std::shared_ptr<binder::Expression> state;
    // The node variables by Owner (the entry of REL is null).
    std::vector<std::shared_ptr<binder::Expression>> variables;
    std::vector<PropertyInfo> properties;
    std::vector<std::string> scanProperties;
    planner::Schema schema;
    std::vector<std::unique_ptr<Worker>> workers;
};

// The state of a recursive pattern, (r, n | STATE s = <update> INITIAL <text> WHERE <conditions on
// s>) (G3 step 4). A path has a state at each of its nodes: the initial state at its first node,
// and after each relationship the value of the update for (the state before the relationship, the
// relationship, the node it reaches). Equal questions are asked once: the answers are kept by
// (state before, relationship, node reached), for all paths and all sources of an execution.
class PathState {
public:
    // States are numbered in the order they first appear.
    using state_t = uint32_t;
    static constexpr state_t INVALID_STATE = UINT32_MAX;

    PathState(main::ClientContext* context, const function::RJBindData& bindData);
    ~PathState();

    const std::vector<std::string>& getScanProperties() const {
        return update->getScanProperties();
    }

    state_t getInitialState();
    const std::string& getText(state_t state) const { return texts[state]; }

    bool isResolved(state_t state, common::relID_t relID, common::nodeID_t node) const {
        return answers.contains(Key{state, relID, node});
    }
    // Computes the states after the given steps (each with the number of the state it starts
    // from), and judges the conditions for the states that are new.
    void resolve(std::vector<StepEvaluator::Step>& steps, const std::vector<state_t>& before);
    // The state after a resolved step; INVALID_STATE when the update gave NULL.
    state_t next(state_t state, common::relID_t relID, common::nodeID_t node) const {
        return answers.at(Key{state, relID, node});
    }
    // Whether a state passes the conditions on states.
    bool passes(state_t state) const { return passing[state]; }

    // Forget all states and answers, for another execution of a cached plan.
    void resetForReuse();

private:
    struct Key {
        state_t state;
        common::relID_t relID;
        common::nodeID_t node;
        bool operator==(const Key& other) const {
            return state == other.state && relID == other.relID && node == other.node;
        }
    };
    struct KeyHash {
        size_t operator()(const Key& key) const;
    };
    struct Conditions;

    // The number of a state text; new texts are judged against the conditions.
    state_t intern(const std::string& text, std::vector<state_t>& newStates);
    void judge(const std::vector<state_t>& states);

private:
    std::string initialText;
    std::unique_ptr<StepEvaluator> update;
    std::unique_ptr<Conditions> conditions;
    std::vector<std::string> texts;
    std::unordered_map<std::string, state_t> numbers;
    std::vector<bool> passing;
    std::unordered_map<Key, state_t, KeyHash> answers;
};

} // namespace processor
} // namespace lbug
