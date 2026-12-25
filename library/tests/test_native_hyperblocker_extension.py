"""Exact HyperBlocker GPU equality plans over typed record attributes."""
from copy import deepcopy
from itertools import combinations
import unicodedata

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


PIN = "8f50c31e0a5b796624b9c709e623e503c8aee968"
IDS = [0, "0", 2**62 + 7, "Δ", -2]


def eq(field="v", **kwargs):
    return dict(field=field, operator="eq", **kwargs)


def execute(rows, rules=None, **extra):
    ids = IDS[:len(rows)] if len(rows) <= len(IDS) else list(range(len(rows)))
    graph = Graph({"graph": {"id": "test", "directed": True, "allows_self_loops": False,
                              "allows_parallel_edges": False},
                   "vertices": [{"id": i, "attributes": row} for i, row in zip(ids, rows, strict=True)],
                   "edges": [{"id": "ignored", "source": ids[0], "target": ids[-1]}] if len(ids) > 1 else []})
    rules = rules if rules is not None else [{"id": -2, "all": [eq()]}]
    args = {"task": "blocking", "blocking_rules": rules, **extra}
    before = deepcopy((graph.to_canonical(), args))
    row = run("entity-resolution", graph, backend="hyperblocker", parameters=args, device="gpu",
              budget=Budget(timeout_seconds=15))
    assert (graph.to_canonical(), args) == before
    assert row["backend"]["id"] == "hyperblocker" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == PIN and row["complete"] and row["result"]["complete"]
    assert row["diagnostics"]["execution_plans"] == len(rules) and row["diagnostics"]["pairs_verified"]
    candidates = row["result"]["candidate_pairs"]
    port = row["ports"]["candidates"]
    assert port["value"] == candidates and port["type"] == "record_pair_collection" and port["complete"]
    assert "resolved_entity_id" not in row["result"] and "match_decision" not in row["result"]
    total = len(ids)*(len(ids)-1)//2
    assert row["result"]["reduction_ratio"] == pytest.approx(1 - len(candidates)/total if total else 0)
    return [(c["source"], c["target"], c["rule_ids"]) for c in candidates]


def test_nfkc_conjunction_and_all_matching_rule_ids():
    names = ["Straße", "STRASSE", "Ｓｔｒａｓｓｅ", "unrelated", "strasse"]
    zones = [1, 1, 3, 1, 4]
    normalized = [unicodedata.normalize("NFKC", name).casefold() for name in names]
    rows = [{"v": name, "meta": {"zone": zone}} for name, zone in zip(names, zones, strict=True)]
    name = eq(normalization="nfkc_casefold")
    rules = [{"id": 0, "all": [name]}, {"id": "0", "all": [name, eq("meta.zone")]}]
    assert execute(rows, rules) == [(IDS[i], IDS[j], [0, "0"] if zones[i] == zones[j] else [0])
                                    for i, j in combinations(range(5), 2) if normalized[i] == normalized[j]]


def test_scalars_remain_distinct_and_signed_zero_matches():
    values = [0, False, 0.0, -0.0, "0", None, None, True, 1, 2**62+1, 2**62+2, 2**62+1, 0]
    assert execute([{"v": v} for v in values]) == [
        (i, j, [-2]) for i, j in combinations(range(len(values)), 2)
        if type(values[i]) is type(values[j]) and values[i] == values[j]]


def test_missing_optional_and_escaped_fields():
    value = "a\x00β\r\n    - [0, 1]"
    rows = [{"v": value}, {}, {"v": value}, {}, {"v": "a"}]
    assert execute(rows, [{"id": "k", "all": [eq(optional=True)]}]) == [(IDS[0], IDS[2], ["k"])]


def test_singleton_and_maximum_encoded_width():
    assert execute([{"v": None}]) == []
    assert execute([{"v": "a"*509}, {"v": "a"*509}]) == [(0, "0", [-2])]


def test_record_rule_and_predicate_limits():
    rows = [{"v": i % 251} for i in range(256)]
    rules = [{"id": i, "all": [eq()] * (16 if i == 0 else 1)} for i in range(16)]
    assert execute(rows, rules) == [(i, i+251, list(range(16))) for i in range(5)]


def test_out_of_scope_refused():
    rows = [{"v": "A"}, {"v": "B"}]
    for bad in ({"task": "resolution", "match_decision_rule": {"all": [eq()]}},
                {"solution_quality": "approximate"}, {"clustering_policy": "correlation_clustering"},
                {"rules": [{"id": 0, "all": [{"field": "v", "operator": "shared_token"}]}]},
                {"rules": [{"id": i, "all": [eq()]} for i in range(17)]},
                {"rules": [{"id": 0, "all": [eq()]*17}]}):
        with pytest.raises(GraphMineError):
            execute(rows, **bad)
    for bad in (rows*129, [{"v": [1]}], [{"v": {}}], [{"v": "a"*510}], [{}]):
        with pytest.raises(GraphMineError):
            execute(bad)
