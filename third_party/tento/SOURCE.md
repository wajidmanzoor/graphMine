# Tentō source provenance

- Origin: [Zachary Zhao's Tentō repository](https://github.com/zacharyzhijun/francis).
- Upstream commit: `62e124217e2c0f82e327136b5888263e95671fae`.
- Export date: **2026-11-30 UTC**.
- Input: owner-provided `francis-main.zip`, SHA-256
  `7b62f1e824e3a448d583bc6f1842a771e1d602b4d367a09aace9df26e09042f6`.
  Its archive comment identifies the commit above. Every retained file's Git
  blob hash and executable mode was compared with that pinned tree.
- Permission: GraphMine's owner confirmed that Zachary Zhao authorized copying
  this code into GraphMine's **public** repository before the export.
- Scope: only `ladybug/`; engine, extensions, Python API, bundled dependencies,
  build scripts, documentation and retained test code are ordinary Git files.
  No submodule checkout or private repository access is needed to build them.
- License: upstream [MIT](ladybug/LICENSE), credited to the LadybugDB project,
  Kùzu Inc. and Ladybug Memory Inc. All shipped license/notice files remain
  in place. Tentō's semantic extensions are credited to Zachary Zhao.

## Exclusions

Paths are relative to the upstream repository. No retained file was edited in
the unmodified export commit, `57487950`.

| Excluded path | Files | Reason |
| --- | ---: | --- |
| `paper/` | 27 | Manuscript/research assets, not build inputs. |
| `ipdb/` | 14,212 | Separate system, benchmarks and datasets (about 330 MiB); not needed by GraphMine's engine or fixture tests. |
| `explorer/` | 135 | Separate frontend, not part of GraphMine. |
| `ladybug/.gitmodules` | 1 | Obsolete upstream submodule metadata; all required source is already in the archive. |
| `ladybug/test/answers/` | 23 | Upstream C++ test answer datasets, including large synthetic CSV/NumPy results. |
| `ladybug/test/statements/` | 8 | Generated upstream test statements, including very large unions. |
| `ladybug/test/test_files/` | 522 | Upstream C++ test query/data fixtures; GraphMine uses its own controlled fixtures. |

The obsolete upstream submodule metadata also names `ladybug/benchmark/`,
`ladybug/dataset/`, `ladybug/tools/java_api/`, `ladybug/tools/rust_api/` and
`ladybug/tools/wasm/`. Those paths have no files in the supplied archive and
are not fetched or needed for the Python build. The retained
`ladybug/scripts/paper/` contains small workload programs, not benchmark data;
GraphMine's workload inventory uses them. Full upstream C++ test runs need the
excluded fixtures restored separately. GraphMine's semantic tests do not.

The unmodified export contains **3,609 files / 47,745,650 bytes (45.53 MiB)**.
The adaptations add one header and about 8 KiB. This provenance file is separate
from the engine content hash.

## GraphMine adaptations and identity

Commit `6f5be097` applies the former `0001-supervised-live-contracts.patch` and
`0002-batch-priority.patch` verbatim. Their effects cover supervised admission,
strict JSON/thinking controls, the shared query budget, durable answer reuse,
and optional batch priority. The patch files were then removed; their original
text and the unmodified export remain reviewable in Git history.

The build integration also changes four Python API CMake output paths from
`PROJECT_SOURCE_DIR/build/ladybug` to `PROJECT_BINARY_DIR/ladybug`. This lets
CMake/Ninja compile the vendored tree directly without writing into it. It does
not change engine execution or model contracts.

The `.gm4` adaptation retries only null or malformed model inputs once in strict
mode, within the same request budget and admission controls. Successful inputs
are never included in that retry. `llm_usage()` reports retry HTTP requests and
retried input rows separately.

The authoritative content identity is `source_tree` in
[`semantic_engine.lock.json`](../../agent/graphmine_agent/semantic_engine.lock.json).
Run `python3 deploy/tento/source_tree.py --check` from the repository root.
The `sha256-path-mode-content-v1` format hashes sorted, newline-delimited compact
JSON records `[relative POSIX path, Git executable mode, file SHA-256]` over all
files in `ladybug/`. Sorting uses UTF-8 path bytes; records use UTF-8 with no
ASCII escaping. Modes are `100755` for owner-executable files, otherwise
`100644`. Empty directories and Python bytecode caches are excluded; symlinks
and special files are rejected. File timestamps and ownership are immaterial.
The builder checks this identity before and after compilation; the wheel and
runtime loader use the same identity. Patch hashes and Git HEAD checks are gone.

## Merge a future upstream commit

1. Obtain permission covering any new upstream material. Export `ladybug/` at
   the chosen commit into a scratch directory using `git archive` or a verified
   source archive. Apply the exclusions above; review new dependencies, licenses
   and size before adding them. Do not import a working tree with build outputs.
2. Save the current adaptations before replacing source:
   `git diff 57487950 <current-vendor-revision> -- third_party/tento/ladybug > /tmp/tento-adaptations.patch`.
   This includes the two original patches, the CMake output-path change, and the strict retry changes.
3. Replace the vendored files with the trimmed unmodified export and commit it.
   Apply the saved diff with `git apply --3way /tmp/tento-adaptations.patch`,
   review upstream overlaps and resolve conflicts, then commit adaptations
   separately. Keep both commits; do not rewrite history.
4. Update this record and the lock's upstream commit. Run
   `python3 deploy/tento/source_tree.py`, record its identity in the lock, and
   update the pinned semantic extra and wheel version together, retaining the
   `0.1.0+<12-character-upstream-commit>.gm<N>` scheme. Use a fresh build directory.
5. Build from a clean clone with no submodule access, run the smoke and all
   semantic fixture tests, and review the resulting source/native manifests.
   See the [build guide](../../deploy/tento/README.md).
