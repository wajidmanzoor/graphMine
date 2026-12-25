"""Resolve graph roles and pattern selections using owned input snapshots."""

from copy import deepcopy

from .errors import AnalyticsError


GRAPH_ARGUMENTS = {"query_graph", "other_graph", "motifs", "temporal_motif"}
SECONDARY_ROLES = {"query_graph", "motif"}


def primary_inputs(inputs):
    """Inputs usable as the data being analyzed, retaining legacy untyped roles."""
    return {key: row for key, row in inputs.items() if row.get("role") not in SECONDARY_ROLES}


def secondary_inputs(inputs, primary):
    graphs = [key for key, row in inputs.items()
              if row["kind"] == "graph" and key != primary]
    secondary = [key for key in graphs if inputs[key].get("role") in SECONDARY_ROLES]
    # Old clients did not send roles. Preserve their explicit multi-input flows.
    return secondary or [key for key in graphs if inputs[key].get("role") is None]


def graph_binding(parameter, aliases):
    return {"inputs": list(aliases)} if parameter == "motifs" else {"input": aliases[0]}


def resolve_pattern_bindings(plan, inputs):
    """Materialize motif parameters before native validation and plan hashing.

    The native workflow reference format remains unchanged. Pattern selections
    become literal parameters from the same immutable, authorized snapshots
    used by the rest of the workflow.
    """
    plan = deepcopy(plan)
    for step in plan.get("steps", []):
        bindings = step.get("bindings", {})
        for name in ("motifs", "temporal_motif"):
            reference = bindings.get(name)
            if reference is None:
                continue
            if name in step.get("parameters", {}):
                raise AnalyticsError("A parameter cannot have both a literal and a binding")
            if not isinstance(reference, dict):
                raise AnalyticsError(f"Choose a Secondary graph for {name}.")
            if set(reference) == {"input"}:
                aliases = [reference["input"]]
            elif name == "motifs" and set(reference) == {"inputs"}:
                aliases = reference["inputs"]
            else:
                raise AnalyticsError(f"Choose uploaded Secondary graphs for {name}.")
            if (not isinstance(aliases, list) or not aliases
                    or any(not isinstance(key, str) for key in aliases)
                    or len(set(aliases)) != len(aliases)):
                raise AnalyticsError("Choose one or more distinct Secondary graphs.")
            if any(key not in inputs or inputs[key]["kind"] != "graph" for key in aliases):
                raise AnalyticsError("A pattern selection must reference an uploaded graph.")
            graphs = [deepcopy(inputs[key]["data"]) for key in aliases]
            step.setdefault("parameters", {})[name] = graphs if name == "motifs" else {"graph": graphs[0]}
            del bindings[name]
    return plan
