"""Public GPU subgraph matches against direct permutation enumeration."""
from copy import deepcopy
from itertools import permutations

from graphmine import Budget, Graph, run


IDS = [0, "0", 2**62 + 1, -3, "ν", "last"]
PATH = [(0, 1), (1, 2)]
EDGES = PATH + [(2, 0), (0, 3), (4, 3), (2, 4)]


def graph(ids=IDS, edges=EDGES, colors=None, field="label", directed=False):
    vertices = [{"id": v} for v in ids]
    for v, color in zip(vertices, colors or []):
        v[field] = color
    return Graph({"graph": {"id": "joins", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": vertices,
                  "edges": [{"id": i, "source": ids[u], "target": ids[v]}
                            for i, (u, v) in enumerate(edges)]})


PINS = {"egsm": "de854d589eef9744b01f395f95c03480f791e322", "sgmgpu": "984be6b7920fe2c5e228488ac08c1d166885e468"}


def compare(data, query, field=None, cap=None, backend="egsm", **extra):
    before, pattern = deepcopy(data.to_canonical()), query.to_canonical()
    params = {"query_graph": deepcopy(pattern), **extra}
    if field:
        params["vertex_predicates"] = [{"field": field, "operator": "eq_query"}]
    if cap is not None:
        params["result_limit"] = cap
    row = run("subgraph-isomorphism", data, parameters=params, backend=backend, device="gpu",
              budget=Budget(timeout_seconds=15))
    assert row["backend"]["id"] == backend and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == PINS[backend]
    assert row["quality"] == "exact" and before == data.to_canonical() and pattern == params["query_graph"]
    vertices = pattern["vertices"]
    links = {frozenset((e["source"], e["target"])) for e in before["edges"]}
    expected = []
    for choices in permutations(before["vertices"], len(vertices)):
        if field and any(u[field] != v[field] for u, v in zip(vertices, choices)):
            continue
        image = {u["id"]: v["id"] for u, v in zip(vertices, choices)}
        if all(frozenset((image[e["source"]], image[e["target"]])) in links for e in pattern["edges"]):
            expected.append([{"query_vertex": q, "data_vertex": d} for q, d in image.items()])
    port = row["ports"]["matches"]
    assert port["query_graph_fingerprint"] and port["type"] == "vertex_mappings"
    assert port["value"] == row["result"]["matches"] == expected[:cap]
    assert row["result"]["returned_count"] == len(expected[:cap])
    assert row["complete"] == port["complete"] == row["result"]["complete"] == (expected == expected[:cap])
    return len(expected)
