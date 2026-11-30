"""Present saved runnable contracts without rewriting their immutable artifacts."""

from .errors import AnalyticsError
from .result_layout import compact_groups


def _rename(value, old, new):
    if not isinstance(value, dict) or old not in value:
        return value
    if new in value and value[new] != value[old]:
        raise AnalyticsError("Saved workflow has conflicting problem identifiers.", "data_integrity", 409)
    result = dict(value)
    result[new] = result.pop(old)
    return result


def _replace(value, key, transform):
    if not isinstance(value, dict) or key not in value:
        return value
    changed = transform(value[key])
    return value if changed is value[key] else {**value, key: changed}


def saved_plan(plan):
    def steps(values):
        if not isinstance(values, list):
            return values
        changed = [_rename(step, "operation", "problem") for step in values]
        return values if all(a is b for a, b in zip(values, changed)) else changed
    return _replace(plan, "steps", steps)


def saved_workflow(record):
    record = _replace(record, "plan", saved_plan)
    return _replace(record, "validation", lambda value: _replace(value, "plan", saved_plan))


def saved_result(saved):
    """Adapt envelope fields and proven duplicate groups; ports stay opaque.

    Approval hashes, result hashes and cache keys describe the original saved
    artifacts and remain unchanged. Re-execution still requires validation
    against the current native implementation.
    """
    def native(value):
        value = _rename(value, "operation", "problem")
        value = _rename(value, "problem_id", "topic_id")
        try:
            return compact_groups(value)
        except ValueError as exc:
            raise AnalyticsError(str(exc), "data_integrity", 409) from exc

    def step(value):
        changed = _replace(value, "result", native)
        if changed is not value and changed["result"].get("collection_layout") and not value["result"].get("collection_layout"):
            # This hashes the complete compact native result, never the original
            # immutable artifact (whose result_sha256 remains unchanged).
            import hashlib
            import json
            digest = hashlib.sha256()
            for part in json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False).iterencode(changed["result"]):
                digest.update(part.encode())
            changed = {**changed, "result_representation_sha256": digest.hexdigest()}
        return changed

    def steps(values):
        if not isinstance(values, dict):
            return values
        changed = {name: step(value) for name, value in values.items()}
        return values if all(changed[name] is value for name, value in values.items()) else changed

    saved = saved_workflow(saved)
    return _replace(saved, "steps", steps) if isinstance(saved, dict) and "steps" in saved else step(saved)
