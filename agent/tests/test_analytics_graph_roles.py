"""Pattern selection uses owned snapshots, never model-authored graph JSON."""

import pytest

from graphmine_agent.analytics import AnalyticsError
from graphmine_agent.analytics_answers import build_facts, result_sentence
from graphmine_agent.analytics_clarification import Clarifications, detect_gap
from graphmine_agent.analytics_choice_capture import display_snapshot
from graphmine_agent.analytics_graph_roles import graph_binding, resolve_pattern_bindings, secondary_inputs
from graphmine_agent.analytics_lanes import AnalyticsLanes
from graphmine_agent.analytics_planning import PlanningRequest


def graph(name):
    return {"graph": {"id": name, "directed": False, "allows_self_loops": False, "allows_parallel_edges": False},
            "vertices": [{"id": v} for v in "abc"],
            "edges": [{"id": i, "source": a, "target": b} for i, (a, b) in enumerate([("a", "b"), ("b", "c"), ("c", "a")])]}


def inputs(*names):
    return {"main": {"kind": "graph", "data": graph("data"), "role": "graph", "filename": "data.csv"},
            **{name: {"kind": "graph", "data": graph(name), "role": "query_graph", "filename": name + ".csv"} for name in names}}


def card(parameter):
    return {"id": "test-pattern", "input_kind": "graph", "parameters": {
        parameter: {"kind": "array" if parameter == "motifs" else "object", "required": True, "default": None}},
        "requirements": {"needs": []}}


def plan(parameter, reference):
    return {"version": 1, "device": "cpu", "steps": [{"id": "count", "problem": "motif-counting",
        "input": {"input": "main"}, "parameters": {}, "bindings": {parameter: reference}}]}


@pytest.mark.parametrize("parameter", ["motifs", "temporal_motif", "query_graph", "other_graph"])
def test_one_secondary_is_available_without_a_question(parameter):
    sources = inputs("triangle")
    assert secondary_inputs(sources, "main") == ["triangle"]
    assert detect_gap(card(parameter), sources, {}, "main", []) is None
    assert AnalyticsLanes._profiles(sources)["main"]["secondary_graph_available"]


@pytest.mark.parametrize("parameter", ["motifs", "temporal_motif", "query_graph", "other_graph"])
def test_multiple_secondary_graphs_ask_by_filename(parameter):
    gap = detect_gap(card(parameter), inputs("triangle", "square"), {}, "main", [])
    assert "Secondary" in gap["message"]
    assert [row["filename"] for row in gap["choices"] if row["action"] == "binding"] == ["triangle.csv", "square.csv"]
    assert gap["multi_select"] == (parameter == "motifs")


@pytest.mark.parametrize("parameter", ["motifs", "temporal_motif", "query_graph", "other_graph"])
def test_missing_pattern_asks_for_secondary(parameter):
    assert "Secondary" in detect_gap(card(parameter), inputs(), {}, "main", [])["message"]


def test_primary_graphs_are_not_implicitly_patterns():
    sources = inputs("another_data_graph")
    sources["another_data_graph"]["role"] = "graph"
    assert secondary_inputs(sources, "main") == []
    assert not AnalyticsLanes._profiles(sources)["main"]["secondary_graph_available"]


def test_duplicate_filenames_have_distinct_selection_labels():
    sources = inputs("first", "second")
    sources["first"]["filename"] = sources["second"]["filename"] = "triangle.csv"
    gap = detect_gap(card("motifs"), sources, {}, "main", [])
    labels = [row["label"] for row in gap["choices"] if row["action"] == "binding"]
    assert len(set(labels)) == 2
    assert all("triangle.csv" in label for label in labels)


def test_motifs_each_become_one_array_entry_preserving_graph_ids():
    sources = inputs("triangle", "square")
    original = plan("motifs", graph_binding("motifs", ["triangle", "square"]))
    result = resolve_pattern_bindings(original, sources)
    assert [g["graph"]["id"] for g in result["steps"][0]["parameters"]["motifs"]] == ["triangle", "square"]
    assert result["steps"][0]["bindings"] == {}
    assert original["steps"][0]["parameters"] == {}
    result["steps"][0]["parameters"]["motifs"][0]["vertices"].clear()
    assert sources["triangle"]["data"]["vertices"]


def test_temporal_motif_uses_native_graph_wrapper():
    sources = inputs("triangle")
    result = resolve_pattern_bindings(plan("temporal_motif", {"input": "triangle"}), sources)
    assert result["steps"][0]["parameters"]["temporal_motif"] == {"graph": sources["triangle"]["data"]}


@pytest.mark.parametrize("reference", [{"inputs": []}, {"inputs": ["triangle", "triangle"]},
    {"input": "missing"}, {"inputs": "triangle"}, {"inputs": [7]}, {"input": "triangle", "extra": True}])
def test_invalid_pattern_references_are_rejected(reference):
    with pytest.raises(AnalyticsError):
        resolve_pattern_bindings(plan("motifs", reference), inputs("triangle"))


def test_json_fallback_is_preserved_and_conflicts_are_rejected():
    original = plan("motifs", {"input": "triangle"})
    original["steps"][0]["parameters"]["motifs"] = [graph("literal")]
    with pytest.raises(AnalyticsError, match="literal and a binding"):
        resolve_pattern_bindings(original, inputs("triangle"))
    original["steps"][0]["bindings"] = {}
    assert resolve_pattern_bindings(original, inputs("triangle")) == original


async def test_multi_motif_clarification_validates_choice_ids():
    pending = detect_gap(card("motifs"), inputs("triangle", "square"), {}, "main", [])
    body = PlanningRequest(message="Use both", inputs={}, clarification_choices=["choice_1", "choice_2"])
    choice = await Clarifications()._answer_choice(body, pending, inputs("triangle", "square"))
    assert choice == {"action": "binding", "aliases": ["triangle", "square"]}
    body.clarification_choices.append("unknown")
    with pytest.raises(ValueError, match="offered Secondary"):
        await Clarifications()._answer_choice(body, pending, inputs("triangle", "square"))


def test_chat_reports_each_motif_count_including_zero():
    result = {"problem": "motif-counting", "ports": {"counts": {"type": "table", "value": [
        {"motif": "triangle", "count": 2}, {"motif": "square", "count": 0}]}}}
    assert result_sentence(result) == "triangle: 2; square: 0."
    facts = build_facts({"steps": {"count": {"status": "completed", "result": result}}}, {}, {})
    assert "triangle: 2; square: 0" in facts[0]["statement"]
    assert "returned 2 counts" not in facts[0]["statement"].lower()
    assert display_snapshot({"facts": facts}, {"steps": [{"problem": "motif-counting"}]})["text"] == "triangle: 2; square: 0."
