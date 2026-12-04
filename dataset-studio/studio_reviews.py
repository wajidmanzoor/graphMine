"""Revision-bound reviews and portable analytics evidence for Dataset Studio."""
from copy import deepcopy
import json
import logging
import sys


def canonical(value):
    """Compare JSON values independently of object key order and number spelling."""
    def normalize(item):
        if isinstance(item, float) and item.is_integer():
            return int(item)
        if isinstance(item, dict):
            return {key: normalize(val) for key, val in item.items()}
        if isinstance(item, list):
            return [normalize(val) for val in item]
        return item
    return json.dumps(normalize(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


EDIT_SOURCES = {"manual", "approved_plan", "feedback_route", "chosen_option"}
EDITOR_CONFLICT = "This row was changed after you opened the editor. Reload to see the latest."
TARGET_FIELDS = {"output", "expected_output", "workflow_plan", "status", "message", "choices"}


def content_of(ex):
    return {k: ex.get(k) for k in ("schema", "adapter", "split", "turns", "prompts", "output", "deleted", "analytics", "source_studio")}


class Reviews:
    def _host(self):
        return sys.modules[type(self).__module__]

    def _public_target(self, base, output):
        output = deepcopy(output)
        if base.get("capture") and base.get("schema") == "AnalyticsPlanNormalized" and isinstance(output, dict):
            plan = output.get("plan")
            if plan and any("arguments" in step for step in plan.get("steps", [])):
                from graphmine_agent.workflow_plan import to_workflow_plan
                output["plan"] = to_workflow_plan(plan, self.plan_context(base))
        return output

    def _target_fields(self, base, state):
        imported = ((state.get('analytics') or {}).get('example') or {}).get('output')
        model = self._public_target(base, base.get("output", imported))
        expected = state.get("expected_output", state.get("output"))
        expected = self._public_target(base, expected)
        if expected is not None and canonical(expected) == canonical(model):
            expected = None
        return model, expected

    def _migrate_targets(self):
        """Append the new review representation; never rewrite capture evidence."""
        counts = {"corrected": 0, "cleared": 0}
        for rid, old in list(self.overlay.items()):
            base = self.base.get(rid) or self.base.get(old.get("clone_of"))
            if not base and old.get('analytics'):
                base = {'id': rid, 'schema': old['schema'], 'output': old['analytics']['example']['output']}
            if not base or old.get("target_version") == 1 or not (
                    {"output", "expected_output"} & old.keys() or "corrected" in old.get("labels", [])):
                continue
            state = deepcopy(old)
            model, expected = self._target_fields(base, state)
            state.pop("output", None)
            state.update(target_version=1, expected_output=expected)
            labels = set(state.get("labels", [])) - {"corrected"}
            if expected is not None:
                labels.add("corrected")
                state.update(edited_by=state.get("edited_by") or state.get("updated_by"),
                             edited_at=state.get("edited_at") or state.get("updated_at"),
                             edit_source=state.get("edit_source") if state.get("edit_source") in EDIT_SOURCES else "manual")
                counts["corrected"] += 1
            else:
                for key in ("edited_by", "edited_at", "edit_source"):
                    state.pop(key, None)
                counts["cleared"] += 1
            state["labels"] = sorted(labels)
            self._write("migrate-expected-output", rid, state)
        self.target_migration = counts
        if any(counts.values()):
            report = {"version": 1, "at": self._host().utc_now(), **counts}
            with (self.home(self.current) / "target-migrations.jsonl").open("a") as stream:
                stream.write(json.dumps(report) + "\n")
            logging.getLogger(__name__).info("Review target migration: %s corrected, %s copies cleared", counts["corrected"], counts["cleared"])

    def _set_expected(self, ex, state, value, source):
        if source not in EDIT_SOURCES:
            raise ValueError("Unknown edit_source")
        value = self._public_target(self.base.get(ex["id"]) or {}, value)
        if value is not None and canonical(value) == canonical(ex["model_output"]):
            value = None
        state.pop("output", None)
        state.update(expected_output=value, target_version=1)
        if canonical(value) != canonical(ex.get("expected_output")):
            state.pop("needs_fix_after_correction", None)
        state["labels"] = sorted(set(state.get("labels", [])) - {"corrected"} | ({"corrected"} if value is not None else set()))
        if value is None:
            for key in ("edited_by", "edited_at", "edit_source"):
                state.pop(key, None)
        elif canonical(value) != canonical(ex.get("expected_output")):
            state.update(edited_by=getattr(self._host().ACTOR, "name", None), edited_at=self._host().utc_now(), edit_source=source)

    def _check_target_revision(self, rid, patch, expected):
        if TARGET_FIELDS.intersection(patch) and (type(expected) is not int or expected != self._revisions.get(rid, 0)):
            raise LookupError(EDITOR_CONFLICT)

    @staticmethod
    def review_status(ex):
        if ex.get("recorded_review") == "rejected":
            return "rejected"
        if ex.get("corrected") and not ex.get("needs_fix_after_correction"):
            return "corrected"
        return ex.get("review", "unreviewed")

    def _check_revisions(self, ids, expected):
        if not isinstance(expected, dict) or set(expected) != set(ids):
            raise LookupError("Reload the examples before saving: expected revisions are required")
        for rid in ids:
            if rid not in self.ids():
                raise KeyError(rid)
            revision = expected[rid]
            if type(revision) is not int or revision != self._revisions.get(rid, 0):
                raise LookupError("An example changed in another view; reload before saving or exporting")

    def _content_hash(self, ex):
        return self._host().digest(content_of(ex))

    def _review_current(self, ex):
        proof = ex.get("review_proof") or {}
        return ex.get("review") == "approved" and proof.get("content_sha256") == self._content_hash(ex)

    def _analytics_error(self, ex):
        if not ex.get("analytics"):
            return None
        try:
            from graphmine_agent.analytics_studio import validate_bundle
            row = validate_bundle(ex["analytics"])
            if ex["schema"] != row["schema"] or ex["adapter"] != "workflow":
                return "Imported analytics schema or training adapter changed"
            question = {p["path"]: p["value"] for p in ex["prompts"]}.get("question")
            if ex["output"] != row["output"] or question != row["question"] or ex["turns"]:
                return "Content changed after execution review; import a newly executed and reviewed workflow before training export"
        except Exception as exc:
            return f"Analytics evidence could not be verified: {exc}"
        return None

    def import_analytics(self, raw, capture_store=None):
        ACTOR, utc_now = self._host().ACTOR, self._host().utc_now
        from graphmine_agent.analytics_studio import MAX_BYTES, validate_bundle
        if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
            raise ValueError("Choose a GraphMine Studio exchange JSON file of at most 4 MiB")
        bundle = json.loads(raw)
        try:
            row = validate_bundle(bundle)
        except Exception as exc:
            raise ValueError(f"Invalid analytics exchange: {exc}") from exc
        from studio_captures import matches_exchange
        captures = capture_store or self
        with captures.lock:
            matches = [ex for ex in captures.all_effective() if matches_exchange(ex.get("capture") or {}, row)]
            if matches:
                ex = next((ex for ex in matches if ex["schema"] in {"AnalyticsPlan", "AnalyticsPlanNormalized"}), matches[0])
                return {"example": ex, "issues": {}, "reused": True, "already_captured": True,
                        "dataset_key": captures.current["key"], "message": "already in your captures dataset"}
        with self.lock:
            for ex in self.all_effective():
                if (ex.get("analytics") or {}).get("sha256") == bundle["sha256"]:
                    return {"example": ex, "issues": {}, "reused": True}
            from uuid import uuid4
            rid = f"studio-{uuid4().hex[:12]}"
            state = {"schema": row["schema"], "adapter": "workflow", "split": "train", "group": rid,
                     "prompt_fields": [{"path": "question", "label": "User question", "value": row["question"]}],
                     "expected_output": None, "target_version": 1, "turns": [], "analytics": deepcopy(bundle),
                     "source_authorship": deepcopy(row["authorship"]),
                     "imported_by": getattr(ACTOR, "name", None), "imported_at": utc_now()}
            self._write("import-analytics", rid, state)
            self._recompute_issues()
            return {"example": self.effective(rid), "issues": self._issues}

    def _prepare_review(self, rid, state, patch):
        ACTOR, utc_now = self._host().ACTOR, self._host().utc_now
        ex = self.effective(rid, state_override=state)
        # A correction resolves the earlier Needs fix label. Only a subsequent
        # explicit review can request another fix for that corrected target.
        if "review" in patch:
            unchanged = canonical(ex.get("expected_output")) == canonical(self.effective(rid).get("expected_output"))
            if patch["review"] == "needs_fix" and ex.get("corrected") and unchanged:
                state["needs_fix_after_correction"] = True
            else:
                state.pop("needs_fix_after_correction", None)
        if patch.get("review") == "approved":
            stale = self.stale_reason(ex)
            override = bool(patch.get("stale_override") and getattr(ACTOR, "admin", False))
            if stale and not override:
                raise ValueError(stale)
            issues = self.validate(ex)
            if override:
                state["stale_override"] = self.stale_signature(ex)
                issues = [i for i in issues if i["field"] != "stale"]
            error = next((i["message"] for i in issues if i["level"] == "error"), None)
            if error:
                raise ValueError(f"Fix this example before approving: {error}")
            state["review_proof"] = {"content_sha256": self._content_hash(ex),
                                     "revision": self._revisions.get(rid, 0) + 1,
                                     "by": getattr(ACTOR, "name", None), "at": utc_now()}
            state["review"] = "approved"
        elif patch.get("review") is not None:
            state.pop("review_proof", None)
        return state
