"""Compact typed-ID examples and independent oracles for the installed Boost.Graph clients."""
from fractions import Fraction
from itertools import combinations
import math


A, B, C, D, E = IDS = [0, "0", 2**62 + 1, "tail", "isolate"]


def graph(edges, vertices=IDS, directed=True):
    return {
        "graph": {"id": "boost-consumer", "directed": directed,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in vertices],
        "edges": [{"id": str(i) if i % 2 else i, "source": edge[0], "target": edge[1],
                   **({"weight": edge[2]} if len(edge) == 3 else {})}
                  for i, edge in enumerate(edges)],
    }


def cases():
    signed = graph([(A, B, 4), (A, C, 10), (B, C, -3), (C, D, 2), (D, B, 5), (A, B, 7)])
    for backend in ("boost-johnson-s-all", "boost-floyd-warshall"):
        yield "many-source-shortest-paths", backend, signed, {
            "weight_policy": "allow_negative", "origins": [A, B], "destinations": [C, D, E]}
    yield "single-source-shortest-paths", "boost-bidirectional-dijkstra-point", graph([
        (A, B, 0), (B, C, 3), (A, C, 8), (C, D, 1)]), {"source": A, "cutoff": 3}
    diamond = graph([(A, B), (A, C), (B, D), (C, D), (A, D)])
    yield "dominator-tree", "boost", diamond, {"source": A}
    yield "transitive-reduction-condensation", "boost", diamond, {}
    yield "negative-cycles-min-mean-cycle", "boost", graph([(C, D, -2), (D, C, 1)]), {}
    yield "global-min-cut", "boost", graph([
        (A, B, 2), (A, C, 3), (B, C, 1), (C, D, 4), (B, D, 1), (A, B, 2)],
        IDS[:4], False), {"weight_mode": "edge_weight"}
    flow = graph([(A, B, 3), (A, B, 2), (A, C, 2), (B, C, 1), (B, D, 3), (C, D, 4)], IDS[:4])
    for backend in ("boost-dinic-edmonds-karp", "boost-push-relabel"):
        yield "max-flow-min-cut", backend, flow, {
            "source": A, "sink": D, "vertex_capacities": [{"vertex": B, "capacity": 1}]}
    yield "planarity", "boost", graph(combinations(IDS, 2), IDS, False), {"counterexample": True}
    yield "subgraph-isomorphism", "boost", graph([(A, B), (B, C), (A, C)], IDS[:3]), {
        "query_graph": graph([("x", "y"), ("y", "z")], list("xyz")), "induced": False}
    yield "bounded-paths-cycles", "boost", graph([(A, B), (B, A), (B, C), (C, A)], IDS[:3]), {
        "task": "all_cycles", "max_hops": 3}
    bipartite = graph([(A, C), (A, C), (A, D), (B, C)], IDS[:4], False)
    for v in bipartite["vertices"]:
        v["attributes"] = {"side": "left" if v["id"] in [A, B] else "right"}
    yield "bipartite-matching", "boost", bipartite, {
        "objective": "maximum_cardinality", "perfect_matching_required": True}
    yield "graph-reordering", "boost", graph([(A, D), (D, B), (B, C)]), {}
    yield "force-directed-layout", "boost", graph([
        (A, B, 1), (B, C, 1), (C, D, 1), (D, A, 1), (A, C, 2)],
        IDS[:4], False), {"force_model": "kamada_kawai", "iterations": 50}


def requests():
    return [dict(command="run", problem=problem, backend=backend, graph=data,
                 device="cpu", parameters=params, budget={"timeout_seconds": 5})
            for problem, backend, data, params in cases()]


def exact(value):
    return Fraction(int(value["numerator"]), int(value["denominator"]))


def check(request, row):
    problem, result, ports = request["problem"], row["result"], row["ports"]
    assert row["problem"] == problem
    assert all(port["complete"] for port in ports.values())
    assert row["diagnostics"]["solver"].startswith("boost::")
    approximate = problem in {"graph-reordering", "force-directed-layout"}
    assert row["quality"] == ("approximate" if approximate else "exact")
    edges = request["graph"]["edges"]
    if problem in {"many-source-shortest-paths", "single-source-shortest-paths"}:
        values = ports["distances"]["value"]
        costs = {(v.get("source"), v.get("target", v.get("vertex"))):
                 None if v["distance"] is None else exact(v["distance_exact"]) for v in values}
        assert len(costs) == len(values)
        if problem == "many-source-shortest-paths":
            expected = {(A, C): 1, (A, D): 3, (A, E): None, (B, C): -3, (B, D): -1, (B, E): None}
            method = ("johnson_all_pairs_shortest_paths" if request["backend"] == "boost-johnson-s-all"
                      else "floyd_warshall_all_pairs_shortest_paths")
        else:
            expected = {(None, v): d for v, d in zip(IDS, (0, 0, 3, None, None))}
            method = "astar_search"
        assert costs == expected and row["diagnostics"]["solver"] == "boost::" + method
    elif problem == "dominator-tree":
        assert {v["vertex"]: v["immediate_dominator"] for v in ports["dominators"]["value"]} == {
            A: A, B: A, C: A, D: A, E: None}
    elif problem == "transitive-reduction-condensation":
        reduced = ports["graph"]["value"]
        assert {(e["source"], e["target"]) for e in reduced["edges"]} == {(A, B), (A, C), (B, D), (C, D)}
        assert {v["id"] for v in reduced["vertices"]} == set(IDS)
    elif problem == "negative-cycles-min-mean-cycle":
        assert ports["detected"]["value"] is True
    elif problem == "global-min-cut":
        def cut(side):
            return sum(e["weight"] for e in edges if (e["source"] in side) != (e["target"] in side))

        best = min(cut(side) for size in range(1, 4) for side in combinations(IDS[:4], size))
        left, right = [set(group["vertices"]) for group in ports["groups"]["value"]]
        assert left and right and not left & right and left | right == set(IDS[:4])
        assert cut(left) == best == ports["value"]["value"]
    elif problem == "max-flow-min-cut":
        solver = ("edmonds_karp_max_flow" if request["backend"] == "boost-dinic-edmonds-karp"
                  else "push_relabel_max_flow")
        assert row["diagnostics"]["solver"] == "boost::" + solver
        # B carries at most one unit, A -> C carries at most two.
        assert exact(result["max_flow_value_exact"]) == exact(result["cut_capacity_exact"]) == 3
        assert ports["value"]["value"] == 3
        balance = dict.fromkeys(IDS[:4], 0)
        outgoing = 0
        original = {edge["id"]: edge for edge in edges}
        for edge in result["flows"]:
            src = original.pop(edge["edge"])
            u, v, amount = edge["source"], edge["target"], exact(edge["flow_exact"])
            assert (u, v) == (src["source"], src["target"]) and 0 <= amount <= src["weight"]
            balance[u] -= amount
            balance[v] += amount
            if u == B:
                outgoing += amount
        assert not original and outgoing == 1 and balance == {A: -3, B: 0, C: 0, D: 3}
    elif problem == "planarity":
        assert ports["planar"]["value"] is False
        assert {frozenset((e["source"], e["target"])) for e in ports["counterexample"]["value"]} == {
            frozenset(pair) for pair in combinations(IDS, 2)}
    elif problem == "subgraph-isomorphism":
        match, = ports["matches"]["value"]
        assert {p["query_vertex"]: p["data_vertex"] for p in match} == {"x": A, "y": B, "z": C}
    elif problem == "bounded-paths-cycles":
        assert {tuple(r) for r in ports["sequences"]["value"]} == {(0, "1"), (0, 2, "3")}
        assert {tuple(r) for r in result["vertex_sequences"]} == {(A, B, A), (A, B, C, A)}
    elif problem == "bipartite-matching":
        assert result["feasible"] and result["optimal"] and result["matching_size"] == 2
        assert {e["id"] for e in ports["edges"]["value"]} == {2, "3"}
    elif problem == "graph-reordering":
        order = [v["vertex"] for v in ports["ordering"]["value"]]
        mapping = {v["vertex"]: v["position"] for v in ports["mapping"]["value"]}
        assert set(order) == set(IDS) and len(order) == len(IDS)
        assert mapping == {v: i for i, v in enumerate(order)}
        expected = max(abs(mapping[e["source"]] - mapping[e["target"]]) for e in edges)
        assert ports["bandwidth"]["value"] == expected and not result["optimal"]
    elif problem == "force-directed-layout":
        positions = {v["vertex"]: v["coordinates"] for v in ports["positions"]["value"]}
        assert set(positions) == set(IDS[:4])
        assert all(len(p) == 2 and all(map(math.isfinite, p)) for p in positions.values())
        # The only pair without an edge in this unweighted fixture is B,D.
        energy = 0
        for u, v in combinations(IDS[:4], 2):
            hop = 2 if (u, v) == (B, D) else 1
            energy += 0.5 * (math.dist(positions[u], positions[v]) - hop)**2 / hop**2
        assert math.isclose(result["final_energy"], energy, abs_tol=1e-10)
        assert not result["converged"] and result["max_force_norm"] is None
    else:
        raise AssertionError(problem)
