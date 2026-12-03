"""Training captures outlive conversations and stay with their owner."""

from __future__ import annotations

import functools
import io
import json
import subprocess
import tarfile
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from graphmine_agent.analytics import AnalyticsError, AnalyticsService, InputReference
from graphmine_agent.analytics_answers import build_facts, compose
from graphmine_agent.analytics_planning import AnalyticsPlanner, route_schema
from graphmine_agent.api import create_app
from graphmine_agent.capture import TrainingCapture, deployment_snapshot
from graphmine_agent.jobs import EventBus
from graphmine_agent.models import FileRole
from test_analytics_answers import LABELS, SAVED, TITLES

AUTH = {"Authorization": "Bearer test-secret"}


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_records_are_partitioned_by_owner_and_skip_stream_fragments(tmp_path):
    owners = {"s1": {"id": "acct_a", "username": "ana"}}
    capture = TrainingCapture(tmp_path, owner_of=owners.get)
    capture.event("s1", "workflow.chat", {"turn_id": "t1", "role": "user", "message": "Count triangles"})
    capture.event("s1", "workflow.reasoning.delta", {"turn_id": "t1", "text": "fragment"})
    capture.event("s2", "workflow.chat", {"turn_id": "t2", "role": "user", "message": "Unowned"})
    [record] = lines(tmp_path / "users/acct_a/sessions/s1.jsonl")
    assert record["kind"] == "workflow.chat" and record["turn_id"] == "t1"
    assert record["owner"] == {"id": "acct_a", "username": "ana"}
    assert record["data"]["message"] == "Count triangles"
    # Without accounts, captures still have a single local owner.
    assert lines(tmp_path / "users/local/sessions/s2.jsonl")[0]["owner"]["id"] == "local"


def test_capture_failures_never_reach_the_request(tmp_path):
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory")
    capture = TrainingCapture(blocked, owner_of=lambda _session: None)
    capture.record("s1", "workflow.chat", {"message": "Still answered"})
    assert capture.statistics()["failure_count"] >= 1


def test_inputs_are_kept_once_per_owner_by_content(
    settings, database, graph_store, session, triangle_graph, tmp_path
):
    database.capture = TrainingCapture(tmp_path / "captures", owner_of=database.session_owner)
    file = graph_store.ingest(
        session_id=session.id, role=FileRole.graph, filename="triangle.json", content=triangle_graph
    )
    analytics = AnalyticsService(settings, database, graph_store, EventBus(database))
    references = {"main": InputReference(file_id=file.id)}
    analytics._inputs(session.id, references)
    analytics._inputs(session.id, references)
    stored = tmp_path / "captures/users/local/datasets" / file.sha256
    assert (stored / "original").read_bytes() == triangle_graph
    assert json.loads((stored / "canonical.json").read_text())["vertices"]
    assert json.loads((stored / "file.json").read_text())["id"] == file.id
    used = [
        record for record in lines(tmp_path / f"captures/users/local/sessions/{session.id}.jsonl")
        if record["kind"] == "dataset.used"
    ]
    assert [record["data"]["sha256"] for record in used] == [file.sha256]
    graph = used[0]["data"]["graph_context"]
    assert graph["dataset"] == "triangle.json" and graph["vertex_count"] == 3 and graph["edge_count"] == 3
    assert isinstance(graph["directed"], bool) and isinstance(graph["weighted"], bool)
    assert graph["vertex_attributes"] == [] and graph["edge_attributes"] == []


@pytest.mark.asyncio
async def test_planner_calls_keep_the_exact_request_and_raw_response(
    settings, database, graph_store, session, monkeypatch, tmp_path
):
    database.capture = TrainingCapture(tmp_path / "captures", owner_of=database.session_owner)
    events = EventBus(database)
    planner = AnalyticsPlanner(
        replace(settings, llm_enabled=True, llm_base_url="http://planner.test/v1"),
        AnalyticsService(settings, database, graph_store, events),
        events,
    )
    decision = {"intent": "calculate", "problems": ["triangle-counting"], "message": "Count them."}
    replies = [
        httpx.Response(200, json={"choices": [{"message": {
            "content": json.dumps(decision), "reasoning": "Triangles were asked for.",
        }, "finish_reason": "stop"}]}),
        httpx.Response(500, json={"error": "offline"}),
    ]
    original = httpx.AsyncClient
    monkeypatch.setattr(
        "graphmine_agent.analytics_planning.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(lambda _r: replies.pop(0)), **kwargs),
    )
    planner.conversation.set({"session_id": session.id, "turn_id": "turn_1"})
    schema = route_schema([{"id": "triangle-counting"}])
    assert await planner._generate("route", {"question": "Count triangles"}, schema) == {**decision, "intent": "options"}
    with pytest.raises(AnalyticsError):
        await planner._generate("route", {"question": "Count triangles"}, schema)
    records = lines(tmp_path / f"captures/users/local/sessions/{session.id}.jsonl")
    calls = [record for record in records if record["kind"] == "model.call"]
    assert [call["data"]["outcome"] for call in calls] == ["ok", "planner_unavailable"]
    ok, failed = (call["data"] for call in calls)
    assert calls[0]["turn_id"] == "turn_1" and ok["stage"] == "route"
    assert [m["role"] for m in ok["request"]["messages"]] == ["system", "user"]
    assert json.loads(ok["request"]["messages"][1]["content"]) == {
        "stage": "route", "question": "Count triangles",
    }
    assert ok["response"]["choices"][0]["message"]["reasoning"] == "Triangles were asked for."
    assert ok["output"] == decision
    # Reviewed edits are checked against the contract the model was held to.
    assert ok["target_schema"] == schema and ok["output_schema"] == schema
    assert failed["output"] is None
    # The live progress events are captured alongside the model calls.
    assert {"workflow.planning", "workflow.reasoning", "workflow.diagnostics"} <= {
        record["kind"] for record in records
    }


@pytest.mark.asyncio
async def test_answer_composition_reports_its_model_call(settings, monkeypatch, tmp_path):
    facts = build_facts(SAVED, TITLES, LABELS)
    content = {"text": "Here are the results.\n{{f1}}", "source_ids": ["f1"]}
    original = httpx.AsyncClient
    monkeypatch.setattr(
        "graphmine_agent.analytics_answers.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})
        ), **kwargs),
    )
    capture = TrainingCapture(tmp_path, owner_of=lambda _session: None)
    on_call = functools.partial(capture.model_call, "s1", stage="answer", turn_id="t1", workflow_id="w1")
    configured = replace(settings, llm_enabled=True, llm_base_url="http://model.test/v1")
    assert (await compose(configured, "Which groups are tight?", facts, on_call=on_call))["grounding"]["checked"]
    [call] = lines(tmp_path / "users/local/sessions/s1.jsonl")
    assert call["workflow_id"] == "w1" and call["data"]["stage"] == "answer"
    sources = json.loads(call["data"]["request"]["messages"][1]["content"])["sources"]
    assert [row["text"] for row in sources] == [fact["text"] for fact in facts]
    assert call["data"]["output"] == content and call["data"]["outcome"] == "ok"


def test_feedback_and_questions_outlive_a_deleted_conversation(settings):
    settings = replace(settings, capture_enabled=True)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        session = client.post("/api/sessions", headers=AUTH, json={}).json()["id"]
        client.portal.call(
            runtime.events.publish, session, "workflow.chat",
            {"turn_id": "turn_q", "role": "user", "message": "Who moves the most money?"},
        )
        saved = client.post(
            f"/api/sessions/{session}/feedback", headers=AUTH,
            json={"category": "rating", "rating": 4, "what_went_wrong": "Close, but slow.", "turn_id": "turn_q"},
        )
        assert saved.status_code in {200, 201}, saved.text
        assert client.delete(f"/api/sessions/{session}", headers=AUTH).status_code == 204
        metrics = client.get("/api/metrics", headers=AUTH).json()["capture"]
        assert metrics["status"] == "ok" and metrics["deployment_id"]
        assert not runtime.database.history.session_path(session).exists()
    records = lines(settings.capture_root / f"users/local/sessions/{session}.jsonl")
    kinds = [record["kind"] for record in records]
    assert kinds.index("workflow.chat") < kinds.index("feedback.saved") < kinds.index("session.deleted")
    feedback = next(record for record in records if record["kind"] == "feedback.saved")
    assert feedback["turn_id"] == "turn_q" and feedback["data"]["rating"] == 4
    assert {record["deployment_id"] for record in records} == {runtime.database.capture.deployment_id}
    deployment = settings.capture_root / "deployments" / records[0]["deployment_id"] / "deployment.json"
    assert "test-secret" not in deployment.read_text()


def test_deployment_records_the_commit_and_every_uncommitted_change(settings, tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    git = functools.partial(subprocess.run, cwd=repository, check=True, capture_output=True)
    git(["git", "init", "-q"])
    (repository / "prompt.py").write_text("SYSTEM = 'v1'\n")
    git(["git", "add", "prompt.py"])
    git(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "v1"])
    (repository / "prompt.py").write_text("SYSTEM = 'v2'\n")
    (repository / "catalog.py").write_text("CARDS = []\n")
    deployment, patch, untracked = deployment_snapshot(replace(settings, repository_root=repository))
    source = deployment["source"]
    assert len(source["commit"]) == 40 and source["dirty"] is True
    assert b"SYSTEM = 'v2'" in patch
    with tarfile.open(fileobj=io.BytesIO(untracked)) as archive:
        assert archive.extractfile("catalog.py").read() == b"CARDS = []\n"
    assert [item["path"] for item in source["untracked"]] == ["catalog.py"]
    assert "test-secret" not in json.dumps(deployment)


@pytest.mark.asyncio
async def test_ranked_card_offer_and_second_choice_are_recorded(settings, database, graph_store, session, tmp_path):
    from graphmine_agent.analytics_planning import PlanningRequest
    from graphmine_agent.analytics_choice_capture import publish

    database.capture = TrainingCapture(tmp_path / "captures", owner_of=database.session_owner)
    events = EventBus(database)
    service = AnalyticsService(settings, database, graph_store, events)
    options = [{"id": "option_1", "problems": ["triangle-counting"], "parameters": {}, "score": .9},
               {"id": "option_2", "problems": ["k-core"], "parameters": {"requested_k": 2}, "score": .6,
                "parameter_fields": [{"name": "requested_k", "schema": {"type": "integer", "minimum": 1}, "problem": "k-core"}]}]

    class ScriptedPlanner(AnalyticsPlanner):
        async def _plan(self, session_id, body):
            if body.intent == "calculate":
                self._picked_option(session_id, body)  # Real persisted-choice validation.
                return {"status": "ready", "plan": None, "message": "Selected."}
            return {"status": "options", "message": "Choose.", "question": body.message, "options": options}

    planner = ScriptedPlanner(settings, service, events)
    offered = await planner.plan(session.id, PlanningRequest(message="Find groups", mode="normal"))
    ready = await planner.plan(session.id, PlanningRequest(message="Use the second card", mode="normal", intent="calculate",
        problems=["k-core"], parameters={"requested_k": 3}, option_id="option_2", option_turn_id=offered["turn_id"]))
    choices = [e.payload for e in database.events(session.id, types=("calculation_choice",))]
    assert len(choices) == 2 and choices[0]["chosen"] is None
    chosen = [c for c in choices if c["chosen"]]
    assert len(chosen) == 1
    picked = chosen[0]
    assert picked["turn_id"] == ready["turn_id"] and picked["option_turn_id"] == offered["turn_id"]
    assert [(c["card_id"], c["problem"], c["rank"], c["score_if_available"]) for c in picked["shown"]] == [
        ("option_1", "triangle-counting", 1, .9), ("option_2", "k-core", 2, .6)]
    assert picked["chosen"] == {"card_id": "option_2", "problem": "k-core", "rank": 2}
    assert picked["chose_top_ranked"] is False and picked["edited_parameters"] is True
    captured = [r for r in lines(tmp_path / f"captures/users/local/sessions/{session.id}.jsonl") if r["kind"] == "calculation_choice"]
    assert [r["data"] for r in captured] == choices
    # An arbitrary capture implementation failure stays outside request behavior.
    def broken(*args, **kwargs):
        raise OSError("capture unavailable")
    database.capture.event = broken
    await publish(events, session.id, "calculation_choice", picked)
    await service.close()


@pytest.mark.asyncio
async def test_expert_approval_records_model_proposal_and_edited_plan_hash(settings, database, graph_store, session, monkeypatch, tmp_path, triangle_graph):
    import asyncio
    from copy import deepcopy
    from graphmine_agent.analytics import WorkflowRequest, WorkflowRevision
    from graphmine_agent.analytics_choice_capture import plan_hash

    database.capture = TrainingCapture(tmp_path / "captures", owner_of=database.session_owner)
    events = EventBus(database)
    service = AnalyticsService(settings, database, graph_store, events)
    proposal = {"version": 1, "device": "cpu", "steps": [{"id": "core", "problem": "k-core",
                "input": {"input": "main"}, "parameters": {"requested_k": 2}, "bindings": {}}]}
    async def validate(_session, _refs, plan, _inputs):
        return {"plan": deepcopy(plan), "workflow_hash": plan_hash(plan)}
    async def inputs(*_args):
        return {}
    async def preview(*_args):
        return {}
    async def capabilities():
        return {"problems": [{"id": "k-core", "title": "K core"}]}
    async def execute(workflow_id, _admission):
        # Exercise revision/answer lifecycle with a deterministic result; no
        # native execution or backend writes are needed for capture verification.
        record = service.get(workflow_id)
        record["status"] = "completed"
        service._save(record)
        await service._answer(record)
    def result(workflow_id, **_kwargs):
        record = service.get(workflow_id)
        return {"order": ["core"], "steps": {"core": {"status": "completed", "result": {
            "problem": "k-core", "quality": "exact", "complete": True,
            "ports": {"count": {"type": "scalar", "value": record["revision"]}}}}}}
    monkeypatch.setattr(service, "validate", validate)
    monkeypatch.setattr(service, "load_inputs", inputs)
    monkeypatch.setattr(service, "_preview", preview)
    monkeypatch.setattr(service, "_execute", execute)
    monkeypatch.setattr(service, "capabilities", capabilities)
    monkeypatch.setattr(service, "result", result)
    await events.publish(session.id, "workflow.chat", {"turn_id": "plan-turn", "role": "user",
        "message": "Who belongs in the core?"})
    await events.publish(session.id, "workflow.chat", {"turn_id": "plan-turn", "role": "assistant",
        "status": "ready", "message": "Proposed plan", "plan": proposal})
    file = graph_store.ingest(session_id=session.id, role=FileRole.graph, filename="triangle.json", content=triangle_graph)
    references = {"main": InputReference(file_id=file.id)}
    created = await service.create(session.id, WorkflowRequest(plan=proposal, inputs=references, mode="normal", planning_turn_id="plan-turn"))
    await asyncio.gather(*list(service.tasks.values()))
    edited = deepcopy(proposal)
    edited["steps"][0]["parameters"]["requested_k"] = 3
    revised = await service.revise(created["id"], WorkflowRevision(plan=edited, inputs=references, mode="expert", expected_revision=1))
    await service.start(revised["id"], revised["validation"]["workflow_hash"], revised["revision"])
    await asyncio.gather(*list(service.tasks.values()))
    first_approval, approval = database.events(session.id, types=("plan_approved",))
    assert first_approval.payload["mode"] == "normal"
    assert revised["id"] == created["id"] and revised["session_id"] == session.id
    assert revised["revision"] == 2 and revised["mode"] == "expert"
    assert revised["planning_turn_id"] == "plan-turn"
    assert approval.payload["proposed_plan"] == proposal
    assert approval.payload["approved_plan"] == edited
    assert "approved_by" in approval.payload
    assert approval.payload["proposed_plan_hash"] == plan_hash(proposal)
    assert approval.payload["approved_plan_hash"] == plan_hash(edited)
    assert approval.payload["proposed_plan_hash"] != approval.payload["approved_plan_hash"]
    captured = next(r for r in lines(tmp_path / f"captures/users/local/sessions/{session.id}.jsonl") if r["kind"] == "plan_approved" and r["data"]["revision"] == 2)
    assert captured["data"] == approval.payload and captured["turn_id"] == "plan-turn"
    answers = [e.payload for e in database.events(session.id, types=("workflow.answer",)) if not e.payload.get("pending")]
    assert [a["revision"] for a in answers] == [1, 2]
    assert {a["turn_id"] for a in answers} == {"plan-turn"}
    assert answers[0]["display_snapshot"]["text"] != answers[1]["display_snapshot"]["text"]
    assert service._question(revised) == "Who belongs in the core?"
    # Editing the very first proposal before saving it also retains what was
    # originally shown, rather than recording the edited plan twice.
    first_edit = await service.create(session.id, WorkflowRequest(plan=edited, inputs=references,
        mode="expert", planning_turn_id="plan-turn"))
    await service.start(first_edit["id"], first_edit["validation"]["workflow_hash"], 1)
    await asyncio.gather(*list(service.tasks.values()))
    evidence = database.events(session.id, types=("plan_approved",))[-1].payload
    assert evidence["proposed_plan"] == evidence["loaded_plan"] == proposal
    assert evidence["approved_plan"] == edited
    await service.close()


def test_graph_context_records_query_attributes_and_weights(settings, database, graph_store, session, triangle_graph, tmp_path):
    graph = json.loads(triangle_graph)
    graph["graph"]["directed"] = True
    graph["vertices"][0]["attributes"] = {"name": "Ada"}
    graph["edges"][0]["attributes"] = {"relationship": "knows"}
    graph["edges"][0]["weight"] = 2
    file = graph_store.ingest(session_id=session.id, role=FileRole.graph, filename="people.json",
        content=json.dumps(graph).encode(), directed=True, provenance={"source": {"query": "MATCH (n)-[r]->(m) RETURN n,r,m"}})
    context = TrainingCapture.graph_context(file, Path(file.canonical_path))
    assert context["query"] == "MATCH (n)-[r]->(m) RETURN n,r,m"
    assert context["weighted"] and context["directed"]
    assert context["vertex_attributes"] == ["name"]
    assert context["edge_attributes"] == ["relationship"]
