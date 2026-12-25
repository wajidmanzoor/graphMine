"""Conversion and registration helpers; every solver remains in upstream NetworkX."""
from functools import lru_cache
from functools import wraps
from inspect import unwrap
from pathlib import Path
import hashlib
import json

from ..contracts import AlgorithmOutput, Parameter
from ..exceptions import BackendUnavailable, GraphMineError
from ..ports import OUTPUT_PORTS
from ..registry import register
from ._common import vertex_rows, vertex_set

SOURCE_COMMIT = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
NEW_PROBLEMS = {}
METHOD_DETAILS = {
    ("traveling-salesperson", "networkx"): {
        "scope": "NetworkX simulated_annealing and threshold_accepting use the original greedy start, seed 0, two-node swap, 100 proposals per round and max_iterations=10. Connected undirected input with 2..128 vertices, at most 8192 records and nonnegative lengths. Expand metric closure paths. Christofides and greedy retain their existing limits. NetworkX does not include 2-opt or guided local search.",
        "local_search": {"initial_cycle": "greedy", "seed": 0, "move": "swap_two_nodes",
            "max_vertices": 128, "max_input_edges": 8192, "max_iterations": 10, "N_inner": 100,
            "simulated_annealing": {"temp": 100, "alpha": 0.01},
            "threshold_accepting": {"threshold": 1, "alpha": 0.1}}},
    ("min-cost-flow", "networkx-capacity-scaling"): {
        "solver": "networkx.capacity_scaling", "max_vertices": 512, "max_edges": 8192,
        "scope": "Explicit NetworkX capacity scaling on 1..512 vertices and at most 8192 records. Directed integral costs, nonnegative integer capacities and balanced integral demands. Drop loops and reject parallel arcs. Verify capacities, balances, cost and absence of negative residual cycles. Separate network simplex remains available. No cost-scaling solver in NetworkX."},
    ("closeness-centrality", "networkx-top-k-closeness"): {
        "solver": "networkx.closeness_centrality", "max_vertices": 4096, "max_edges": 32768,
        "scope": "Explicit NetworkX top-k output using all closeness scores. Require 1 <= top_k <= n, at most 4096 vertices and 32768 records. Incoming, outgoing or undirected projection with hop distances or minimum positive parallel lengths. Standard normalization requires connectivity. Wasserman-Faust permits disconnected input. Rank by decreasing score then typed ID, integers before strings. No specialized early pruning."},
    ("eccentricity-diameter-radius", "networkx-double-sweep"): {
        "solver": "networkx.approximation.diameter", "seed": 0, "certified_only": True,
        "scope": "Explicit original NetworkX 2-sweep or directed 2-dSweep with seed 0. Use connected undirected graphs, strongly connected directed graphs or a connected undirected projection. Collapse parallel edges, drop loops and ignore weights. Only accept the sweep diameter if it matches the maximum of all exact finite eccentricities. A loose bound is unsupported. No iFUB or speedup claim."},
    ("graph-generators", "networkx"): {"scope": "Original NetworkX gnm_random_graph for erdos_renyi_gnm with gnm_edges. Directed or undirected simple graph with 2..4096 vertices and 0..8192 edges within capacity. Existing erdos_renyi uses probability. Barabasi-Albert and LFR unchanged. R-MAT remains unavailable."},
    ("community-detection", "networkx-louvain-communities-leiden"): {
        "scope": "Explicit method=leiden on undirected graphs through 4096 vertices and 32768 records. Heuristic only. Drop loops, collapse unweighted duplicates or sum nonnegative weights, omit zero sums. Positive volume, retained strengths in [1e-6,1e6], resolution in [1e-6,1e4], seed in [0,2147483647], theta=0.01. No requested community count or nondefault label iteration cap. Check disjoint connected groups and recompute the score on the normalized input. Default objective_optimization and explicit louvain select Louvain. NetworkX Leiden supports modularity and constant_potts_model, with the CPM score over distinct unordered pairs. Louvain supports modularity.", "leiden_solver": "networkx.community.leiden_communities"},
    ("balanced-partitioning", "networkx-greedy-node-swap"): {
        "solver": "networkx.community.greedy_node_swap_bipartition", "max_vertices": 256,
        "scope": "Original NetworkX greedy_node_swap_bipartition, first and second halves as initial split, 10 iterations maximum. Explicit approximate two-way unweighted edge cut on regular simple undirected projections with positive degree and even order 2..256. Require exactly balanced output."},
    ("subgraph-isomorphism", "networkx-vf2pp"): {
        "solver": "networkx.vf2pp_all_subgraph_isomorphisms or networkx.vf2pp_all_monomorphisms",
        "max_vertices": 64, "max_edges": 256, "scope": "NetworkX VF2++ induced and non-induced subgraph matching. Directed or undirected, loops and parallel edges retained. At most 64 data vertices, 1..8 query vertices and at most 256 edges per graph. Up to 500000 possible injections. Attribute predicates precede the result limit. Full results require independent VF2 mapping-set agreement. No substitution on disagreement."},
    ("k-edge-vertex-connected-components", "networkx-kl-connected-subgraph"): {
        "solver": "networkx.kl_connected_subgraph", "max_vertices": 128,
        "scope": "Simple undirected input up to 512 edges, l=2. Verify all path cutoffs or reject."},
    ("closeness-centrality", "networkx-bipartite-normalized-closeness"): {
        "solver": "networkx.bipartite.closeness_centrality",
        "scope": "Two nonempty declared sides. Full unweighted undirected scores with reachability correction."},
    ("betweenness-centrality", "networkx-bipartite-normalized-betweenness"): {
        "solver": "networkx.bipartite.betweenness_centrality",
        "scope": "Each side needs at least two vertices. Full unweighted undirected scores normalized by side."},
    ("null-model-significance", "networkx-configuration-model-double"): {
        "double_edge_swap": "Undirected samples restart from the observed graph for m successful swaps. No uniform mixing guarantee."},
    ("null-model-significance", "networkx-non-randomness-score"): {
        "solver": "networkx.non_randomness", "max_vertices": 128,
        "scope": "Use statistic_definition.name=non_randomness with integer k. Require connected undirected graphs and verify the largest eigenvalue sum for every result."},
    ("graph-class-recognition", "networkx"): {
        "perfect": "chordless cycle search in the graph and its complement, exponential worst case",
        "k_factor": "explicit k >= 0, first original edge per selected normalized pair"},
    ("bipartite-measures", "networkx"): {
        "spectral_bipartivity": "1..512 vertices, simple undirected topology, floating-point trace ratio",
        "maximal_extendability": "connected bipartite graph with perfect matching and strongly connected residual"},
    ("motif-counting", "networkx-triadic-census-16"): {
        "scope": "Induced directed counts for 13 connected classes by default or all 16 with allow_disconnected_triads=true."},
    ("single-source-shortest-paths", "networkx-astar"): {
        "solver": "networkx.astar_path", "heuristic": "zero", "scope": "one search per destination"},
    ("spanning-tree-forest", "networkx-prim"): {"algorithm": "prim"},
    ("spanning-tree-forest", "networkx-boruvka"): {
        "algorithm": "boruvka", "weights": "distinct after parallel-edge aggregation"},
    ("group-steiner-tree", "networkx-kou"): {"algorithm": "kou", "groups": "singletons only"},
    ("group-steiner-tree", "networkx"): {"algorithm": "mehlhorn", "groups": "singletons only"},
    ("max-flow-min-cut", "networkx-dinic"): {"solver": "networkx.algorithms.flow.dinitz"},
    ("max-flow-min-cut", "networkx-boykov-kolmogorov"): {"solver": "networkx.algorithms.flow.boykov_kolmogorov"},
    ("max-flow-min-cut", "networkx-dinic-edmonds-karp-boykov-kolmogorov"): {
        "solver": "networkx.algorithms.flow.edmonds_karp"},
}
PROFILE_LIMITS = {
    ("closeness-centrality", "networkx-top-k-closeness"): {"normalization": {"choices": ["wasserman_faust", "standard"]}},
    ("k-edge-vertex-connected-components", "networkx-kl-connected-subgraph"): {"mode": {"choices": ["local_kl"]}},
    ("k-edge-vertex-connected-components", "networkx-k-edge-k"): {"mode": {"choices": ["edge", "vertex"]}},
    ("closeness-centrality", "networkx"): {"normalization": {"choices": ["wasserman_faust", "standard"]}},
    ("betweenness-centrality", "networkx-subset-betweenness-chosen"): {"normalization": {"choices": ["standard"]}},
    ("treewidth-tree-decomposition", "networkx"): {
        "mode": {"choices": ["min_fill", "min_degree", "chordal"]}},
    **{("motif-counting", bid): {"result_limit_per_motif": {"choices": [None]}}
       for bid in ("networkx-triadic-census-16", "networkx-4-5-cycle")},
    **{pair: {"vertex_capacities": {"choices": [None]}}
       for pair in METHOD_DETAILS if pair[0] == "max-flow-min-cut"},
    ("negative-edge-sampling", "networkx"): {"distribution": {"choices": ["uniform"]}},
    ("graph-isomorphism-canonical-labeling", "networkx"): {"mode": {"choices": ["tree", "rooted_tree"]}, "label_semantics": {"choices": ["unlabeled"]}},
    ("global-min-cut", "networkx-all-minimum-vertex"): {"mode": {"choices": ["all_vertex"]}},
    ("global-min-cut", "networkx-stoer-wagner-nagamochi"): {"mode": {"choices": ["edge"]}},
    ("degree-assortativity-distribution", "networkx-s-metric"): {"mode": {"choices": ["s_metric"]}},
    ("degree-assortativity-distribution", "networkx-degree-distribution-assortativity"):
        {"mode": {"choices": ["histogram", "assortativity", "mixing_matrix"]}},
}


@lru_cache(maxsize=1)
def verify_source():
    import networkx as nx
    root = Path(nx.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / "upstream/networkx/PROVENANCE.json").read_text())
    for name, expected in lock["source_files"].items():
        source = root / name
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable("Install graphmine[reference] with the pinned NetworkX source; mismatched file: " + name)
    return SOURCE_COMMIT


def shared(problem, backend, function, *, quality="exact", restrictions=None):
    from ..catalog import packaged_catalog
    card = next(c for c in packaged_catalog()["problems"] if c["id"] == problem)
    parameters = {k: Parameter(**{a:b for a,b in v.items() if a in Parameter.__dataclass_fields__})
                  for k,v in card["parameters"].items()}
    parameters.update(restrictions or {})
    OUTPUT_PORTS.setdefault(problem, {name: spec["type"] for name,spec in card["output_ports"].items()})
    return register(id=problem, backend=backend, topic_id=card["topic_id"], family=card["family"],
                    title=card["title"], description=card["description"], parameters=parameters,
                    quality=quality)(_checked(function))


def new(problem, family, title, description, parameters, ports, *, quality="exact", backend="networkx"):
    topic = problem.replace("-", "_")
    OUTPUT_PORTS[problem] = ports
    NEW_PROBLEMS.setdefault(problem, {"family":family, "title":title, "description":description,
        "topic":topic, "parameters":parameters, "ports":ports, "quality":quality})
    def decorate(function):
        function = unwrap(function)
        @wraps(function)
        def restricted(graph,args,work,selected):
            for name, restriction in PROFILE_LIMITS.get((problem,backend),{}).items():
                if args[name] not in restriction["choices"]:
                    from ..exceptions import UnsupportedProblem
                    raise UnsupportedProblem(f"{problem}/{backend} requires explicit {name} in {restriction['choices']}")
            return function(graph,args,work,selected)
        return register(id=problem, backend=backend, topic_id=topic, family=family, title=title,
                        description=description, parameters=parameters, quality=quality)(_checked(restricted))
    return decorate


def _checked(function):
    @wraps(function)
    def run(graph,args,work,backend):
        import networkx as nx
        try:
            result=function(graph,args,work,backend)
        except nx.NetworkXException as exc:
            raise GraphMineError(str(exc)) from exc
        def size(value):
            if isinstance(value,list):return len(value)+sum(size(x) for x in value)
            if isinstance(value,dict):return sum(size(x) for x in value.values())
            return 0
        work.output(sum(size(p["value"]) for p in result.ports.values()))
        return result
    return run


def port(kind, value, **extra):
    return {"type":kind, "value":value, "complete":True, **extra}


def output(values, kinds, *, quality="exact", diagnostics=None):
    return AlgorithmOutput(values, {k:port(kinds[k],v) for k,v in values.items() if k in kinds},
                           quality=quality, diagnostics=diagnostics or {})


def topology(graph, *, direction="require_undirected", weighted=False, aggregation="collapse", positive=False):
    g = graph.to_networkx(direction=direction, parallel_edges=aggregation, self_loops="drop",
                          weighted=weighted, nonnegative=positive)
    if positive and any(d["weight"] <= 0 for _,_,d in g.edges(data=True)):
        raise GraphMineError("This profile requires strictly positive edge weights")
    return g


def directed(graph, args, *, distances=False):
    mode = args.get("direction_mode", "incoming")
    weighted = args.get("weight_mode", "unweighted") == "edge_weight"
    g = topology(graph, direction="undirected" if mode == "undirected_projection" else "preserve",
                 weighted=weighted, aggregation="min" if distances else "sum", positive=distances and weighted)
    if mode == "outgoing" and g.is_directed():
        g = g.reverse(copy=True)
    if not distances:
        if any(d["weight"] < 0 for _,_,d in g.edges(data=True)):
            raise GraphMineError("Centrality strengths must be nonnegative")
        g.remove_edges_from([(u,v) for u,v,d in g.edges(data=True) if d["weight"] == 0])
    return g


def node_scores(graph, values, *, name="score", port_name="scores", quality="exact", diagnostics=None):
    rows = vertex_rows(graph, values, name)
    return AlgorithmOutput({"vertices":rows}, {port_name:port("vertex_scores",rows,score_field=name)},
                           quality=quality, diagnostics=diagnostics or {})


def canonical_graph(original, g):
    return {"graph":{"id":"networkx-derived", "directed":g.is_directed(),
            "allows_self_loops":True,"allows_parallel_edges":g.is_multigraph()},
            "vertices":[{"id":original.vertex_id(v)} for v in sorted(g)],
            "edges":[{"id":i,"source":original.vertex_id(u),"target":original.vertex_id(v),
                      **({"weight":float(d["weight"])} if "weight" in d else {})}
                     for i,(u,v,d) in enumerate(g.edges(data=True))]}
