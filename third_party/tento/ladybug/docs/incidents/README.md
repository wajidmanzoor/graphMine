# Incident and post-mortem documentation

This directory holds **incident reports** and **post-mortem documents** for significant bugs, test failures that reveal design or contract issues, and production or CI incidents. The goal is to learn from failures and make the reasoning behind fixes traceable.

---

## When to write an incident document

Write a document when one or more of the following apply:

- An E2E or important test fails and the root cause is non-obvious or involves API/contract misuse.
- A bug affects correctness or stability and the fix is worth explaining for future maintainers.
- A production or CI outage or regression occurs and you want a blameless record of what happened and how it was fixed.
- The same class of bug could recur (e.g. inconsistent use of APIs) and you want to capture the lesson.

You do **not** need a full document for trivial one-line fixes or typos unless they had notable impact.

---

## Where to store documents

- **Location:** `docs/incidents/`
- **Naming:** `YYYY-MM-DD-short-slug.md` (e.g. `2026-02-16-copy-rel-segment-planner-schema-groups.md`).
- **Format:** Markdown; store in the repo so the document is versioned and traceable from the fix commit.

---

## Recommended structure of an incident document

Use these sections so reports are consistent and easy to scan:

| Section | Purpose |
|--------|--------|
| **Author** | Optional. Your name or handle for attribution and traceability. |
| **Summary** | 2–4 sentences: what failed, where, and the one-line root cause. |
| **Impact** | Who/what was affected (tests, users, CI) and severity. |
| **Root cause** | Why it happened: code/API/contract involved and the exact mismatch or bug. |
| **Timeline** | Short chronology: when the failure was seen, when it was diagnosed, when the fix was applied. |
| **Resolution** | What was changed (file(s), condition, code) and how to verify (command or test). |
| **Lessons learned** | What to do differently (e.g. use one consistent API, align similar code paths). |
| **Action items** | Optional follow-ups (tests, comments, docs) with owner/status if applicable. |
| **References** | Links to files, tests, and commits that matter. |

Keep the report **blameless**: focus on systems, APIs, and process, not on individuals.

---

## Industry practices we follow

- **Blameless post-mortem** (e.g. Google SRE): describe what happened and why the system allowed it, not who “caused” it.
- **Single, versioned location**: all incident docs live under `docs/incidents/` in the repo so they are searchable and tied to the codebase.
- **Dated, descriptive filenames**: `YYYY-MM-DD-slug.md` makes ordering and discovery easy.
- **Structured sections**: Summary, Impact, Root cause, Resolution, Lessons learned (and optional Timeline, Action items) so every report can be read the same way.
- **Traceability**: documents reference source files, tests, and (where useful) commits so future readers can jump from doc to code.

---

## Index of incidents

| Date | Document | Short description |
|------|----------|-------------------|
| 2026-02-16 | [2026-02-16-copy-rel-segment-planner-schema-groups.md](2026-02-16-copy-rel-segment-planner-schema-groups.md) | CopyRelSegmentTest failure; wrong schema group check in `planCopyRelFrom` vs Partitioner’s single-group requirement. |

| 2026-02-16 | [2026-02-16-connection-close-sigsegv.md](2026-02-16-connection-close-sigsegv.md) | SIGSEGV when Connection destroyed while query workers still running; fix: wait for in-flight queries before destroying ClientContext. |

| 2026-02-17 | [2026-02-17-minimal-test-checkpoint-timeout.md](2026-02-17-minimal-test-checkpoint-timeout.md) | CI minimal test: CloseConnectionWithActiveTransaction fails in TearDown; checkpoint times out because Connection destructor skips rollback and transaction stays in manager. |

| 2026-02-17 | [2026-02-17-fsm-leak-copy-rollback-recovery.md](2026-02-17-fsm-leak-copy-rollback-recovery.md) | FSM leak after COPY + ROLLBACK + RELOAD: two e2e tests see 95 used pages instead of 4; analysis and options (audit allocation paths, checkpoint/reload). |

| 2026-10-03 | [2026-10-03-list-filter-null-and-empty-lists.md](2026-10-03-list-filter-null-and-empty-lists.md) | `LIST_FILTER` wrong results: NULL flag read at the selection index instead of the row position (lambdas that refer to outer variables), and empty lists keep a stale output entry from an earlier chunk. |

| 2026-10-06 | [2026-10-06-list-lambda-struct-fields-and-shared-lists.md](2026-10-06-list-lambda-struct-fields-and-shared-lists.md) | List lambdas read the wrong elements: field access on a STRUCT/NODE/REL parameter (`x -> x.v`) ignored the slice's data offsets, and lambdas over the same list overwrote each other's parameter state. |

| 2026-10-06 | [2026-10-06-var-length-lower-bound-zero-and-recursive-rel-crash.md](2026-10-06-var-length-lower-bound-zero-and-recursive-rel-crash.md) | Variable-length paths with lower bound 0 lose the empty path and duplicate cycles back to the source; a recursive-pattern predicate on the whole relationship (`r IS NOT NULL`) crashes at bind time. |

| 2026-10-08 | [2026-10-08-explain-drops-nested-call-parameters.md](2026-10-08-explain-drops-nested-call-parameters.md) | `EXPLAIN` dropped an operator parameter with nested calls (e.g. a lazy relationship predicate with `STRUCT_PACK(r.a,r.b)`): the comma-splitting heuristic restarted at the inner call; fix: split only at commas outside parentheses. |

| 2026-10-28 | [2026-10-28-shortest-path-node-predicate-direction.md](2026-10-28-shortest-path-node-predicate-direction.md) | Shortest path node predicates (`(r, n \| WHERE ...)`) checked the mask on every node but the search source, so the start or the end was constrained depending on the search direction (0 rows vs 3 for the same query); fix: intermediate nodes only, checked when a node is extended. |

| 2026-10-29 | [2026-10-29-llm-agg-sends-no-values.md](2026-10-29-llm-agg-sends-no-values.md) | `llm_agg` sent each group as `{"id":0}` without its values, so a real model made its answers up: since M3 phase 1 the request rows use `inputNames`, which `llm_agg` left empty; mock tests never built the request text. |

| 2026-10-29 | [2026-10-29-nested-aggregation-through-with-alias.md](2026-10-29-nested-aggregation-through-with-alias.md) | `WITH count(x) AS c WITH c + 1 AS n RETURN sum(n)` was rejected as a nested aggregation: the check walked into `n`'s expression and no longer found `c` in scope; fix: stop at expressions that are in scope. Blocked `llm_agg` over subgraphs (G1). |

| 2026-11-02 | [2026-11-02-lazy-judging-reads-unset-search-cardinality.md](2026-11-02-lazy-judging-reads-unset-search-cardinality.md) | The semantic placement counted the end nodes a path search judges from the search operator's row estimate, which the planner never set (default 1): searching from 1,000 end nodes that reach every start node looked cheaper than judging the start nodes first; fix: set the search's number of paths on the operator. Found by the G2 sweep. |

| 2026-11-10 | [2026-11-10-acyclic-check-off-by-one-node.md](2026-11-10-acyclic-check-off-by-one-node.md) | `ACYCLIC` variable-length patterns compared the wrong nodes: for a path v0…vL the check covered v0…v(L-2) instead of the intermediate nodes v1…v(L-1), so a path could pass an intermediate node twice (`x>b>c>b>d`) and paths through their own source were dropped; patterns of up to 3 relationships were unaffected. Fix: compare intermediate nodes only, all of them. |

*(Add new rows here when you add a new incident document.)*
