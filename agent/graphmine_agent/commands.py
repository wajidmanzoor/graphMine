"""Local research commands. None of these enter the model conversation."""

from .models import ChatResponse, FeedbackCreate, LLMMode

HELP = (
    "Local commands (both / and \\ work):\n"
    "/feedback note [| expected answer] — flag an issue\n"
    "/correct expected answer — save a correction\n"
    "/rate 1–5 [note] — rate the last answer\n"
    "/analysis yes|no — was the right analysis run?\n"
    "/tag tag[,tag] — tag a failure (e.g. wrong_problem,too_slow)\n"
    "/note observation — save a research note\n"
    "/export — download this session and its evidence\n"
    "/status — show the model version\n"
    "/help — show these commands\n"
    "Commands are stored locally and never sent to the model. Annotations need review before training."
)


def command_name(message):
    words = message.strip().split(maxsplit=1)
    first = words[0] if words else ""
    return first[1:].lower() if first.startswith(("/", "\\")) else None


def feedback_summary(records):
    values, tags = {}, []
    for record in records:
        data = record.model_dump() if hasattr(record, "model_dump") else record
        quality = data.get("answer_quality") or data.get("rating")
        if quality is not None:
            values["rating"] = f"rating {quality}"
        if data.get("right_analysis") is not None:
            values["analysis"] = "right analysis " + ("yes" if data["right_analysis"] else "no")
        tags.extend(tag for tag in data.get("failure_tags", []) if tag not in tags)
        if data.get("expected_behavior"):
            values["correction"] = "expected answer"
        elif data.get("what_went_wrong") and not quality:
            values["note"] = "note"
    return "Saved: " + ", ".join([*values.values(), *(f"tag {tag}" for tag in tags)])


def dispatch(database, settings, session_id, request, previous):
    command = command_name(request.message)
    parts = request.message.strip().split(maxsplit=1)
    text = parts[1].strip() if len(parts) == 2 else ""

    def reply(message, **extra):
        return ChatResponse(
            mode=LLMMode.analyst, command=command, message=message, **extra
        )

    if command == "help":
        return reply(HELP)
    if command == "export":
        return reply(
            "Session archive ready. It includes the conversation, uploaded data, results, model calls and feedback.",
            download_url=f"/api/sessions/{session_id}/history/archive",
        )
    if command == "status":
        router = settings.active_routing_model
        if settings.routing_adapter_experimental:
            router += " (experimental for the current catalog)"
        return reply(
            f"Version: {settings.deployment_version}\nAnalysis selection: {router}\nPlanning and answers: {settings.llm_model}"
        )
    if command not in {"feedback", "correct", "rate", "note", "analysis", "tag"}:
        return reply("Unknown local command. Nothing was sent to the model.\n" + HELP)
    if not text:
        return reply("Add a note after the command.\n" + HELP)
    wrong, separator, expected = text.partition("|")
    values = {
        "what_went_wrong": wrong.strip(),
        "expected_behavior": expected.strip() or None,
        "category": "feedback",
    }
    if command == "correct":
        values.update(
            what_went_wrong="User supplied a corrected answer",
            expected_behavior=text,
            category="correction",
        )
    elif command == "note":
        values.update(what_went_wrong=text, expected_behavior=None, category="note")
    elif command == "rate":
        score, _, note = text.partition(" ")
        if score not in {"1", "2", "3", "4", "5"}:
            return reply(
                "Use /rate 1 to 5, optionally followed by a note. No model call was made."
            )
        values.update(
            what_went_wrong=note.strip() or f"User rated this answer {score}/5",
            expected_behavior=None,
            category="rating",
            rating=int(score),
            answer_quality=int(score),
        )
    elif command == "analysis":
        if text.lower() not in {"yes", "no"}:
            return reply("Use /analysis yes or /analysis no.")
        values.update(what_went_wrong=None, expected_behavior=None, right_analysis=text.lower() == "yes")
    elif command == "tag":
        from pydantic import ValidationError
        values.update(what_went_wrong=None, expected_behavior=None,
                      failure_tags=[tag.strip() for tag in text.split(",")])
        try:
            FeedbackCreate(**values)
        except ValidationError:
            return reply("Choose up to 6 tags: misunderstood_question, wrong_problem, wrong_parameters, "
                         "bad_explanation, query_or_graph_wrong, too_slow, other.")
    elif not wrong.strip() or (separator and not expected.strip()):
        return reply(
            "Use /feedback your note, optionally followed by | what you expected."
        )
    prior_response = (
        previous["data"] if previous and previous["type"] == "chat.response" else {}
    )
    job_id, result_id = prior_response.get("job_id"), prior_response.get("result_id")
    if job_id:
        result_id = database.get_job(job_id).result_id
    feedback = database.add_feedback(
        session_id,
        FeedbackCreate(
            **values,
            turn_id=previous["turn_id"] if previous else None,
            job_id=job_id,
            result_id=result_id if previous else request.result_id,
        ),
    )
    return reply(
        feedback_summary([f for f in database.feedback(session_id) if f.turn_id == feedback.turn_id]),
        feedback_id=feedback.id,
        turn_id=feedback.turn_id,
    )
