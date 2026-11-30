"""Read-only starter graphs: cap vertices before returning their connections.

These are local picker metadata, never database discovery. The named schemas
match the benchmark loaders and their IU counterparts. User drafts take
precedence over these defaults in the workspace.
"""


def _quoted(value):
    return "`" + value.replace("`", "``") + "`"


def _neighborhood(label=None, relationship=None, *, same_type=True):
    node = ":" + _quoted(label) if label else ""
    neighbor_node = node if same_type else ""
    edge = ":" + _quoted(relationship) if relationship else ""
    return f"""// At most 200 nodes; retain connections inside a two-hop neighborhood.
MATCH (seed{node})-[{edge}]-()
WITH DISTINCT seed LIMIT 128
WITH seed, COUNT {{ (seed)-[{edge}]-() }} AS degree
ORDER BY degree DESC
LIMIT 1
MATCH (seed)-[{edge}]-(neighbor{neighbor_node})
WHERE neighbor <> seed
WITH DISTINCT seed, neighbor LIMIT 63
WITH seed, collect(neighbor) AS neighbors
WITH [seed] + neighbors AS core
UNWIND core AS anchor
OPTIONAL MATCH (anchor)-[{edge}]-(candidate{neighbor_node})
WHERE NOT candidate IN core
WITH DISTINCT core, candidate LIMIT 200
WITH core, collect(candidate) AS candidates
WITH core + candidates[..200 - size(core)] AS nodes
UNWIND nodes AS a
MATCH (a)-[r{edge}]->(b)
WHERE b IN nodes AND a <> b
RETURN a, r, b"""


def _bipartite(left_label, right_label, relationship, *, candidates=120):
    left, right, edge = map(_quoted, (left_label, right_label, relationship))
    ranked = (f"\nWITH seed, left, COUNT {{ (left)-[:{edge}]-() }} AS degree\n"
              "ORDER BY degree DESC\nLIMIT 120") if candidates > 120 else ""
    return f"""// At most 120 {left_label} + 80 {right_label} nodes (200 total).
// A shared seed keeps the graph connected; keep the most shared neighbors.
MATCH (seed:{right})
WITH seed LIMIT 128
WITH seed, COUNT {{ (seed)-[:{edge}]-() }} AS degree
ORDER BY degree DESC
LIMIT 1
MATCH (seed)-[:{edge}]-(left:{left})
WITH DISTINCT seed, left LIMIT {candidates}{ranked}
WITH seed, collect(left) AS leftNodes
UNWIND leftNodes AS left
OPTIONAL MATCH (left)-[:{edge}]-(right:{right})
WHERE right <> seed
WITH seed, leftNodes, right, count(DISTINCT left) AS shared
ORDER BY shared DESC
WITH seed, leftNodes, collect(right)[..79] AS neighbors
WITH leftNodes, [seed] + neighbors AS rightNodes
UNWIND leftNodes AS left
MATCH (left)-[r:{edge}]-(right:{right})
WHERE right IN rightNodes
RETURN left, r, right"""


_AIRPORTS = """// At most 200 airports; one undirected edge per existing flight route.
// Check route existence without returning millions of individual flights.
MATCH (a:Airport)
WITH a LIMIT 200
WITH collect(a) AS airports
UNWIND airports AS source
UNWIND airports AS target
WITH source, target
WHERE elementId(source) < elementId(target)
  AND EXISTS { (source)-[:FLIGHT]-(target) }
RETURN source, target, 'FLIGHT_ROUTE' AS type"""


_STARTERS = {
    "amazon": (_neighborhood("Product", "ALSO_BUY"), "elements",
               "Undirected product co-purchase network", "k-core and community detection"),
    "yelp": (_neighborhood("User", "FRIEND"), "elements",
             "Undirected Yelp friendship network", "k-core and community detection"),
    "ldbc-snb": (_neighborhood("Person", "KNOWS"), "elements",
                 "Undirected social network", "k-core and community detection"),
    "movielens-32m": (_bipartite("User", "Movie", "RATED"), "elements",
                     "Bipartite user–movie ratings graph", "maximal bicliques and k-core"),
    "movielens-genome": (_bipartite("Movie", "Tag", "HAS_TAG"), "elements",
                        "Bipartite movie–tag graph", "maximal bicliques and k-core"),
    "stackoverflow": (_bipartite("Post_question", "Tag", "TAG_TO"), "elements",
                      "Bipartite question–tag graph", "maximal bicliques and k-core"),
    "fars": (_bipartite("Vehicle", "Damage", "POSITION_OF", candidates=2000), "elements",
             "Bipartite vehicle–damage-position graph", "maximal bicliques and k-core"),
    "ontime": (_AIRPORTS, "rows", "Undirected airport route sample", "k-core and community detection"),
}

_ALIASES = {"ml32m": "movielens-32m", "mlgenome": "movielens-genome",
            "snb100": "ldbc-snb", "snb": "ldbc-snb", "stackof": "stackoverflow",
            "fars20-22": "fars"}


def starter_defaults(identifier=None, *, label=None, relationship=None):
    starter = _STARTERS.get(_ALIASES.get(identifier, identifier))
    query, projection, title, problems = starter or (
        _neighborhood(label, relationship, same_type=False), "elements", "Undirected neighborhood graph",
        "k-core and connected components",
    )
    return {
        "default_query": query,
        "default_direction": "undirected",
        "default_projection": projection,
        "starter_description": f"{title} · up to 200 nodes · try {problems}.",
    }
