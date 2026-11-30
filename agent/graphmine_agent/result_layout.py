"""Dependency-free group collection wire protocol; see RESULT_COLLECTIONS.md.

The library and agent validate this protocol independently so either package
can read results without importing the other's runtime dependencies.
"""

LAYOUT = "group-port-reference-v1"
GROUP_REFERENCE = {"$port": "groups"}


def same_json(left, right):
    """JSON equality that preserves identifier types, order and all attributes."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_json(value, right[key]) for key, value in left.items())
    if isinstance(left, list):
        return len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return left == right


def compact_groups(output):
    """Validate current references or replace a proven legacy duplicate, lazily.

    Only result.groups ↔ ports.groups.value is covered. Other fields, different
    collections and user attributes are never interpreted as references.
    """
    if not isinstance(output, dict):
        return output
    layout = output.get("collection_layout")
    if layout is not None and layout != LAYOUT:
        raise ValueError("Unsupported result collection layout")
    data, ports = output.get("result"), output.get("ports")
    port = ports.get("groups", {}) if isinstance(ports, dict) else {}
    valid_port = isinstance(port, dict) and port.get("type") == "vertex_groups" and isinstance(port.get("value"), list)
    if layout == LAYOUT:
        if not valid_port or not isinstance(data, dict) or data.get("groups") != GROUP_REFERENCE:
            raise ValueError("Invalid group collection reference")
        return output
    if (valid_port and isinstance(data, dict) and isinstance(data.get("groups"), list)
            and same_json(data["groups"], port["value"])):
        return {**output, "collection_layout": LAYOUT, "result": {**data, "groups": dict(GROUP_REFERENCE)}}
    return output
