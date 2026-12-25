"""Original NetworkX WL labels, original GraKeL histograms, and exact partition checks."""
from copy import deepcopy
import os

import pytest

from graphmine import Budget, GraphCollection, run
from graphmine.exceptions import GraphMineError, ResourceLimit
from graphmine.registry import reference_algorithm
from test_grakel_extension import fixture, graph, independent_features

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_NETWORKX_KERNELS") != "1",
                                reason="Pinned NetworkX and GraKeL environment required")


def heterogeneous():
    data = fixture()
    data["graphs"].extend([
        graph("unicode", ["X", 0, "0"], [("X", 0), (0, "0")], ["φ", "φφ", "é"]),
        graph("prefix", [1, 2], [(1, 2)], ["a", "bc"]),
        graph("other", [1, 2], [(1, 2)], ["ab", "c"]),
        graph("rename", [1, 2, 3], [(1, 3), (2, 1)], ["φφ", "é", "φ"]),
    ])
    return data


@pytest.mark.parametrize("typed", [True, False])
@pytest.mark.parametrize("normalize", [True, False])
def test_networkx_kernel_matches_exact_histograms(typed, normalize):
    import numpy as np
    data = heterogeneous()
    before = deepcopy(data)
    args = {"iterations": 4, "label_mode": "vertex_type" if typed else "unlabeled",
            "normalize": normalize}
    result = run("graph-kernels", GraphCollection(data), backend="networkx", parameters=args)
    info, diag, out = result["backend"], result["diagnostics"], result["result"]
    assert data == before and result["complete"]
    assert info["id"] == "networkx" and info["device"] == "cpu"
    assert info["source_commit"] == "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
    assert diag["kernel_source_commit"] == "19e67cb099c7593446ac5e1160196fa82d0301d2"
    assert diag["upstream"] == ("networkx.weisfeiler_lehman_subgraph_hashes + "
                                "grakel.kernels.VertexHistogram.fit_transform")
    assert diag["feature_count"] == 5 * sum(len(g["vertices"]) for g in data["graphs"])
    assert 5 <= diag["verified_round_classes"] <= diag["feature_count"]
    expected = np.asarray(independent_features(data, 4, typed), dtype=float)
    if normalize:
        scale = np.sqrt(np.diag(expected))
        expected /= np.outer(scale, scale)
    else:
        assert all(type(v) is int for row in out["kernel_matrix"] for v in row)
    assert np.allclose(out["kernel_matrix"], expected, atol=1e-12, rtol=0)
    assert result["quality"] == ("numerical" if normalize else "exact")
    names = [g["graph"]["id"] for g in data["graphs"]]
    assert out["graph_ids"] == names
    assert result["ports"]["gram"]["complete"]
    assert result["ports"]["gram"]["value"] == [
        {"graph_a": a, "graph_b": b, "value": out["kernel_matrix"][i][j]}
        for i, a in enumerate(names) for j, b in enumerate(names)]
    assert out["kernel_matrix"][3] == out["kernel_matrix"][6]
    if typed:
        assert out["kernel_matrix"][4][5] == 0


def test_networkx_maximum_rounds_and_bounds():
    data = {"dataset_id": "isolates", "graphs": [graph(str(i), [0, "0"], []) for i in range(32)]}
    result = run("graph-kernels", data, backend="networkx", parameters={"iterations": 10})
    assert result["result"]["kernel_matrix"] == [[44] * 32] * 32
    assert result["diagnostics"]["verified_round_classes"] == 11
    assert reference_algorithm("graph-kernels").backend == "grakel"
    with pytest.raises(ResourceLimit):
        run("graph-kernels", data, backend="networkx", budget=Budget(max_candidates=1))
    data["graphs"].append(graph("overflow", [2], []))
    with pytest.raises(GraphMineError):
        run("graph-kernels", data, backend="networkx")
    data = heterogeneous()
    del data["graphs"][0]["vertices"][1]["type"]
    with pytest.raises(GraphMineError, match="nonempty type"):
        run("graph-kernels", data, backend="networkx", parameters={"label_mode": "vertex_type"})
    data["graphs"][1]["graph"]["directed"] = True
    with pytest.raises(GraphMineError, match="consistent direction"):
        run("graph-kernels", data, backend="networkx")
    for current in data["graphs"]:
        current["graph"]["directed"] = True
    with pytest.raises(GraphMineError, match="undirected"):
        run("graph-kernels", data, backend="networkx")


@pytest.mark.parametrize("fault", ["missing", "merged", "split"])
def test_refuse_inconsistent_upstream_labels(monkeypatch, fault):
    import networkx as nx
    original = nx.weisfeiler_lehman_subgraph_hashes

    def corrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        if len(result) == 4:
            if fault == "missing":
                del result[3]
            elif fault == "merged":
                result[1][-1] = result[0][-1]
            else:
                result[2][-1] = "incorrect"
        return result

    monkeypatch.setattr(nx, "weisfeiler_lehman_subgraph_hashes", corrupt)
    with pytest.raises(GraphMineError, match="levels|partition"):
        run("graph-kernels", fixture(), backend="networkx")
