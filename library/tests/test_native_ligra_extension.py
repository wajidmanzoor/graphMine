"""Compact original Ligra CLI acceptance, including typed IDs and normalization."""
import pytest
from graphmine import Graph, Budget, run, dispatch

@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    native=dispatch.native_library();original=native.request
    def call(value):
        result=original(value)
        if value.get("command")=="run":
            key=result["problem"]+":"+result["backend"]["id"]
            counts=request.session.native_observed_problems
            counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,"request",call)

@pytest.mark.parametrize("empty",[False,True])
def test_original_triangle_count(empty):
    ids=[] if empty else [0,"0",2**62+1,"isolate"]
    edges=[] if empty else [(0,"0"),("0",2**62+1),(2**62+1,0),(0,0),(0,"0")]
    graph=Graph({"graph":{"id":"ligra-smoke","directed":False,"allows_self_loops":True,"allows_parallel_edges":True},
        "vertices":[{"id":v} for v in ids],"edges":[{"id":i,"source":u,"target":v} for i,(u,v) in enumerate(edges)]})
    result=run("triangle-counting",graph,backend="ligra",device="cpu",budget=Budget(timeout_seconds=10))
    assert result["backend"]["source_commit"]=="8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"
    assert result["backend"]["id"]=="ligra" and result["backend"]["runtime"]=="native"
    assert result["result"]["count"]==(0 if empty else 1)
    assert result["ports"]["count"]["complete"] is True


def run_bfs(graph, sources, **options):
    before = graph.to_canonical()
    row = run("breadth-first-search", graph, backend="ligra", device="cpu",
              parameters={"sources": sources, **options}, budget=Budget(timeout_seconds=10))
    assert graph.to_canonical() == before and row["complete"]
    assert row["backend"]["id"] == "ligra" and row["backend"]["device"] == "cpu"
    assert row["backend"]["source_commit"] == "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"
    assert row["quality"] == "exact" and row["ports"]["distances"]["complete"]
    return row["ports"]["distances"]["value"]


def test_bfs_direction_switch_and_parent_chains():
    import networkx as nx

    ids = [0, "0", 2**62+1, -1, "é", *range(5, 27), "isolated"]
    # A narrow start below m/20 followed by a dense layer exercises both
    # Ligra edgeMap modes. Include parallel arcs, equal paths and a cycle.
    edges = [(0, 1), (0, 1), (1, 1)] + [(1, u) for u in range(2, 12)]
    edges += [(u, v) for u in range(2, 12) for v in range(12, 25)]
    edges += [(12, 25), (15, 25), (25, 26), (26, 2)]
    graph = Graph({"graph": {"id": "ligra-bfs", "directed": True, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -3}
                             for i, (u, v) in enumerate(edges)]})
    reference = nx.DiGraph()
    reference.add_nodes_from(ids)
    reference.add_edges_from((ids[u], ids[v]) for u, v in edges)
    origins = [0, ids[12], "isolated"]
    rows = run_bfs(graph, origins)
    assert len(rows) == len(ids) * len(origins)
    for source in origins:
        expected = nx.single_source_shortest_path_length(reference, source)
        entries = [r for r in rows if r["source"] == source]
        assert {r["vertex"]: r["distance"] for r in entries} == {v: expected.get(v) for v in ids}
        for r in entries:
            if not r["distance"]:
                assert r["predecessor"] is None
            else:
                assert reference.has_edge(r["predecessor"], r["vertex"])
                assert expected[r["predecessor"]] + 1 == r["distance"]


def test_bfs_nearest_tie_depth_and_empty_arcs():
    ids = [0, "0", 2**62+1, "branch", "leaf", "isolated"]
    graph = Graph.from_edges([(0, ids[2]), ("0", ids[2]), (ids[2], "branch"), ("branch", "leaf")],
                             vertices=ids, directed=False)
    rows = run_bfs(graph, ["0", 0], source_mode="nearest_source", depth_limit=2, return_predecessors=False)
    assert all("predecessor" not in r for r in rows)
    assert {r["vertex"]: (r["source"], r["distance"]) for r in rows} == {
        0: (0, 0), "0": ("0", 0), ids[2]: ("0", 1), "branch": ("0", 2),
        "leaf": (None, None), "isolated": (None, None)}
    empty = Graph.from_edges([], vertices=ids)
    rows = run_bfs(empty, [ids[2]])
    assert [r["distance"] for r in rows] == [None, None, 0, None, None, None]
