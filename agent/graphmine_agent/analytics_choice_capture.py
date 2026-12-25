"""Best-effort review evidence; never participates in execution decisions."""

import hashlib
import json
import logging
import re
from copy import deepcopy

from .models import utc_now
from .workflow_plan import public_workflow_plan

_logger = logging.getLogger(__name__)


def plan_hash(plan):
    if plan is None:
        return None
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def review_turn_id(record):
    # Manual workflows must keep planning_turn_id=None: the conversation UI
    # uses that to display them. Only capture/answer evidence needs a stable key.
    return record.get("planning_turn_id") or f"workflow:{record['id']}"


def approval_data(record, principal=None):
    """Every revision, including automatic Normal approvals, has readable evidence."""
    approved = public_workflow_plan(record["validation"]["plan"])
    proposed = public_workflow_plan(record.get("proposed_plan") or approved)
    return {"turn_id": review_turn_id(record), "workflow_id": record["id"],
            "revision": record["revision"], "mode": "expert" if record.get("mode") == "expert" else "model",
            "timestamp": utc_now().isoformat(), "proposed_plan": proposed,
            "loaded_plan": public_workflow_plan(record.get("loaded_plan")), "approved_plan": approved,
            "proposed_plan_hash": plan_hash(proposed), "approved_plan_hash": plan_hash(approved),
            "approved_by": {"id": principal.user_id, "name": principal.username} if principal else None}


def display_snapshot(answer, plan=None):
    """The browser's answer text and any supplied read-only display specs."""
    facts = {f["id"]: f for f in answer.get("facts", [])}
    text = answer.get("text") or " ".join(filter(None, [answer.get("lead"), *[
        f.get("text") or f.get("statement") for f in facts.values()
        if not answer.get("fact_ids") or f["id"] in answer["fact_ids"]]]))
    problems = {step["problem"] for step in (plan or {}).get("steps", [])}
    for fact in facts.values():
        fragment = fact.get("text") or (fact.get("statement") or "").replace(f"{fact.get('problem_title')}: ", "", 1)
        if not fragment:
            continue
        if fragment.startswith("exact, so it establishes"):
            sentence = "The result is exact."
        elif re.match(r"^(a heuristic|approximate|a numerical calculation|randomized)", fragment):
            sentence = f"The result is {fragment}"
        elif "maximal-bicliques" in problems and re.match(r"^returned .+ bicliques\.$", fragment):
            sentence = re.sub(r"^returned (.+) bicliques\.$", r"Found \1 maximal bicliques.", fragment)
        elif "maximal-biclique-counting" in problems and re.match(r"^count is .+\.$", fragment):
            sentence = re.sub(r"^count is (.+)\.$", r"Found \1 maximal bicliques.", fragment)
        elif "motif-counting" in problems and fact.get("kind") == "value":
            sentence = fragment
        else:
            sentence = fragment[:1].upper() + fragment[1:]
        text = text.replace(fact.get("statement") or fragment, sentence).replace(fragment, sentence)
    sources = {source["id"]: source.get("title", "") for source in answer.get("sources", [])}
    text = re.sub(r"\{\{([^{}]+)\}\}", lambda m: sources.get(m[1], ""), text)
    text = re.sub(r"workflow:[^\s<>]+", "Recorded result", text)
    text = re.sub(r"^Here (?:are the results|is what the saved result shows)\.\s*", "", text, flags=re.I)
    text = re.sub(r"\n+", " ", text).strip()
    return {"text": text, **{key: deepcopy(answer[key]) for key in ("table", "chart", "tables", "charts") if key in answer}}


def review_facts(facts, saved, labels=None):
    """Bounded result values beside each displayed fact, outside model prompts."""
    result = deepcopy(facts)
    labels = labels or {}
    def named(value):
        if isinstance(value, list):
            return [named(item) for item in value]
        if isinstance(value, dict):
            return {key: named(item) for key, item in value.items()}
        return labels.get(json.dumps(value, sort_keys=True), value)
    for fact in result:
        ports = ((saved.get("steps", {}).get(fact.get("step")) or {}).get("result") or {}).get("ports", {})
        values = {}
        for name, port in ports.items():
            kind, value = port.get("type"), port.get("value")
            if fact.get("kind") in {"quality", "scope"}:
                continue
            if kind == "scalar" and name.replace("_", " ") in fact.get("statement", "").lower():
                values[name] = value
            elif kind in {"vertex_groups", "vertex_partition"} and fact.get("kind") in {"groups", "sizes"} and isinstance(value, list):
                values[name] = {"returned_count": len(value)}
                if kind == "vertex_groups":
                    values[name]["largest_sizes"] = sorted((len(g.get("vertices", [])) for g in value), reverse=True)[:5]
            elif kind in {"vertex_scores", "edge_scores"} and fact.get("kind") == "ranking" and isinstance(value, list):
                field = port.get("score_field", "score")
                values[name] = [{key: named(item) if key in {"vertex", "source", "target", "entity", "id"} else item
                                 for key, item in row.items()} for row in sorted(
                    (row for row in value if isinstance(row.get(field), (int, float))), key=lambda row: -row[field])[:5]]
            elif kind == "graph" and fact.get("kind") == "value" and isinstance(value, dict):
                values[name] = {"vertices": len(value.get("vertices", [])), "edges": len(value.get("edges", []))}
            elif kind == "vertex_set" and fact.get("kind") == "members" and isinstance(value, list):
                values[name] = {"count": len(value), "first_members": named(value[:10])}
        if values:
            fact["value"] = next(iter(values.values())) if len(values) == 1 else values
    return result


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
            "mode": "expert" if mode == "expert" else "model", "timestamp": utc_now().isoformat()}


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
        plan = response.get("plan")
        answer = response.get("answer")
        saved = None
        if answer and answer.get("workflow_id"):
            saved = planner.analytics.get(answer["workflow_id"])
            if plan is None:
                try:
                    plan = (saved.get("validation") or {}).get("workflow_plan") or public_workflow_plan((saved.get("validation") or {}).get("plan"))
                except (KeyError, TypeError):
                    plan = None  # Historical partial plans must not suppress the answer.
        if plan:
            try:
                caps = await planner.analytics.capabilities()
            except Exception:
                caps = {"problems": []}  # Capture the plan even if the catalog is offline.
            await publish(planner.events, session_id, "workflow.plan", {
                "turn_id": turn_id, "plan": public_workflow_plan(plan), "revision": 1,
                "mode": "model", "source": "saved_facts" if saved else "calculation_choice" if body.option_id else "model",
                "workflow_id": saved["id"] if saved else None,
                "source_revision": saved["revision"] if saved else None,
                "cards": caps["problems"], "aliases": list(body.inputs),
                "proposed_plan_hash": plan_hash(public_workflow_plan(plan)), "timestamp": utc_now().isoformat(),
            })
        if answer and response.get("status") == "answered":
            evidence = {**deepcopy(answer), "turn_id": turn_id, "revision": 1, "mode": "model", "pending": False,
                        "answer_source": "saved_facts" if saved else "calculation" if plan else "concept"}
            if saved:
                evidence["source_revision"] = saved["revision"]
            evidence.setdefault("facts", [{"id": source["id"], "text": source.get("text", ""),
                                          "statement": source.get("text", "")} for source in evidence.get("sources", [])])
            evidence["display_snapshot"] = display_snapshot(evidence, plan)
            await publish(planner.events, session_id, "workflow.answer", evidence)
    except Exception:
        _logger.exception("Could not assemble calculation choice evidence")
