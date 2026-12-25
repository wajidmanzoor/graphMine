# Arb-Nucleus

`nucleus-decomposition` returns the support and nucleus number of every
r-clique. An s-clique supports each of its r-cliques. When one r-clique
is removed, the s-clique stops supporting all the others. Each number
is the largest support threshold at which that row can survive.
For example, the four triangles in a single tetrahedron have support
and nucleus number one for r = 3 and s = 4.

```python
from itertools import combinations
from graphmine import Graph, run

graph = Graph.from_edges(list(combinations(range(4), 2)), directed=False)
answer = run("nucleus-decomposition", graph, backend="arb-nucleus",
             device="cpu", parameters={"r": 3, "s": 4, "requested_k": 1})
print(answer["result"]["nuclei"])
```

Use an undirected graph of up to 24 vertices and 2 ≤ r < s ≤ 5. The
defaults are 3 and 4. Loops, weights and duplicate adjacencies have no
effect. For r = 2 and s = 3, the edge truss number is the nucleus number
plus two. A null threshold selects the greatest positive level. When
there is no positive level, the default returns no groups.

The `cliques` table includes zero-support rows in canonical input order.
Each nucleus contains zero-based `clique_indices` into that table, the
union of their typed vertex IDs, and the number of intact s-cliques.
Rows are linked through intact s-cliques at the selected level. Different
groups may share vertices. The `nuclei` port contains the group vertex
lists and the `maximum` port contains the greatest nucleus number.

## Local build

Configure the native runtime with `-DGRAPHMINE_WITH_ARB_NUCLEUS=ON`.
The default is off. The tested Linux x86-64 build uses GCC 13, C++17,
16-byte compare-and-swap support and a single Parlay worker. The source
[lock](../third_party/arb-nucleus/SOURCE_LOCK.json) includes the original
ParlayLib gitlink. Both MIT notices are installed with the worker.

The worker uses the original degree order, filtered graph, single-level
hash table, clique counter and bucket peeling routine. Only positive
supports enter the upstream hash table. The adapter restores missing
zeroes, remaps the keys to external IDs and checks the returned labels.
At each level k all surviving rows must have at least k intact supports.
Removing level k one row at a time with at most k remaining supports
proves no such row belongs to level k+1. The adapter rejects incomplete
or inconsistent results. Output and work budgets still apply.
