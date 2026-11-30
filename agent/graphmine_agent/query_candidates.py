"""Count captured model inputs and pause before any model work when required."""

from math import ceil

from .database_job_context import checkpoint, current_database_job
from .errors import AnalyticsError
from .semantic_loader import encoded


class CandidateConfirmationRequired(Exception):
    def __init__(self, details, resume):
        super().__init__("Confirm the captured candidate rows before calling the model.")
        self.details, self.resume = details, resume


def inspect(plan, settings, body):
    if not plan or not plan.filters:
        return None
    # Distinct input tuples per expression match the engine's input deduplication.
    # Later filters/annotations may see fewer rows; answer reuse can save requests.
    sizes = [len({encoded(row[1][i]) for row in plan.candidates}) for i in range(len(plan.filters))]
    sizes += [len({encoded(row[2][i]) for row in plan.candidates}) for i in range(len(plan.assignments))]
    batch = min(body.batch_size or settings.semantic_batch_size, settings.semantic_batch_size)
    count = len(plan.candidates)
    return {"candidate_rows": count, "model_inputs": sum(sizes),
            "estimated_requests": sum(ceil(size / batch) for size in sizes), "batch_size": batch,
            "threshold": settings.query_candidate_confirmation_rows,
            "confirmation_required": count > settings.query_candidate_confirmation_rows,
            "estimate_scope": "Before filtering and answer reuse; excludes retries."}


def guard(details, resume):
    if details is None:
        return resume()
    message = f"{details['candidate_rows']:,} candidates, about {details['estimated_requests']:,} model requests"
    checkpoint("model_candidates", 0, details["model_inputs"], message=message)
    control = current_database_job.get()
    if control:
        control.candidates(details)
    if details["confirmation_required"]:
        if control is None:
            raise AnalyticsError("Confirm this query through a database job before calling the model.",
                                 "candidate_confirmation_required", 409, details=details)
        raise CandidateConfirmationRequired(details, resume)
    return resume()
