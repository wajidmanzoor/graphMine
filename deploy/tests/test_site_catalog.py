"""Public catalog generation must preserve runnable membership and reader links."""

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    spec = importlib.util.spec_from_file_location("site_catalog_builder", ROOT / "tools/build_site_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_public_explorer_contract_and_formal_links_match_runnable_catalog(builder):
    document = builder.build(builder.native_catalog(None, False))
    published = builder.public_document(document)
    runnable = json.loads((ROOT / "catalog/problems.json").read_text())
    assert {row["id"] for row in published["operations"]} == {
        identifier for family in runnable.values() for identifier in family
    }
    topics = {row["id"]: row for row in published["problems"]}
    for family in published["families"]:
        assert set(family["operations"]) == set(runnable[family["id"]])
    for operation in published["operations"]:
        topic = topics[operation["problem_id"]]
        assert operation["id"] in topic["operation_ids"]
        assert operation["problem_id"] == runnable[operation["family"]][operation["id"]]["topic"]
    for topic in topics.values():
        if topic["contract"]:
            spec = json.loads((ROOT / topic["contract"]).read_text())
            assert spec["topic_id"] == topic["id"]
            assert topic["spec"] == spec


def test_family_pages_and_explorer_anchors_use_current_public_paths(builder):
    document = builder.build(builder.native_catalog(None, False))
    pages = builder.generated_pages(document)
    expected = {f"problem/families/{family['id']}.md" for family in document["families"]}
    assert expected <= pages.keys()
    assert not any(path.startswith("topic/") for path in pages)
    explorer = pages["problem/explorer.md"]
    for topic in document["topics"]:
        assert f'id="problem/{topic["id"]}"' in explorer
        family_page = pages[f"problem/families/{topic['family']}.md"]
        assert f"{{#{topic['id']}}}" in family_page
        assert f"../problem/families/{topic['family']}.md#{topic['id']}" in pages["library/backends.md"]


def test_native_snapshot_cannot_be_rebound_to_changed_source(builder, tmp_path, monkeypatch):
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps({"source_sha256": {"source.cpp": "old"}, "catalog": {}}))
    monkeypatch.setattr(builder, "SNAPSHOT", snapshot)
    monkeypatch.setattr(builder, "runtime_sources", lambda: {"source.cpp": "changed"})
    with pytest.raises(SystemExit, match="Native sources changed"):
        builder.native_catalog(None, False)
