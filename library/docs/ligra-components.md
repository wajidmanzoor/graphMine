# Ligra weak components

Build with `GRAPHMINE_WITH_LIGRA_COMPONENTS=ON`. This optional CPU worker
uses the [locked Ligra source](../third_party/ligra/SOURCE_LOCK.json)
and the existing MIT notice. The three methods require explicit selection.

| Backend | Original application | Traversal |
| --- | --- | --- |
| `ligra-bfs-cc` | `BFSCC.C` | Breadth-first search from each unvisited vertex |
| `ligra-label-propagation` | `Components.C` | Minimum label propagation |
| `ligra-shortcut` | `Components-Shortcut.C` | Shortcutting label propagation |

Use `connected-components` with `connectivity_mode="weakly_connected"`.
The adapter accepts 1 to 4096 vertices and up to 65,536 input edges.
It projects to an undirected graph, removes loops, merges parallel
edges and ignores weights. Isolates form single-vertex groups.

```python
from graphmine import Graph, run

g = Graph.from_edges([(0, "0"), (2, "0"), ("a", "b")], directed=True)
answer = run("connected-components", g, backend="ligra-shortcut", device="cpu")
groups = answer["ports"]["groups"]["value"]
```

The original benchmark applications normally free their output arrays.
The worker copies the final labels at the application release site and
immediately frees each array. Framework code keeps its original memory
management. Each run checks internal connectivity and verifies that no
input edge crosses a reported group boundary. The results use the same
typed IDs and ordering as other GraphMine component backends.

Select GAPBS for Afforest or Shiloach–Vishkin. These Ligra applications
are separate methods.
