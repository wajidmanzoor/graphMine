"""Peregrine counts and typed motif instances, including symmetry expansion."""
from copy import deepcopy
from itertools import combinations, permutations

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401

IDS = [0, "0", 2**62 + 1, "λ", -8, "tail", "isolated"]
EDGES = [(0, 1), (0, 2), (1, 2), (1, 3), (2, 3), (2, 4), (3, 4), (4, 5),
         (2, 2), (1, 0), (4, 5), (6, 6)]
PATTERNS = {"wedge": [(0, 1), (1, 2)], "triangle": [(0, 1), (1, 2), (0, 2)],
            "cycle": [(0, 1), (1, 2), (2, 3), (3, 0)],
            "fork": [(1, 0), (2, 1), (1, 3), (3, 4)]}


def record(name, ids, edges, directed=False):
    return {"graph": {"id": name, "directed": directed, "allows_parallel_edges": True,
                      "allows_self_loops": True},
            "vertices": [{"id": v} for v in ids],
            "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -i}
                      for i, (u, v) in enumerate(edges)]}


def execute(data, queries, backend="peregrine", **parameters):
    graph = Graph(data)
    params = {"motifs": queries, **parameters}
    before = deepcopy((graph.to_canonical(), params))
    row = run("motif-counting", graph, backend=backend, device="cpu",
              parameters=params, budget=Budget(timeout_seconds=15))
    assert (graph.to_canonical(), params) == before
    assert row["backend"]["id"] == backend and row["backend"]["runtime"] == "native"
    assert row["backend"]["device"] == "cpu" and not row["backend"]["python_runtime_required"]
    if backend == "peregrine":
        assert row["backend"]["source_commit"] == "0f68f0574280af165951ccda091a33dc6fad1333"
    assert row["complete"] and row["quality"] == "exact"
    return row


def image(mapping, edges, embeddings):
    if embeddings:
        return tuple(mapping)
    return frozenset(frozenset((mapping[u], mapping[v])) for u, v in edges)


@pytest.mark.parametrize("induced", [True, False])
@pytest.mark.parametrize("embeddings", [False, True])
def test_occurrence_identities_and_restored_roles(induced, embeddings):
    data = record("data", IDS, EDGES)
    query_ids = ["0", 0, "β", -13, 2**61]
    queries = [record(name, query_ids[:len({v for pair in edges for v in pair})], edges)
               for name, edges in PATTERNS.items()]
    params = dict(induced=induced, list_instances=True, occurrence_identity=(
        "all_embeddings" if embeddings else "unique_vertex_set_and_mapping_class"))
    row = execute(data, queries, **params)
    counts = row["result"]["count_by_motif"]
    assert counts == execute(data, queries, backend="cpp", **params)["result"]["count_by_motif"]
    assert row["ports"]["counts"]["value"] == [{"motif": name, "count": counts[name]} for name in PATTERNS]
    data_edges = {frozenset((IDS[u], IDS[v])) for u, v in EDGES if u != v}
    for name, edges in PATTERNS.items():
        expected = set()
        k = len({v for pair in edges for v in pair})
        required = {frozenset((u, v)) for u, v in edges}
        for p in permutations(IDS, k):
            actual = {frozenset((u, v)) for u, v in combinations(range(k), 2)
                      if frozenset((p[u], p[v])) in data_edges}
            if required == actual or (not induced and required <= actual):
                expected.add(image(p, edges, embeddings))
        rows = row["ports"]["instances"]["value"][name]
        assert row["result"]["instances_complete_by_motif"][name]
        got = set()
        for mapping in rows:
            values = {v["query_vertex"]: v["data_vertex"] for v in mapping}
            assert set(values) == set(query_ids[:k])
            got.add(image([values[i] for i in query_ids[:k]], edges, embeddings))
        assert got == expected and len(rows) == counts[name] == len(expected)


def test_capped_complete_counts_and_edgeless_graph():
    wedge = record("wedge", IDS[:3], PATTERNS["wedge"])
    graph = record("clique", IDS[:5], list(combinations(range(5), 2)))
    capped = execute(graph, [wedge], occurrence_identity="all_embeddings", list_instances=True,
                     result_limit_per_motif=7)
    assert capped["result"]["count_by_motif"] == {"wedge": 60}
    assert len(capped["ports"]["instances"]["value"]["wedge"]) == 7
    assert not capped["result"]["instances_complete_by_motif"]["wedge"]
    assert execute(graph, [wedge])["result"]["count_by_motif"] == {"wedge": 30}
    assert execute(record("empty", IDS, [(0, 0)]), [wedge])["result"]["count_by_motif"] == {"wedge": 0}
    assert execute(graph, [wedge], induced=True)["result"]["count_by_motif"] == {"wedge": 0}


def test_limits_and_input_validation():
    edge = record("edge", IDS[:2], [(0, 1)])
    graph = record("host", IDS, EDGES)
    assert execute(graph, [edge])["result"]["count_by_motif"]["edge"] == 8
    for data, q in [(graph, record("path", IDS[:6], [(i, i+1) for i in range(5)])),
                    (record("oversize", list(range(49)), [(0, i) for i in range(1, 49)]), edge),
                    (record("directed", IDS, EDGES, True), edge)]:
        with pytest.raises(GraphMineError) as exc:
            execute(data, [q])
        assert exc.value.code == "unsupported_input"
    with pytest.raises(GraphMineError):
        execute(graph, [record("disconnected", IDS[:3], [(0, 1)])])
    with pytest.raises(GraphMineError):
        execute(graph, [edge, edge])
