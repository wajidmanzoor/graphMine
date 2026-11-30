#pragma once

#include <optional>
#include <utility>

#include "function/function.h"
#include "function/llm/llm_runtime.h"

namespace lbug {
namespace binder {
class Expression;
class ExpressionBinder;
} // namespace binder
namespace function {

// llm(model, prompt): semantic projection / selection. Rewritten at bind time into
// _llm_call(config, prompt, <bound {{...}} inputs>).
struct LlmFunction {
    static constexpr const char* name = "LLM";
    static function_set getFunctionSet();
};

// llm_agg(value, model, prompt): semantic aggregate. Rewritten into
// _llm_agg_call(config, prompt, collect(value)), so groups are batched like rows.
struct LlmAggFunction {
    static constexpr const char* name = "LLM_AGG";
    static function_set getFunctionSet();
};

// Graph semantic aggregates: one model answer per group about a graph the group's rows make up,
// not about a list of values.
//
// llm_sg_agg(node, rel, model, prompt[, properties]) / llm_sg_agg(node, model, prompt[, properties]):
// the subgraph of the group, that is, its distinct nodes and the distinct relationships whose two
// endpoints are among them. Rewritten into _llm_sg_agg_call(config, prompt,
// subgraph(collect(node), collect(rel))).
//
// llm_path_agg(path, model, prompt[, properties]): the paths of the group merged into one graph, a
// node or relationship several paths share listed once, in the order in which the paths visit
// them. Rewritten into _llm_path_agg_call(config, prompt, _llm_path_graph(collect(path))).
//
// properties is a list of property names: only these properties of the nodes and relationships
// are sent. The prompt has {name TYPE} outputs only.
struct LlmSgAggFunction {
    static constexpr const char* name = "LLM_SG_AGG";
    static function_set getFunctionSet();
};

struct LlmPathAggFunction {
    static constexpr const char* name = "LLM_PATH_AGG";
    static function_set getFunctionSet();
};

// llm_score(model, prompt) / llm_score(model, prompt, low, high): a semantic score. The model rates
// each row with an integer on the scale [low, high] (1 to 10 by default); the prompt says what to
// rate and has {{...}} inputs only. Rewritten at bind time into the _llm_call of llm() with the
// scale appended to the prompt and one INT64 output; answers outside the scale are clamped to it.
// Because the scale is known, ORDER BY llm_score(...) LIMIT k can stop once k rows have reached
// the best score (see LimitPushDownOptimizer).
struct LlmScoreFunction {
    static constexpr const char* name = "LLM_SCORE";
    static constexpr int64_t DEFAULT_LOW = 1;
    static constexpr int64_t DEFAULT_HIGH = 10;
    static function_set getFunctionSet();
};

// _llm_configured(config, prompt): llm() with an already resolved model configuration (JSON, as in
// _llm_call). The binder uses it to bind the predicates it rewrites a semantic predicate into
// (llm_rewrite.h), with the configuration of the original llm() call.
struct LlmConfiguredFunction {
    static constexpr const char* name = "_LLM_CONFIGURED";
    static function_set getFunctionSet();
};

struct LlmCallFunction {
    static constexpr const char* name = "_LLM_CALL";
    static function_set getFunctionSet();
    // The runtime of a bound _llm_call or _llm_agg_call (shared by expressions that share answers,
    // see llm_share_cache); null for other bind data.
    static std::shared_ptr<llm::LlmRuntime> getRuntime(const FunctionBindData* bindData);
    // The scale [low, high] of a bound llm_score() call; nullopt for every other expression.
    static std::optional<std::pair<int64_t, int64_t>> getScoreRange(
        const binder::Expression& expression);
};

struct LlmAggCallFunction {
    static constexpr const char* name = "_LLM_AGG_CALL";
    static function_set getFunctionSet();
};

struct LlmSgAggCallFunction {
    static constexpr const char* name = "_LLM_SG_AGG_CALL";
    static function_set getFunctionSet();
};

struct LlmPathAggCallFunction {
    static constexpr const char* name = "_LLM_PATH_AGG_CALL";
    static function_set getFunctionSet();
};

// CALL llm_generate(model, prompt): semantic relation; columns are the prompt outputs.
// CALL semantic_traverse(graph, sources, model, prompt, ...): a search whose state the model
// updates at every step (G3 step 3).
struct SemanticTraverseFunction {
    static constexpr const char* name = "SEMANTIC_TRAVERSE";
    static function_set getFunctionSet();
};

struct LlmGenerateFunction {
    static constexpr const char* name = "LLM_GENERATE";
    static function_set getFunctionSet();
};

// CALL llm_build_graph(model, description): the model designs a graph schema for the description;
// the call is rewritten into statements that create the tables and fill them with the model's
// answers (llm_build_graph.cpp).
struct LlmBuildGraphFunction {
    static constexpr const char* name = "LLM_BUILD_GRAPH";
    static function_set getFunctionSet();
};

// CALL llm_graph_plan(model, description): the design and the statements llm_build_graph would
// run, without running them.
struct LlmGraphPlanFunction {
    static constexpr const char* name = "LLM_GRAPH_PLAN";
    static function_set getFunctionSet();
};

// CALL llm_usage(): model calls, rows and tokens since the previous llm_usage() call.
struct LlmUsageFunction {
    static constexpr const char* name = "LLM_USAGE";
    static function_set getFunctionSet();
};

// CALL llm_answers(): the model answers this database keeps across statements (M3 phase 5), one
// row per question: its id, model and instruction, how many answers, the oldest and newest, and
// the file.
struct LlmAnswersFunction {
    static constexpr const char* name = "LLM_ANSWERS";
    static function_set getFunctionSet();
};

// CALL llm_clear_answers(): forgets the kept answers and removes their file;
// CALL llm_clear_answers('<question id or model>'): only those of a question or a model.
struct LlmClearAnswersFunction {
    static constexpr const char* name = "LLM_CLEAR_ANSWERS";
    static function_set getFunctionSet();
};

// CALL llm_compact_answers(): rewrites the answer file with the latest answer per input, without
// answers older than llm_answer_max_age.
struct LlmCompactAnswersFunction {
    static constexpr const char* name = "LLM_COMPACT_ANSWERS";
    static function_set getFunctionSet();
};

// CALL semantic_selectivity(): the selectivity estimates of semantic predicates the planner has
// sampled on this database (M3 phase 4).
struct SemanticSelectivityFunction {
    static constexpr const char* name = "SEMANTIC_SELECTIVITY";
    static function_set getFunctionSet();
};

// subgraph(nodes, rels) / subgraph(paths): the induced subgraph of a set of nodes, as one input to
// the model (G1). See llm::SUBGRAPH_NODES.
struct SubgraphFunction {
    static constexpr const char* name = "SUBGRAPH";
    static function_set getFunctionSet();
};

// _llm_node_graph(nodes): the nodes as a subgraph without relationships, and
// _llm_path_graph(paths): the paths merged into one subgraph, each node and relationship listed
// once in the order in which the paths visit them. The binder's rewrites of llm_sg_agg and
// llm_path_agg use them.
struct LlmNodeGraphFunction {
    static constexpr const char* name = "_LLM_NODE_GRAPH";
    static function_set getFunctionSet();
};

struct LlmPathGraphFunction {
    static constexpr const char* name = "_LLM_PATH_GRAPH";
    static function_set getFunctionSet();
};

// _llm_subgraph_keep(subgraph, property names): the binder's rewrite of {{g {.a, .b}}} for a
// subgraph g; only the listed properties of its nodes and relationships are serialized.
struct LlmSubgraphKeepFunction {
    static constexpr const char* name = "_LLM_SUBGRAPH_KEEP";
    static function_set getFunctionSet();
};

namespace llm {

// Resolves the model argument of llm/llm_agg/llm_generate. It is either a zero-argument macro
// returning a model id or a STRUCT {model, base_url, temperature, batch_size, threads}, or a model
// id. Defaults come from the llm_* settings.
LlmModelConfig resolveModelConfig(main::ClientContext* context,
    binder::ExpressionBinder* expressionBinder, const std::string& model);

} // namespace llm
} // namespace function
} // namespace lbug
