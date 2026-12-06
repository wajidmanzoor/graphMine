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
PROFILE_LIMITS = {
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
