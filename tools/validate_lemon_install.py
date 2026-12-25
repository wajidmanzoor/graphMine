#!/usr/bin/env python3
"""Verify LEMON or Boost.Graph through installed C and C++17 consumers."""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import subprocess


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate(prefix, output, dependency="lemon", focused=False, boost_profiles=False, ranked=False):
    if ranked and (dependency != "boost_graph" or focused or boost_profiles):
        raise ValueError("--ranked-closeness requires the Boost.Graph dependency and a separate run")
    if boost_profiles and (dependency != "boost_graph" or focused):
        raise ValueError("--boost-profiles requires --dependency boost_graph and excludes --focused-methods")
    backend = "lemon" if dependency == "lemon" else "boost-bellman-ford-negative"
    pin = "bdabbf66b2ad131199059736178664f44c69adaf" if dependency == "lemon" else "e62d023c0bef25b748f4b3d8a5af0e4769bfa627"
    prefix, output = prefix.resolve(), output.resolve()
    source = output / "consumer"
    source.mkdir(parents=True, exist_ok=True)
    (source / "CMakeLists.txt").write_text('''cmake_minimum_required(VERSION 3.24)
project(GraphInstalledConsumer LANGUAGES C CXX)
find_package(GraphMineRuntime CONFIG REQUIRED)
add_executable(consumer_c main.c)
add_executable(consumer_cpp main.cpp)
target_compile_features(consumer_cpp PRIVATE cxx_std_17)
target_link_libraries(consumer_c PRIVATE GraphMine::runtime)
target_link_libraries(consumer_cpp PRIVATE GraphMine::runtime)
''')
    (source / "main.cpp").write_text('''#include <graphmine/runtime.hpp>
#include <iostream>
#include <string>
int main() {
  if (graphmine::runtime::abi_version() != 2) return 2;
  std::string request;
  while (std::getline(std::cin, request))
    std::cout << graphmine::runtime::request(request) << '\\n';
}
''')
    (source / "main.c").write_text('''#define _POSIX_C_SOURCE 200809L
#include <graphmine/runtime_c.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
  if (graphmine_runtime_abi_version() != 2) return 2;
  char *request = NULL;
  size_t capacity = 0;
  ssize_t length;
  while ((length = getline(&request, &capacity, stdin)) >= 0) {
    char *response = NULL;
    size_t response_length = 0;
    if (graphmine_runtime_request(request, (size_t)length, &response, &response_length)) return 3;
    fwrite(response, 1, response_length, stdout);
    fputc('\\n', stdout);
    graphmine_runtime_free(response);
  }
  free(request);
  return 0;
}
''')
    build = source / "build"
    for name, command in [
        ("configure", ["cmake", "-S", source, "-B", build, f"-DCMAKE_PREFIX_PATH={prefix}"]),
        ("build", ["cmake", "--build", build, "--parallel", "2"]),
    ]:
        result = subprocess.run(command, capture_output=True, text=True)
        (output / (name + ".log")).write_text(result.stdout + result.stderr)
        result.check_returncode()
    ids = [0, "0", 2**62 + 1, "isolate"]
    requests, expected = [], []
    for signed, cutoff in [(False, None), (True, None), (True, 2)]:
        edges = [(0, "0", 10), ("0", ids[2], -9 if signed else 3), (0, ids[2], 20)]
        graph = {"graph": {"id": "installed-graph", "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": u, "target": v, "weight": w}
                           for i, (u, v, w) in enumerate(edges)]}
        requests.append({"command": "run", "problem": "single-source-shortest-paths", "graph": graph,
                         "backend": backend, "device": "cpu", "budget": {"timeout_seconds": 5},
                         "parameters": {"source": 0, "weight_policy": "allow_negative" if signed else "nonnegative",
                                        "cutoff": cutoff}})
        expected.append({0: 0, "0": None if cutoff is not None else 10,
                         ids[2]: 1 if signed else 13, "isolate": None})
    if dependency == "lemon":
        for flow_backend in ["lemon-dinic-edmonds-karp", "lemon-push-relabel"]:
            for limited in [False, True]:
                requests.append({"command": "run", "problem": "max-flow-min-cut",
                    "graph": json.loads(json.dumps(requests[0]["graph"])),
                    "backend": flow_backend, "device": "cpu", "budget": {"timeout_seconds": 5},
                    "parameters": {"source": 0, "sink": ids[2],
                        "vertex_capacities": [{"vertex": 0, "capacity": 7}, {"vertex": ids[2], "capacity": 5}] if limited else None}})
                expected.append(5 if limited else 23)
    if dependency == "boost_graph":
        for direction, scores in [("incoming", {0: 0, "0": 1/30, ids[2]: 1/12, "isolate": 0}),
                                  ("outgoing", {0: 4/69, "0": 1/9, ids[2]: 0, "isolate": 0})]:
            positive = json.loads(json.dumps(requests[0]["graph"]))
            requests.append({"command": "run", "problem": "closeness-centrality", "graph": positive,
                             "backend": "boost", "device": "cpu", "budget": {"timeout_seconds": 5},
                             "parameters": {"direction_mode": direction, "weight_mode": "edge_weight"}})
            expected.append(scores)
    if focused:
        graph = requests[0]["graph"]
        if dependency == "lemon":
            # The direct 0->t arc creates a positive two-cycle. The unique
            # minimum uses the typed string "0" and has mean -2/3.
            graph["edges"].append({"id": 3, "source": ids[2], "target": ids[0], "weight": -15})
            requests = [{"command": "run", "problem": "negative-cycles-min-mean-cycle", "graph": graph,
                         "backend": "lemon-" + name + "-mmc", "device": "cpu", "parameters": {},
                         "budget": {"timeout_seconds": 5}} for name in ("karp", "howard")]
            expected = [Fraction(-2, 3)] * 2
        else:
            requests = [{"command": "run", "problem": "max-flow-min-cut", "graph": graph,
                         "backend": "boost-boykov-kolmogorov", "device": "cpu", "budget": {"timeout_seconds": 5},
                         "parameters": {"source": ids[0], "sink": ids[2], "vertex_capacities": caps}}
                        for caps in (None, [{"vertex": ids[1], "capacity": 1}])]
            expected = [23, 21]
    if ranked:
        graph = requests[0]["graph"]
        # Each direct arc counts once in hop mode. In weighted mode the path
        # through the string "0" improves the direct arc of length 20 to 13.
        cases = [
            ("incoming", "unweighted", {ids[2]: 2/3, "0": 1/3}),
            ("outgoing", "unweighted", {0: 2/3, "0": 1/3}),
            ("incoming", "edge_weight", {ids[2]: 1/12, "0": 1/30}),
            ("outgoing", "edge_weight", {"0": 1/9, 0: 4/69}),
        ]
        requests = [{"command": "run", "problem": "closeness-centrality", "graph": graph,
                     "backend": "boost-ranked-closeness", "device": "cpu", "budget": {"timeout_seconds": 5},
                     "parameters": {"top_k": 2, "direction_mode": direction, "weight_mode": weight}}
                    for direction, weight, _ in cases]
        expected = [scores for _, _, scores in cases]
        request_file = output / "requests.json"
        request_file.write_text(json.dumps(requests, indent=2) + "\n")
    if boost_profiles:
        fixture = Path(__file__).with_name("boost_consumer_cases.py")
        fixture_sha = sha(fixture)
        checks = runpy.run_path(str(fixture))
        requests = checks["requests"]()
        assert len(requests) == len({(r["problem"], r["backend"]) for r in requests}) == 15
        request_file = output / "requests.json"
        request_file.write_text(json.dumps(requests, indent=2) + "\n")
    environment = {k: v for k, v in os.environ.items()
                   if k not in {"GRAPHMINE_WORKER_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"}}
    environment["CUDA_VISIBLE_DEVICES"] = ""
    library = next(p.resolve() for p in (prefix / "lib").glob("libgraphmine_runtime.so.*") if p.is_file())
    license_file = prefix / f"share/graphmine/licenses/{dependency}/LICENSE"
    before = {str(p): sha(p) for p in [library, license_file]}
    runs = []
    for language in ["c", "cpp"]:
        executable = build / f"consumer_{language}"
        linkage = subprocess.check_output(["ldd", executable], text=True, env=environment)
        assert str(prefix / "lib") in linkage and "not found" not in linkage
        assert "libpython" not in linkage and "libcuda.so" not in linkage
        if not (focused or boost_profiles or ranked):
            assert "libcuda" not in linkage  # Standalone CPU build, including no CUDA runtime.
        # The focused check also supports the combined build. CUDA devices
        # are hidden and the CPU solvers must execute in this process.
        trace = output / f"{language}-execve.log"
        result = subprocess.run(["strace", "-f", "-e", "trace=execve", "-o", trace, executable],
                                input="\n".join(map(json.dumps, requests)) + "\n",
                                capture_output=True, text=True, env=environment, timeout=30)
        result.check_returncode()
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(requests)
        for i, (request, row) in enumerate(zip(requests, rows)):
            assert "error" not in row, row
            assert row["backend"]["id"] == request["backend"]
            assert row["backend"]["source_commit"] == pin
            assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
            assert not row["backend"]["python_runtime_required"]
            assert row["complete"]
            if boost_profiles:
                checks["check"](request, row)
                continue
            oracle = expected[i]
            if request["problem"] == "negative-cycles-min-mean-cycle":
                assert row["quality"] == "exact" and row["ports"]["detected"]["value"]
                assert row["diagnostics"]["solver"] == ("lemon::KarpMmc" if "karp" in request["backend"] else "lemon::HowardMmc")
                exact = row["result"]["minimum_mean_exact"]
                assert Fraction(int(exact["numerator"]), int(exact["denominator"])) == oracle
                assert math.isclose(row["ports"]["minimum_mean"]["value"], float(oracle))
                cycle = [r["vertex"] for r in row["ports"]["cycle"]["value"]]
                assert len(cycle) == 4 and cycle[0] == cycle[-1]
                assert set(zip(cycle, cycle[1:])) == {(0, "0"), ("0", ids[2]), (ids[2], 0)}
                continue
            if request["problem"] == "max-flow-min-cut":
                if focused:
                    assert row["diagnostics"]["solver"] == "boost::boykov_kolmogorov_max_flow"
                assert row["quality"] == "exact" and row["result"]["optimal"]
                assert row["result"]["max_flow_value"] == row["result"]["min_cut_value"] == oracle
                assert row["result"]["max_flow_value_exact"] == {"numerator": str(oracle), "denominator": "1"}
                assert row["ports"]["value"]["value"] == oracle
                continue
            if request["problem"] == "closeness-centrality":
                port = row["ports"]["scores"]
                assert port["complete"] and port["score_field"] == "score"
                if ranked:
                    hops = request["parameters"]["weight_mode"] == "unweighted"
                    solver = "boost::breadth_first_search" if hops else "boost::dijkstra_shortest_paths"
                    assert row["diagnostics"]["solver"] == solver + " + boost::closeness_centrality"
                    assert [r["vertex"] for r in port["value"]] == list(oracle)
                    assert [r["rank"] for r in row["result"]["ranked_vertices"]] == [1, 2]
                actual = {r["vertex"]: r["score"] for r in port["value"]}
                assert actual.keys() == oracle.keys()
                assert all(math.isclose(actual[v], oracle[v], abs_tol=1e-14) for v in oracle), (actual, oracle)
                continue
            assert row["quality"] == "exact"
            port = row["ports"]["distances"]
            assert port["complete"] and port["exact_score_field"] == "distance_exact"
            actual = {r["vertex"]: None if r["distance"] is None else
                      Fraction(int(r["distance_exact"]["numerator"]), int(r["distance_exact"]["denominator"]))
                      for r in port["value"]}
            assert actual == oracle, (actual, oracle)
            by_id = {r["vertex"]: r for r in port["value"]}
            assert by_id[ids[2]]["predecessor"] == "0"
        trace_text = trace.read_text()
        assert trace_text.count("execve(") == 1 and "python" not in trace_text
        result_file = output / f"{language}-results.json"
        result_file.write_text(json.dumps(rows, indent=2) + "\n")
        runs.append({"language": language, "requests": len(rows), "executable_sha256": sha(executable),
                     "execve_log": str(trace), "execve_sha256": sha(trace), "results_sha256": sha(result_file)})
    assert before == {p: sha(p) for p in before}
    report = {"scope": f"Installed C and C++17 targets: {dependency} nonnegative, signed and cutoff shortest paths" +
                       (" plus incoming/outgoing weighted closeness" if dependency == "boost_graph" else " plus both original LEMON flow algorithms with terminal capacities"),
              "passed_calls": sum(r["requests"] for r in runs), "binaries_and_license": before,
              "solver_in_process_no_child_execve": True, "binaries_unchanged": True,
              "consumer_source_sha256": {p.name: sha(p) for p in source.iterdir() if p.is_file()},
              "validator_sha256": sha(__file__), "runs": runs}
    if focused:
        report["scope"] = "Installed C and C++17 with CUDA hidden. " + (
            "LEMON Karp and Howard minima with exact rational certificates."
            if dependency == "lemon" else "Boost Boykov-Kolmogorov maximum flow with optional vertex capacity.")
    if ranked:
        report.update(scope="Installed C and C++17 with CUDA hidden. Ranked Boost BFS and Dijkstra closeness.",
                      requests_sha256=sha(request_file))
    if boost_profiles:
        assert sha(fixture) == fixture_sha
        report.update(scope="Installed C and C++17 with CUDA hidden. Fifteen original Boost.Graph profiles.",
                      fixture_sha256=fixture_sha, requests_sha256=sha(request_file))
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed_calls": report["passed_calls"], "report": str(output / "summary.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dependency", choices=["lemon", "boost_graph"], default="lemon")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--focused-methods", action="store_true")
    modes.add_argument("--boost-profiles", action="store_true", help="Run the fifteen Boost.Graph cases")
    modes.add_argument("--ranked-closeness", action="store_true", help="Check ranked Boost.Graph closeness")
    args = parser.parse_args()
    validate(args.prefix, args.output, args.dependency, args.focused_methods, args.boost_profiles, args.ranked_closeness)
