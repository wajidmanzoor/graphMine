"""Two real questions, one choice event and a correction of saved-result advice.

Only model decisions and native computation are deterministic doubles. Planning,
workflow revisions, feedback, the capture ledger and Studio parsing are real.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

from graphmine_agent.analytics import AnalyticsService, InputReference, WorkflowRequest, WorkflowRevision
from graphmine_agent.analytics_choice_capture import plan_hash
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
from graphmine_agent.analytics_planning import AnalyticsPlanner, PlanningRequest, route_schema
from graphmine_agent.analytics_result_chat import inspect_followup
from graphmine_agent.capture import TrainingCapture
from graphmine_agent.commands import dispatch
from graphmine_agent.jobs import EventBus
from graphmine_agent.models import ChatRequest, FileRole
from graphmine_agent.result_queries import ResultQuery

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dataset-studio"))
from studio_captures import GraphMineAccounts, _turns, materialize

QUESTION = "What is the largest group of friends where everyone knows everyone else?"
FOLLOWUP = "Show me all the friend groups where everyone knows each other."
PLAN = {"version": 1, "device": "cpu", "steps": [{"id": "friends", "problem": "maximum-clique",
        "input": {"input": "main"}, "parameters": {"return_all_ties": False}, "bindings": {}}]}
CARDS = [{"id": problem, "title": problem.replace("-", " ").title(), "family": "dense",
          "parameters": {"return_all_ties": {"kind": "boolean", "default": False}} if problem == "maximum-clique" else {},
          "input_kind": "graph", "output_ports": {"groups": {"type": "vertex_groups"}},
          "execution": {"cpu": True, "gpu": False}, "quality": "exact", "backends": []}
         for problem in ("maximum-clique", "maximal-cliques")]


@pytest.fixture
async def two_questions(settings, database, graph_store, session, tmp_path, monkeypatch):
    capture = database.capture = TrainingCapture(settings.capture_root, owner_of=database.session_owner)
    events = EventBus(database)
    service = AnalyticsService(settings, database, graph_store, events)

    async def capabilities(refresh=False):
        return {"problems": deepcopy(CARDS), "task_families": []}

    async def validate(session_id, references, plan, inputs):
        validate_workflow_plan(plan, references)
        return {"plan": deepcopy(plan), "workflow_plan": deepcopy(plan), "workflow_hash": plan_hash(plan)}

    async def preview(*args):
        return {}

    async def execute(workflow_id, admission=None):
        record = service.get(workflow_id)
        problem = record["validation"]["plan"]["steps"][0]["problem"]
        groups = [{"group": 0, "vertices": [0, 1, 2]}]
        if problem == "maximal-cliques":
            groups.append({"group": 1, "vertices": [2, 3]})
        saved = {"order": ["friends"], "steps": {"friends": {"status": "completed", "result": {
            "problem": problem, "quality": "exact", "complete": True,
            "ports": {"groups": {"type": "vertex_groups", "value": groups, "complete": True}}}}}}
        record.update(status="completed", complete=True, steps={"friends": {"status": "completed"}})
        service._write(service._directory(record) / "result.json", saved)
        service._save(record)
        await service._answer(record)

    monkeypatch.setattr(service, "capabilities", capabilities)
    monkeypatch.setattr(service, "validate", validate)
    monkeypatch.setattr(service, "_preview", preview)
    monkeypatch.setattr(service, "_execute", execute)

    class ReproPlanner(AnalyticsPlanner):
        async def _generate(self, stage, payload, schema, catalog=None):
            assert stage == "inspect"
            return {"intent": "inspect", "query": ResultQuery(output="output_1", operation="rows").model_dump(), "more_detail": False}

        async def _plan(self, session_id, body):
            if body.previous_workflow_id:
                return await inspect_followup(self, session_id, body)
            if body.option_id:
                self._picked_option(session_id, body)
                return {"status": "ready", "message": "Find the single biggest tight-knit group.", "plan": deepcopy(PLAN)}
            route = {"intent": "options", "problems": ["maximum-clique"], "message": "Find the single biggest tight-knit group."}
            capture.model_call(session_id, stage="route", request={"messages": [{"role": "user", "content": json.dumps({"question": body.message})}]},
                response={"choices": [{"message": {"content": json.dumps(route)}}]}, output=route, outcome="ok", seconds=.01,
                turn_id=self.conversation.get()["turn_id"], target_schema=route_schema(CARDS))
            return {"status": "options", "message": "Choose a calculation.", "plan": None, "question": body.message,
                    "options": [{"id": "largest", "problems": ["maximum-clique"], "parameters": {"return_all_ties": False},
                                 "parameter_fields": [{"name": "return_all_ties", "problem": "maximum-clique", "schema": {"type": "boolean"}}],
                                 "title": "The single biggest tight-knit group"}]}

    graph = {"graph": {"id": "friends", "directed": False, "allows_self_loops": False, "allows_parallel_edges": False},
             "vertices": [{"id": i, "label": name} for i, name in enumerate(["Ann", "Ben", "Cy", "Dee"])],
             "edges": [{"id": str(i), "source": a, "target": b} for i, (a, b) in enumerate([(0, 1), (1, 2), (0, 2), (2, 3)])]}
    file = graph_store.ingest(session_id=session.id, role=FileRole.graph, filename="friends.json", content=json.dumps(graph).encode())
    inputs = {"main": InputReference(file_id=file.id)}
    planner = ReproPlanner(settings, service, events)
    first = await planner.plan(session.id, PlanningRequest(message=QUESTION, inputs=inputs, mode="normal"))
    picked = await planner.plan(session.id, PlanningRequest(message="Calculate: the biggest group", inputs=inputs, mode="normal",
        intent="calculate", option_id="largest", option_turn_id=first["turn_id"], problems=["maximum-clique"], parameters={"return_all_ties": False}))
    workflow = await service.create(session.id, WorkflowRequest(plan=PLAN, inputs=inputs, planning_turn_id=picked["turn_id"], mode="normal"))
    await service.tasks[workflow["id"]]
    followup = await planner.plan(session.id, PlanningRequest(message=FOLLOWUP, inputs=inputs, previous_workflow_id=workflow["id"], mode="normal"))
    for command in ("/analysis no", "/rate 1", "/tag wrong_problem", "/feedback wrong problem | maximal-cliques"):
        dispatch(database, settings, session.id, ChatRequest(message=command), database.last_feedback_turn(session.id))
    corrected = deepcopy(PLAN)
    corrected["steps"][0].update(problem="maximal-cliques", parameters={})
    revised = await service.revise(workflow["id"], WorkflowRevision(plan=corrected, inputs=inputs, expected_revision=1,
        planning_turn_id=followup["turn_id"], mode="expert"))
    await service.start(revised["id"], revised["validation"]["workflow_hash"], revised["revision"])
    await service.tasks[revised["id"]]
    records = [json.loads(line) for line in (settings.capture_root / "users/local/sessions" / f"{session.id}.jsonl").read_text().splitlines()]
    yield {"records": records, "first": first, "picked": picked, "followup": followup, "workflow": workflow,
           "revised": revised, "service": service, "database": database, "settings": settings,
           "studio": tmp_path / "studio", "session": session.id, "corrected": corrected}
    await service.close()


async def test_repro_backend_turns_choice_and_revision_ownership(two_questions):
    r = two_questions
    users = [e for e in r["records"] if e["kind"] == "workflow.chat" and e["data"].get("role") == "user"]
    assert [e["data"]["message"] for e in users] == [QUESTION, FOLLOWUP]
    assert r["picked"]["turn_id"] == r["first"]["turn_id"]
    assert r["revised"]["planning_turn_id"] == r["followup"]["turn_id"]
    assert r["service"].get(r["workflow"]["id"])["revision"] == 1
    feedback = [e for e in r["records"] if e["kind"] == "feedback.saved"]
    assert len(feedback) == 4 and {e["turn_id"] for e in feedback} == {r["followup"]["turn_id"]}
    answers = [e for e in r["records"] if e["kind"] == "workflow.answer" and not e["data"].get("pending")]
    assert {e["turn_id"] for e in answers if e["data"].get("revision") == 2} == {r["followup"]["turn_id"]}


async def test_repro_studio_keeps_both_turns_and_all_three_training_targets(two_questions):
    r = two_questions
    state = materialize(GraphMineAccounts(r["settings"].data_root), "local", r["studio"])
    index = [json.loads(line) for line in (r["studio"] / "sft-index.jsonl").read_text().splitlines()]
    turn_ids = {r["first"]["turn_id"], r["followup"]["turn_id"]}
    assert state["questions"] == 2
    assert {row["group"] for row in index} == turn_ids
    for turn_id in turn_ids:
        rows = [row for row in index if row["group"] == turn_id]
        assert {row["capture"]["stage"] for row in rows} == {"route", "plan", "answer"}
        assert bool(rows[0]["capture"]["feedback"]) == (turn_id == r["followup"]["turn_id"])
    turns = _turns(r["records"])
    first, second = (turns[r[key]["turn_id"]] for key in ("first", "followup"))
    assert not first["feedback"] and not any(run["revision"] == 2 for run in first["runs"])
    assert second["answer"]["answer_source"] == "saved_facts"
    assert second["answer"]["facts"]
    assert [run["mode"] for run in second["runs"] if run["revision"] == 2] == ["expert"]
    assert state["failure_tag_counts"]["wrong_problem"] == 1


async def test_legacy_workflow_without_catalog_materializes_all_targets(two_questions):
    from studio_capture_turns import review_calls
    from studio_captures import check_output
    # Historical deterministic calculations saved the workflow and facts, but
    # no model plan call or catalog. A cited saved answer still needs a route.
    records = [record for record in two_questions["records"] if record["kind"] not in {"workflow.plan", "model.call"}]
    turns = _turns(records)
    for turn_id, turn in turns.items():
        calls = review_calls(turn_id, turn)
        assert {c["data"]["stage"] for c in calls} == {"route", "plan", "answer"}
        for call in calls:
            data = call["data"]
            assert check_output(data["stage"], data.get("review_output", data["output"]),
                                data["target_schema"], data["output_schema"], data.get("conversion_context")) is None


async def test_sync_merges_by_capture_id_without_removing_missing_source_logs(two_questions):
    r = two_questions
    accounts = GraphMineAccounts(r["settings"].data_root)
    first = materialize(accounts, "local", r["studio"])
    before = (r["studio"] / "sft-index.jsonl").read_text()
    source = accounts.account_dir("local") / "sessions" / f"{r['session']}.jsonl"
    source.rename(source.with_suffix(".temporarily-unavailable"))
    after = materialize(accounts, "local", r["studio"])
    assert after["rows"] == first["rows"] > 0
    assert (r["studio"] / "sft-index.jsonl").read_text() == before


def test_legacy_captures_get_ordered_turns_and_feedback_is_not_copied():
    records = [{"id": str(i), "session_id": "old-session", "at": str(i), "kind": kind, "data": data}
               for i, (kind, data) in enumerate([
                   ("workflow.chat", {"role": "user", "message": "First question"}),
                   ("workflow.chat", {"role": "assistant", "message": "First answer", "status": "answered"}),
                   ("feedback.saved", {"id": "feedback-first", "rating": 5}),
                   ("workflow.chat", {"role": "user", "message": "Second question"}),
                   ("workflow.chat", {"role": "assistant", "message": "Second answer", "status": "answered"}),
                   ("feedback.saved", {"id": "feedback-second", "rating": 1}),
               ])]
    turns = _turns(records)
    assert [t["question"] for t in turns.values()] == ["First question", "Second question"]
    assert [[f["rating"] for f in t["feedback"]] for t in turns.values()] == [[5], [1]]
    assert list(_turns(records)) == list(turns)


async def test_feedback_commands_and_form_default_to_answered_turn_and_honor_explicit_target(two_questions):
    from graphmine_agent.models import ConversationEvent, FeedbackCreate
    r = two_questions
    db = r["database"]
    db.add_event(ConversationEvent(session_id=r["session"], type="workflow.chat", payload={
        "role": "user", "message": "Still waiting for a response", "turn_id": "waiting"}))
    assert db.last_feedback_turn(r["session"])["turn_id"] == r["followup"]["turn_id"]
    for command in ("/correct Show all maximal groups", "/note Please check this"):
        reply = dispatch(db, r["settings"], r["session"], ChatRequest(message=command), db.last_feedback_turn(r["session"]))
        assert reply.turn_id == r["followup"]["turn_id"] and reply.message.startswith("Saved:")
    form = db.add_feedback(r["session"], FeedbackCreate(what_went_wrong="From the feedback form"))
    assert form.turn_id == r["followup"]["turn_id"]
    earlier = db.add_feedback(r["session"], FeedbackCreate(turn_id=r["first"]["turn_id"], right_analysis=True))
    assert earlier.turn_id == r["first"]["turn_id"]
    from graphmine_agent.conversation_timeline import conversation_page
    entries = conversation_page(db, r["session"], limit=50)["messages"]
    summaries = [row for row in entries if row["kind"] == "feedback.summary"]
    assert len(summaries) == 2
    assert {row["turn_id"] for row in summaries} == {r["first"]["turn_id"], r["followup"]["turn_id"]}
    assert not [row for row in entries if row["kind"] == "feedback_command.request"]


async def test_revision_evidence_and_choice_fields_are_complete(two_questions):
    r = two_questions
    choice = next(e for e in r["records"] if e["kind"] == "calculation_choice" and e["data"].get("chosen"))
    assert choice["schema_version"] == "graphmine-capture-v2"
    assert choice["data"]["turn_id"] == r["first"]["turn_id"]
    assert choice["data"]["shown"] and choice["data"]["chose_top_ranked"]
    assert choice["data"]["edited_parameters"] is False
    revision = next(e["data"] for e in r["records"] if e["kind"] == "plan_approved" and e["data"]["revision"] == 2)
    assert revision["turn_id"] == r["followup"]["turn_id"] and revision["mode"] == "expert"
    assert revision["approved_plan_hash"] == plan_hash(r["corrected"])
    assert revision["proposed_plan_hash"] == plan_hash(PLAN)
    assert "approved_by" in revision and revision["timestamp"]
    assert r["service"]._question(r["service"].get(r["workflow"]["id"])) == QUESTION
    from graphmine_agent.analytics import AnalyticsError
    with pytest.raises(AnalyticsError, match="turn"):
        await r["service"].revise(r["workflow"]["id"], WorkflowRevision(plan=r["corrected"],
            inputs=r["workflow"]["input_files"], expected_revision=1, planning_turn_id="someone-elses-turn", mode="expert"))
    assert r["service"].get(r["workflow"]["id"])["revision"] == 1


def test_named_fact_values_preserve_numbers_and_display_name_fallbacks():
    from graphmine_agent.graph_context import display_name
    from graphmine_agent.analytics_choice_capture import review_facts
    raw = "4:neo4j-uuid:983"
    assert display_name({"id": raw, "attributes": {"name": "Ann"}}) == "Ann"
    assert display_name({"id": raw, "label": raw, "attributes": {"name": "Ann"}}) == "Ann"
    assert display_name({"id": raw, "attributes": {"title": "Team A"}}) == "Team A"
    assert display_name({"id": raw, "attributes": {"age": 9, "nickname": "Ben"}}) == "Ben"
    assert display_name({"id": raw, "attributes": {}}) == raw
    facts = [{"step": "rank", "kind": "ranking", "statement": "Top member"}]
    saved = {"steps": {"rank": {"result": {"ports": {"scores": {"type": "vertex_scores",
        "value": [{"vertex": raw, "score": 7}]}}}}}}
    assert review_facts(facts, saved, {json.dumps(raw): "Ann"})[0]["value"] == [{"vertex": "Ann", "score": 7}]


def test_old_choice_turn_alias_merges_once_without_copying_feedback():
    records = [{"id": str(i), "session_id": "old", "at": str(i), "kind": kind, "data": data}
               for i, (kind, data) in enumerate([
        ("workflow.chat", {"turn_id": "first", "role": "user", "message": QUESTION}),
        ("workflow.chat", {"turn_id": "click", "role": "user", "message": "Calculate the group"}),
        ("calculation_choice", {"turn_id": "click", "option_turn_id": "first", "chosen": {"rank": 1}, "shown": []}),
        ("workflow.chat", {"turn_id": "click", "role": "assistant", "status": "answered", "message": "First answer"}),
        ("feedback.saved", {"turn_id": "click", "rating": 5}),
        ("workflow.chat", {"turn_id": "second", "role": "user", "message": FOLLOWUP}),
        ("workflow.chat", {"turn_id": "second", "role": "assistant", "status": "answered", "message": "Second answer"}),
        ("feedback.saved", {"turn_id": "second", "rating": 1}),
    ])]
    parsed = _turns(records)
    assert list(parsed) == ["first", "second"]
    assert [turn["turn_index"] for turn in parsed.values()] == [1, 2]
    assert [[f["rating"] for f in t["feedback"]] for t in parsed.values()] == [[5], [1]]


def test_legacy_model_only_captures_still_form_ordered_questions():
    records = [{"id": str(i), "session_id": "old", "kind": "model.call", "data": {
        "stage": stage, "request": {"messages": [{"role": "user", "content": json.dumps({"question": question})}]}}}
        for i, (question, stage) in enumerate([(QUESTION, "route"), (QUESTION, "plan"),
                                               (FOLLOWUP, "inspect"), (FOLLOWUP, "answer")])]
    parsed = _turns(records)
    assert [t["question"] for t in parsed.values()] == [QUESTION, FOLLOWUP]
    assert [len(t["calls"]) for t in parsed.values()] == [2, 2]


async def test_concept_turn_has_no_invented_calculation_plan(settings, database, graph_store, session, tmp_path, monkeypatch):
    database.capture = TrainingCapture(settings.capture_root, owner_of=database.session_owner)
    service = AnalyticsService(settings, database, graph_store, EventBus(database))
    planner = AnalyticsPlanner(settings, service, service.events)
    async def concept(*args):
        return {"status": "answered", "message": "A clique connects every member to every other member.",
                "answer": {"text": "A clique connects every member to every other member.", "sources": []}, "plan": None}
    monkeypatch.setattr(planner, "_plan", concept)
    reply = await planner.plan(session.id, PlanningRequest(message="What is a clique?", inputs={}))
    folder = tmp_path / "concept-review"
    materialize(GraphMineAccounts(settings.data_root), "local", folder)
    index = [json.loads(line) for line in (folder / "sft-index.jsonl").read_text().splitlines()]
    assert {r["capture"]["stage"] for r in index} == {"route", "answer"}
    assert {r["group"] for r in index} == {reply["turn_id"]}
    assert all(r["capture"]["plan"] is None and r["capture"]["answer_source"] == "concept" for r in index)
    from studio_capture_turns import review_calls
    from studio_captures import check_output
    log = settings.capture_root / "users/local/sessions" / f"{session.id}.jsonl"
    for turn_id, turn in _turns([json.loads(line) for line in log.read_text().splitlines()]).items():
        for call in review_calls(turn_id, turn):
            d = call["data"]
            assert check_output(d["stage"], d["output"], d["target_schema"], d["output_schema"]) is None
    await service.close()
