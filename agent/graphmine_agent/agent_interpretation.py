"""Verified result interpretation, grounded narratives and presentation artifacts."""

from __future__ import annotations

import asyncio

from .analysis import (
    CHART_REPAIR_GUIDANCE,
    analyst_payload,
    apply_narrative,
    prepare_analysis,
    validate_narrative,
)
from .answers import answer_interpretation, build_answer
from .llm import LLMError
from .models import ExecutionPlan, LLMMode, ResultRecord, TemplateNarrative
from .reporting import iter_report
from .visualization import answer_visualizations, sanitize_visualizations


class AgentInterpretation:
    """Answer presentation using the service's checked model and stored results."""

    async def interpret(
        self,
        result_id: str,
        *,
        user_message: str = "Interpret this result and select useful visualizations.",
        wake: bool = True,
    ) -> ResultRecord:
        result = self.database.get_result(result_id)
        with self.database.history.scope(
            result.session_id,
            "interpretation",
            {
                "result_id": result_id,
                "message": user_message,
            },
        ):
            return await self._interpret(result_id, user_message=user_message, wake=wake)

    async def _interpret(self, result_id: str, *, user_message: str, wake: bool = True) -> ResultRecord:
        result = self.database.get_result(result_id)
        job = self.database.get_job(result.job_id)
        graph_record = self.database.get_file(job.plan.graph_id)
        graph = self.graph_store.read_graph(job.plan.graph_id, result.session_id)
        answer = build_answer(
            graph, job.plan, result.payload, source_hash=graph_record.sha256
        )
        is_final = job.step_index == job.step_count - 1
        if job.analysis_id and job.step_count > 1 and is_final:
            siblings = [
                item
                for item in self.database.list_jobs(result.session_id)
                if item.analysis_id == job.analysis_id
                and item.step_index < job.step_index
            ]
            steps = {}
            for sibling in siblings:
                if not sibling.result_id:
                    raise ValueError("A supporting analysis did not produce a result.")
                previous = self.database.get_result(sibling.result_id)
                steps[f"step_{sibling.step_index}"] = previous.answer
            steps[f"step_{job.step_index}"] = answer
            all_facts = [
                {**fact, "id": f"{step_id}_{fact['id']}"}
                for step_id, step in steps.items()
                for fact in step["facts"]
            ]
            answer = {
                **answer,
                "question": next(iter(steps.values()))["question"],
                "steps": steps,
                "facts": all_facts,
                "limitations": list(
                    dict.fromkeys(
                        value
                        for step in steps.values()
                        for value in step["limitations"]
                    )
                ),
            }
        prepare_analysis(answer)
        defaults = answer_visualizations(answer)
        self.database.history.current("answer.materialized", answer)
        # Persist verified facts even when inference subsequently fails.
        self.database.update_result(result.model_copy(update={"answer": answer}))
        session = self.database.get_session(result.session_id)
        payload = analyst_payload(
            answer, defaults, self.catalog, session.domain_id, user_message
        )
        source = "offline_rules"
        narrative = None
        generated_views = []
        if is_final:
            source = "llm" if self.settings.llm_enabled else "offline_rules"
            try:
                for attempt in range(2):
                    narrative = await self._generate(
                        mode=LLMMode.analyst,
                        schema=TemplateNarrative,
                        wake=wake,
                        user_payload=payload,
                        conversation=self.database.messages(result.session_id),
                    )
                    try:
                        known_facts = {
                            fact["id"] for fact in payload["answer"]["facts"]
                        }
                        known_followups = {
                            item["id"] for item in payload["followup_options"]
                        }
                        references = set(narrative.fact_ids)
                        for statement in (
                            ([narrative.summary] if narrative.summary else [])
                            + narrative.findings
                            + narrative.charts
                        ):
                            references.update(statement.fact_ids)
                        if (
                            not references <= known_facts
                            or not set(narrative.followup_ids) <= known_followups
                        ):
                            raise ValueError(
                                "The explanation references evidence or follow-ups absent from its input."
                            )
                        generated_views = await asyncio.to_thread(
                            validate_narrative,
                            narrative,
                            answer,
                            defaults,
                            set(self.catalog.instructions),
                        )
                        break
                    except ValueError as error:
                        self.database.history.current(
                            "analyst.validation",
                            {"attempt": attempt + 1, "error": str(error)},
                        )
                        if attempt:
                            raise LLMError(
                                f"Analyst validation failed after repair: {error}"
                            ) from error
                        payload = {
                            **payload,
                            "validation_feedback": str(error),
                            "repair_guidance": CHART_REPAIR_GUIDANCE,
                            "previous_draft": narrative.model_dump(mode="json"),
                        }
            except LLMError as error:
                source = "fallback"
                narrative = None
                self.database.history.current(
                    "model.fallback",
                    {"reason": str(error), "provider": "verified_facts"},
                )
                answer["limitations"].append(
                    "The language model was unavailable or returned an invalid response. These findings and views are computed directly from the result and original data."
                )
        # Recipes are validated against the same enriched dataset as the facts.
        selected = [*defaults, *generated_views]
        # Deterministic views lead; an optional validated template follows them.
        safe_views = sanitize_visualizations(
            selected or defaults, {"answer": answer, **result.payload}
        )
        interpretation = answer_interpretation(
            answer,
            safe_views,
            fact_ids=narrative.fact_ids if narrative else None,
            hypotheses=narrative.hypotheses if narrative else None,
            followups=narrative.suggested_followups if narrative else None,
            followup_ids=narrative.followup_ids if narrative else None,
        )
        if narrative:
            apply_narrative(interpretation, narrative, answer)
        self.database.history.current(
            "visualization.selection",
            {
                "proposed_ids": narrative.view_ids if narrative else [],
                "available": defaults,
                "accepted": safe_views,
                "fallback": narrative is None or not selected,
            },
        )
        updated = result.model_copy(
            update={
                "answer": answer,
                "interpretation": interpretation,
                "interpretation_source": source,
            }
        )
        self.database.update_result(updated)
        with self.database.history.best_effort("answer.report"):
            report = self.database.history.text_snapshot(
                result.session_id,
                f"results/{result.id}/answer.html",
                iter_report(updated),
            )
            self.database.history.current(
                "answer.report",
                {
                    "path": f"results/{result.id}/answer.html",
                    "sha256": self.database.history.digest(report),
                },
            )
        self.database.history.snapshot(
            result.session_id, f"results/{result.id}/answer.json", answer
        )
        self.database.add_message(
            result.session_id,
            "assistant",
            {
                "result_id": result.id,
                "question": answer["question"],
                "interpretation": interpretation.model_dump(mode="json"),
            },
            LLMMode.analyst.value,
        )
        return updated

    async def handle_completed_result(
        self, result: ResultRecord, plan: ExecutionPlan
    ) -> ResultRecord:
        return await self.interpret(
            result.id,
            wake=False,
            user_message=plan.application_intent.objective
            if plan.application_intent
            else "Explain the computed result.",
        )
