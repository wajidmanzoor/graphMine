#pragma once

#include <optional>
#include <string>
#include <vector>

#include "function/llm/llm_runtime.h"

namespace lbug {
namespace function {
namespace llm {

// Planner questions: before planning, the binder asks the model once whether a semantic predicate
// can be rewritten into cheaper predicates (docs/llm_m3_phase3_design.md). Answers are cached for
// the lifetime of the process, keyed by the model configuration and the question, so EXPLAIN,
// prepared statements and repeated queries ask at most once. A failed request, an unusable answer
// or a "no" all mean: do not rewrite.

// A predicate on a whole path, split into conditions on single nodes and relationships. Every
// condition is a yes/no question about one node (or relationship); empty means no condition.
struct PathDecomposition {
    std::string start;
    std::string end;
    std::string intermediate;
    // The intermediate condition holds for at least one intermediate node instead of all of them.
    bool intermediateAny = false;
    std::string edges;
};

// A predicate on a pair (a, b), split into extracting a value from a alone and a value from b
// alone, which must be equal (or, with notEqual, differ).
struct JoinDecomposition {
    std::string left;
    std::string right;
    // The values both extractions must choose from, so that they spell them the same way. Empty
    // when the model gives no such list; never empty with notEqual.
    std::vector<std::string> values;
    // The pair is kept when the two values differ ("one review is positive and the other
    // negative"; 2026-11-16). Only with a closed list of values, in which any two different
    // values make the answer yes: free-form values can differ in spelling alone.
    bool notEqual = false;
    // A row may fit none of the values, and such a row makes the answer no for every pair it is
    // in (a mixed or neutral review, for "both are positive or both are negative" as for "one is
    // positive and the other negative"; 2026-11-16, Haiku declined SemBench's pairs without it).
    // A side whose answer is not in the list then satisfies neither comparison. Only with values.
    bool other = false;
};

// instruction is the predicate's prompt as LlmPromptTemplate::instruction; pathDescription
// describes what the path input contains.
std::optional<PathDecomposition> decomposePathPredicate(const LlmModelConfig& config,
    const std::string& instruction, const std::string& pathDescription);

// leftInputs / rightInputs describe the inputs that come from each side.
std::optional<JoinDecomposition> decomposeJoinPredicate(const LlmModelConfig& config,
    const std::string& instruction, const std::string& leftInputs, const std::string& rightInputs,
    bool imageInputs = false);

// Whether kNN candidates suit a semantic predicate on a pair (2026-11-15): asked when join
// decomposition was declined and both tables have an HNSW index of one embedding space. Taking for
// each row only its k nearest rows of the other side finds most answers when the predicate judges
// how well the two contents match as a whole (fits, depicts, looks alike, the same object), and
// misses many when it compares an attribute read off each side (the same maker, year, count).
// Cached like the decompositions; a failed request or an unusable answer means not suitable.
bool knnCandidatesSuitable(const LlmModelConfig& config, const std::string& instruction,
    const std::string& leftInputs, const std::string& rightInputs, bool imageInputs = false);

// Selectivity of a rare predicate (M5 phase 2): when a random sample of the rows has (almost) no
// row passing a semantic predicate, the planner asks the model what fraction of the rows it keeps.
// rowDescription describes the rows and the predicate's inputs. The sample is not mentioned: told
// that 1 of 128 rows passed, the model anchors on it (Gemini then put the 3 New York airports
// among 6,072 at 5%; without it, at 3/6,072). nullopt if the request fails or the answer is
// unusable; not cached here (the planner keeps its estimates).
std::optional<double> estimateSelectivity(const LlmModelConfig& config,
    const std::string& instruction, const std::string& rowDescription, uint64_t numRows);

} // namespace llm
} // namespace function
} // namespace lbug
