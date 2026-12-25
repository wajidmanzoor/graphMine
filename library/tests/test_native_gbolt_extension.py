"""Unchanged gSpan against independent tiny transaction-support and canonical oracles."""
from copy import deepcopy
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import networkx as nx
import pytest
from graphmine import Budget, Graph, GraphCollection, dispatch, run
from graphmine.exceptions import GraphMineError

PIN="83774d171c99fc22756d790c39d0158ec613e786"
IDS=[0,"0",2**62+1,"é"]
@pytest.fixture(autouse=True)
def observe_native_calls(request,monkeypatch):
    assert os.environ.get("CUDA_VISIBLE_DEVICES")==""
    native=dispatch.native_library();transport=native.request
    def observed(value):
        result=transport(value)
        if value.get("command")=="run":
            key=result["problem"]+":"+result["backend"]["id"]
            counts=request.session.native_observed_problems
            counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,"request",observed)

def graph(name,n,edges,*,labels=True,directed=False):
    return Graph({"graph":{"id":name,"directed":directed,"allows_self_loops":True,"allows_parallel_edges":True},
        "vertices":[{"id":IDS[i],**({"type":["a","β","a","c"][i]} if labels else {})} for i in range(n)],
        "edges":[{"id":i,"source":IDS[u],"target":IDS[v],**({"type":"x" if i%2 else "z"} if labels else {})}
                 for i,(u,v) in enumerate(edges)]})

def collection(graphs):
    return GraphCollection({"dataset_id":"gbolt-fixtures","graphs":[g.to_canonical() for g in graphs]})

def execute(graphs,backend="gbolt",**parameters):
    value=collection(graphs);before=deepcopy(value.to_canonical())
    result=run("frequent-subgraphs",value,backend=backend,device="cpu",
        parameters={"minimum_support_fraction":.5,"minimum_edges":0,"maximum_edges":3,"connected_only":True,
                    "include_supporting_graph_ids":True,**parameters},budget=Budget(timeout_seconds=10))
    assert value.to_canonical()==before
    assert result["complete"] and all(port["complete"] for port in result["ports"].values())
    if backend=="gbolt":
        assert result["backend"]["source_commit"]==PIN
        assert result["backend"]["quality"]=="exact" and not result["backend"]["python_runtime_required"]
    return result

@pytest.mark.parametrize("semantics",["unlabeled","vertex_type","edge_type","vertex_and_edge_type"])
@pytest.mark.parametrize("threshold",[.3333333333333333,.3333333333333334,.6666666666666666,1])
def test_patterns_match_native_enumerator_and_independent_vf2_support(semantics,threshold):
    graphs=[graph("triangle",3,[(0,1),(1,2),(0,2)]),graph("path",4,[(0,1),(1,2)]),graph("isolate",1,[])]
    result=execute(graphs,label_semantics=semantics,minimum_support_fraction=threshold)
    reference=execute(graphs,"cpp",label_semantics=semantics,minimum_support_fraction=threshold)
    assert result["result"]==reference["result"]
    def decoded(value):
        out=nx.Graph()
        for row in value["vertices"]:out.add_node(row["id"],value=row.get("type") if semantics in {"vertex_type","vertex_and_edge_type"} else None)
        for row in value["edges"]:out.add_edge(row["source"],row["target"],value=row.get("type") if semantics in {"edge_type","vertex_and_edge_type"} else None)
        return out
    for row in result["result"]["patterns"]:
        pattern=decoded(row["pattern"])
        assert nx.is_connected(pattern)
        supporting=sorted(g.to_canonical()["graph"]["id"] for g in graphs if nx.isomorphism.GraphMatcher(decoded(g.to_canonical()),pattern,
            node_match=lambda a,b:a["value"]==b["value"],edge_match=lambda a,b:a["value"]==b["value"]).subgraph_is_monomorphic())
        assert row["supporting_graph_ids"]==supporting
        assert row["support_graph_count"]==len(supporting)
        assert Fraction(len(supporting),len(graphs))>=Fraction(str(threshold))

@pytest.mark.parametrize("graphs",[[graph("empty",0,[])],[graph("single",1,[])],
    [graph("a",2,[]),graph("b",0,[])],[graph("triangle",3,[(0,1),(1,2),(0,2)],labels=False)]])
def test_empty_edgeless_and_unlabeled(graphs):
    assert execute(graphs)["result"]==execute(graphs,"cpp")["result"]

@pytest.mark.parametrize("parameters",[{"maximum_edges":1},{"minimum_edges":2,"minimum_vertices":3,"maximum_vertices":3},
    {"include_supporting_graph_ids":False},{"self_loops":"drop","parallel_edges":"collapse"}])
def test_bounds_and_normalization(parameters):
    graphs=[graph("host",3,[(0,1),(1,2),(0,2)],labels=False)]
    if "self_loops" in parameters:graphs=[graph("host",3,[(0,1),(1,2),(0,2),(0,1),(0,0)],labels=False)]
    assert execute(graphs,**parameters)["result"]==execute(graphs,"cpp",**parameters)["result"]

@pytest.mark.parametrize("parameters",[{"connected_only":False},{"induced":True}])
def test_rejects_unavailable_semantics(parameters):
    with pytest.raises(GraphMineError) as error:execute([graph("host",2,[(0,1)])],**parameters)
    assert error.value.code=="unsupported_input"

def test_rejects_directed():
    with pytest.raises(GraphMineError) as error:execute([graph("host",2,[(0,1)],directed=True)])
    assert error.value.code=="unsupported_input"

def test_default_still_includes_disconnected_patterns():
    result=run("frequent-subgraphs",collection([graph("two",2,[],labels=False)]),device="cpu",
        parameters={"minimum_support_fraction":1,"minimum_edges":0,"maximum_edges":0})
    assert result["backend"]["id"]=="cpp"
    assert {p["vertex_count"] for p in result["result"]["patterns"]}=={1,2}

@pytest.mark.parametrize("text",["t # 0 * 1\nv 0 99\nx: 0\n","t # 0 * 2\nv 0 0\nx: 0\n",
    "t # 0 * 1\nv 0 0\nx: 9\n"])
def test_rejects_invalid_worker_result(tmp_path,monkeypatch,text):
    worker=tmp_path/"graphmine-worker-gbolt"
    worker.write_text(f"#!{sys.executable}\nimport sys\np=sys.argv[sys.argv.index('-o')+1]\nopen(p+'.t0','w').write({text!r})\nopen(p+'.nodes','w').write('')\n")
    worker.chmod(0o755);monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path))
    with pytest.raises(GraphMineError) as error:execute([graph("host",2,[(0,1)])])
    assert error.value.code=="backend_failure"

def test_worker_deadline_and_group_cleanup(tmp_path,monkeypatch):
    record=tmp_path/"started.json";worker=tmp_path/"graphmine-worker-gbolt"
    worker.write_text(f"#!{sys.executable}\nimport subprocess,sys,os,json,time\nc=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\nopen({str(record)!r},'w').write(json.dumps([os.getpid(),c.pid,os.environ.get('CUDA_VISIBLE_DEVICES')]))\ntime.sleep(60)\n")
    worker.chmod(0o755);monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path));started=time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("frequent-subgraphs",collection([graph("host",2,[(0,1)])]),backend="gbolt",device="cpu",
            parameters={"minimum_support_fraction":1,"maximum_edges":1,"connected_only":True},budget=Budget(timeout_seconds=.4))
    assert error.value.code=="resource_limit" and time.monotonic()-started<5
    pid,child,cuda=json.loads(record.read_text());assert cuda==""
    for process in (pid,child):
        path=Path(f"/proc/{process}/status")
        assert not path.exists() or "\nState:\tZ" in path.read_text()

def test_pristine_upstream():
    root=Path(__file__).resolve().parents[1]/"third_party/gbolt/upstream"
    assert subprocess.check_output(["git","-C",root,"rev-parse","HEAD"],text=True).strip()==PIN
    assert not subprocess.check_output(["git","-C",root,"status","--porcelain"],text=True)
