# Directed elementary cycles on GPU

Row 9 uses `libcugraph-simple-cycles` with `bounded-paths-cycles`. Explicit
selection is required. The normal CPU route is unchanged.

## Local build

The [source lock](../third_party/cugraph/CYCLES.json) lists the unmodified
single-device files at cuGraph commit `5931900cf6be7063cf855ef230fa14d4216b61de`.
The distribution pinned in [PROVENANCE.json](../third_party/cugraph/PROVENANCE.json)
provides the 26.10.0 binary ABI, graph creation and SCC. That distribution
predates the cycle entrypoint. The newer 26.12 snapshot in the research
collection supplies the cycle algorithm and device functors. Compile the
four upstream Thrust wrappers and instantiate the two single-device
renumber helpers locally because the shared library hides these symbols.
The C++ bridge uses the new public declaration with the SDK types.

Set the following options in an existing native SDK build. Supply the
unpacked RAPIDS root and the original cuCollections archive at the URL in
the lock. Configure checks its SHA-256 and the individual source hashes
without network access. The cuGraph and cuCollections Apache-2.0 notices
install under `share/graphmine/licenses/cugraph-cycles`.

```sh
cmake -S library/runtime -B build-cycles \
  -DGRAPHMINE_RAPIDS_ROOT="$RAPIDS_ROOT" \
  -DGRAPHMINE_NATIVE_CUGRAPH=ON -DGRAPHMINE_NATIVE_CUGRAPH_CPP=ON \
  -DGRAPHMINE_WITH_CUGRAPH_CYCLES=ON -DGRAPHMINE_CUGRAPH_CYCLES_ARCH=89 \
  -DGRAPHMINE_CUCO_ARCHIVE="$CUCO_ARCHIVE"
cmake --build build-cycles --target graphmine-native
```

## Contract

Explicit cuGraph elementary cycles on 2..64 directed vertices, 1..65536 records with at least one non-loop arc and 1..10 hops. Supports all three cycle tasks, strict chronology, parallel edge IDs and result caps. Conservative upper bound of 500000 simple vertex prefixes and at most 200000 edge cycles before anchor and time filters. No source-target paths.

Use `task=all_cycles`, `cycle_through_vertex` with `source`, or
`cycle_through_edge` with `anchor_edge`. A vertex query passes one seed to
the GPU. An edge query filters the restored original edge records. Loops
are removed. The GPU sees one arc per ordered pair. In preserve mode
each returned vertex cycle expands over the original parallel edge IDs.
The common output routine retains the query vertex at the front or rotates
to the first input edge, using the earliest timestamp in chronological
mode. Every event after the first must strictly increase in that mode.
A result cap affects retention only.

At a bound of two, the snapshot stops after extracting cycles from
two-vertex strongly connected components. It misses reciprocal pairs in
larger components. For this request only, the adapter calls the original
routine with bound three and discards longer cycles before expanding any
edge records. Diagnostics expose the actual bound and raw vertex cycle
count. No reference algorithm fills in results.

The allocation guard starts with n possible single-vertex prefixes.
For each subsequent vertex it multiplies the preceding bound by the
smaller of the maximum simple out-degree and remaining unused vertices.
The bound sums all lengths through min(n, upstream_length_bound). A sparse instance may
therefore be rejected even if few cycles exist. The adapter also checks
offsets, simplicity, requested vertex membership, rotations, adjacency and
the expansion budget before publishing sequences.
