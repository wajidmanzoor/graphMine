"""Tiny public-API acceptance for the original GAPBS R-MAT generator."""
import pytest
from graphmine import Graph, run, dispatch
from graphmine.exceptions import GraphMineError


@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    native = dispatch.native_library()
    original = native.request

    def call(value):
        result = original(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result

    monkeypatch.setattr(native, "request", call)


def generate(**overrides):
    graph = Graph({"graph": {"id": "unused", "directed": False,
        "allows_self_loops": False, "allows_parallel_edges": False},
        "vertices": [{"id": "unused-input-id"}], "edges": []})
    parameters = dict(model="rmat", n=8, rmat_edge_factor=4, seed=27491095)
    parameters.update(overrides)
    return run("graph-generators", graph, backend="gapbs", device="cpu",
               parameters=parameters)


def test_original_draws_replay_and_canonical_simple_policy():
    raw = generate(rmat_edge_policy="preserve", directed=True)
    assert raw["backend"]["source_commit"] == "941462c7c42e786e4e006a9211b0576ef78d23f7"
    assert raw["backend"]["runtime"] == "native"
    graph = raw["ports"]["graph"]["value"]
    assert graph["vertices"] == [{"id": i} for i in range(8)]
    assert len(graph["edges"]) == 32
    assert graph == generate(rmat_edge_policy="preserve", directed=True)["ports"]["graph"]["value"]
    draws = [(e["source"], e["target"]) for e in graph["edges"]]
    assert all(0 <= u < 8 and 0 <= v < 8 for u, v in draws)
    simple = generate()["ports"]["graph"]["value"]
    assert {(e["source"], e["target"]) for e in simple["edges"]} == {
        tuple(sorted((u, v))) for u, v in draws if u != v}
    assert len(simple["edges"]) == len({(e["source"], e["target"]) for e in simple["edges"]})
    assert not simple["graph"]["allows_parallel_edges"]
    assert not simple["graph"]["allows_self_loops"]


def test_fixed_upstream_settings_are_explicit():
    for params in ({"seed": 0}, {"n": 7}, {"rmat_scramble": False},
                   {"rmat_probabilities": [.25, .25, .25, .25]},
                   {"model": "erdos_renyi"}, {"rmat_edge_factor": 0}):
        with pytest.raises(GraphMineError):
            generate(**params)


def fixed(n=8, m=10, directed=False, **extra):
    params = dict(model="erdos_renyi_gnm", n=n, gnm_edges=m, directed=directed, seed=27491095)
    params.update(extra)
    return run("graph-generators", Graph.from_edges([], vertices=["ignored"]), device="cpu",
               backend="gapbs", parameters=params)


@pytest.mark.parametrize("n,m,directed", [
    (2, 0, False), (8, 10, False), (8, 56, True), (128, 8128, False), (4096, 8192, True),
])
def test_uniform_stream_normalization(n, m, directed):
    import numpy as np
    row = fixed(n, m, directed)
    graph = row["ports"]["graph"]["value"]
    assert row["result"]["graph"] == graph and row["quality"] == "stochastic"
    assert graph["vertices"] == [{"id": i} for i in range(n)]
    assert graph["graph"]["directed"] == directed
    assert not graph["graph"]["allows_self_loops"] and not graph["graph"]["allows_parallel_edges"]
    assert [e["id"] for e in graph["edges"]] == list(range(m))
    actual = [(e["source"], e["target"]) for e in graph["edges"]]
    diag = row["diagnostics"]
    assert diag["solver"] == "GAPBS::Generator::GenerateEL(true)"
    draws = n * ((24 * m + 64 + n - 1) // n)
    assert diag["drawn_edges"] == draws and diag["emitted_edges"] == m
    # This size range fits in a single upstream block. Replay the independent
    # MT19937 words with NumPy. Each power-of-two endpoint uses the low bits.
    words = np.random.RandomState(27491095).randint(0, 2**32, (draws, 2), dtype=np.uint32)
    pairs = {}
    inspected = 0
    for a, b in words:
        if len(pairs) == m:
            break
        inspected += 1
        u, v = int(a) % n, int(b) % n
        if u != v:
            pairs.setdefault((u, v) if directed else (min(u, v), max(u, v)))
    # Either C++ argument evaluation order is legal for Edge(draw(), draw()).
    assert actual == list(pairs) or (directed and actual == [(v, u) for u, v in pairs])
    assert diag["inspected_draws"] == inspected


def test_fixed_edge_rejections_and_budget():
    from graphmine import Budget
    for change in ({"m": 29}, {"m": -1}, {"n": 7}, {"m": None}, {"seed": 0},
                   {"n": 8192}, {"n": 256, "m": 8193}, {"probability": .2},
                   {"rmat_edge_factor": 1}, {"rmat_edge_policy": "preserve"}, {"model": "rmat"}):
        with pytest.raises(GraphMineError):
            fixed(**change)
    for budget in (Budget(max_candidates=311), Budget(max_output_items=17)):
        with pytest.raises(GraphMineError) as failure:
            run("graph-generators", Graph.from_edges([], vertices=[1]), device="cpu", backend="gapbs",
                parameters={"model": "erdos_renyi_gnm", "n": 8, "gnm_edges": 10, "seed": 27491095},
                budget=budget)
        assert failure.value.code == "resource_limit"
