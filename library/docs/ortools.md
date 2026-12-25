# OR-Tools CPU profiles

Enable `GRAPHMINE_WITH_ORTOOLS` locally and specify `backend="ortools"`.
The option defaults to OFF. Native automatic selection skips these profiles.
The [upstream commit](../third_party/ortools/PROVENANCE.json) is
`8dc64bbc69a739c55a2fa40a2ec5c18345acee7b`. All three solvers run inside
one private C++20 worker behind the C++17 runtime and the C ABI. The worker
receives only dense indices and bounded numerical input. The host restores
external IDs, enforces deadlines and checks each witness.

| Problem | Supported inputs and outputs |
|---|---|
| `traveling-salesperson` (59) | Connected undirected graphs, 2–128 vertices and integral lengths 0–1,000,000. Drop loops and minimize parallel lengths. Original all-pairs shortest paths build the metric closure. Expand each leg back to input edges and check the cost. For `cycle=false`, open the tour by dropping its longest metric leg. The route may revisit vertices. |
| `min-cost-flow` (101) | Directed graph, 1–4,096 vertices, at most 65,536 non-loop arcs. Drop loops and reject parallel arcs. Each vertex needs an integer demand. Negative demand is supply. Edge weight is cost and `attributes.capacity` is nonnegative, both default to one. Absolute values are at most 1,000,000 and the sum of capacities times absolute costs must be below 2⁵⁰. Original cost scaling must return OPTIMAL. Recompute cost and check every balance and capacity. |
| `bipartite-matching` (293) | Undirected complete balanced bipartite input with 1–128 vertices per side. Set `attributes.side` to `left` or `right`, `perfect_matching_required=true`, `weight_mode=edge_weight` and `objective=minimum_cost` or `maximum_weight`. Require exact quality and integral weights from −1,000,000 to 1,000,000. Retain the best parallel edge. Use the upstream Kuhn–Munkres implementation. Verify the permutation and recompute the objective from the original edge IDs and weights. |

Tour methods include `christofides` (default, explicit minimum-weight perfect
matching), `two_opt` (cheapest-arc start and greedy descent with only
TwoOpt enabled) and `guided_local_search` (cheapest-arc start and 150 ms
search budget). Search results can vary with timing. No method claims a
globally optimal tour. The shared `greedy` option is exclusive to NetworkX.
The pin has no verified OR-Tools network simplex or Jonker–Volgenant profile.

## Reproducing the local build

Use Linux x86-64 with a C++20 compiler, CMake, Ninja, GNU tar, Python 3.11+
and binutils. The tested toolchain was Ubuntu 24.04, GCC 13.3 and CMake 3.28.
Place the two exact archives in the dependency cache. The following optional
preparation step uses network access. CMake and the worker builder run offline.

```sh
set -e
cache=/tmp/graphmine-native-dependencies
python3 - "$cache" <<'PY'
import hashlib, json, pathlib, sys, urllib.request
meta = json.loads(pathlib.Path("library/third_party/ortools/PROVENANCE.json").read_text())
directory = pathlib.Path(sys.argv[1]) / "ortools" / meta["commit"][:12]
directory.mkdir(parents=True, exist_ok=True)
for key, name in (("archive", "source.tar.gz"), ("sdk", "sdk.tar.gz")):
    path = directory / name
    if not path.exists():
        urllib.request.urlretrieve(meta[key], path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != meta[key + "_sha256"]:
        raise SystemExit(f"Unexpected digest for {path}")
PY
cmake -S library/runtime -B build-ortools -G Ninja \
  -DGRAPHMINE_WITH_ORTOOLS=ON -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$cache"
cmake --build build-ortools --target graphmine-native
cmake --install build-ortools --prefix "$PWD/local-ortools"
```

The source lock covers 18 unchanged files including the license and solver
entry points. The complete original source archive supplies all compilation
units. The Ubuntu 24.04 v10.0-rc.1 SDK supplies protoc and support libraries.
Its solver headers, solver libraries and solver CMake package are excluded
during extraction. All three OR-Tools shared libraries are built from the
pinned source. The default upstream dynamic Gurobi interface is compiled
because the linear solver wrappers reference it. None of these profiles
loads or requires a Gurobi solver. The library allowlist excludes it.

Installation includes the worker and its verified dependency files under
`libexec/graphmine`. The source lock, build receipt and support notices are
under `share/graphmine/licenses/ortools`. The builder checks each reused input
against the archives and checks the resolved library paths and symbols with
`ldd -r`. The cache is platform-specific. A different compiler requires a fresh
build cache. See the [fixture report](../../docs-internal/extension/ortools_checks.json)
for the measured scope.
