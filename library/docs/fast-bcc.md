# Fast-BCC-Filter on CUDA

`fast-bcc-on-gpus` is an explicit local research profile for
`biconnected-components`. The [collection record](../../problems/56_biconnected_components/papers/2026_fast_bcc_filter/artifact_status.json)
identifies the pinned snapshot. The archive, tree and raw file each returned
HTTP 404 during revalidation on December 20, 2026. All three recorded CUDA
entrypoint hashes and all 16 local files match their recorded sources.
The original archive digest is historical. See [provenance](../third_party/fast-bcc-on-gpus/PROVENANCE.json)
and the [file lock](../third_party/fast-bcc-on-gpus/SOURCE_LOCK.json).

No upstream license file was found. Keep this optional worker and its
installed binary private. No redistribution permission is assumed.
The build uses the existing local collection and installs the source record,
hashes and a notice alongside the worker.

```sh
cmake -S library/runtime -B /tmp/gm-fast-bcc -DGRAPHMINE_WITH_FAST_BCC=ON \
  -DGRAPHMINE_FAST_BCC_ARCHITECTURE=89
cmake --build /tmp/gm-fast-bcc --target graphmine-native
cmake --install /tmp/gm-fast-bcc --prefix /tmp/gm-fast-bcc-install
```

The worker calls the unchanged `gpu/with_filter` implementation in the
original order, `construct_st`, `assign_tags` and `CC`. GraphMine reads both
the GPU label and component-head arrays. The command-line count alone
cannot identify blocks or preserve original edge IDs.

The profile accepts undirected input with at most 65,536 vertices and
1..524,288 distinct non-loop endpoint pairs. It collapses parallel edges
and preserves the full side list of original IDs. A private root, a triangle
and a single bridge to each connected component give the Euler tour one
root with a single child. The triangle guarantees at least as many edges as
vertices, as required by the upstream vertex query launch. When the
augmented vertex count equals 1 modulo 1,024, the adapter adds one private
leaf. This ensures that the original `create_dup_edges` launch covers
the highest vertex index while skipping index zero. These extra bridges
and the separate triangle cannot join original blocks.

Only original edges are decoded. A block contains its labelled vertices and
its component head. A shared head may belong to another block as well.
The host verifies every original edge block against the native iterative
Tarjan traversal and rejects a disagreement. It derives bridges and cut
vertices from the GPU blocks and restores isolates and typed IDs.
