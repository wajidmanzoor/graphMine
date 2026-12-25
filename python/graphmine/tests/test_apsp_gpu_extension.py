"""Original APSP_GPU through the public API and the isolated wheel."""
from copy import deepcopy
import os

import networkx as nx
import pytest

from graphmine import run
from graphmine.exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from graphmine.graph import Graph
from graphmine.registry import reference_algorithm

PROBLEM = "many-source-shortest-paths"
GPU = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_APSP_GPU") != "1",
                         reason="External APSP_GPU and CUDA PyTorch required")


def execute(value, **parameters):
    before = deepcopy(value)
    result = run(PROBLEM, value, backend="apsp-gpu", device="gpu", parameters=parameters)
    assert value == before
    assert result["quality"] == "exact" and result["ports"]["distances"]["complete"]
    backend = result["backend"]
    assert backend["runtime"] == "python" and backend["device"] == "gpu" and backend["id"] == "apsp-gpu"
    assert backend["source_commit"] == "92935ab3a16c59dccb948da8f198381881793e19"
    assert backend["source_sha256"] == "7d39ed076f845fe794e7dee526eee94f1b3981490babcb6e62b464f193dd3eda"
    assert result["diagnostics"]["solver"] == "APSP_GPU.FW_GPU"
    assert result["diagnostics"]["device"].startswith("cuda:")
    return result["ports"]["distances"]["value"]


@GPU
def test_paths_against_networkx():
    ids = [0, "0", 2**62 + 1, "é", -8, "isolate"]
    edges = [(0, "0", 0), ("0", 0, 0), ("0", ids[2], 7), (0, ids[2], 9),
             (ids[2], "é", 2), ("é", -8, 4)]
    data = Graph.from_edges(edges, vertices=ids, directed=True).to_canonical()
    data["graph"].update(allows_parallel_edges=True, allows_self_loops=True)
    data["edges"].extend([dict(id="short", source="0", target=ids[2], weight=3),
                          dict(id="loop", source=0, target=0, weight=5)])
    graph = nx.MultiDiGraph()
    graph.add_nodes_from(ids)
    graph.add_weighted_edges_from(edges + [("0", ids[2], 3), (0, 0, 5)])
    expected = dict(nx.all_pairs_dijkstra_path_length(graph))
    rows = execute(data)
    assert len(rows) == len(ids) ** 2
    assert {(x["source"], x["target"]): x["distance"] for x in rows} == {
        (u, v): expected[u].get(v) for u in ids for v in ids}


@GPU
def test_undirected_selection_and_cost_limits():
    value = Graph.from_edges([(0, "0", 1.25), ("0", "end", 7)]).to_canonical()
    assert execute(value, weight_mode="unweighted", origins=["end", "end"], destinations=[0, "end"]) == [
        {"source": "end", "target": 0, "distance": 2},
        {"source": "end", "target": "end", "distance": 0}]
    with pytest.raises(UnsupportedProblem):
        execute(value)
    with pytest.raises(UnsupportedProblem):
        execute(value, weight_policy="allow_negative")
    with pytest.raises(UnsupportedProblem):
        execute(Graph.from_edges([(1, 2, 2**52)]).to_canonical())


def test_explicit_only_and_external_source_guard(monkeypatch, tmp_path):
    assert reference_algorithm(PROBLEM).backend == "networkx"
    value = Graph.from_edges([(1, 2)]).to_canonical()
    with pytest.raises(GraphMineError, match="device policy"):
        run(PROBLEM, value, backend="apsp-gpu", device="cpu")
    external = tmp_path / "apsp.py"
    monkeypatch.setenv("GRAPHMINE_APSP_GPU_SOURCE", str(external))
    with pytest.raises(BackendUnavailable, match="pinned external"):
        execute(value)
    external.write_text("raise AssertionError('must never be executed')\n")
    with pytest.raises(BackendUnavailable, match="differs"):
        execute(value)
