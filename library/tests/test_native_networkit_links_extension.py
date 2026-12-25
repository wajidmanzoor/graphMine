"""Verify native NetworKit global link scores against matrix definitions."""
from copy import deepcopy
from itertools import combinations

import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_networkit_remaining_extension import IDS, PIN, observe  # noqa: F401


def score(graph, method, **params):
    before = deepcopy(graph.to_canonical())
    row = run("link-prediction", graph, backend="networkit", device="cpu",
              parameters={"scoring_measure": method, **params}, budget=Budget(timeout_seconds=8))
    assert graph.to_canonical() == before
    assert row["backend"]["id"] == "networkit" and row["backend"]["source_commit"] == PIN
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["quality"] == "numerical"
    assert row["ports"]["pairs"]["value"] == row["result"]["pairs"]
    assert row["ports"]["pairs"]["complete"] == row["complete"]
    return row


def compare(pairs, expected, vertices):
    actual = {(row["source"], row["target"]): row["score"] for row in pairs}
    assert len(actual) == len(pairs)
    assert set(actual) == set(vertices)
    for u, v in vertices:
        assert actual[u, v] == pytest.approx(expected[IDS.index(u), IDS.index(v)], abs=1e-9)
    assert list(actual.values()) == sorted(actual.values(), reverse=True)


def path():
    a = np.zeros((len(IDS), len(IDS)))
    edges = []
    for i in range(4):
        edges.append({"id": i, "source": IDS[i], "target": IDS[i+1], "weight": i-2})
        a[i, i+1] = a[i+1, i] = 1
    edges.extend([{"id": 9, "source": "0", "target": 0, "weight": 4},
                  {"id": 10, "source": "é", "target": "é"}])
    graph = Graph({"graph": {"id": "link", "directed": False, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                   "vertices": [{"id": i} for i in IDS], "edges": edges})
    return graph, a


@pytest.mark.parametrize("length,damping", [(1, .0625), (2, .25), (3, .5)])
def test_truncated_katz_counts_all_eligible_walks(length, damping):
    graph, a = path()
    row = score(graph, "katz_index", method_parameters={"damping": damping, "max_path_length": length})
    expected = sum(np.linalg.matrix_power(a * damping, k) for k in range(1, length+1))
    eligible = [(IDS[i], IDS[j]) for i, j in combinations(range(len(IDS)), 2) if a[i, j] == 0]
    compare(row["result"]["pairs"], expected, eligible)
    assert row["diagnostics"]["walk_counts_verified"] and row["complete"]


def test_katz_rejects_historical_loss_before_top_k():
    # Triangle endpoints have 3 walks of length three. The pinned implementation
    # returns 1.0 instead of .5 + .25 + 3*.125. Even capped output must fail.
    triangle = Graph.from_edges([(0, 1), (1, 2), (0, 2)])
    with pytest.raises(GraphMineError, match="walk multiplicity"):
        score(triangle, "katz_index", exclude_existing_edges=False, top_k=1)
    assert score(triangle, "katz_index")["result"]["candidate_count"] == 0


@pytest.mark.parametrize("restart", [.1, .15, .9])
def test_symmetric_rooted_pagerank_against_linear_solve(restart):
    graph, a = path()
    # The unrelated isolate is not among the requested roots.
    candidates = list(combinations(IDS[:5], 2))
    supplied = [list(x) for x in candidates] + [["0", 0], [0, "0"]]
    row = score(graph, "rooted_pagerank", candidate_pairs=supplied, exclude_existing_edges=False,
                method_parameters={"restart_probability": restart})
    transition = a[:5, :5] / a[:5, :5].sum(axis=1)[:, None]
    probability = np.linalg.solve(np.eye(5) - (1-restart) * transition.T, restart * np.eye(5))
    compare(row["result"]["pairs"], (probability + probability.T) / 2, candidates)
    assert row["diagnostics"]["roots"] == 5
    assert row["diagnostics"]["max_residual_over_restart"] <= 1e-9


def test_nonedge_filter_duplicate_pairs_cap_and_defaults():
    graph, _ = path()
    candidates = [[0, "0"], ["é", 0], [0, "é"], [0, "tail"]]
    row = score(graph, "katz_index", candidate_pairs=candidates, top_k=1)
    assert row["result"]["pairs"] == [{"source": 0, "target": "é", "score": .25}]
    assert row["result"]["candidate_count"] == 2 and not row["complete"]
    assert row["parameters"]["method_parameters"] == {"damping": .5, "max_path_length": 3}


def test_reject_bad_controls_and_isolated_roots():
    graph, _ = path()
    for method, params in [("katz_index", {"max_path_length": 7}), ("katz_index", {"damping": .2}),
                           ("katz_index", {"restart_probability": .5}),
                           ("rooted_pagerank", {"max_path_length": 2}),
                           ("rooted_pagerank", {"restart_probability": .01})]:
        with pytest.raises(GraphMineError):
            score(graph, method, method_parameters=params, candidate_pairs=[[0, "é"]])
    with pytest.raises(GraphMineError, match="positive degree"):
        score(graph, "rooted_pagerank")
    for invalid in [Graph.from_edges([(0, 1)], vertices=list(range(65))),
                    Graph.from_edges([(0, 1)], directed=True)]:
        with pytest.raises(GraphMineError):
            score(invalid, "katz_index")
    with pytest.raises(GraphMineError):
        score(graph, "jaccard")
