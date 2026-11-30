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


def plan_schema(cards, aliases, device):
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
                        {key: reference for key in parameters if key != "entity_type"}, []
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


def decoded_plan(proposal):
    result = deepcopy(proposal)
    if result.get("plan") is None:
        return result

    def reference(value):
        value.pop("source", None)
        if "step_index" in value:
            value["step"] = f"step_{value.pop('step_index') + 1}"
        return value

    for index, step in enumerate(result["plan"]["steps"]):
        step["id"] = f"step_{index + 1}"
        step["input"] = reference(step["input"])
        step["parameters"], step["bindings"] = {}, {}
        seen = set()
        for argument in step.pop("arguments"):
            name, value = argument["name"], argument["value"]
            if name in seen:
                raise ValueError("A workflow argument was supplied more than once")
            seen.add(name)
            target = "parameters" if "literal" in value else "bindings"
            step[target][name] = value[
                "literal" if target == "parameters" else "binding"
            ]
            if target == "bindings":
                step[target][name] = reference(step[target][name])
    return result
