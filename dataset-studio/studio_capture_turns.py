"""Offline turn reconstruction and review targets from immutable capture evidence.

No model, executor or GraphMine server is called. Derived targets are explicitly
labelled; the original model exchanges remain available in the capture ledger.
"""
from copy import deepcopy
import json

from graphmine_agent.analytics_plan_schema import plan_schema, workflow_plan_schema
from graphmine_agent.workflow_plan import public_workflow_plan, to_workflow_plan, recorded_context, workflow_output_schema
from studio_capture_review import display_names

FEEDBACK_FIELDS = ("id", "category", "rating", "right_analysis", "answer_quality", "failure_tags",
                   "what_went_wrong", "expected_behavior", "expected", "text", "message", "source", "created_at")


def call_question(data):
    for message in reversed((data.get("request") or {}).get("messages", [])):
        if message.get("role") != "user":
            continue
        try:
            payload = json.loads(message.get("content", ""))
        except (ValueError, TypeError):
            continue
        if isinstance(payload, dict):
            return payload.get("question") or payload.get("message") or payload.get("user_message")
    return None


def normalized_records(records):
    aliases, workflow_turns = {}, {}
    for record in records:
        data = record.get("data") or {}
        key = record.get("turn_id") or data.get("turn_id")
        origin = data.get("option_turn_id")
        if key and origin and key != origin and (record.get("kind") == "calculation_choice" or data.get("option_id")):
            aliases[key] = origin
        if record.get("kind") == "workflow.saved" and (key or data.get("planning_turn_id")):
            workflow_turns[(data.get("id"), data.get("revision") or 1)] = key or data["planning_turn_id"]

    def canonical(key):
        seen = set()
        while key in aliases and key not in seen:
            seen.add(key)
            key = aliases[key]
        return key

    current = answered = current_question = None
    number = 0
    for original in records:
        record = {**original, "data": deepcopy(original.get("data") or {})}
        data, kind = record["data"], record.get("kind")
        key = original.get("turn_id") or data.get("turn_id")
        record["legacy_capture"] = not bool(key) or original.get("schema_version") == "graphmine-capture-v1"
        recovery = None
        if kind == "workflow.chat" and data.get("role") == "user":
            if key in aliases or (data.get("option_id") and data.get("option_turn_id")):
                continue
            number += 1
            recovery = "event_order" if not key else None
            key = key or f"legacy:{record.get('session_id', 'session')}:{number}"
            current = canonical(key)
            current_question = data.get("message")
        elif kind == "model.call" and not key:
            question = call_question(data)
            if question and (current is None or data.get("stage") in {"route", "inspect"} and (question != current_question or answered == current)):
                number += 1
                current = f"legacy:{record.get('session_id', 'session')}:{number}"
                current_question = question
        if not key:
            workflow = record.get("workflow_id") or data.get("workflow_id") or (data.get("id") if kind == "workflow.saved" else None)
            key = data.get("planning_turn_id") or (workflow_turns.get((workflow, data.get("revision") or 1)) if workflow else None)
            recovery = "workflow_id" if key else "event_order"
            if kind == "feedback.saved":
                key = key or answered or current
            else:
                key = key or current
            if not key and kind == "model.call":
                number += 1
                key = f"legacy:{record.get('session_id', 'session')}:unassigned-{number}"
                recovery = "unresolved"
        record["turn_id"] = canonical(key)
        record["turn_recovery"] = (recovery or "legacy_schema") if record["legacy_capture"] else None
        if kind == "workflow.saved" and key:
            workflow_turns.setdefault((data.get("id"), data.get("revision") or 1), canonical(key))
        if (kind == "workflow.answer" and not data.get("pending")) or (
            kind == "workflow.chat" and data.get("role") == "assistant" and data.get("status") in {"answered", "ready"}
        ):
            answered = record["turn_id"]
        yield record


def turns(records):
    result, datasets, workflows, hashes = {}, {}, {}, {}
    names = display_names(records)

    def turn(key, record):
        return result.setdefault(key, {"calls": [], "feedback": [], "question": None, "asked_at": None,
            "answer": None, "workflow": None, "dataset": None, "plan": None, "plan_evidence": {},
            "calculation_choices": [], "plan_approvals": [], "result_hashes": [], "runs": [], "answers": [],
            "inputs": {}, "record": record, "turn_index": len(result) + 1, "legacy_capture": False,
            "turn_recovery": [], "recovered_events": 0, "display_names": names})

    def remember_answer(value, raw):
        answer = deepcopy(raw)
        if answer.get("pending"):
            return
        answer["revision"] = answer.get("revision") or 1
        answer["mode"] = "expert" if answer.get("mode") == "expert" else "model"
        answer.setdefault("answer_source", "saved_facts" if answer.get("inspection") else None)
        if not answer.get("facts"):
            answer["facts"] = [{"id": source["id"], "text": source.get("text", ""), "statement": source.get("text", "")}
                               for source in answer.get("sources") or []]
        identity = (answer.get("workflow_id"), answer["revision"])
        value["answers"] = [a for a in value["answers"] if (a.get("workflow_id"), a["revision"]) != identity]
        value["answers"].append(answer)

    for record in normalized_records(records):
        kind, data, key = record.get("kind"), record["data"], record.get("turn_id")
        if kind == "dataset.used":
            datasets[data.get("file_id")] = {k: data.get(k) for k in ("name", "sha256", "file_id", "graph_context", "provenance")}
            continue
        if kind == "result.saved":
            hashes.setdefault(record.get("workflow_id"), set()).update(v for v in (data.get("sha256"), data.get("result_sha256")) if v)
            continue
        if not key or kind not in {"workflow.chat", "workflow.plan", "workflow.answer", "model.call",
                                   "feedback.saved", "calculation_choice", "workflow.saved", "plan_approved"}:
            continue
        value = turn(key, record)
        if record.get("legacy_capture"):
            value["legacy_capture"] = True
            method = record.get("turn_recovery") or "unresolved"
            if method not in value["turn_recovery"]:
                value["turn_recovery"].append(method)
            value["recovered_events"] += method in {"event_order", "workflow_id"}
        if kind == "workflow.chat":
            if data.get("role") == "user" and value["question"] is None:
                value.update(question=data.get("message"), asked_at=record.get("at"), inputs=data.get("inputs") or {}, record=record)
            elif data.get("role") == "assistant":
                value["reply"] = data
                if data.get("plan") and value["plan"] is None:
                    value["plan"] = public_workflow_plan(data["plan"])
                if data.get("answer"):
                    remember_answer(value, data["answer"])
                elif data.get("status") == "answered":
                    remember_answer(value, {"text": data.get("message", ""), "answer_source": "concept"})
        elif kind == "model.call":
            value["calls"].append(record)
            if value["question"] is None and call_question(data):
                value.update(question=call_question(data), asked_at=record.get("at"))
        elif kind == "workflow.plan":
            if not value["plan_evidence"]:
                value["plan"], value["plan_evidence"] = data.get("plan"), data
        elif kind == "workflow.answer":
            remember_answer(value, data)
        elif kind == "feedback.saved":
            feedback = {k: data.get(k) for k in FEEDBACK_FIELDS}
            feedback["turn_id"] = key
            feedback["answer_quality"] = feedback["answer_quality"] if feedback["answer_quality"] is not None else feedback["rating"]
            feedback["failure_tags"] = feedback["failure_tags"] or []
            if feedback not in value["feedback"]:
                value["feedback"].append(feedback)
        elif kind == "calculation_choice":
            data["turn_id"] = data["option_turn_id"] = key
            # Selection and later outcome events may omit the cards originally
            # shown. Merge their fields instead of discarding the shown event.
            if value["calculation_choices"]:
                previous = value["calculation_choices"][-1]
                merged = {**previous, **{k: v for k, v in data.items() if v is not None}}
                if not data.get("shown"):
                    merged["shown"] = previous.get("shown", [])
                value["calculation_choices"][-1] = merged
            else:
                value["calculation_choices"].append(data)
        elif kind in {"workflow.saved", "plan_approved"}:
            if kind == "workflow.saved":
                workflow_id = data["id"]
                workflows[(workflow_id, data.get("revision", 1))] = data
                value["inputs"] = value["inputs"] or data.get("input_files") or {}
                run = {**data, "workflow_id": workflow_id,
                       "approved_plan": data.get("approved_plan") or ((data.get("validation") or {}).get("plan") if data.get("approved_hash") else None)}
            else:
                run = data
                value["plan_approvals"] = [p for p in value["plan_approvals"] if (p.get("workflow_id"), p.get("revision")) != (data.get("workflow_id"), data.get("revision"))]
                value["plan_approvals"].append(data)
            identity = (run.get("workflow_id"), run.get("revision", 1))
            previous = next((r for r in value["runs"] if (r.get("workflow_id"), r.get("revision", 1)) == identity), {})
            value["runs"] = [r for r in value["runs"] if (r.get("workflow_id"), r.get("revision", 1)) != identity]
            value["runs"].append({**previous, **run})

    for key, value in result.items():
        for run in [*value["runs"], *value["plan_approvals"]]:
            run["revision"] = run.get("revision") or 1
            run["mode"] = "expert" if run.get("mode") == "expert" else "model"
            run["turn_id"] = key
            for field in ("proposed_plan", "approved_plan", "loaded_plan"):
                try:
                    run[field] = public_workflow_plan(run.get(field))
                except (KeyError, TypeError):
                    pass
        value["runs"].sort(key=lambda run: run["revision"])
        value["answers"].sort(key=lambda answer: answer["revision"])
        # The first answer is immutable from the reviewer's perspective; later
        # revisions appear below it, never as a replacement for it.
        value["answer"] = next(iter(value["answers"]), None)
        source = value["answer"] or {}
        if (source and not source.get("answer_source") and source.get("mode") != "expert"
                and value["plan_evidence"].get("source") == "saved_facts"):
            source["answer_source"] = "saved_facts"
        saved = workflows.get((source.get("workflow_id"), source.get("source_revision") or value["plan_evidence"].get("source_revision") or source.get("revision", 1)))
        if not saved and value["runs"]:
            run = value["runs"][0]
            saved = workflows.get((run.get("workflow_id"), run["revision"]))
        if saved:
            native = (saved.get("validation") or {}).get("plan") or {}
            try:
                value["plan"] = value["plan"] or public_workflow_plan(native)
            except (KeyError, TypeError):
                pass
            value["workflow"] = {"id": saved.get("id"), "status": saved.get("status"),
                "problems": [s.get("problem", s.get("operation")) for s in native.get("steps", [])],
                "backends": list(dict.fromkeys(s["backend"] for s in native.get("steps", []) if s.get("backend"))),
                "started_at": saved.get("started_at"), "finished_at": saved.get("finished_at")}
            value["result_hashes"] = sorted(hashes.get(saved.get("id"), []))
            value["inputs"] = value["inputs"] or saved.get("input_files") or {}
        used = [datasets[ref["file_id"]] for ref in value["inputs"].values() if isinstance(ref, dict) and ref.get("file_id") in datasets]
        value["dataset"] = used[0] if used else None
    return result


def review_calls(turn_id, turn):
    """Exact successful calls plus clearly marked rows for deterministic work."""
    from studio_captures import _content, _conversion_context
    from graphmine_agent.analytics_planning import route_schema
    from graphmine_agent.answer_grounding import Evidence, answer_schema

    calls = [deepcopy(c) for c in turn["calls"] if c["data"].get("stage") in {"route", "plan", "answer"}
             and c["data"].get("outcome") == "ok" and _content(c["data"]) is not None]
    for call in calls:
        data = call["data"]
        if data["stage"] != "plan":
            continue
        raw = json.loads(_content(data))
        context = recorded_context(raw.get("plan"), data.get("output"), _conversion_context(data))
        original = raw.get("plan")
        if original and any("arguments" in step for step in original.get("steps", [])):
            original = to_workflow_plan(original, context)
        elif original:
            original = public_workflow_plan(original)
        data["model_output"] = raw
        data["review_output"] = {**raw, "plan": original}
        data["conversion_context"] = context
        turn["plan"] = turn["plan"] or original
    stages = {c["data"]["stage"] for c in calls}
    evidence = turn["plan_evidence"]
    plan = turn["plan"]
    cards = evidence.get("cards", [])
    aliases = evidence.get("aliases") or list(turn["inputs"]) or ["main"]
    anchor = turn["record"]

    def derived(stage, output, schema, *, origin, answer=None):
        revision = (answer or {}).get("revision", 1)
        return {**anchor, "id": f"derived:{anchor.get('session_id')}:{turn_id}:{stage}:{revision}",
            "turn_id": turn_id, "workflow_id": (answer or {}).get("workflow_id"),
            "data": {"stage": stage, "outcome": "ok", "revision": revision, "mode": (answer or {}).get("mode", "model"),
                "origin": origin, "request": {"messages": [{"role": "user", "content": json.dumps({"question": turn["question"]})}]},
                "response": {"choices": [{"message": {"content": json.dumps(output)}}]}, "output": output,
                "target_schema": schema, "output_schema": schema, "conversion_context": {"cards": cards, "aliases": aliases}}}

    if plan and "plan" not in stages:
        schema = plan_schema(cards, aliases, plan["device"]) if cards else {
            "type": "object", "required": ["status", "message", "plan"], "additionalProperties": False,
            "properties": {"status": {"enum": ["ready", "needs_information", "unsupported"]}, "message": {"type": "string"},
                           "plan": {"anyOf": [workflow_plan_schema(), {"type": "null"}]}}}
        calls.append(derived("plan", {"status": "ready", "message": "", "plan": plan}, schema,
                             origin=evidence.get("source", "recorded_workflow")))
    if "route" not in stages and turn["question"]:
        sources = (turn["answer"] or {}).get("sources") or []
        problems = [step["problem"] for step in (plan or {}).get("steps", [])]
        # This is a recorded routing outcome, not an invented model response.
        route = {"intent": "options", "problems": problems, "message": "Used the saved calculation."} if problems else {
            "intent": "reply", "message": (turn.get("reply") or {}).get("message", ""), "source_ids": [s["id"] for s in sources][:6]}
        route_cards = [{**card, "title": card.get("title") or card["id"].replace("-", " ").title()}
                       for card in (cards or [{"id": p} for p in problems])]
        schema = route_schema(route_cards, sources=sources)
        if not problems and not sources:
            # Some old plain-language replies have no cited sources or model
            # call. Retain that outcome explicitly, without claiming grounding.
            schema = {"type": "object", "additionalProperties": False, "required": ["intent", "message", "source_ids"],
                      "properties": {"intent": {"const": "reply"}, "message": {"type": "string"}, "source_ids": {"const": []}}}
        calls.append(derived("route", route, schema, origin="saved_facts" if (turn["answer"] or {}).get("answer_source") == "saved_facts" else "recorded_reply"))
    for answer in turn["answers"]:
        revision = answer.get("revision", 1)
        if any(c["data"]["stage"] == "answer" and (c["data"].get("revision") or 1) == revision for c in calls):
            continue
        sources = answer.get("sources") or [{"id": f["id"], "kind": "fact", "text": f.get("text") or f.get("statement", ""),
                                            "title": f.get("problem_title", "Recorded fact"), "ref": f"capture:{turn_id}:{f['id']}"}
                                           for f in answer.get("facts", []) if f.get("id")]
        supplied = sources
        by_id, ambiguous = {}, set()
        for source in supplied:
            if not source.get('id') or source.get('kind') not in {'fact', 'contract', 'doc', 'web'} or not source.get('text'):
                continue
            if source['id'] in by_id and by_id[source['id']] != source:
                ambiguous.add(source['id'])
            by_id[source['id']] = source
        sources = [value for key, value in by_id.items() if key not in ambiguous]
        proof = Evidence(turn_id).record("capture", sources)
        text = (answer.get("display_snapshot") or {}).get("text") or answer.get("text") or answer.get("lead", "")
        identifiers = [key for key in (answer.get("fact_ids") or [s["id"] for s in sources]) if key in proof.sources][:6]
        factual = bool(identifiers) and all(proof.sources[key]["kind"] == "fact" for key in identifiers)
        # A deterministic answer has no writer call. Its target uses the same
        # fact placeholders a writer would select; the displayed prose stays
        # untouched in answer evidence and is never mistaken for a model call.
        output = {"text": " ".join("{{" + key + "}}" for key in identifiers) if factual else text,
                  "source_ids": identifiers}
        schema = answer_schema(proof, data_answer=factual)
        if not sources:
            schema["properties"]["source_ids"].update(minItems=0, maxItems=0, items={"type": "string"})
        call = derived("answer", output, schema, origin="recorded_answer", answer=answer)
        if len(sources) != len(supplied):
            call['data']['missing_evidence'] = 'Some fact source text or identifiers were not recorded unambiguously.'
        call["data"]["model_output"] = {"text": text, "source_ids": identifiers}
        calls.append(call)

    for call in calls:
        data = call["data"]
        if data["stage"] != "plan":
            continue
        raw = data.get("model_output") or json.loads(_content(data))
        context = _conversion_context(data)
        output = data.get("review_output") or raw
        original = output.get("plan")
        # The UI, validator and Copy plan all use the public workflow contract.
        # Raw model output is retained solely as audit evidence.
        data["model_output"] = raw
        data["review_output"] = output
        data["review_schema"] = "AnalyticsPlanNormalized"
        all_cards = cards or context.get("cards") or []
        contract = plan_schema(all_cards, aliases, (original or plan or {}).get("device", "auto")) if all_cards else workflow_output_schema(data.get("output_schema"))
        data["target_schema"] = data["output_schema"] = contract
        data["conversion_context"] = {**context, "cards": all_cards, "aliases": aliases, "public_plan": True}
    return calls
