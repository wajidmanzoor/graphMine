#!/usr/bin/env python3
"""Bind bounded offline Python admission to independent fixtures and exact sources."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "python/graphmine")]


def validate():
    from graphmine import run
    from graphmine.catalog import packaged_catalog
    from graphmine.dispatch import implementation_hash
    from graphmine.graph import Graph
    from graphmine.reference_adapter import arguments
    from graphmine_agent.backend_learning.offline_runtime import source_hash

    before = source_hash(ROOT)
    profiles = {"triangle-counting": {"mode": "count"}, "connected-components": {}, "degree-centrality": {}}
    cards = {c["id"]: c for c in packaged_catalog()["problems"]}
    passed = {problem: 0 for problem in profiles}
    for seed, n in enumerate([0, 2, 6, 8, 16, 32, 64, 128, 256]):
        ids = [0, "0", *range(2, n)] if n else []
        rng = random.Random(1729 + seed)
        edges = [(i, j) for i in range(n) for j in range(i + 1, n) if rng.random() < min(.35, 6 / max(n, 1))]
        graph = Graph.from_edges([(ids[i], ids[j]) for i, j in edges], vertices=ids)
        neighbors = [set() for _ in ids]
        for i, j in edges:
            neighbors[i].add(j)
            neighbors[j].add(i)
        triangles = sum(len(neighbors[i] & neighbors[j]) for i, j in edges) // 3
        unseen, components = set(range(n)), set()
        while unseen:
            pending, component = [next(iter(unseen))], set()
            while pending:
                vertex = pending.pop()
                if vertex in component:
                    continue
                component.add(vertex)
                pending.extend(neighbors[vertex] - component)
            unseen -= component
            components.add(frozenset(ids[i] for i in component))
        for problem, parameters in profiles.items():
            for backend in ("cpp", "networkx"):
                result = run(problem, graph, parameters=parameters, backend=backend, device="cpu")
                assert result["backend"]["id"] == backend
                if problem == "triangle-counting":
                    assert result["result"]["count"] == triangles
                elif problem == "connected-components":
                    assert {frozenset(g["vertices"]) for g in result["ports"]["groups"]["value"]} == components
                else:
                    observed = {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]}
                    assert set(observed) == set(ids)
                    assert all(math.isclose(observed[ids[i]], len(neighbors[i]) / (n - 1), abs_tol=1e-12) for i in range(n))
            passed[problem] += 1
    if source_hash(ROOT) != before:
        raise ValueError("Python sources changed while validating offline fixtures")
    return {"schema_version": 1, "scope": "Explicit offline CPU Python comparisons only; application admission is unchanged",
            "source_sha256": before, "implementation_sha256": implementation_hash(),
            "profiles": [{"problem": problem, "backend": "networkx", "device": "cpu",
                "source_commit": next(b["source_commit"] for b in cards[problem]["backends"] if b["id"] == "networkx"),
                "parameters": arguments(cards[problem], parameters), "limits": {"n": 256, "m": 4096},
                "direction": "undirected", "passed_cases": passed[problem],
                "oracle": "Independent simple adjacency, component reachability and triangle intersection arithmetic; cpp and NetworkX checked separately"}
                for problem, parameters in profiles.items()]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = validate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"profiles": len(report["profiles"]), "passed_cases": sum(p["passed_cases"] for p in report["profiles"])}))
