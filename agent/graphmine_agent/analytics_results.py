"""Revision-checked saved result access, bounded summaries and indexed pages."""

from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
from contextlib import closing

from .database import RecordNotFound
from .errors import AnalyticsError

# Longer outputs reach the browser in pages instead of all at once.
SUMMARY_ITEMS = 2000


def _matches(row, search):
    """Same rules as the results table: "field:value" is exact, text is a substring."""
    scoped = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*):(.*)", search.strip(), re.DOTALL)
    if scoped:
        try:
            expected = json.loads(scoped.group(2).strip())
        except ValueError:
            expected = scoped.group(2).strip()
        return (
            isinstance(row, dict)
            and scoped.group(1) in row
            and _key(row[scoped.group(1)]) == _key(expected)
        )
    return search.strip().casefold() in json.dumps(row, ensure_ascii=False).casefold()


def _sort_key(value):
    return (
        (0, value)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else (1, _key(value))
    )


def _key(value):
    return json.dumps(value, sort_keys=True)


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class AnalyticsResults:
    """Result access used by the workflow service's owned ledger and cache."""

    def result(self, workflow_id, *, step=None, expected_revision=None):
        """A caller-owned copy of a saved result."""
        return copy.deepcopy(self._saved(workflow_id, step=step, expected_revision=expected_revision))

    def _saved(self, workflow_id, *, step=None, expected_revision=None):
        """The shared, cached parse of a saved result; callers must not modify it."""
        return self._read_result(self._result_path(workflow_id, step=step, expected_revision=expected_revision))

    def _result_path(self, workflow_id, *, step=None, expected_revision=None):
        record = self.get(workflow_id)
        if expected_revision is not None and record["revision"] != expected_revision:
            raise AnalyticsError("This analysis revision changed. Reopen the analysis to load its current result.", "revision_conflict", 409)
        from .admin_data import touch
        touch(self.database, "workflow", workflow_id)
        if step is not None and step not in {
            s["id"] for s in record["validation"]["plan"]["steps"]
        }:
            raise RecordNotFound("Unknown workflow step")
        if step is None and record["status"] not in ("completed", "failed"):
            raise AnalyticsError(
                "The workflow has no completed result", "result_unavailable", 409
            )
        if (
            step is not None
            and record["steps"].get(step, {}).get("status") != "completed"
        ):
            raise AnalyticsError(
                "This step has no completed result in the current execution",
                "result_unavailable",
                409,
            )
        path = self._directory(record) / (
            f"step-{step}.json" if step else "result.json"
        )
        if not path.is_file():
            raise RecordNotFound("No saved result for this workflow revision")
        return path

    def _indexed(self, workflow_id, *, step=None, expected_revision=None):
        from .result_index import build_workflow, file_stamp, open_index

        path = self._result_path(workflow_id, step=step, expected_revision=expected_revision)
        def stamp():
            current = self._result_path(workflow_id, step=step, expected_revision=expected_revision)
            if current != path:
                raise AnalyticsError("This analysis revision changed. Reopen its results.", "revision_conflict", 409)
            return file_stamp(path)
        def build(db):
            with path.open("rb") as handle:
                size = os.fstat(handle.fileno()).st_size
                if self.settings.max_result_bytes is not None and size > self.settings.max_result_bytes:
                    raise AnalyticsError("Workflow artifact exceeds the byte budget", "resource_limit")
                raw = handle.read(size + 1)
            if len(raw) != size:
                raise AnalyticsError("The result changed while it was being read.", "revision_conflict", 409)
            try:
                saved = json.loads(raw)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise AnalyticsError("The saved result could not be read.", "data_integrity", 409) from exc
            return build_workflow(db, saved)
        return open_index(path.with_suffix(".rows.sqlite3"), stamp, build)

    def _read_result(self, path):
        """Share immutable parses only while their byte budget permits."""
        from .workflow_compat import saved_result

        value = saved_result(self.result_cache.read(path, self.settings.max_result_bytes))
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT backend_id FROM neo4j_result_backends WHERE artifact=?", (str(path.relative_to(self.root)),)).fetchone()
        return {**value, "backend_id": row[0]} if row else value

    def result_summary(self, workflow_id, limit=SUMMARY_ITEMS, *, expected_revision=None):
        """Read a bounded summary from the saved artifact's row index."""
        with self._indexed(workflow_id, expected_revision=expected_revision) as index:
            return index.summary(limit)

    def inspect_outputs(self, workflow_id, *, expected_revision):
        from .result_queries import catalog
        record = self.get(workflow_id)
        with self._indexed(workflow_id, expected_revision=expected_revision) as index:
            return catalog(index, record)

    def inspect_output(self, workflow_id, query, *, expected_revision):
        from .result_queries import ResultQuery, catalog, run
        query = ResultQuery.model_validate(query)
        record = self.get(workflow_id)
        matches = []
        if query.search:
            labels = self._labels(record)
            matches = [key for key, value in labels.items() if query.search.casefold() in value.casefold()]
            if len(matches) > 100:
                raise AnalyticsError("That name matches too many saved entities. Use a more specific search.", "invalid_filter")
        with self._indexed(workflow_id, expected_revision=expected_revision) as index:
            return run(index, catalog(index, record), query, label_matches=matches)

    def group_graph(
        self, workflow_id, step, port, index, *, vertex_limit=2000, edge_limit=10000, expected_revision=None
    ):
        """One returned group with its connections, read from the full input graph.

        Members come from the saved result, so a group is never limited to what a
        bounded preview happened to include.
        """
        record = self.get(workflow_id)
        if expected_revision is not None and record["revision"] != expected_revision:
            raise AnalyticsError("This analysis revision changed. Reopen its results.", "revision_conflict", 409)
        with self._indexed(workflow_id, step=step, expected_revision=record["revision"]) as indexed:
            output, total, _ = indexed.metadata(_json(["", port]))
            if output.get("type") != "vertex_groups" or not 0 <= index < total:
                raise AnalyticsError("This output has no group at that position", "invalid_selection")
            members = indexed.page(_json(["", port]), index, 1)["items"][0].get("vertices", [])
        plan = record["validation"]["plan"]
        steps, current, alias = {s["id"]: s for s in plan["steps"]}, step, None
        for _ in range(len(steps)):  # Derived graphs keep their input's vertex IDs.
            source = steps.get(current, {}).get("input", {})
            if "input" in source:
                alias = source["input"]
                break
            current = source.get("step")
        inputs = json.loads((self._directory(record) / "inputs.json").read_text())
        graph = (inputs.get(alias) or {}).get("data")
        if not isinstance(graph, dict) or not isinstance(graph.get("vertices"), list):
            raise AnalyticsError(
                "The group's input graph is not available", "result_unavailable", 409
            )
        wanted = {_key(vertex) for vertex in members}
        vertices = [v for v in graph["vertices"] if _key(v.get("id")) in wanted]
        shown = {_key(v["id"]) for v in vertices[:vertex_limit]}
        edges = [
            edge
            for edge in graph.get("edges", [])
            if _key(edge.get("source")) in shown and _key(edge.get("target")) in shown
        ]
        return {
            "graph": graph.get("graph", {}),
            "vertex_count": len(members),
            "edge_count": len(edges),
            "vertices": vertices[:vertex_limit],
            "edges": edges[:edge_limit],
            "vertices_truncated": len(vertices) > vertex_limit,
            "edges_truncated": len(edges) > edge_limit,
            "group": {"step": step, "port": port, "index": index},
        }

    def group_memberships(self, workflow_id, step, port, vertices, *, expected_revision=None):
        """Membership counts across all retained groups for a bounded set of IDs."""
        with self._indexed(workflow_id, step=step, expected_revision=expected_revision) as index:
            return index.memberships(_json(["", port]), vertices)

    def port_page(
        self,
        workflow_id,
        step,
        port,
        offset,
        limit,
        search=None,
        sort=None,
        descending=False,
        min_size=None,
        max_size=None,
        member=None,
        expected_revision=None,
    ):
        with self._indexed(workflow_id, step=step, expected_revision=expected_revision) as index:
            return index.page(_json(["", port]), offset, limit, search=search, sort=sort,
                              descending=descending, min_size=min_size, max_size=max_size, member=member)
