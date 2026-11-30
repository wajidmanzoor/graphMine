"""One request budget and deadline shared by query filters and annotations."""

import time

from .admin_settings import load
from .database_job_context import checkpoint
from .errors import AnalyticsError


def request(body, item, *, reuse_answers=False):
    bindings = [f"gm_row.i{i} AS gm_input_{i}" for i in range(len(item.inputs))]
    return {"statement": "UNWIND $gm_rows AS gm_row WITH gm_row.ri AS gm_ri" + (", " + ", ".join(bindings) if bindings else "") +
            f" RETURN gm_ri, {item.expression} AS gm_value", "parameters": {}, "model": item.model,
            "call_limit": body.call_limit, "batch_size": body.batch_size, "timeout_seconds": body.model_timeout_seconds,
            "reuse_answers": reuse_answers, "projection": "elements", "directed": body.directed}


class ModelCalls:
    def __init__(self, runtime, body, graph):
        settings = load(runtime.settings, runtime.database)
        self.runtime, self.body = runtime, body
        self.limit = min(body.call_limit or settings.semantic_default_call_limit, settings.semantic_max_calls)
        self.remaining = self.limit
        self.timeout = min(body.model_timeout_seconds or settings.semantic_timeout_seconds, settings.semantic_timeout_seconds)
        self.deadline = time.monotonic() + self.timeout
        self.reuse = body.reuse_answers and settings.semantic_cache_enabled
        self.graph = {"graph": graph["graph"], "vertices": [], "edges": []}
        self.usage, self.steps, self.settings, self.engine = {}, [], [], None

    def merge_usage(self, usage):
        for name, value in usage.items():
            if type(value) in {int, float}:
                self.usage[name] = self.usage.get(name, 0) + value

    def run(self, item, values, *, stage, target):
        from .semantic_queries import evaluate
        if not values: return []
        if self.remaining < 1:
            raise AnalyticsError("The query reached its total model request limit. No result was published.",
                                 "semantic_call_limit", 422, details={"usage": self.usage})
        if time.monotonic() >= self.deadline:
            raise AnalyticsError("The query exceeded its total model time budget. No result was published.",
                                 "semantic_timeout", 504, details={"usage": self.usage})
        query = request(self.body, item, reuse_answers=self.reuse)
        query["call_limit"] = self.remaining
        query["parameters"] = {"gm_rows": [{"ri": i, **{f"i{n}": value for n, value in enumerate(row)}} for i, row in enumerate(values)]}
        checkpoint(stage, 0, len(values), message=f"{target}: evaluating {len(values):,} inputs", usage=self.usage)

        def progress(event):
            current = event.get("usage", {})
            usage = {**self.usage, **{name: self.usage.get(name, 0) + value for name, value in current.items() if type(value) in {int, float}}}
            completed = min(len(values), max(0, current.get("completed_rows", 0)))
            checkpoint(stage, completed, len(values), message=f"{target}: {completed:,} of {len(values):,} inputs", usage=usage)

        try:
            result = evaluate(self.runtime, self.graph, query, deadline=self.deadline, progress=progress)
        except AnalyticsError as error:
            details = error.details if isinstance(error.details, dict) else {}
            self.merge_usage(details.get("usage", {}))
            error.details = {**details, "usage": dict(self.usage)}
            raise
        self.merge_usage(result["usage"])
        self.remaining -= result["usage"].get("http_requests", 0)
        answers = result["value"].get("rows", []) if result["kind"] == "table" else []
        indexed = {}
        for answer in answers:
            i = answer.get("gm_ri")
            if type(i) is not int or not 0 <= i < len(values) or i in indexed or "gm_value" not in answer:
                raise AnalyticsError("The model result did not match the selected graph rows. No result was published.",
                                     "query_annotation", 422, details={"usage": self.usage})
            indexed[i] = answer["gm_value"]
        if len(indexed) != len(values):
            raise AnalyticsError("The model returned incomplete graph answers. No result was published.",
                                 "query_annotation", 422, details={"usage": self.usage})
        self.steps.extend({**step, "target": target, "stage": stage} for step in result["steps"])
        self.settings.append(result["effective_settings"])
        self.engine = result["engine"]
        checkpoint(stage, len(values), len(values), usage=self.usage)
        return [indexed[i] for i in range(len(values))]

    def details(self):
        return {"usage": self.usage, "steps": self.steps, "engine": self.engine, "model_settings": self.settings,
                "model_dependent_input": bool(self.steps), "simulation": False,
                "requested_call_limit": self.body.call_limit, "effective_call_limit": self.limit,
                "model_timeout_seconds": self.timeout, "reuse_answers": self.reuse}
