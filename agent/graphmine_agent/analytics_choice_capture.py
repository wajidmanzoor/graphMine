"""Best-effort review evidence; never participates in execution decisions."""

import hashlib
import json
import logging

from .models import utc_now

_logger = logging.getLogger(__name__)


def plan_hash(plan):
    if plan is None:
        return None
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def choice_data(options, *, turn_id, mode, chosen_id=None, parameters=None, option_turn_id=None):
    shown = [{"card_id": row["id"], "problem": row.get("problem") or row["problems"][0],
              "rank": rank, **({"score_if_available": row["score"]} if row.get("score") is not None else {})}
             for rank, row in enumerate(options, 1)]
    chosen = next((row for row in shown if row["card_id"] == chosen_id), None)
    original = next((row for row in options if row["id"] == chosen_id), {})
    return {"turn_id": turn_id, "option_turn_id": option_turn_id or turn_id, "job_id": None,
            "shown": shown, "chosen": {k: chosen[k] for k in ("card_id", "problem", "rank")} if chosen else None,
            "chose_top_ranked": bool(chosen and chosen["rank"] == 1),
            "edited_parameters": bool(chosen and (parameters or {}) != (original.get("parameters") or {})),
            "mode": mode, "timestamp": utc_now().isoformat()}


async def publish(events, session_id, kind, payload):
    try:
        # EventBus writes both the capture JSONL and conversation_events.
        await events.publish(session_id, kind, payload, job_id=payload.get("job_id"))
    except Exception:  # Evidence must never fail planning or approval.
        _logger.exception("Could not record %s review evidence", kind)


async def record_turn(planner, session_id, body, response, turn_id):
    try:
        if response.get("status") == "options":
            await publish(planner.events, session_id, "calculation_choice", choice_data(
                response["options"], turn_id=turn_id, mode=body.mode))
        if body.option_id and body.intent == "calculate":
            picked = planner._picked_option(session_id, body)
            await publish(planner.events, session_id, "calculation_choice", choice_data(
                picked["shown_options"], turn_id=turn_id, mode=body.mode,
                chosen_id=body.option_id, parameters=body.parameters, option_turn_id=body.option_turn_id))
    except Exception:
        _logger.exception("Could not assemble calculation choice evidence")
