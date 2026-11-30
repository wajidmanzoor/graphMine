"""Compile result-only SET annotations without ever sending writes to Neo4j.

The read prefix and final row selection execute once in Neo4j. Prompt inputs
travel with those exact rows; we never rematch a projected graph to recover them.
"""

from dataclasses import dataclass, field

from .database_sources import json_value, validate_cypher
from .errors import AnalyticsError
from .semantic_loader import encoded, key
from .semantic_validation import arguments, prompt_fields, string_value, tokens, validate_semantic
from .query_model_calls import ModelCalls, request


def fail(message):
    raise AnalyticsError(message, "query_annotation", 422)


def identifier(token):
    if token.kind not in {"word", "identifier"}:
        fail("Use named nodes or relationships as annotation targets.")
    return token.text[1:-1].replace("``", "`") if token.kind == "identifier" else token.text


def split(items):
    parts, start, depth = [], 0, 0
    for i, token in enumerate(items):
        if token.kind != "symbol":
            continue
        if token.text in {"(", "[", "{"}:
            depth += 1
        elif token.text in {")", "]", "}"}:
            depth -= 1
        elif token.text == "," and depth == 0:
            parts.append(items[start:i]); start = i + 1
    parts.append(items[start:])
    return parts


@dataclass
class Assignment:
    variable: str
    property: str
    model: str
    expression: str
    inputs: list[str]
    column: str = ""
    rows: dict = field(default_factory=dict)


@dataclass
class AnnotationPlan:
    statement: str
    assignments: list[Assignment]
    used: int = 0
    filters: list = field(default_factory=list)
    columns: list = field(default_factory=list)
    window: dict = field(default_factory=dict)
    candidates: list = field(default_factory=list)
    selected_rows: list = field(default_factory=list)

    def reset(self):
        self.used = 0
        self.candidates.clear()
        self.selected_rows.clear()
        for assignment in self.assignments:
            assignment.rows.clear()

    def visible(self, record):
        return {name: record[name] for name in record.keys() if not name.startswith(("__gm_input_", "__gm_filter_"))}

    def capture(self, record, projected):
        def values(item, prefix):
            result = []
            for i in range(len(item.inputs)):
                value = json_value(record[f"{prefix}_{i}"])
                result.append(value if isinstance(value, str) else encoded(value))
            return result
        inputs = [values(item, f"__gm_input_{n}") for n, item in enumerate(self.assignments)]
        if self.filters:
            from neo4j.graph import Node, Relationship
            if any(record[name] is not None and not isinstance(record[name], (Node, Relationship)) for name in self.columns):
                fail("Model filters return named nodes or relationships, not paths, lists or scalar values.")
            filters = [values(item, f"__gm_filter_{n}") for n, item in enumerate(self.filters)]
            candidate = (projected, filters, inputs)
            self.used += len(encoded(candidate).encode())
            if self.used > 64 * 1024 * 1024:
                raise AnalyticsError("Model candidate rows exceed the 64 MiB budget. Narrow the source query.", "resource_limit")
            self.candidates.append(candidate)
        else:
            self.capture_assignments(projected, inputs)

    def capture_assignments(self, projected, inputs):
        for number, assignment in enumerate(self.assignments):
            target = projected.get(assignment.column)
            if not isinstance(target, dict) or len(target) != 1 or not ({"node", "relationship"} & target.keys()):
                fail(f"{assignment.variable} must return a real node or relationship for SET {assignment.variable}.{assignment.property}.")
            kind = "vertices" if "node" in target else "edges"
            identity = key(next(iter(target.values())))
            values = inputs[number]
            previous = assignment.rows.get((kind, identity))
            if previous is not None and previous != values:
                fail(f"Multiple rows give {assignment.variable}.{assignment.property} different inputs. Group them with WITH and collect() before SET.")
            if previous is None:
                self.used += len(encoded(values).encode())
                if self.used > 64 * 1024 * 1024:
                    raise AnalyticsError("Model input rows exceed the 64 MiB budget. Narrow the source query.", "resource_limit")
            assignment.rows[(kind, identity)] = values


def compile_annotations(statement, aliases):
    from .query_filters import extract, add_inputs
    filtered = extract(statement, aliases)
    if filtered is None:
        return _compile_annotations(statement, aliases)
    if any(t.kind in {"word", "identifier"} and identifier(t).startswith("__gm_") for t in tokens(statement)):
        fail("Names beginning with __gm_ are reserved for query execution.")
    read, filters, columns, window = filtered
    plan = _compile_annotations(read, aliases) or AnnotationPlan(read, [])
    plan.statement = add_inputs(plan.statement, filters)
    plan.filters, plan.columns, plan.window = filters, columns, window
    assigned = {(item.variable, item.property) for item in plan.assignments}
    items = tokens(plan.statement)
    for i, token in enumerate(items[:-2]):
        if (token.kind in {"word", "identifier"} and items[i + 1].text == "."
                and items[i + 2].kind in {"word", "identifier"}
                and (identifier(token), identifier(items[i + 2])) in assigned):
            fail("Model filters cannot read attributes generated by SET in the same query.")
    validate_cypher(plan.statement)
    return plan


def _compile_annotations(statement, aliases):
    items = tokens(statement)
    if items and items[-1].text == ";":
        items = items[:-1]
    depth, clauses = 0, []
    for i, token in enumerate(items):
        if token.kind == "symbol":
            if token.text in {"(", "[", "{"}:
                depth += 1
            elif token.text in {")", "]", "}"}:
                depth -= 1
        if depth == 0 and token.kind == "word" and token.text.upper() in {"SET", "RETURN", "ORDER", "SKIP", "LIMIT"} and (not i or items[i - 1].text not in {".", "$", ":", "AS"}):
            clauses.append((i, token.text.upper()))
    setters = [i for i, name in clauses if name == "SET"]
    model_calls = [t for i, t in enumerate(items[:-1]) if t.kind == "word" and t.text.upper().startswith("LLM") and items[i + 1].text == "("]
    if not setters and not model_calls:
        validate_cypher(statement)
        return None
    if len(setters) != 1:
        fail("Attach model output with SET node.summary = llm('qwen', '…') before RETURN. Use one SET clause with comma-separated attributes.")
    start = setters[0]
    returns = [i for i, name in clauses if name == "RETURN" and i > start]
    if len(returns) != 1:
        fail("Finish annotations with RETURN and the named nodes or relationships to display.")
    end = returns[0]
    suffix = next((i for i, name in clauses if i > end and name in {"ORDER", "SKIP", "LIMIT"}), len(items))
    returned = {}
    for part in split(items[end + 1:suffix]):
        if not part or len(part) not in {1, 3} or len(part) == 3 and part[1].text.upper() != "AS":
            fail("After SET, return named graph elements, optionally AS an alias. Put grouping or DISTINCT in WITH before SET.")
        name, column = identifier(part[0]), identifier(part[-1])
        if name in returned or column in returned.values():
            fail("Return each graph variable once with a unique column name.")
        returned[name] = column
    assignments, extra, assigned = [], [], set()
    for number, part in enumerate(split(items[start + 1:end])):
        if len(part) < 8 or part[1].text != "." or part[3].text != "=":
            fail("Use SET node.attribute = llm('qwen', '…') or SET edge.attribute = llm_score('qwen', '…').")
        variable, prop = identifier(part[0]), identifier(part[2])
        if variable not in returned:
            fail(f"Return {variable} explicitly so its generated {prop} attribute belongs to the result graph.")
        if prop.startswith(("__gm_", "gm_")) or prop == "neo4j_labels":
            fail("Choose an attribute name outside the reserved graph metadata fields.")
        if (variable, prop) in assigned:
            fail("Assign each graph attribute only once per query.")
        assigned.add((variable, prop))
        expression = part[4:]
        if expression[0].text.upper() not in {"LLM", "LLM_SCORE"} or expression[1].text != "(":
            fail("Each SET value must be llm() or llm_score(). Aggregate source inputs with WITH before SET.")
        args, closing = arguments(expression, 1)
        if closing != len(expression) - 1 or len(args) != 2 or any(len(arg) != 1 for arg in args):
            fail("Use two literal arguments: a configured model alias and a prompt.")
        model, prompt = (string_value(arg[0]) for arg in args)
        if model in {"mock", "mock:echo"}:
            fail("Use a real configured model alias, such as 'qwen'. Query annotations always call the model.")
        if model not in aliases:
            fail(f"Model alias '{model}' is not configured. Open Model configuration to see available aliases.")
        inputs, _ = prompt_fields(prompt)
        for i, value in enumerate(inputs):
            # prompt_fields has already validated expressions as read-only.
            prompt = prompt.replace("{{" + value + "}}", "{{gm_input_" + str(i) + "}}")
            extra.append(f"({value}) AS __gm_input_{number}_{i}")
        native = f"{expression[0].text}({encoded(model)}, {encoded(prompt)})"
        validate_semantic("RETURN " + native, aliases=aliases)
        assignments.append(Assignment(variable, prop, model, native, inputs, returned[variable]))
    if not assignments or len(assignments) > 8:
        fail("Use between one and eight generated attributes per query.")
    prefix = statement[:items[start].start]
    projection = statement[items[end].start:items[suffix - 1].end]
    tail = statement[items[suffix].start:items[-1].end] if suffix < len(items) else ""
    read = prefix + "\n" + projection + (", " + ", ".join(extra) if extra else "") + "\n" + tail
    read_items = tokens(read)
    for i, token in enumerate(read_items[:-2]):
        if token.kind in {"word", "identifier"} and read_items[i + 1].text == "." and read_items[i + 2].kind in {"word", "identifier"}:
            if (identifier(token), identifier(read_items[i + 2])) in assigned:
                fail("Generated attributes are available in the result graph. Filter and order source rows before SET; do not read a generated attribute in the same query.")
        if token.text.upper().startswith("LLM") and read_items[i + 1].text == "(":
            fail("Place model calls in SET annotations; source selection runs before the model.")
    if any(t.kind in {"word", "identifier"} and identifier(t).startswith("__gm_") for t in items):
        fail("Names beginning with __gm_ are reserved for query execution.")
    validate_cypher(read)
    return AnnotationPlan(read, assignments)


def prepare(runtime, body):
    from .semantic_policy import execution_policy
    from .semantic_providers import catalog
    aliases = {item["alias"] for item in catalog(runtime)["aliases"]}
    plan = compile_annotations(body.statement, aliases)
    if plan:
        from .semantic_engine import live_supported
        if not live_supported():
            raise AnalyticsError("Install the pinned semantic engine before running model annotations.", "semantic_unavailable", 503)
        if body.projection != "elements":
            fail("Use Existing graph mode for SET annotations on nodes and relationships.")
        from .query_filters import literal
        for value in plan.window.values():
            literal(value, body.parameters, integer=True)
        for predicate in plan.filters:
            if predicate.threshold:
                literal(predicate.threshold, body.parameters)
        for assignment in [*plan.filters, *plan.assignments]:
            execution_policy(runtime, request(body, assignment))
    return plan


def annotate(runtime, body, plan, graph):
    from .query_filters import apply
    calls = ModelCalls(runtime, body, graph)
    filters = apply(plan, graph, body.parameters, calls) if plan.filters else {}
    records = {kind: {key(v["id"]): v for v in graph[kind]} for kind in ("vertices", "edges")}
    targets_seen = set()
    for assignment in plan.assignments:
        for kind, identity in assignment.rows:
            target = (kind, identity, assignment.property)
            if target in targets_seen:
                fail("Different variables assign the same graph attribute. Return one target per assignment.")
            targets_seen.add(target)
    for assignment in plan.assignments:
        if not assignment.rows:
            continue
        targets = list(assignment.rows)
        answers = calls.run(assignment, list(assignment.rows.values()), stage="annotating_model", target=f"{assignment.variable}.{assignment.property}")
        for (kind, identity), answer in zip(targets, answers):
            records[kind][identity].setdefault("attributes", {})[assignment.property] = answer
    return {**calls.details(), **filters,
            "annotation_scope": "SET annotates selected result graph elements only; ordinary selection, model filters and final SKIP/LIMIT precede annotations."}
