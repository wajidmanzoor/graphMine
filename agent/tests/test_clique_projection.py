"""Display a clique's solver adjacency, retaining the source relationships."""
from copy import deepcopy
from itertools import combinations

import pytest

from graphmine_agent.clique_projection import project, SOURCE_PREVIEW_LIMIT
from graphmine_agent.result_views import focus_graph, result_view
from graphmine_agent.view_actions import ContextRequest, ExpandRequest, PathRequest, expand, merge_context, restore_context, shortest_connection
from graphmine_agent.view_profile import fingerprint
from test_view_overhaul import Service


def reciprocal_clique(n=7):
    return {"graph": {"id": "reciprocal-clique", "directed": False, "allows_self_loops": False, "allows_parallel_edges": True},
            "vertices": [{"id": i, "label": chr(65 + i)} for i in range(n)],
            "edges": [{"id": f"{a}-{b}", "source": a, "target": b, "weight": a + b + 1,
                       "attributes": {"type": "relationship", "note": "source record"}}
                      for pair in combinations(range(n), 2) for a, b in (pair, pair[::-1])]}


def output(n=7):
    return {"problem": "maximal-cliques", "result": {"count": 1, "count_is_exhaustive": True},
            "ports": {"groups": {"type": "vertex_groups", "value": [{"group": 0, "vertices": list(range(n)), "size": n}], "complete": True}}}


def test_seven_node_clique_has_21_connections_and_42_inspectable_records(tmp_path):
    source = reciprocal_clique(); before = deepcopy(source)
    service = Service(tmp_path, output()); service.g = source
    view = result_view(service, "w", "analysis", "groups", expected_revision=1)
    assert view["vertex_count"] == 7 and view["edge_count"] == len(view["edges"]) == 21
    assert view["projection"]["source_relationship_count"] == 42
    assert not view["graph"]["directed"] and not view["graph"]["allows_parallel_edges"]
    assert view["profile_facts"]["witness"]["edges"] == 21
    assert view["profile_facts"]["witness"]["density"] == 1
    assert view["profile_facts"]["input"]["source_relationship_count"] == 42
    assert {v["view"]["degree"] for v in view["vertices"]} == {6}
    assert len(view["selected_edges"]) == 21
    restored = {e["id"]: e for edge in view["edges"] for e in edge["source_relationships"]}
    assert restored == {e["id"]: e for e in source["edges"]}
    assert all("weight" not in edge and edge["source_relationship_count"] == 2 for edge in view["edges"])
    assert view["view_spec"]["provenance"]["input_fingerprint"] == fingerprint(source)
    assert source == before
    # Old cached statistics must not reinstate relationship-record counts.
    path = tmp_path / "step-analysis.views.json"
    manifest = service._read_result(path); manifest["rules_version"] = "2026-11-18.3"
    manifest["ports"]["groups"]["profile"]["witness"]["edges"] = 42
    service._write(path, manifest); old = path.read_bytes()
    assert result_view(service, "w", "analysis", "groups")["profile_facts"]["witness"]["edges"] == 21
    assert path.read_bytes() == old


@pytest.mark.parametrize("problem", ["maximal-cliques", "maximum-clique", "k-cliques"])
def test_focus_and_context_are_simple_but_directed_and_other_multigraphs_are_not(problem):
    source = reciprocal_clique(3); result = output(3); result["problem"] = problem
    focused, _, vertices, edges = focus_graph(source, result, "groups", 0)
    assert vertices == [0, 1, 2] and len(edges) == len(focused["edges"]) == 3
    directed = deepcopy(source); directed["graph"]["directed"] = True
    assert project(directed, problem) is directed
    assert len(focus_graph(directed, result, "groups")[0]["edges"]) == 6
    for other in ["overlapping-communities", "community-detection", "minimum-spanning-tree", "quasi-cliques"]:
        assert project(source, other) is source
    assert project(focused, problem) is focused


def test_typed_ids_self_loops_and_bounded_inspection():
    source = {"graph": {"directed": False}, "vertices": [{"id": v} for v in [0, "0"]],
              "edges": [{"id": i, "source": 0, "target": "0", "type": str(i), "weight": i} for i in range(100)]
                       + [{"id": "loop", "source": 0, "target": 0}]}
    view = project(source, "maximal-cliques")
    assert len(view["edges"]) == 1
    edge = view["edges"][0]
    assert edge["source_relationship_count"] == 100 and edge["source_relationships_truncated"]
    assert edge["source_relationships"] == source["edges"][:SOURCE_PREVIEW_LIMIT]
    assert view["projection"]["dropped_self_loop_count"] == 1
    assert len(source["edges"]) == 101


def test_context_expansion_path_and_legacy_context_ids_keep_projected_connections(tmp_path):
    service = Service(tmp_path, output(3)); service.g = reciprocal_clique(4)
    context = result_view(service, "w", "analysis", "groups", context=True)
    assert context["edge_count"] == context["input_graph"]["edge_count"] == 6
    assert context["input_graph"]["source_relationship_count"] == 12
    extra = expand(service, "w", "analysis", "groups", ExpandRequest(expected_revision=1, vertices=[0, 1, 2], visible=[0, 1, 2]))
    assert len(extra["vertices"]) == 1 and len(extra["edges"]) == 3
    path = shortest_connection(service, "w", "analysis", "groups", PathRequest(expected_revision=1, source=0, target=3))
    assert path["found"] and path["edges"][0]["source_relationship_count"] == 2
    restored = restore_context(service, "w", "analysis", "groups", ContextRequest(expected_revision=1, edges=["3-0", "0-3"]))
    assert len(restored["edges"]) == 1 and restored["edges"][0]["id"] == "0-3"
    merged = merge_context(result_view(service, "w", "analysis", "groups"), restored)
    assert merged["edge_count"] == merged["projection"]["connection_count"] == 4
    assert merged["projection"]["source_relationship_count"] == 8
