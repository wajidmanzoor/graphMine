# gpuSteiner KMB

Select `gpusteiner` explicitly for `group-steiner-tree` with
`solution_quality="approximate"`. The worker is disabled by default.
The [source lock](../third_party/gpusteiner/SOURCE_LOCK.json) and
[provenance](../third_party/gpusteiner/PROVENANCE.json) identify the checked
upstream archive and file hashes. The original driver is MIT and the
three bundled CUDA MST files have an [educational-use notice](../third_party/gpusteiner/IIIT-H-NOTICES.txt)
that requires retaining the notices and prohibits sale. Keep this build local
for educational use.

```sh
cmake -S library/runtime -B /tmp/gm-gpusteiner -DGRAPHMINE_WITH_GPUSTEINER=ON \
  -DGRAPHMINE_GPUSTEINER_ARCHITECTURE=89
cmake --build /tmp/gm-gpusteiner --target graphmine-native
cmake --install /tmp/gm-gpusteiner --prefix /tmp/gm-gpusteiner-install
```

The adapter supplies the original command-line entrypoint with two concurrent
shortest-path searches, verbose tree output and its native CSR format. Only
the name of the included program's main function changes in the wrapper.
The solver and its CUDA kernels remain unchanged.

- Use undirected graphs with up to 8,192 vertices and 65,536 normalized
  edges. Each group must contain one vertex. Include any required vertices
  in the total of 2..64 distinct mutually reachable terminals.
- Loops are removed and the cheapest parallel edge is retained together
  with its original ID. Normalized weights must be positive integers below
  100,000,000. In the terminal component the sum S must also be below
  100,000,000 and S times the number of terminals minus one, `S * (t - 1)`,
  must fit in a signed 32-bit integer. This protects the CUDA MST sentinel
  and its integer total. Unrelated components and isolates are omitted from
  the worker CSR so every row is nonempty.
- The host restores the original IDs from the worker's one-based edge list.
  It checks each edge, acyclicity, connectivity, all demands and the reported
  weight. A separate shortest-path calculation gives the terminal metric MST
  cost. The worker's tree may cost at most that much.
- For t terminals this comparison certifies a factor of at most
  `2 - 2/t`. Doubling an optimal tree gives a tour of twice the optimum.
  Shortcutting this tour to the terminals cannot increase its length.
  Removing the most expensive of its t links bounds the metric MST cost.
  The result reports the tree actually returned by gpuSteiner with
  `optimal=false`, including when its cost happens to equal the optimum.
