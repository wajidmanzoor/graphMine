# LadybugDB Semantic Operators: M1–M3 Phase Plan

This document describes the three phases of implementing iPDB-style LLM semantic operators in LadybugDB (formerly Kuzu, a Cypher graph database): the goal of each phase, the corresponding sections of the iPDB paper, the Ladybug components to be changed, and how each phase is validated.

- References: the iPDB paper (Kumarasinghe et al., arXiv:2601.16432); Marton et al., relational algebra for openCypher (arXiv:1705.02844)
- Baseline: LadybugDB 0.21.0 (commit `d7225cea5`); the code is in the `ladybug/` directory of the private repository francis (locally `~/Desktop/iPDb`), on the `main` branch
- Status (2026-10-03): **M1 and M2 are done** (M2a–M2d and the M2f evaluation; based on the evaluation, M2e is not needed); M3 has not been started
- **Renumbering (2026-09-30)**: the original M2 (planning layer) and M3 (execution layer) were merged into a single M2, numbered M2a, M2b, ... below; the original M4 became M3, and the original M5 became M4. The M1 documents keep the numbering in use when they were written.
- **M4 dropped (2026-10-01)**: the planned M4 was "syntax and catalog", which would have made the syntax identical to iPDB's (`CREATE LLM MODEL`, `WHERE LLM gemini PROMPT '...'`, `AGG LLM`, with model definitions stored in the catalog). The existing `llm()` / `llm_agg()` function syntax plus model macros is already readable enough, so this will not be done.
- Related documents: [llm_m1_changes_en.md](llm_m1_changes_en.md) (M1 change log), [llm_m2_changes_en.md](llm_m2_changes_en.md) (M2 change log), [llm_m1_reproduction_en.md](llm_m1_reproduction_en.md) (reproduction steps), [llm_semantic_operators.md](llm_semantic_operators.md) (feature description, in Chinese)

---

## 1. Overall approach

### 1.1 Ladybug's components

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

| Component directory | Files | Role | Key files | Changed in which phase |
|---|---|---|---|---|
| `antlr4` | 3 | Cypher grammar definition. The generated parser is committed in `third_party/antlr4_cypher/` | `Cypher.g4`, `keywords.txt` | Not changed |
| `parser` | 37 | Uses ANTLR to parse Cypher text into a syntax tree, which the Transformer then turns into `Statement` / `ParsedExpression` | `parser.cpp`, `transformer.cpp`, `transform/` | Not changed |
| `binder` | 85 | Resolves variables, properties, functions, and types against the catalog; builds the MATCH pattern into a QueryGraph and splits WHERE on AND; outputs a `BoundStatement` | `binder.cpp`, `bind/`, `bind_expression/`, `expression_visitor.cpp` | M1 (one change), M2 (`isExpensive` detection) |
| `catalog` | 17 | Schema objects: node tables, relationship groups (including multiplicity), functions, macros, sequences, types, indexes, graphs | `catalog.cpp`, `catalog_entry/` | Not changed (model configs are stored as M1's zero-argument macros) |
| `planner` | 101 | Generates the logical plan: plans per query part; enumerates join orders for MATCH with dynamic programming; cost model and cardinality estimation | `planner.cpp`, `plan/plan_join_order.cpp`, `join_order/cost_model.cpp`, `join_order/cardinality_estimator.cpp`, `operator/` | M2 |
| `optimizer` | 24 | Runs about 18 rewrite steps in a fixed order: filter/projection/LIMIT push-down, SIP semi-masks for hash joins, TopK, factorization, etc. | `optimizer.cpp`, `filter_push_down_optimizer.cpp`, `acc_hash_join_optimizer.cpp` | M2, M3 |
| `processor` | 205 | `map/`: the PlanMapper, which translates logical operators into physical operators; `operator/`: physical operators (scan, extend, filter, projection, hash join, aggregation, sort, recursive extend, etc.); `processor.cpp`: splits pipelines at sinks and executes them with multiple threads; `result/`: result tables | `processor.cpp`, `map/plan_mapper.cpp`, `operator/` | M2, M3 (recursive extend) |
| `expression_evaluator` | 13 | Evaluates expressions (functions, CASE, literals, references, etc.) over vectors; one copy per thread | `function_evaluator.cpp` | Not changed (M1 runs through its interfaces) |
| `function` | 193 | All built-in functions: scalar, aggregate, rewrite, and table functions; GDS graph algorithms (`gds/`); the function registry | `function_collection.cpp`, `llm/` (added in M1) | M1 (the bulk of it) |
| `graph` | 6 | Graph abstraction used by GDS and variable-length path traversal | `on_disk_graph.cpp` | M3 |
| `storage` | 143 | Node tables (columnar, by node group), relationship tables (CSR, one forward and one backward copy), buffer management, WAL, checkpointing, statistics, indexes | `table/`, `wal/`, `stats/`, `buffer_manager/` | M3 (optional) |
| `transaction` | 4 | Transaction management (MVCC), commit and rollback | `transaction.cpp` | Not changed |
| `main` | 19 | Public interfaces and the query lifecycle: `Database`, `Connection`, `ClientContext`, settings | `client_context.cpp`, `settings.cpp`, `db_config.cpp` | M1 (5 settings), M2 (`semantic_placement`, `semantic_batching`) |
| `common` | 99 | Shared foundations: types and values, `ValueVector`, `DataChunk`, exceptions, file system, task scheduling (`task_system/`), serialization | — | Not changed |
| `extension` | 9 | Installing and loading extensions, and extension points (Transformer/Binder/Planner/Mapper hooks). Extension sources live in the separate submodule `extension/` | `extension.cpp`, `extension_installer.cpp` | Not changed (M1 reuses its function for locating CA certificates) |
| `c_api` | 11 | C API | — | Not changed |

Outside `src/` there are also:
- `third_party/`: third-party code such as the ANTLR-generated parser, httplib, and yyjson;
- `tools/`: the command-line shell and the language bindings (submodules);
- `test/`: tests;
- `scripts/`: scripts;
- `extension/`: a submodule, not checked out locally;
- `dataset/`: test data for the regression suite, downloaded locally from `https://github.com/ladybugdb/dataset` on 2026-09-30; it is ignored in `.gitignore` and not committed.

### 1.2 "Function layer / planning and execution" are this document's own terms

These names were chosen to summarize which part each phase mainly changes; **they are not layers defined by Ladybug**, which only has the component directories listed above. The mapping is:

| Term in this document | Corresponding Ladybug components | Notes |
|---|---|---|
| Function layer (M1) | Mainly `function`, plus small parts of `binder` and `main` | Ladybug has a built-in function component but does not call it a "layer". Functions are registered in the catalog, bound by the binder, and executed by `expression_evaluator`, so M1 actually spans several components |
| Planning and execution (M2) | `planner` (including the cost model and cardinality estimation) + `optimizer` + `processor` (including the PlanMapper in `map/` and the physical operators in `operator/`) | Ladybug treats these as several separate, consecutive stages. This document combines them into one phase because they solve the same optimization problem: **how to arrange the logical and physical operators so that queries run faster and use fewer tokens**. The M2a measurements also show that the two can't be separated: where a predicate is placed determines whether its input is flat, and whether the input is flat determines whether it can be batched |

"Logical plan", "physical plan", and "planner / optimizer / processor" are general database terms, and Ladybug uses them directly as directory names. When presenting this work, it is best to say: **M1 changes the function component, M2 changes the planner, optimizer, and processor, and M3 adds further optimizations**, which maps onto the code directories.

### 1.3 Why build this on Ladybug

iPDB adds semantic operators to SQL on top of DuckDB, optimizing LLM calls as first-class relational operators. Doing the same on Ladybug has the advantage that **Cypher doesn't need to be translated into SQL**: every relational graph algebra operator in the Marton paper has a direct counterpart among Ladybug's logical operators (`SCAN_NODE_TABLE`, `EXTEND`, `RECURSIVE_EXTEND`, `FILTER`, `HASH_JOIN`, ...), so semantic operators can be attached to them directly.

A graph database also brings research questions that don't arise in SQL:
- **Primary-key/foreign-key information is declared.** REL TABLEs declare their multiplicity (MANY_ONE, etc.), and the planner's statistics include `boundKeysUnique` for each relationship direction (each node has at most one edge, seen from this side). iPDB §6.9's "primary-key side / foreign-key side" rules can use this information directly.
- **The traversal start point and direction are the join order.** Where a semantic predicate goes has to be decided together with which node the traversal starts from.
- **Per-hop predicates on variable-length paths can prune during traversal.** Here, even with deduplication, pushing down is often cheaper than pulling up, the opposite of §6.9's conclusion.
- **Factorized execution** affects how many rows each call gets, and therefore whether rows can be batched (confirmed by the M2a measurements; see 3.2).

The three phases follow a "make it work first, then optimize" order:

| Phase | Topic | Ladybug components changed | iPDB counterpart | Status |
|---|---|---|---|---|
| M1 | Function layer: semantic operators run | `function`, `binder` (small), `main` | §2 (semantic operators), §5.1–5.4 (intra-operator optimizations) | ✅ Done |
| M2 | Planning and execution: where semantic operators go and how they run | `planner`, `optimizer`, `processor`, `binder` (small), `main` | §4 (the PREDICT operator), §5.2 multi-row marshaling, §5.5 pullup, §5.6/§6.9 ordering of selections and joins, §5.7 LIMIT early stopping, §5.8 ordering (partly) | ✅ Done (M2a–M2d, M2f) |
| M3 | Advanced optimizations: semantic joins, cost-based ordering, variable-length paths | `optimizer`, `graph`, `processor` (recursive extend), `storage` (optional) | §5.8 cost-based ordering, §5.9 semantic join decomposition | To do |

**Dependencies**: M1 → M2 → M3.

---

## 2. M1: Function layer, the `function` component (done)

### Goal
Make every semantic operator runnable in Cypher **without changing syntax or planning**, and implement iPDB's intra-operator optimizations. This also produces a "no placement optimization" baseline for later phases to compare against.

### Features implemented
| Semantic operator | Cypher form |
|---|---|
| Semantic selection σˢ | `WHERE llm('model', 'is {{r.text}} {negative BOOLEAN}')` |
| Semantic projection πˢ (multiple outputs give a STRUCT) | `RETURN llm('model', 'extract the {genre STRING} and {year INT64} from {{m.plot}}')` |
| Semantic UNWIND ωˢ | `UNWIND llm('model', 'list the {themes LIST<STRING>} in {{m.plot}}') AS t` |
| Semantic aggregation γˢ | `RETURN d.name, llm_agg(m.plot, 'model', 'summarize the {style STRING}')` |
| Semantic relation ρˢ | `CALL llm_generate('model', 'list {label STRING} and {description STRING}')` |
| Per-hop semantic predicates on variable-length paths | `-[:F*1..3 (r, n \| WHERE llm('model', '... {{r.note}} ...'))]->` |

### Main approach
- `llm()` is a **rewrite function**: at bind time it binds the `{{var.prop}}` placeholders in the prompt as child expressions and produces the internal scalar function `_llm_call(...)`. The downstream planner, mapper, and execution layer treat it as an ordinary function.
- The runtime (LlmRuntime) lives in the function's bindData, is shared by all threads, and handles:
  - deduplication (§5.1);
  - multi-row marshaling by `llm_batch_size` (§5.2);
  - concurrency by `llm_threads` (§5.4);
  - structured output, aligning replies by row id, retrying missing rows one at a time, and HTTP retries.
- Each llm expression has a cap on the number of calls (`llm_max_calls`, default 1000), and there is an offline mock model for testing.

### Results
- The end-to-end tests pass. All 1,661 regression tests that could run at the time of M1 passed, and the other 1,182 couldn't run because `dataset` was missing; after `dataset` was downloaded on 2026-09-30, 2,844 of 2,845 pass (the one failing parquet test is unrelated to LLMs and was already failing before any code changes).
- Judging the sentiment of 200 reviews (192 of which have text) on the SemanticMovies dataset with `google/gemini-2.5-flash`: accuracy 0.911, F1 for the negative class 0.790, **12 requests, 1.9 seconds**.

### Problems exposed by M1 (the starting point for M2)
1. **Always push down**: single-variable semantic predicates are always placed on the node scan. For the query "negative reviews of Titanic", 83,706 rows must be judged with the SIP semi-mask off (5,248 calls), but only 9 rows with it on (1 call). Whether it's cheap depends entirely on whether the semi-mask happens to be on. → **M2a** (placement), **M2c** (cost-based choice) (solved)
2. **Flat inputs can't be batched**: in a RETURN after a join, 9 rows take 9 calls. → **M2b** (solved)
3. **LIMIT can't stop early**, and `RETURN llm(x) ORDER BY y LIMIT k` calls the LLM on all rows first. → **M2d** (solved)

---

## 3. M2: Planning and execution (`planner` + `optimizer` + `processor`): where semantic operators go and how they run

### 3.1 Goal and sub-phases
Make the system **aware that semantic operators are expensive**, and save on two fronts at once:
- **Where they go (logical plan)**: pull up when pulling up is right; evaluate first on the foreign-key side when that is right; evaluate late on the primary-key side, with deduplication. Reproduce the conclusions of iPDB §5.5 and §6.9, using the graph database's multiplicity and degree statistics to make the decisions. This is the core research contribution of the project.
- **How they run (physical plan)**: wherever a predicate is placed, each call should get a whole batch of inputs whenever possible; stop as soon as the LIMIT is satisfied.

| Sub-phase | Contents | Components changed | Status |
|---|---|---|---|
| **M2a** | Placement: `semantic_placement = pushdown / pullup` | `binder` (`isExpensive`), `planner`, `main` | ✅ 2026-09-30 |
| **M2b** | Cross-vector batching: `semantic_batching`; flat inputs are accumulated into batches before calling the model | `planner` (reuses `ACCUMULATE`) | ✅ 2026-09-30 |
| **M2c** | Cost model and automatic placement: `semantic_placement = cost` (the new default); expensive predicates always run after cheap ones; cross-thread deduplication in the runtime | `planner` (cost, cardinality), `optimizer` (filter ordering, aggregation push-down), `function` (runtime) | ✅ 2026-09-30 |
| **M2d** | LIMIT early stopping: `semantic_limit`; LLM projections that aren't sort keys (including `llm_agg`) are moved after ORDER BY / LIMIT; cost mode takes LIMIT into account | `optimizer`, `planner`, `processor` | ✅ 2026-10-01 |
| **M2e** | Dedicated semantic operators SemanticBuild / SemanticProbe: global deduplication, centrally scheduled concurrency | `planner`, `processor` | Not doing it: cross-batch deduplication was solved by M2c, parallelism was solved by M2f's request pool, and neither dataset showed the bottlenecks it was meant to address |
| **M2f** | Evaluation: compare pushdown / pullup / cost on SemanticMovies and LDBC SNB; the Van Gogh routes scenario on OpenFlights (3.7); show each semantic operator's call count, tokens, and time in PROFILE | `main`, `processor`, `planner`, `function` | ✅ 2026-10-03 |

### 3.2 Results of M2a–M2d (details in [llm_m2_changes_en.md](llm_m2_changes_en.md))
- **M2a**: `pullup` places predicates containing `llm()` after all joins of the MATCH (using the planner's existing "remaining predicates" path); cheap predicates still stay on the scan, and `OPTIONAL MATCH` semantics are unchanged.
- **Problem found in the M2a measurements**: rows after pullup are flat, so it is one request per row. As soon as the semi-mask takes effect, pullup is actually worse (Big Sleep: 1 call vs 6; Roger Ebert × crime films: 52 calls vs 808, 5.6 s vs 269 s).
- **M2b**: if the input of an expensive expression doesn't come directly from a node scan, an `ACCUMULATE` is inserted first, which stores the rows in a factorized table and then reads them back in batches of up to 2,048 rows. It reuses an existing operator and adds no new physical operators.
- **After M2b** (Gemini 2.5 Flash):

| Query | M1 default | pullup (M2a, no batching) | pullup + batching (M2b) |
|---|---|---|---|
| Big Sleep negative reviews, semi-mask on | 1 call | 6 calls | **1 call** |
| Big Sleep negative reviews, semi-mask off | 5,246 calls (pushdown) | 6 calls | **1 call** |
| Roger Ebert × crime films (semi-mask on) | 52 calls, 5.6 s | 808 calls, 269 s | **51 calls, 7.2 s** |
| `RETURN llm(...)` after a join (Titanic, 9 rows) | 9 calls, 6.3 s | — | **1 call, 1.1 s** |

- **Conclusion**: with deduplication and batching, pullup never has to ask more distinct questions than pushdown (the rows that make it past the join all come from scanned rows). The remaining differences are mainly the extra join and materialization overhead, plus small differences in the answers caused by different batch composition.
- **M2c**: plans both placements, estimates how many **distinct inputs** each would send (predicting whether a semi-mask will narrow the scan, using relationship multiplicity to decide whether nodes repeat after a join, and using column statistics as an upper bound), and chooses by "distinct inputs × 10,000 + join cost". In addition: expensive predicates always run after cheap ones, ANDs in `WITH ... WHERE` are split, and expensive predicates are no longer pushed below aggregations; the runtime no longer re-requests inputs another thread is already asking about.
- **After M2c** (Gemini 2.5 Flash, default settings):

| Query | pushdown | pullup | cost's choice |
|---|---|---|---|
| Big Sleep negative reviews, semi-mask on | 1 call | 1 call | pushdown, 1 call |
| Big Sleep negative reviews, semi-mask off | 5,246 calls | 1 call | **pullup, 1 call** |
| Roger Ebert × crime films, semi-mask on | 52 calls, 3.9 s | 51 calls, 7.2 s | pushdown, 52 calls |
| Movies of reviews containing "masterpiece" × crime films, semi-mask on | 313 calls, 35 s | 13 calls, 1.7 s | **pullup, 13 calls, 2.0 s** |
| Movies with ≥ 50 reviews × crime films (before / after splitting the AND) | — | — | 190 calls → **35 calls** |
| Movies of 4 critics × crime films, pullup (before / after runtime deduplication) | — | 2,079–2,093 inputs → **1,845** | — |

- **M2d**: a semantic filter below a LIMIT judges rows in slices and stops once the total number of rows passed across all threads is enough; LLM projections that aren't sort keys are moved after ORDER BY / LIMIT; cost mode knows that pulling up enables early stopping.
- **After M2d** (Gemini 2.5 Flash; "on" is `semantic_limit=true`, i.e. the default M2d behavior, and "off" is `semantic_limit=false`, i.e. the behavior before M2d):

| Query | On | Off |
|---|---|---|
| `WHERE llm(...) RETURN ... LIMIT 10` (single table) | 52 calls, 210 rows, 13 s | 1,918 calls, 20,652 rows, 114 s |
| `RETURN m.title, llm(...) ORDER BY m.title LIMIT 5` | 1 call, 5 rows, 2 s | 459 calls, 4,999 rows, 145 s |
| Reviews + movie titles, `WHERE llm(...) ... LIMIT 10` | 37 calls (automatic pullup) | 1,722 calls |
| `llm_agg(...) ... ORDER BY m.title LIMIT 3` | 1 call, 3 groups, 1.5 s | 341 calls, 2,943 groups, 410 s |


### 3.3 M2c: Cost model and automatic placement (✅ 2026-09-30; details in Section 5 of [llm_m2_changes_en.md](llm_m2_changes_en.md))

**The original placement rule** (for an expensive predicate that references only node m, as an intuition):
```
Does every hop between m and the rest of the pattern satisfy boundKeysUnique, seen from m's side? (the "many" end of MANY_ONE)
├─ No (primary-key side / many-to-many) ─────────→ judge after the join + deduplicate
└─ Yes → does the other end have a label or property filter?
        ├─ Yes (the join removes many m) ─────────→ judge after the join (pullup, §5.5)
        └─ No (the join removes no rows) ─────────→ attach to m's scan (select first, §6.9 foreign-key side)
```

**What was actually done**: instead of hard-coding this tree, both complete plans, pushdown and pullup, are generated and compared by "distinct inputs × 10,000 + join cost" (`plan_semantic_placement.cpp`). All three cases in the tree fall out of the cost automatically, and the semi-mask, which the tree doesn't cover, is taken into account as well:
| Case | Example (SemanticMovies) | cost's choice |
|---|---|---|
| The join removes no rows | Movies of all negative reviews | pushdown (both sides have the same number of distinct inputs, and pushdown's join cost is lower) |
| The join removes rows, and a semi-mask can narrow the scan | Reviews of Big Sleep, movies of Roger Ebert | pushdown (the semi-mask already narrows the scan to the same nodes) |
| The join removes rows, and no semi-mask applies | The two examples above with the semi-mask off; movies of reviews containing masterpiece | pullup |

The multiplicity statistics (`boundKeysUnique`) are used to decide whether nodes repeat after a join, in order to estimate pullup's distinct inputs.

**Differences from the original plan**:
- The candidates are compared outside the DP rather than inside it: inside the DP, filters have zero cost, and the semi-mask is only decided by the optimizer after the DP.
- No forced semi-mask: cost choosing pullup plus deduplication gives the same number of calls as pushdown with a forced semi-mask, so there's no need to change the SIP rules, which affect all queries.
- Multiple filters are ordered by "expensive ones after all cheap ones" rather than by (1 − selectivity) / cost: all expensive predicates have the same cost, and their selectivity is unknown.
- Three things not in the original plan were also done: ANDs containing llm in `WITH ... WHERE` are split and executed separately; with `semantic_batching` off, cost is computed assuming per-row requests; and the runtime's `inFlight` table makes cross-thread deduplication exact.

**Validation status**:
- ✅ Plan shape: the 7 planner unit tests in `test/planner/semantic_placement_test.cpp`;
- ✅ Call counts: the new CASE `SemanticPlacementCost` in `semantic_placement.test`;
- ✅ Real model: pushdown / pullup / cost compared on SemanticMovies (results in 3.2);
- Moved to M2f: semantic queries over MANY_ONE (HAS_CREATOR, REPLY_OF) and many-to-many (KNOWS, LIKES) relationships on LDBC SNB (`dataset/ldbc-sf01`).

**Open research questions**:
- How to estimate the selectivity of semantic predicates: it is still a constant (0.1, or 0.01 for equality comparisons); options include sampling a few rows, or modeling it from prompt features;
- Correlation: e.g. "messages in French" tend to be concentrated among a few users, and the uniform sampling assumption overestimates pullup's distinct inputs;
- Pullup parallelism: batched rows are concentrated on a few threads, so the same number of calls can be slower than pushdown (3.9 s vs 7.2 s). (Solved in M2f by the request pool and the concurrency cap shared per llm expression.)

### 3.4 M2d: LIMIT early stopping and projection placement (✅ 2026-10-01; details in Section 6 of [llm_m2_changes_en.md](llm_m2_changes_en.md))
- **LIMIT early stopping** (§5.7): the LIMIT push-down optimizer passes skip + limit to the semantic filter directly below the LIMIT; the physical Filter starts with max(2 × rows still needed, one batch size) and doubles the slice each time, stopping once the total number of rows passed across all threads is enough. The original plan worried that M2b's `ACCUMULATE` would materialize all inputs first; in practice the engine just stores the join results one extra time, and model calls still stop at the filter, so it was not changed to segmented reading.
- **Projection placement**: when there is a LIMIT and no DISTINCT, LLM projections that aren't sort keys are moved after the LIMIT, and only their input columns are carried before the sort; the same goes for `llm_agg`, which then only summarizes the remaining groups.
- **Cost mode takes LIMIT into account** (not in the original plan): when there is a single MATCH followed only by a projection with LIMIT, the input count of the predicate at the very top of the plan is capped by the LIMIT, so it pulls up even when the join removes no rows, in order to stop early.
- **Validation**: the number of calls grows with k (LIMIT 1 / 10 / 100: 10 / 52 / 196 calls), matching iPDB Figure 9; with it off, about 20,000 rows are judged regardless of k (one full vector for each of 10 threads).
- **Room for improvement**: when several threads start at once, the first wave judges some extra rows (2,251 rows reached the filter with LIMIT 100). (Solved in M2f: all threads judge only one slice at a time, which brings LIMIT 100 down to about 200 rows.)

### 3.5 M2e: Dedicated semantic operators (optional)
M2b used `ACCUMULATE` to solve the "only one row at a time" problem, and duplicate requests across threads have been solved by M2c's `inFlight` table. The remaining limitations: a batch holds at most 2,048 rows (one morsel), and batched rows are concentrated on a few threads, limiting parallelism. If the M2f evaluation shows these limitations have a noticeable impact, a physical operator equivalent to iPDB's PREDICT operator will be added. (M2f's conclusion: the lack of parallelism has been solved by the request pool, and the 2,048-row cap had no visible impact in the experiments, so M2e is most likely unnecessary.) The original design:
- **SemanticBuild (sink)**: collects all distinct inputs across data chunks and threads into a shared table (deduplicated by input). Once collection is done, it makes batched concurrent calls all at once, following the way HashAggregate finalizes partitions in parallel (`src/include/processor/operator/aggregate/base_aggregate.h`).
- **SemanticProbe**: joins the results back to each row by input key.

| Component | Files | What changes |
|---|---|---|
| Planner | `src/include/planner/operator/logical_operator.h`, new `src/planner/operator/logical_semantic.{h,cpp}`, `src/include/optimizer/logical_operator_visitor.h` | A new SEMANTIC logical operator |
| Mapper | `src/processor/map/plan_mapper.cpp`, new `src/processor/map/map_semantic.cpp`, `src/include/processor/plan_mapper.h` | Mapping to physical operators |
| Processor | New `src/processor/operator/semantic/semantic_build.{h,cpp}`, `semantic_probe.{h,cpp}` | Two new physical operators |

### 3.6 M2f: Evaluation (✅ 2026-10-03; details in [llm_m2f_evaluation_en.md](llm_m2f_evaluation_en.md))
**Part 1: SemanticMovies**
- **Step-by-step comparison**: 14 queries covering the foreign-key side, the primary-key side, two-variable predicates, projections after a join, predicates after an aggregation, LIMIT, projections after a sort, and `llm_agg`. The baseline is the actual M1 program (commit `ab7b266367`, built separately). Across 12 of the queries combined, M2d makes 9.1× fewer calls than M1, uses 7.0× fewer tokens, and takes 7.1× less execution time, with no change in answer quality.
- **Batch size and concurrency** (compared with iPDB Figures 5 and 6): batch sizes between 16 and 64 work best, and accuracy does not depend on batch size; up to a concurrency of 64, time drops almost in proportion.

**Part 2: LDBC SNB and Van Gogh routes**
- **LDBC SNB** (10 queries: many-to-many, two hops, variable-length paths, likes, tags, replies): from M1 to M2f, 13× fewer calls, 13.6× fewer tokens, and 18× less execution time. In 5 of the queries, M1 judged the entire post table: the scan with llm happened to land on the build side of the join, so the semi-mask could not be used.
- **Van Gogh routes** (OpenFlights, 6,072 airports):
  - The direct form has to ask about 18,216 inputs on every query; the materialized form needs only 430 calls in total, and later path queries make 0 calls.
  - The traversal actually reaches only about 13% of the airports.
  - Given only the airport code, the model gets the country of major airports right about 91% of the time, but only 50–70% for obscure airports.

**Problems fixed during the evaluation** (Section 7 of [llm_m2_changes_en.md](llm_m2_changes_en.md)):
1. cost counts only nodes that have edges;
2. under LIMIT, only one slice is judged at a time, sized by the pass rate;
3. a request pool and a concurrency cap shared per llm expression, with `llm_threads` defaulting to 64;
4. `LlmUsage` in PROFILE;
5. all placement combinations are compared when there are several llm conditions;
6. the planner and the optimizer use the same order for multiple llm filters.

Items 1–4 cut the calls on SemanticMovies by another 37%. Items 5–6 bring a two-condition query such as "negative reviews + horror films" down from 5,394 calls to about 920.

**Conclusions carried over to M3**:
- node conditions in paths should judge only the nodes the traversal reaches;
- identical questions should share a cache across expressions;
- the selectivity of semantic predicates needs to be estimated: the constant 0.1 was off by 200× for "is this a New York airport";
- factual semantic attributes are good candidates for materializing first.

### 3.7 Evaluation scenario: Van Gogh routes (graph + semantics)
**Scenario**: an art lover departing from New York wants a flight route on which the city of every airport along the way has a museum or gallery that exhibits works by Van Gogh. The data has only airports (nodes) and flights (directed edges), with no city information, so all three things have to be asked of the LLM:
- which airports "New York" corresponds to;
- which city and continent each airport is in;
- whether that city has works by Van Gogh.

Compared with movie reviews, this scenario puts semantic judgments into every hop of a variable-length path, which makes it the example where semantics and the graph are most tightly intertwined.

**Two forms**:
```cypher
// Form 1: call the LLM directly in the path (n is an intermediate airport, excluding the start and end, so the end t is judged separately)
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE llm('gemini',
        'Is the city served by airport {{n.code}} in Europe, and does a museum or gallery
         in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}'))]->(t:Airport)
WHERE llm('gemini', 'Does airport {{s.code}} serve New York City? {yes BOOLEAN}')
  AND llm('gemini', '...the same question, about {{t.code}}...')
RETURN length(f) AS hops, properties(nodes(p), 'code') AS route ORDER BY hops;

// Form 2: materialize first, then run an ordinary path query
MATCH (a:Airport)
WITH a, llm('gemini', 'For the airport with IATA code {{a.code}}, give the {city STRING} it serves,
             its {country STRING} and its {continent STRING}') AS info
SET a.city = info.city, a.country = info.country, a.continent = info.continent;
MATCH (a:Airport) WHERE a.continent = 'Europe'
WITH a, llm('gemini', 'Do museums or galleries in {{a.city}}, {{a.country}} exhibit works by
             Vincent van Gogh? Answer {yes BOOLEAN} and list those {museums STRING[]}') AS vg
SET a.van_gogh = vg.yes, a.museums = vg.museums;
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE n.van_gogh)]->(t:Airport)
WHERE s.city = 'New York' AND t.van_gogh
RETURN properties(nodes(p), 'code');
```

**Small-graph trial** (2026-10-03, Gemini 2.5 Flash; 18 real airport codes, 31 hand-made routes):
| | Calls | Rows reaching the model | Time | Result |
|---|---|---|---|---|
| Form 1 | 6 | 54 (18 airports × 3 `llm()` expressions) | 4 s | 27 routes |
| Form 2: airport → city | 2 | 18 | 1.8 s | One-time |
| Form 2: city → Van Gogh (Europe only) | 1 | 13 | 1.8 s | One-time |
| Form 2: path query | **0** | 0 | 2 ms | 13 routes |

**Problems exposed by the trial**:
- **Node conditions in paths are first evaluated over the whole node table** (`Planner::getNodeSemiMaskPlan`: scan the node table → filter → semi-mask, and only then traverse), so Form 1 asks about every airport on every query. With the 7,000+ airports worldwide, each query would take more than 1,000 calls.
- **The same question is asked twice**: the questions on `n` and `t` are identical, but they are two separate `llm()` expressions, which don't share a cache.
- **Airport ≠ city**: EWR was mapped to Newark, and KEF to Keflavik (it actually serves Reykjavik). So selecting the start by a city-name string is unreliable; the question should be "is it part of the New York metropolitan area". London has several airports, and "does it have Van Gogh" should be asked once per city; Form 2 gets this automatically from the runtime's deduplication.
- **Accuracy**: the two forms disagree about Rome, Athens, and Lisbon; the National Museum in Oslo and the National Gallery of Modern Art in Rome both hold works by Van Gogh, yet the model answered "no". Holding a work in the collection also isn't the same as currently exhibiting it (the Neue Pinakothek in Munich, which the model named, is closed for renovation). Storing the museum names during materialization makes manual checking easier; real-time exhibition information would need a model that can search the web.
- Ladybug's per-hop conditions can reference only the edge `r` or only the node `n`; a single `llm()` cannot read both.

**Full experiment** (M2f, ✅ done; results in Section 12 of [llm_m2f_evaluation_en.md](llm_m2f_evaluation_en.md)):
- The data is OpenFlights (7,000+ airports and about 67,000 routes). Its airport table already includes city and country columns: these are dropped at import to simulate "no city information", and the original columns are then used as ground truth to measure how accurately the LLM maps airports.
- Compare Form 1, Form 2, and Form 1 after M3's "prune during traversal" implementation. The metrics are call count, tokens, time, and differences in the route sets.

**Extension: "visit every Van Gogh city"**: this is a covering-route problem, in the same family as the traveling salesman problem, and Cypher's path patterns are not suited to it. The approach is to materialize first and query the set of cities. When there are few cities, enumerate in Cypher the paths that pass only through these cities and check coverage; when there are many, first compute the shortest flight route between every pair of cities with `* SHORTEST`, then order them with a greedy or small-scale TSP algorithm. The rules also have to be settled first: whether connecting through cities without Van Gogh is allowed.

---

## 4. M3: Advanced optimizations

### Goal
Implement the remaining logical optimizations from iPDB, and take advantage of structures specific to graph databases (variable-length paths, materialized edges).

### Contents
| Optimization | iPDB counterpart | Approach | What to change |
|---|---|---|---|
| **Semantic join decomposition** | §5.9 | For "a Cartesian product + a semantic predicate referencing both sides", call the LLM once at planning time to split the predicate into one semantic projection on each side plus an ordinary comparison (e.g. "are this CPU and motherboard compatible" becomes extracting the "socket type" on each side followed by an equality join). No decomposition when there is a LIMIT; a setting can turn it off, to trade quality against efficiency | New `src/optimizer/semantic_join_decomposition_optimizer.{h,cpp}`, registered in `optimizer.cpp`; the entry point is the Cartesian product formed by cross-graph predicates in `plan_join_order.cpp` |
| **Cost-based ordering of semantic operators** | §5.8 | When several semantic predicates apply to the same path, run the ones with low predicted cost and high selectivity first. M2f already orders them by number of distinct inputs (`orderPredicatesForEvaluation`) and compares all placement combinations; what remains is **selectivity estimation**: it is currently always 0.1, while "is this a New York airport" on the Van Gogh routes is actually 0.05%. Options include sampling a few rows, or modeling it from prompt features | `cardinality_estimator.cpp` (`estimateFilter`, `orderPredicatesForEvaluation`) |
| **Semantic pruning on variable-length paths** | — (graph-specific) | Per-hop predicates prune during traversal (already works in M1); optimize the repeated judging, changing semantic node predicates from "run over the whole table first to build a semi-mask" (`getNodeSemiMaskPlan` in `plan_node_semi_mask.cpp`) to "judge only the nodes actually reached". The Van Gogh routes (3.7) are the main validation scenario: M2f measured that the whole table means judging 6,072 airports, while the traversal actually reaches only about 800 | `src/graph/on_disk_graph.cpp`, `src/planner/plan/append_extend.cpp`, `src/planner/plan/plan_node_semi_mask.cpp`, `src/processor/operator/recursive_extend.cpp` |
| **Materializing semantic results** | Similar to iPDB's CREATE EMBEDDING | Extracted attributes are written as new columns (`ALTER TABLE` + `SET n.x = llm(...)`), and semantic join results are written as new relationships (`CREATE (a)-[:COMPATIBLE]->(b)`), so later queries can just use an ordinary EXTEND. The Van Gogh small-graph trial has confirmed that `SET a.x = llm(...)` works, and that after materialization the path query no longer calls the model | Existing Cypher can already do this; a convenience table function could be added. Still to study: when materializing is worthwhile (how many times a query will be repeated), and what to do when materialized results go stale |
| **Sharing the cache across expressions** | — (a known limitation of M1) | Multiple `llm()` expressions in the same query with an identical model and prompt share one cache (in the Van Gogh routes, the questions on `n` and `t` are identical, but each is currently asked separately, 6,072 times each) | When the binder binds `_LLM_CALL`, reuse the same `LlmRuntime` keyed by (model config, prompt) (`src/function/llm/llm_functions.cpp`) |
| **Similarity-based deduplication** (optional) | The clustering-based deduplication in the iPDb code | Use a vector index to cluster near-duplicate inputs into groups, send only representative rows, then validate by sampling | Requires the vector extension |
| **Covering routes** (optional) | — (graph-specific) | The extended Van Gogh routes problem, "visit every Van Gogh city" (see 3.7) | Mainly at the level of queries and external algorithms; doesn't necessarily require engine changes |

### Validation
- Call counts, time, and F1 before and after decomposition for a semantic join query (e.g. "the rating description matches the plot" on SemanticMovies, compared with iPDB's Q5).
- Call counts for two semantic predicates in different orders, compared with iPDB Table 8.
- `KNOWS*1..3` with a per-hop semantic predicate on LDBC SNB: compare call counts for enumerating paths first and then judging versus pruning during traversal.
- Van Gogh routes (OpenFlights): call counts for Form 1 under the "evaluate over the whole table" and "prune during traversal" implementations; duplicate calls on `n` and `t` before and after cache sharing; how the total cost with and without materialization changes with the number of queries.

---

## 5. Evaluation plan across phases

### Datasets
| Purpose | Dataset | Notes |
|---|---|---|
| Unit tests | Small graphs built in the test files + the mock model | Deterministic, free, offline; can run in CI |
| Main development and accuracy | SemanticMovies (the same data as iPDB; an import script already exists) | 4,999 movies (with genre and lang ground truth), 91,258 reviews (with sentiment ground truth), 178K people; naturally has MANY_ONE and MANY_MANY relationships |
| Graph-specific optimizations (M2, M3) | LDBC SNB Interactive, SF0.1 (`dataset/ldbc-sf01`, already downloaded) | MANY_ONE (HAS_CREATOR, REPLY_OF), many-to-many (KNOWS, LIKES), variable-length KNOWS; posts and comments have text |
| Semantics + paths (M2f, M3) | OpenFlights (to be downloaded) | 7,000+ airports and about 67,000 routes; the city and country columns are dropped at import and kept as ground truth. Used for the Van Gogh routes scenario (3.7) |
| Cross-system comparison (optional) | SemBench's movie dataset | Also used by the iPDB paper |

All experiments and validation use a real model (`google/gemini-2.5-flash`, via OpenRouter); the mock is only used for the regression tests checked into the repository.

### Metrics
- **LLM call count and token count**: provided by `llm_usage`; the most important metrics.
- **End-to-end time**.
- **Result quality**: F1 or accuracy against the ground truth; where there is no ground truth, compared with the results of the unoptimized plan. Note that even at temperature 0, the model's answers vary slightly across runs and across different batch compositions.

### Baselines
- M1's "always push down" (`semantic_placement=pushdown`, `semantic_batching=false`);
- The SIP semi-mask turned off or on;
- The numbers reported in the iPDB paper (same dataset, similar queries).

---

## 6. Risks and open items

| Item | Phases affected | Notes |
|---|---|---|
| Inaccurate selectivity estimates | M2c, M3 | Placement and ordering decisions depend on selectivity. Sampling or online correction may be needed |
| Changes to the DP planner affecting existing plans | M2c | Handled: the DP itself is unchanged, the new logic only kicks in when a MATCH contains predicates with `isExpensive`, and `semantic_placement='pushdown'` keeps M1's behavior; the only failure in the full regression suite is still the parquet test that was already failing before any code changes |
| Interaction between materialization and factorized execution | M2b, M2e | M2b inserts `ACCUMULATE` in the planner, and the FactorizationRewriter rearranges FLATTENs at the end of optimization; an "unflat group" in the planner's schema doesn't mean there are multiple rows per call at execution time (a unique join key matches only one row), so M2b's check is based on "whether the input comes directly from a node scan" |
| Batch composition affects answers | All of M2 | The same input may get different answers in different batches; evaluations must report differences in results. Measured in M2c: running the same plan twice, the Jaccard similarity of the result sets is only 0.79, about the same as the difference between placements (0.74) |
| Quality loss from semantic join decomposition | M3 | iPDB reports an F1 drop of about 0.04–0.1; a setting is needed to let users choose |
| Nondeterministic model output | All | Temperature is set to 0, and the per-query cache ensures each input gets only one answer; small differences between runs are still possible |
| Cost | All | The default call cap is `llm_max_calls`; raise the cap before large-scale experiments; setting a spending limit on the API key is recommended |
