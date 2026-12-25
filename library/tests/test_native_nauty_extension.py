"""Nauty canonical invariance and exact isomorphism against independent VF2."""
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
import random
import sys
import time
import networkx as nx
import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
PIN="9fc4edae04f88a0f5883985be3b39cf7f898fd6cc96e96b9ee25452743cc1b5b"
IDS=[0,"0",2**62+1,"é","tail",-4,"last"]
OTHER=["a",1,"1",2**62+2,"ß",-5,"end"]
@pytest.fixture(autouse=True)
def observe(request,monkeypatch):
    assert os.environ.get("CUDA_VISIBLE_DEVICES")==""
    native=dispatch.native_library();transport=native.request
    def wrapped(value):
        result=transport(value)
        if value.get("command")=="run":
            key=result["problem"]+":"+result["backend"]["id"]
            counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,"request",wrapped)

def graph(n,edges,*,ids=IDS,directed=False,labels=None):
    return Graph({"graph":{"id":"test-nauty","directed":directed,"allows_parallel_edges":True,"allows_self_loops":True},
        "vertices":[{"id":ids[i],**({"type":labels[i]} if labels and labels[i] is not None else {})} for i in range(n)],
        "edges":[{"id":i,"source":ids[u],"target":ids[v],"weight":3} for i,(u,v) in enumerate(edges)]})

def execute(value,**parameters):
    before=deepcopy(value.to_canonical())
    result=run("graph-isomorphism-canonical-labeling",value,backend="nauty",device="cpu",parameters=parameters,budget=Budget(timeout_seconds=5))
    assert value.to_canonical()==before
    assert result["backend"]["source_commit"]==PIN and result["backend"]["runtime"]=="native"
    assert not result["backend"]["python_runtime_required"] and result["backend"]["quality"]=="exact"
    assert result["complete"] and all(p["complete"] for p in result["ports"].values())
    return result

def decoded(value,labels=False):
    if isinstance(value,Graph):value=value.to_canonical()
    out=nx.DiGraph() if value["graph"]["directed"] else nx.Graph()
    for row in value["vertices"]:out.add_node(row["id"],type=row.get("type") if labels else None)
    for row in value["edges"]:
        if row["source"]!=row["target"]:out.add_edge(row["source"],row["target"])
    return out

def verify_mapping(source,target,rows,labels=False):
    a,b=decoded(source,labels),decoded(target,labels)
    mapping={row["source"]:row["target"] for row in rows}
    assert set(mapping)==set(a) and set(mapping.values())==set(b)
    assert len(mapping)==len(set(mapping.values()))
    for u in a:
        assert a.nodes[u]==b.nodes[mapping[u]]
        for v in a:assert a.has_edge(u,v)==b.has_edge(mapping[u],mapping[v])

@pytest.mark.parametrize("directed",[False,True])
@pytest.mark.parametrize("labeled",[False,True])
@pytest.mark.parametrize("seed",[3,11,17,23])
def test_relabeling_and_nonisomorphic_oracle(directed,labeled,seed):
    rng=random.Random(seed);n=6
    edges=[(u,v) for u in range(n) for v in range(n) if u!=v and (directed or u<v) and rng.random()<.3]
    labels=["a","b",None,"a","b","c"] if labeled else None
    first=graph(n,edges,directed=directed,labels=labels)
    perm=list(range(n));rng.shuffle(perm);new_labels=[None]*n
    if labels:
        for i,p in enumerate(perm):new_labels[p]=labels[i]
    second=graph(n,[(perm[u],perm[v]) for u,v in edges],ids=OTHER,directed=directed,labels=new_labels if labels else None)
    semantics="vertex_type" if labeled else "unlabeled"
    result=execute(first,mode="isomorphism",other_graph=second.to_canonical(),label_semantics=semantics)
    assert result["result"]["isomorphic"]
    verify_mapping(first,second,result["result"]["mapping"],labeled)
    canonical=execute(first,mode="canonical_labeling",label_semantics=semantics)
    moved=execute(second,mode="canonical_labeling",label_semantics=semantics)
    assert canonical["result"]["canonical_graph"]==moved["result"]["canonical_graph"]
    verify_mapping(first,canonical["result"]["canonical_graph"],canonical["result"]["canonical_mapping"],labeled)
    changed=graph(n,edges+[(0,1)] if (0,1) not in edges else [e for e in edges if e!=(0,1)],ids=OTHER,directed=directed,labels=labels)
    expected=nx.is_isomorphic(decoded(first,labeled),decoded(changed,labeled),node_match=lambda a,b:a==b)
    actual=execute(first,mode="isomorphism",other_graph=changed.to_canonical(),label_semantics=semantics)
    assert actual["result"]["isomorphic"]==expected
    if expected:verify_mapping(first,changed,actual["result"]["mapping"],labeled)
    else:assert actual["result"]["mapping"]==[]

@pytest.mark.parametrize("directed",[False,True])
def test_all_three_vertex_graphs_have_distinct_nonisomorphic_forms(directed):
    pairs=[(u,v) for u in range(3) for v in range(3) if u!=v and (directed or u<v)]
    forms={}
    for bits in itertools.product((False,True),repeat=len(pairs)):
        value=graph(3,[e for e,b in zip(pairs,bits) if b],directed=directed)
        result=execute(value,mode="canonical_labeling")
        key=json.dumps(result["result"]["canonical_graph"],sort_keys=True)
        for prior_key,prior in forms.items():assert (key==prior_key)==nx.is_isomorphic(decoded(value),decoded(prior))
        forms.setdefault(key,value)

@pytest.mark.parametrize("n",[0,1,4])
@pytest.mark.parametrize("directed",[False,True])
def test_empty_and_edgeless(n,directed):
    a,b=graph(n,[],directed=directed),graph(n,[],ids=OTHER,directed=directed)
    result=execute(a,mode="isomorphism",other_graph=b.to_canonical())
    assert result["result"]["isomorphic"]
    verify_mapping(a,b,result["result"]["mapping"])

def test_normalization_and_vertex_labels():
    simple=graph(3,[(0,1),(1,2)],labels=["a","b","a"])
    extra=graph(3,[(0,1),(1,2),(0,1),(1,1)],ids=OTHER,labels=["a","b","a"])
    assert execute(simple,mode="isomorphism",other_graph=extra.to_canonical(),label_semantics="vertex_type")["result"]["isomorphic"]
    wrong=graph(3,[(0,1),(1,2)],ids=OTHER,labels=["a","b","b"])
    assert not execute(simple,mode="isomorphism",other_graph=wrong.to_canonical(),label_semantics="vertex_type")["result"]["isomorphic"]

@pytest.mark.parametrize("mode",[None,"tree","rooted_tree"])
def test_default_tree_and_root_mapping(mode):
    first=graph(4,[(0,1),(1,2),(1,3)]);second=graph(4,[(0,1),(1,2),(1,3)],ids=OTHER)
    params={"other_graph":second.to_canonical()}
    if mode:params.update(mode=mode,root=IDS[1],other_root=OTHER[1])
    result=execute(first,**params);assert result["result"]["isomorphic"]
    verify_mapping(first,second,result["result"]["mapping"])
    if mode:assert {r["source"]:r["target"] for r in result["result"]["mapping"]}[IDS[1]]==OTHER[1]

@pytest.mark.parametrize("params",[{}, {"mode":"rooted_tree"},{"mode":"isomorphism"},{"mode":"canonical_labeling","root":0},
    {"mode":"canonical_labeling","other_graph":graph(1,[]).to_canonical()}])
def test_rejects_invalid_mode_requirements(params):
    with pytest.raises(GraphMineError):execute(graph(2,[(0,1)]),**params)

def test_tree_rejects_cycles_and_empty():
    for value in [graph(0,[]),graph(3,[(0,1),(1,2),(2,0)])]:
        with pytest.raises(GraphMineError):execute(value,other_graph=value.to_canonical())

@pytest.mark.parametrize("payload",[{"order":[0,0],"canonical_edges":[[0,1]]},{"order":[0,1],"canonical_edges":[]}])
def test_worker_permutation_and_edges_checked(tmp_path,monkeypatch,payload):
    worker=tmp_path/"graphmine-worker-nauty"
    response={"protocol":2,"source_commit":PIN,"ok":True,"result":payload}
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2],'w').write({json.dumps(response)!r})\n")
    worker.chmod(0o755);monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path))
    with pytest.raises(GraphMineError) as error:execute(graph(2,[(0,1)]),mode="canonical_labeling")
    assert error.value.code=="backend_failure"

def test_worker_deadline_and_group_cleanup(tmp_path,monkeypatch):
    record=tmp_path/"started.json";worker=tmp_path/"graphmine-worker-nauty"
    worker.write_text(f"#!{sys.executable}\nimport subprocess,sys,os,json,time\nc=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\nopen({str(record)!r},'w').write(json.dumps([os.getpid(),c.pid,os.environ.get('CUDA_VISIBLE_DEVICES')]))\ntime.sleep(60)\n")
    worker.chmod(0o755);monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path));started=time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("graph-isomorphism-canonical-labeling",graph(2,[(0,1)]),backend="nauty",device="cpu",
            parameters={"mode":"canonical_labeling"},budget=Budget(timeout_seconds=.4))
    assert error.value.code=="resource_limit" and time.monotonic()-started<5
    pid,child,cuda=json.loads(record.read_text());assert cuda==""
    for process in (pid,child):
        path=Path(f"/proc/{process}/status");assert not path.exists() or "\nState:\tZ" in path.read_text()

def test_canonical_graph_chains_into_native_workflow():
    from graphmine.workflows import execute_workflow
    value=graph(3,[(0,1),(1,2),(0,2)])
    plan={"version":1,"device":"cpu","steps":[
        {"id":"canonical","problem":"graph-isomorphism-canonical-labeling","backend":"nauty","parameters":{"mode":"canonical_labeling"},"input":{"input":"g"}},
        {"id":"triangles","problem":"triangle-counting","input":{"step":"canonical","port":"canonical_graph"}}]}
    result=execute_workflow(plan,{"g":{"kind":"graph","data":value.to_canonical()}})
    assert result["status"]=="completed",result
    assert result["steps"]["triangles"]["result"]["ports"]["count"]["value"]==1


def test_traces_colored_canonical_form_and_isomorphism():
    problem = "graph-isomorphism-canonical-labeling"
    edges = [(0, 1), (1, 2), (2, 0), (2, 3), (4, 5)]
    labels = ["green", "green", "red", "red", None, "red", "blue"]
    perm = [3, 5, 1, 6, 2, 4, 0]
    moved = [None] * 7
    for i, target in enumerate(perm):
        moved[target] = labels[i]
    first = graph(7, edges + [(1, 0), (3, 3)], labels=labels)
    second = graph(7, [(perm[u], perm[v]) for u, v in edges], ids=OTHER, labels=moved)

    def traces(value, mode="canonical_labeling", **params):
        before = deepcopy(value.to_canonical())
        answer = run(problem, value, backend="nauty-traces", device="cpu",
                     parameters={"mode": mode, "label_semantics": "vertex_type", **params},
                     budget=Budget(timeout_seconds=5))
        assert before == value.to_canonical()
        assert answer["backend"]["id"] == "nauty-traces" and answer["backend"]["source_commit"] == PIN
        assert answer["quality"] == "exact" and answer["complete"]
        assert answer["diagnostics"]["canonical_namespace"] == "nauty-2.9.3-traces-v1"
        assert all(port["complete"] for port in answer["ports"].values())
        return answer

    result = traces(first, "isomorphism", other_graph=second.to_canonical())
    ports = result["ports"]
    assert ports["isomorphic"]["value"]
    verify_mapping(first, second, ports["mapping"]["value"], True)
    verify_mapping(first, ports["canonical_graph"]["value"], ports["canonical_mapping"]["value"], True)
    assert traces(second)["result"]["canonical_id"] == result["result"]["canonical_id"]
    changed = graph(7, edges, labels=labels[:-1] + ["red"])
    different = traces(first, "isomorphism", other_graph=changed.to_canonical())
    assert not different["result"]["isomorphic"] and different["result"]["mapping"] == []
    dense = execute(first, mode="canonical_labeling", label_semantics="vertex_type")
    assert dense["diagnostics"]["canonical_namespace"] == "nauty-2.9.3-dense-v1"
    assert dense["result"]["canonical_id"] != result["result"]["canonical_id"]
    for invalid in (graph(3, [(0, 1)], directed=True), graph(1, [])):
        with pytest.raises(GraphMineError):
            traces(invalid)
