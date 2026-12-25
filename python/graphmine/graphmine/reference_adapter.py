"""Parameter and port translations for the unchanged legacy reference functions."""
from copy import deepcopy

from .contracts import Parameter
from .exceptions import GraphMineError, UnsupportedProblem
from .registry import reference_algorithm


def arguments(card, supplied):
    if not isinstance(supplied, dict):
        raise GraphMineError("parameters must be an object")
    unknown = set(supplied) - set(card["parameters"])
    if unknown:
        raise GraphMineError(f"Unsupported parameters for {card['id']}: {sorted(unknown)}")
    result = {}
    for name, spec in card["parameters"].items():
        parameter = Parameter(**{k: v for k, v in spec.items() if k in Parameter.__dataclass_fields__})
        if parameter.required and name not in supplied:
            raise GraphMineError(f"Required parameter missing: {name}")
        result[name] = parameter.validate(name, supplied.get(name, parameter.default))
    return result


def run(card, backend, graph, parameters, device, budget):
    from .reference import run as reference_run

    problem = card["id"]
    canonical = arguments(card, parameters)
    if problem == "betweenness-centrality" and canonical.get("sampling_method") == "kadabra":
        raise UnsupportedProblem("Adaptive pair sampling requires networkit-kadabra")
    definition = reference_algorithm(problem, backend)
    translated = deepcopy(canonical)
    if problem == "triangle-counting":
        translated = {"result_limit": canonical["result_limit"],
                      "list_instances": canonical["mode"] == "enumerate",
                      "include_per_vertex_counts": False, "include_per_edge_counts": False}
    for name in set(translated) - set(definition.parameters):
        default = card["parameters"][name].get("default")
        if translated[name] != default:
            raise UnsupportedProblem(f"{problem}/{backend} does not support {name}={translated[name]!r}")
        del translated[name]
    # The legacy functions use an integer seed. A null shared seed imposes no
    # reproducibility requirement; choosing zero is a valid deterministic draw.
    if problem in {"vertex-coloring", "maximal-independent-set"} and translated.get("random_seed") is None:
        translated["random_seed"] = 0
    result = reference_run(problem, graph, parameters=translated, backend=backend,
                           device=device, budget=budget)
    result["parameters"] = canonical
    if problem == "triangle-counting":
        result["ports"].setdefault("groups", {"type": "vertex_groups", "value": [], "complete": False})
        result["result"].pop("triangles", None)
        result["result"]["groups"] = {"$port": "groups"}
    if problem == "vertex-coloring":
        port = result["ports"].pop("scores")
        result["ports"]["colors"] = {**port, "type": "table"}
    if problem == "transitive-closure":
        data = result["result"]
        if "pairs" not in result["ports"]:
            result["ports"]["pairs"] = {"type": "table", "value": data["pairs"], "complete": True}
        if "count" in data:
            result["ports"]["count"] = {"type": "scalar", "value": data["count"], "complete": True}
        else:
            count = sum(row["reachable"] for row in data["pairs"])
            data["count"] = count
            result["ports"]["count"] = {"type": "scalar", "value": count, "complete": True}
    return result
