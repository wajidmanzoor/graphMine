"""Bounded, typed inspection of complete saved outputs through their row index.

The model selects operations and filters. SQL, counts, scope and result text
are application-owned. No model-generated expressions or source queries run.
"""

import json
import math
import sqlite3
import time
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from .errors import AnalyticsError

MAX_OUTPUTS = 24
MAX_RESPONSE_BYTES = 16000
Scalar = StrictStr | StrictInt | StrictFloat | StrictBool | None


class ResultFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(min_length=1, max_length=100)
    op: Literal["eq", "ne", "lt", "le", "gt", "ge"]
    value: Scalar


class ResultQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str = Field(min_length=1, max_length=100)
    operation: Literal["summary", "count", "rows", "members"]
    filters: list[ResultFilter] = Field(default_factory=list, max_length=8)
    search: str = Field(default="", max_length=200)
    sort: str | None = Field(default=None, max_length=100)
    descending: bool = False
    offset: int = Field(default=0, ge=0, le=10000000)
    limit: int = Field(default=10, ge=1, le=20)
    position: int | None = Field(default=None, ge=0)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def bounded(value, budget=800):
    """A preview never silently becomes an exact value."""
    raw = encoded(value)
    if len(raw.encode()) <= budget:
        return value
    return {"preview": raw[:max(0, budget // 4 - 40)], "truncated": True}


@contextmanager
def query_time(db, seconds=10):
    deadline = time.monotonic() + seconds
    db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
    try:
        yield
    except sqlite3.OperationalError as error:
        if "interrupted" in str(error):
            raise AnalyticsError("Reading this saved output exceeded the query time limit. Narrow the search and retry.",
                                 "result_query_timeout", 408) from error
        raise
    finally:
        db.set_progress_handler(None, 0)


def catalog(index, record):
    """Summaries contain no membership lists or unbounded result rows."""
    rows = index.db.execute("SELECT name,metadata,total,is_list FROM ports ORDER BY name LIMIT ?", (MAX_OUTPUTS + 1,)).fetchall()
    plans = {step["id"]: step for step in record["validation"]["plan"]["steps"]}
    outputs = []
    for number, (name, raw, total, is_list) in enumerate(rows[:MAX_OUTPUTS]):
        step, port = json.loads(name)
        metadata, plan = json.loads(raw), plans.get(step, {})
        fields = metadata.get("query_fields", [])
        if metadata.get("type") == "vertex_groups":
            fields = [row for row in fields if row["name"] != "size"]
            summary = metadata["group_summary"]
            fields.insert(0, {"name": "size", "types": ["int"], "present": total,
                              "minimum": summary["smallest"], "maximum": summary["largest"]})
        row = {"id": f"output_{number + 1}", "step": step, "port": port,
               "problem": plan.get("problem"), "parameters": bounded(plan.get("parameters", {}), 800),
               "type": metadata.get("type"), "retained_items": total,
               "complete": metadata.get("complete") is True, "is_list": bool(is_list),
               "quality": metadata.get("query_quality", "unspecified"),
               "fields": fields[:16], "fields_omitted": max(0, len(fields) - 16) + metadata.get("query_fields_omitted", 0)}
        if "group_summary" in metadata:
            row["groups"] = {**metadata["group_summary"], "size_counts": metadata.get('query_size_counts', []),
                             "size_counts_complete": metadata.get('query_size_counts_complete', False)}
            row["groups"] = {**row["groups"], "largest_groups": [
                {"position": position, "size": size} for position, size in index.db.execute(
                    "SELECT position,size FROM items WHERE port=? ORDER BY size DESC,position LIMIT 3", (name,))]}
        if not is_list:
            scalar = index.db.execute("SELECT raw FROM items WHERE port=? AND position=0", (name,)).fetchone()
            if scalar:
                row["value"] = bounded(json.loads(scalar[0]), 600)
        # Count ports can be complete even when membership ports are partial.
        if len(encoded([*outputs, row]).encode()) > MAX_RESPONSE_BYTES - 2000:
            break
        outputs.append(row)
    total = index.db.execute("SELECT count(*) FROM ports").fetchone()[0]
    return {"workflow_id": record["id"], "revision": record["revision"], "outputs": outputs,
            "outputs_omitted": total - len(outputs),
            "scope": "Counts and filters cover retained saved rows. Only complete outputs establish full-result counts."}


def compare(raw, operation, value):
    left, right = json.loads(raw), json.loads(value)
    if operation in ("eq", "ne"):
        # Numeric filters compare values without converting large integers to
        # SQLite REAL. Keep strings and booleans distinct from numbers.
        numeric = type(left) in (int, float) and type(right) in (int, float)
        equal = left == right if numeric else encoded(left) == encoded(right)
        return int(equal if operation == "eq" else not equal)
    if type(left) not in (int, float) or type(right) not in (int, float):
        return 0
    return int({"lt": lambda: left < right, "le": lambda: left <= right,
                "gt": lambda: left > right, "ge": lambda: left >= right}[operation]())


def run(index, description, query, *, label_matches=()):
    """Query the whole index, then bound only the returned detail."""
    output = next((row for row in description["outputs"] if row["id"] == query.output), None)
    if output is None:
        raise AnalyticsError("Choose an output from this result's summary.", "invalid_selection")
    name = encoded([output["step"], output["port"]])
    fields = {row["name"]: row for row in output["fields"]}
    group = output["type"] == "vertex_groups"
    if not output["is_list"] and query.operation != "summary":
        raise AnalyticsError("This output is a scalar; inspect its summary value.", "invalid_selection")
    if query.position is not None and query.operation != "members":
        raise AnalyticsError("Use the members operation to inspect a selected group position.", "invalid_filter")
    if query.operation == "summary" and (query.filters or query.search):
        raise AnalyticsError("Use count or rows to inspect a filtered output.", "invalid_filter")
    if query.sort is not None and query.sort not in fields:
        raise AnalyticsError("Choose a sort field listed for this output.", "invalid_filter")
    clauses, params = ["i.port=?"], [name]
    index.db.create_function("gm_compare", 3, compare, deterministic=True)
    for predicate in query.filters:
        if predicate.field not in fields:
            raise AnalyticsError("Choose a filter field listed for this output.", "invalid_filter")
        if isinstance(predicate.value, str) and len(predicate.value) > 500:
            raise AnalyticsError("The filter value is too long.", "invalid_filter")
        if isinstance(predicate.value, float) and not math.isfinite(predicate.value):
            raise AnalyticsError("Filters need finite numeric values.", "invalid_filter")
        if predicate.op not in ("eq", "ne") and type(predicate.value) not in (int, float):
            raise AnalyticsError("Range filters require a number.", "invalid_filter")
        if group and predicate.field == "size":
            if type(predicate.value) is not int or not 0 <= predicate.value < 2**63:
                raise AnalyticsError("Group size filters require a nonnegative integer.", "invalid_filter")
            operator = {"eq": "=", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[predicate.op]
            clauses.append(f"i.size{operator}?"); params.append(predicate.value)
        elif predicate.op == "eq" and type(predicate.value) not in (int, float):
            clauses.append("EXISTS (SELECT 1 FROM fields f WHERE f.port=i.port AND f.position=i.position AND f.name=? AND f.exact=?)")
            params.extend((predicate.field, json.dumps(predicate.value, sort_keys=True)))
        else:
            clauses.append("EXISTS (SELECT 1 FROM fields f WHERE f.port=i.port AND f.position=i.position AND f.name=? AND gm_compare(f.exact,?,?))")
            params.extend((predicate.field, predicate.op, encoded(predicate.value)))
    if query.search:
        search = ["instr(i.search,?)>0"]
        params.append(query.search.casefold())
        if label_matches:
            placeholders = ",".join("?" for _ in label_matches)
            if group:
                search.append(f"EXISTS (SELECT 1 FROM members m WHERE m.port=i.port AND m.position=i.position AND m.vertex IN ({placeholders}))")
            else:
                search.append(f"EXISTS (SELECT 1 FROM fields f WHERE f.port=i.port AND f.position=i.position AND f.name IN ('vertex','source','target','entity') AND f.exact IN ({placeholders}))")
            params.extend(label_matches)
        clauses.append("(" + " OR ".join(search) + ")")
    condition = " AND ".join(clauses)
    response = {"workflow_id": description["workflow_id"], "revision": description["revision"],
                "output": output, "query": query.model_dump(), "scope": "all_saved_rows" if output["complete"] else "retained_rows_only"}
    with query_time(index.db):
        if query.operation == "summary":
            return response
        if query.operation == "members":
            if not group or query.position is None or query.position >= output["retained_items"]:
                raise AnalyticsError("Choose an existing group position from this output.", "invalid_selection")
            if query.filters or query.search or query.sort:
                raise AnalyticsError("A membership page selects one group; it cannot also filter groups.", "invalid_filter")
            total = index.db.execute("SELECT size FROM items WHERE port=? AND position=?", (name, query.position)).fetchone()[0]
            rows = index.db.execute("SELECT ordinal,vertex FROM members WHERE port=? AND position=? ORDER BY ordinal LIMIT ? OFFSET ?",
                                    (name, query.position, query.limit, query.offset)).fetchall()
            items = [{"position": position, "vertex": bounded(json.loads(raw), 600)} for position, raw in rows]
            response.update(matched_items=total, items=items, next_offset=query.offset + len(items) if query.offset + len(items) < total else None)
        else:
            count = index.db.execute("SELECT count(*) FROM items i WHERE " + condition, params).fetchone()[0]
            response["matched_items"] = count
            if query.operation == "rows":
                order, order_params = "i.position", []
                if query.sort:
                    direction = "DESC" if query.descending else "ASC"
                    if group and query.sort == "size":
                        order = f"i.size {direction},i.position"
                    else:
                        order = f"(SELECT f.rank FROM fields f WHERE f.port=i.port AND f.position=i.position AND f.name=?) {direction} NULLS LAST,i.position"
                        order_params = [query.sort]
                # Group rows use their small indexed metadata, never a huge raw membership list.
                selected = "i.position,i.size" if group else "i.position,i.raw"
                rows = index.db.execute("SELECT " + selected + " FROM items i WHERE " + condition + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                                        [*params, *order_params, query.limit, query.offset]).fetchall()
                items = [{"position": position, "size": value} if group else {"position": position, "value": bounded(json.loads(value), 600)}
                         for position, value in rows]
                response.update(items=items, next_offset=query.offset + len(items) if query.offset + len(items) < count else None)
    # A large single cell or long output schema must not defeat the response cap.
    while len(encoded(response).encode()) > MAX_RESPONSE_BYTES and response.get("items"):
        response["items"].pop()
        response["next_offset"] = query.offset + len(response["items"])
    if len(encoded(response).encode()) > MAX_RESPONSE_BYTES or (response.get("next_offset") is not None and not response.get("items")):
        raise AnalyticsError("The result description exceeds the inspection response limit.", "result_response_limit", 413)
    return response
