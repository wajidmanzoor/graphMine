# ECL CUDA workers

The optional native build flags `GRAPHMINE_WITH_ECL_CC` and `GRAPHMINE_WITH_ECL_MIS` default to off. Set `GRAPHMINE_ECL_ARCHITECTURE` for your GPU (default 89). Both workers are installed under `libexec/graphmine`, use the selected CUDA device and inherit the request deadline. Select each backend explicitly with `device="gpu"`.

| Problem | Backend | Upstream release | Domain |
|---|---|---|---|
| `connected-components` | `ecl-cc` | [ECL-CC 1.1](https://userweb.cs.txstate.edu/~burtscher/research/ECL-CC/) | Weak connectivity, 1 to 1,000,000 vertices and at most 8,000,000 normalized arcs |
| `maximal-independent-set` | `ecl-mis` | [ECL-MIS 1.3](https://userweb.cs.txstate.edu/~mb92/research/ECL-MIS/) | Undirected, 1 to 256 vertices, no user-specified random seed |

The adapter drops loops and duplicate edges, ignores weights and sends sorted symmetric CSR. Directed component input uses weak projection. An edgeless input gets a separate two-vertex edge to avoid a zero-byte allocation. Every original vertex remains isolated. Only original vertices are returned.

The workers include the unchanged release files, rename the unused benchmark command and invoke `computeCC` or `computeMIS` directly. Component labels must form connected groups and cover every edge internally. ECL-MIS uses the original degree-based priorities and asynchronous `findmins` loop. The vertex cap places all active vertices within one thread block. The runtime checks independence and maximality and makes no claim of maximum size.

These institutional releases have no Git revision. The `source_commit` field stores the SHA-256 of the original CUDA file. Both the CUDA file and its ECLgraph header are pinned in the [CC lock](../third_party/ecl-cc/SOURCE_LOCK.json) and [MIS lock](../third_party/ecl-mis/SOURCE_LOCK.json). Each worker installs its original notices under `share/graphmine/licenses`. The [ECL-MIS notice](../third_party/ecl-mis/LICENSE) marks the software patented and expressly excludes any patent license. Keep this distinction in subsequent distribution review.
