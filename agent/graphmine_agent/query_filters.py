"""Compile terminal AND model predicates; evaluate only typed values in Python.

Neo4j executes ordinary predicates and ordering. The model never emits query
text. SKIP/LIMIT are applied to surviving rows, not to the candidate read.
"""

from dataclasses import dataclass
import math
import operator

from .errors import AnalyticsError
from .semantic_loader import encoded, key
from .semantic_validation import arguments, prompt_fields, string_value, tokens, validate_semantic


def fail(message):
    raise AnalyticsError(message, "query_filter", 422)


def model_calls(items):
    return any(t.kind in {"word", "identifier"} and t.text.strip("`").upper().startswith("LLM")
               and items[i + 1].text == "(" for i, t in enumerate(items[:-1]))


def clauses(items):
    depth = 0
    for i, token in enumerate(items):
        if token.kind == "symbol":
            if token.text in {"(", "[", "{"}: depth += 1
            elif token.text in {")", "]", "}"}: depth -= 1
        if (depth == 0 and token.kind == "word" and token.text.upper() in
                {"MATCH", "OPTIONAL", "WITH", "UNWIND", "WHERE", "SET", "RETURN", "ORDER", "SKIP", "LIMIT", "UNION"}
                and (not i or items[i - 1].text.upper() not in {".", "$", ":", "AS"})):
            yield i, token.text.upper()


def text(items):
    # Reconstitute tokens rather than copying comments that could swallow a
    # compiler-added projection or predicate on the same line.
    return "".join((" " if i and items[i - 1].end != token.start else "") + token.text
                   for i, token in enumerate(items))


def ungroup(items):
    while items and items[0].text == "(":
        _, end = arguments(items, 0)
        if end != len(items) - 1: break
        items = items[1:-1]
    return items


def conjuncts(items):
    items = ungroup(items)
    if not model_calls(items):
        return [items]
    depth, start, parts = 0, 0, []
    for i, token in enumerate(items):
        if token.kind == "symbol":
            if token.text in {"(", "[", "{"}: depth += 1
            elif token.text in {")", "]", "}"}: depth -= 1
        if depth == 0 and token.kind == "word" and (not i or items[i - 1].text not in {".", "$", ":"}):
            if token.text.upper() in {"OR", "XOR"}:
                fail("Combine model filters with AND. OR/XOR involving a model filter is not supported.")
            if token.text.upper() == "AND":
                parts.extend(conjuncts(items[start:i])); start = i + 1
    if start:
        return parts + conjuncts(items[start:])
    return [items]


def literal(items, parameters, *, integer=False):
    if len(items) == 2 and items[0].text == "$" and items[1].kind in {"word", "identifier"}:
        name = items[1].text.strip("`").replace("``", "`")
        if name not in parameters:
            fail(f"Supply the ${name} query parameter.")
        value = parameters[name]
    else:
        raw = "".join(t.text for t in items)
        try:
            value = int(raw) if integer else float(raw)
        except (ValueError, OverflowError):
            fail("Use a numeric literal or parameter for score thresholds and an integer for SKIP/LIMIT.")
    if type(value) not in ({int} if integer else {int, float}):
        fail("Score thresholds must be finite numbers; SKIP/LIMIT must be nonnegative integers.")
    try:
        valid = value >= 0 if integer else math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        fail("Score thresholds must be finite numbers; SKIP/LIMIT must be nonnegative integers.")
    return value


def validate_literal(items, *, integer=False):
    if len(items) == 2 and items[0].text == "$" and items[1].kind in {"word", "identifier"}:
        return
    literal(items, {}, integer=integer)


@dataclass
class Predicate:
    model: str
    expression: str
    inputs: list[str]
    prompt: str
    comparison: str | None = None
    threshold: list | None = None

    def accepts(self, value, parameters):
        if self.comparison is None:
            if type(value) is not bool:
                fail("A model filter must return a Boolean for every input. No result was published.")
            return value
        try:
            valid = type(value) in {int, float} and math.isfinite(value)
        except OverflowError:
            valid = False
        if not valid:
            fail("A score filter must return a finite number for every input. No result was published.")
        compare = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le,
                   "=": operator.eq, "<>": operator.ne, "!=": operator.ne}[self.comparison]
        return compare(value, literal(self.threshold, parameters))


def predicate(items, aliases):
    items = ungroup(items)
    if len(items) < 3 or items[0].text.upper() not in {"LLM", "LLM_SCORE"} or items[1].text != "(":
        fail("Use a Boolean llm() predicate or compare llm_score() with a numeric threshold.")
    args, end = arguments(items, 1)
    if len(args) != 2 or any(len(arg) != 1 for arg in args):
        fail("Use two literal arguments: a configured model alias and a prompt.")
    model, prompt = (string_value(arg[0]) for arg in args)
    if model in {"mock", "mock:echo"} or model not in aliases:
        fail("Model filters require a configured live model alias.")
    inputs, outputs = prompt_fields(prompt)
    comparison, threshold = None, None
    if items[0].text.upper() == "LLM":
        if end != len(items) - 1 or len(outputs) != 1 or outputs[0]["type"].upper() not in {"BOOL", "BOOLEAN"}:
            fail("Declare exactly one Boolean output, for example llm('qwen', '{{n.text}} {keep BOOLEAN}').")
    else:
        tail = items[end + 1:]
        size = 2 if len(tail) > 1 and tail[1].text in {"=", ">"} else 1
        comparison = "".join(t.text for t in tail[:size])
        threshold = tail[size:]
        if comparison not in {">", ">=", "<", "<=", "=", "<>", "!="} or not threshold:
            fail("Compare llm_score() with a numeric threshold, for example >= $minimum_score.")
        validate_literal(threshold)
    mapped = prompt
    for i, value in enumerate(inputs):
        mapped = mapped.replace("{{" + value + "}}", "{{gm_input_" + str(i) + "}}")
    expression = f"{items[0].text}({encoded(model)}, {encoded(mapped)})"
    validate_semantic("RETURN " + expression, aliases=aliases)
    return Predicate(model, expression, inputs, prompt, comparison, threshold)


def extract(statement, aliases):
    """Return a source query and a restricted model-filter plan, or None."""
    items = tokens(statement)
    if items and items[-1].text == ";": items = items[:-1]
    boundaries = list(clauses(items))
    candidates = []
    for position, (start, name) in enumerate(boundaries):
        end = boundaries[position + 1][0] if position + 1 < len(boundaries) else len(items)
        if name == "WHERE" and model_calls(items[start + 1:end]):
            candidates.append((position, start, end))
    if not candidates: return None
    if any(t.kind == "symbol" and t.text == ";" for t in items):
        fail("Run one read-only query at a time.")
    if len(candidates) != 1 or any(name == "UNION" for _, name in boundaries):
        fail("Use one terminal model WHERE clause; UNION and model filters in earlier scopes are unsupported.")
    position, start, end = candidates[0]
    prior = [(i, name) for i, name in boundaries[:position] if name in {"MATCH", "WITH"}]
    if prior and prior[-1][1] == "MATCH" and prior[-1][0] and items[prior[-1][0] - 1].text.upper() == "OPTIONAL":
        fail("Put WITH after OPTIONAL MATCH before applying a model filter.")
    if any(name not in {"SET", "RETURN", "ORDER", "SKIP", "LIMIT"} for _, name in boundaries[position + 1:]):
        fail("Place the model WHERE after all MATCH/WITH clauses, immediately before SET or RETURN.")
    returns = [i for i, name in boundaries if name == "RETURN"]
    if len(returns) != 1 or returns[0] < end:
        fail("Finish model filters with one RETURN of named nodes or relationships.")
    projection_end = next((i for i, name in boundaries if i > returns[0] and name in {"ORDER", "SKIP", "LIMIT"}), len(items))
    columns, parts = [], []
    for token in items[returns[0] + 1:projection_end]:
        if token.text == ",": parts.append([])
        elif parts: parts[-1].append(token)
        else: parts = [[token]]
    for part in parts:
        if (len(part) not in {1, 3} or any(t.kind not in {"word", "identifier"} for t in part)
                or len(part) == 3 and part[1].text.upper() != "AS"):
            fail("Return named nodes or relationships. Put grouping and DISTINCT in WITH before the model WHERE.")
        columns.append(part[-1].text.strip("`").replace("``", "`"))
    if not columns or len(set(columns)) != len(columns):
        fail("Return each graph column with a unique name.")
    normal, filters = [], []
    for part in conjuncts(items[start + 1:end]):
        if model_calls(part): filters.append(predicate(part, aliases))
        else: normal.append("(" + text(part) + ")")
    if not 1 <= len(filters) <= 8:
        fail("Use between one and eight model predicates.")
    window, suffix = {}, len(items)
    for position, (i, name) in enumerate(boundaries):
        if name not in {"SKIP", "LIMIT"}: continue
        if i < returns[0]: continue  # Explicit WITH candidate budgets stay in Neo4j.
        stop = boundaries[position + 1][0] if position + 1 < len(boundaries) else len(items)
        if name in window or name == "SKIP" and "LIMIT" in window:
            fail("Use at most one SKIP followed by one LIMIT after RETURN.")
        window[name] = items[i + 1:stop]
        validate_literal(window[name], integer=True)
        suffix = min(suffix, i)
    if any(name == "ORDER" and i > suffix for i, name in boundaries):
        fail("Place ORDER BY before SKIP/LIMIT.")
    read = text(items[:start]) + (" WHERE " + " AND ".join(normal) if normal else "") + "\n" + text(items[end:suffix])
    return read, filters, columns, window


def add_inputs(statement, filters):
    items = tokens(statement)
    final_return = max(i for i, name in clauses(items) if name == "RETURN")
    boundary = next((i for i, name in clauses(items) if i > final_return and name in {"ORDER", "SKIP", "LIMIT"}), len(items))
    extra = [f"({value}) AS __gm_filter_{n}_{i}" for n, item in enumerate(filters) for i, value in enumerate(item.inputs)]
    if not extra: return statement
    offset = items[boundary].start if boundary < len(items) else len(statement)
    return statement[:offset].rstrip() + ", " + ", ".join(extra) + "\n" + statement[offset:]


def apply(plan, graph, parameters, calls):
    """Keep complete selected rows, their graph elements and relationship endpoints."""
    from .database_job_context import checkpoint
    rows, details = plan.candidates, []
    candidate_count = len(rows)
    for number, item in enumerate(plan.filters):
        count = len(rows)
        answers = calls.run(item, [row[1][number] for row in rows], stage="filtering_model", target=f"Filter {number + 1}")
        rows = [row for row, answer in zip(rows, answers) if item.accepts(answer, parameters)]
        details.append({"prompt": item.prompt, "model_alias": item.model, "inputs": item.inputs,
                        "comparison": item.comparison, "threshold": literal(item.threshold, parameters) if item.threshold else None,
                        "evaluated": count, "kept": len(rows), "dropped": count - len(rows)})
        checkpoint("filtering_model", count, count, message=f"Filter {number + 1}: kept {len(rows):,} of {count:,}", usage=calls.usage)
    kept = len(rows)
    skip = literal(plan.window["SKIP"], parameters, integer=True) if "SKIP" in plan.window else 0
    limit = literal(plan.window["LIMIT"], parameters, integer=True) if "LIMIT" in plan.window else None
    rows = rows[skip:None if limit is None else skip + limit]
    vertices, edges = set(), set()
    for projected, _, inputs in rows:
        for column in plan.columns:
            value = projected[column]
            if value is None: continue
            if not isinstance(value, dict) or len(value) != 1 or not ({"node", "relationship"} & value.keys()):
                fail("Model filters return named nodes or relationships, not paths, lists or scalar values.")
            (vertices if "node" in value else edges).add(key(next(iter(value.values()))))
        plan.capture_assignments(projected, inputs)
    graph["edges"] = [edge for edge in graph["edges"] if key(edge["id"]) in edges]
    for edge in graph["edges"]:
        vertices.update((key(edge["source"]), key(edge["target"])))
    graph["vertices"] = [vertex for vertex in graph["vertices"] if key(vertex["id"]) in vertices]
    plan.selected_rows = [row[0] for row in rows]
    plan.candidates.clear()
    return {"filters": details, "filter_summary": {"candidates": candidate_count, "kept": kept,
            "dropped": candidate_count - kept, "returned": len(rows), "skipped_by_window": kept - len(rows)}}
