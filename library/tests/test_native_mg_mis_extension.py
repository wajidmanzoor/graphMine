"""Original single-device MG-MIS with independent maximality checks."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, run
from graphmine.exceptions import GraphMineError
from test_native_ecl_extension import fixture
from test_native_graphblast_extension import observe  # noqa: F401


def execute(graph, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run("maximal-independent-set", graph, backend="mg-mis", device="gpu",
              parameters=parameters, budget=Budget(timeout_seconds=15))
    assert before == graph.to_canonical()
    assert row["backend"]["source_commit"] == "db7fb2355ac68c3cf96dd2b672ead516c33bf50f"
    assert row["backend"]["id"] == "mg-mis" and row["backend"]["runtime"] == "native"
    assert row["backend"]["device"] == "gpu" and not row["backend"]["python_runtime_required"]
    assert row["quality"] == "exact" and row["complete"] and row["result"]["maximal"]
    assert row["diagnostics"]["maximum_cardinality_claimed"] is False
    assert row["parameters"]["random_seed"] is row["diagnostics"]["random_seed"] is None
    selected = row["ports"]["vertices"]["value"]
    assert selected == row["result"]["vertices"] and len(set(selected)) == row["result"]["size"]
    return selected


def test_multiple_blocks_with_typed_ids_and_duplicate_edges():
    edges = [(i, (i + 1) % 1025) for i in range(1025)] + [(i, (i+11) % 1025) for i in range(1025)]
    edges += [(0, 0), (0, 1), (1, 0), (2, 9), (1025, 1025)]
    graph, reference = fixture(1026, edges)
    selected = execute(graph)
    assert "v1025" in selected
    assert nx.is_dominating_set(reference, selected)
    assert reference.subgraph(selected).number_of_edges() == 0


def test_edgeless_projection_and_mixed_vertex_types():
    graph, reference = fixture(8, [(0, 0), (4, 4)])
    assert set(execute(graph)) == set(reference)
    assert set(execute(graph, random_seed=None)) == set(reference)


def test_reject_unsupported_input():
    with pytest.raises(GraphMineError) as exc:
        execute(fixture(5, [(0, 1)])[0], random_seed=42)
    assert exc.value.code == "unsupported_input"
    with pytest.raises(GraphMineError):
        execute(fixture(5, [(0, 1)], directed=True)[0])
