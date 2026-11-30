# LadybugDB Semantic Operators M2: Change Log (M2a–M2d, plus the improvements made in M2f)

- Baseline: M1 ([llm_m1_changes_en.md](llm_m1_changes_en.md))
- Date: 2026-09-30
- Status: M2a–M2d are committed (`m2abc`, `m2 mostly done`); the improvements made during the M2f evaluation (Section 7) were completed on 2026-10-03 and have been built and verified locally, but are not yet committed. For the evaluation results, see [llm_m2f_evaluation_en.md](llm_m2f_evaluation_en.md)
- For the phase breakdown, see [llm_roadmap_en.md](llm_roadmap_en.md): the original M2 (planning layer) and M3 (execution layer) have been merged into M2, numbered M2a, M2b, ...

## 1. Overview

| Sub-phase | What it does | New settings |
|---|---|---|
| **M2a** Placement | WHERE predicates containing `llm()` can be placed after all joins of the MATCH, so the model only sees rows that survived the joins | `semantic_placement = pushdown` (default) / `pullup` |
| **M2b** Cross-vector batching | If the input of an expensive expression (filter or projection) doesn't come directly from a node scan, rows are accumulated first and then handed to it in batches of up to 2,048 rows, so that one request handles a whole batch | `semantic_batching = true` (default) / `false` |
| **M2c** Cost-based automatic placement | Plans both the pushdown and the pullup variants, estimates how many **distinct inputs** each placement would send to the model, and picks the one with the lower total cost; three additional rules ensure that expensive predicates always run after cheap ones; the runtime no longer re-requests inputs that another thread is already asking about | `semantic_placement = cost` (**new default**) |
| **M2d** LIMIT | A semantic filter below a LIMIT evaluates rows in slices and stops once enough rows have passed; LLM projections that aren't sort keys (including `llm_agg`) are moved after ORDER BY / LIMIT and called only on the remaining rows; cost mode knows that pulling up enables early stopping | `semantic_limit = true` (default) / `false` |
| **M2f** Improvements made during evaluation | cost counts only nodes that have edges; under LIMIT, only one slice is judged at a time, sized by the pass rate; the runtime uses a request pool instead of sending in waves, and the concurrency cap is shared by all threads of each llm expression; PROFILE shows each operator's LLM usage; with several llm conditions, all placement combinations are compared, and the planner and optimizer use the same evaluation order | `llm_threads` default 16 → 64, now meaning the cap per llm expression |

**Adjustments to the original plan**:
- In the original plan, M2a was "include LLM calls in the cost model", and pullup only came in M2b. Cost only matters when there are multiple candidate plans, and pullup is the first such candidate and can be verified directly, so pullup was done first and the cost model moved to M2c.
- The original plan implemented cross-vector batching as two new physical operators in M3, SemanticBuild / SemanticProbe. During implementation it turned out that Ladybug's existing `ACCUMULATE` operator can be reused to the same effect, so M2b adds no new physical operators; dedicated operators are kept as the optional M2e.

## 2. List of changes

| Component | File | Sub-phase | Change | Why |
|---|---|---|---|---|
| Main | `src/include/main/client_config.h` | M2a, M2b, M2c | New enum `SemanticPlacement { PUSHDOWN, PULLUP, COST }` and `SemanticPlacementUtils`; defaults `SEMANTIC_PLACEMENT = COST` (it was `PUSHDOWN` in M2a and M2b) and `SEMANTIC_BATCHING = true`; fields `semanticPlacement`, `semanticBatching` | Follows the pattern of `SubNodeGroupMorselScope` |
| Main | `src/include/main/settings.h`, `src/main/settings.cpp` | M2a, M2b | New `SemanticPlacementSetting` (`semantic_placement`, STRING, case-insensitive; an invalid value gives the error `Cannot parse ... as a semantic placement. Supported inputs are [PUSHDOWN, PULLUP, COST]`) and `SemanticBatchingSetting` (`semantic_batching`, BOOL) | Switchable with `CALL`, convenient for comparison experiments |
| Main | `src/main/db_config.cpp` | M2a, M2b | Registers the two settings in `options[]` | Otherwise `CALL` can't find them |
| Binder | `src/include/binder/expression_visitor.h`, `src/binder/expression_visitor.cpp` | M2a | New `ExpressionVisitor::isExpensive(expr)`: returns true if any part of the expression calls a function with the `ScalarFunction::isExpensive` flag | Reuses the flag added in M1 to identify "expensive expressions". Unlike Ladybug's built-in `isRandom`, it recurses into every expression type, so `NOT llm(...)` and `llm(...) = 'yes'` are recognized too |
| Planner | `src/planner/plan/plan_join_order.cpp` (`planQueryGraphCollection`) | M2a, M2c | M2a: with `PULLUP`, expensive predicates are not assigned to any query graph and go through the "remaining predicates" path; among the remaining predicates, cheap ones come first. M2c: split into two levels; the outer level decides, according to the setting, whether each expensive predicate is pulled up (with `COST`, both variants are planned and then one is chosen), and the inner level plans predicate by predicate according to `pullUpPredicates` | See 3.1, 5.1 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp` (new), `src/include/planner/planner.h` | M2c | `Planner::chooseSemanticPlacement`: from the two candidate plans, estimates the number of distinct inputs for each expensive predicate, predicts semi-masks, and decides by cost whether to pull up | See 5.1–5.3 |
| Planner | `src/planner/join_order/cardinality_estimator.cpp`, `.h` | M2c | New `getNumDistinctValues(expr)`, exposing the existing per-column distinct-value statistics (NDV) to the placement logic | E.g. when the prompt reads only `{{m.genre}}`, the number of distinct inputs can't exceed the number of genres |
| Common | `src/include/common/constants.h` | M2c | `PlannerKnobs::EXPENSIVE_FUNCTION_INPUT_COST = 10000` | The cost of one distinct input, in the same unit as join cost (rows) |
| Planner | `src/include/planner/planner.h`, `src/planner/plan/append_accumulate.cpp` | M2b | New `Planner::appendSemanticBatchIfNecessary(expressions, plan)` | See 4.1 |
| Planner | `src/planner/plan/append_filter.cpp`, `src/planner/plan/append_projection.cpp` | M2b, M2c | M2b: `appendFilter` and `appendProjection` call the function above at the start. M2c: `appendFilters` puts cheap predicates first; `appendFilter` splits an AND that contains expensive functions into several filters | See 4.1, 5.4 |
| Optimizer | `src/optimizer/filter_push_down_optimizer.cpp` (`appendFiltersStatsAware`) | M2c | Expensive predicates go after all cheap predicates; cheap predicates are still ordered among themselves by selectivity | See 5.4 |
| Optimizer | `src/optimizer/group_key_predicate_push_down_optimizer.cpp` | M2c | Expensive predicates are not pushed below aggregations | See 5.4 |
| Function | `src/function/llm/llm_runtime.cpp`, `src/include/function/llm/llm_runtime.h` | M2c | `inFlight` table: when an input is already being requested by another thread, wait for its result instead of requesting it again | See 5.5 |
| Tests | `test/test_files/optimizer/semantic_placement.test` (new) | M2a, M2b, M2c | Three CASEs: `SemanticPlacement`, `SemanticBatching`, `SemanticPlacementCost`; after the default changed to `COST`, the places that test pushdown set `pushdown` explicitly | See 8.2 |
| Tests | `test/planner/semantic_placement_test.cpp` (new), `test/planner/CMakeLists.txt` | M2c, M2d, M2f | 10 planner unit tests that directly check where the llm filter ends up in the optimized plan and whether it stops early | See 8.3 |
| Main | `client_config.h`, `settings.h`, `settings.cpp`, `db_config.cpp` | M2d | New setting `semantic_limit` (BOOL, default true) | See 6.4 |
| Optimizer | `src/optimizer/limit_push_down_optimizer.cpp`, `.h`, `src/optimizer/optimizer.cpp` | M2d | When it reaches a FILTER with an expensive predicate, passes skip + limit to that filter (and pushes no further) | See 6.1 |
| Planner | `src/include/planner/operator/logical_filter.h` | M2d | `LogicalFilter` gets a new `limitNum` (`setLimitNum` / `getLimitNum`); in EXPLAIN, the FILTER shows an extra line `stops after N rows` | See 6.1 |
| Processor | `src/include/processor/operator/filter.h`, `src/processor/operator/filter.cpp`, `src/processor/map/map_filter.cpp` | M2d | A `FilterLimitState` shared by all threads; `Filter::selectUntilLimit` evaluates in doubling slices and stops once enough rows have passed | See 6.1 |
| Planner | `src/planner/plan/plan_projection.cpp` | M2d | When there is a LIMIT, expensive projections that aren't sort keys are moved after the LIMIT, and only their inputs are carried before it | See 6.2 |
| Planner | `src/planner/plan/append_accumulate.cpp` | M2d | M2b's batching check treats ORDER BY as a source of whole batches, and can look through LIMIT and MULTIPLICITY_REDUCER | See 6.2 |
| Planner | `src/planner/plan/plan_single_query.cpp`, `plan_read.cpp`, `planner.h`, `plan_semantic_placement.cpp` | M2d | `QueryGraphPlanningInfo::rowLimit`: records skip + limit when there is a single MATCH followed only by a projection with LIMIT; in the cost comparison, the input count of the top-level predicate is capped accordingly | See 6.3 |
| Tests | `test/test_files/optimizer/semantic_limit.test` (new) | M2d | CASE `SemanticLimit` | See 8.4 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp` | M2f | New `getConnectedFraction`: computes, from the relationship degree statistics (`numActiveBoundNodes`), the fraction of nodes that have "at least one edge in the pattern"; when estimating distinct inputs, the uniform assumption is applied only within those nodes | See 7.1 |
| Processor | `src/include/processor/operator/filter.h`, `src/processor/operator/filter.cpp` | M2f | `FilterLimitState::beginSlice` / `endSlice`: all threads judge only one slice at a time; the first slice is rows still needed × 2, later slices are estimated from the pass rate plus 50%, at most 2× the total number of rows judged so far | See 7.2 |
| Function | `src/function/llm/llm_runtime.cpp`, `src/include/function/llm/llm_runtime.h`, `src/include/main/client_config.h` | M2f | New `LlmRuntime::callBatches`: a request pool that sends a new request each time one completes; in-flight requests are counted per runtime (one llm expression) and shared by all threads; `llm_threads` default 16 → 64 | See 7.3 |
| Function / Processor | `src/include/function/function.h`, `src/include/expression_evaluator/*.h`, `src/expression_evaluator/*.cpp`, `src/include/processor/operator/physical_operator.h`, `physical_operator.cpp`, `filter.cpp`, `projection.{h,cpp}`, `llm_functions.cpp`, `llm_runtime.{h,cpp}` | M2f | `FunctionBindData::getProfileCounters`, `ExpressionEvaluator::collectProfileCounters`, `PhysicalOperator::getExtraProfilerAttributes`; per-runtime usage counters; FILTER and PROJECTION show an extra `LlmUsage` line in PROFILE | See 7.4 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp`, `src/include/planner/planner.h` | M2f | The estimation in `chooseSemanticPlacement` is factored out into `estimateInputCost`; with 2–4 llm conditions, every pullup/pushdown combination is planned and the choice is made by whole-plan cost; with more, conditions are flipped one at a time | See 7.5 |
| Planner / Optimizer | `src/planner/join_order/cardinality_estimator.{h,cpp}`, `plan_join_order.cpp`, `append_filter.cpp`, `src/optimizer/filter_push_down_optimizer.cpp` | M2f | `CardinalityEstimator::getNumDistinctExpensiveInputs` (the column-statistics upper bound formerly in `plan_semantic_placement.cpp`) and `orderPredicatesForEvaluation`: the planner and optimizer order filters the same way | See 7.6 |
| Scripts | `scripts/llm/eval_m2f.py` (new) | M2f | Evaluation script: runs queries per configuration (S* on SemanticMovies, L* on LDBC), records usage, time, and placement, and checks against ground truth | See [llm_m2f_evaluation_en.md](llm_m2f_evaluation_en.md) |
| Scripts | `scripts/llm/load_openflights.py`, `scripts/llm/eval_vangogh.py` (new) | M2f | Converts OpenFlights into a route graph; experiments with the two forms (direct, materialized) of the Van Gogh routes query | See Section 12 of the evaluation report |
| Docs | `docs/llm_semantic_operators.md`, this document, `docs/llm_m2f_evaluation.md` (new), `docs/llm_roadmap.md`, `docs/llm_m1_reproduction.md`, `docs/llm_m1_changes.md` | — | Setting descriptions, change log, M2f evaluation report, the renumbered phase plan (the original M4 was dropped on 2026-10-01), and a numbering note added to the M1 docs | |
| Other | `ladybug/.gitignore` | — | Ignores `/dataset/` | The test data needed by the regression suite is downloaded from `https://github.com/ladybugdb/dataset` into `ladybug/dataset` (about 435 MB) and is not committed to francis |

## 3. M2a: Placement

### 3.1 Implementation
- **Hook point**: `planQueryGraphCollection` first assigns each WHERE predicate to a query graph that can evaluate it, and assigned predicates are attached as early as possible during join order enumeration (this is where M1's "always push down" happens, in `planNodeScan` in `plan_join_order.cpp`). Unassigned predicates are all appended at the end with `appendFilter`. So simply skipping expensive predicates during assignment makes them land after all joins, and join order enumeration itself needs no changes.
- **The optimizer won't push it back down**: `FilterPushDownOptimizer` only pushes filters through FILTER, CROSS_PRODUCT, and scans; at operators such as HASH_JOIN, EXTEND, and ACCUMULATE it stops above them (the default branch of `visitOperator` in `filter_push_down_optimizer.cpp`).
- **OPTIONAL MATCH semantics are unchanged**: the optional part is planned by its own `planQueryGraphCollection`, and pulled-up predicates are attached at the end of the optional subplan, before the left outer join.
- **Cheap predicates are unaffected**: only predicates with `isExpensive` set to true are skipped; other conditions on the same node still stay on the scan. Among the remaining predicates, cheap ones run first (`std::stable_partition`).

### 3.2 Measurements for M2a alone (before `semantic_batching` existed)
Foreign-key side, negative reviews of The Big Sleep:
| Combination | Calls | Input rows | Prompt tokens | Execution time |
|---|---|---|---|---|
| pushdown + semi-mask on (M1 default) | 1 | 6 | 297 | 1.0 s |
| pushdown + semi-mask off | **5,246** | **83,706** | 3,725,360 | 73 s |
| pullup + semi-mask on | 6 | 6 | 882 | 4.8 s |
| pullup + semi-mask off | 6 | 6 | 882 | 14.6 s* |

Primary-key side, which of the 808 movies reviewed by Roger Ebert are crime films (semi-mask on):
| Combination | Calls | Execution time | Movies returned |
|---|---|---|---|
| pushdown | 52 | 5.6 s | 311 |
| pullup | **808** | **269 s** | 352 |

\* Measured while the regression suite was running in parallel in the background, under high CPU load.

**Finding**: without a semi-mask, pullup has a huge effect (5,246 calls → 6); but the rows after pullup are flat, so it is one request per row, and as soon as the semi-mask kicks in, pullup is actually worse. The reason is that the probe side of a hash join has to FLATTEN before the join, so after the join each vector has only one row, and `selectLlmCall` only gets one row at a time. This is the problem M2b solves.

## 4. M2b: Cross-vector batching

### 4.1 Implementation
`Planner::appendSemanticBatchIfNecessary` (`append_accumulate.cpp`) runs a check before filters and projections: if an expression is expensive (`isExpensive`) and its input **does not come directly from a node scan**, it first inserts an `ACCUMULATE`:
1. `ACCUMULATE` first flattens all groups, then stores the rows in a factorized table (`RESULT_COLLECTOR` in the physical plan);
2. All stored columns are flat, so when they are read back (`TABLE_FUNCTION_CALL`, i.e. `READ_FTABLE`, in the physical plan), each morsel holds up to 2,048 rows, all in the same unflat group (`map_accumulate.cpp`: `maxMorselSize = table->hasUnflatCol() ? 1 : DEFAULT_VECTOR_CAPACITY`; `mergeSchema` in `sink_util.cpp`);
3. The FILTER or PROJECTION that follows gets a whole batch at a time, so `selectLlmCall` / `execLlmCall` can pack rows by `llm_batch_size`.

How "directly from a node scan" is determined: walking down from the last operator of the plan and skipping only FILTER and PROJECTION, if it reaches a `SCAN_NODE_TABLE` or an existing `ACCUMULATE`, the input is considered to already arrive in whole batches. In addition, if all groups the expression depends on are flat, it is batched as well.

**Why not just check whether the groups in the schema are flat**: the first version batched only when "all groups the expression depends on are flat", and testing revealed a case it missed. Columns from the build side of a hash join's output are in an unflat group in the planner's schema (because in general one key can match multiple rows), but when the join key is a unique node id, each probe matches only one row, so at execution time it is still one call per row. The cost of an extra `ACCUMULATE` is just storing the rows that reach it once, which is negligible compared with LLM calls; the cost of a missing one is row-by-row calls. So the rule errs on the side of inserting.

### 4.2 Cases covered
| Case | Example | Before batching | After batching |
|---|---|---|---|
| Filter moved up by pullup | Big Sleep, Roger Ebert | One call per row | One call per batch |
| Predicate referencing two variables (can only go after the join, even under pushdown) | `llm('... {{r.text}} ... {{m.title}} ...')` | One call per row | One call per batch |
| `RETURN llm(...)` after a join | Step 6a of the M1 reproduction doc | 9 calls for 9 rows | 1 call |
| Filter directly on a node scan (M1 default) | `MATCH (r:Review) WHERE llm(...)` | Already a whole batch | Unchanged; no `ACCUMULATE` inserted |

The inserted operator can be seen in `EXPLAIN`, e.g. for the pullup Big Sleep query: `HASH_JOIN_PROBE → PROJECTION → RESULT_COLLECTOR → TABLE_FUNCTION_CALL → FILTER(_LLM_CALL)`.

### 4.3 Measurements for M2b (Gemini 2.5 Flash)
| Query | Without batching | With batching |
|---|---|---|
| Big Sleep, pullup, semi-mask on | 6 calls, 4.8 s | **1 call, 1.0 s** |
| Big Sleep, pullup, semi-mask off | 6 calls, 14.6 s | **1 call, 1.1 s** |
| Roger Ebert × crime films, pullup | 808 calls, 269 s | **51 calls, 7.2 s** (pushdown: 52 calls, 3.7–5.6 s) |
| Titanic, `RETURN llm(...)` after the join (9 rows) | 9 calls, 6.3 s | **1 call, 1.1 s** |
| Big Sleep, pushdown, semi-mask on (M1 default) | 1 call | 1 call (plan unchanged) |

All combinations return the same results, with one exception, the Roger Ebert example: pushdown and pullup compose their batches differently, and across two runs each they returned 311/312 and 321/314 movies respectively. Repeated runs with the same setting also differ, which shows that the model's answers are not fully deterministic even at temperature 0.

## 5. M2c: Cost-based automatic placement

### 5.1 Two candidates, chosen by cost
With `semantic_placement = cost` (the new default), `planQueryGraphCollection` plans a MATCH that contains expensive predicates twice: once with all expensive predicates pushed down, and once with all of them pulled up. Both passes use the original dynamic programming (DP), so join order enumeration is unchanged. Then `chooseSemanticPlacement` (`plan_semantic_placement.cpp`) decides for each expensive predicate individually:

> Pull up ⇔ (distinct inputs under pushdown − distinct inputs under pullup) × 10,000 > the extra join cost of the pullup plan over the pushdown plan

- Cost is measured in **distinct inputs** rather than rows, because the runtime deduplicates. 10,000 is the cost of one distinct input (`PlannerKnobs::EXPENSIVE_FUNCTION_INPUT_COST`), in the same unit as join cost, "rows": even with packing and concurrency, a model call amortized over its inputs still costs milliseconds per input, comparable to processing tens of thousands of rows of data.
- The right-hand side is the price pullup pays: the predicate no longer helps shrink the join's inputs. When both placements have the same number of distinct inputs (e.g. the join removes no rows), this term makes pushdown win.
- When the chosen placement matches one of the two candidates, that plan is used directly; when several expensive predicates choose differently, planning is redone according to the choices.

**Why not inside the DP**: inside the DP, filters have zero cost, and semi-masks are only decided by the optimizer after the DP. Comparing two complete plans outside the DP requires no changes to join order enumeration, and lets semi-masks be predicted from the plan shape (5.3).

### 5.2 Estimating distinct inputs
For each expensive predicate, find its FILTER in each of the two plans and read the estimated row count of the filter's input:
- **pushdown**: when the predicate sits on a node scan, every row is a different node, so distinct inputs = the scan's rows after cheap filters. If a semi-mask is predicted to narrow this scan (5.3), this is further multiplied by "distinct nodes on the other side / nodes in the table".
- **pullup**: the rows after the join all come from the scanned rows, so the count can't exceed pushdown's. In addition, the join may make the same node appear repeatedly:
  - if every hop from this node leads to at most one neighbor (`boundKeysUnique` in the relationship statistics; e.g. a review belongs to only one movie), nodes don't repeat, and distinct inputs = the rows that reach the filter;
  - otherwise (e.g. a movie has many reviews), it is estimated by uniform sampling: drawing N rows from D nodes yields about D·(1 − (1 − 1/D)^N) distinct ones.
- **Column-statistics upper bound**: distinct inputs can't exceed the product of the distinct-value counts of the properties the prompt reads; e.g. when the prompt reads only `{{m.genre}}`, it can't exceed the number of genres.
- **When `semantic_batching` is off**: rows that don't come directly from a node scan are sent one request per row, so for such predicates each input is costed as a whole request (`llm_batch_size` inputs).

### 5.3 Predicting the semi-mask
Whether pushdown is cheap depends on the semi-mask (see step 5 of the M1 reproduction doc). In the pushdown plan, `getSemiMaskSourceRows` walks up from the scan the predicate sits on to find a HASH_JOIN with this node as its join key, then applies `HashJoinSIPOptimizer`'s rules:
- Scan on the probe side: for an inner join, if the build side has a filter or the probe side is more than 5× the build side, the build side narrows this scan (build-to-probe);
- Scan on the build side: the probe side narrows it (probe-to-build) only if build-to-probe doesn't apply, the probe side has a filter or an extend, and the probe side is smaller than the build side.

No prediction is made when `enable_semi_mask=false`. Both situations occur on SemanticMovies:
- "Negative reviews of The Big Sleep" and "crime films reviewed by Roger Ebert": the DP puts the scan with llm on the probe side, the semi-mask takes effect, and cost keeps pushdown;
- "Are the movies of reviews containing masterpiece crime films?": the DP puts the movie scan on the build side (building from the extend result on the other side would cost more), so the semi-mask goes the other way and narrows that extend instead; pushdown has to judge all 4,999 movies, so cost switches to pullup.

### 5.4 Three setting-independent rules
| Rule | File | Problem before the change | Example |
|---|---|---|---|
| Among multiple filters at the same position, expensive ones go after all cheap ones | `append_filter.cpp` (`appendFilters`), `filter_push_down_optimizer.cpp` (`appendFiltersStatsAware`) | The optimizer orders filters by estimated selectivity; `llm(...) = true` was treated as an equality comparison, estimated at 1%, and placed before `CONTAINS` (10%) | `WHERE llm(...) = true AND r.text CONTAINS 'masterpiece'` |
| An AND containing expensive functions is split into several filters | `append_filter.cpp` (`appendFilter`) | The entire condition of `WITH ... WHERE` is one expression; vectorized AND evaluates both sides over the whole column, so the cheap side doesn't get to remove rows early | `WITH m, count(*) AS n WHERE n >= 50 AND llm(...)` |
| Expensive predicates are not pushed below aggregations | `group_key_predicate_push_down_optimizer.cpp` | Predicates that read only group keys were pushed before the aggregation: evaluated once per row, and run before filters such as `n >= 50` | `WITH m.plot AS plot, count(*) AS n WHERE llm(... {{plot}} ...)` |

The third rule rarely fires with default settings: the ACCUMULATE inserted by M2b batching sits between the filter and the aggregation, and the optimizer can't push through it anyway. It only happens when `semantic_batching=false`.

### 5.5 Runtime: inputs already being requested are asked only once
After M2b, pullup rows are distributed to different threads in batches of up to 2,048 rows. The same node (e.g. a movie reviewed by several critics) may appear in two batches at the same time; neither thread finds it in the cache, so each sends a request. Now `LlmRuntime` maintains an `inFlight` table: a thread first registers the inputs it is about to request; if an input is already being requested by another thread, the thread waits for that result after sending its own requests. Because each thread sends its own requests before waiting on anyone else's, two threads can never deadlock waiting for each other. If a request fails, the waiting threads receive the same exception.

### 5.6 Measurements (Gemini 2.5 Flash, SemanticMovies)
**Placement** (calls, rows/distinct inputs reaching the predicate, execution time):
| Query | Semi-mask | pushdown | pullup | **cost's choice** |
|---|---|---|---|---|
| Negative reviews of The Big Sleep (foreign-key side) | on | 1 call | 1 call | **pushdown**: 1 call, 6 rows, 0.9 s |
| Same | off | 5,246 calls, 73 s (measured in M2a) | 1 call | **pullup**: 1 call, 6 rows, 1.0 s |
| Crime films reviewed by Roger Ebert (primary-key side) | on | 52 calls | 51 calls | **pushdown**: 52 calls, 808 rows, 3.9 s |
| Same | off | not measured | 51 calls | **pullup**: 51 calls, 809 rows/808 distinct, 7.2 s |
| Are the movies of reviews containing "masterpiece" crime films? | on | 313 calls, 4,999 rows, 35.3 s, 698K prompt tokens | 13 calls, 366 rows/205 distinct, 1.7 s | **pullup**: 13 calls, 2.0 s, 31K prompt tokens |

The last row is where cost really pays off: with the semi-mask on, pushdown still has to judge every movie; cost automatically switches to pullup, with 24× fewer calls and 22× fewer tokens, and the time drops from 35 s to 2 s. In the first four rows, cost picked the option already known to be better every time.

**The three rules** (5.4):
| Query | Before | After |
|---|---|---|
| `MATCH (r:Review) WHERE llm(...) = true AND r.text CONTAINS 'masterpiece'` | The model sees every review first (83,706 with text, the same scale as pushdown + semi-mask off in M2a: about 5,246 calls, 73 s) | 45 calls, 366 rows, 10.1 s |
| Which movies with ≥ 50 reviews are crime films (`WITH m, count(*) AS n WHERE n >= 50 AND llm(...)`) | 190 calls, 3,039 rows, 14.7 s, 416K prompt tokens | 35 calls, 551 rows, 6.2 s, 82K prompt tokens |

The "Before" column: the second row was reproduced with `WHERE (n >= 50 AND llm(...)) = true` (wrapping it in a comparison keeps the AND from being split); the first row was not run separately and is based on the plan: before the change, the optimizer put the filter with the fewest estimated rows first, and `llm(...) = true` was estimated at 912 rows versus 9,125 for `CONTAINS`.

**Runtime deduplication** (5.5): under pullup, are the movies reviewed by the 4 critics with the most reviews crime films? 3,627 rows and 1,845 distinct movies, read back as two batches and judged in parallel by two threads.
| | Inputs sent | Calls | Prompt tokens | Execution time (per run) |
|---|---|---|---|---|
| `inFlight` off (a control version built temporarily) | 2,093 / 2,079 | 132 / 131 | 282K / 279K | 16.7 / 8.2 s |
| On | **1,845** (exactly the number of distinct movies in all 4 runs) | 116–117 | 245K | 92.2 / 29.3 / 8.1 / 6.4 s |

Execution time is dominated by OpenRouter latency: each wave of requests waits for the slowest one to return, and occasionally a request hangs for tens of seconds.

**Differences in answers**: running the same plan twice doesn't return exactly the same set of movies. For the masterpiece query, pullup and cost use the same plan, and the Jaccard similarity between two runs is 0.79; between pushdown and pullup it is 0.74. So the effect of placement on the answers is of the same order of magnitude as the model's own nondeterminism (and the effect of batch composition).

### 5.7 Differences from the original plan, and limitations
- **Candidates are not considered inside the DP**: the original plan was to have the DP consider both placements for every subplan; instead, two complete plans are compared outside the DP, for the reasons given in 5.1. The trade-off: if the pushdown plan chosen by the DP happens not to benefit from a semi-mask (the third example in 5.3), the planner doesn't look for another join order that would enable the semi-mask, but simply pulls up. In terms of deduplicated inputs, the two approaches are equivalent.
- **No forced semi-mask**: the original plan was to force the semi-mask on the primary-key side. With pullup and deduplication, cost choosing pullup gets the same number of calls as "pushdown with a forced semi-mask", so there's no need to change the optimizer's SIP rules (which would affect all queries).
- **Selectivity is still a constant**: semantic predicates are still estimated at selectivity 0.1 (0.01 for equality comparisons). This only affects the cost of the joins after the predicate, not the estimate of distinct inputs.
- **The multiplicity rules are used differently**: the original plan used them to build a decision tree; now they are used to decide whether nodes repeat after a join, in order to estimate pullup's distinct inputs.
- **Correlation**: when the inputs are concentrated on a few nodes, the uniform sampling assumption overestimates pullup's distinct inputs, which biases the result toward pushdown (i.e. M1's behavior).
- **Pullup parallelism**: after batching, a batch of 2,048 rows is processed by one thread, with at most `llm_threads` requests in flight; a pushdown scan, by contrast, is spread across all threads. So for the same number of calls, pullup can be slower (Roger Ebert example: 3.9 s vs 7.2 s). The batches could be split into smaller pieces and spread across more threads; evaluating this is left to M2e/M2f. (Solved in M2f by the request pool and the concurrency cap shared per llm expression; see 7.3.)

## 6. M2d: Early stopping under LIMIT, and projection placement

### 6.1 Semantic filters stop early under a LIMIT
**Problem**: the Limit operator counts per vector, while a filter judges a whole vector (up to 2,048 rows) at a time. With 10 threads each starting on a vector at the same time, even `WHERE llm(...) RETURN ... LIMIT 10` judges about 20,000 rows.

**Approach**:
- **Optimizer**: `LimitPushDownOptimizer` used to push the row limit down to table functions, DISTINCT, and similar operators, and stop at a FILTER: a filter removes rows, so no limit can be imposed on the operators below it. Now, when it reaches a FILTER with an expensive predicate, it tells the filter "you may stop once skip + limit rows have passed" (`LogicalFilter::setLimitNum`), and then stops pushing down as before. This requires that only operators that don't remove rows (PROJECTION, MULTIPLICITY_REDUCER, ACCUMULATE) sit between the LIMIT and this FILTER, so that every row passing the filter is still at least one row when it reaches the LIMIT.
- **Execution**: the physical Filter gains a `FilterLimitState` shared by all threads (rows needed and rows passed so far, reset at the start of each execution). When it is present, the filter no longer judges a whole vector at once; it first judges max(2 × rows still needed, `llm_batch_size`) rows, and if that isn't enough, it judges a next slice twice as large, and so on. Once the total number of rows passed across all threads is enough, it stops: the remaining rows in the vector are discarded (the LIMIT wouldn't use them anyway), and the thread doesn't pull any new vectors from below.
- In `EXPLAIN` (both logical and physical plans), such a FILTER box shows an extra line `stops after N rows`.

### 6.2 LLM projections moved after ORDER BY / LIMIT
**Problem**: in `RETURN m.title, llm(...) AS s ORDER BY m.title LIMIT 5`, the projection comes before the sort, so the model is called on all 4,999 movies and only 5 rows are kept after sorting. The same happens without ORDER BY: the projection comes before the LIMIT, and each thread first calls the model on its entire vector.

**Approach** (`plan_projection.cpp`):
- When there is a LIMIT and no DISTINCT, expressions in the projection list that call expensive functions and are neither sort keys (nor part of one) nor group keys are computed after the LIMIT instead. Before the sort, only their inputs are carried: the first cheap subexpression on each path (e.g. `m.plot`), or a group key that has already been computed.
- **This also applies to `llm_agg`**: it is rewritten into `_LLM_AGG_CALL(..., COLLECT(r.text))`. COLLECT is computed in the aggregation as usual, and the part that calls the model is moved after the LIMIT, so only the remaining groups are summarized.
- **Sorted results still arrive in whole batches**: when ORDER BY reads its results back, each vector holds up to 2,048 rows, so M2b's batching check treats ORDER BY as a source of whole batches and can look through LIMIT and MULTIPLICITY_REDUCER, without inserting an extra ACCUMULATE. TopK's scan is single-threaded, so the sort order isn't disturbed.
- The plan shape is `PROJECTION(llm) → LIMIT → MULTIPLICITY_REDUCER → PROJECTION → ORDER_BY`, and the TopK optimizer merges ORDER BY and LIMIT into TOP_K as usual.

### 6.3 Cost mode takes LIMIT into account
**Problem**: in `MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE llm(... {{r.text}} ...) RETURN r.id, m.title LIMIT 10`, the join removes no rows, so both placements have the same number of distinct inputs and M2c picks pushdown; but under pushdown the predicate is below the join and can't use the early stopping from 6.1.

**Approach**: when a query part has a single MATCH followed only by a RETURN/WITH with LIMIT (no ORDER BY, DISTINCT, or aggregation), the planner records skip + limit in `QueryGraphPlanningInfo::rowLimit`. In the cost comparison, the input count of a predicate attached at the very top of a candidate plan (directly followed by the LIMIT) is capped at 2 × limit / selectivity (0.1). As a result, the query above picks pullup, and the filter stops early.

### 6.4 Switch
`semantic_limit` (BOOL, default true): when it is off, none of 6.1–6.3 apply, which reproduces M2c's behavior for comparison experiments.

### 6.5 Measurements (Gemini 2.5 Flash, SemanticMovies)
| Query | On: `semantic_limit=true` (default, M2d) | Off: `semantic_limit=false` (behavior before M2d) |
|---|---|---|
| `MATCH (r:Review) WHERE llm(... negative ...) RETURN r.id LIMIT 1` | 10 calls, 137 rows, 2.5 s | — |
| Same, `LIMIT 10` | **52 calls, 210 rows, 13.0 s**, 13K prompt tokens | 1,918 calls, 20,652 rows, 114 s, 989K prompt tokens |
| Same, `LIMIT 100` | 196 calls, 2,251 rows, 20.3 s | — |
| `MATCH (m:Movie) RETURN m.title, llm('summarize the plot {{m.plot}} ...') ORDER BY m.title LIMIT 5` | **1 call, 5 rows, 2.0 s** | 459 calls, 4,999 rows, 145 s, 715K prompt + 261K completion tokens |
| `MATCH (r)-[:REVIEWS]->(m) WHERE llm(... {{r.text}} ...) RETURN m.title, r.id LIMIT 10` | cost picks pullup: **37 calls, 217 rows, 16.4 s** | pushdown: 1,722 calls, 18,795 rows, 102 s |
| `RETURN m.title, llm_agg(r.text, ..., 'summarize what the critics think ...') ORDER BY m.title LIMIT 3` | **1 call, 3 groups, 1.5 s**, 356 prompt tokens | 341 calls, 2,943 groups, 410 s, 2.43M prompt tokens |

- With the setting off, even "LIMIT 10" judges about 20,000 rows: 10 threads each finish judging a whole vector first (10 × 2,048) before the LIMIT stops them. This number is essentially independent of k, so only k = 10 was run.
- **Result quality**: checking the returned reviews against `sentiment_gt`, LIMIT 1 gives 1/1 negative, LIMIT 10 gives 10/10 (9/10 with the setting off), LIMIT 100 gives 84/100, and the join example gives 10/10 (8/10 with the setting off), consistent with the accuracy of about 0.91 measured in M1.
- There are more calls than "rows / 16": a slice's row count isn't necessarily a multiple of 16 (e.g. a 20-row slice takes two requests, 16 + 4), and rows the model fails to answer are retried one at a time (a mechanism that already existed in M1).
- The number of calls grows with k (10 → 52 → 196) instead of always judging whole vectors, which matches the behavior shown in Figure 9 of the iPDB paper.

### 6.6 Limitations
- This only takes effect when there are no row-removing operators between the LIMIT and the filter. ORDER BY (which must finish sorting first), aggregation, DISTINCT, and joins (under pushdown, the predicate is below the join) all block it. For queries with a single MATCH, cost mode tries to pull the predicate up to directly below the LIMIT.
- The existing LIMIT push-down optimizer looks for a LIMIT from the top of the plan downward, and can only pass through operators such as projections that don't change the row count. If a `WITH ... LIMIT` is followed by another MATCH or an aggregation, the LIMIT isn't found and the filter doesn't stop early; the projection move from 6.2 still applies, though. Cost mode also only considers LIMIT when there is a single query part (`MATCH ... RETURN ... LIMIT`).
- **Extra rows are judged when many threads start at once**: each thread sizes its first slice by "rows still needed", so with 10 threads starting at the same time, the first wave may judge up to 10 × 2k rows (with LIMIT 100, 2,251 rows reached the filter). The slices could be divided by the number of active threads, or rows currently being judged could be counted too; evaluating this is left to M2f. (Solved in M2f: all threads judge only one slice at a time; see 7.2.)
- The first slice is at least `llm_batch_size` rows, so even LIMIT 1 judges 16 rows (up to 160 when 10 threads start at once). Smaller slices would mean more round trips; it's a trade-off between tokens and latency.

## 7. M2f: Improvements made during evaluation
M2f is the evaluation phase ([llm_m2f_evaluation_en.md](llm_m2f_evaluation_en.md)). The evaluation uncovered the problems below, which were fixed on the spot. The effect of each fix was measured by alternating runs before and after the fix; the numbers are in Section 7 of the evaluation report.

### 7.1 cost counts only nodes that have edges
When `chooseSemanticPlacement` estimates pullup's distinct inputs, it assumes that the rows after the join fall uniformly on the scanned nodes. The new `getConnectedFraction` first looks at every relationship in the pattern that connects to this node: it divides the number of nodes with at least one edge of that kind in the degree statistics (`PlannerRelDirectionStats::numActiveBoundNodes`, the CSR-derived degrees in the ANALYZE statistics) by the total number of nodes, and takes the smallest fraction across those relationships. The uniform assumption is then applied only within that fraction of the nodes. The same fraction is also used in the semi-mask estimate (the mask only keeps nodes that have edges). When only schema statistics are available and there are no degrees, the fraction is taken as 1, i.e. the old behavior.

Example: in `(r:Review)-[:REVIEWS]->(m:Movie)`, only 3,038 of the 4,999 movies have reviews. The old estimate assumed that the 91,258 reviews would cover nearly all 4,999 movies; now the planner knows there are at most 3,038, so S5 switches to pullup.

New planner test `CostCountsOnlyConnectedNodes`: the synthetic graph gets 101 more movies with no reviews (600 in total, 499 of which have reviews). It asserts that cost picks pullup and sends only 499 inputs, versus 600 when pushdown is forced. With this fix temporarily removed, the test fails.

### 7.2 LIMIT: only one slice is judged at a time
In M2d each thread sliced on its own, so when several threads started at once, the first wave already judged many rows. Now `FilterLimitState` also tracks a "slice in progress":
- `beginSlice`: waits until no other thread is judging, then decides the size of this slice. The first slice is rows still needed × 2; after that, the number of rows still required is estimated from the pass rate of the rows judged so far, plus 50%; while no rows have passed yet, it is 2× the total number of rows judged so far. In every case it is at most 2× the total number of rows judged so far, and at least `llm_batch_size` rows. It returns 0 once there are enough rows.
- `endSlice`: records how many rows were judged and how many passed, and wakes up the waiting threads.

The requests within a slice are still sent concurrently by the runtime, so queuing up to judge slices does not drop the parallelism to 1. When the input is flat (one row per vector), there is no queuing and the old approach is kept; otherwise it would end up asking about one row at a time.

The cap "at most 2× the total number of rows judged so far" was added in the second version. The first version estimated only from the pass rate, and after joins (where reviews of the same movie are next to each other) and on rare predicates, it cut slices that were too large because the sample was too small (Section 7.2 of the evaluation report).

### 7.3 Request pool and a shared concurrency cap
`LlmRuntime::resolve` used to send requests in waves: `llm_threads` requests per wave, with the next wave sent only after all of them had returned. The new `callBatches` uses a request pool instead:
- It starts min(number of batches, cap) worker threads; each worker takes the next batch as soon as it finishes a request, without waiting for the whole wave;
- Each request must first acquire one of the runtime's slots (a counter guarded by a mutex and a condition variable). Slots are counted per runtime, so the number of in-flight requests for one llm expression across all threads never exceeds `llm_threads`;
- When one request fails, the other workers stop taking new batches, and once they have finished, the first exception is thrown. The existing `inFlight` waiters receive the same exception.

As a result, `llm_threads` now means "concurrency per llm expression" instead of "concurrency per call", and its default changes from 16 to 64 (Section 6.2 of the evaluation report: up to 64, time drops almost in proportion). This cannot deadlock: a thread waits for answers that other threads are currently asking for (M2c's `inFlight`) only after all of its own requests have finished and released their slots.

### 7.4 LLM usage in PROFILE
- **Functions report counters**: `FunctionBindData` gets a new virtual function `getProfileCounters()`, which returns (name, value) pairs in display order. `LlmCallBindData` returns its runtime's counters: calls, input_rows, rows_sent, failed_rows, prompt_tokens, completion_tokens, wait_ms.
- **Each runtime counts its own usage**: every `LlmRuntime` has its own `LlmUsageStats`, incremented alongside the process-wide `llm_usage()` counters. It also records the time threads spend in `resolve` waiting for the model (summed across threads).
- **Expressions aggregate the counters**: `ExpressionEvaluator::collectProfileCounters` walks the expression tree and sums counters with the same name. The function evaluator adds the counters of its own bindData.
- **Operators display them**: `PhysicalOperator` gets a new virtual function `getExtraProfilerAttributes()`, which `getProfilerKeyValAttributes` merges into the PROFILE attributes. FILTER and PROJECTION use the shared `getLlmUsageAttribute` to output a single line `LlmUsage: calls=..., ...`. It is one line because PROFILE attributes are stored in an unordered map, so splitting them over several lines would scramble their order.

The evaluator copies on all threads share the same runtime, so the original operator that PROFILE prints sees the usage of all threads.

### 7.5 Several llm conditions: comparing all placement combinations
The old rule decided for each llm condition individually whether to pull it up, using two extreme plans to make the decision: "everything pushed down" and "everything pulled up". With several conditions, the best plan may be a mix. For example, in "negative reviews whose movie is a horror film", putting the movie condition on the scan shrinks the join first, and putting the review condition after the join means only reviews of horror films need to be judged. But the old rule evaluated the review condition in the "everything pulled up" plan, where the movie condition had been pulled up too, so it looked as if all 80,000+ reviews would have to be judged.

`chooseSemanticPlacement` now works in two steps:
- **Estimation** is factored out into `estimateInputCost`: given where a condition sits in a plan, and where it sits in the "everything pushed down" plan, it computes the number of distinct inputs the condition will send to the model × the unit cost. With only one condition, the decision is exactly the same as before.
- **Search**: with 2–4 conditions, every pullup/pushdown combination is planned as a complete plan (at most 16, each taking milliseconds), and the one with the smallest "join cost + input cost of each condition" is chosen. With more than 4, it starts from the cheapest of three starting points (everything pushed down, everything pulled up, the old rule's result) and flips conditions one at a time until there is no further improvement.

New planner test `CostMixesPlacementsOfSeveralPredicates`: with both a review condition and a movie condition on the synthetic graph, the movie condition should be on the scan and the review condition after the join. With exhaustive search turned off (`MAX_EXHAUSTIVE = 0`), the test fails.

### 7.6 The planner and the optimizer use the same evaluation order
When several llm filters sit at the same position, their order also affects cost: it is better to run first the one that removes more rows, or that has fewer distinct inputs. Previously the planner ordered them as written in WHERE, and the optimizer (`appendFiltersStatsAware`) then reordered them by estimated row count. Two llm conditions have the same estimated row count (selectivity 0.1 for both), so the order depended on their positions in the predicate set and came out opposite to the planner's. The search in 7.5 estimated the planner's order, but the optimizer's order was executed, so it could pick the wrong plan.

Now both sides call `CardinalityEstimator::orderPredicatesForEvaluation`:
- cheap conditions come first, keeping their original relative order;
- among llm conditions, the one with fewer distinct inputs comes first (`getNumDistinctExpensiveInputs`: the product of the distinct-value counts of the function's argument columns; e.g. about 4,500 distinct movie plots versus 80,000+ review texts);
- remaining ties are broken by the expressions' unique names, so both sides produce the same result.

The optimizer only chooses among cheap conditions by estimated row count; llm conditions keep this order. Compared with the mock model on all 25 queries of the evaluation, only S14, which has two llm conditions, changed its plan; all the others were unchanged.

## 8. Verification

### 8.1 Full regression suite
- Before downloading `dataset` (at M1): 1,182 of 2,845 tests failed because of missing data.
- After downloading `dataset`, before M2 (the baseline): **2,844 of 2,845 passed**. The only failure is `dictionary_bug~orb383_relationship_projection_obfuscated.AnonymousParquetDeleteReload` (reloading parquet after a delete: expected 1 row, got 0; unrelated to LLMs). Another 258 tests are marked Disabled by Ladybug itself.
- After M2a: 2,845 of 2,846 passed; the only failure is still the parquet test above.
- After M2b: **2,846 of 2,847 passed** (the 2 extra tests are the two new CASEs); the only failure is still the parquet test above.
- After M2c: **2,854 of 2,855 passed** (the 8 extra tests are 7 planner unit tests and 1 new CASE); the only failure is still the parquet test above.
- After M2d: **2,856 of 2,857 passed** (the 2 extra tests are the planner test `CostStopsEarlyUnderLimit` and the CASE `SemanticLimit`); the only failure is still the parquet test above.
- After the first part of the M2f improvements (7.1–7.4): **2,857 of 2,858 passed** (the 1 extra test is the planner test `CostCountsOnlyConnectedNodes`); the only failure is still the parquet test above.
- After the second part of the M2f improvements (7.5, 7.6): **2,858 of 2,859 passed** (the 1 extra test is the planner test `CostMixesPlacementsOfSeveralPredicates`); the only failure is still the parquet test above.

### 8.2 `semantic_placement.test` (mock model, offline)
Small graph: 2 movies and 6 reviews (1 without text). After M2c changed the default to `cost`, the places in the first two CASEs that test pushdown explicitly use `CALL semantic_placement='pushdown'`.

`SemanticPlacement` (semi-mask off; `llm_usage().input_rows` shows how many rows reach the predicate):
| Case | pushdown | pullup |
|---|---|---|
| Negative reviews of Titanic | 5 rows | **2 rows** |
| `NOT llm(...)`, Heat | 5 rows | **3 rows** |
| `r.id > 2 AND llm(...)` | — | 3 rows (`r.id > 2` stays on the scan) |
| OPTIONAL MATCH | Same results, including the NULL row kept for the movie with no negative reviews | Same |

`SemanticBatching` (looking at `llm_usage().calls`):
| Case | Result |
|---|---|
| Two-variable predicate, `semantic_batching=false` | 5 rows, 5 calls |
| Two-variable predicate, `semantic_batching=true` | 5 rows, **1 call** |
| Pullup Heat query | 3 rows, 1 call |
| `RETURN llm(...)` after the join | 3 rows, 1 call, correct results (including NULL) |
| `EXISTS { ... WHERE llm(...) }` | Same results under pushdown and pullup |

`SemanticPlacementCost` (M2c, default settings, looking at `llm_usage().input_rows`):
| Case | Before | After |
|---|---|---|
| Negative reviews of Titanic, semi-mask off | 5 rows (pushdown) | **2 rows** (cost picked pullup) |
| `llm(...) = true AND r.text STARTS WITH 'T'` (single node) | 5 rows (llm evaluated first) | **2 rows** (`STARTS WITH` evaluated first) |
| `WITH m, count(*) AS n WHERE n > 2 AND llm(...) = false` | 2 groups (both sides of the AND evaluated together) | **1 group** (`n > 2` removes Titanic first) |

The tests also check the defaults of both settings (`semantic_placement` is now `COST`) and the error message for invalid values. M1's `llm.test` needs no changes and still passes.

### 8.3 `test/planner/semantic_placement_test.cpp` (planner unit tests, mock model)
E2E tests can only compare results and can't show where a predicate was placed, so separate C++ tests were written. They use `TestRunner::getLogicalPlan` to get the optimized logical plan and check whether the llm filter's input contains a join. The data is synthetic: 499 movies and 5,000 reviews (about 10 per movie), written by 50 critics who each wrote 100 reviews of 100 different movies.
| Test | What it checks |
|---|---|
| `FixedPlacements` | `pushdown` puts the filter on the scan, `pullup` puts it after the join |
| `CostKeepsPushdownWhenTheSemiMaskNarrowsTheScan` | Reviews of one movie: the review scan with llm is on the probe side, the semi-mask takes effect, cost keeps pushdown, and only 11 rows reach the predicate |
| `CostPullsUpWhenTheScanIsNotNarrowed` | Movies reviewed by one critic: pushdown would judge all 499 movies (the movie scan is on the build side and the semi-mask goes the other way), so cost picks pullup with only 100 rows; with the semi-mask off, "reviews of one movie" also switches to pullup |
| `CostKeepsPushdownWhenJoinsDoNotFilter` | When joins remove no rows, the predicate stays on the scan, whichever side of the relationship it is on |
| `CostAccountsForUnbatchedRows` | With `semantic_batching` off, rows after the join are one request each, so cost goes back to pushdown (32 calls; forcing pullup takes 100) |
| `CostMixesPlacementsOfSeveralPredicates` (M2f) | A review condition and a movie condition together: the movie condition is on the scan and the review condition is after the join; the test fails when the exhaustive search from 7.5 is removed |
| `CostCountsOnlyConnectedNodes` (M2f) | Only 499 of 600 movies have reviews: cost picks pullup and sends only 499 inputs (600 when pushdown is forced); the test fails when the fix from 7.1 is removed |
| `CostStopsEarlyUnderLimit` (M2d) | Reviews plus movie titles with `LIMIT 10`: cost picks pullup, the llm filter carries "stops after 10 rows", and fewer than 500 rows reach the model; with `semantic_limit` off, the filter goes back on the scan and judges at least one full vector (2,048 rows) |
| `CheapPredicatesFirst` | `llm(...) = true AND r.critic = ...`: the critic filter is below the llm filter |
| `ExpensivePredicateStaysAboveAggregate` | With batching off, an llm predicate that reads only the group key stays above the aggregation; `n > 5 AND llm(...)` is split, and `n > 5` is evaluated first |

To confirm that the tests actually catch regressions, the corresponding changes were temporarily reverted and the tests rebuilt: reverting the optimizer ordering made `CheapPredicatesFirst` fail, and reverting the aggregation push-down check made `ExpensivePredicateStaysAboveAggregate` fail; after the changes were restored, everything passed. Since M2d, 1 in every 5 reviews in the synthetic data contains "bad", which the mock model judges as negative, so that the LIMIT test has rows that pass the filter.

### 8.4 `semantic_limit.test` (M2d, mock model, offline)
The same small graph, with `llm_batch_size=1` so that the filter's first slice is as small as possible (twice the rows still needed). Looking at `llm_usage().input_rows`:
| Case | On: `semantic_limit=true` (default) | Off: `semantic_limit=false` |
|---|---|---|
| `WHERE llm(...) RETURN r.id LIMIT 1` | 2 rows (the first slice is reviews 1 and 2; review 2 passes) | 5 rows |
| `LIMIT 2`, `SKIP 1 LIMIT 1` | 4 rows (one slice of 4 reviews) | — |
| `RETURN r.id, llm(...) ORDER BY r.id LIMIT 2` | 2 rows | 5 rows |
| `llm_agg(...) ... ORDER BY m.title LIMIT 1` | 1 group | 2 groups |
| llm itself is a sort key, or inside DISTINCT | 5 rows (everything must be computed) | — |

Both settings return the same results; the test also checks the default value of `semantic_limit`.

## 9. Implications for later phases
1. **With deduplication and batching, pullup never has to ask more distinct questions than pushdown**: the rows that make it past the join all come from scanned rows, so pullup's distinct inputs are a subset of pushdown's. The remaining differences are mainly the extra join and materialization overhead, plus small differences in the answers caused by different batch composition.
2. **After M2c**, with default settings, where an llm predicate goes is decided by cost, and users no longer need to choose manually. What remains unmodeled is the selectivity of semantic predicates and the correlation among inputs (5.7).
3. **After M2d**, a LIMIT lets semantic filters stop early and lets LLM projections compute only the remaining rows. The original plan worried that M2b's `ACCUMULATE` would materialize all inputs first. In practice this only affects the engine's own work (the join results are stored once first), while model calls still stop early at the filter, so it was not changed to segmented reading.
4. **M2e (dedicated semantic operators) is most likely unnecessary**: of the two problems it was meant to solve, cross-batch deduplication is already exact thanks to M2c's `inFlight` table, and the lack of parallelism has been solved by M2f's request pool (7.3). Unless a new bottleneck shows up on LDBC later, the recommendation is not to build it.

## 10. Reproduction
```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release --config Release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="*semantic_placement*:*semantic_limit*:*function~llm.*"
ctest --test-dir build/release/test -j 8 --timeout 900     # full regression suite, about 12 minutes
```
Gemini experiments: run the following in order on the SemanticMovies database (call `CALL llm_usage()` first to reset the counters):
```cypher
CALL semantic_placement='pushdown';   -- or 'pullup'
CALL semantic_batching=true;          -- false reproduces M2a's per-row calls
CALL enable_semi_mask=false;          -- turn off for comparison; the default is true
CALL llm_max_calls=20000;             -- pushdown + semi-mask off needs about 5,300 requests
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE m.title = 'The Big Sleep' AND llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}')
RETURN r.id;
CALL llm_usage() RETURN *;
```
Primary-key-side example:
```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.critic = 'Roger Ebert' AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN DISTINCT m.title;
```
M2c examples (the default is already `cost`; for comparison, use `CALL semantic_placement='pushdown';`):
```cypher
// even with the semi-mask on, pushdown has to judge all 4,999 movies, so cost switches to pullup
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.text CONTAINS 'masterpiece' AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN DISTINCT m.title;
// the AND is split and n >= 50 removes groups first; writing WHERE (n >= 50 AND llm(...)) = true reproduces the old behavior
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m, count(*) AS n
WHERE n >= 50 AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN m.title;
```
`EXPLAIN LOGICAL <query>` shows where the llm filter is: attached to `SCAN_NODE_TABLE` means pushdown; above `HASH_JOIN` and `ACCUMULATE` means pullup. Planner unit tests:
```bash
build/release/test/planner/planner_tests --gtest_filter="SemanticPlacement*"
```
M2d examples (the default is `semantic_limit=true`; for comparison, use `CALL semantic_limit=false;`):
```cypher
// stop once 10 negative reviews have been found
MATCH (r:Review) WHERE llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}')
RETURN r.id, r.sentiment_gt LIMIT 10;
// summarize only the 5 movies left after sorting
MATCH (m:Movie)
RETURN m.title, llm('google/gemini-2.5-flash', 'summarize the plot {{m.plot}} in one {sentence STRING}') AS s
ORDER BY m.title LIMIT 5;
// summarize only the 3 remaining groups
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
RETURN m.title, llm_agg(r.text, 'google/gemini-2.5-flash', 'summarize what the critics think in one {sentence STRING}') AS s
ORDER BY m.title LIMIT 3;
```
