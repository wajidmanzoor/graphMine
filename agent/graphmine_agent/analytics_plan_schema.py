"""Strict workflow schemas and decoding of positional model references."""

from __future__ import annotations

from copy import deepcopy


def _object(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def _choices(status):
    """Short replies a person can click when the planner asks a question."""
    return {
        "type": "array",
        "items": {"type": "string", "minLength": 1, "maxLength": 120},
        "maxItems": 4 if status == "needs_information" else 0,
    }


def parameter_schema(spec):
    types = {
        "integer": {"type": "integer"},
        "number": {"type": "number"},
        "boolean": {"type": "boolean"},
        "string": {"type": "string"},
        "array": {"type": "array"},
        "object": {"type": "object"},
        "vertex_id": {"type": ["integer", "string"]},
    }
    value = deepcopy(spec.get("json_schema", types[spec["kind"]]))
    for key in ("minimum", "maximum"):
        if key in spec:
            value[key] = spec[key]
    if spec.get("choices"):
        value["enum"] = spec["choices"]
    if spec.get("nullable"):
        return {"anyOf": [value, {"type": "null"}]}
    return value


def motif_reference(reference, alias_schema):
    return {"oneOf": [*deepcopy(reference["oneOf"]), _object({"inputs": {
        "type": "array", "items": alias_schema, "minItems": 1, "uniqueItems": True}})]}


def _workflow_plan_schema(cards, aliases, device):
    name = {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_-]{0,63}$"}
    ports = sorted({port for card in cards for port in card["output_ports"]})
    selector = {
        "oneOf": [
            _object(
                {
                    "kind": {"const": "top_vertices"},
                    "k": {"type": "integer", "minimum": 1},
                    "descending": {"type": "boolean"},
                },
                ["kind", "k"],
            ),
            _object(
                {"kind": {"const": "top_vertex"}, "descending": {"type": "boolean"}},
                ["kind"],
            ),
            _object(
                {
                    "kind": {"enum": ["group_vertices", "vertex", "pattern_graph"]},
                    "index": {"type": "integer", "minimum": 0},
                }
            ),
            _object({"kind": {"enum": ["flatten_groups", "groups"]}}),
        ]
    }
    reference = {
        "oneOf": [
            _object({"input": {"enum": list(aliases)}}),
            _object(
                {"step": name, "port": {"enum": ports}, "select": selector},
                ["step", "port"],
            ),
        ]
    }
    variants = []
    for card in cards:
        parameters = {
            key: parameter_schema(value) for key, value in card["parameters"].items()
        }
        variants.append(
            _object(
                {
                    "id": name,
                    "problem": {"const": card["id"]},
                    "input": reference,
                    "parameters": _object(parameters, []),
                    "bindings": _object(
                        {key: motif_reference(reference, {"enum": list(aliases)}) if key == "motifs" else reference
                         for key in parameters if key != "entity_type"}, []
                    ),
                },
                ["id", "problem", "input", "parameters", "bindings"],
            )
        )
    plan = _object(
        {
            "version": {"const": 1},
            "device": {"const": device},
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": 16,
                "items": {"oneOf": variants},
            },
        }
    )
    return plan


WORKFLOW_PLAN_VERSION = 1
WORKFLOW_PLAN_NAME = "workflow plan v1"
EXPERT_FORMAT_MESSAGE = ("Expert mode accepts the workflow plan format only (problem, "
                         "parameters, bindings). Copy the plan from Studio with 'Copy plan'.")


def workflow_plan_schema(cards=None, aliases=None, device=None):
    """The one human-facing workflow plan v1 contract.

    Without a catalog, check the public shape before loading inputs or running
    native validation. With a catalog, use production parameter contracts.
    """
    if cards is not None:
        schema = _workflow_plan_schema(cards, aliases, device)
    else:
        # Reuse the exact reference/step structure; generic parameter maps are
        # refined by the catalog/native validator after the format check.
        schema = _workflow_plan_schema(
            [{"id": "placeholder", "parameters": {}, "output_ports": {"port": {}}}],
            ["input"], "auto")
        step = schema["properties"]["steps"]["items"]["oneOf"][0]
        step["properties"]["problem"] = {"type": "string", "minLength": 1}
        ref = step["properties"]["input"]
        ref["oneOf"][0]["properties"]["input"] = {"type": "string", "minLength": 1}
        ref["oneOf"][1]["properties"]["port"] = {"type": "string", "minLength": 1}
        step["properties"]["parameters"] = {"type": "object"}
        step["properties"]["bindings"] = {"type": "object", "additionalProperties": deepcopy(ref),
            "properties": {"motifs": motif_reference(deepcopy(ref), {"type": "string", "minLength": 1})}}
        schema["properties"]["device"] = {"enum": ["auto", "cpu", "gpu"]}
    return {"$id": "urn:graphmine:workflow-plan:v1", "title": WORKFLOW_PLAN_NAME, **schema}


def validate_workflow_plan(plan, aliases=None):
    """Expert boundary: format first, then missing conversation inputs."""
    import jsonschema
    if not jsonschema.Draft202012Validator(workflow_plan_schema()).is_valid(plan):
        raise ValueError(EXPERT_FORMAT_MESSAGE)
    if aliases is not None:
        for step in plan["steps"]:
            for reference in [step["input"], *step["bindings"].values()]:
                if "input" in reference and reference["input"] not in aliases:
                    raise ValueError(f"Load the graph this plan was made for: input '{reference['input']}' is missing.")
                for alias in reference.get("inputs", []):
                    if alias not in aliases:
                        raise ValueError(f"Load the graph this plan was made for: input '{alias}' is missing.")
    return plan


def plan_schema(cards, aliases, device):
    # Keep the model's generation contract byte-for-byte unchanged. The public
    # schema adds its name/version only at the standalone human boundary.
    plan = _workflow_plan_schema(cards, aliases, device)
    return _object(
        {
            "status": {"enum": ["ready", "needs_information", "unsupported"]},
            "message": {"type": "string", "maxLength": 1200},
            "plan": {"anyOf": [plan, {"type": "null"}]},
            "choices": _choices("needs_information"),
        },
        ["status", "message", "plan"],
    )


def generation_plan_schema(schema):
    """One value source per argument and positional references to earlier steps.

    This transport format is converted to the unchanged public workflow format
    before the ordinary native/typed validation path.
    """
    wire = deepcopy(schema)
    steps = wire["properties"]["plan"]["anyOf"][0]["properties"]["steps"]
    templates = steps.pop("items")["oneOf"]
    steps["items"] = False
    steps["prefixItems"] = []

    def indexed_reference(reference, position):
        reference = deepcopy(reference)
        branches = []
        for branch in reference["oneOf"]:
            is_step = "step" in branch["properties"]
            if is_step:
                if position == 0:
                    continue
                del branch["properties"]["step"]
                branch["properties"] = {
                    "step_index": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": position - 1,
                    },
                    **branch["properties"],
                }
                branch["required"] = [
                    "step_index" if key == "step" else key for key in branch["required"]
                ]
            branch["properties"] = {
                "source": {"const": "step" if is_step else "input"},
                **branch["properties"],
            }
            branch["required"] = ["source", *branch["required"]]
            branches.append(branch)
        reference["oneOf"] = branches
        return reference

    def literal_types(value):
        kinds = value.get("type", [])
        kinds = kinds if isinstance(kinds, list) else [kinds]
        for branch in value.get("anyOf", []):
            kinds = [*kinds, *literal_types(branch)]
        return kinds

    # A positional schema makes every reference topological by construction.
    # With a homogeneous items schema, even numeric references could select the
    # current step (or invent a future one) and repeatedly fail native validation.
    for position in range(steps["maxItems"]):
        variants = deepcopy(templates)
        for variant in variants:
            properties = variant["properties"]
            del properties["id"]
            properties["input"] = indexed_reference(properties["input"], position)
            parameters = properties.pop("parameters")["properties"]
            bindings = properties.pop("bindings")["properties"]
            arguments = []
            for name, literal in parameters.items():
                alternatives = [_object({"literal": literal})]
                # Inputs are canonical objects, never scalar values. Scalar
                # bindings need an earlier result. Native validation still
                # checks the exact port type, completeness and graph namespace.
                bindable = (
                    {"integer", "number", "array", "object"}
                    if position
                    else {"array", "object"}
                )
                if bindable.intersection(literal_types(literal)):
                    alternatives.append(
                        _object(
                            {"binding": indexed_reference(bindings[name], position)}
                        )
                    )
                arguments.append(
                    _object({"name": {"const": name}, "value": {"oneOf": alternatives}})
                )
            properties["arguments"] = {"type": "array", "maxItems": len(parameters)}
            if arguments:
                properties["arguments"]["items"] = {"oneOf": arguments}
            variant["required"] = [
                name
                for name in variant["required"]
                if name not in {"id", "parameters", "bindings"}
            ] + ["arguments"]
        steps["prefixItems"].append({"oneOf": variants})
    return wire


# Compatibility import; all conversion lives in workflow_plan.
from .workflow_plan import decoded_plan  # noqa: E402,F401
