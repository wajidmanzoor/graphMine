# Degree-corrected block-model communities

Use the `graph-tool` backend of `community-detection` with the explicit method `degree_corrected_sbm`. The flat model uses graph-tool 2.59's original Python inference routine and compiled C++ multilevel sampler. It minimizes description length heuristically. GraphMine reports that objective in nats and standard unweighted modularity at resolution one as a separate diagnostic.

## Private environment

The regular GraphMine process uses the pinned NetworkX adapter for input conversion and modularity. Install the `graph-tool` extra or the existing `reference` extra for that dependency. The isolated worker uses Ubuntu 24.04 x86-64, `/usr/bin/python3.12`, the distribution's NumPy 1.26.4 and SciPy 1.11.4, and the [six locked Ubuntu packages](graphmine/upstream/graph-tool/SOURCE_LOCK.json). Prepare a dedicated directory from the repository root with Python 3.11 or newer and `dpkg-deb`.

```sh
python3 tools/prepare_graph_tool.py --archives "$HOME/.cache/graphmine/graph-tool" \
  --output "$HOME/.local/graphmine/graph-tool-2.59" --fetch
export GRAPHMINE_GRAPH_TOOL_ROOT="$HOME/.local/graphmine/graph-tool-2.59"
```

For an offline build supply the six cached archives and omit `--fetch`. The helper checks package sizes and digests before extraction and validates the unpacked files before moving them into a new directory. It leaves system packages unchanged. Keep that directory private and read-only during use. A missing or mismatched runtime reports unavailable.

## Example

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), ("0", 2), (2, 0), (2, 3)], vertices=[0, "0", 2, 3, 4])
row = run("community-detection", graph, backend="graph-tool", device="cpu",
          parameters={"method": "degree_corrected_sbm", "seed": 7})
print(row["ports"]["groups"]["value"], row["result"]["description_length_nats"])
```

Explicit degree_corrected_sbm method on simple undirected unweighted topology with 3..512 vertices, at most 50000 input edges and at least one nonloop edge. Infer the group count. Report description length in nats and diagnostic modularity at resolution one. No guarantee of a global minimum. Discard loops, collapse parallel edges, ignore supplied weights and retain isolates. Leave `num_communities` unset. Use a seed from 0 through 2147483647. The worker passes seed plus one to graph-tool, NumPy and Python because zero asks graph-tool to use system entropy. It runs one OpenMP thread and checks the description length by constructing another degree-corrected state from the inferred labels. The parent restores original typed IDs in the partition and groups ports.

See the [release and package provenance](graphmine/upstream/graph-tool/PROVENANCE.json) and [copyright notices](graphmine/upstream/graph-tool/COPYRIGHT). The source identifier is the SHA-256 of the Ubuntu upstream source archive. The wheel contains no graph-tool binaries.
