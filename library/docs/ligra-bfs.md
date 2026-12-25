# Ligra direction-optimizing BFS

Use `backend="ligra", device="cpu"` on `breadth-first-search`. The native build uses the existing `GRAPHMINE_WITH_LIGRA` flag, with its default unchanged. The new worker is `libexec/graphmine/graphmine-worker-ligra-bfs`. Automatic selection and the separate triangle worker are unchanged.

Ligra’s [original application](../third_party/ligra/upstream/apps/BFS.C) calls `edgeMap` on each frontier, letting the framework choose sparse push or dense pull. The sequential build uses the existing compatibility pre-include and checks every file in the [source lock](../third_party/ligra/SOURCE_LOCK.json). The adapter supplies outgoing and incoming adjacency, dropping loops and duplicate arcs. The uncalled benchmark main is renamed so the worker can own input and output.

The application discards its result at the last statement, `free(Parents)`. The [worker](../runtime/thirdparty/ligra_bfs_worker.cpp) includes the framework first, then wraps the single release in BFS.C to copy the parent array immediately before freeing it. The observer is removed at the end of that include. No frontier logic, update function, allocator inside the framework or upstream file changes.

For each source the adapter converts parent chains into distances. A chain must terminate at that source, each predecessor must be an actual edge and each arc from a reachable vertex must satisfy the shortest-distance inequality. The adapter then applies the requested depth limit. Nearest-source ties follow input order. Unreachable distances and missing predecessors are null.

A request can include 1 to 64 sources over up to one million vertices and eight million normalized arcs. The limits on total work are two million source-vertex pairs and sixteen million source-arc pairs. Each source runs a full search. An isolated worker inherits the request deadline.

The pinned connected-components and MIS applications use label propagation and ordered greedy selection. They do not supply the Shiloach–Vishkin, Afforest or randomized Luby algorithms named in rows 67 and 300.
