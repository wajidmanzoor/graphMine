"""Compact acceptance for six original LAGraph APIs and their shared worker."""
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError

PIN = "7543de1f310371c540c23ff5da82705aa4e94ea0"
IDS = [0, "0", 2**62+1, "tail", "isolate"]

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

def graph(directed=False):
    a,b,c,d,_ = IDS
    return Graph({"graph":{"id":"lagraph-remaining","directed":directed,
        "allows_self_loops":True,"allows_parallel_edges":True},
        "vertices":[{"id":v} for v in IDS],
        "edges":[{"id":i,"source":u,"target":v} for i,(u,v) in enumerate(
            [(a,b),(b,c),(c,a),(c,d),(a,a),(a,b)])]})

def api(problem, g, **parameters):
    result = run(problem, g, backend="lagraph", device="cpu", parameters=parameters,
                 budget=Budget(timeout_seconds=10))
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["id"] == "lagraph"
    assert result["backend"]["runtime"] == "native"
    return result

@pytest.mark.parametrize("problem,params", [
    ("connected-components", {}), ("triangle-counting", {}),
    ("k-truss", {"requested_k":3})])
def test_exact_shared_outputs(problem, params):
    g=graph(directed=problem=="connected-components")
    actual=api(problem,g,**params)
    expected=run(problem,g,backend="cpp",device="cpu",parameters=params)
    assert actual["ports"] == expected["ports"]

def test_luby_mis_certificate():
    g=graph(); chosen=set(api("maximal-independent-set",g,random_seed=7)["result"]["vertices"])
    edges=[(e["source"],e["target"]) for e in g.to_canonical()["edges"] if e["source"]!=e["target"]]
    assert "isolate" in chosen
    assert all(not(u in chosen and v in chosen) for u,v in edges)
    assert all(v in chosen or any((a==v and b in chosen) or (b==v and a in chosen) for a,b in edges) for v in IDS)

@pytest.mark.parametrize("directed", [False,True])
def test_all_source_brandes(directed):
    g=graph(directed);actual=api("betweenness-centrality",g,normalized=False)
    expected=run("betweenness-centrality",g,backend="cpp",device="cpu",parameters={"normalized":False})
    scores=lambda r:{x["vertex"]:x["score"] for x in r["ports"]["scores"]["value"]}
    assert scores(actual)==pytest.approx(scores(expected),abs=1e-12)

def test_standard_pagerank_includes_dangling_vertices():
    # A directed chain exercises original dangling redistribution and isolates.
    a,b,c,d,e=IDS
    g=Graph({"graph":{"id":"lagraph-rank","directed":True,"allows_self_loops":False,"allows_parallel_edges":False},"vertices":[{"id":v} for v in IDS],
             "edges":[{"id":i,"source":u,"target":v} for i,(u,v) in enumerate([(a,b),(b,c),(c,d)])]})
    actual=api("pagerank",g,tolerance=1e-6)
    expected=run("pagerank",g,backend="cpp",device="cpu")
    assert [x["score"] for x in actual["ports"]["scores"]["value"]]==pytest.approx(
        [x["score"] for x in expected["ports"]["scores"]["value"]],abs=1e-5)
    assert actual["diagnostics"]["fixed_point_residual_l1"]<=1e-6
    with pytest.raises(GraphMineError):api("pagerank",g,tolerance=1e-9)

@pytest.mark.parametrize("problem,parameters", [
    ("local-clustering-coefficient",{}),
    ("community-detection",{"method":"label_propagation","label_propagation_iterations":2})])
def test_existing_worker_profiles_still_run(problem,parameters):
    assert api(problem,graph(),**parameters)["complete"]
