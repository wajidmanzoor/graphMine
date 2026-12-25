# Native LEMON Bellman–Ford

CSV 39 adds the `lemon` CPU backend for `single-source-shortest-paths`. It calls
the unchanged LEMON 1.3.1 Bellman–Ford template at Mercurial revision
`bdabbf66b2ad131199059736178664f44c69adaf`. The official release archive's
`.hg_archival.txt` identifies that revision. All 133 selected upstream files
are byte-identical to the archive and have a checked source lock; the BSL-1.0
license remains in the snapshot.

## Build

```sh
cmake -S library/runtime -B build/lemon -DGRAPHMINE_WITH_LEMON=ON
cmake --build build/lemon --parallel
cmake --install build/lemon --prefix /your/install/prefix
```

The small dependency defaults ON. `GRAPHMINE_WITH_LEMON=OFF` retains its catalog
entry with `compiled: false` and an unavailable stub. No source download or
external linear-programming solver is needed. GraphMine's build recipe compiles
the seven unchanged core source files listed in upstream's CMake file and
generates its configuration header with LP/MIP features disabled. This avoids
importing the old release's global CMake policies into GraphMine. The native
runtime keeps its C++17 interface and C ABI; no separate runtime process or
Python interpreter implements this backend.

Source presence does not grant execution admission. Matching current-build
reports and the ordinary GraphMine evidence checks are required.

## Signed lengths

The existing default, `weight_policy=nonnegative`, is unchanged. Stored negative
lengths are rejected, including self-loop lengths before normalization. Explicit
`weight_policy=allow_negative` selects the signed-length capability. For example,
the parameter file can contain:

```json
{"source": "start", "weight_policy": "allow_negative", "return_predecessors": true}
```

GraphMine preserves direction, discards loops, retains minimum parallel lengths
and restores typed IDs. An undirected edge becomes two arcs. With signed lengths,
a source-reachable negative cycle in this normalized graph rejects the whole
request with `unsupported_input`: finite shortest distances do not exist for the
requested computation. An unreachable negative cycle has no effect. A reachable
undirected negative edge therefore rejects the request; a negative self-loop is
discarded in signed mode.

The optional cutoff remains nonnegative and inclusive. LEMON computes complete
distances first, then GraphMine filters final distances above the cutoff. For
`start → a` of cost 10 and `a → b` of cost −9, cutoff 2 retains b at distance 1
while hiding a. A retained vertex's predecessor can consequently be outside the
cutoff. Predecessors describe the upstream shortest-path forest; ties need not
match another backend's valid forest. Unreachable or filtered distances are null,
and the source has distance zero and a null predecessor.

## Arithmetic and limits

The upstream template accepts custom arithmetic operations. GraphMine supplies
its existing exact rational type over admitted binary64 edge values, a distinct
infinity value, and budget accounting in those operations. The solver itself is
unchanged. `distance_exact` is authoritative; the numeric display indicates
rounding and uses a rational object when a finite cost exceeds binary64 range.
This preserves the existing exact CPU distance contract, including cancellation
and large sums. The upstream graph uses signed integer indices, so at most
`INT_MAX` vertices and normalized arcs are admitted.

Native automatic selection keeps the original C++ backend first for the default
mode. The signed mode requires an eligible Bellman–Ford backend. An explicitly
requested backend is never substituted, and the existing NetworkX/cuGraph
profiles retain their nonnegative-only parameter limits.

## Validation scope

The public API fixtures compare signed graphs against both exhaustive simple-path
enumeration and NetworkX Bellman–Ford. They exercise negative cycles, loops,
parallel lengths, cutoffs, exact costs, typed IDs, source validation and budgets.
Default-mode fixtures compare the existing native C++ and Python twins. These
checks cover the declared fixtures; they do not claim universal correctness or
completion of the lower-priority LEMON candidates. Final completion and evidence
paths belong in `docs-internal/extension/STATUS.md`.

## Global minimum-mean cycles

For `negative-cycles-min-mean-cycle` use the explicit CPU backend
`lemon-karp-mmc` or `lemon-howard-mmc`. The existing `lemon` backend
retains Bellman-Ford detection and optional source-reachable witnesses.
Both optimizers consider all components. Leave `source` unset. Loops are
dropped, parallel weights minimized, and undirected edges treated as
pairs of opposite arcs. The limit is 512 vertices and 32768 input edges.
Every retained weight must be a multiple of 1/1024 with magnitude at most
one million. Multiplication by 1024 is exact in binary. The adapter rejects
off-grid costs and an exhausted Howard iteration limit (10000).

`minimum_mean` is null when the normalized graph is acyclic. Otherwise
`cycle` lists the minimizing vertices and repeats the first vertex at the
end. The result also contains a rational `minimum_mean_exact`. The adapter
checks path continuity and simplicity, sums original normalized weights and
runs all-source Bellman-Ford with the candidate mean subtracted from each
cost. Any negative cycle in the shifted graph invalidates the witness.
`detected` is true precisely when a cycle has negative total weight.
