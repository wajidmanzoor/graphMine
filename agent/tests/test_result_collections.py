"""Group references preserve results, immutable hashes and port consumers."""
from copy import deepcopy
import hashlib
import json
import zipfile

import pytest

from graphmine._workflow_common import fingerprint
from graphmine.result_layout import compact_groups as library_compact
from graphmine.workflows import _resolve
from graphmine_agent.analytics_exports import export_csv, export_json, export_partial_json, report_bundle
from graphmine_agent.errors import AnalyticsError
from graphmine_agent.result_layout import LAYOUT, compact_groups
from graphmine_agent.workflow_compat import saved_result
from test_result_index import indexed_service  # noqa: F401


def legacy():
    rows = [{"group": i, "size": 3, "vertices": [i, "001", 9007199254740993]} for i in range(3)]
    return {"problem": "maximal-cliques", "parameters": {"minimum_clique_size": 3},
            "result": {"groups": deepcopy(rows), "count": 3, "count_is_exhaustive": True},
            "ports": {"groups": {"type": "vertex_groups", "value": rows, "complete": True}}}


@pytest.mark.parametrize("adapt", [compact_groups, library_compact])
def test_only_identical_collections_are_referenced(adapt):
    original = legacy(); before = deepcopy(original)
    output = adapt(original)
    assert output["collection_layout"] == LAYOUT
    assert output["result"] == {"groups": {"$port": "groups"}, "count": 3, "count_is_exhaustive": True}
    assert output["ports"] is original["ports"]
    assert original == before
    assert adapt(output) is output
    # Compare every field, order and identifier type, not just memberships/count.
    for replacement in [True, 0.0, "0", 1]:
        distinct = legacy(); distinct["result"]["groups"][0]["vertices"][0] = replacement
        assert adapt(distinct) is distinct
    distinct = legacy(); distinct["result"]["groups"].reverse()
    assert adapt(distinct) is distinct
    distinct = legacy(); distinct["result"]["groups"][0]["extra"] = "metadata"
    assert adapt(distinct) is distinct
    distinct = legacy(); distinct["result"]["other_groups"] = deepcopy(distinct["ports"]["groups"]["value"])
    assert adapt(distinct)["result"]["other_groups"] == distinct["result"]["other_groups"]


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(collection_layout="unknown-v2"),
    lambda r: r["ports"].clear(),
    lambda r: r["result"].update(groups={"$port": "missing"}),
    lambda r: r["ports"]["groups"].update(type="scalar"),
])
def test_invalid_references_are_rejected_in_both_readers(mutation):
    output = compact_groups(legacy()); mutation(output)
    for adapt in (compact_groups, library_compact):
        with pytest.raises(ValueError):
            adapt(output)
    with pytest.raises(AnalyticsError) as exc:
        saved_result({"result": output})
    assert exc.value.code == "data_integrity"


def test_legacy_load_search_export_and_chaining_leave_artifacts_unchanged(indexed_service):
    service, record, _ = indexed_service
    original = legacy()
    step = {"status": "completed", "result": original, "result_sha256": fingerprint(original)}
    record["validation"].update(workflow_hash="unchanged-workflow-hash")
    record["validation"]["plan"]["steps"][0].update(problem="maximal-cliques", input={"input": "main"})
    service._save(record)
    directory = service._directory(record)
    inputs = {"main": {"kind": "graph", "data": {"graph": {"directed": False},
              "vertices": [{"id": i} for i in [0, 1, 2, "001", 9007199254740993]], "edges": []}}}
    service._write(directory / "inputs.json", inputs)
    service._write(directory / "step-rank.json", step)
    service._write(directory / "result.json", {"steps": {"rank": step}})
    before = {p: p.read_bytes() for p in directory.glob("*.json")}
    loaded = service.result("indexed", step="rank")
    assert loaded["result_sha256"] == fingerprint(original)
    assert loaded["result_representation_sha256"] == fingerprint(loaded["result"])
    assert loaded["result_sha256"] != loaded["result_representation_sha256"]
    summary = service.result_summary("indexed", limit=2)["steps"]["rank"]
    assert summary["result"]["result"]["groups"] == {"$port": "groups"}
    assert summary["result"]["ports"]["groups"]["total_items"] == 3
    assert summary["result_representation_sha256"] == loaded["result_representation_sha256"]
    assert service.port_page("indexed", "rank", "groups", 0, 10, member='"001"')["items"] == original["ports"]["groups"]["value"]
    for artifact in (step, loaded):
        value, kind, _ = _resolve({"step": "rank", "port": "groups", "select": {"kind": "group_vertices", "index": 1}}, {}, {"rank": artifact})
        assert value == [1, "001", 9007199254740993] and kind == "vertex_set"
    for chosen_step in (None, "rank"):
        with export_json(service, "indexed", step=chosen_step) as stream:
            stream.seek(0); exported = json.load(stream)
            assert (exported["steps"]["rank"] if chosen_step is None else exported) == loaded
    with export_partial_json(service, "indexed") as stream:
        stream.seek(0); assert json.load(stream)["steps"]["rank"] == loaded
    with export_csv(service, "indexed", "rank", "groups") as stream:
        stream.seek(0); assert b"9007199254740993" in stream.read()
    with report_bundle(service, "indexed") as stream, zipfile.ZipFile(stream) as archive:
        assert json.loads(archive.read("result.json"))["steps"]["rank"] == loaded
        assert json.loads(archive.read("inputs.json")) == inputs
        manifest = json.loads(archive.read("manifest.json"))
        for name, meta in manifest["files"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == meta["sha256"]
    assert {p: p.read_bytes() for p in before} == before


def test_failed_steps_without_results_remain_readable(indexed_service):
    service, record, _ = indexed_service
    saved = {"steps": {"rank": {"status": "failed", "result": None}}}
    service._write(service._directory(record) / "result.json", saved)
    assert service.result_summary("indexed") == saved
