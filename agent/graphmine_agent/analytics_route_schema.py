"""Constrained routing choices and display actions for saved analytics results."""

from __future__ import annotations

import json
import re
from copy import deepcopy

from ._families import TOPICS
from .analytics_plan_schema import _choices, _object


def _first_sentence(text, limit=120):
    sentence = re.split(r"(?<=[.;])\s", text.strip(), maxsplit=1)[0]
    return (
        sentence if len(sentence) <= limit else sentence[:limit].rsplit(" ", 1)[0] + "…"
    )


# Parameter choices that change what is computed, shown while routing.
ROUTE_CHOICES = ("solution_quality", "objective", "mode", "weight_mode")


def route_catalog(cards, families):
    """Compact problem contracts after narrowing to ranked topic candidates."""
    by_id = {card["id"]: card for card in cards}
    catalog = []
    for family in families:
        problems = []
        for problem in family["problems"]:
            card = by_id[problem]
            row = {
                "id": card["id"],
                "title": card["title"],
                "about": _first_sentence(card["description"]),
                "topic": TOPICS.get(card.get("topic_id"), {}).get("title", ""),
                "quality": card["quality"],
                "input": card["input_kind"],
            }
            choices = {
                name: spec["choices"]
                for name, spec in card["parameters"].items()
                if name in ROUTE_CHOICES and spec.get("choices")
            }
            if choices:
                row["choices"] = choices
            if "requirements" in card:
                row["requirements"] = card["requirements"]
            problems.append(row)
        catalog.append(
            {"family": family["id"], "title": family["title"], "problems": problems}
        )
    return catalog


CLIQUE_PROBLEMS = {"maximal-cliques", "maximum-clique", "k-cliques"}
# Enumerated for the model; larger results are still browsable on the page.
GROUP_TARGETS = 300


def _display(value):
    return value if isinstance(value, str) else json.dumps(value)


def view_targets(saved, titles, selection=None, entities=()):
    """What the results page can show for a saved result, named as the page names it.

    Labels follow the page exactly ("Clique 3", "Group 7"), so a person's words
    and the model's choice both refer to something the page can display.
    """
    order = list(saved.get("order", saved.get("steps", {})))
    outputs, grouped, positions = [], [], False
    for step_id in order:
        result = (saved.get("steps", {}).get(step_id) or {}).get("result") or {}
        ports = result.get("ports") or {}
        problem = result.get("problem")
        method = titles.get(problem, problem or step_id)
        for name, port in ports.items():
            outputs.append(
                {
                    "label": f"{method}: {name.replace('_', ' ')}",
                    "step": step_id,
                    "port": name,
                }
            )
            positions = positions or port.get("type") == "vertex_positions"
        # The page groups by a step's partition, else its first group list.
        partition = next(
            (n for n, p in ports.items() if p.get("type") == "vertex_partition"), None
        )
        lists = next(
            (n for n, p in ports.items() if p.get("type") == "vertex_groups"), None
        )
        name = partition or lists
        if not name or not isinstance(ports[name].get("value"), list):
            continue
        groups, members, owner, overlapping = {}, {}, {}, False
        for index, row in enumerate(ports[name]["value"]):
            if not isinstance(row, dict):
                continue
            pairs = (
                [(row.get("part"), row.get("vertex"))]
                if partition
                else [(row.get("group", index), v) for v in row.get("vertices", [])]
            )
            for key, vertex in pairs:
                marker, vertex = json.dumps(key, sort_keys=True), json.dumps(vertex)
                groups.setdefault(marker, key)
                members.setdefault(marker, set()).add(vertex)
                overlapping = overlapping or owner.setdefault(vertex, marker) != marker
        clique = problem in CLIQUE_PROBLEMS
        labelled = [
            {
                "key": key,
                "label": f"Clique {position + 1}"
                if clique
                else f"Group {_display(key)}",
                "size": len(members[marker]),
            }
            for position, (marker, key) in enumerate(groups.items())
        ]
        if labelled:
            grouped.append(
                {
                    "step": step_id,
                    "port": name,
                    "noun": "clique" if clique else "group",
                    "groups": labelled,
                    "overlapping": overlapping,
                }
            )
    if not outputs:
        return None
    # The selected group's step first; otherwise the latest step with groups.
    grouped.sort(
        key=lambda row: (
            not (selection and selection.step == row["step"]),
            -order.index(row["step"]),
        )
    )
    groups = grouped[0] if grouped else None
    layouts = ["cose", "circle", "grid"]
    # As on the page: shared vertices cannot be placed in one group's cluster.
    if groups and not groups["overlapping"]:
        layouts.append("groups")
    if positions:
        layouts.append("computed")
    return {
        "outputs": outputs,
        "groups": groups,
        "layouts": layouts,
        "entities": [row["id"] for row in entities],
    }


def view_schema(targets):
    """Typed display changes the results page can carry out; nothing is computed."""
    actions = [
        _object({"kind": {"const": "open_results"}}),
        _object(
            {
                "kind": {"const": "show_output"},
                "output": {"enum": [row["label"] for row in targets["outputs"]]},
            }
        ),
        _object({"kind": {"const": "layout"}, "layout": {"enum": targets["layouts"]}}),
        _object(
            {
                "kind": {"const": "search"},
                "text": {"type": "string", "minLength": 1, "maxLength": 200},
            }
        ),
    ]
    if targets["groups"]:
        labels = [row["label"] for row in targets["groups"]["groups"][:GROUP_TARGETS]]
        actions.append(
            _object(
                {
                    "kind": {"const": "show_group"},
                    "group": {"enum": ["largest", "all", *labels]},
                }
            )
        )
    if targets["entities"]:
        actions.append(
            _object(
                {
                    "kind": {"const": "highlight"},
                    "vertices": {
                        "type": "array",
                        "items": {"enum": targets["entities"]},
                        "minItems": 1,
                        "maxItems": 20,
                        "uniqueItems": True,
                    },
                }
            )
        )
    return {"oneOf": actions}


def route_schema(cards, *, facts=(), targets=None, descriptions=(), lookups=(), sources=(), gap_cards=()):
    """One decision: a new calculation, a display change, an answer from saved facts,
    a clarifying question, or unsupported. Each is one state, not independent flags.
    """
    message = {"type": "string", "maxLength": 1000}
    variants = [
        _object(
            {
                "intent": {"const": "calculate"},
                "problems": {
                    "type": "array",
                    "items": {"enum": [card["id"] for card in cards]},
                    "minItems": 1,
                    "maxItems": 8,
                    "uniqueItems": True,
                },
                "message": message,
            }
        ),
        _object(
            {
                "intent": {"const": "needs_information"},
                "message": message,
                "choices": _choices("needs_information"),
            },
            ["intent", "message"],
        ),
        _object({"intent": {"const": "unsupported"}, "message": message}),
    ]
    calculation = _object({
        "problems": deepcopy(variants[0]["properties"]["problems"]),
        "reason": {"type": "string", "minLength": 1, "maxLength": 600}})
    variants[0]["properties"]["ranked_calculations"] = {
        "type": "array", "minItems": 1, "maxItems": 3, "items": calculation}
    variants[0]["properties"]["cross_family_steps"] = {
        "type": "array", "maxItems": 24, "items": _object({
            "problem": {"enum": [card["id"] for card in cards]} if cards else {"type": "string"},
            "evidence": {"type": "string", "minLength": 1, "maxLength": 1000}})}
    if not cards:
        variants.pop(0)
    else:
        options = deepcopy(variants[0])
        options["properties"]["intent"] = {"const": "options"}
        variants.append(options)
    if descriptions:
        variants.append(_object({"intent": {"const": "describe_input"},
            "fact_ids": {"type": "array", "items": {"enum": [fact["id"] for fact in descriptions]},
                         "minItems": 1, "maxItems": 6, "uniqueItems": True}, "message": message}))
    if lookups:
        variants.append(_object({"intent": {"const": "lookup"},
            "lookup_id": {"enum": [choice["id"] for choice in lookups]}, "message": message}))
    if sources:
        variants.append(_object({"intent": {"const": "reply"},
            "source_ids": {"type": "array", "items": {"enum": [row["id"] for row in sources]},
                           "minItems": 1, "maxItems": 6, "uniqueItems": True},
            "message": {"type": "string", "minLength": 1, "maxLength": 2400}}))
        gap = next(row for row in variants if row["properties"]["intent"] == {"const": "needs_information"})
        gap["properties"]["choices"] = {"type": "array", "maxItems": min(4, len(cards)),
            "items": {"enum": [f"Use {card['title']}." for card in cards]} if cards else {"type": "string"}}
        if gap_cards:
            gap["properties"]["problem"] = {"enum": [card["id"] for card in gap_cards]}
    if targets:
        variants.append(
            _object(
                {
                    "intent": {"const": "view"},
                    "view": view_schema(targets),
                    "message": message,
                }
            )
        )
    if facts:
        variants.append(
            _object(
                {
                    "intent": {"const": "explain"},
                    "fact_ids": {
                        "type": "array",
                        "items": {"enum": [fact["id"] for fact in facts]},
                        "minItems": 1,
                        "maxItems": 6,
                        "uniqueItems": True,
                    },
                    "message": {"type": "string", "maxLength": 300},
                }
            )
        )
    return {"oneOf": variants}


def describe_targets(targets):
    """The display options as the model reads them; labels are exact enum values."""
    described = {
        "outputs": [row["label"] for row in targets["outputs"]],
        "layouts": targets["layouts"],
    }
    groups = targets["groups"]
    if groups:
        rows = groups["groups"]
        largest = max(rows, key=lambda row: row["size"])
        described["groups"] = {
            "noun": groups["noun"],
            "count": len(rows),
            "largest": {"label": largest["label"], "size": largest["size"]},
            "first_labels": [row["label"] for row in rows[:10]],
            "label_rule": "Clique 1, Clique 2, … in result order"
            if groups["noun"] == "clique"
            else "Group followed by the computed group ID",
        }
        if len(rows) > GROUP_TARGETS:
            described["groups"]["selectable"] = (
                f"Only the first {GROUP_TARGETS} labels, 'largest' and 'all' can be shown by request."
            )
    return described


LAYOUT_NAMES = {
    "cose": "Spread connections",
    "circle": "Circle",
    "grid": "Grid",
    "groups": "By group",
    "computed": "Computed coordinates",
}


def describe_view(view, labels):
    """The chat reply for a display change, written from the checked action."""
    kind = view["kind"]
    if kind == "show_output":
        return f"Showing {view['label']} on the results page."
    if kind == "layout":
        return f"Switching the graph layout to {LAYOUT_NAMES[view['layout']]}."
    if kind == "search":
        return f'Searching this output for "{view["text"]}".'
    if kind == "highlight":
        names = [
            labels.get(json.dumps(vertex), str(vertex)) for vertex in view["vertices"]
        ]
        return f"Highlighting {', '.join(names)} in the graph."
    if kind == "show_group":
        if view["group_key"] is None:
            return f"Showing {view['label']} on the results page."
        return (
            f"Showing {view['label']} ({view['size']:,} vertices) on the results page."
        )
    return "Opening the results for this analysis."


def resolve_view(action, targets, workflow_id):
    """The concrete instruction the page carries out, checked against the result."""
    resolved = {"kind": action["kind"], "workflow_id": workflow_id}
    if action["kind"] == "show_output":
        row = next(r for r in targets["outputs"] if r["label"] == action["output"])
        resolved.update(step=row["step"], port=row["port"], label=row["label"])
    elif action["kind"] == "layout":
        resolved["layout"] = action["layout"]
        if action["layout"] == "groups" and targets["groups"]:
            resolved.update(
                step=targets["groups"]["step"], port=targets["groups"]["port"]
            )
    elif action["kind"] == "search":
        resolved["text"] = action["text"].strip()
    elif action["kind"] == "highlight":
        resolved["vertices"] = list(action["vertices"])
    elif action["kind"] == "show_group":
        groups = targets["groups"]
        resolved.update(step=groups["step"], port=groups["port"], noun=groups["noun"])
        if action["group"] == "all":
            resolved.update(group_key=None, label=f"all {groups['noun']}s")
        else:
            rows = groups["groups"]
            row = (
                max(rows, key=lambda r: r["size"])  # First of equal sizes.
                if action["group"] == "largest"
                else next(r for r in rows if r["label"] == action["group"])
            )
            resolved.update(group_key=row["key"], label=row["label"], size=row["size"])
    return resolved
