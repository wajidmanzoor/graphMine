"""Exact contract fixtures across native CPU and Python; expand with each batch."""
import random

import pytest

from graphmine import run
from graphmine.graph import Graph


@pytest.mark.parametrize("seed", range(5))
def test_triangle_count_and_components_restore_typed_ids(seed):
    pytest.importorskip("networkx")
    rng = random.Random(seed)
    vertices = [0, "0", 2**62 + 1, "isolate"]
    edges = [(u, v) for i, u in enumerate(vertices[:-1]) for v in vertices[i + 1:-1] if rng.random() < .7]
    graph = Graph.from_edges(edges, vertices=vertices)
    for problem, parameters in [("triangle-counting", {"mode": "enumerate"}), ("connected-components", {})]:
        results = [run(problem, graph, backend=b, parameters=parameters, device="cpu") for b in ("cpp", "networkx")]
        assert results[0]["result"]["count"] == results[1]["result"]["count"]
        def groups(result):
            return {frozenset(g["vertices"]) for g in result["ports"]["groups"]["value"]}
        assert groups(results[0]) == groups(results[1])


@pytest.mark.parametrize("mode,pairs", [("full_transitive_closure", None), ("batch_pairs", [[0, "0"], ["0", 0]])])
def test_reachability_ports_match(mode, pairs):
    pytest.importorskip("networkx")
    graph = Graph.from_edges([(0, "0")], vertices=[0, "0", "isolate"], directed=True)
    parameters = {"query_mode": mode, "query_pairs": pairs}
    native, python = [run("transitive-closure", graph, backend=b, parameters=parameters, device="cpu") for b in ("cpp", "networkx")]
    assert native["ports"]["count"]["value"] == python["ports"]["count"]["value"]
    assert {tuple(row.items()) for row in native["ports"]["pairs"]["value"]} == {tuple(row.items()) for row in python["ports"]["pairs"]["value"]}
