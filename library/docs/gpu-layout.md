# GPUGraphLayout on one GPU

Use this local research build only within the terms of the [AGPL version 3](../third_party/gpugraphlayout/LICENSE)
and the [Texas State University Barnes–Hut notice](../third_party/gpugraphlayout/BARNES-HUT-NOTICE.txt).
The latter covers academic, research, experimental or personal use and
directs other users to the office named in the notice. The profile remains
off by default and requires explicit selection.

```sh
cmake -S library/runtime -B build-layout -DGRAPHMINE_WITH_GPUGRAPHLAYOUT=ON \
    -DGRAPHMINE_GPU_LAYOUT_ARCHITECTURE=89
cmake --build build-layout --target graphmine-native
```

The worker uses the exact [source snapshot](../third_party/gpugraphlayout/PROVENANCE.json)
and verifies all 19 [locked inputs](../third_party/gpugraphlayout/SOURCE_LOCK.json).
The build supplies the standard integer header and excludes the unused PNG
writer with a separate, hash-checked [headless patch](../third_party/gpugraphlayout/headless.patch)
applied only to a build copy. No graphical application or image codec is required.

Select `backend="gpugraphlayout"`, `device="gpu"`, `force_model="forceatlas2"`.
Use a simple undirected projection with one to 65536 distinct edges, 2 to
1024 vertices, two dimensions, unweighted attraction and 1 to 1000 steps.
The adapter collapses duplicates, drops loops and preserves isolates. An
original private insertion operation restores omitted isolates. The optional
initial positions are complete `{vertex, value}` rows. The adapter uploads
them through the original position buffer. Without these rows the solver
uses its own initialization with the supplied unsigned 32-bit seed. GPU
atomic reductions can vary in their last bits.

The tree rejects coordinates outside ±1e8 and bodies in identical or
adjacent grid cells of width 16 float epsilons times the maximum absolute
coordinate (floored at 1e-10). These checks precede each subdivision. The
worker also checks the device has enough tree storage for depth 32.

The unchanged solver uses weak gravity 1, repulsive scale 2, Barnes–Hut
theta 1 and softening 0.05. Each mass is one plus normalized degree. For
reported coordinates p, distance d and masses m, the adapter evaluates

```text
E = sum_i m_i ||p_i|| + sum_edges d_ij²/2
    - sum_(i<j) m_i m_j log(d_ij² + 0.05²).
```

The maximum force is the largest per-vertex norm of the direct negative
gradient, using zero gravity force at the origin. This final verification
uses all pairs regardless of the tree approximation in the iteration.
A fixed budget can end before the tolerance is met. Requests requiring
convergence fail when the measured residual exceeds the threshold.
