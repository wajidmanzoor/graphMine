# Dynamic-MIS CPU experiments

Use `backend="dynamic-mis"` and explicit `mode="heuristic"` on
`maximum-independent-set` or `minimum-vertex-cover`. Exact remains the
default. Use a separate Python 3.11 environment with the CPU PyTorch wheels.

```sh
python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu './python/graphmine[dynamic-mis]'
```

```python
from graphmine import run

graph = {
    "graph": {"id": "example", "directed": False, "allows_self_loops": False,
              "allows_parallel_edges": False},
    "vertices": [{"id": i} for i in [0, "0", 2, 3, 4]],
    "edges": [{"id": i, "source": u, "target": v}
              for i, (u, v) in enumerate([(0, "0"), ("0", 2), (2, 3)])],
}
for problem in ("maximum-independent-set", "minimum-vertex-cover"):
    row = run(problem, graph, device="cpu", backend="dynamic-mis", parameters={"mode": "heuristic"})
    print(row["result"]["vertices"], row["diagnostics"]["inference_sizes"])
```

Explicit mode=heuristic, 1..64 undirected vertices and at most 4096 input edges. Ignore weights and collapse parallel edges. MIS drops loops and accepts a nonnegative int32 seed. MVC rejects loops and non-null k, seed fixed to zero. Original CPU Comparator, self-training on the input graph and five inference trials. Only feasibility and the returned size are verified. No optimality or ratio guarantee.
The MIS seed defaults to zero. Leave the KaMIS-specific time limit at its
default. Set the public job budget to limit the worker lifetime.

## What runs

The [manifest](graphmine/upstream/dynamic_mis/PROVENANCE.json) pins eight
original Python files and two notices from the [upstream experiments](https://github.com/LIONS-EPFL/dynamic-MIS/tree/32462fa7fb4bd5c459364a9efb6b749d9c06b53f).
A CPU worker checks their hashes and executes the selected original
definitions. It leaves dataset, plotting and ILP imports out of the worker.
Each call trains on its own graph. It uses no external weights and writes
no checkpoints. The save callback records a digest of the learned state.

The upstream comparator uses width 32, three graph layers and four dense
layers. The original buffer holds up to 15 training pairs from a single
root graph in this profile. Five model rollouts per label, two epochs,
batch size one, cross entropy and Adam at 0.001 keep the work bounded.
Already terminal inputs require no training. The five final trials use the
original solver with the same random stream. The first best witness wins.

During independent-set inference a NumPy observer tracks row labels through
the solver's deletions. For cover inference the final adjacency matrix
contains a matching. Choose the original endpoint of each new leaf edge
and the lower-index endpoint of each remaining original edge. The worker
compares the count with the solver value. The adapter verifies all five
witnesses before restoring typed IDs. The public fixture includes a
four-vertex independent set on a graph with optimum five.

The CPU extra pins torch 2.8.0+cpu, NetworkX 3.6.1, NumPy 1.26.4 and
SciPy 1.16.3. Review the [Apache-2.0 license](graphmine/upstream/dynamic_mis/LICENSE)
and the [upstream usage notes](graphmine/upstream/dynamic_mis/README.md).
