"""The human plan is lossless within each row's recorded generation contract."""
from copy import deepcopy
import json

import pytest

from graphmine_agent.analytics_plan_schema import (
    EXPERT_FORMAT_MESSAGE, generation_plan_schema, plan_schema, validate_workflow_plan,
)
from graphmine_agent.analytics_parameter_choices import constrain_literals
from graphmine_agent.workflow_plan import PlanConversionError, to_model_plan, to_workflow_plan, recorded_context


CARDS = [{"id": "first", "parameters": {"count": {"kind": "integer", "minimum": 1},
    "vertices": {"kind": "array"}}, "output_ports": {"vertices": {}}},
    {"id": "second", "parameters": {"count": {"kind": "integer"}, "vertices": {"kind": "array"}},
     "output_ports": {"count": {}}}]


@pytest.fixture(params=["literal", "choice", "legacy-operation"])
def model_context(request):
    schema = generation_plan_schema(plan_schema(CARDS, ["main"], "cpu"))
    choices = [{"id": "value_0", "problem": "first", "parameter": "count", "value": 9007199254740993, "description": "Use the recorded exact count"}]
    value = {"literal": 9007199254740993}
    if request.param == "choice":
        schema = constrain_literals(schema, choices)
        value = {"choice": "value_0"}
    model = {"version": 1, "device": "cpu", "steps": [
        {"problem": "first", "input": {"source": "input", "input": "main"}, "arguments": [
            {"name": "vertices", "value": {"binding": {"source": "input", "input": "main"}}},
            {"name": "count", "value": value}]},
        {"problem": "second", "input": {"source": "step", "step_index": 0, "port": "vertices"}, "arguments": [
            {"name": "count", "value": {"binding": {"source": "step", "step_index": 0, "port": "vertices", "select": {"kind": "top_vertex"}}}}]},
    ]}
    if request.param == "legacy-operation":
        schema = json.loads(json.dumps(schema).replace('"problem"', '"operation"'))
        for step in model["steps"]:
            step["operation"] = step.pop("problem")
    return model, {"target_schema": schema, "parameter_choices": choices, "original_model_plan": model}


def test_both_directions_preserve_order_references_choices_and_exact_integers(model_context):
    model, context = model_context
    original = deepcopy(model)
    plan = to_workflow_plan(model, context)
    assert plan["steps"][0]["parameters"]["count"] == 9007199254740993
    assert to_model_plan(plan, context) == model
    assert to_workflow_plan(to_model_plan(plan, context), context) == plan
    assert model == original


def test_impossible_corrections_fail_without_changing_the_recorded_contract(model_context):
    model, context = model_context
    plan = to_workflow_plan(model, context)
    plan["steps"][0]["problem"] = "not-recorded"
    with pytest.raises(PlanConversionError, match="not available"):
        to_model_plan(plan, context)
    plan = to_workflow_plan(model, context)
    plan["steps"][0]["id"] = "arbitrary-id"
    with pytest.raises(PlanConversionError, match="step_1"):
        to_model_plan(plan, context)


def test_old_choice_capture_recovers_only_recorded_selected_values(model_context):
    model, context = model_context
    human = to_workflow_plan(model, context)
    historical = recorded_context(model, {"plan": human}, {"target_schema": context["target_schema"]})
    assert to_model_plan(to_workflow_plan(model, historical), historical) == model


@pytest.mark.parametrize("change", ["wrapper", "operation", "arguments", "literal", "id", "extra", "reference-extra"])
def test_expert_only_accepts_workflow_plan_shape(model_context, change):
    model, context = model_context
    plan = to_workflow_plan(model, context)
    if change == "wrapper":
        plan = {"status": "ready", "message": "hi", "plan": plan}
    elif change == "id":
        del plan["steps"][0]["id"]
    elif change == "reference-extra":
        plan["steps"][0]["input"]["source"] = "input"
    else:
        plan["steps"][0][change] = "bad"
    with pytest.raises(ValueError) as error:
        validate_workflow_plan(plan, [])
    assert str(error.value) == EXPERT_FORMAT_MESSAGE


def test_expert_missing_input_message_after_format_check(model_context):
    model, context = model_context
    plan = to_workflow_plan(model, context)
    validate_workflow_plan(plan, ["main"])
    with pytest.raises(ValueError) as error:
        validate_workflow_plan(plan, ["different"])
    assert str(error.value) == "Load the graph this plan was made for: input 'main' is missing."


def test_generation_schema_is_unchanged():
    # The public contract's name/version must not enter the model's grammar.
    schema = generation_plan_schema(plan_schema(CARDS, ["main"], "cpu"))
    assert "$id" not in schema["properties"]["plan"]["anyOf"][0]
    assert "title" not in schema["properties"]["plan"]["anyOf"][0]


def test_public_plan_preserves_native_execution_record_and_nested_parameters(model_context):
    from graphmine_agent.workflow_plan import public_workflow_plan, with_public_workflow_plan
    model, context = model_context
    public = to_workflow_plan(model, context)
    public["steps"][0]["parameters"]["backend"] = {"device": "user-value"}
    native = deepcopy(public)
    for step in native["steps"]:
        step.update(device="cpu", backend="native-backend", budget={"max_output_items": 100})
    record = {"validation": {"plan": native, "workflow_hash": "original-native-hash"}}
    original = deepcopy(record)
    view = with_public_workflow_plan(record)
    assert public_workflow_plan(native) == public
    assert view["validation"]["workflow_plan"] == public
    assert view["validation"]["plan"] == native
    assert view["validation"]["workflow_hash"] == "original-native-hash"
    assert record == original
    validate_workflow_plan(view["validation"]["workflow_plan"])


@pytest.mark.asyncio
async def test_validation_cache_does_not_alias_native_budget_into_public_plan():
    from types import SimpleNamespace
    from graphmine_agent.analytics import AnalyticsService
    plan = {"version": 1, "device": "cpu", "steps": [{"id": "core", "problem": "k-core",
            "input": {"input": "main"}, "parameters": {}, "bindings": {}}]}
    calls = []
    async def call(request):
        native = deepcopy(request["plan"])
        for step in native["steps"]:
            step.setdefault("budget", {"max_output_items": None})
            step.setdefault("device", "cpu")
        calls.append(native)
        return {"plan": native, "workflow_hash": str(len(calls))}
    service = SimpleNamespace(validations={}, _call=call,
        _validation_key=lambda session, refs, value: json.dumps(value, sort_keys=True))
    budgeted = deepcopy(plan)
    budgeted["steps"][0]["budget"] = {"max_output_items": 1}
    await AnalyticsService.validate(service, "s", {}, budgeted, {})
    checked = await AnalyticsService.validate(service, "s", {}, plan, {})
    assert len(calls) == 2
    assert checked["plan"]["steps"][0]["budget"] == {"max_output_items": None}
    assert checked["workflow_plan"] == plan
    assert await AnalyticsService.validate(service, "s", {}, plan, {}) == checked
    assert len(calls) == 2


def test_expert_http_copy_validate_run_and_reject_transport_shapes(settings, triangle_graph, monkeypatch):
    from fastapi.testclient import TestClient
    from graphmine_agent.api import create_app
    from graphmine_agent.analytics_choice_capture import plan_hash
    auth = {"Authorization": "Bearer test-secret"}
    model = {"version": 1, "device": "cpu", "steps": [{"problem": "k-core", "input": {"source": "input", "input": "main"},
        "arguments": [{"name": "requested_k", "value": {"literal": 2}}]}]}
    copied = to_workflow_plan(model, {})
    app = create_app(settings)
    with TestClient(app) as client:
        service = app.state.runtime.analytics
        seen = []
        async def validate(_session, references, plan, _inputs):
            validate_workflow_plan(plan, references)
            seen.append(plan)
            return {"plan": plan, "workflow_hash": plan_hash(plan)}
        async def preview(*_args):
            return {}
        async def execute(workflow_id, _admission):
            record = service.get(workflow_id)
            record["status"] = "completed"
            service._save(record)
        monkeypatch.setattr(service, "validate", validate)
        monkeypatch.setattr(service, "_preview", preview)
        monkeypatch.setattr(service, "_execute", execute)
        session = client.post("/api/sessions", headers=auth, json={"domain_id": "general"}).json()["id"]
        path = f"/api/sessions/{session}/workflows"
        invalid = [{"status": "ready", "message": "copied wrapper", "plan": copied}]
        for key in ("operation", "arguments", "literal", "extra"):
            value = deepcopy(copied)
            value["steps"][0][key] = "invalid"
            invalid.append(value)
        missing = deepcopy(copied)
        del missing["steps"][0]["id"]
        invalid.append(missing)
        for plan in invalid:
            response = client.post(path, headers=auth, json={"mode": "expert", "plan": plan, "inputs": {}})
            assert response.status_code == 422
            assert response.json()["error"]["message"] == EXPERT_FORMAT_MESSAGE
        response = client.post(path, headers=auth, json={"mode": "expert", "plan": copied, "inputs": {}})
        assert response.json()["error"]["message"] == "Load the graph this plan was made for: input 'main' is missing."
        assert seen == []  # Rejected before input loading or native validation.
        file = client.post(f"/api/sessions/{session}/files", headers=auth,
            files={"file": ("triangle.json", triangle_graph, "application/json")}, data={"role": "graph", "directed": "false"}).json()
        body = {"mode": "expert", "plan": copied, "inputs": {"main": {"file_id": file["id"]}}}
        response = client.post(path, headers=auth, json=body)
        assert response.status_code == 201, response.text
        record = response.json()
        assert seen == [copied] and record["validation"]["plan"] == copied
        approval = client.post(f"/api/workflows/{record['id']}/run", headers=auth,
            json={"workflow_hash": record["validation"]["workflow_hash"], "expected_revision": 1})
        assert approval.status_code == 202
        for plan in invalid:
            response = client.post(f"/api/workflows/{record['id']}/revise", headers=auth,
                json={**body, "plan": plan, "expected_revision": 1})
            assert response.status_code == 422 and response.json()["error"]["message"] == EXPERT_FORMAT_MESSAGE
