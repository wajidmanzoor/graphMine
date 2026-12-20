# PyGSP spectral graph wavelets

Install `graphmine[pygsp]`. It pins PyGSP 0.6.1 at `4716b12c470c579e3f477f2d1c1d99752c73252d`, NumPy 2.5.5 and SciPy 1.18.1; the optional dependency is not imported for catalog queries. The archive SHA-256 and all 67 original Python hashes are recorded in `graphmine/upstream/pygsp/PROVENANCE.json`, with its BSD-3-Clause license. The algorithm source is unchanged.

```python
from graphmine import Graph, run
graph = Graph.from_edges([(0, "b"), ("b", "c")], vertices=[0, "b", "c"])
result = run("graph-wavelets", graph, backend="pygsp", parameters={
    "signal": [{"vertex": 0, "value": 1}, {"vertex": "b", "value": 0},
               {"vertex": "c", "value": -1}], "num_scales": 3,
})
rows = result["ports"]["coefficients"]["value"]
```

Each row preserves the typed vertex ID and contains the low-pass coefficient followed by the ordered wavelet coefficients. The `filters` table identifies those columns and scales. A scalar signal row is required for every vertex. Weights and signal values must be finite binary64 values; nonrepresentable integers are rejected. Missing weights mean unit strength; parallel strengths are summed. Undirected graphs with at least one positive-strength edge are supported; isolates remain. Loops, negative strengths, a zero Laplacian and directed input are rejected.

`laplacian` chooses `combinatorial` (default) or `symmetric_normalized`, with zero isolated rows. `num_scales` defaults to 4 and permits 1–32; `scales` is null for upstream logarithmic scales or a positive list of exactly that length. `lowpass_factor` defaults to 20. `normalize_wavelets=True` multiplies each band-pass by the square root of its scale. Only `wavelet="mexican_hat"` and `method="exact"` are supported.

The original full eigendecomposition and MexicanHat exact filter perform the calculation. For eigenvalue λ and scale s, the band-pass response is sλ exp(−sλ), optionally multiplied by √s. The low-pass is (1.2/e) exp(−[λ/(0.4λmax/lowpass_factor)]⁴). PyGSP's auxiliary upper bound produces an unused 0/0 term for isolates; the adapter permits this upstream intermediate and validates the actual eigenbasis and outputs.

The catalog calls this mathematically exact spectral filtering; execution quality is `numerical`, using float64 rather than exact arithmetic. `tolerance` defaults to 1e−9 (range 1e−14…1e−3) and checks relative Frobenius eigenbasis residual plus absolute Frobenius orthogonality error. It is not a certified coefficient-error bound. Results report both measurements and the eigenvalues. The profile supports 2–256 vertices and 100000 input edges; automatic selection is restricted to the measured 64-vertex/2048-edge domain. Candidate budget is checked before dense allocation. Chebyshev filtering remains unsupported.

CSV 376 is fixture-backed for this declared method. Seven small public API checks use an independent NumPy spectral formula and graph invariants. See `docs-internal/extension/pygsp_checks.json`; aggregate regression evidence remains a separate gate.
