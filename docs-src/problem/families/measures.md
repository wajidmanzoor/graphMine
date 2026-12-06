# Whole-graph measures

Find the right topic in this family, understand its contract, and choose a registered backend to run.

What does this graph look like overall? Summarize connectivity, distances, mixing, clustering and degree patterns with explicit normalization and disconnected-graph conventions.

**Start with this question:** What does this graph look like overall?

[Explore these problems](../explorer.md#family/measures) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

The definitions below describe the formal topics. Each problem implements a particular parameter profile; check its inputs before running it. Research references are reading material, not a list of installed implementations.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Topics in this family

- [Eccentricity, Diameter, Radius, Center and Periphery](#eccentricity_diameter_radius)
- [Local Clustering Coefficient and Transitivity](#local_clustering_coefficient)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`eccentricity-diameter-radius`](../explorer.md#problem/eccentricity_diameter_radius) | `networkit` (optional build) | — | Exact |

**`eccentricity-diameter-radius`** — Exact finite hop eccentricities, diameter, radius, centers and periphery. Choose outgoing/incoming traversal or undirected projection; drop loops, collapse duplicates and ignore weights. Unreachable vertices are omitted from each maximum, isolates score zero, and empty extrema are null. Preserve typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run eccentricity-diameter-radius INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/eccentricity_diameter_radius) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/72_eccentricity_diameter_radius/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- NetworKit eccentricity-diameter-radius — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).

## Local Clustering Coefficient and Transitivity {#local_clustering_coefficient}

Measure the fraction of adjacent neighbor pairs around each vertex, their mean over all vertices, and global transitivity.

$$
c(v)=2t(v)/(d_v(d_v-1)); T=sum_v 2t(v)/sum_v d_v(d_v-1)
$$

t(v) counts triangles incident to v in the simple undirected projection. A vertex of degree below two has c(v)=0. The mean includes all vertices.

**Example question:** “How often are a vertex’s neighbors connected, and how clustered is the whole graph?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact combinatorial coefficients represented as float64; no triangle sampling.

**Required outputs:** `vertices`, `average_clustering`, `transitivity`, `complete`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`local-clustering-coefficient`](../explorer.md#problem/local_clustering_coefficient) | `networkit` (optional build), `lagraph` (optional build) | — | Exact |

**`local-clustering-coefficient`** — Exact unweighted clustering coefficients on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Degree below two scores zero; average over all vertices, including zeros. Return global transitivity, using zero for an empty denominator, with typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run local-clustering-coefficient INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/local_clustering_coefficient) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/73_local_clustering_coefficient/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- NetworKit local-clustering-coefficient — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- LAGraph LCC — unchanged upstream API. Pinned LAGraph 1.2.2 source, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
