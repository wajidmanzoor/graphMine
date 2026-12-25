"""Explicit all-source GAPBS betweenness with the optional CPU worker."""
import pytest

from graphmine.exceptions import GraphMineError
from test_native_gapbs_extension import IDS, api, graph, observe_native_calls  # noqa: F401


@pytest.mark.parametrize("directed, normalized, pairs", [
    (True, False, [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 4), (3, 3)]),
    (True, True, [(0, 1), (1, 2), (2, 0), (1, 3), (3, 4)]),
    (False, False, [(0, 1), (1, 2), (2, 3), (4, 5)]),
    (False, True, [(0, 1), (0, 2), (0, 3), (1, 4), (2, 4), (3, 4), (4, 5)]),
    (True, True, []),
])
def test_brandes_source_scaling_and_endpoints(directed, normalized, pairs):
    from copy import deepcopy
    import networkx as nx

    ids = [0, "0", 2**62 + 1, -8, "Δ", 99, "isolated"]
    value = graph([(ids[i], ids[j], i + j + 1) for i, j in pairs], directed, ids)
    before = deepcopy(value.to_canonical())
    reference = nx.DiGraph() if directed else nx.Graph()
    reference.add_nodes_from(ids)
    reference.add_edges_from((ids[i], ids[j]) for i,j in pairs if i != j)
    expected = nx.betweenness_centrality(reference, normalized=normalized)
    mass = sum(max(0, d-1) for _, distances in nx.all_pairs_shortest_path_length(reference)
               for d in distances.values())
    row = api("betweenness-centrality", value, normalized=normalized)
    assert before == value.to_canonical()
    assert row["complete"] and row["quality"] == "numerical"
    assert row["ports"]["scores"]["value"] == row["result"]["vertices"]
    assert row["ports"]["scores"]["type"] == "vertex_scores"
    assert {v["vertex"]: v["score"] for v in row["result"]["vertices"]} == pytest.approx(expected, abs=1e-6)
    definition = row["result"]["score_definition"]
    assert not definition["include_endpoints"] and definition["source_set"] == "all_vertices"
    assert row["diagnostics"]["ordered_interior_mass"] == mass
    assert row["diagnostics"]["nonempty_sources"] == sum(bool(reference[v]) for v in reference)
    assert row["diagnostics"]["source_mass_verified"] and not row["diagnostics"]["sampled"]


def test_brandes_out_of_scope():
    value = graph([(0, "0", 1), ("0", IDS[2], 2)])
    for args in ({"weight_mode": "edge_weight"}, {"sample_size": 2}, {"sources": [0]}, {"targets": ["0"]}):
        with pytest.raises(GraphMineError):
            api("betweenness-centrality", value, **args)
    with pytest.raises(GraphMineError):
        api("betweenness-centrality", graph([(0, 1, 1)], vertices=list(range(65))))
