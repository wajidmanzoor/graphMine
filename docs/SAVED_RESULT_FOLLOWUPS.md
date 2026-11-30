# Saved-result follow-ups and natural definitions

The development implementation inspects the previous analysis before routing a
new calculation. It preserves the saved problem, parameters and revision. It
does not send full result collections to the model.

## Summary, search, then detail

1. Build or reuse the private SQLite row index for the saved revision. The first
   build reads the saved artifact locally, within its existing byte limit;
   subsequent queries use the index. Summaries include retained row counts,
   scalar values, numeric field ranges, group sizes and a bounded size histogram.
2. The router receives that summary, a bounded conversation window and the
   previous inspection. It selects a typed operation: `summary`, `count`,
   `rows`, or `members`. It never supplies SQL, Cypher or executable expressions.
3. Code validates output and field identifiers, computes the query over all
   retained rows, then returns only the requested page. Supported predicates are
   scalar equality/inequality and numeric comparisons, combined with AND.
   Search is a literal case-insensitive substring of indexed rows or saved
   entity names. Sorting has stable positions for ties. An ambiguous name that
   matches over 100 entities requires a narrower search.
4. Most questions take one model call and one query. A question such as “who is
   in the largest group containing this person?” can first search groups, then
   fetch that group's members. Each turn allows at most three successful
   lookups and one repair of an invalid selection/filter. Exhaustion produces a
   clear error; it never silently starts a different calculation.
5. Code writes the numerical answer from query results. Each answer records its
   workflow ID, revision, queries, returned pages and exact source reference.
   Follow-ups reuse that inspection for “those”, “next” and numbered references.
   Returned group/row numbers identify stable saved positions, not new ranks.

For maximal cliques, “how many have size 6?” counts the size-six groups in that
output. Counting every six-clique in the input is a different calculation: a
maximal seven-clique alone contains seven six-cliques. Tests use synthetic
disjoint complete components to verify this distinction without publishing a
private conversation or dataset.

## Bounds and scope

- At most 24 outputs and 16 scalar fields per output enter a catalog; omitted
  outputs/fields are counted explicitly. The catalog is capped at about 14 KB.
- Group histograms show at most 16 sizes, with an explicit completeness flag.
  An omitted size is never evidence that its count is zero.
- Detail pages contain at most 20 items and each query response is capped at
  16 KB. Large cells become marked previews, not exact values. Group membership
  pages use the membership index and do not load the entire group's raw row.
- Each SQL query has a 10-second execution deadline. A timeout fails the query;
  no partial count is returned. The enclosing turn remains cancellable.
- Complete output means complete under the saved parameters. Incomplete output
  supports counts of retained rows only. Method quality remains separate: a
  complete heuristic output is still heuristic. Scalar counts and capped
  membership outputs retain their own completeness states.
- Unsupported aggregations, unseen fields and ambiguous references require a
  more specific request. This is bounded saved-output inspection, not an
  arbitrary SQL or statistical-expression interface. Existing result-table
  search, filters, exports and graph display controls remain available.

Evaluation replay requests and explicit calculation/clarification choices keep
their established paths. Account admission, role selection, cancellation and
model-call capture also apply to inspection. Streamed responses preserve the
model identity returned by the provider.

## Natural definitions

General concepts backed entirely by local documentation and contracts are sent
to the configured analyst role with an instruction to explain them in its own
words. A short, explicitly hypothetical example is allowed; claims about the
actual loaded graph, people or computed counts are not.

Citation identity is checked in code. Paraphrased explanations receive a second
analyst call that reviews their meaning against the cited definitions, including
distinctions such as maximal versus maximum. A failed draft gets one repair;
repeated failure falls back to exact source text. Normal paraphrasing uses two
model calls, with a maximum of four including repair and review. Calls use
strict JSON, temperature zero and no reasoning budget, through the existing
account admission path. A configured analyst adapter outage still fails loudly.

The UI says **Definitions reviewed** and identifies this as model review. It is
not a proof of semantic correctness. Computed result answers and web quotations
retain the stricter existing checks. Offline Dataset Studio checks retain their
existing sentence-matching contract; they are not an independent reproduction
of the online semantic review.

## Verification

`test_result_queries.py` checks full-index counts beyond the summary, omitted
histogram sizes, stable pagination, large group membership, integer precision,
Unicode search, literal query text and oversized-cell previews.
`test_result_followups.py` exercises actual saved artifacts and the conversation
flow, chained searches, revision/workspace isolation, partial-output scope,
clarification preservation and JSON/SSE provider transport. Model decisions are
controlled fixtures, not a measurement of live-model accuracy.

`test_concept_answers.py` and `test_grounded_lanes.py` exercise paraphrase review,
maximal/maximum errors, invented graph facts, citation rejection, repair,
fallback and recorded model calls. `test_workspace_grounding.py` checks desktop
and mobile rendering, reloads, source details and the distinct review badge in
Firefox. A live-model conversational evaluation remains separate from these
contract tests.
