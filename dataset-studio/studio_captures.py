"""GraphMine conversations as one private Dataset Studio dataset per account.

GraphMine writes every question, model call and piece of feedback to
``<store>/captures/users/<account id>/`` (see ``graphmine_agent.capture``).
This module

- signs people in with their GraphMine account, reading the account store
  read-only, and
- turns one account's captures into a dataset in the reusable layout: one
  training row per successful model call, holding the exact messages the model
  received and its raw output as the target. The user's feedback, the answer
  they saw and the data the question ran on travel with each row for review.

Captured calls never change, so rows are only ever appended: byte offsets that
an open dataset already indexed stay valid. Only the account that asked the
questions and explicitly named reviewers/editors may open its dataset.
Supervisors can review every account's captures.
"""

from __future__ import annotations

import hashlib
import fcntl
import json
import os
import re
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from studio_capture_review import display_names

PREFIX = "graphmine-captures__"
FORMAT = "graphmine-studio-captures-v1"
STAGE_SCHEMAS = {"route": "AnalyticsRoute", "plan": "AnalyticsPlan", "answer": "AnalyticsAnswer"}
# Planning stages run on the planner model; the answer is the analyst's.
ADAPTERS = {"route": "planner", "plan": "planner", "answer": "analyst"}
STAGE_ORDER = ("route", "plan", "answer")
FEEDBACK_FIELDS = ("id", "category", "rating", "right_analysis", "answer_quality", "failure_tags",
                   "what_went_wrong", "expected_behavior", "source", "created_at")
REVIEW_VERSION = 7


def feedback_values(items):
    values = set()
    for item in items or []:
        quality = item.get("answer_quality") if item.get("answer_quality") is not None else item.get("rating")
        if item.get("category") == "correction" or item.get("expected_behavior"):
            values.add("correction")
        if item.get("right_analysis") is False:
            values.add("wrong analysis")
        if isinstance(quality, int) and 1 <= quality <= 2:
            values.add("low quality")
        if item.get("failure_tags"):
            values.add("failure tag")
        values.add("note" if item.get("category") == "note" and item.get("right_analysis") is None
                   and quality is None and not item.get("failure_tags") else "feedback")
    return values or {"no feedback"}


def feedback_priority(items):
    order = ("correction", "wrong analysis", "low quality", "failure tag", "feedback", "note", "no feedback")
    return min(order.index(value) for value in feedback_values(items))


def skipped_top_card(capture):
    return any(choice.get("chosen") and choice.get("chose_top_ranked") is False
               for choice in capture.get("calculation_choices", []))


def matches_exchange(capture, row):
    evidence = row.get("evidence") or {}
    provenance = (row.get("source_review") or {}).get("provenance") or {}
    identity = {**provenance, **evidence}
    workflow = (capture.get("workflow") or {}).get("id")
    return bool(
        (identity.get("workflow_id") and identity["workflow_id"] == workflow)
        or (identity.get("session_id") and identity.get("turn_id")
            and identity["session_id"] == capture.get("session_id") and identity["turn_id"] == capture.get("turn_id"))
        or (identity.get("result_sha256") and identity["result_sha256"] in capture.get("result_hashes", []))
    )


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)[:128] or "_"


def dataset_key(account_id: str) -> str:
    return PREFIX + _safe(account_id)


def key_owner(key: str) -> str | None:
    """The account a capture dataset belongs to, or None for any other dataset."""
    return key[len(PREFIX):] if key.startswith(PREFIX) else None


def _digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class GraphMineAccounts:
    """GraphMine sign-in and capture location, from the GraphMine data root."""

    def __init__(self, store: Path):
        self.store = store.resolve()
        self.database = self.store / "agent.sqlite3"
        self.captures = Path(os.environ.get("GRAPHMINE_CAPTURE_ROOT") or self.store / "captures").resolve()
        self._dummy = None

    @property
    def available(self) -> bool:
        return self.database.is_file()

    def verify(self, username: str, password: str) -> dict | None:
        """The GraphMine account for these credentials, or None. Never writes the store."""
        from graphmine_agent.accounts import password_hash, password_matches

        name = (username or "").strip().lower()
        row = None
        if self.available and name:
            with closing(sqlite3.connect(f"file:{self.database}?mode=ro", uri=True, timeout=10)) as db:
                try:
                    columns = {item[1] for item in db.execute("PRAGMA table_info(accounts)")}
                    access = " AND studio_access=1 AND must_change_password=0 AND login_disabled=0" if "studio_access" in columns else ""
                    row = db.execute(
                        "SELECT id, username, password_hash, disabled FROM accounts WHERE username=?" + access, (name,)
                    ).fetchone()
                except sqlite3.OperationalError:
                    row = None
        if self._dummy is None:
            self._dummy = password_hash("unavailable-account-password")
        # Check a hash even for unknown names so timing does not reveal which exist.
        ok = password_matches(password or "", row[2] if row else self._dummy)
        if not row or not ok or row[3]:
            return None
        return {"id": row[0], "username": row[1]}

    def active(self, account_id: str) -> bool:
        """Whether the account still exists and is enabled in GraphMine."""
        if not self.available:
            return False
        with closing(sqlite3.connect(f"file:{self.database}?mode=ro", uri=True, timeout=10)) as db:
            try:
                columns = {item[1] for item in db.execute("PRAGMA table_info(accounts)")}
                access = " AND studio_access=1 AND must_change_password=0 AND login_disabled=0" if "studio_access" in columns else ""
                row = db.execute("SELECT disabled FROM accounts WHERE id=?" + access, (account_id,)).fetchone()
            except sqlite3.OperationalError:
                return False
        return bool(row) and not row[0]

    def account_dir(self, account_id: str) -> Path:
        return self.captures / "users" / _safe(account_id)

    def capture_owners(self) -> list[dict]:
        """Read the local capture owners, including former and disabled accounts."""
        names = {}
        if self.available:
            with closing(sqlite3.connect(f"file:{self.database}?mode=ro", uri=True, timeout=10)) as db:
                try:
                    names = dict(db.execute("SELECT id, username FROM accounts"))
                except sqlite3.OperationalError:
                    pass
        root = self.captures / "users"
        return [{"id": folder.name, "username": names.get(folder.name, folder.name)}
                for folder in sorted(root.iterdir()) if folder.is_dir()] if root.is_dir() else []


def _read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue  # A line still being written; it is read next time.
    return rows


def _content(call: dict) -> str | None:
    try:
        content = call["response"]["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    return content if isinstance(content, str) else None


def _reasoning(call: dict) -> str | None:
    try:
        message = call["response"]["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return None
    text = message.get("reasoning") or message.get("reasoning_content")
    return text if isinstance(text, str) else None


def _conversion_context(call):
    """Recover recorded cards from older request payloads, never a live API."""
    context = dict(call.get("conversion_context") or {})
    if "cards" not in context:
        for message in (call.get("request") or {}).get("messages", []):
            try:
                payload = json.loads(message.get("content", ""))
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict):
                cards = payload.get("problems", payload.get("operations"))
                if isinstance(cards, list) and all(isinstance(card, dict) and "parameters" in card for card in cards):
                    context["cards"] = cards
    return context


from studio_capture_turns import turns as _turns, review_calls


@contextmanager
def capture_lock(dest: Path):
    """Serialize local sync and explicit archive recovery across processes."""
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest.chmod(0o700)
    with (dest / ".capture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def materialize(accounts: GraphMineAccounts, account_id: str, dest: Path, *, owner_name: str | None = None) -> dict:
    with capture_lock(dest):
        return _materialize(accounts, account_id, dest, owner_name=owner_name)


def _materialize(accounts: GraphMineAccounts, account_id: str, dest: Path, *, owner_name: str | None = None) -> dict:
    """Bring ``dest`` up to date with the account's captures; returns its summary.

    New calls are appended to the adapter files; the index is rewritten so
    feedback given after an earlier sync reaches every row of its question.
    """
    source = accounts.account_dir(account_id) / "sessions"
    logs = sorted(source.glob("*.jsonl")) if source.is_dir() else []
    fingerprint = [[p.name, p.stat().st_size, int(p.stat().st_mtime_ns)] for p in logs]
    state_path = dest / "capture-state.json"
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    if (state.get("fingerprint") == fingerprint and state.get("format") == FORMAT
            and state.get("review_version") == REVIEW_VERSION and (dest / "sft-index.jsonl").is_file()
            and state.get("index_mtime_ns") == (dest / "sft-index.jsonl").stat().st_mtime_ns):
        return state
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest.chmod(0o700)
    (dest / "sft").mkdir(exist_ok=True)
    (dest / "schemas").mkdir(exist_ok=True)
    known: dict[str, dict] = {}
    index_path = dest / "sft-index.jsonl"
    if index_path.is_file():
        for item in _read_jsonl(index_path):
            known[item["id"]] = item
    counts: dict[str, int] = {}
    for item in known.values():
        counts[item["file"]] = max(counts.get(item["file"], 0), item["row"] + 1)
    # A disappearing source (reset, interrupted mount or partial resync) must
    # never erase already imported captures. Only explicit deletion may do so.
    merged, skipped, observed = dict(known), 0, set()
    for log in logs:
        records = _read_jsonl(log)
        result_names = {}
        # Older result captures kept only a hash of the file's byte order.
        # Bounded legacy exchanges use the canonical result hash instead.
        for record in records:
            data = record.get("data") or {}
            if record.get("kind") == "result.saved" and data.get("path"):
                path = (accounts.account_dir(account_id) / data["path"]).resolve()
                try:
                    if path.is_relative_to(accounts.account_dir(account_id).resolve()) and path.stat().st_size <= 4 * 1024 * 1024:
                        raw = path.read_bytes()
                        if data.get("sha256") and hashlib.sha256(raw).hexdigest() != data["sha256"]:
                            continue
                        saved_result = json.loads(raw)
                        result_names.update(display_names(saved_result))
                        if not data.get("result_sha256"):
                            data["result_sha256"] = _digest(saved_result)
                except (OSError, ValueError):
                    pass
        deleted = any(r.get("kind") == "session.deleted" for r in records)
        title = next((((r.get("data") or {}).get("title")) for r in records if r.get("kind") == "session.deleted"), None)
        for turn_id, turn in _turns(records).items():
            turn["display_names"] = {**result_names, **turn["display_names"]}
            calls = review_calls(turn_id, turn)
            for call in calls:
                data = call["data"]
                content = _content(data)
                if data.get("outcome") != "ok" or content is None:
                    skipped += 1
                    continue
                stage = data["stage"]
                schemas = {}
                for name in ("target_schema", "output_schema"):
                    schema = data.get(name) or (
                        ((data.get("request") or {}).get("response_format") or {}).get("json_schema", {}).get("schema")
                        if name == "target_schema" else None)
                    if schema:
                        sha = _digest(schema)
                        path = dest / "schemas" / f"{sha}.json"
                        if not path.is_file():
                            path.write_text(json.dumps(schema, ensure_ascii=False))
                        schemas[name] = sha
                item = known.get(call["id"])
                if item is None:
                    file = f"sft/{ADAPTERS[stage]}/train.jsonl"
                    row = {"messages": list(data["request"]["messages"]) + [{"role": "assistant", "content": content}]}
                    target = dest / file
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    item = {"id": call["id"], "file": file, "row": counts.get(file, 0), "row_sha256": _digest(row)}
                    counts[file] = item["row"] + 1
                item.update(
                    schema=data.get("review_schema", STAGE_SCHEMAS[stage]),
                    group=turn_id,
                    source=(turn["dataset"] or {}).get("name"),
                    capture={
                        "session_id": call.get("session_id"),
                        "turn_id": turn_id,
                        "turn_index": turn["turn_index"],
                        "legacy_capture": turn["legacy_capture"],
                        "turn_recovery": turn["turn_recovery"],
                        "recovered_events": turn["recovered_events"],
                        "display_names": turn["display_names"],
                        "stage": stage,
                        "stage_index": STAGE_ORDER.index(stage),
                        "recorded_at": call.get("at"),
                        "workflow_id": call.get("workflow_id"),
                        "revision": data.get("revision") or 1,
                        "mode": data.get("mode"),
                        "origin": data.get("origin"),
                        "missing_evidence": data.get("missing_evidence"),
                        "runs": turn["runs"],
                        "answers": turn["answers"],
                        "has_expert_revision": any(r.get("mode") == "expert" and r.get("revision", 1) > 1 for r in turn["runs"]),
                        "conversion_context": _conversion_context(data) if stage == "plan" else None,
                        "decoded_output": data.get("output") if stage == "plan" else None,
                        "review_output": data.get("review_output"),
                        "model_output": data.get("model_output", json.loads(content)),
                        "plan": turn["plan"],
                        "answer_source": (turn["answer"] or {}).get("answer_source"),
                        "question": turn["question"],
                        "asked_at": turn["asked_at"],
                        "owner": owner_name or (call.get("owner") or {}).get("username"),
                        "model": (data.get("request") or {}).get("model"),
                        "seconds": data.get("seconds"),
                        "deployment_id": call.get("deployment_id"),
                        "reasoning": _reasoning(data),
                        "feedback": turn["feedback"],
                        "feedback_priority": feedback_priority(turn["feedback"]),
                        "calculation_choices": turn["calculation_choices"],
                        "plan_approvals": turn["plan_approvals"] if stage in {"route", "plan"} else [],
                        "result_hashes": turn["result_hashes"],
                        "answer": next((a for a in turn["answers"] if a.get("revision", 1) == (data.get("revision") or 1) and (not call.get("workflow_id") or a.get("workflow_id") == call["workflow_id"])), turn["answer"]),
                        "workflow": turn["workflow"],
                        "dataset": turn["dataset"],
                        "conversation_deleted": deleted,
                        "conversation_title": title,
                        "schemas": schemas,
                    },
                )
                merged[item["id"]] = item
                observed.add(item["id"])
    index = list(merged.values())
    # Rows of a question are listed together, in the order the stages ran.
    index.sort(key=lambda i: (i["capture"]["asked_at"] or "", i["group"], i["capture"]["stage_index"], i["row"]))
    temporary = index_path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in index), encoding="utf-8")
    temporary.replace(index_path)
    tag_counts = {}
    counted = set()
    for item in index:
        turn_key = (item["capture"].get("session_id"), item["group"])
        if turn_key in counted:
            continue
        counted.add(turn_key)
        for tag in {tag for feedback in item["capture"]["feedback"] for tag in feedback.get("failure_tags", [])}:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    legacy = { (i["capture"].get("session_id"), i["group"]): i["capture"] for i in index if i["capture"].get("legacy_capture") }
    state = {"format": FORMAT, "review_version": REVIEW_VERSION, "fingerprint": fingerprint,
             "index_mtime_ns": index_path.stat().st_mtime_ns,
             "legacy_rows": sum(bool(i["capture"].get("legacy_capture")) for i in index),
             "legacy_turns": len(legacy), "recovered_turns": sum(c.get("recovered_events", 0) > 0 and "unresolved" not in c.get("turn_recovery", []) for c in legacy.values()),
             "unresolved_legacy_turns": sum("unresolved" in c.get("turn_recovery", []) for c in legacy.values()),
             "recovered_events": sum(c.get("recovered_events", 0) for c in legacy.values()),
             "retained_rows": len(set(known) - observed),
             "failure_tag_counts": tag_counts, "rows": len(index), "skipped_calls": skipped,
             "questions": len({i["group"] for i in index}),
             "conversations": len({i["capture"].get("session_id") for i in index}),
             "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    state_path.write_text(json.dumps(state) + "\n")
    return state


class SchemaCache:
    """Captured contracts by hash; shared by every open capture dataset."""

    def __init__(self):
        self._schemas: dict[Path, dict] = {}
        self._lock = threading.Lock()

    def get(self, folder: Path, sha: str | None) -> dict | None:
        if not sha:
            return None
        path = folder / "schemas" / f"{_safe(sha)}.json"
        with self._lock:
            if path not in self._schemas:
                try:
                    self._schemas[path] = json.loads(path.read_text())
                except (OSError, ValueError):
                    return None
            return self._schemas[path]


def check_output(stage: str, output, target_schema: dict | None, output_schema: dict | None, context=None) -> str | None:
    """Why an edited target would be rejected, checked as the planner checks the model."""
    import jsonschema

    if target_schema is None:
        return "The captured call has no output contract to check against"
    def problem(schema, value):
        # The most specific failure, not "the whole plan is invalid".
        error = jsonschema.exceptions.best_match(jsonschema.Draft202012Validator(schema).iter_errors(value))
        if error is None:
            return None
        location = "/".join(str(p) for p in error.absolute_path)
        return f"{error.message[:400]}{f' (at {location})' if location else ''}"

    try:
        found = problem(target_schema, output)
        if found or stage != "plan":
            return found
        if (context or {}).get("public_plan"):
            from graphmine_agent.analytics_plan_schema import validate_workflow_plan
            if output.get("plan") is not None:
                validate_workflow_plan(output["plan"])
            if (output.get("status") == "ready") != (output.get("plan") is not None):
                return "Only a ready plan may contain executable steps"
            return None
        from graphmine_agent.workflow_plan import to_workflow_plan, workflow_output_schema
        decoded = {**output, "plan": to_workflow_plan(output.get("plan"), context or {})}
        return problem(workflow_output_schema(output_schema), decoded) if output_schema is not None else None
    except (ValueError, TypeError, KeyError) as error:
        return str(error)[:600]
