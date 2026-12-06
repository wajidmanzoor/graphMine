# Combined native extension checkpoint

The frozen combined run passed on 2026-12-06: 126 CPU and 27 GPU profiles,
817 CPU fixtures per build, 255 GPU fixtures per device, 42 independent oracle
suites (129,076 requests) per build, and 100 installed C/C++ calls. All 27 GPU
profiles have evidence from both required GPU UUIDs. The source-bound audits
report no missing profiles or verification issues. See
`validation/extension/checkpoint/final/summary.json`, `all-audit.json`,
`off-audit.json`, and `artifact-sha256.json` for the complete recorded result.

After restoring the original Python reference defaults, all four native fixture
reports were rerun against the corrected package. The unchanged C++ oracle,
CTest, and installed C/C++ reports remain valid for the same compiled sources
and binaries. `summary.json` records this refresh explicitly. The isolated broad
test interpreter also needed an import-path `.pth` for semantic subprocesses;
`checkpoint-environment.json` and its two-case JUnit/log record that environment
repair without changing application source.

Run only after merging the final NetworkX and learning contracts into the checkpoint
worktree. Development preflight reports do not establish final-source acceptance.
The prepared worktree is `graphMine-ext6-native-checkpoint`; its all-enabled build
is `/tmp/graphmine-ext6-native-all`, and the root CUDA-off runtime is
`/tmp/graphmine-ext6-native-off/runtime`. The final compiled coverage is 126 CPU
and 27 GPU problem/backend pairs. The final audit derives coverage from the live
catalog and rejects any compiled profile without matching execution evidence.

`tools/build_extension_checkpoint.py` contains the exact CMake option map. Use
`--initialize --configure --compile` with explicit `--source`, `--build`, and
`--prefix`; add `--cuda-off` for the root build. The initializer clones only exact
local repositories with independent Git directories and checks cleanliness.
It does not fetch from a network. The shared cache is
`/tmp/graphmine-native-dependencies`; RAPIDS is the native distributions under
`graphMine-repo/.venv-analytics/lib/python3.12/site-packages`. Nine dependency
recipes verify/reuse package caches; NetworKit and private-fork solver targets
compile directly and then rebuild incrementally. Legacy mining, cuGraph C++ and
cuDF switches remain outside this extension checkpoint.

Use the database-cypher virtualenv Python with:

```sh
export PYTHONPATH=/tmp/graphmine-ext4-networkx-deps:/tmp/graphmine-ext1-test-deps:python/graphmine
export GRAPHMINE_NATIVE_LIBRARY=/tmp/graphmine-ext6-native-all/libgraphmine_runtime.so
export GRAPHMINE_NATIVE_CPU_BUILD=/tmp/graphmine-ext6-native-all
```

Generate the shared catalog once with `tools/generate_families.py --binary
/tmp/graphmine-ext6-native-all/graphmine-native` before taking evidence snapshots.
Keep that generated catalog unchanged during both build validations.

For CPU completion, set `CUDA_VISIBLE_DEVICES=''` and leave
`GRAPHMINE_EVIDENCE_DEVICE` unset (or `cpu`). Run all
`library/tests/test_native_*extension.py` files except
`test_native_cugraph_extension.py`, `test_native_cuvs_extension.py`, and
`test_native_private_fork_extension.py`, plus these six files:

- `test_native_extended.py`
- `test_native_learning.py`
- `test_native_record_queries.py`
- `test_native_application_contracts.py`
- `test_native_table_projection.py`
- `test_native_original_gpu.py`

Write JUnit to `validation/extension/checkpoint/final/all-cpu.xml`. Repeat against
the root CUDA-off runtime with both native environment paths changed and output
`off-cpu.xml`. The native conftest records source, runtime, worker and dependency
hashes. The original CPU preflight contained 689 checks.

For each GPU UUID below, set `CUDA_VISIBLE_DEVICES` to that UUID,
`GRAPHMINE_EVIDENCE_DEVICE=gpu`, `GRAPHMINE_TEST_PRIVATE_FORK=1`, and restore both
native paths to the all-enabled build. Run:

```text
library/tests/test_native_cugraph_extension.py
library/tests/test_native_cugraph_remaining.py
library/tests/test_native_cuvs_extension.py
library/tests/test_native_private_fork_extension.py
library/tests/test_native_extension_checkpoint.py
```

Write separate `gpu0.xml` and `gpu1.xml` under the final report directory.
The suite contains 255 cases after supplemental baseline coverage; every compiled
GPU profile must be observed. GPU0 is
`GPU-177a4150-e6ff-62d9-810f-166fe6a4575b`; GPU1 is
`GPU-f9f2c156-0de4-a1f3-0c8a-a77ca24d10f7`. Both are RTX6000 Ada, architecture89.
GPU execution requires the approved unsandboxed tool context. Use
`GRAPHMINE_CUVS_RECALL_REPORT` and `GRAPHMINE_FAISS_RECALL_REPORT` for separate final
fixture recall reports when running those suites.

For each build, call `tools.validate_native_runtime.validate(build, 'cpu', 0,
output_directory)` to retain the 42 independent native oracle suites. Use
`final/all-oracles` and `final/off-oracles`. Run CTest on the all-enabled build and
root CUDA-off build, retaining logs. The prepared builds have 53 and59 enabled
CTest checks, respectively, with17 explicitly disabled legacy GPU checks in the
CUDA-off root build.

Install the all-enabled build to `/tmp/graphmine-ext6-native-install` and the
CUDA-off root build to `/tmp/graphmine-ext6-native-off-install`. Call
`tools.validate_networkit_install.validate(prefix, output_directory, dependency)`
for each of `networkit`, `lagraph`, `metis`, `mt-kahypar`, `kahypar`, `kamis`,
`infomap`, `gbolt`, `nauty`, `faiss`, `cugraph-gthinker`, `cuvs`. The preflight
passed40 C/C++ calls across these12 workers. Set GPU0 visibility for the parent
runner; CPU cases hide CUDA themselves. `strace` requires the approved tool
context. CPU isolation checks the selected worker linkage, allowing the shared
runtime to expose GPU profiles too.

The final NetworKit expansion raises the isolated-worker checks to 54 calls.
Also call `tools.validate_cugraph_remaining_install.validate` on the all-enabled
prefix for 22 public-cuGraph calls, including eigenvector, Katz, HITS, and sampled
betweenness. Call `tools.validate_lemon_install.validate` on the CUDA-off prefix
with dependency `lemon` and `boost_graph` for 14 and 10 calls, respectively. These
direct CPU integrations verify CUDA-free linkage in the installed root build.
The complete installed checkpoint therefore covers 100 calls across 15
dependency groups and 12 isolated worker executables.

Build the final application evidence with
`tools/build_native_execution_evidence.py`: first pass the all-enabled build,
`--reports final/all-oracles`, and three `--junit` arguments for `all-cpu.xml`,
`gpu0.xml`, `gpu1.xml`; then pass the root CUDA-off runtime, its oracle directory,
and `off-cpu.xml`. Use full repository-relative report paths in actual commands.
Both records go to the same `catalog/native_execution_evidence.json`.

Run `tools/audit_extension_checkpoint.py --build /tmp/graphmine-ext6-native-all
--output validation/extension/checkpoint/final/all-audit.json
--gpu-uuid GPU-177a4150-e6ff-62d9-810f-166fe6a4575b
--gpu-uuid GPU-f9f2c156-0de4-a1f3-0c8a-a77ca24d10f7`. It verifies source
hashes, binaries, dependencies, all worker identities, and current admission for
every compiled CPU/GPU profile, including each GPU profile on both required
devices. Run the existing `tools/audit_native_runtime.py
--cpu-build /tmp/graphmine-ext6-native-off/runtime --cpu-only` with the native
library environment pointed at the CUDA-off runtime for an independent CUDA-free
linkage/admission audit. Finally refresh `tools/build_site_catalog.py` with the
all-enabled binary and run the shared catalog/family checks.

The final report must retain the initial corrections: FAISS's installed fixture
was accidentally grouped with hypergraph fixtures during a merge; the validator
now separates them. Native result provenance now retains fields emitted by the
loaded library instead of replacing them with stale packaged catalog metadata.
The known cuGraph source pin is emitted only for a matching native distribution.
