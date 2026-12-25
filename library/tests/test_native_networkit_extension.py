"""Unchanged NetworKit APIs, checked through GraphMine's public native path."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import time

import networkx as nx
import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine import dispatch
from graphmine.exceptions import GraphMineError

PIN = "81664f058c5fab70683cd76e61202e76db0acf91"
IDS = [0, "0", "é", 2**62 + 1, "leaf", "end", "isolate"]
BACKENDS = {"community-detection": "networkit-label-propagation-lpa"}


@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    assert os.environ.get("CUDA_VISIBLE_DEVICES") == ""
    native = dispatch.native_library()
    transport = native.request

    def observed(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result

    monkeypatch.setattr(native, "request", observed)


def execute(problem, graph, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend=BACKENDS.get(problem, "networkit"),
                 device="cpu", parameters=parameters, budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before
    assert result["backend"]["runtime"] == "native"
    assert result["backend"]["device"] == "cpu"
    assert result["backend"]["library"] == "NetworKit"
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["python_runtime_required"] is False
    assert result["complete"]
    return result


def scores(result, port="scores", field="score"):
    rows = result["ports"][port]["value"]
    assert result["ports"][port]["complete"]
    assert len(rows) == len({r["vertex"] for r in rows})
    return {row["vertex"]: row[field] for row in rows}


def fixture_graph(seed=3, directed=False, weighted=False, projection=False, sum_weights=False):
    rng = random.Random(seed)
    edges = [(IDS[i], IDS[(i + 1) % 6], rng.uniform(.3, .8)) for i in range(6)]
    edges += [(IDS[0], IDS[2], .4), (IDS[1], IDS[3], .7),
              (IDS[0], IDS[2], .6), (IDS[2], IDS[2], 9)]
    graph = Graph({"graph": {"id": "networkit-fixture", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in IDS],
                   "edges": [{"id": i, "source": u, "target": v, "weight": w}
                             for i, (u, v, w) in enumerate(edges)]})
    ref = nx.DiGraph() if directed and not projection else nx.Graph()
    ref.add_nodes_from(IDS)
    for u, v, w in edges:
        if u == v:
            continue
        value = w if weighted else 1.
        old = ref.get_edge_data(u, v, {}).get("weight")
        if old is not None:
            value = old + value if sum_weights else min(old, value)
        ref.add_edge(u, v, weight=value)
    return graph, ref


@pytest.mark.parametrize("seed", [3, 27])
@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
@pytest.mark.parametrize("problem", ["closeness-centrality", "harmonic-centrality"])
def test_distance_scores_against_networkx(seed, directed, weighted, direction, problem):
    graph, ref = fixture_graph(seed, directed, weighted, direction == "undirected_projection")
    if directed and direction == "outgoing":
        ref = ref.reverse()
    expected = (nx.closeness_centrality(ref, distance="weight", wf_improved=True)
                if problem == "closeness-centrality" else nx.harmonic_centrality(ref, distance="weight"))
    parameters = dict(direction_mode=direction, weight_mode="edge_weight" if weighted else "unweighted")
    assert scores(execute(problem, graph, **parameters)) == pytest.approx(expected, abs=1e-12)
    if problem == "harmonic-centrality":
        expected = {v: value / (len(ref) - 1) for v, value in expected.items()}
        assert scores(execute(problem, graph, normalized=True, **parameters)) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("directed", [False, True])
def test_standard_closeness_and_disconnected_rejection(directed):
    graph = Graph.from_edges([(IDS[i], IDS[(i + 1) % 6]) for i in range(6)], directed=directed)
    ref = nx.DiGraph() if directed else nx.Graph()
    ref.add_edges_from([(IDS[i], IDS[(i + 1) % 6]) for i in range(6)])
    assert scores(execute("closeness-centrality", graph, normalization="standard")) == pytest.approx(
        nx.closeness_centrality(ref, wf_improved=False))
    graph, _ = fixture_graph(directed=directed)
    with pytest.raises(GraphMineError) as failure:
        execute("closeness-centrality", graph, normalization="standard")
    assert failure.value.code == "unsupported_input"


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
def test_eccentricities_and_witnesses_against_bfs(directed, direction):
    graph, ref = fixture_graph(directed=directed, projection=direction == "undirected_projection")
    if directed and direction == "incoming":
        ref = ref.reverse()
    distances = dict(nx.all_pairs_shortest_path_length(ref))
    expected = {v: max(row.values()) for v, row in distances.items()}
    result = execute("eccentricity-diameter-radius", graph, direction_mode=direction)
    assert scores(result, "eccentricities", "eccentricity") == expected
    assert result["result"]["diameter"] == max(expected.values())
    assert result["result"]["radius"] == min(expected.values())
    assert set(result["result"]["centers"]) == {v for v in ref if expected[v] == min(expected.values())}
    assert set(result["result"]["periphery"]) == {v for v in ref if expected[v] == max(expected.values())}
    for row in result["ports"]["eccentricities"]["value"]:
        assert distances[row["vertex"]][row["farthest_vertex"]] == row["eccentricity"]


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("seed", [3, 27])
def test_clustering_simple_projection_and_all_vertex_average(directed, seed):
    graph, ref = fixture_graph(seed, directed, projection=True)
    expected = nx.clustering(ref)
    result = execute("local-clustering-coefficient", graph)
    assert scores(result) == pytest.approx(expected)
    assert result["ports"]["transitivity"]["value"] == pytest.approx(nx.transitivity(ref))
    assert result["ports"]["average_clustering"]["value"] == pytest.approx(nx.average_clustering(ref))


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
@pytest.mark.parametrize("problem", ["eigenvector-centrality", "katz-centrality"])
def test_spectral_against_independent_vector_oracle(directed, weighted, direction, problem):
    graph, ref = fixture_graph(19, directed, weighted, direction == "undirected_projection", True)
    if directed and direction == "outgoing":
        ref = ref.reverse()
    parameters = dict(direction_mode=direction, weight_mode="edge_weight" if weighted else "unweighted",
                      max_iterations=None, tolerance=1e-6)
    if problem == "eigenvector-centrality":
        expected = nx.eigenvector_centrality(ref, max_iter=10000, tol=1e-13, weight="weight")
    else:
        parameters.update(alpha=.1, beta=2., baseline_mode="neighbor_offset", tolerance=1e-9)
        matrix = nx.to_numpy_array(ref, nodelist=IDS, weight="weight").T
        # The pinned Katz API has an explicit neighbor offset in its recurrence.
        baseline = 2. * np.ones(len(IDS)) + .1 * matrix @ np.ones(len(IDS))
        vector = np.linalg.solve(np.eye(len(IDS)) - .1 * matrix, baseline)
        vector /= np.linalg.norm(vector)
        expected = dict(zip(IDS, vector))
    result = execute(problem, graph, **parameters)
    assert scores(result) == pytest.approx(expected, abs=3e-6 if problem == "eigenvector-centrality" else 1e-9)
    assert result["diagnostics"]["residual_l1"] <= result["diagnostics"]["accepted_residual"]


@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("cap", [1, 1000])
def test_lpa_partition_diagnostic_modularity_and_reproducibility(weighted, cap):
    graph, ref = fixture_graph(weighted=weighted, sum_weights=weighted)
    parameters = dict(method="label_propagation", weight_mode="edge_weight" if weighted else "unweighted",
                      label_propagation_iterations=cap, seed=42)
    result = execute("community-detection", graph, **parameters)
    groups = [set(row["vertices"]) for row in result["ports"]["groups"]["value"]]
    assert set.union(*groups) == set(IDS)
    assert sum(map(len, groups)) == len(IDS)
    assert result["result"]["optimal"] is False
    assert result["result"]["quality_score"] == pytest.approx(nx.community.modularity(ref, groups, weight="weight"))
    assert execute("community-detection", graph, **parameters)["result"] == result["result"]


@pytest.mark.parametrize("vertices", [[], ["single"], IDS])
@pytest.mark.parametrize("problem", ["closeness-centrality", "harmonic-centrality",
    "local-clustering-coefficient", "eccentricity-diameter-radius", "eigenvector-centrality",
    "katz-centrality", "community-detection"])
def test_empty_isolate_and_singleton_contracts(vertices, problem):
    graph = Graph.from_edges([], vertices=vertices)
    parameters = ({"max_iterations": None} if problem in {"eigenvector-centrality", "katz-centrality"} else {})
    if problem == "katz-centrality":
        parameters["baseline_mode"] = "neighbor_offset"
    if problem == "community-detection":
        parameters["method"] = "label_propagation"
    result = execute(problem, graph, **parameters)
    if problem == "eccentricity-diameter-radius":
        assert scores(result, "eccentricities", "eccentricity") == dict.fromkeys(vertices, 0)
        assert result["result"]["radius"] == (0 if vertices else None)
        assert result["result"]["diameter"] == (0 if vertices else None)
    elif problem == "community-detection":
        assert result["result"]["community_count"] == len(vertices)
    else:
        value = (1 / math.sqrt(len(vertices)) if vertices and problem in
                 {"eigenvector-centrality", "katz-centrality"} else 0)
        assert scores(result) == pytest.approx(dict.fromkeys(vertices, value))


@pytest.mark.parametrize("problem", ["closeness-centrality", "harmonic-centrality"])
@pytest.mark.parametrize("weight", [0., -1.])
def test_distance_lengths_must_be_positive(problem, weight):
    graph = Graph.from_edges([(0, "0", weight)])
    with pytest.raises(GraphMineError):
        execute(problem, graph, weight_mode="edge_weight")
    assert scores(execute(problem, graph)) == {0: 1., "0": 1.}


def test_explicit_methods_are_not_substituted():
    graph, _ = fixture_graph()
    for problem in ["eigenvector-centrality", "katz-centrality"]:
        with pytest.raises(GraphMineError, match="max_iterations"):
            execute(problem, graph)
    with pytest.raises(GraphMineError, match="neighbor_offset"):
        execute("katz-centrality", graph, max_iterations=None)
    with pytest.raises(GraphMineError):
        execute("katz-centrality", graph, max_iterations=None, baseline_mode="neighbor_offset", alpha=0)
    with pytest.raises(GraphMineError, match="method"):
        execute("community-detection", graph)
    with pytest.raises(GraphMineError):
        run("community-detection", graph, backend="cpp", parameters={"method": "label_propagation"})
    with pytest.raises(GraphMineError, match="requires method"):
        run("community-detection", graph, backend="cpp", parameters={"label_propagation_iterations": 1})


def test_cpu_auto_dispatch_preserves_old_order_and_supports_new_profiles():
    graph, _ = fixture_graph()
    assert run("degree-centrality", graph, device="cpu")["backend"]["id"] == "cpp"
    assert run("closeness-centrality", graph, device="cpu")["backend"]["id"] == "networkit"
    assert run("community-detection", graph, device="cpu",
               parameters={"method": "label_propagation"})["backend"]["id"] == BACKENDS["community-detection"]
    with pytest.raises(GraphMineError):
        run("closeness-centrality", graph, device="gpu", backend="networkit")
    with pytest.raises(GraphMineError):
        run("closeness-centrality", graph, device="cpu", allowed_backends=["cpp"])


def test_periodic_power_iteration_cannot_return_an_unchecked_vector():
    # A vector-length stop does not prove eigenvector convergence on this graph.
    graph = Graph.from_edges([(0, 1), (0, 2), (0, 3)])
    started = time.monotonic()
    with pytest.raises(GraphMineError) as failure:
        run("eigenvector-centrality", graph, backend="networkit", device="cpu",
            parameters={"max_iterations": None, "tolerance": 1e-12}, budget=Budget(timeout_seconds=.05))
    assert failure.value.code in {"resource_limit", "convergence_failure"}
    assert time.monotonic() - started < 5
    assert scores(execute("harmonic-centrality", Graph.from_edges([(0, 1)]))) == {0: 1., 1: 1.}


def test_cpu_worker_deadline_kills_process_group_and_hides_cuda(tmp_path, monkeypatch):
    # A synthetic stalled executable tests process containment, never algorithms.
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-networkit"
    worker.write_text(f"#!{sys.executable}\n" +
        "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "synthetic-visible-device")
    started = time.monotonic()
    with pytest.raises(GraphMineError) as failure:
        run("harmonic-centrality", Graph.from_edges([(0, 1)]), backend="networkit", device="cpu",
            budget=Budget(timeout_seconds=.5))
    assert failure.value.code == "resource_limit"
    assert time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        status = Path(f"/proc/{pid}/status")
        assert not status.exists() or "State:\tZ" in status.read_text()


def test_upstream_source_and_nested_dependency_pins_are_unchanged():
    root = Path(__file__).resolve().parents[1] / "third_party/networkit"
    provenance = json.loads((root / "PROVENANCE.json").read_text())
    for relative, pin in [(".", PIN)] + [(p, v["commit"]) for p, v in provenance["dependencies"].items()]:
        source = root / "upstream" / relative
        assert subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() == pin
        assert not subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all", "--", "."], text=True)


def test_top_closeness_boundary_ties_and_method_limits():
    # The middle vertices of a six-node path tie, and the runner-up pair
    # straddles k=3. Reverse the input order relative to the typed ID order.
    ids = ["z", "a", "0", 0, 2**62 + 1, "end"]
    edges = list(zip(ids, ids[1:])) + [(ids[1], ids[0]), (ids[3], ids[3])]
    data = {"graph": {"id": "path", "directed": False,
                      "allows_self_loops": True, "allows_parallel_edges": True},
            "vertices": [{"id": v} for v in ids],
            "edges": [{"id": i, "source": u, "target": v, "weight": 40-i}
                      for i, (u, v) in enumerate(edges)]}
    g = Graph(data)
    problem = "closeness-centrality"
    result = execute(problem, g, top_k=3)
    assert result["result"]["score_definition"]["algorithm"] == "NetworKit::TopCloseness"
    assert result["parameters"]["top_k"] == 3
    ordered = result["result"]["ranked_vertices"]
    assert [x["rank"] for x in ordered] == [1, 2, 3]
    assert [x["vertex"] for x in ordered] == [0, "0", 2**62 + 1]
    reference = nx.closeness_centrality(nx.path_graph(ids))
    assert scores(result) == pytest.approx({v: reference[v] for v in (0, "0", 2**62 + 1)})
    assert scores(execute(problem, g)) == pytest.approx(reference)
    for params in ({"top_k": 0}, {"top_k": 7}, {"top_k": 1, "weight_mode": "edge_weight"}):
        with pytest.raises(GraphMineError):
            execute(problem, g, **params)
    with pytest.raises(GraphMineError):
        execute(problem, Graph({**data, "edges": data["edges"][:3]}), top_k=2)
    for backend in ("boost", "networkx"):
        with pytest.raises(GraphMineError):
            run(problem, g, backend=backend, parameters={"top_k": 1})
