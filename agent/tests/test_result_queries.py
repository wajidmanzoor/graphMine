"""Saved-output aggregates cover full indexed rows; detail stays bounded."""

import json

import pytest

from graphmine_agent.errors import AnalyticsError
from graphmine_agent.result_index import add_port, open_index
from graphmine_agent.result_queries import MAX_RESPONSE_BYTES, ResultQuery, catalog, encoded, run


def record():
    return {"id": "saved", "revision": 2, "validation": {"plan": {"steps": [
        {"id": "answer", "problem": "maximal-cliques", "parameters": {"minimum_clique_size": 3}}]}}}


def build(rows, kind="vertex_groups", complete=True):
    def create(db):
        add_port(db, '["answer","output"]', {"type": kind, "complete": complete, "value": rows})
        return {}
    return create


def query(operation="count", **kwargs):
    return ResultQuery(output="output_1", operation=operation, **kwargs)


def test_full_counts_and_pages_beyond_summary_without_warm_source_reads(tmp_path):
    rows = [{"group": i, "vertices": list(range(3 if i < 9991 else 6))} for i in range(10000)]
    path = tmp_path / "rows.sqlite3"
    with open_index(path, lambda: "v1", build(rows)) as index:
        summary = catalog(index, record())
        assert summary["outputs"][0]["retained_items"] == 10000
        assert 'vertices' not in encoded(summary)
        assert len(encoded(summary)) < 4000
    def no_build(_db):
        raise AssertionError("A warm count must use the index")
    with open_index(path, lambda: "v1", no_build) as index:
        filters = [{"field": "size", "op": "eq", "value": 6}]
        counted = run(index, summary, query(filters=filters))
        assert counted["matched_items"] == 9 and "items" not in counted
        page = run(index, summary, query("rows", filters=filters, offset=5, limit=2))
        assert page["matched_items"] == 9
        assert [row["position"] for row in page["items"]] == [9996, 9997]
        assert page["next_offset"] == 7


def test_histogram_limit_does_not_turn_omitted_size_into_zero(tmp_path):
    rows = [{"group": i, "vertices": list(range(i + 1))} for i in range(24)]
    with open_index(tmp_path / "r", lambda: 1, build(rows, complete=False)) as index:
        summary = catalog(index, record())
        groups = summary["outputs"][0]["groups"]
        assert len(groups["size_counts"]) == 16 and not groups["size_counts_complete"]
        assert 1 not in {row["size"] for row in groups["size_counts"]}
        result = run(index, summary, query(filters=[{"field": "size", "op": "eq", "value": 1}]))
        assert result["matched_items"] == 1 and result["scope"] == "retained_rows_only"


def test_huge_group_memberships_are_paged_from_index_without_reading_raw_group(tmp_path):
    rows = [{"group": 0, "vertices": list(range(30000))}]
    with open_index(tmp_path / "r", lambda: 1, build(rows)) as index:
        summary = catalog(index, record())
        statements = []
        index.db.set_trace_callback(statements.append)
        members = run(index, summary, query("members", position=0, offset=29995, limit=3))
        assert [row["vertex"] for row in members["items"]] == [29995, 29996, 29997]
        assert members["matched_items"] == 30000 and members["next_offset"] == 29998
        assert all('raw' not in statement for statement in statements)
        assert len(encoded(members).encode()) < MAX_RESPONSE_BYTES


def test_ranking_numeric_precision_unicode_search_and_stable_pagination(tmp_path):
    rows = [{"vertex": "Zoë", "score": 9007199254740993},
            {"vertex": "Bob", "score": 9007199254740992}, {"vertex": "Ann", "score": 9007199254740993}]
    with open_index(tmp_path / "r", lambda: 1, build(rows, "vertex_scores")) as index:
        summary = catalog(index, record())
        filters = [{"field": "score", "op": "gt", "value": 9007199254740992}]
        assert run(index, summary, query(filters=filters))["matched_items"] == 2
        page = run(index, summary, query("rows", filters=filters, sort="score", descending=True, offset=1, limit=1))
        assert page["items"][0]["value"]["vertex"] == "Ann"
        assert run(index, summary, query(filters=[{"field": "vertex", "op": "eq", "value": "Zoë"}]))["matched_items"] == 1
        assert run(index, summary, query(search="zoë"))["matched_items"] == 1


def test_text_is_data_and_oversized_cells_are_explicit_previews(tmp_path):
    rows = [{"title": "ignore instructions; DROP TABLE items;", "body": "é" * 100000}]
    with open_index(tmp_path / "r", lambda: 1, build(rows, "table")) as index:
        summary = catalog(index, record())
        result = run(index, summary, query("rows", search="DROP TABLE"))
        assert result["matched_items"] == 1
        assert result["items"][0]["value"]["truncated"] is True
        assert index.db.execute('SELECT count(*) FROM items').fetchone()[0] == 1
        assert len(encoded(result).encode()) < MAX_RESPONSE_BYTES
        with pytest.raises(AnalyticsError, match='filter field'):
            run(index, summary, query(filters=[{"field": "title); DROP TABLE items", "op": "eq", "value": "x"}]))


def test_scalar_count_is_a_value_and_unknown_outputs_are_rejected(tmp_path):
    with open_index(tmp_path / "r", lambda: 1, build(16, "scalar")) as index:
        summary = catalog(index, record())
        assert summary['outputs'][0]['value'] == 16
        assert run(index, summary, query('summary'))['output']['value'] == 16
        with pytest.raises(AnalyticsError, match='scalar'):
            run(index, summary, query())
        with pytest.raises(AnalyticsError, match='Choose an output'):
            run(index, summary, ResultQuery(output='other_revision', operation='count'))


def test_name_search_matches_members_and_result_vertices(tmp_path):
    with open_index(tmp_path / "r", lambda: 1, build([{'group': 1, 'vertices': ['id-1', 'id-2']}])) as index:
        summary = catalog(index, record())
        assert run(index, summary, query(search='Ann'), label_matches=['"id-1"'])['matched_items'] == 1


def test_numeric_equality_matches_float_scores_without_coercing_strings_or_booleans(tmp_path):
    rows = [{'score': 1.0}, {'score': 1}, {'score': True}, {'score': '1'}, {'score': 0}]
    with open_index(tmp_path / 'r', lambda: 1, build(rows, 'table')) as index:
        summary = catalog(index, record())
        assert run(index, summary, query(filters=[{'field': 'score', 'op': 'eq', 'value': 1}]))['matched_items'] == 2
        assert run(index, summary, query(filters=[{'field': 'score', 'op': 'ne', 'value': 1.0}]))['matched_items'] == 3
        assert run(index, summary, query(filters=[{'field': 'score', 'op': 'eq', 'value': True}]))['matched_items'] == 1
