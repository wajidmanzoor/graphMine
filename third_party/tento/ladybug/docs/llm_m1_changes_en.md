# LadybugDB Semantic Operators M1: Change Log

This document records, component by component and file by file, every change made to implement iPDB-style LLM semantic operators in LadybugDB (phase one, M1), explaining what each change is for and why it was made this way.

- Baseline: LadybugDB `main` branch, commit `d7225cea5` (version 0.21.0)
- Code location: the `ladybug/` directory of the private repository zacharyzhijun/francis (locally `~/Desktop/iPDb`); files from the original iPDb repository are in the `ipdb/` directory of the same repository. The M1 changes were pushed to the `main` branch with the `Initial import` commit
- References: the iPDB paper (Kumarasinghe et al., arXiv:2601.16432); Marton et al., relational algebra for openCypher (arXiv:1705.02844)
- Date: 2026-09-29
- **Note on phase numbering (2026-09-30)**: this document was written before the phases were renumbered. Afterwards, the original M2 (planning layer) and M3 (execution layer) were merged into M2 (numbered M2a, M2b, ...), the original M4 became M3, and the original M5 became M4; on 2026-10-01 this M4 (syntax and catalog, i.e. what this document calls M5) was dropped. The body of this document keeps the numbering in use when it was written; for the current plan see [llm_roadmap_en.md](llm_roadmap_en.md), and for the M2 changes see [llm_m2_changes_en.md](llm_m2_changes_en.md).

---

## 1. Overview

### 1.1 Goals of M1

M1 is the first step of the overall extension plan (M1–M5). The goal is to implement semantic operators purely at the function level, **without changing Cypher syntax or query planning**, so that the following queries can run:

| Semantic operator (iPDB notation) | Cypher form | Implementation |
|---|---|---|
| Semantic selection σˢ | `WHERE llm(model, 'is {{r.text}} {negative BOOLEAN}')` | Select path of a scalar function |
| Semantic projection πˢ | `RETURN llm(model, 'extract the {genre STRING} and {year INT64} from {{m.plot}}')` | Scalar function; multiple outputs return a STRUCT |
| Semantic UNWIND ωˢ | `UNWIND llm(model, 'list the {themes LIST<STRING>} in {{m.plot}}') AS t` | Scalar function returning a LIST |
| Semantic aggregation γˢ | `RETURN d.name, llm_agg(m.plot, model, 'summarize the {style STRING}')` | Rewritten at bind time into `collect()` + a scalar function |
| Semantic relation ρˢ | `CALL llm_generate(model, 'list {label STRING} and {description STRING}')` | Table function |
| — | `CALL llm_usage()` | Call count, row count, and token statistics |

It also implements the **intra-operator optimizations** from §5.1–5.4 of the iPDB paper: Tuple Input Deduplication, Multi-row Marshaling, and Intra-Operator Parallelization. On top of that there are a few engineering safeguards: structured output, per-row retry on failure, and a cap on the number of calls.

**Out of scope for M1**: semantic predicate placement in the planning layer (iPDB §5.5/§5.6, part of M2), physical operators for cross-vector batching (M3), semantic join decomposition and cost-based ordering (M4), and syntax and catalog (M5).

### 1.2 Size of the changes

| Category | Files | Lines |
|---|---|---|
| Modified core files | 8 | +119 / −1 |
| New C++ sources and headers | 7 | 1,807 |
| New CMake | 1 | 18 |
| New tests | 1 | 130 |
| New scripts | 2 | 255 |
| New docs | 3 (including this one) | — |

### 1.3 Ladybug's components

Ladybug's core code lives under `src/`, split by component into 16 directories (headers are in directories of the same name under `src/include/`). A query goes through the following stages in order, with the entry point in `src/main/client_context.cpp` (query → prepare → execute):

```
Cypher text
  → parser (parse into a syntax tree)
  → binder (bind names and types against the catalog)
  → planner (generate the logical plan)
  → optimizer (rewrite the logical plan)
  → processor/map (PlanMapper: logical plan → physical plan)
  → processor (execute the physical plan with multiple threads)
  → QueryResult

Alongside: catalog (metadata), storage (data), transaction (transactions)
Shared by several stages: function (built-in functions), expression_evaluator (expression evaluation), common (basic types)
```

| Component directory | Files | Role | Key files | Changed in M1? |
|---|---|---|---|---|
| `antlr4` | 3 | Cypher grammar definition. The generated parser is committed in `third_party/antlr4_cypher/` | `Cypher.g4`, `keywords.txt` | No |
| `parser` | 37 | Uses ANTLR to parse Cypher text into a syntax tree, which the Transformer then turns into `Statement` / `ParsedExpression` | `parser.cpp`, `transformer.cpp`, `transform/` | No (`llm(...)` is parsed as an ordinary function call) |
| `binder` | 85 | Resolves variables, properties, functions, and types against the catalog; builds the MATCH pattern into a QueryGraph and splits WHERE on AND; outputs a `BoundStatement` | `binder.cpp`, `bind/`, `bind_expression/`, `expression_visitor.cpp` | **Yes**: one change in `expression_visitor.cpp` (Section 4); in addition, the rewrite function for `llm()` runs during binding |
| `catalog` | 17 | Schema objects: node tables, relationship groups (including multiplicity), functions, macros, sequences, types, indexes, graphs | `catalog.cpp`, `catalog_entry/` | No (new functions are registered into the catalog via `function_collection.cpp`; model configs use existing macros) |
| `planner` | 101 | Generates the logical plan: plans per query part; enumerates join orders for MATCH with dynamic programming; cost model and cardinality estimation | `planner.cpp`, `plan/plan_join_order.cpp`, `join_order/` | No (changed in M2) |
| `optimizer` | 24 | Runs about 18 rewrite steps in a fixed order: filter/projection/LIMIT push-down, SIP semi-masks for hash joins, TopK, factorization, etc. | `optimizer.cpp`, `filter_push_down_optimizer.cpp`, `acc_hash_join_optimizer.cpp` | No (changed in M2 and M4) |
| `processor` | 205 | `map/`: the PlanMapper, which translates logical operators into physical operators; `operator/`: physical operators; `processor.cpp`: splits pipelines at sinks and executes them with multiple threads; `result/`: result tables | `processor.cpp`, `map/plan_mapper.cpp`, `operator/` | No (changed in M3) |
| `expression_evaluator` | 13 | Evaluates expressions (functions, CASE, literals, references, etc.) over vectors; one copy per thread | `function_evaluator.cpp` | No (M1's functions run through its exec/select interfaces) |
| `function` | 193 | All built-in functions: scalar, aggregate, rewrite, and table functions; GDS graph algorithms (`gds/`); the function registry | `function_collection.cpp` | **Yes**: new `llm/` subdirectory (the bulk of M1), plus changes to the registry, CMake, and `scalar_function.h` (Section 3) |
| `graph` | 6 | Graph abstraction used by GDS and variable-length path traversal | `on_disk_graph.cpp` | No |
| `storage` | 143 | Node tables (columnar, by node group), relationship tables (CSR, one forward and one backward copy), buffer management, WAL, checkpointing, statistics, indexes | `table/`, `wal/`, `stats/`, `buffer_manager/` | No |
| `transaction` | 4 | Transaction management (MVCC), commit and rollback | `transaction.cpp` | No |
| `main` | 19 | Public interfaces and the query lifecycle: `Database`, `Connection`, `ClientContext`, settings | `client_context.cpp`, `settings.cpp`, `db_config.cpp` | **Yes**: 5 new settings (Section 5) |
| `common` | 99 | Shared foundations: types and values, `ValueVector`, `DataChunk`, exceptions, file system, task scheduling (`task_system/`), serialization | — | No |
| `extension` | 9 | Installing and loading extensions, and extension points (Transformer/Binder/Planner/Mapper hooks). Extension sources live in the separate submodule `extension/` | `extension.cpp`, `extension_installer.cpp` | No (its `ExtensionUtils::getCaCertPath` is reused to locate CA certificates) |
| `c_api` | 11 | C API | — | No |

Outside `src/` there are also:
- `third_party/`: the ANTLR-generated parser, plus third-party code used by M1 such as httplib and yyjson;
- `tools/`: the command-line shell and the language bindings (submodules);
- `test/`: tests; M1 adds one test file;
- `scripts/`: scripts; M1 adds `llm/`;
- `extension/` and `dataset/`: two submodules, not checked out locally.

### 1.4 "Function layer / planning layer / execution layer" are this document's own terms

The terms "function layer (M1) / planning layer (M2) / execution layer (M3)" used in this document and in the phase plan ([llm_roadmap_en.md](llm_roadmap_en.md)) are names chosen to summarize which part each phase mainly changes. **They are not layers defined by Ladybug**, which only has the component directories listed above. The mapping is:

| Term in this document | Corresponding Ladybug components | Notes |
|---|---|---|
| Function layer (M1) | Mainly `function`, plus small parts of `binder` and `main` | Ladybug has a built-in function component but does not call it a "layer". Functions are registered in the catalog, bound by the binder, and executed by `expression_evaluator`, so M1 actually spans several components |
| Planning layer (M2) | `planner` (including the cost model and cardinality estimation) + `optimizer` | Ladybug treats these as two separate, consecutive stages: the planner generates the logical plan and the optimizer then rewrites it. This document refers to them together as the "planning layer" |
| Execution layer (M3) | `processor` (including the PlanMapper in `map/` and the physical operators in `operator/`) + `expression_evaluator` | The Ladybug README calls it a "vectorized and factorized query processor"; there is no "execution layer" name |

"Logical plan", "physical plan", and "planner / optimizer / processor" are general database terms, and Ladybug uses them directly as directory names. When presenting this work, it is best to say: **M1 changes the function component, M2 changes the planner and optimizer, and M3 changes the processor**, which maps one-to-one onto the code directories.

### 1.5 The execution path of a semantic query in Ladybug

Taking `MATCH (r:Review) WHERE llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id` as an example, ★ marks code added or modified in this work:

```
Parser (unchanged)
  llm(...) is parsed as an ordinary function call
      │
Binder
  ExpressionBinder::bindFunctionExpression: LLM is a REWRITE function in the catalog
  ★ rewriteLlm (llm_functions.cpp)
      · Parse the prompt template: {{r.text}} is an input, {negative BOOLEAN} is an output
      · Bind {{r.text}} as the subexpression r.text
      · Resolve the model config (macro or model id), add the llm_* settings, serialize into a JSON literal
      · Produce _LLM_CALL(configJSON, prompt, r.text)
  ★ bindLlmCall: load the API key from the environment, build the LlmRuntime, put it in bindData
  ★ ConstantExpressionVisitor: isExpensive functions are not constant-folded
      │
Planner / Optimizer (unchanged)
  A single-variable predicate is placed directly above SCAN_NODE_TABLE(Review) (M1 baseline)
      │
PlanMapper (unchanged)  → FILTER operator + FunctionExpressionEvaluator
      │
Processor (unchanged)
  Each thread copies the evaluator (the shared_ptr in bindData makes all threads share one LlmRuntime)
  FILTER calls selectFunc once per vector (up to 2048 rows)
      │
★ selectLlmCall → LlmRuntime::resolve (llm_runtime.cpp)
      · Skip NULL inputs → deduplicate → look up the cache → split misses into batches of llm_batch_size
      · Up to llm_threads concurrent requests → HTTP POST /chat/completions (OpenRouter)
      · Parse the JSON reply by row id → retry missing rows one at a time → write to the cache
      · Write the selected row positions back to the SelectionVector
```

---

## 2. Overview of changes

| Component | File | Type | Purpose (one sentence) |
|---|---|---|---|
| Function | `src/include/function/llm/llm_runtime.h` | Added | Data structures and interfaces of the LLM runtime |
| Function | `src/function/llm/prompt_template.cpp` | Added | Prompt template parsing, type parsing, config and JSON conversion |
| Function | `src/function/llm/llm_json.h` | Added | Declarations of the module-internal JSON helpers |
| Function | `src/function/llm/llm_runtime.cpp` | Added | Deduplication, caching, batching, concurrency, retries, HTTP, mock model |
| Function | `src/include/function/llm/llm_functions.h` | Added | Declarations of the 6 functions and the model config resolution interface |
| Function | `src/function/llm/llm_functions.cpp` | Added | Bind-time rewrite of `llm`/`llm_agg`; bind/exec/select of `_llm_call` |
| Function | `src/function/llm/llm_table_functions.cpp` | Added | The two table functions `llm_generate` and `llm_usage` |
| Function | `src/function/llm/CMakeLists.txt` | Added | Build target, with HTTPS enabled |
| Function | `src/function/CMakeLists.txt` | Modified | Adds the `llm` subdirectory |
| Function | `src/function/function_collection.cpp` | Modified | Registers the 6 functions in the built-in function table |
| Function | `src/include/function/scalar_function.h` | Modified | Adds an `isExpensive` flag to scalar functions |
| Binder | `src/binder/expression_visitor.cpp` | Modified | Expensive functions are excluded from constant folding |
| Main | `src/include/main/client_config.h` | Modified | Defaults and fields for the 5 LLM settings |
| Main | `src/include/main/settings.h` | Modified | Declarations of the 5 settings |
| Main | `src/main/settings.cpp` | Modified | Reading, writing, and validation of the 5 settings |
| Main | `src/main/db_config.cpp` | Modified | Registers the 5 settings with `CALL <setting>=<value>` |
| Tests | `test/test_files/function/llm.test` | Added | End-to-end tests (mock model only) |
| Tools | `scripts/llm/load_semantic_movies.py` | Added | Imports the iPDB SemanticMovies dataset as a graph |
| Tools | `scripts/llm/eval_semantic_movies.py` | Added | Evaluates sentiment classification accuracy and call statistics |
| Docs | `docs/llm_semantic_operators.md` | Added | Feature description |
| Docs | `docs/llm_m1_reproduction.md` | Added | Testing and reproduction steps |
| Docs | `docs/llm_m1_changes.md` | Added | This document (Chinese original) |

---

## 3. Function component (`src/function/`, `src/include/function/`)

The Function component is where Ladybug keeps all built-in functions (scalar, aggregate, rewrite, and table functions). The bulk of M1's code is here, in the new subdirectory `llm/`.

**Why the core code rather than an extension**:
- Ladybug's extension code lives in a separate git submodule (`extension/`), which is not currently checked out.
- Extensions can only register functions; they cannot change the planner or optimizer (the optimization steps in `src/optimizer/optimizer.cpp` are a fixed list). M2 and M3 have to change the core code.
- Keeping it in the core puts the code for M1 through M3 in one place, which makes iteration easier.

### 3.0 An example first: how `WHERE llm(...)` flows end to end

Sections 3.1–3.11 list every change file by file. There are quite a few files, and reading them directly makes it hard to see the main thread, so this section first walks one query with an LLM predicate from the parser to the processor, showing which function in which file each step goes through and where our code hooks in. Section 1.5 gives an overview of this path; this section fills in the concrete intermediate results.

#### 3.0.1 How Ladybug functions work

Before reading on, you need to know three things about Ladybug functions:

1. **There are several kinds of functions.** Scalar functions (one result per row, e.g. `upper(x)`), aggregate functions, rewrite functions (REWRITE: at bind time they **replace themselves with another expression**; e.g. the built-in `id(n)` is replaced directly by the node's internal ID expression `n._ID`, see `src/function/pattern/id_function.cpp`), and table functions (invoked with `CALL`, producing a table). M1 uses three of these: rewrite, scalar, and table functions.
2. **Scalar functions process one vector at a time.** At execution time the engine hands the function one vector at a time, up to 2048 rows, rather than calling it row by row. This is what lets us pack multiple rows into one request to the model.
3. **Every function expression carries a bindData.** It is created at bind time and passed to every subsequent execution. We put the LLM runtime (cache, counters, model config) in it.

All built-in functions are registered in `function_collection.cpp`, which `Catalog::registerBuiltInFunctions` loads into the catalog at startup; the binder chooses the binding path based on the registered kind.

Overall, M1 is structured as **two layers of functions plus a runtime**:

```
What the user writes:  llm('mock', 'is {{r.text}} {negative BOOLEAN}')
                         │  Bind time: the rewrite function llm replaces itself (rewriteLlm)
                         ▼
What actually runs:    _LLM_CALL('<model config JSON>', 'is {{r.text}} {negative BOOLEAN}', r.text)
                         │  Execution time: called once per vector (selectLlmCall / execLlmCall)
                         ▼
LlmRuntime:            skip NULLs → deduplicate → look up cache → batch → concurrent requests → parse by id → write back results
```

#### 3.0.2 The example

The data is the same as in `test/test_files/function/llm.test`: 6 reviews, 3 of which have identical text and 1 of which has no text. To make batching visible, the batch size is set to 2 (the test file uses the default of 16, so it makes a single request).

```cypher
CALL llm_batch_size=2;
MATCH (r:Review) WHERE llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id;
```

| r.id | r.text | mock's answer |
|---|---|---|
| 1 | Great acting and music | false |
| 2 | Awful pacing, boring plot | true |
| 3 | Great acting and music | false (reuses row 1's answer) |
| 4 | The worst heist movie | true |
| 5 | Great acting and music | false (reuses row 1's answer) |
| 6 | NULL | NULL (not sent) |

The result is `r.id = 2, 4`. A subsequent `CALL llm_usage()` shows `calls=2, input_rows=5, llm_rows=3, cache_hits=2, failed_rows=0` (measured on our build).

The whole query is driven by `ClientContext` (`src/main/client_context.cpp`): `parseQuery` (464) parses it; `prepareNoLock` (527) creates the `Binder` (548) and the `Planner` (559) and calls `Optimizer::optimize` (561); in `executeNoLock` (645), `PlanMapper::getPhysicalPlan` (697) generates the physical plan, which is then handed to `QueryProcessor::execute` (718). The walkthrough below follows this order. ★ marks code we added.

#### 3.0.3 Step 1, Parser: just an ordinary function call (unchanged)

| Function | Location | What it does |
|---|---|---|
| `Parser::parseQuery` | `src/parser/parser.cpp:21` | Runs the ANTLR4-generated Cypher parser and produces a parse tree |
| `Transformer::transformMatch` | `src/parser/transform/transform_reading_clause.cpp:27` | Turns `oC_Match` into a `MatchClause`; the WHERE part is stored via `transformWhere` |
| `Transformer::transformFunctionInvocation` | `src/parser/transform/transform_expression.cpp:480` | Turns `oC_FunctionInvocation` into a `ParsedFunctionExpression` |

Parser output:

```
MatchClause
  pattern: (r:Review)
  where:
    ParsedFunctionExpression "LLM"
      [0] ParsedLiteral 'mock'
      [1] ParsedLiteral 'is {{r.text}} {negative BOOLEAN}'
```

No grammar changes are needed. At this point `{{r.text}}` is just a few characters inside a string; nothing yet knows that it refers to the variable `r`.

#### 3.0.4 Step 2, Binder: rewrite into `_LLM_CALL` and create the runtime

| Function | Location | What it does |
|---|---|---|
| `Binder::bindMatchClause` → `bindWhereExpression` | `src/binder/bind/read/bind_match.cpp:61`, `src/binder/binder.cpp:110` | Binds the WHERE expression |
| `ExpressionBinder::bindFunctionExpression` | `src/binder/bind_expression/bind_function_expression.cpp:23` | Looks up `LLM` in the catalog; its kind is `REWRITE_FUNCTION_ENTRY` |
| `ExpressionBinder::bindRewriteFunctionExpression` | Same file, `:130` | Binds the two literal arguments first, then calls the function's `rewriteFunc` |
| ★ `rewriteLlm` | `src/function/llm/llm_functions.cpp:143` | See below |
| `ExpressionBinder::bindScalarFunctionExpression` | Same file, `:46` / `:68` | Binds `_LLM_CALL` and calls its `bindFunc` |
| ★ `bindLlmCall` | `llm_functions.cpp:194` | See below |

`rewriteLlm` does three things:

1. `LlmPromptTemplate::parse` (`prompt_template.cpp:77`): `{{r.text}}` is an **input**; `{negative BOOLEAN}` is an **output** named `negative` with type BOOL. There is only one output, so the whole function returns BOOL.
2. `llm::resolveModelConfig` (`llm_functions.cpp:336`): `'mock'` is not a macro name, so it is used directly as the model name; it then reads settings such as `llm_batch_size=2` and serializes everything into a config JSON.
3. `bindInputReference` (`llm_functions.cpp:93`): builds `{{r.text}}` into a parse tree for `r.text` and binds it, with the same effect as writing `r.text` directly in the query (a misspelled variable name produces the binder's usual error).

Before and after the rewrite:

```
before  llm('mock', 'is {{r.text}} {negative BOOLEAN}')
after   _LLM_CALL('{"model":"mock","batch_size":2,...}', 'is {{r.text}} {negative BOOLEAN}', r.text)
```

Next, when `_LLM_CALL` is bound, `bindLlmCall` reads the config back with `LlmModelConfig::fromJson`, reads the key from the environment with `loadApiKey` (the key never enters the plan), parses the template again, checks the argument count (one argument per `{{}}` input), determines the return type BOOL from the outputs, and finally creates **one** `LlmRuntime`, which it stores in `LlmCallBindData` (`llm_functions.cpp:179`) through a `shared_ptr`.

The bound expression:

```
ScalarFunctionExpression _LLM_CALL
  function : execLlmCall · selectLlmCall · isExpensive = true
  children : [config JSON literal, prompt literal, r.text]
  bindData : LlmCallBindData
               runtime → LlmRuntime { config, prompt, cache, call counters }
```

Finally, `ExpressionBinder::bindExpression` (`src/binder/expression_binder.cpp:92`) checks whether the new expression can be constant-folded. In this example there is an `r.text` input, so it is not a constant anyway; but if the prompt had no `{{}}` inputs, all arguments would be literals and the expression would be folded (calling the model at compile time). The `isExpensive` flag prevents exactly this; see 3.0.8 and 4.1.

#### 3.0.5 Steps 3–5, Planner, Optimizer, PlanMapper: treated as an ordinary filter (unchanged)

| Function | Location | What it does |
|---|---|---|
| `Planner::planMatchClause` | `src/planner/plan/plan_read.cpp:32` | Splits WHERE on AND into predicates |
| `appendFilters` → `appendFilter` | `src/planner/plan/plan_join_order.cpp:383-385`, `append_filter.cpp:15` | The predicate only uses `r`, so a `LogicalFilter` is added right after the Review scan |
| `CardinalityEstimator::estimateFilter` | `src/planner/join_order/cardinality_estimator.cpp:346` | Non-equality predicates all get selectivity 0.1: 6 rows → an estimated 1 row; the LLM call itself has no cost |
| (Optimizer) | `src/optimizer/` | No special handling; the filter stays where it is |
| `PlanMapper::mapFilter` | `src/processor/map/map_filter.cpp:11` | `LogicalFilter` → physical `Filter` operator |
| `ExpressionMapper::getFunctionEvaluator` | `src/processor/map/expression_mapper.cpp:171` | Builds a `FunctionExpressionEvaluator` for `_LLM_CALL`; its constructor copies the function and the bindData (`function_evaluator.cpp:17-22`) |

`EXPLAIN` output on our build (trimmed):

```
RESULT_COLLECTOR[3]   r.id
PROJECTION[2]         r.id
FILTER[1]             _LLM_CALL({"model":"mock",...}, ...)
SCAN_NODE_TABLE[0]    Review: r.id, r.text
```

M1 changes none of these steps. This is the M1 baseline: the later planning-layer work (M2) changes precisely the placement and cost of LLM predicates.

#### 3.0.6 Step 6, Processor: one vector at a time

| Function | Location | What it does |
|---|---|---|
| `Filter::getNextTuplesInternal` | `src/processor/operator/filter.cpp:26` | Pulls the next data chunk from SCAN (6 rows here, up to 2048) and calls `expressionEvaluator->select(selVector)` |
| `FunctionExpressionEvaluator::selectInternal` | `src/expression_evaluator/function_evaluator.cpp:46` | Evaluates the child expressions first (yielding the `r.text` vector), then calls `function->selectFunc` |
| ★ `selectLlmCall` | `llm_functions.cpp:270` | Collects candidate positions; `readRow` (`:224`) reads each row's inputs; row 6's `r.text` is NULL, so it is skipped; the other 5 rows are handed to `runtime.resolve()` in one go |
| ★ `LlmRuntime::resolve` | `src/function/llm/llm_runtime.cpp:253` | Returns one BOOL per row (see 3.0.7) |
| ★ `selectLlmCall` (continued) | `llm_functions.cpp:270` | Writes the positions answered true back to the SelectionVector |

```
selVector before  [0, 1, 2, 3, 4, 5]   r.id 1–6
selVector after   [1, 3]               r.id 2, 4
```

Filter passes the two remaining rows to PROJECTION, and the final output is `r.id = 2, 4`.

For `RETURN llm(...)` (projection rather than filtering), the path is `execLlmCall` (`llm_functions.cpp:236`), which uses the same runtime but writes the results into the result vector.

#### 3.0.7 Inside LlmRuntime: 6 rows in, 2 requests out

`resolve` receives 5 rows (row 6 was already skipped):

1. **Deduplicate and look up the cache.** Each row's input JSON is concatenated into a key (`joinKey`). The three "Great acting and music" rows share one key and need to be asked only once, leaving **3 distinct texts**. The cache has no answers yet, so all 3 must be asked.
2. **Batch.** With `llm_batch_size=2` they are split into two batches: `[Great…, Awful…]` and `[The worst…]`. Before sending, `reserveCalls(2)` checks the `llm_max_calls` limit.
3. **Concurrency.** The two batches are sent at the same time with `std::async` (at most `llm_threads` per wave). Each batch goes through `callBatch` (`:322`), which calls `requestBatch` (`:337`); for a real model, `complete` (`:503`) then sends the HTTP request.
4. **Write back.** Answers are matched back to each row by id, rows that reuse an answer get a copy of the same answer, and the results are stored in the cache.

The user message actually sent for the first batch (the system message says "you are a data-processing function inside a database query; process each row independently and reply with a single JSON object only"):

```
Instruction: is `r.text` `negative`

Every row provides the input field(s): `r.text`.
For every row, produce the output field(s): `negative` (boolean).

Rows:
[{"id":0,"r.text":"Great acting and music"},
{"id":1,"r.text":"Awful pacing, boring plot"}]

Reply with {"results":[{"id":<row id>, ...output fields}]} containing exactly one result per row and keeping each row's id.
```

The request also carries a JSON schema generated from the output fields (`response_format: json_schema`). The model's reply:

```json
{"results":[{"id":0,"negative":false},{"id":1,"negative":true}]}
```

The mock model does not go over the network; it builds a reply like this directly from rules (true when the text contains negative words such as awful or worst), and then goes through **the same** parsing code. If a row's id is missing from the reply, `callBatch` asks for that row again on its own; if there is still no answer, it returns NULL and increments `failed_rows`.

In the end: calls=2 (two batches), input_rows=5, llm_rows=3, cache_hits=5−3=2, matching the measurement in 3.0.2.

#### 3.0.8 Four "whys"

1. **Why a rewrite function?** An ordinary scalar function only receives argument values; to it the prompt is just a string, and it cannot tell which column `{{r.text}}` corresponds to. A rewrite function runs inside the binder, so it can bind the placeholder as `r.text` from the query, turning it into a real input column, with scoping checked by the binder. It also lets the planner know that this predicate depends on `r`. See item 1 in 3.8.
2. **Why put the runtime in bindData?** Each worker thread has its own evaluator, which copies the bindData when it is constructed (`function_evaluator.cpp:21`). `LlmCallBindData::copy()` copies the same `shared_ptr`, so all threads share one cache and one call counter, and deduplication and the `llm_max_calls` limit apply per expression rather than per thread. See 3.3.
3. **Why give each row an id?** The model occasionally drops or reorders a row in a batch. Aligning by id affects only that row, which is then retried on its own; aligning by order would shift the answer of every subsequent row. See 3.6.2.
4. **Why the `isExpensive` flag?** For an expression whose arguments are all constants, the binder computes the result directly at compile time and puts the literal into the plan. `llm('mock', 'is this good {ok BOOLEAN}')` has no `{{}}` input and looks like a constant; without the flag, the model would be called during EXPLAIN or prepared-statement compilation, and the answer would be frozen into the plan. The original `ConstantExpressionVisitor::visitFunction` only skipped `nextval`, `rand`, and `gen_random_uuid`, by name. We added an `isExpensive` field (default false) to `ScalarFunction` and set it to true for `_LLM_CALL` and `_LLM_AGG_CALL`; the visitor does not fold a function that has it. Other expensive functions in the future (e.g. embedding calls) only need to set this flag. Measured: the plan for `EXPLAIN RETURN llm('mock', 'is this good {ok BOOLEAN}')` still contains `_LLM_CALL(...)`, and a subsequent `CALL llm_usage()` reports 0 calls. See 3.11 and 4.1.

#### 3.0.9 Which step of the example each file handles

| File | Which step | Details |
|---|---|---|
| `llm_functions.cpp` | Rewriting and binding in step 2 (`rewriteLlm`, `bindLlmCall`); reading inputs and writing back results in step 6 (`selectLlmCall`, `execLlmCall`) | 3.8 |
| `prompt_template.cpp` | Parsing `{{input}}` and `{output type}` in step 2; converting database values to JSON; converting model replies back to database values | 3.4 |
| `llm_runtime.cpp` | All of 3.0.7: deduplication, caching, batching, concurrency, building requests, HTTP, parsing by id, retrying missing rows, mock model | 3.6 |
| `llm_runtime.h` | The data structures used above: prompt template, model config, call statistics, runtime | 3.3 |
| `llm_functions.h` | Names of the 6 functions and the declaration of `resolveModelConfig` | 3.7 |
| `llm_json.h` | Declarations of the module-internal JSON helpers | 3.5 |
| `llm_table_functions.cpp` | Not part of this example: `llm_generate`, and `llm_usage`, which is used at the end of the example | 3.9 |
| `function_collection.cpp` | Registers `LLM` as REWRITE and `_LLM_CALL` as SCALAR at startup, which is what lets step 2 find them | 3.10 |
| `scalar_function.h` | The `isExpensive` field | 3.11 |
| The two `CMakeLists.txt` files | Compile the new directory and enable HTTPS support | 3.1, 3.2 |

Sections 3.1–3.11 below go through the files one by one.

### 3.1 `src/function/llm/CMakeLists.txt` (added, 18 lines)

**Contents**:
- Defines the target library `lbug_llm_function`, containing 4 `.cpp` files.
- For non-WASM builds, calls `find_package(OpenSSL 3)` and defines `CPPHTTPLIB_OPENSSL_SUPPORT` for this target.
- Appends the object files to `ALL_OBJECT_FILES`, so they are eventually linked into the `lbug` library.

**Why**:
- The runtime needs HTTPS to call OpenRouter. The repository already ships `third_party/httplib` (cpp-httplib), and the core library already links OpenSSL 3 in non-WASM builds (root `CMakeLists.txt:518-527`), so **no new third-party dependency is introduced**.
- Previously only the extension installer target enabled httplib's HTTPS support (`src/extension/CMakeLists.txt:60`), so the macro has to be defined separately for the new target. It is defined only on this target and does not affect other code.

### 3.2 `src/function/CMakeLists.txt` (modified, +1 line)

**Change**: adds `add_subdirectory(llm)`.
**Why**: so that CMake compiles the new directory. It is placed alphabetically between `list` and `map`, consistent with the other subdirectories.

### 3.3 `src/include/function/llm/llm_runtime.h` (added, 131 lines)

All data structures and interfaces of the LLM runtime. Every other file depends on it.

| Struct / function | Line | Purpose |
|---|---|---|
| `LlmOutputField` | 21 | One output field: name + Ladybug logical type |
| `LlmPromptTemplate` | 33 | The parsed prompt: original text, instruction text after substitution, list of inputs, list of outputs |
| `LlmPromptTemplate::parse` | 40 | Parses `{{input}}` and `{output type}` |
| `LlmPromptTemplate::getResultType` | 43 | One output yields that type; multiple outputs yield a STRUCT |
| `LlmModelConfig` | 47 | Model id, base URL, API key, temperature, batch size, concurrency, call limit, timeout |
| `LlmModelConfig::loadApiKey` | 62 | Reads the key from environment variables |
| `LlmModelConfig::toJson / fromJson` | 64–65 | Config serialization (**excluding the API key**) |
| `LlmUsageStats` | 69 | Process-wide atomic counters: calls, inputRows, llmRows, failedRows, promptTokens, completionTokens |
| `LlmTaskKind` | 80 | `ROW` (one answer per row) / `AGGREGATE` (one answer per group) |
| `LlmRuntime` | 89 | The runtime: `resolve()` answers per row, `generate()` generates a table |
| `valueToJson` | 127 | Converts a Ladybug `Value` to JSON text |

**Why this design**:
- **The `LlmRuntime` is tied to the expression and shared by all threads.** Ladybug's execution model gives each worker thread its own copy of the pipeline, and each evaluator copy calls `bindData->copy()` (`src/expression_evaluator/function_evaluator.cpp:21`). As long as bindData holds the `LlmRuntime` in a `shared_ptr`, all threads' copies share the same cache and counters, which is what lets deduplication work across threads. This was also the smallest change found while exploring the code; it requires no changes to the execution layer.
- **Statistics are process-wide and reset on each read.** This way, calling `CALL llm_usage()` before and after a query accurately reflects the calls made by that query, which makes experimental comparisons easy.
- **The config does not store the API key**, so the key never appears in EXPLAIN plans, expression names, or logs.

### 3.4 `src/function/llm/prompt_template.cpp` (added, 459 lines)

| Function | Line | Purpose and rules |
|---|---|---|
| `isInputReference` | 31 | An input placeholder must be `variable` or `variable.property` (multiple levels are allowed, e.g. `a.b.c`) |
| `parseOutputType` | 46 | Supports `STRING/VARCHAR/TEXT`, `BOOL/BOOLEAN`, `INT/INT64/INTEGER/BIGINT`, `DOUBLE/FLOAT/REAL/NUMBER`, and `LIST<T>` or `T[]` (nested lists are not allowed) |
| `LlmPromptTemplate::parse` | 77 | Scans the original text: `{{x}}` is recorded as an input (each name only once); `{name type}` is recorded as an output (duplicate names are an error); **braces that match neither form are kept as plain text**; if there are no outputs, a single STRING output `result` is assumed. In the instruction, placeholders are replaced by their names wrapped in backticks |
| `getResultType` | 133 | One output returns that type; multiple outputs return `STRUCT(fields…)` |
| `LlmModelConfig::isMock` | 155 | When the model name is `mock` or starts with `mock:`, the offline model is used |
| `LlmModelConfig::loadApiKey` | 159 | Reads `OPENROUTER_API_KEY` first, then `LLM_API_KEY`; for a non-mock model, a missing key is an error at **bind time** |
| `toJson / fromJson` | 175 / 192 | JSON serialization of the config (parsed with yyjson) |
| `jsonQuote` | 216 | JSON string escaping (quotes, backslashes, control characters) |
| `valueToJson` | 258 | Booleans and integers are output as is; non-finite floats are quoted; LIST/ARRAY become arrays; STRUCT becomes an object; other types (strings, nodes, dates, etc.) use `toString()` and are quoted |
| `typeToJsonSchema / typeToPromptName` | 312 / 327 | The JSON schema fragment for an output type, and the type description used in the prompt |
| `jsonToValue` | 346 | Converts the model reply to the target type, **as leniently as possible**: BOOL accepts true/false, yes/no, 1/0; INT64 accepts a number or the first integer in a string (e.g. "about 42", "$1,200"); DOUBLE accepts a number or a numeric string; LIST accepts an array and wraps a single value in a one-element list; on conversion failure it returns NULL of that type |
| `parseModelReply` | 443 | Extracts the text from the first `{`/`[` to the last `}`/`]` before parsing, tolerating code-fence markers and surrounding commentary |

**Why**:
- **The placeholder syntax follows the iPDB paper** (`{{input}}`, `{output type}`), which makes comparison with the paper easy; type names accept both Cypher and SQL conventions.
- **Braces that don't match are preserved**, so prompts can contain text such as JSON examples.
- **`valueToJson` provides the key for deduplication and caching**: it produces the same text for the same value, so its output can be used directly as a key. LISTs become real JSON arrays (rather than `toString()` output), so the boundaries between the values collected by `llm_agg` are unambiguous.
- **`jsonToValue` is lenient** because real models do not always produce output that strictly matches the type. Whatever can be interpreted is interpreted; anything that can't returns NULL instead of failing the whole query.

### 3.5 `src/function/llm/llm_json.h` (added, 31 lines)

**Contents**: declarations of the module-internal JSON helpers (`jsonQuote`, `typeToJsonSchema`, `typeToPromptName`, `jsonToValue`, `parseModelReply`).
**Why**: these functions are implemented in `prompt_template.cpp` and used by `llm_runtime.cpp`, but don't need to be public. So the header lives under `src/function/llm/` rather than `src/include/`.

### 3.6 `src/function/llm/llm_runtime.cpp` (added, 574 lines)

The core of M1, corresponding to §5.1–5.4 of the iPDB paper.

| Function | Line | Purpose |
|---|---|---|
| `LlmUsageStats::get` | 21 | Process-wide singleton |
| `ROW_SYSTEM_MESSAGE` and other constants | 28–36 | Maximum of 3 retries; system prompts |
| `joinKey` | 39 | Concatenates the JSON of all of a row's inputs into a cache key |
| `objectSchema / arraySchema` | 61 / 76 | Generate JSON schemas for structured output |
| Mock model: `mockText`, `mockWords`, `mockIsNegative`, `mockFieldJson` | 91–181 | Offline, deterministic model implementation (rules in 3.6.4) |
| `parseEndpoint` | 188 | Splits the base URL into `scheme://host:port` and a path prefix |
| `extractContent` | 205 | Extracts the answer text from a chat completions response and accumulates token usage; throws if the response has an `error` field |
| `LlmRuntime::reserveCalls` | 243 | Call limit check |
| `LlmRuntime::resolve` | 253 | Deduplicate → look up cache → batch → send concurrently → write cache |
| `LlmRuntime::callBatch` | 322 | Sends one batch; rows that are missing from the batch reply or can't be parsed are retried one at a time |
| `LlmRuntime::requestBatch` | 337 | Builds one batch request (real model or mock) and parses the reply by row id |
| `LlmRuntime::generate` | 436 | One call and parse for `llm_generate` |
| `LlmRuntime::complete` | 503 | HTTP request, retries, and error handling |

#### 3.6.1 `resolve`: deduplication, caching, batching, concurrency

1. Each row's inputs are first concatenated into a key, and the cache is looked up under a lock. Hits are returned directly; misses are deduplicated by key, with each key recorded as a single request together with all the row positions it corresponds to.
2. The misses are split into batches of `llm_batch_size`. **`reserveCalls(number of batches)` is called first to check the call limit**, and only then are requests sent.
3. Batches are sent concurrently with `std::async`, in waves of `llm_threads`; the next wave is sent only after every request in the current wave has returned.
4. Results are written back to every corresponding row position and stored in the cache. Rows that got no answer are counted in `failedRows`; their result is NULL and **they are not cached** (so they will be retried next time).

**Why**:
- Deduplication corresponds directly to iPDB §5.1. In graph queries, expand makes the same value appear many times, so deduplication matters even more than in SQL.
- Batching corresponds to §5.2, and concurrency to §5.4.
- The Ladybug engine itself has no async mechanism at all (confirmed while exploring the code), so concurrency has to be implemented inside the function.
- Sending in "waves" keeps the number of in-flight requests within `llm_threads`, which indirectly limits the request rate.

#### 3.6.2 `requestBatch` and `callBatch`: the multi-row marshaling protocol

Request contents:
- **system**: explains that this is a data-processing function inside a database query, that each row must be processed independently, and that the reply must be a single JSON object only.
- **user**:
  - `Instruction: <instruction after substitution>`;
  - a description of the input fields (in `AGGREGATE` mode, it explains that `values` is a list of the values in one group);
  - the output fields and their types;
  - all rows of this batch, in the form `[{"id":0,"r.text":"..."}, {"id":1,...}]`;
  - a request to reply with `{"results":[{"id":..., output fields...}]}`, one result per row, keeping each row's id.
- **response_format**: `json_schema` in strict mode, with the schema generated from the output fields.

Replies are parsed by **aligning on id**; when ids are missing, it falls back to aligning by array position. With a single output, a missing field counts as "no answer"; with multiple outputs, a row counts as answered if at least one field is present, and missing fields are NULL.

`callBatch`: rows in a batch that got no answer are **requested again, one row at a time** (each of these requests also counts against the call limit).

**Why**:
- **Align by id rather than by order, as iPDB does.** When the model drops or reorders a row, order-based alignment shifts every subsequent row, whereas id-based alignment affects only that row.
- **Per-row retry** corresponds to iPDB §5.4's approach of "falling back to row-by-row execution when a batch fails", except that only the missing rows are retried instead of resending the whole batch.

#### 3.6.3 `complete`: HTTP requests and error handling

- Sends `POST {base_url}/chat/completions`. The headers include `Authorization: Bearer <key>`, plus `HTTP-Referer` and `X-Title` as recommended by OpenRouter. The temperature comes from the config and defaults to 0.
- HTTPS certificates are located with `extension::ExtensionUtils::getCaCertPath()` (reusing the extension installer's logic, which supports environment variables such as `SSL_CERT_FILE` and the common certificate paths).
- Timeouts: 30 seconds to connect, `llm_timeout_ms` to read (default 120 seconds), 60 seconds to write.
- Error handling policy:

| Situation | Handling |
|---|---|
| HTTP 200 | Take the answer and accumulate tokens; throw if the response body has an `error` field |
| HTTP 400 with `response_format` set | Assume the model doesn't support structured output: turn off the schema for this runtime and resend, **without counting it as a retry** (the prompt itself already asks for JSON) |
| HTTP 429 or 5xx, or a network error | Retry with exponential backoff (1 s, 2 s, 4 s), up to 3 times; if it still fails, throw |
| Other 4xx (invalid key, wrong model id, insufficient credit, etc.) | Throw immediately, including the first 300 characters returned by the API |

**Why**:
- Structured output greatly reduces the chance of parse failures, but not every model supports it, so it degrades automatically.
- **Errors that are not row-level (key, model name, network) must fail the query with a clear message.** If these were also turned into NULL, the user would get a result table full of NULLs without knowing why. Only row-level content problems (one row's answer can't be parsed) return NULL.

#### 3.6.4 The mock model

When the model name is `mock` or `mock:<any name>`, no network is used: the reply is generated directly from rules and then goes through **exactly the same parsing path** as a real model:

| Output type | Mock rule |
|---|---|
| BOOLEAN | true if the input contains a negative word (bad, awful, terrible, worst, hate, crash, crashed, boring, negative, broken) |
| STRING | The first word of the input (lowercased); `llm_agg` returns `<n> values` |
| INT64 | The input's length in bytes |
| DOUBLE | Word count + 0.5 |
| LIST<STRING> | All words of the input, lowercased; LIST<INT64/DOUBLE> gives the length of each word |
| `llm_generate` | Always generates 3 rows: `fieldname_1..3`, 1..3, 1.5..3.5, etc. |

**Why**: tests need deterministic, free, offline results. The mock also generates a JSON reply that goes through the same parsing code, so the tests cover the real protocol-parsing logic rather than just the function scaffolding.

### 3.7 `src/include/function/llm/llm_functions.h` (added, 58 lines)

**Contents**: 6 function structs (`LlmFunction`="LLM", `LlmAggFunction`="LLM_AGG", `LlmCallFunction`="_LLM_CALL", `LlmAggCallFunction`="_LLM_AGG_CALL", `LlmGenerateFunction`="LLM_GENERATE", `LlmUsageFunction`="LLM_USAGE"), and `llm::resolveModelConfig`.
**Why**: this is the standard way to write a Ladybug function: one struct per function, with a static `name` and `getFunctionSet()`, for `function_collection.cpp` to register. `resolveModelConfig` is used by both the scalar and the table functions, so it is declared in the header.

### 3.8 `src/function/llm/llm_functions.cpp` (added, 401 lines)

| Function | Line | Purpose |
|---|---|---|
| `getStringLiteral` | 29 | Requires the model and prompt arguments to be string literals |
| `applyModelValue` | 47 | Applies a macro's value (a string or a STRUCT) to the config |
| `bindInputReference` | 93 | Builds `{{a.b}}` into a `ParsedVariableExpression` / `ParsedPropertyExpression` parse tree, then binds it with `ExpressionBinder::bindExpression` |
| `bindCollect` | 116 | Manually builds a `collect(x)` aggregate expression from an already-bound child expression |
| `rewriteLlm` | 143 | `llm(model, prompt)` → `_LLM_CALL(configJSON, prompt, inputs…)` |
| `rewriteLlmAgg` | 160 | `llm_agg(x, model, prompt)` → `_LLM_AGG_CALL(configJSON, prompt, collect(x))` |
| `LlmCallBindData` | 179 | Holds a `shared_ptr<LlmRuntime>`; `copy()` shares the same runtime |
| `bindLlmCall` | 194 | Binding of the internal function: parse the config JSON, load the key, parse the template, check the argument count, create the runtime |
| `readRow` | 224 | Reads one row's inputs (from the 3rd argument on); if any input is NULL, the whole row is skipped |
| `execLlmCall` | 236 | Projection path: collect the selected rows in the vector → `resolve` → write back to the result vector with `copyFromValue` |
| `selectLlmCall` | 270 | Filter path: collect candidate positions → `resolve` → write the positions whose result is true back to the SelectionVector |
| `makeCallFunction` | 321 | Builds an internal function: variable-length parameter type `{ANY}`, return type ANY (determined by bindData), `isExpensive = true` |
| `llm::resolveModelConfig` | 336 | Reads the `llm_*` settings; if there is a zero-argument macro with the given name (looked up first by the original name, then by the uppercase name), binds and evaluates it and applies it to the config |
| 4 `getFunctionSet`s | 372–394 | `LLM`: REWRITE `{STRING, STRING}`; `LLM_AGG`: REWRITE `{ANY, STRING, STRING}`; the two internal functions: SCALAR |

**Key design decisions and reasons**:

1. **Why two layers (a rewrite function plus an internal scalar function) instead of a single scalar function?**
   - `{{r.text}}` is written inside the prompt string, so an ordinary scalar function cannot get at the column it refers to. Ladybug's REWRITE functions have access to the `ExpressionBinder` at bind time (`src/include/function/rewrite_function.h`), so they can bind the placeholder as if it were an expression written in the query, with scoping and property resolution handled by the binder.
   - After the rewrite, `_LLM_CALL` carries these inputs as ordinary child expressions, so the downstream planner, mapper, and execution layer need not know that LLMs exist at all.
   - This also means that when M5 adds syntactic sugar, it only needs to rewrite `LLM m PROMPT '...'` into an `llm(...)` call in the transformer; the rest of the code doesn't change.

2. **Why are the internal function's parameters declared as variable-length `ANY`?**
   - The number and types of the inputs are determined by the prompt (they may be strings, integers, nodes, lists, ...). Variable-length `ANY` matches any combination (`BuiltInFunctionsUtils::matchVarLengthParameters`).
   - `paramTypes` in the bindData is set to each argument's own type, so the binder does not insert implicit casts (the `implicitCastIfNecessary` path in `bind_function_expression.cpp`).

3. **Why serialize the config into the first argument (a JSON literal)?**
   - Macros can only be resolved at rewrite time, because binding a macro's expression requires the `ExpressionBinder`, and the internal function's bindFunc has no access to the binder. So the rewrite step freezes the resolved config into a literal and passes it down.
   - The side effects are good: EXPLAIN shows the model and batch size used by each LLM call directly. The expression's unique name also changes with the config, so calls with different configs are not merged as the same expression.

4. **Why `selectFunc` must be implemented**
   - Functions in WHERE go through `FunctionExpressionEvaluator::selectInternal`. If `selectFunc` is empty, the engine falls back to calling `execFunc`, but **without passing bindData** (`src/expression_evaluator/function_evaluator.cpp:46-58`), so the runtime would be unreachable.
   - `selectLlmCall` first copies the candidate positions into a local array and then compacts them back into the SelectionVector's buffer, because the SelectionVector passed in may be the very same object as the one in the input vector's state. This matches what the engine's own `updateSelectedPos` does.
   - When all inputs are flat, it just returns true/false without modifying the SelectionVector, following the engine's convention.

5. **Why isn't `llm_agg` a real aggregate function?**
   - Ladybug aggregate functions can only have one input vector, have no access to bindData in the update/finalize phases, and finalize one group at a time with no hook for batching. As an aggregate function, every group would need its own LLM call, with no possibility of packing, concurrency, or deduplication.
   - After rewriting to `_LLM_AGG_CALL(collect(x))`, the engine first uses the existing `collect` to gather each group's values into a list, and the LLM call becomes a scalar expression over the aggregate result. This lets multiple groups be packed, sent concurrently, and deduplicated just like ordinary rows.
   - `bindCollect` builds the `collect` expression by hand, replicating the logic of `ExpressionBinder::bindAggregateFunctionExpression`, because that interface only accepts parse trees, while the arguments a rewrite function receives are already bound.

6. **NULL semantics**: if any input is NULL, the row is not sent to the model and the result is NULL; in WHERE, the row is filtered out. This matches the convention of most SQL/Cypher functions ("NULL in, NULL out") and avoids paying for empty inputs.

### 3.9 `src/function/llm/llm_table_functions.cpp` (added, 153 lines)

| Struct / function | Line | Purpose |
|---|---|---|
| `LlmGenerateBindData` | 18 | Holds the column definitions and the runtime; the row count is unknown at bind time, so it is initially set to 0 |
| `LlmGenerateSharedState` | 30 | Inherits from `SimpleTableFuncSharedState` and holds all rows generated by the model |
| `bindGenerate` | 37 | Reads the two literal arguments, parses the template (no `{{}}` inputs allowed), resolves the model config, loads the key, and defines the result columns from the output fields (`YIELD` renaming is supported) |
| `initGenerateSharedState` | 63 | Calls `runtime->generate()` only **at execution time**, which determines the row count |
| `generateTableFunc` | 69 | Writes rows into the output vectors, one morsel at a time |
| `LlmUsageBindData / bindUsage` | 90 / 99 | 7 INT64 columns: calls, input_rows, llm_rows, cache_hits, failed_rows, prompt_tokens, completion_tokens |
| `usageTableFunc` | 113 | Reads and resets the counters; `cache_hits = input_rows − llm_rows` |

**Why**:
- **The model is called at execution time (not bind time)**, so EXPLAIN or prepared statements incur no cost. Ladybug's `SimpleTableFunc` by default requires the row count to be known at bind time, so a custom shared state is used that calls the model and determines the row count during initialization.
- `llm_generate` only accepts literal arguments, because Ladybug table function arguments can only be literals, parameters, or patterns. To generate rows per input row, use an `llm()` that returns a LIST together with `UNWIND`.
- **`llm_usage` resets on each read**, which is convenient for experiments: call it once to reset, run the query, then call it again to read that query's usage.

### 3.10 `src/function/function_collection.cpp` (modified, +6 lines)

**Change**: adds the header include at line 18, and registers the functions in the built-in function table at lines 259–262:
```cpp
REWRITE_FUNCTION(LlmFunction), REWRITE_FUNCTION(LlmAggFunction),
SCALAR_FUNCTION(LlmCallFunction), SCALAR_FUNCTION(LlmAggCallFunction),
TABLE_FUNCTION(LlmGenerateFunction), TABLE_FUNCTION(LlmUsageFunction),
```
**Why**: at startup, `Catalog::registerBuiltInFunctions` reads this table and puts the functions into the catalog. The registered kind determines which binding path the binder takes (`bind_function_expression.cpp:24-44`): `LLM` and `LLM_AGG` are registered as REWRITE and rewritten at bind time; the two internal functions are registered as SCALAR; the remaining two are registered as TABLE, for use with `CALL`.

### 3.11 `src/include/function/scalar_function.h` (modified, +2 lines)

**Change**: `ScalarFunction` gets a new field `bool isExpensive = false;` (line 33), with a comment. `_LLM_CALL` and `_LLM_AGG_CALL` set it to true (`llm_functions.cpp:328`).
**Why**:
- The engine previously had no notion of "expensive" or "volatile" functions at all; the only related check was `ExpressionVisitor::isRandom`, which hard-codes the two function names `rand` and `gen_random_uuid`.
- The LLM functions can't be added to `isRandom`: projection planning and the FactorizationRewriter force "random" expressions to execute row by row (flatten all), which would completely defeat batching.
- The new field is currently used to prevent constant folding (see 4.1); **M2's planning layer will also use it** to identify predicates whose placement should be deferred.
- It is an ordinary member of `ScalarFunction`; `copy()` goes through the copy constructor, so it is carried along automatically.

---

## 4. Binder component (`src/binder/`)

### 4.1 `src/binder/expression_visitor.cpp` (modified, +3 lines)

**Change**: in `ConstantExpressionVisitor::visitFunction` (line 313), adds:
```cpp
if (funcExpr.getFunction().isExpensive) {
    return false;
}
```
**Purpose**: functions with the `isExpensive` flag are never treated as constant expressions.
**Why**:
- If all of `llm()`'s arguments are constants (e.g. the prompt has no `{{}}` inputs), the binder considers the whole expression constant and evaluates it early during planning (e.g. `with_clause_projection_rewriter.cpp:91`, `append_unwind.cpp:17`). The result is that **the model is called during EXPLAIN or prepared-statement compilation**, incurring unexpected costs at an uncontrollable time.
- With this check, LLM calls only happen during execution.

---

## 5. Main component (configuration, `src/main/`, `src/include/main/`)

Five new settings, used as `CALL llm_batch_size=8;` and queried with `CALL current_setting('llm_batch_size') RETURN *;`.

| Setting | Type | Default | Meaning |
|---|---|---|---|
| `llm_base_url` | STRING | `https://openrouter.ai/api/v1` | Address of an OpenAI-compatible API service |
| `llm_batch_size` | UINT64 | 16 | Number of rows packed into one request |
| `llm_threads` | UINT64 | 16 | Number of concurrent in-flight requests |
| `llm_max_calls` | UINT64 | 1000 | Maximum number of requests per llm expression in one query (cost protection) |
| `llm_timeout_ms` | UINT64 | 120000 | Read timeout per request (milliseconds) |

### 5.1 `src/include/main/client_config.h` (modified, +16 lines)

**Change**: `ClientConfigDefault` gets 5 new default-value constants (lines 77–82); `ClientConfig` gets 5 new fields (lines 130–139), all commented.
**Why**: all of Ladybug's session-level settings are stored in `ClientConfig`, with their defaults collected in `ClientConfigDefault`. These were added following the existing pattern exactly.

### 5.2 `src/include/main/settings.h` (modified, +35 lines)

**Change**: 5 new setting structs (lines 189–221), each with `name`, `inputType`, `setContext`, and `getSetting`.
**Why**: this is the fixed pattern for Ladybug settings (see `ThreadsSetting`, `HomeDirectorySetting`).

### 5.3 `src/main/settings.cpp` (modified, +53 lines)

**Change**:
- `setContext` / `getSetting` implementations for the 5 settings.
- A new static helper `getPositiveUint` (line 376): throws `RuntimeException("<setting name> must be at least 1.")` when the value is 0.
**Why**: a batch size, concurrency, call limit, or timeout of 0 makes no sense and would cause infinite loops or make every query fail, so it is rejected when the setting is set.

### 5.4 `src/main/db_config.cpp` (modified, +3 / −1 lines)

**Change**: registers the 5 settings in the `options[]` array (lines 30–32). The only deleted line is the previous last entry, whose ending had to change from `};` to a comma; its content is unchanged.
**Why**: only settings registered in this array can be found by `CALL <name>=<value>` and `current_setting()`; `ClientContext::getCurrentSetting` also relies on it for lookups.

**Why the API key isn't a setting**: core settings have no "confidential" flag, so `CALL llm_api_key='...'` could end up in query logs. Extension options do have one (`addExtensionOption(..., isConfidential)`), but M1 is not an extension. So M1 reads the key only from environment variables.

---

## 6. Tests (`test/test_files/function/llm.test`, added, 130 lines)

Ladybug's end-to-end test format: start from an empty database with `-DATASET CSV empty`, create tables and insert data in the file, and write the expected result after each `-STATEMENT`. Everything uses the `mock` model, **so no network or API key is required**, and the tests can run in CI.

| What is tested | What is checked |
|---|---|
| Create Movie, Review, and REVIEWS (MANY_ONE); insert 2 movies and 6 reviews (3 with identical text, 1 with NULL text) | Test data |
| Semantic selection `WHERE llm('mock', 'is {{r.text}} {negative BOOLEAN}')` | Results are 2 and 4; the NULL row is filtered out |
| `llm_usage` | `calls=1, input_rows=5, llm_rows=3, cache_hits=2, failed_rows=0` (deduplication works; NULL is not sent) |
| Multi-output projection | Returns a STRUCT of the form `{genre: cops, words: 24}` |
| `WITH … AS info RETURN info.genre, info.words` | STRUCT field access |
| `UNWIND llm(… LIST<STRING> …)` | Semantic UNWIND expands into 5 rows |
| `llm_agg` | One answer per group (`3 values`, `2 values`) |
| `llm_generate` | Generates 3 rows with correct column types |
| `CALL llm_batch_size=2` + `current_setting` | Setting reads and writes |
| Projection with batch size 2 + `llm_usage` | 3 distinct texts in 2 batches: `calls=2` |
| `CREATE MACRO mockmodel() AS {model: 'mock:v1', batch_size: 1}` | The macro config takes effect (`calls=2, llm_rows=2`) |
| `llm_max_calls=1` with batch size 1 | Triggers cost protection, with an accurate error message |
| Non-literal prompt / `llm_agg` prompt containing `{{}}` | Error at bind time, with an accurate message |

---

## 7. Tool scripts (`scripts/llm/`, added)

### 7.1 `load_semantic_movies.py` (157 lines)

Converts the SemanticMovies CSVs in `ipdb/benchmark/semantic_benchmark/data` (the data used by the iPDB paper: a subset of JOB plus Rotten Tomatoes reviews) into a graph and imports it with the lbug shell:
```
Movie(id, title, runtime, plot, genre_gt, lang_gt)
Person(id, name, gender)
Review(id, text, critic, top_critic, created_on, sentiment_gt)
(Person)-[:WORKED_ON {role, note}]->(Movie)   MANY_MANY
(Review)-[:REVIEWS]->(Movie)                 MANY_ONE
```
**Data issues handled**:
- The source `movie.csv` has duplicate movie ids; these are deduplicated by id.
- Newlines inside fields are replaced with spaces so that Ladybug's parallel CSV reader can split the file.
- `QUOTE` and `ESCAPE` are specified explicitly.
- The cast/crew relationship table is named `WORKED_ON`, because `CAST` is a reserved word in Cypher.
- Columns with the `_gt` suffix are ground-truth columns, used only for evaluation; they must not be put into prompts.

**Why this dataset**: it is exactly the data used by the iPDB paper, so queries can be compared directly. It comes with ground truth (review sentiment, movie genre and language), so accuracy can be computed. It also naturally has both a MANY_ONE (Review→Movie) and a MANY_MANY (Person→Movie) relationship, which is exactly what M2 needs to validate the primary-key-side and foreign-key-side rules.

### 7.2 `eval_semantic_movies.py` (98 lines)

Uses `llm()` to judge whether each of the first N reviews (ordered by id) is negative, compares the answers against `sentiment_gt`, and reports accuracy, precision, recall, F1 (for the negative class), the confusion matrix, `llm_usage`, and elapsed time. Batch size, concurrency, and model can all be set through arguments, for experiments on the trade-offs between batch size, accuracy, and call count.

---

## 8. Docs (`docs/`, added)

| File | Contents |
|---|---|
| `llm_semantic_operators.md` | Feature description: functions, prompt syntax, model config, settings, execution, known limitations |
| `llm_m1_reproduction.md` | Testing and reproduction steps (with expected output and measured results), clearing data, the Explorer web UI, regression tests, FAQ |
| `llm_m1_changes.md` | This document (Chinese original) |

---

## 9. Components not changed, and why

| Component | Directory | Why M1 doesn't change it | Planned phase |
|---|---|---|---|
| Parser | `src/antlr4/`, `src/parser/` | `llm(...)` is an ordinary function call that the existing grammar already parses | M5: add `LLM m PROMPT '...'` syntactic sugar, rewritten into `llm()` in the transformer |
| Planner | `src/planner/` | M1's goal is to get the functionality working first and obtain a "no placement optimization" baseline | M2: hold back expensive predicates, add filter costs, place by primary-key/foreign-key side |
| Optimizer | `src/optimizer/` | Same as above | M2/M4: semantic predicate placement, cost-based ordering, SIP direction, semantic join decomposition |
| PlanMapper / physical operators | `src/processor/` | The functions can already batch within a single vector | M3: new SEMANTIC operators for cross-vector, cross-thread batching, plus LIMIT early stopping |
| Storage | `src/storage/` | Semantic results can be persisted with the existing `ALTER TABLE` + `SET` | M4: as needed |
| Catalog entry types | `src/catalog/` | Model configs use zero-argument macros for now | M5: a proper `CREATE LLM MODEL` entry |

**M1's planning behavior (the baseline)**, confirmed with `EXPLAIN`:
- An `llm()` predicate that references only one node variable is always placed directly on that node's `SCAN_NODE_TABLE` (`src/planner/plan/plan_join_order.cpp:383-385`), i.e. "always push down".
- If the hash join uses a probe-to-build SIP semi-mask, the scan only reads nodes that can be reached, which is equivalent to iPDB §6.9's "evaluate late on the primary-key side + deduplicate". But whether the semi-mask is used is a cost-based decision that doesn't know LLMs are expensive (`src/planner/plan/append_join.cpp:41`: it is disabled when the probe side is more than 5× the build side).
- Measured: when querying the negative reviews of Titanic (12 reviews), turning off the semi-mask sends 83,706 rows to be judged (5,248 calls), while turning it on sends only 9 rows (1 call). This is the problem M2 sets out to solve.

---

## 10. Summary of key design decisions

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| 1 | Code lives in the core, in `src/function/llm/` | An extension | Extensions can't change the planner/optimizer; the extension submodule isn't checked out |
| 2 | M1 doesn't change syntax; uses `llm('model','prompt')` | Add `LLM … PROMPT` syntax first | Changing syntax requires regenerating the ANTLR parser; the function form already covers all semantic operators; syntactic sugar is deferred to M5 |
| 3 | Rewrite function + internal scalar function | A single scalar function | Only a rewrite function has access to the ExpressionBinder, and so can bind the `{{}}` placeholders in the prompt |
| 4 | Runtime held by a `shared_ptr` in bindData | In ClientContext or a global | Automatically shared across all threads and evaluator copies, with the same lifetime as the expression, and no changes to the execution layer |
| 5 | New `isExpensive` flag | Reuse `isRandom` | `isRandom` forces row-by-row execution, which defeats batching |
| 6 | `llm_agg` = `collect()` + scalar function | An aggregate function | An aggregate's finalize handles one group at a time and has no access to bindData, so it can't batch |
| 7 | Align batch replies by row id | Align by order (iPDB's approach) | A dropped or reordered row affects only that row instead of shifting the whole batch |
| 8 | Row-level problems return NULL; system-level errors fail the query | Always return NULL | Avoids "all results are NULL and nobody knows why" |
| 9 | Model config via zero-argument macros | A new catalog entry | Macros are already persisted; a new entry type would touch about 12 core files, so it is deferred to M5 |
| 10 | API key read only from environment variables | An `llm_api_key` setting | Core settings have no confidential flag, so the key might show up in logs |
| 11 | `llm_generate` calls the model at execution time | At bind time | EXPLAIN and prepared statements should not incur costs |
| 12 | Call limit (default 1000) | No limit | M1 doesn't optimize predicate placement, so it's easy to send thousands of requests by accident on a large table |
| 13 | Offline mock model | Test only with real calls | Tests need to be deterministic, free, and able to run in CI; the mock goes through the same parsing code |

---

## 11. Verification results (2026-09-29)

### 11.1 Build
- `make test-build-release EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"` succeeds. A full baseline build takes about 6 minutes (10-core Mac).
- The new code introduces no new compiler warnings, and it was formatted with clang-format 18 as the repository requires.

### 11.2 End-to-end tests
- `function~llm.LlmSemanticOperators` passes. It was deliberately run with the API key environment variable removed, which shows that the mock path doesn't depend on the network.

### 11.3 Full regression suite (`ctest`)
- 2,845 tests in total: **1,661 passed, 1,182 failed**.
- Every failure was classified, and **all** of them come from the `dataset` submodule not being checked out:
  - 1,174 report `dataset/.../*.cypher doesn't exist` or `Table ... does not exist`;
  - 6 parquet-variant tests need the dataset to be converted to parquet first, and with the dataset missing the conversion produced nothing;
  - 2 `CopyTest`s read `dataset/snap/twitter/csv/twitter-nodes.csv`.
- None of the tests that could run failed. To run the rest, first run `git submodule update --init dataset`.

### 11.4 Real model calls (OpenRouter, `google/gemini-2.5-flash`)
- Semantic selection, STRUCT output, and `llm_generate` all produce correct results. The 3 queries made 3 requests in total, and only 4 of the 6 input rows were sent to the model (deduplication works).
- **SemanticMovies sentiment classification** (the first 200 reviews by id):
  - 8 have no text; by design they are not sent, and their result is NULL;
  - the remaining 192: accuracy 0.911, precision 0.744, recall 0.842, F1 for the negative class 0.790;
  - **only 12 requests** (16 rows per batch), all 12 in parallel, 1.9 seconds in total, `failed_rows=0`.

### 11.5 Per-hop semantic pruning on variable-length paths (mock model)
Small graph: a→b ("great colleague"), b→c ("awful neighbor"), a→d ("nice friend").
```cypher
MATCH (x:U {name:'a'})-[e:F*1..3 (r, n | WHERE NOT llm('mock', 'is {{r.note}} {bad BOOLEAN}'))]->(y:U)
RETURN y.name;
```
- The result is b and d: the negative edge b→c is pruned during traversal, so c is unreachable.
- `llm_usage`: `calls=2, input_rows=5, llm_rows=3`. Edges were judged 5 times during traversal, but only 3 distinct texts were sent to the model, which shows that the shared cache works across evaluator rebuilds.

---

## 12. Known limitations

1. **No planning-layer optimization**: single-variable predicates are always placed on the node scan, and whether the cost is high or low depends on whether the SIP semi-mask happens to be enabled (see Section 9). → M2
2. **Flat inputs can't be packed**: batching only happens within one vector (up to 2048 rows). After a join, the input is often flat, one row at a time (measured: 9 rows take 9 calls; accumulating them with a `WITH … LIMIT` in between brings it down to 1 call). → M3
3. **Duplicate requests across threads**: when two threads encounter the same new input at the same time, each may request it.
4. **Cache scope**: the cache belongs to the bound expression and is not shared across queries, nor between two occurrences of the same `llm()` written twice in one query.
5. **LIMIT can't stop early**: LIMIT can't be pushed down to a semantic filter, and `RETURN llm(x) ORDER BY y LIMIT k` calls the LLM on all rows first. → M3
6. **Relationship predicates in variable-length paths**: `(r, n | WHERE llm(...))` has been tested and works (see 11.5), pruning hop by hop during traversal. But the evaluator is rebuilt repeatedly during traversal and the same edge is judged multiple times; for now, the shared cache prevents repeated model calls. → Dedicated handling in M4 (e.g. having semantic node predicates judge only the nodes actually reached).
7. **The API key can only be provided through environment variables.**

---

## Appendix A: Related changes outside `ladybug/`

| Location | Change | Reason | In the francis repository? |
|---|---|---|---|
| `explorer/` (LadybugDB/explorer) | `@ladybugdb/core` and `@ladybugdb/wasm-core` in `package.json` and `package-lock.json` bumped from 0.19.1 to 0.21.0 | The engine in the official explorer image can read storage versions up to 43, while our 0.21.0 build writes version 47; after the upgrade it can open the databases we generate (though without `llm()`) | Yes |
| `ipdb/` (purduedb/iPDb) | No content changes; it was just moved as a whole from the repository root into `ipdb/` | Keeps iPDb and ladybug in separate directories | Yes |
| `~/lbug_data/` | Databases and CSVs generated by the reproduction steps | Data files that can be deleted and regenerated at any time | No (outside the repository) |

## Appendix B: Commands to view the changes

The M1 changes were imported into the francis repository together with the whole `ladybug/` directory, and the repository has no copy of upstream LadybugDB to compare against, so `git diff` can't show what M1 changed relative to upstream. You can view the changes like this:

```bash
cd ~/Desktop/iPDb/ladybug
ls src/function/llm src/include/function/llm scripts/llm test/test_files/function/llm.test

# Compare with upstream LadybugDB: clone a separate copy and check out the baseline commit d7225cea5
git clone https://github.com/LadybugDB/ladybug.git ~/ladybug-upstream
git -C ~/ladybug-upstream checkout d7225cea5
diff -rq ~/ladybug-upstream/src ~/Desktop/iPDb/ladybug/src   # list the files that differ: the 8 modified core files + the new llm/ directory
diff -ru ~/ladybug-upstream/src ~/Desktop/iPDb/ladybug/src   # the actual diff
```
