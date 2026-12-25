"""Small maximum-cut witnesses for both unmodified MQLib methods."""
from itertools import product

import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

IDS = [0, "0", 2**62 + 1, "isolate"]
EDGES = [(0, 1, 2), (1, 0, 3), (1, 2, 4), (0, 2, -2), (0, 0, 9000)]


@pytest.fixture(autouse=True)
def record(request, monkeypatch):
    native = dispatch.native_library()
    original = native.request

    def observe(command):
        result = original(command)
        if command.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result

    monkeypatch.setattr(native, "request", observe)


def graph(edges=EDGES, directed=False):
    return Graph({"graph": {"id": "maxcut", "directed": directed, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


@pytest.mark.parametrize("method", ["one_exchange", "burer2002"])
def test_cut_partition_and_recomputed_signed_weight(method):
    g = graph()
    before = g.to_canonical()
    result = run("maximum-cut", g, backend="mqlib", device="cpu",
                 parameters={"method": method, "seed": 17}, budget=Budget(timeout_seconds=5))
    assert result["backend"]["source_commit"] == "585496274af5abb0849d0d47e135496b4688680b"
    assert result["backend"]["id"] == "mqlib" and result["quality"] == "approximate"
    assert result["complete"] and not result["diagnostics"]["optimality_certified"]
    assert g.to_canonical() == before
    groups = result["ports"]["groups"]["value"]
    assert [r["group"] for r in groups] == [0, 1]
    a, b = (set(r["vertices"]) for r in groups)
    assert a.isdisjoint(b) and a | b == set(IDS)
    assert sum(len(r["vertices"]) for r in groups) == len(IDS)

    def score(bits):
        return sum(w for u, v, w in EDGES if bits[u] != bits[v])

    best = max(score(bits) for bits in product([0, 1], repeat=len(IDS)))
    witness = score([v in a for v in IDS])
    # This signed path with a negative closing chord has a unique optimum up to
    # side permutation and the isolate. No general optimality claim follows.
    assert result["ports"]["value"]["value"] == result["result"]["value"] == witness == best == 9


def test_empty_edge_set_and_rejected_modes():
    answer = run("maximum-cut", graph([]), backend="mqlib", budget=Budget(timeout_seconds=5))
    assert answer["result"]["value"] == 0 and answer["parameters"]["method"] == "one_exchange"
    for g, args in [(graph(), {"method": "randomized"}), (graph([]), {"method": "burer2002"}),
                    (graph([(0, 1, .5)]), {}), (graph(directed=True), {}), (graph(), {"seed": 2**32})]:
        with pytest.raises(GraphMineError):
            run("maximum-cut", g, backend="mqlib", parameters=args)
    with pytest.raises(GraphMineError):
        run("maximum-cut", graph(), backend="networkx", parameters={"method": "burer2002"})
    with pytest.raises(GraphMineError) as error:
        run("maximum-cut", graph(), backend="mqlib", budget=Budget(max_candidates=1))
    assert error.value.code == "resource_limit"
