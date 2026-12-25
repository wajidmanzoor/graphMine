"""Represent explicitly declared millisecond epochs exactly for native analytics."""

from datetime import UTC, datetime, timedelta

from .errors import AnalyticsError
from .graph_context import timestamp_unit


def normalize_input_time(data, kind):
    """Update only the loaded execution copy; uploaded files remain unchanged.

    The native temporal contract interprets integer timestamps as seconds and
    supports exact RFC 3339 fractions. Use that representation for milliseconds
    without guessing units from magnitude or rounding through floating point.
    """
    if not isinstance(data, dict):
        return  # Leave malformed shapes to the input validator.
    graphs = data.get("graphs", []) if kind == "graph_collection" else [data] if kind == "graph" else []
    if not isinstance(graphs, list):
        return
    for graph in graphs:
        if (not isinstance(graph, dict) or not isinstance(graph.get("graph"), dict)
                or not isinstance(graph["graph"].get("attributes", {}), dict)
                or not isinstance(graph.get("edges"), list)):
            continue
        if timestamp_unit(graph) != "milliseconds":
            continue
        for edge in graph.get("edges", []):
            if not isinstance(edge, dict):
                continue
            value = edge.get("timestamp")
            if type(value) is not int:
                continue
            try:
                moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)
            except OverflowError as error:
                raise AnalyticsError("Millisecond timestamps must be representable as RFC 3339 dates (years 1–9999).") from error
            edge["timestamp"] = moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
