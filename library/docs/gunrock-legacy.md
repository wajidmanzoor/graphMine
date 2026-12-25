# Original Gunrock connected components and SALSA

Select `gunrock-legacy` explicitly. The [locked sources](../third_party/gunrock-legacy/PROVENANCE.json)
use a standalone CUDA 10.2 worker. The modern [Gunrock profiles](gunrock.md)
have their own toolchain and remain independently selectable.

## Local build

Run the preparation step once on Linux x86-64 with Python 3.12, dpkg-deb,
G++ and libgomp. Omit `--fetch` to verify an existing cache offline. The installer
checks the archive sizes and SHA-256 digests, copies original notices and
records the linked worker hash. The worker compiles with a private G++7
sysroot to compute_60 PTX for driver JIT. No system CUDA packages are replaced.

```sh
cache=/tmp/graphmine-native-dependencies
python3 library/third_party/gunrock-legacy/build_worker.py --cache "$cache" --fetch
cmake -S library/runtime -B build-legacy -G Ninja \
  -DGRAPHMINE_WITH_GUNROCK_LEGACY=ON -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$cache"
cmake --build build-legacy --target graphmine-native
cmake --install build-legacy --prefix "$PWD/local-legacy"
```

The worker library option defaults to OFF. The [source lock](../third_party/gunrock-legacy/SOURCE_LOCK.json)
covers two upstream revisions and 19 dependency archives. Gunrock v0.5.1
supplies framework headers, utilities and matching CUB and ModernGPU gitlinks.
The application include order places the original four CC files first.
`GR_CUDA_ARCH=300` selects the same policy as the older release. Neither
solver has a patch. Build notices include the Gunrock, ModernGPU, CUB, Boost
and CUDA notices. The [JSON Spirit attribution](../third_party/gunrock-legacy/NOTICES.json)
records the dates in Gunrock's embedded headers and the MIT license text source.

## Weakly connected vertex groups

Row 71 uses `gunrock_cc` at `386d04450b9ae11097e9789a648042d4d310f199`.
The later pin still contains the complete CC application but lacks the original
`gunrock/util/memset_kernel.cuh` framework dependency. Labels survive the
call in the allocated output array. The convenience function reads an
expired local count, so the adapter takes only the label array and reports
the size of the validated group list. It checks reachability within every
group and rejects any arc crossing group labels.

Use `connected-components` with `connectivity_mode=weakly_connected`.
Preserve all input vertices, project to undirected topology, drop loops,
collapse parallel edges and ignore weights. The limits are 2–2,048 vertices
and 1–131,072 normalized symmetric arcs. The [Gunrock framework paper](https://arxiv.org/pdf/1701.01170#page=28)
describes filtered hooking and pointer jumping. Row 65 remains uncredited
because a separate implementation of its named methods has not been verified.

## SALSA

Row 240 uses the original `SALSAProblem` and `SALSAEnactor` at
`0c9a96dd64ddeecae9208644631983fc889b32b4`. This version includes the
solver omitted from the newer framework snapshots. Both CSR inputs set
`out_nodes` to the number of nonempty rows so each role starts uniformly
on its own active vertices. After the requested iterations, the runtime
checks each returned vector against its stationary distribution. A bipartite
component retains the fraction of active vertices on that side that it had
at initialization. Within the component, probability is proportional to degree.
Inactive roles must have zero probability. The two returned vectors are the
unaltered GPU scores. They must each meet the requested L1 tolerance.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), ("0", "a"), ("a", 0)], directed=True)
result = run("salsa", graph, backend="gunrock-legacy", device="gpu",
             parameters={"max_iterations": 512, "tolerance": 1e-9})
hubs = result["ports"]["hubs"]["value"]
authorities = result["ports"]["authorities"]["value"]
```

Supports 2–128 vertices and between the vertex count and 4,096 normalized
arcs. The lower bound accommodates the upstream edge-sized scan buffer.
The upper bound and degree limit keep the two-hop frontier within the
original example's queue sizing. The iteration limit is 1–4,096 and the
tolerance range is 10⁻¹² to 10⁻⁵. A run outside tolerance fails explicitly.
See the [formal contract](../../problems/135_salsa/problem.json) and
[GPU0 validation](../../docs-internal/extension/gunrock_legacy_checks.json).
