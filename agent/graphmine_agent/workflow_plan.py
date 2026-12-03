"""Lossless boundary between recorded model plans and workflow plan v1.

Both public functions consume/return the plan itself; status, message and choices
belong to the response, not the plan. Context contains the recorded target schema,
parameter_choices (including their values), and original_model_plan when known.
The latter preserves argument ordering and equivalent opaque choices on edits.
No graph, model, network, or execution is involved.
"""
from copy import deepcopy
import json


class PlanConversionError(ValueError):
    pass


def public_workflow_plan(plan):
    """Project native validation metadata onto workflow plan v1.

    Native validation adds device/backend/budget fields to execution steps.
    Keep that execution record intact; those fields are not a human plan or a
    model target. All editors and approval evidence use this single projection.
    """
    if plan is None:
        return None
    return {"version": plan["version"], "device": plan["device"], "steps": [
        {"id": step["id"], "problem": step.get("problem", step.get("operation")),
         "input": deepcopy(step["input"]), "parameters": deepcopy(step.get("parameters", {})),
         "bindings": deepcopy(step.get("bindings", {}))} for step in plan["steps"]]}


def with_public_workflow_plan(record):
    """Add a read-only editor view when loading old or current workflow records."""
    validation = record.get("validation") or {}
    plan = validation.get("plan") or {}
    if all(key in plan for key in ("version", "device", "steps")):
        return {**record, "validation": {**validation, "workflow_plan": public_workflow_plan(plan)}}
    return record


def recorded_context(model_plan, decoded_output, context=None):
    """Recover selected opaque values from old captures' decoded result.

    Unselected values were never recorded in older captures and cannot be
    invented. New captures carry the complete choice table explicitly.
    """
    result = dict(context or {})
    result["parameter_choices"] = deepcopy(result.get("parameter_choices", []))
    result["original_model_plan"] = deepcopy(model_plan)
    choices = result.setdefault("parameter_choices", [])
    known = {row["id"] for row in choices if "value" in row}
    steps = ((decoded_output or {}).get("plan") or {}).get("steps", [])
    for index, step in enumerate((model_plan or {}).get("steps", [])):
        if index >= len(steps):
            break
        for argument in step.get("arguments", []):
            key = argument["value"].get("choice")
            parameters = steps[index].get("parameters", {})
            if key and key not in known and argument["name"] in parameters:
                choices.append({"id": key, "problem": step.get("problem", step.get("operation")),
                                "parameter": argument["name"], "value": deepcopy(parameters[argument["name"]])})
                known.add(key)
    return result


def resolve_literals(proposal, choices):
    """Compatibility API for historical callers; implemented only here."""
    result = deepcopy(proposal)
    by_id = {row["id"]: row for row in choices}
    for step in (result.get("plan") or {}).get("steps", []):
        for argument in step["arguments"]:
            value = argument["value"]
            if "choice" not in value:
                continue
            selected = by_id.get(value["choice"])
            if not selected or "value" not in selected:
                raise PlanConversionError(f"Value for parameter choice '{value['choice']}' was not recorded; this plan cannot be converted.")
            if selected["problem"] != step.get("problem", step.get("operation")) or selected["parameter"] != argument["name"]:
                raise PlanConversionError("A parameter choice belongs to another problem or argument")
            argument["value"] = {"literal": deepcopy(selected["value"])}
    return result


def decoded_plan(proposal):
    """Compatibility response API; the single positional decoder."""
    result = deepcopy(proposal)
    plan = result.get("plan")
    if plan is None:
        return result

    def reference(value):
        value.pop("source", None)
        if "step_index" in value:
            value["step"] = f"step_{value.pop('step_index') + 1}"
        return value

    for index, step in enumerate(plan["steps"]):
        step["id"] = f"step_{index + 1}"
        if "operation" in step:
            step["problem"] = step.pop("operation")
        step["input"] = reference(step["input"])
        step["parameters"], step["bindings"] = {}, {}
        for argument in step.pop("arguments"):
            name, value = argument["name"], argument["value"]
            if name in step["parameters"] or name in step["bindings"]:
                raise PlanConversionError("A workflow argument was supplied more than once")
            if "literal" in value:
                step["parameters"][name] = value["literal"]
            elif "binding" in value:
                step["bindings"][name] = reference(value["binding"])
            else:
                raise PlanConversionError(f"Parameter '{name}' has no recorded literal or binding")
    return result


def to_workflow_plan(model_plan, context):
    if model_plan is None:
        return None
    return decoded_plan(resolve_literals({"plan": model_plan}, context.get("parameter_choices", [])))["plan"]


def workflow_output_schema(schema):
    """Read a historical normalized contract using the public problem spelling.

    The stored generation contract is untouched. Only workflow step properties
    are renamed; a parameter actually named operation retains its identity.
    """
    result = deepcopy(schema)
    for plan in (result or {}).get("properties", {}).get("plan", {}).get("anyOf", []):
        for step in plan.get("properties", {}).get("steps", {}).get("items", {}).get("oneOf", []):
            props = step.get("properties", {})
            if "operation" in props:
                props["problem"] = props.pop("operation")
                step["required"] = ["problem" if key == "operation" else key for key in step.get("required", [])]
    return result


def _plan_contract(context):
    schema = context.get("target_schema")
    if schema is None and "cards" in context:
        from .analytics_plan_schema import generation_plan_schema, plan_schema
        schema = generation_plan_schema(plan_schema(context["cards"], context["aliases"], context["device"]))
        if "parameter_choices" in context:
            from .analytics_parameter_choices import constrain_literals
            schema = constrain_literals(schema, context["parameter_choices"])
    if schema is None:
        raise PlanConversionError("The model's generation schema was not recorded; this plan cannot be saved.")
    return schema["properties"]["plan"]["anyOf"][0]


def to_model_plan(workflow_plan, context):
    """Encode exactly what this row's original generation contract can express.

    Positional model plans cannot preserve arbitrary human step names. Reject
    those rather than silently changing the plan. Existing model step order and
    literal choice identities come from the row's recorded context.
    """
    if workflow_plan is None:
        return None
    import jsonschema
    from .analytics_plan_schema import validate_workflow_plan
    validate_workflow_plan(workflow_plan)
    contract = _plan_contract(context)
    original = context.get("original_model_plan") or {}
    original_steps = original.get("steps", [])
    positions = {step["id"]: i for i, step in enumerate(workflow_plan["steps"])}
    if len(positions) != len(workflow_plan["steps"]):
        raise PlanConversionError("Step ids must be unique")
    if any(step["id"] != f"step_{i + 1}" for i, step in enumerate(workflow_plan["steps"])):
        raise PlanConversionError("This model's positional schema requires step ids step_1, step_2, … in order; rename the ids and their references before saving.")

    def reference(value, position):
        result = deepcopy(value)
        if "input" in result:
            return {"source": "input", **result}
        name = result.pop("step")
        if name not in positions or positions[name] >= position:
            raise PlanConversionError(f"Step reference '{name}' must name an earlier step")
        return {"source": "step", "step_index": positions[name], **result}

    result = {"version": workflow_plan["version"], "device": workflow_plan["device"], "steps": []}
    steps_schema = contract["properties"]["steps"]
    for position, step in enumerate(workflow_plan["steps"]):
        variants = (steps_schema.get("prefixItems", [])[position] if "prefixItems" in steps_schema
                    and position < len(steps_schema["prefixItems"]) else steps_schema.get("items", {}))
        if not isinstance(variants, dict):
            raise PlanConversionError("The plan has more steps than the recorded model contract allows")
        variant = next((v for v in variants.get("oneOf", [])
                        if v["properties"].get("problem", v["properties"].get("operation", {})).get("const") == step["problem"]), None)
        if variant is None:
            raise PlanConversionError(f"Problem '{step['problem']}' is not available in this row's recorded model context")
        props = variant["properties"]
        problem_key = "operation" if "operation" in props else "problem"
        args = {a["properties"]["name"]["const"]: a["properties"]["value"]
                for a in props["arguments"].get("items", {}).get("oneOf", [])}
        old = original_steps[position] if position < len(original_steps) else {}
        old_args = {a["name"]: a["value"] for a in old.get("arguments", [])}
        supplied = set(step["parameters"]) | set(step["bindings"])
        overlap = set(step["parameters"]) & set(step["bindings"])
        if overlap:
            raise PlanConversionError(f"Supply either a parameter or a binding for '{sorted(overlap)[0]}', not both")
        if supplied - set(args):
            raise PlanConversionError(f"Parameter '{sorted(supplied - set(args))[0]}' is not available for '{step['problem']}' in this row's recorded context")
        order = list(dict.fromkeys([*old_args, *args]))
        arguments = []
        for name in order:
            if name not in supplied:
                continue
            validator = jsonschema.Draft202012Validator(args[name])
            if name in step["bindings"]:
                value = {"binding": reference(step["bindings"][name], position)}
            else:
                literal = step["parameters"][name]
                candidates = [{"choice": row["id"]} for row in context.get("parameter_choices", [])
                              if row.get("problem") == step["problem"] and row.get("parameter") == name
                              and "value" in row and json.dumps(row["value"], sort_keys=True) == json.dumps(literal, sort_keys=True)]
                candidates.append({"literal": deepcopy(literal)})
                candidates.sort(key=lambda v: v != old_args.get(name))
                value = next((v for v in candidates if validator.is_valid(v)), None)
                if value is None:
                    raise PlanConversionError(f"Value for '{step['problem']}.{name}' cannot be expressed using this row's recorded literal choices and model schema")
            if not validator.is_valid(value):
                raise PlanConversionError(f"Binding for '{step['problem']}.{name}' cannot be expressed in this row's model schema")
            arguments.append({"name": name, "value": value})
        result["steps"].append({problem_key: step["problem"], "input": reference(step["input"], position), "arguments": arguments})
    error = jsonschema.exceptions.best_match(jsonschema.Draft202012Validator(contract).iter_errors(result))
    if error:
        raise PlanConversionError(f"Plan cannot be expressed in the recorded model schema: {error.message[:300]}")
    if to_workflow_plan(result, context) != workflow_plan:
        raise PlanConversionError("Converting this plan would lose information")
    return result
