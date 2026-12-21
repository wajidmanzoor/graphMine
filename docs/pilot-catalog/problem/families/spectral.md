# Spectral & topology

**6 problems · 21 implementations**

Eigenvectors, smoothing signals over the graph, or shape across thresholds. Compute Laplacian eigenpairs, denoise graph signals, or track topological features through a filtration.

[Explore these problems](../explorer.md#family/spectral) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`laplacian-eigenpairs`](../explorer.md#problem/laplacian-eigenpairs) | 8 | [Graph Laplacian Eigenpairs](#graph_laplacian_eigenpairs) |
| [`graph-signal-denoising`](../explorer.md#problem/graph-signal-denoising) | 3 | [Graph Signal Denoising and Trend Filtering](#graph_signal_denoising) |
| [`persistent-homology`](../explorer.md#problem/persistent-homology) | 4 | [Flag-Complex Persistent Homology](#persistent_homology) |
| [`resistance-distance`](../explorer.md#problem/resistance-distance) | 3 | [Resistance distance and Kemeny constant](#resistance_distance) |
| [`spectral-embedding`](../explorer.md#problem/spectral-embedding) | 2 | [Laplacian spectral embedding](#spectral_embedding) |
| [`graph-wavelets`](../explorer.md#problem/graph-wavelets) | 1 | [Spectral graph wavelets](#graph_wavelets) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Graph Laplacian Eigenpairs {#graph_laplacian_eigenpairs}

Compute selected eigenpairs of the combinatorial or symmetric normalized Laplacian of a nonnegative undirected graph.

$$
Lx_i=\lambda_i x_i
$$

L is the combinatorial or symmetric normalized Laplacian specified by the contract.

**Example question:** “Compute the smallest Laplacian eigenvalues and their vectors.”

**Input assumptions.** direction: undirected; weights: optional finite nonnegative weights default one; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Floating-point eigenpairs with explicit residual and orthogonality tolerances.

**Required outputs:** `eigenvalues`, `eigenvectors`, `vertex_order`, `residual_norms`, `converged`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`laplacian-eigenpairs`](../explorer.md#problem/laplacian-eigenpairs) | 8 | `cpp`, `networkx` (optional Python), `scipy` (optional Python), `scipy-lanczos-lobpcg-sparse-eigensolvers` (optional Python), `scipy-lobpcg` (optional Python) | `cupy-cupy-numpy-compatible` (optional Python), `cupy-lanczos-lobpcg-sparse` (optional Python), `cupy-lobpcg` (optional Python) | Numerical |

**`laplacian-eigenpairs`** — Native LAPACK symmetric eigensolver with independently recomputed absolute residual and orthogonality checks. Combinatorial or symmetric-normalized Laplacian, including isolates. Undirected input; reject loops and negative weights, sum parallel weights. Dense solver uses work budgets; no iteration parameter.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run laplacian-eigenpairs INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/laplacian-eigenpairs) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_laplacian_eigenpairs.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [CuPy: A NumPy-Compatible Library for NVIDIA GPU Calculations](https://learningsys.github.io/nips17/schedule.html). LearningSys workshop at NIPS 2017, 2017 · [Author code](https://github.com/cupy/cupy).
- [CuPy: A NumPy-Compatible Library for NVIDIA GPU Calculations](https://learningsys.github.io/nips17/schedule.html). LearningSys workshop at NIPS 2017, 2017 · [Author code](https://github.com/cupy/cupy).
- [CuPy: A NumPy-Compatible Library for NVIDIA GPU Calculations](https://learningsys.github.io/nips17/schedule.html). LearningSys workshop at NIPS 2017, 2017 · [Author code](https://github.com/cupy/cupy).
- [Pinned SciPy laplacian-eigenpairs scipy-lanczos-lobpcg-sparse-eigensolvers](https://github.com/scipy/scipy). SciPy1.18.1, 2026 · [Author code](https://github.com/scipy/scipy).
- [Pinned SciPy laplacian-eigenpairs scipy-lobpcg](https://github.com/scipy/scipy). SciPy1.18.1, 2026 · [Author code](https://github.com/scipy/scipy).
- [Pinned CuPy Laplacian eigenpairs cupy-lanczos-lobpcg-sparse](https://github.com/cupy/cupy). CuPy14.2.0, 2026 · [Author code](https://github.com/cupy/cupy).
- [Pinned CuPy Laplacian eigenpairs cupy-lobpcg](https://github.com/cupy/cupy). CuPy14.2.0, 2026 · [Author code](https://github.com/cupy/cupy).
- [Pinned CuPy Laplacian eigenpairs cupy-cupy-numpy-compatible](https://github.com/cupy/cupy). CuPy14.2.0, 2026 · [Author code](https://github.com/cupy/cupy).
- laplacian_spectrum / laplacian_matrix + eigh — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Graph Signal Denoising and Trend Filtering {#graph_signal_denoising}

Estimate a vertex signal from noisy observations using a declared graph-difference regularizer.

$$
\min_x\frac12\|x-y\|_2^2+\lambda R_G(x)
$$

y is the observed signal; R is the declared graph-difference regularizer.

**Example question:** “Smooth these vertex measurements while respecting the graph.”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: required observed signal; edge attributes: ignored.

**Guarantee.** Numerical optimization with disclosed stopping conditions; different regularizers define different variants.

**Required outputs:** `estimated_signal`, `objective_value`, `converged`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-signal-denoising`](../explorer.md#problem/graph-signal-denoising) | 3 | `cpp`, `cvxpy` (optional Python) | `gunrock-gtf` | Numerical |

**`graph-signal-denoising`** — Minimize half squared signal error plus Laplacian quadratic, weighted total variation, or explicit graph-trend penalty. CPU solvers cover all regularizers. Gunrock supports scalar order-zero penalties on GPU. Tolerance bounds the objective gap with a separate L2 solution-error bound. Undirected input, no loops, nonnegative summed parallel weights.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-signal-denoising INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-signal-denoising) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_signal_denoising.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Trend Filtering on Graphs](https://arxiv.org/abs/1410.7690). AISTATS 2015, 2014 · [Author code](https://cseweb.ucsd.edu/~yuxiangw/codes/gtf_code.zip).
- [Trend Filtering on Graphs](https://arxiv.org/abs/1410.7690). AISTATS 2015, 2014 · [Author code](https://cseweb.ucsd.edu/~yuxiangw/codes/gtf_code.zip).
- [Trend Filtering on Graphs](https://arxiv.org/abs/1410.7690). AISTATS 2015, 2014 · [Author code](https://github.com/gunrock/gunrock).

## Flag-Complex Persistent Homology {#persistent_homology}

Compute persistence intervals over a declared prime field for the flag-complex filtration induced by nonnegative undirected edge filtration values.

$$
K_a\subseteq K_b\ (a\le b),\qquad [b_i,d_i)
$$

The flag-complex filtration yields birth/death intervals over the declared prime field.

**Example question:** “When do connected components and holes appear and disappear?”

**Input assumptions.** direction: undirected; weights: required finite nonnegative filtration values; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mathematical objective; implementations must declare approximation and termination status.

**Required outputs:** `intervals`, `essential_interval_convention`, `coefficient_field`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`persistent-homology`](../explorer.md#problem/persistent-homology) | 4 | `cpp`, `ripser`, `gudhi` (optional Python) | `ripserpp` | Exact |

**`persistent-homology`** — Exact persistence of a flag complex over a declared prime field. Vertices start at zero; include cofaces needed to compute deaths in requested dimensions. Undirected input; reject loops, require nonnegative weights, keep minimum parallel filtration. Optional cutoff marks unpaired intervals right-censored.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run persistent-homology INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/persistent-homology) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/persistent_homology.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GPU-Accelerated Computation of Vietoris-Rips Persistence Barcodes](https://arxiv.org/abs/2003.07989). arXiv, revised 2026, 2020 · [Author code](https://github.com/simonzhang00/ripser-plusplus).
- Original ripser persistent cohomology CLI. Research reference, date not recorded · [Author code](https://github.com/Ripser/ripser).
- Original ripserpp persistent cohomology CLI. Research reference, date not recorded · [Author code](https://github.com/simonzhang00/ripser-plusplus).

## Resistance distance and Kemeny constant {#resistance_distance}

Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance is defined by the Laplacian pseudoinverse. Compute Kemeny from the transition spectrum or explicitly select networkit-kemeny for checked stationary weighting of pairwise commute times. Restore typed endpoint IDs.

$$
Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance uses the Laplacian pseudoinverse; Kemeny uses the weighted random-walk transition spectrum. Restore typed endpoint IDs.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance uses the Laplacian pseudoinverse; Kemeny uses the weighted random-walk transition spectrum. Restore typed endpoint IDs.

**Example question:** “Compute resistance distance and kemeny constant.”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`resistance-distance`](../explorer.md#problem/resistance-distance) | 3 | `networkit`, `networkit-kemeny`, `networkx` (optional Python) | — | Exact |

**`resistance-distance`** — Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance is defined by the Laplacian pseudoinverse. Compute Kemeny from the transition spectrum or explicitly select networkit-kemeny for checked stationary weighting of pairwise commute times. Restore typed endpoint IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run resistance-distance INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/resistance-distance) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/resistance_distance.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Resistance distance, Kemeny constant — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Laplacian spectral embedding {#spectral_embedding}

NetworkX unnormalized-Laplacian spectral layout of an undirected nonnegative-strength graph. Drop loops and sum parallel strengths; retain isolates. Return the smallest nonconstant eigenvectors centered and rescaled by NetworkX to the requested scale. Repeated eigenvalues permit nonunique rotations/signs; dimensions must be smaller than vertex count.

$$
NetworkX unnormalized-Laplacian spectral layout of an undirected nonnegative-strength graph. Drop loops and sum parallel strengths; retain isolates. Return the smallest nonconstant eigenvectors centered and rescaled by NetworkX to the requested scale. Repeated eigenvalues permit nonunique rotations/signs; dimensions must be smaller than vertex count.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. NetworkX unnormalized-Laplacian spectral layout of an undirected nonnegative-strength graph. Drop loops and sum parallel strengths; retain isolates. Return the smallest nonconstant eigenvectors centered and rescaled by NetworkX to the requested scale. Repeated eigenvalues permit nonunique rotations/signs; dimensions must be smaller than vertex count.

**Example question:** “Compute laplacian spectral embedding.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`spectral-embedding`](../explorer.md#problem/spectral-embedding) | 2 | `networkx` (optional Python), `sklearn` (optional Python) | — | Exact |

**`spectral-embedding`** — NetworkX unnormalized-Laplacian spectral layout of an undirected nonnegative-strength graph. Drop loops and sum parallel strengths; retain isolates. Return the smallest nonconstant eigenvectors centered and rescaled by NetworkX to the requested scale. Repeated eigenvalues permit nonunique rotations/signs; dimensions must be smaller than vertex count.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run spectral-embedding INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/spectral-embedding) list required parameters, defaults and output ports.

[Full formal contract](../contracts/spectral_embedding.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Laplacian eigenmaps — NetworkX](https://doi.org/10.1162/089976603321780317). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Pinned scikit-learn spectral-embedding](https://github.com/scikit-learn/scikit-learn). scikit-learn1.9.1, 2026 · [Author code](https://github.com/scikit-learn/scikit-learn).

## Spectral graph wavelets {#graph_wavelets}

Spectral Mexican-hat graph-wavelet analysis of a finite scalar signal on an undirected nonnegative-strength graph. Reject loops, sum parallel strengths, use unit strength when absent and retain isolates. Use a full float64 Laplacian eigenbasis with explicit residual and orthogonality checks; combinatorial or symmetric-normalized Laplacian with zero isolated rows. Return each original typed vertex with low-pass and ordered wavelet coefficients, plus filter scales. At least one positive edge is required. Exact spectral method; no Chebyshev approximation or exact-arithmetic claim.

$$
For L=U diag(lambda) U^T and signal x, output h(L)x and g(t_j L)x. g(z)=z exp(-z); h(lambda)=1.2/e exp(-(lambda/(0.4*lmax/lowpass_factor))^4).
$$

L is the declared combinatorial or symmetric-normalized Laplacian, with zero rows for isolates. t_j are explicit positive scales or the original upstream logarithmic scales. Coefficient vectors start with lowpass and follow the returned filter order. Full spectral float64 computation is checked against the requested basis tolerance.

**Example question:** “How does this vertex signal vary across graph-wavelet scales?”

**Input assumptions.** direction: undirected; weights: nonnegative strength optional unit default; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mathematical spectral method through the full eigenbasis; numerical float64 result, not exact arithmetic. Chebyshev approximation is unsupported.

**Required outputs:** `coefficients`, `filters`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-wavelets`](../explorer.md#problem/graph-wavelets) | 1 | `pygsp` (optional Python) | — | Exact |

**`graph-wavelets`** — Spectral Mexican-hat graph-wavelet analysis of a finite scalar signal on an undirected nonnegative-strength graph. Reject loops, sum parallel strengths, use unit strength when absent and retain isolates. Use a full float64 Laplacian eigenbasis with explicit residual and orthogonality checks; combinatorial or symmetric-normalized Laplacian with zero isolated rows. Return each original typed vertex with low-pass and ordered wavelet coefficients, plus filter scales. At least one positive edge is required. Exact spectral method; no Chebyshev approximation or exact-arithmetic claim.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-wavelets INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend pygsp
```

The [problem details](../explorer.md#problem/graph-wavelets) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_wavelets.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Spectral graph wavelets through the original PyGSP MexicanHat filter bank](https://doi.org/10.1016/j.acha.2010.04.005). Applied and Computational Harmonic Analysis, 2011 · [Author code](https://github.com/epfl-lts2/pygsp).
