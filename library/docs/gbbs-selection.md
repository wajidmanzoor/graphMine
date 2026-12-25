# GBBS set cover and densest subgraph

The two CPU profiles share the optional `GRAPHMINE_WITH_GBBS=ON` build and
the existing one-request worker, with the pinned ParlayLib in sequential
mode. Select `backend="gbbs"` explicitly. The [source provenance](../third_party/gbbs/PROVENANCE.json)
and [lock](../third_party/gbbs/SOURCE_LOCK.json) cover both headers,
the original dependencies and their MIT licenses.

## Set cover

Use `set-cover` on an undirected graph. Each vertex has `attributes.side`
equal to `left` for sets and `right` for elements. A cross-side edge means
membership. Drop loops, collapse duplicates and ignore weights. Every
element must have an incident set. Empty sets are allowed. The universe
must be nonempty. The vertex port contains the original IDs of chosen sets.

GBBS MANISBPT11 packs source rows in place. The adapter uses the upstream
filter to retain only set-to-element arcs. Each element has two columns
with identical incident sets. This preserves the family of feasible covers,
the optimum and the cost of each cover. It avoids the unsigned subtraction
`cur_bkt - 1` in the pinned threshold at degree one. Both copies are covered
together, so any nonempty remaining row has at least two elements.

The limits are 65536 distinct memberships and 4096 vertices after copying
elements. Verify all IDs and coverage against the original graph. If the
largest set has size M, every solution uses at least ceil(|U| / M) sets.
The reported bound divides the actual cardinality by that lower bound.
It is an instance certificate. The parallel algorithm uses approximate
buckets and does not assert the sequential greedy logarithmic guarantee.

## Densest subgraph

Use `densest-subgraph` with `solution_quality="approximate"`,
`clique_order=2`, `minimum_vertices=1` and unweighted edges. The maximum
input is 4096 vertices and 131072 normalized undirected edges.

The pinned Charikar routine returns a scalar. In a separate translation
unit the [observers](../runtime/thirdparty/gbbs_trace.cpp) call the original
degeneracy ordering and maximum reduction and pass through their results.
They retain the actual permutation and first maximizing index. No solver
code is edited. For a winner i the candidate has n − i vertices, the
suffix beginning at i. The upstream reverse scan is exclusive, so its raw
value counts twice the edges **strictly after** i divided by n − i.
The adapter checks that value and records it as `upstream_exclusive_score`.
It computes the returned density as induced edges over vertices in the
selected suffix, including i.

For any subset, the maximum number of forward neighbors in the recorded
order bounds its density, since each edge contributes exactly once. Half
the maximum degree is another upper bound. If the tighter bound exceeds
twice the returned density the request fails with `unsupported_input`.
Otherwise the ratio to the returned density certifies a factor of at most
two. The bound is one when the graph has no edges. Equality with the upper
bound certifies optimality.
