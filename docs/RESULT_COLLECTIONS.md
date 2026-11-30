# Canonical result collections

Group collections use `ports.groups.value` for chaining, paging, searches, views
and exports. Native maximal-clique, maximum-clique and k-clique outputs and the
Python reference implementation's shared `groups()` path now store the collection
once. Algorithm summaries, including `count`, `count_is_exhaustive`, maximum size
and completeness, retain their existing meaning.

## Wire format

The result envelope keeps `schema_version: "2.0.0"` and declares the independently
versioned collection layout `group-port-reference-v1`:

```json
{
  "schema_version": "2.0.0",
  "collection_layout": "group-port-reference-v1",
  "result": {
    "groups": {"$port": "groups"},
    "count": 162,
    "count_is_exhaustive": true
  },
  "ports": {
    "groups": {"type": "vertex_groups", "complete": true, "value": []}
  }
}
```

The empty array above abbreviates the collection. `$port` is an explicit
reference to the named port's `value` in the same native result, **not** a JSON
Pointer, external URL, or recursively evaluated expression. V1 permits only
`result.groups → ports.groups.value`, where the target must be a `vertex_groups`
array. Unknown versions, missing targets and malformed references are rejected.
Clients reading `result.groups` as an array must switch to the canonical port.
Port contracts and downstream selectors do not change.

The Python dispatch boundary also compacts legacy native group outputs before
new workflow artifacts are hashed and saved. It does this only when the two
collections match recursively, including ordering, every attribute and identifier
type. It preserves different collections (including different metadata or order).
Other field names, such as triangles, scores, graph outputs and bicliques, are
outside this change. Other native C ABI group producers retain their existing
format until they pass through Python dispatch; the C++ change covers the three
clique problems sharing `group_output`.

## Old artifacts and hashes

The agent gives matching legacy duplicates the same compact read representation.
It never rewrites immutable JSON artifacts or expands the reference in an API
response. The versioned SQLite row index rebuilds automatically; summaries retain
the small reference and bounded port previews. Full JSON and partial JSON exports
compact legacy duplicates; CSV continues reading ports. Report ZIPs contain the
compact result, full source input and tables. Warm JSON exports keep the streaming
byte-copy path when the source already needs no collection projection.

* Existing `result_sha256`, cache keys and approval hashes continue to describe
  the originally saved values. Workflow resume checks the original cached result
  hash **before** compacting it and hashes the canonical result in the new run.
* Legacy read representations add `result_representation_sha256`: SHA-256 of
  the **full compact native result**, encoded as sorted-key JSON with ASCII
  escapes, no spaces and no nonfinite numbers (the workflow fingerprint format).
  This is also retained on bounded summaries; it does not hash that preview.
* New canonical artifacts use `result_sha256` directly. Export manifests hash
  the actual emitted file bytes; those are separate from stored workflow hashes.

The dependency-free layout validators live in both Python packages, allowing the
agent to read artifacts without importing the execution library. Compatibility
tests exercise both validators with the same valid and invalid inputs.

See [saved calculation views](VISUALIZATION_VIEWS.md) for the separate display
projection of undirected clique connections.
