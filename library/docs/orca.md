# Original ORCA graphlet counts

Enable optional `GRAPHMINE_WITH_ORCA` (default OFF) and select backend `orca` for `graphlet-counting`. The original author source archive is SHA256-pinned in `library/third_party/orca/PROVENANCE.json`; all source and GPL-3.0-or-later notice bytes remain unchanged.

The adapter supports `graphlet_sizes` drawn from 2 through 5, `include_orbit_counts`, and at most 512 input vertices. It drops loops, collapses undirected parallel edges and ignores weights according to the existing contract. `list_instances=true` is unsupported. The original standalone count4/count5 program is called through GraphMine's isolated worker protocol, inheriting cancellation and deadlines.

`tools/generate_orca_orbit_mapping.py` builds a static label dictionary by running the original program on each of the 30 connected atlas shapes through size five. On each shape, full-size participation is exactly one in its original orbit; all 73 columns map bijectively to the established atlas orbit IDs. Runtime conversion restores original typed vertex IDs, divides each orbit participation total by that orbit's multiplicity to obtain graphlet counts, and checks agreement among all orbit totals. No graphlet counting algorithm is reimplemented in the adapter.

One small public case checks all counts and orbits against the independent native induced-subgraph enumerator, including mixed ID types, an isolate, loops and parallel normalization. The installed C++ smoke exercises the packaged original worker. The current user direction defers broad regressions and OFF builds. See `docs-internal/extension/orca_checks.json`.
