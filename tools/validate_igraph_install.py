#!/usr/bin/env python3
"""Verify every igraph profile through installed C and C++ consumers."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from validate_networkit_install import sha

PIN = "b9b573902ccbe393a78252ab5e94c7876ed92597"


def validate(prefix, output, triads_only=False, effective_size_only=False):
    prefix, output = prefix.resolve(), output.resolve()
    source = output / "consumer"
    source.mkdir(parents=True, exist_ok=True)
    (source / "CMakeLists.txt").write_text('''cmake_minimum_required(VERSION 3.24)
project(IgraphInstalledConsumer LANGUAGES C CXX)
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
    ids = [0, "0", 2**62 + 1]
    graph = {"graph": {"id": "installed-igraph", "directed": False,
                        "allows_self_loops": False, "allows_parallel_edges": False},
             "vertices": [{"id": v} for v in ids],
             "edges": [{"id": i, "source": ids[i], "target": ids[(i+1) % 3]} for i in range(3)]}
    directed = deepcopy(graph)
    directed["graph"]["directed"] = True
    cases = [
        ("graph-isomorphism-canonical-labeling", "igraph", graph, {"mode": "isomorphism", "other_graph": graph}),
        ("dominator-tree", "igraph", directed, {"source": ids[0]}),
        ("structural-holes", "igraph", graph, {}),
        ("community-detection", "igraph-greedy-modularity-clauset", graph, {}),
        ("community-detection", "igraph-girvan-newman-edge", graph, {"method": "girvan_newman"}),
        ("community-detection", "igraph-walktrap", graph, {"method": "walktrap"}),
        ("motif-counting", "igraph", directed, {"induced": True, "motifs": [directed]}),
    ]
    partial = deepcopy(graph)
    partial["edges"] = partial["edges"][:1]
    effective = [("structural-holes", "igraph-effective-size", value, {"mode": "effective_size"})
                 for value in [graph, partial]]
    if effective_size_only:
        cases = effective
    elif not triads_only:
        cases.extend(effective)
    if triads_only:
        # Class 012 is one asymmetric pair and an isolated vertex.
        directed["edges"] = directed["edges"][:1]
        cases = [("motif-counting", "igraph", directed, {"induced": True,
                  "allow_disconnected_triads": True, "motifs": [directed]})]
    requests = [{"command": "run", "problem": problem, "graph": value, "backend": backend,
                 "device": "cpu", "parameters": parameters, "budget": {"timeout_seconds": 5}}
                for problem, backend, value, parameters in cases]
    environment = {k: v for k, v in os.environ.items()
                   if k not in {"GRAPHMINE_WORKER_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"}}
    environment["CUDA_VISIBLE_DEVICES"] = ""
    worker = prefix / "libexec/graphmine/graphmine-worker-igraph"
    library = next(p.resolve() for p in (prefix / "lib").glob("libgraphmine_runtime.so.*") if p.is_file())
    before = {str(p): sha(p) for p in [worker, library]}
    linkage = subprocess.check_output(["ldd", worker], text=True, env=environment)
    assert all(s not in linkage for s in ("not found", "libpython", "libcuda", "libigraph"))
    runs = []
    for language in ["c", "cpp"]:
        executable = build / ("consumer_" + language)
        linkage = subprocess.check_output(["ldd", executable], text=True, env=environment)
        assert str(prefix / "lib") in linkage and "not found" not in linkage and "libpython" not in linkage
        trace = output / (language + "-execve.log")
        result = subprocess.run(["strace", "-f", "-e", "trace=execve", "-o", trace, executable],
                                input="\n".join(map(json.dumps, requests)) + "\n",
                                capture_output=True, text=True, env=environment, timeout=60)
        (output / (language + "-stdout.log")).write_text(result.stdout)
        (output / (language + "-stderr.log")).write_text(result.stderr)
        result.check_returncode()
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(requests)
        for request, row in zip(requests, rows):
            assert "error" not in row, row
            assert row["backend"]["id"] == request["backend"] and row["backend"]["source_commit"] == PIN
            assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
            assert row["complete"] and all(p["complete"] for p in row["ports"].values())
            problem = request["problem"]
            if problem == "graph-isomorphism-canonical-labeling":
                assert row["result"]["isomorphic"] and len(row["result"]["mapping"]) == 3
                assert {r["source"] for r in row["result"]["mapping"]} == set(ids)
                assert {r["target"] for r in row["result"]["mapping"]} == set(ids)
            elif problem == "dominator-tree":
                assert {r["vertex"]: r["immediate_dominator"] for r in row["ports"]["dominators"]["value"]} == {ids[0]: ids[0], ids[1]: ids[0], ids[2]: ids[1]}
            elif request["backend"] == "igraph-effective-size":
                expected = dict.fromkeys(ids, 1)
                if len(request["graph"]["edges"]) == 1:
                    expected[ids[-1]] = None
                scores = row["ports"]["scores"]["value"]
                assert len(scores) == 3 and {r["vertex"]: r["score"] for r in scores} == expected
                for item in scores:
                    assert item["score_exact"] == (None if expected[item["vertex"]] is None else
                                                   {"numerator": "1", "denominator": "1"})
            elif problem == "structural-holes":
                assert {r["vertex"]: r["score"] for r in row["ports"]["scores"]["value"]} == dict.fromkeys(ids, 1.125)
            elif problem == "motif-counting":
                assert row["result"]["count_by_motif"] == {"installed-igraph": 1}
            else:
                split = request["backend"] == "igraph-girvan-newman-edge"
                assert row["result"]["community_count"] == (2 if split else 1)
                assert abs(row["result"]["quality_score"] - (-2/9 if split else 0)) < 1e-12
                assert not row["result"]["optimal"] and row["quality"] == "approximate"
        # Census calls run once on the data and once on the supplied query.
        assert trace.read_text().count("libexec/graphmine/graphmine-worker-igraph") == (2 if triads_only or effective_size_only else 11)
        assert "python" not in trace.read_text()
        result_file = output / (language + "-results.json")
        result_file.write_text(json.dumps(rows, indent=2) + "\n")
        runs.append({"language": language, "requests": len(rows), "executable_sha256": sha(executable),
                     "execve_sha256": sha(trace), "results_sha256": sha(result_file)})
    assert before == {p: sha(p) for p in before}
    for relative in ["COPYING", "AUTHORS", "PROVENANCE.json", "igraph-1.0.0.tar.gz",
                     "notices/src/isomorphism/bliss.cc", "notices/src/isomorphism/bliss/graph.hh"]:
        assert (prefix / "share/graphmine/licenses/igraph" / relative).is_file()
    report = {"scope": ("Disconnected directed triad census" if triads_only else
                        "Effective size" if effective_size_only else "Eight native igraph profiles")
                       + " through installed C and C++17 targets",
              "passed_calls": len(cases) * len(runs), "source_commit": PIN, "binaries": before,
              "installed_workers_observed_in_execve": True, "binaries_unchanged": True,
              "validator_sha256": sha(__file__), "runs": runs}
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed_calls": len(cases) * len(runs), "report": str(output / "summary.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--triads-only", action="store_true")
    selection.add_argument("--effective-size-only", action="store_true")
    args = parser.parse_args()
    validate(args.prefix, args.output, args.triads_only, args.effective_size_only)
