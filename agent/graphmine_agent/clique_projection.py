"""Simple, unweighted display adjacency for undirected clique results only.

Source snapshots are immutable. A connection uses the first relationship ID;
bounded source-record previews explain collapsed relationships in the inspector.
The complete records remain in the saved input and report inputs.json.
"""
from .graph_context import identity

PROBLEMS = frozenset({"maximal-cliques", "maximum-clique", "k-cliques"})
KIND = "simple-undirected-clique-v1"
SOURCE_PREVIEW_LIMIT = 32


def pair(edge):
    return tuple(sorted((identity(edge["source"]), identity(edge["target"]))))


def metadata(edges, dropped=0):
    return {"kind": KIND, "connection_count": len(edges),
            "source_relationship_count": sum(e["source_relationship_count"] for e in edges) + dropped,
            "dropped_self_loop_count": dropped, "source_records": "saved_input",
            "source_preview_limit": SOURCE_PREVIEW_LIMIT}


def project(graph, problem):
    if graph is None or problem not in PROBLEMS or graph.get("graph", {}).get("directed", False):
        return graph
    if graph.get("projection", {}).get("kind") == KIND:
        return graph
    connections, dropped = {}, 0
    for edge in graph.get("edges", []):
        key = pair(edge)
        if key[0] == key[1]:
            dropped += 1
            continue
        if key not in connections:
            connections[key] = {"id": edge["id"], "source": edge["source"], "target": edge["target"],
                                "source_relationship_count": 0, "source_relationships": []}
        connection = connections[key]
        connection["source_relationship_count"] += 1
        if len(connection["source_relationships"]) < SOURCE_PREVIEW_LIMIT:
            connection["source_relationships"].append(edge)
        else:
            connection["source_relationships_truncated"] = True
    edges = list(connections.values())
    return {**graph, "graph": {**graph.get("graph", {}), "directed": False,
                              "allows_self_loops": False, "allows_parallel_edges": False},
            "edges": edges, "projection": metadata(edges, dropped)}
