"""Real native execution of Primary/Secondary CSV inputs through the planner."""

import asyncio
import json

import pytest

from graphmine_agent.analytics import InputReference, WorkflowRequest
from graphmine_agent.analytics_answers import result_sentence
from graphmine_agent.models import FileRole
from test_analytics_lanes import normal  # noqa: F401
from test_analytics_planning import ReplayPlanner, route, setup  # noqa: F401


PRIMARY = b"source,target\n1,2\n2,3\n3,1\n3,4\n4,5\n5,3\n5,6\n6,7\n7,8\n8,5\n2,6\n"
TRIANGLE = b"source,target\na,b\nb,c\nc,a\n"


def upload(service, session, body, name, content, role, alias):
    file = service.graph_store.ingest(session_id=session, role=role, filename=name, content=content)
    body.inputs[alias] = InputReference(file_id=file.id, role=role.value)
    return file


@pytest.mark.parametrize("problem", ["motif-counting", "subgraph-isomorphism"])
async def test_csv_secondary_runs_against_primary_without_json(normal, problem):
    settings, service, events, session, body = normal
    main = upload(service, session, body, "data.csv", PRIMARY, FileRole.graph, "main")
    upload(service, session, body, "triangle.csv", TRIANGLE, FileRole.query_graph, "pattern")
    body.message = "How many times does this triangle pattern appear in my graph?" if problem == "motif-counting" else "find every match of this pattern"
    planner = ReplayPlanner(settings, service, events, responses=[route(problem)])
    offered = await planner.plan(session, body)
    assert offered["status"] == "options", offered
    option = offered["options"][0]
    picked = body.model_copy(update={"intent": "calculate", "problems": option["problems"],
        "parameters": option["parameters"], "option_id": option["id"], "option_turn_id": offered["turn_id"]})
    ready = await planner.plan(session, picked)
    assert ready["status"] == "ready", ready
    assert ready["plan"]["steps"][0]["input"] == {"input": "main"}
    record = await service.create(session, WorkflowRequest(mode="normal", plan=ready["plan"],
        inputs=body.inputs, planning_turn_id=ready["turn_id"]))
    await asyncio.gather(*list(service.tasks.values()))
    await asyncio.gather(*list(service.answer_tasks))
    assert service.get(record["id"])["status"] == "completed"
    result = service.result(record["id"])["steps"]["answer"]["result"]
    if problem == "motif-counting":
        assert result["ports"]["counts"]["value"] == [{"motif": "triangle", "count": 2}]
        assert result_sentence(result) == "triangle: 2."
    else:
        matches = result["ports"]["matches"]["value"]
        assert {frozenset(row["data_vertex"] for row in match) for match in matches} == {frozenset([1, 2, 3]), frozenset([3, 4, 5])}
        assert result_sentence(result) == "Found 2 matching vertex sets (12 vertex mappings)."
    assert body.inputs["main"].file_id == main.id
    assert service.database.get_file(main.id).role == FileRole.graph


async def test_multiple_motifs_resume_with_selected_files(normal):
    settings, service, events, session, body = normal
    upload(service, session, body, "data.csv", PRIMARY, FileRole.graph, "main")
    upload(service, session, body, "triangle.csv", TRIANGLE, FileRole.motif, "triangle")
    upload(service, session, body, "square.csv", b"source,target\na,b\nb,c\nc,d\nd,a\n", FileRole.query_graph, "square")
    body.intent, body.problems = "calculate", ["motif-counting"]
    planner = ReplayPlanner(settings, service, events, responses=[])
    asked = await planner.plan(session, body)
    assert asked["status"] == "needs_information"
    assert "triangle.csv" in asked["choices"][0] and "square.csv" in asked["choices"][1]
    reply = body.model_copy(update={"intent": None, "problems": [], "message": "Use both motifs",
        "clarification_id": asked["pending_question"]["id"], "clarification_choices": ["choice_1", "choice_2"]})
    ready = await planner.plan(session, reply)
    assert ready["status"] == "ready", ready
    motifs = ready["plan"]["steps"][0]["parameters"]["motifs"]
    assert [g["graph"]["id"] for g in motifs] == ["triangle", "square"]
    assert ready["plan"]["steps"][0]["input"] == {"input": "main"}


async def test_expert_motif_picker_references_are_resolved_before_native_validation(normal):
    settings, service, events, session, body = normal
    upload(service, session, body, "triangle.csv", TRIANGLE, FileRole.query_graph, "pattern")
    plan = {"version": 1, "device": "cpu", "steps": [{"id": "count", "problem": "motif-counting",
        "input": {"input": "main"}, "parameters": {}, "bindings": {"motifs": {"inputs": ["pattern"]}}}]}
    record = await service.create(session, WorkflowRequest(mode="expert", plan=plan, inputs=body.inputs))
    assert record["status"] == "ready"
    assert record["validation"]["plan"]["steps"][0]["parameters"]["motifs"][0]["graph"]["id"] == "triangle"


@pytest.mark.parametrize("problem,parameter", [("temporal-motifs", "temporal_motif"), ("graph-edit-distance", "other_graph")])
async def test_other_pattern_contracts_bind_secondary_automatically(normal, problem, parameter):
    settings, service, events, session, body = normal
    if problem == "temporal-motifs":
        graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
        for i, edge in enumerate(graph["edges"]):
            edge["timestamp"] = i
        upload(service, session, body, "events.json", json.dumps(graph).encode(), FileRole.graph, "main")
        body.parameters = {"maximum_duration_seconds": 10}
    upload(service, session, body, "triangle.csv", TRIANGLE, FileRole.query_graph, "pattern")
    body.intent, body.problems = "calculate", [problem]
    planner = ReplayPlanner(settings, service, events, responses=[])
    ready = await planner.plan(session, body)
    assert ready["status"] == "ready", ready
    step = ready["plan"]["steps"][0]
    if parameter == "temporal_motif":
        assert step["parameters"][parameter]["graph"]["graph"]["id"] == "triangle"
    else:
        assert step["bindings"][parameter] == {"input": "pattern"}
