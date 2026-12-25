"""Cross-family coverage of uploads, role isolation, planning and native execution."""

import asyncio
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from graphmine_agent.analytics import AnalyticsError, InputReference, WorkflowRequest
from graphmine_agent.analytics_clarification import detect_gap
from graphmine_agent.analytics_context import matched_entities
from graphmine_agent.analytics_eligibility import eligible, input_profile, requested_preferences
from graphmine_agent.analytics_graph_roles import GRAPH_ARGUMENTS
from graphmine_agent.analytics_input_time import normalize_input_time
from graphmine_agent.analytics_lane_choices import lookup_choices
from graphmine_agent.analytics_options import candidate_menu
from graphmine_agent.api import create_app
from graphmine_agent.graph_store import UploadError
from graphmine_agent.models import FileRole
from test_analytics_lanes import normal, SelectLane  # noqa: F401
from test_analytics_planning import ReplayPlanner, setup  # noqa: F401


def add_input(service, session, body, data, *, alias, kind="graph", role=FileRole.graph):
    file = service.graph_store.ingest(session_id=session, role=role,
        filename=f"{alias}.json", content=json.dumps(data).encode(), input_kind=kind)
    body.inputs[alias] = InputReference(file_id=file.id, kind=kind,
        role=role.value if kind == "graph" else None)
    return file


async def execute(normal, problem, parameters):
    settings, service, events, session, body = normal
    body.intent, body.problems, body.parameters = "calculate", [problem], parameters
    planner = ReplayPlanner(settings, service, events, responses=[])
    ready = await planner.plan(session, body)
    assert ready["status"] == "ready", ready
    assert ready["plan"]["steps"][0]["input"] == {"input": "main"}
    record = await service.create(session, WorkflowRequest(mode="normal", plan=ready["plan"],
        inputs=body.inputs, planning_turn_id=ready["turn_id"]))
    await asyncio.gather(*list(service.tasks.values()))
    await asyncio.gather(*list(service.answer_tasks))
    assert service.get(record["id"])["status"] == "completed", service.get(record["id"]).get("error")
    return service.result(record["id"])["steps"]["answer"]["result"]


@pytest.mark.parametrize("problem,parameters", [
    ("breadth-first-search", {"sources": [0]}),
    ("single-source-shortest-paths", {"source": 0}),
    ("many-source-shortest-paths", {"origins": [0], "destinations": [2]}),
    ("pagerank", {}), ("personalized-pagerank", {"seed_vertices": [0]}),
    ("degree-centrality", {}), ("betweenness-centrality", {}),
    ("connected-components", {}), ("spanning-tree-forest", {}),
    ("k-core", {}), ("k-truss", {}), ("triangle-counting", {}),
    ("maximal-cliques", {}), ("maximum-clique", {}), ("k-cliques", {"k": 3}),
    ("community-detection", {}), ("graphlet-counting", {"graphlet_sizes": [3]}),
    ("random-walks", {"start_vertices": [0], "length": 3}),
    ("neighborhood-sampling", {"seeds": [0], "fanouts": [2]}),
    ("induced-subgraph", {"mode": "induced", "vertices_or_seeds": [0, 1]}),
    ("max-flow-min-cut", {"source": 0, "sink": 2, "capacity_mode": "unit_capacity"}),
    ("dynamic-triangle-counting", {"updates": [{"kind": "delete_edge", "source": 0, "target": 1}]}),
])
async def test_single_graph_families_keep_primary_with_secondary_present(normal, problem, parameters):
    _, service, _, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    add_input(service, session, body, graph, alias="main")
    # Same IDs would previously introduce a second entity or lookup candidate.
    add_input(service, session, body, graph, alias="pattern", role=FileRole.query_graph)
    await execute(normal, problem, parameters)


@pytest.mark.parametrize("problem", ["graph-edit-distance", "maximum-common-subgraph", "network-alignment"])
async def test_all_comparison_algorithms_execute_secondary_binding(normal, problem):
    _, service, _, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    add_input(service, session, body, graph, alias="main")
    add_input(service, session, body, graph, alias="comparison", role=FileRole.query_graph)
    result = await execute(normal, problem, {})
    assert result["problem"] == problem


async def test_routing_keeps_roles_and_ignores_secondary_entities_and_weights(normal):
    settings, service, events, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    add_input(service, session, body, graph, alias="main")
    for edge in graph["edges"]:
        edge["weight"] = 2
    add_input(service, session, body, graph, alias="pattern", role=FileRole.query_graph)
    body.message = "Find paths from vertex 0."
    inputs = await service.load_inputs(session, body.inputs)
    entities = matched_entities(body.message, inputs)
    assert [row["input"] for row in entities] == ["main"]
    cards = (await service.capabilities())["problems"]
    choices = lookup_choices(inputs, cards, entities, body.message, "cpu")
    assert choices and all(row["plan"]["steps"][0]["input"] == {"input": "main"} for row in choices)
    planner = SelectLane(settings, service, events, select=lambda _: {
        "intent": "needs_information", "message": "Which calculation?", "choices": []})
    await planner.plan(session, body)
    payload = planner.calls[0]
    assert payload["inputs"]["main"]["role"] == "graph"
    assert payload["inputs"]["pattern"]["role"] == "query_graph"
    assert payload["inputs"]["pattern"]["filename"] == "pattern.json"
    removed = {row["problem"] for row in payload["removed_problems"]}
    assert "spectral-sparsification" in removed  # Secondary weights cannot qualify the Primary.


async def test_missing_primary_never_offers_secondary_as_data(normal):
    _, service, _, session, body = normal
    inputs = await service.load_inputs(session, body.inputs)
    inputs["main"]["role"] = "query_graph"
    card = next(c for c in (await service.capabilities())["problems"] if c["id"] == "triangle-counting")
    missing = detect_gap(card, inputs, {}, None, [])
    assert missing["kind"] == "input"
    assert not any(choice["action"] == "input" for choice in missing["choices"])


async def test_induced_subgraph_missing_vertices_offers_primary_vertex_picker(normal):
    _, service, _, session, body = normal
    inputs = await service.load_inputs(session, body.inputs)
    inputs["pattern"] = {**inputs["main"], "role": "query_graph"}
    card = next(c for c in (await service.capabilities())["problems"] if c["id"] == "induced-subgraph")
    missing = detect_gap(card, inputs, {"mode": "induced"}, "main", [])
    assert missing["parameter"] == "vertices_or_seeds"
    assert len(missing["choices"]) == 3
    assert all(row["action"] == "vertex" and row["alias"] == "main" for row in missing["choices"])


async def test_every_catalog_contract_excludes_secondary_as_its_main_input(normal):
    _, service, _, session, body = normal
    inputs = await service.load_inputs(session, body.inputs)
    profile = input_profile({**inputs["main"], "role": "query_graph"})
    for card in (await service.capabilities())["problems"]:
        assert not eligible(card, profile)[0], card["id"]


async def test_literal_pattern_fallback_can_offer_calculations_without_secondary(normal):
    _, service, _, session, body = normal
    inputs = await service.load_inputs(session, body.inputs)
    cards = (await service.capabilities())["problems"]
    profiles = {key: input_profile(row) for key, row in inputs.items()}
    for card in cards:
        for parameter in GRAPH_ARGUMENTS & card["parameters"].keys():
            profile = deepcopy(profiles)
            profile["main"]["timestamps_complete"] = True
            graph = inputs["main"]["data"]
            value = [graph] if parameter == "motifs" else {"graph": graph} if parameter == "temporal_motif" else graph
            assert candidate_menu([card], profile, "", selected=[card["id"]], supplied={parameter: value})


@pytest.mark.parametrize("problem,parameters", [
    ("pagerank", {"weight_mode": "edge_weight"}),
    ("community-detection", {"weight_mode": "edge_weight"}),
    ("random-walks", {"walk_model": "weighted", "start_vertices": [0], "length": 2}),
])
async def test_explicit_weight_modes_offer_primary_attribute_promotion(normal, problem, parameters):
    settings, service, events, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    for edge in graph["edges"]:
        edge["attributes"] = {"cost": 2}
    main = add_input(service, session, body, graph, alias="main")
    body.message, body.intent, body.problems, body.parameters = "Run this calculation", "calculate", [problem], parameters
    planner = ReplayPlanner(settings, service, events, responses=[])
    asked = await planner.plan(session, body)
    assert asked["status"] == "needs_information", asked
    assert "Use cost as the weight." in asked["choices"]
    reply = body.model_copy(update={"intent": None, "problems": [], "parameters": {},
        "message": "Use cost as the weight."})
    ready = await planner.plan(session, reply)
    assert ready["status"] == "ready", ready
    alias = ready["plan"]["steps"][0]["input"]["input"]
    prepared = service.graph_store.read_graph(ready["inputs"][alias]["file_id"], session)
    assert all(edge["weight"] == 2 for edge in prepared["edges"])
    assert service.graph_store.read_graph(main.id, session) == graph


def test_explicit_unweighted_mode_overrides_original_question_preference():
    requested = requested_preferences("Use weighted connections", {"weight_mode": "unweighted"})
    assert requested["unweighted"] and not requested["weighted"]


def structured_inputs(graph):
    return {
        "feature_vectors": {"dataset_id": "points", "dimension": 2,
            "vectors": [{"id": 0, "values": [0, 0]}, {"id": 1, "values": [1, 0]}, {"id": 2, "values": [0, 1]}]},
        "hypergraph": {"graph": {"id": "hyper"}, "vertices": [{"id": 0}, {"id": 1}, {"id": 2}],
            "hyperedges": [{"id": 0, "vertices": [0, 1]}, {"id": 1, "vertices": [1, 2]}]},
        "graph_collection": {"dataset_id": "transactions", "graphs": [graph]},
    }


@pytest.mark.parametrize("kind,problem,parameters", [
    ("feature_vectors", "knn-graph", {"k": 1}),
    ("hypergraph", "hypergraph-partitioning", {"num_parts": 2}),
    ("graph_collection", "frequent-subgraphs", {"minimum_support_fraction": 1, "maximum_edges": 2}),
])
async def test_typed_upload_families_execute_and_prefer_active_main(normal, kind, problem, parameters):
    _, service, _, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    data = structured_inputs(graph)[kind]
    body.inputs.clear()
    add_input(service, session, body, data, alias="previous", kind=kind, role=FileRole.attachment)
    active = add_input(service, session, body, data, alias="main", kind=kind, role=FileRole.attachment)
    assert service.database.get_file(active.id).provenance["kind"] == kind
    with pytest.raises(AnalyticsError, match="saved input kind"):
        await service.load_inputs(session, {"main": InputReference(file_id=active.id)})
    await execute(normal, problem, parameters)


@pytest.mark.parametrize("kind", ["feature_vectors", "hypergraph", "graph_collection"])
def test_typed_upload_api_persists_kind_and_rejects_wrong_shapes(settings, triangle_graph, kind):
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-secret"}
        session = client.post("/api/sessions", headers=headers, json={"domain_id": "general"}).json()["id"]
        path = f"/api/sessions/{session}/files"
        data = {"role": "attachment", "input_kind": kind}
        invalid = client.post(path, headers=headers, data=data, files={"file": ("invalid.json", b"{}")})
        assert invalid.status_code == 422, invalid.text
        assert client.get(path, headers=headers).json() == []
        value = structured_inputs(json.loads(triangle_graph))[kind]
        saved = client.post(path, headers=headers, data=data, files={"file": ("input.json", json.dumps(value).encode())})
        assert saved.status_code == 201, saved.text
        assert client.get(path, headers=headers).json()[0]["provenance"]["kind"] == kind


def test_secondary_role_cannot_disguise_a_non_graph_upload(graph_store, session):
    with pytest.raises(UploadError, match="role"):
        graph_store.ingest(session_id=session.id, role=FileRole.query_graph, filename="vectors.json",
            content=b"{}", input_kind="feature_vectors")


@pytest.mark.parametrize("duration,expected", [(0.5, 1), (0.4, 0)])
async def test_temporal_motif_execution_respects_declared_milliseconds(normal, duration, expected):
    _, service, _, session, body = normal
    graph = service.graph_store.read_graph(body.inputs["main"].file_id, session)
    graph["graph"].update(directed=True, attributes={"timestamp_unit": "milliseconds"})
    graph["edges"] = [{"id": 0, "source": 0, "target": 1, "timestamp": 1000},
                      {"id": 1, "source": 1, "target": 2, "timestamp": 1500}]
    main = add_input(service, session, body, graph, alias="main")
    pattern = deepcopy(graph)
    for edge in pattern["edges"]:
        edge.pop("timestamp")
    add_input(service, session, body, pattern, alias="pattern", role=FileRole.query_graph)
    result = await execute(normal, "temporal-motifs", {"maximum_duration_seconds": duration})
    assert result["result"]["occurrence_count"] == expected
    assert service.graph_store.read_graph(main.id, session) == graph


@pytest.mark.parametrize("value,expected", [
    (-1, "1969-12-31T23:59:59.999Z"),
    (1501, "1970-01-01T00:00:01.501Z"),
    (253402300799999, "9999-12-31T23:59:59.999Z"),
])
def test_millisecond_normalization_preserves_precision_and_is_idempotent(value, expected):
    graph = {"graph": {"attributes": {"timestamp_unit": "milliseconds"}}, "edges": [{"timestamp": value}]}
    data = {"graphs": [graph]}
    normalize_input_time(data, "graph_collection")
    normalize_input_time(data, "graph_collection")
    assert graph["edges"][0]["timestamp"] == expected


def test_seconds_are_not_guessed_to_be_milliseconds_and_out_of_range_is_actionable():
    graph = {"graph": {}, "edges": [{"timestamp": 1234567890123}]}
    normalize_input_time(graph, "graph")
    assert graph["edges"][0]["timestamp"] == 1234567890123
    graph["graph"]["attributes"] = {"timestamp_unit": "milliseconds"}
    graph["edges"][0]["timestamp"] = 2**63 - 1
    with pytest.raises(AnalyticsError, match="RFC 3339"):
        normalize_input_time(graph, "graph")
