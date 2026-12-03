"""Human plan views and edits; stored/exported targets retain their model contract."""
from copy import deepcopy

PLAN_SCHEMAS = {"AnalyticsPlan", "AnalyticsPlanNormalized"}
STALE_MESSAGE = "Stale: input changed by an earlier correction"


def summary(plan):
    if not plan:
        return "No runnable plan"
    parts = []
    for step in plan.get("steps", []):
        fields = [step["problem"], *[f"{key} = {value}" for key, value in step.get("parameters", {}).items()]]
        for key, ref in [("input", step.get("input", {})), *step.get("bindings", {}).items()]:
            if "step" in ref:
                fields.append(f"{key} ← {ref['step']}.{ref['port']}")
            elif key != "input":
                fields.append(f"{key} ← {ref.get('input')}")
        parts.append(" · ".join(fields))
    return " → ".join(parts) + f" · device {plan.get('device', 'auto')}"


class PlanEdits:
    def plan_context(self, ex):
        from graphmine_agent.workflow_plan import recorded_context
        capture = ex.get("capture") or {}
        context = deepcopy(((ex.get("analytics") or {}).get("example") or {}).get("context") or {})
        if capture:
            folder = self.data_root / self.current["path"]
            context.update(capture.get("conversion_context") or {})
            for key, sha in (capture.get("schemas") or {}).items():
                context[key] = self.studio.schema_cache.get(folder, sha)
        base_output = (self.base.get(ex["id"], {}).get("output") or ex.get("output") or {})
        return recorded_context(base_output.get("plan"), capture.get("decoded_output"), context)

    def human_plan(self, ex, output=None):
        from graphmine_agent.workflow_plan import to_workflow_plan, public_workflow_plan
        output = ex["output"] if output is None else output
        plan = (output or {}).get("plan")
        if ex["schema"] == "AnalyticsPlanNormalized":
            return public_workflow_plan(plan)
        return to_workflow_plan(plan, self.plan_context(ex))

    def add_plan_view(self, ex):
        if ex["schema"] not in PLAN_SCHEMAS:
            return ex
        try:
            ex["workflow_plan"] = self.human_plan(ex)
            ex["plan_summary"] = summary(ex["workflow_plan"])
            original = (self.base.get(ex["id"]) or {}).get("output")
            ex["original_workflow_plan"] = self.human_plan(ex, original) if original else ex["workflow_plan"]
        except Exception as exc:
            ex["workflow_plan"] = None
            ex["plan_error"] = str(exc)
            ex["plan_summary"] = "Plan unavailable: " + str(exc)
        return ex

    def correction_output(self, ex, patch):
        from graphmine_agent.workflow_plan import to_model_plan
        from graphmine_agent.analytics_plan_schema import validate_workflow_plan
        output = deepcopy(ex.get("output") or {})
        output.update({k: patch[k] for k in ("status", "message", "choices") if k in patch})
        if "workflow_plan" in patch:
            plan = patch["workflow_plan"]
            if plan is not None:
                validate_workflow_plan(plan)
            output["plan"] = to_model_plan(plan, self.plan_context(ex)) if ex["schema"] == "AnalyticsPlan" else plan
        if (output.get("status") == "ready") != (output.get("plan") is not None):
            raise ValueError("Only a ready plan may contain executable steps")
        candidate = {**ex, "output": output}
        error = self._capture_error(candidate) if ex.get("capture") else self._strict(ex["schema"], output, self.plan_context(ex))[1]
        if error:
            raise ValueError(error)
        return output

    def editor_contract(self, rid):
        from graphmine_agent.workflow_plan import workflow_output_schema
        ex = self.effective(rid)
        context = self.plan_context(ex)
        target = context.get("target_schema")
        output_schema = workflow_output_schema(context.get("output_schema"))
        if not output_schema and context.get("cards"):
            from graphmine_agent.analytics_studio import schema_for
            output_schema = schema_for("AnalyticsPlanNormalized", context)
        plan_schema = ((output_schema or {}).get("properties", {}).get("plan", {}).get("anyOf") or [None])[0]
        # Defaults are annotations for the editor, not changes to the recorded
        # generation schema. Constraints still come from the production builder.
        cards = {card["id"]: card for card in context.get("cards", [])}
        for step in (plan_schema or {}).get("properties", {}).get("steps", {}).get("items", {}).get("oneOf", []):
            props = step["properties"]
            parameters = cards.get(props["problem"].get("const"), {}).get("parameters", {})
            for name, spec in props["parameters"]["properties"].items():
                if "default" in parameters.get(name, {}):
                    spec["default"] = deepcopy(parameters[name]["default"])
        return {"workflow_plan": ex.get("workflow_plan"), "error": ex.get("plan_error"),
                "plan_schema": plan_schema, "target_schema": target,
                "cards": context.get("cards", []), "catalog": self.catalog.public()}

    def stale_signature(self, ex):
        capture = ex.get("capture") or {}
        upstream = []
        for rid, state in sorted(self.overlay.items()):
            previous = (self.base.get(rid) or {}).get("capture") or {}
            if (previous.get("turn_id"), previous.get("session_id")) == (capture.get("turn_id"), capture.get("session_id")) and previous.get("stage_index", 99) < capture.get("stage_index", 0):
                content = {key: state[key] for key in ("output", "prompts", "turns") if key in state}
                if content:
                    upstream.append([rid, content])
        runs = [[run.get("workflow_id"), run.get("revision"), run.get("approved_plan")] for run in capture.get("runs", [])]
        return self._host().digest([upstream, runs])

    def stale_overridden(self, ex):
        return ex.get("stale_override") == self.stale_signature(ex) and self._review_current(ex)

    def stale_reason(self, ex):
        capture = ex.get("capture")
        if not capture or ex.get("deleted"):
            return None
        # New execution revisions invalidate earlier answers, not the original
        # model proposal which is precisely what the reviewer must correct.
        revision = capture.get("revision") or 1
        if capture.get("stage") == "answer" and any(
            run.get("revision", 1) > revision for run in capture.get("runs", [])
            if not capture.get("workflow_id") or run.get("workflow_id") == capture["workflow_id"]
        ):
            return STALE_MESSAGE
        for rid, state in self.overlay.items():
            base = self.base.get(rid) or {}
            previous = base.get("capture") or {}
            if previous.get("turn_id") != capture.get("turn_id") or previous.get("session_id") != capture.get("session_id"):
                continue
            if previous.get("stage_index", 99) >= capture.get("stage_index", 0) or state.get("deleted"):
                continue
            changed = ("output" in state and state["output"] != base.get("output")) or any(key in state for key in ("prompts", "turns"))
            if changed:
                # A later run that used this exact corrected plan has fresh inputs.
                if previous.get("stage") == "plan" and revision > (previous.get("revision") or 1):
                    try:
                        corrected = self.human_plan({**base, "output": state["output"]})
                        if any(r.get("revision") == revision and r.get("approved_plan") == corrected for r in capture.get("runs", [])):
                            continue
                    except Exception:
                        pass
                return STALE_MESSAGE
        return None
