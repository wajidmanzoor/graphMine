# Whole-graph measures

**8 problems · 16 implementations**

What does this graph look like overall? Summarize connectivity, distances, mixing, clustering and degree patterns with explicit normalization and disconnected-graph conventions.

[Explore these problems](../explorer.md#family/measures) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`eccentricity-diameter-radius`](../explorer.md#problem/eccentricity-diameter-radius) | 3 | [Eccentricity, Diameter, Radius, Center and Periphery](#eccentricity_diameter_radius) |
| [`local-clustering-coefficient`](../explorer.md#problem/local-clustering-coefficient) | 5 | [Local Clustering Coefficient and Transitivity](#local_clustering_coefficient) |
| [`average-path-length-efficiency`](../explorer.md#problem/average-path-length-efficiency) | 1 | [Average path length and efficiency](#average_path_length_efficiency) |
| [`degree-assortativity-distribution`](../explorer.md#problem/degree-assortativity-distribution) | 3 | [Degree distribution and assortativity](#degree_assortativity_distribution) |
| [`reciprocity`](../explorer.md#problem/reciprocity) | 1 | [Directed reciprocity](#reciprocity) |
| [`rich-club-coefficient`](../explorer.md#problem/rich-club-coefficient) | 1 | [Rich-club coefficient](#rich_club_coefficient) |
| [`small-world-coefficients`](../explorer.md#problem/small-world-coefficients) | 1 | [Small-world coefficients](#small_world_coefficients) |
| [`bipartite-measures`](../explorer.md#problem/bipartite-measures) | 1 | [Bipartite clustering, redundancy and structure](#bipartite_measures) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Eccentricity, Diameter, Radius, Center and Periphery {#eccentricity_diameter_radius}

Compute the maximum finite hop distance from each vertex, the extrema of these eccentricities, and all vertices attaining them.

$$
e(v)=max_{u: d(v,u)<infinity} d(v,u); D=max_v e(v); R=min_v e(v)
$$

Distances follow the selected direction and count hops. Centers attain R and periphery vertices attain D. Unreachable vertices are omitted; an isolate has eccentricity zero.

**Example question:** “How far can each vertex reach, and which vertices lie at the distance extremes?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact integer hop distances; no double-sweep approximation.

**Required outputs:** `vertices`, `diameter`, `radius`, `centers`, `periphery`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`eccentricity-diameter-radius`](../explorer.md#problem/eccentricity-diameter-radius) | 3 | `networkit`, `networkx` (optional Python), `networkx-double-sweep` (optional Python) | — | Exact |

**`eccentricity-diameter-radius`** — Exact finite hop eccentricities, diameter, radius, centers and periphery. Choose outgoing/incoming traversal or undirected projection; drop loops, collapse duplicates and ignore weights. Unreachable vertices are omitted from each maximum, isolates score zero, and empty extrema are null. Preserve typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run eccentricity-diameter-radius INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/eccentricity-diameter-radius) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/eccentricity_diameter_radius.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- NetworKit eccentricity-diameter-radius — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- [Eccentricity, diameter, radius, center/periphery (iFUB / double sweep) — NetworkX](https://doi.org/10.1016/j.tcs.2012.09.018). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Local Clustering Coefficient and Transitivity {#local_clustering_coefficient}

Measure the fraction of adjacent neighbor pairs around each vertex, their mean over all vertices, and global transitivity.

$$
c(v)=2t(v)/(d_v(d_v-1)); T=sum_v 2t(v)/sum_v d_v(d_v-1)
$$

t(v) counts triangles incident to v in the simple undirected projection. A vertex of degree below two has c(v)=0. The mean includes all vertices.

**Example question:** “How often are a vertex’s neighbors connected, and how clustered is the whole graph?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact combinatorial coefficients represented as float64; no triangle sampling.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`local-clustering-coefficient`](../explorer.md#problem/local-clustering-coefficient) | 5 | `networkit`, `lagraph`, `networkx-local-clustering-coefficient` (optional Python), `networkx-square-clustering-generalized` (optional Python) | `libcugraph` | Exact |

**`local-clustering-coefficient`** — Exact unweighted triangle, square clustering, or generalized-degree counts on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Degree below two scores zero; average over all vertices, including zeros. Return global transitivity, using zero for an empty denominator, with typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run local-clustering-coefficient INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/local-clustering-coefficient) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/local_clustering_coefficient.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- NetworKit local-clustering-coefficient — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- LAGraph LCC — unchanged upstream API. Pinned LAGraph 1.2.2 source, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
- [Local clustering coefficient / transitivity — NetworkX](https://doi.org/10.1038/30918). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Square clustering, generalized degree — NetworkX](https://doi.org/10.1038/30918). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Normalized cuGraph triangle and degree counts](https://github.com/rapidsai/cugraph). cuGraph 26.10.0, 2026 · [Author code](https://github.com/rapidsai/cugraph).

## Average path length and efficiency {#average_path_length_efficiency}

Exact unweighted average shortest path, global or local efficiency, or Wiener index. Drop loops and collapse parallel edges. Average path length requires connected input (strongly connected if directed); efficiencies require undirected input. Unreachable Wiener pairs return null, and empty/singleton average path length is zero.

$$
L=sum_{u!=v} d(u,v)/(n(n-1)); E=sum_{u!=v} 1/d(u,v)/(n(n-1))
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact unweighted average shortest path, global or local efficiency, or Wiener index. Drop loops and collapse parallel edges. Average path length requires connected input (strongly connected if directed); efficiencies require undirected input. Unreachable Wiener pairs return null, and empty/singleton average path length is zero.

**Example question:** “Compute average path length and efficiency.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`average-path-length-efficiency`](../explorer.md#problem/average-path-length-efficiency) | 1 | `networkx` (optional Python) | — | Exact |

**`average-path-length-efficiency`** — Exact unweighted average shortest path, global or local efficiency, or Wiener index. Drop loops and collapse parallel edges. Average path length requires connected input (strongly connected if directed); efficiencies require undirected input. Unreachable Wiener pairs return null, and empty/singleton average path length is zero.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run average-path-length-efficiency INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/average-path-length-efficiency) list required parameters, defaults and output ports.

[Full formal contract](../contracts/average_path_length_efficiency.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Average shortest path, global/local efficiency, Wiener index — NetworkX](https://doi.org/10.1103/PhysRevLett.87.198701). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Degree distribution and assortativity {#degree_assortativity_distribution}

Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.

$$
P(k)=|{v:degree(v)=k}|; s(G)=sum_{uv in E}degree(u)degree(v)
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.

**Example question:** “Compute degree distribution and assortativity.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`degree-assortativity-distribution`](../explorer.md#problem/degree-assortativity-distribution) | 3 | `networkit`, `networkx-degree-distribution-assortativity` (optional Python), `networkx-s-metric` (optional Python) | — | Exact |

**`degree-assortativity-distribution`** — Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run degree-assortativity-distribution INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/degree-assortativity-distribution) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/degree_assortativity_distribution.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Degree distribution, assortativity, mixing matrices — NetworkX](https://doi.org/10.1103/PhysRevLett.89.208701). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [s-metric — NetworkX](https://doi.org/10.1103/PhysRevLett.89.208701). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Directed reciprocity {#reciprocity}

Exact fraction of directed arcs whose reverse exists, globally or per vertex. Requires directed input; drop loops, collapse parallel edges and ignore weights. Empty global denominator and isolated vertex values are null; restore typed IDs.

$$
r=|{(u,v) in E:(v,u) in E}|/|E|
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact fraction of directed arcs whose reverse exists, globally or per vertex. Requires directed input; drop loops, collapse parallel edges and ignore weights. Empty global denominator and isolated vertex values are null; restore typed IDs.

**Example question:** “Compute directed reciprocity.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`reciprocity`](../explorer.md#problem/reciprocity) | 1 | `networkx` (optional Python) | — | Exact |

**`reciprocity`** — Exact fraction of directed arcs whose reverse exists, globally or per vertex. Requires directed input; drop loops, collapse parallel edges and ignore weights. Empty global denominator and isolated vertex values are null; restore typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run reciprocity INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/reciprocity) list required parameters, defaults and output ports.

[Full formal contract](../contracts/reciprocity.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Reciprocity — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Rich-club coefficient {#rich_club_coefficient}

Exact unnormalized rich-club coefficient or seeded degree-preserving randomized normalization on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Normalization is a stochastic reference ratio; swap failure is reported, never replaced.

$$
phi(k)=2 E_{>k}/(N_{>k}(N_{>k}-1))
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact unnormalized rich-club coefficient or seeded degree-preserving randomized normalization on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Normalization is a stochastic reference ratio; swap failure is reported, never replaced.

**Example question:** “Compute rich-club coefficient.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`rich-club-coefficient`](../explorer.md#problem/rich-club-coefficient) | 1 | `networkx` (optional Python) | — | Approximate |

**`rich-club-coefficient`** — Exact unnormalized rich-club coefficient or seeded degree-preserving randomized normalization on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Normalization is a stochastic reference ratio; swap failure is reported, never replaced.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run rich-club-coefficient INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/rich-club-coefficient) list required parameters, defaults and output ports.

[Full formal contract](../contracts/rich_club_coefficient.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Rich-club coefficient — NetworkX](https://doi.org/10.1038/nphys209). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Small-world coefficients {#small_world_coefficients}

Seeded NetworkX sigma or omega small-world coefficients using random/lattice reference rewiring. Requires a connected simple undirected graph with at least four vertices. Drop loops, collapse parallel edges and ignore weights. Statistical approximation; undefined nonfinite results are null.

$$
sigma=(C/C_random)/(L/L_random); omega=L_random/L-C/C_lattice
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Seeded NetworkX sigma or omega small-world coefficients using random/lattice reference rewiring. Requires a connected simple undirected graph with at least four vertices. Drop loops, collapse parallel edges and ignore weights. Statistical approximation; undefined nonfinite results are null.

**Example question:** “Compute small-world coefficients.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`small-world-coefficients`](../explorer.md#problem/small-world-coefficients) | 1 | `networkx` (optional Python) | — | Approximate |

**`small-world-coefficients`** — Seeded NetworkX sigma or omega small-world coefficients using random/lattice reference rewiring. Requires a connected simple undirected graph with at least four vertices. Drop loops, collapse parallel edges and ignore weights. Statistical approximation; undefined nonfinite results are null.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run small-world-coefficients INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/small-world-coefficients) list required parameters, defaults and output ports.

[Full formal contract](../contracts/small_world_coefficients.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Small-world σ and ω — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Bipartite clustering, redundancy and structure {#bipartite_measures}

Latapy or Robins-Alexander clustering, node redundancy, spectral bipartivity or maximal extendability on simple undirected topology. Drop loops and merge parallel edges. Spectral bipartivity accepts nonbipartite graphs and uses a matrix exponential. Other modes require bipartite input. Extendability requires a perfect matching and a strongly connected residual graph. Redundancy is null below degree two.

$$
Latapy dot uses the ratio of neighborhood intersection to union. Spectral bipartivity is tr(cosh(A))/tr(exp(A)). Extendability is the maximum k for which every k-edge matching extends to a perfect matching.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Latapy or Robins-Alexander clustering, node redundancy, spectral bipartivity or maximal extendability on simple undirected topology. Drop loops and merge parallel edges. Spectral bipartivity accepts nonbipartite graphs and uses a matrix exponential. Other modes require bipartite input. Extendability requires a perfect matching and a strongly connected residual graph. Redundancy is null below degree two.

**Example question:** “Compute a bipartite measure or the spectral bipartivity of a general undirected graph.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** Exact combinatorial modes. The spectral ratio uses floating-point matrix exponentials on 1 to 512 vertices.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`bipartite-measures`](../explorer.md#problem/bipartite-measures) | 1 | `networkx` (optional Python) | — | Exact |

**`bipartite-measures`** — Latapy or Robins-Alexander clustering, node redundancy, spectral bipartivity or maximal extendability on simple undirected topology. Drop loops and merge parallel edges. Spectral bipartivity accepts nonbipartite graphs and uses a matrix exponential. Other modes require bipartite input. Extendability requires a perfect matching and a strongly connected residual graph. Redundancy is null below degree two.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run bipartite-measures INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/bipartite-measures) list required parameters, defaults and output ports.

[Full formal contract](../contracts/bipartite_measures.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Bipartite clustering, redundancy, spectral bipartivity and maximal extendability — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
