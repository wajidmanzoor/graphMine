#!/usr/bin/env python3
"""Verify LEMON through separately linked installed C and C++17 consumers."""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate(prefix, output):
    prefix, output = prefix.resolve(), output.resolve()
    source = output / "consumer"
    source.mkdir(parents=True, exist_ok=True)
    (source / "CMakeLists.txt").write_text('''cmake_minimum_required(VERSION 3.24)
project(LemonInstalledConsumer LANGUAGES C CXX)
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
        graph = {"graph": {"id": "installed-lemon", "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": u, "target": v, "weight": w}
                           for i, (u, v, w) in enumerate(edges)]}
        requests.append({"command": "run", "problem": "single-source-shortest-paths", "graph": graph,
                         "backend": "lemon", "device": "cpu", "budget": {"timeout_seconds": 5},
                         "parameters": {"source": 0, "weight_policy": "allow_negative" if signed else "nonnegative",
                                        "cutoff": cutoff}})
        expected.append({0: 0, "0": None if cutoff is not None else 10,
                         ids[2]: 1 if signed else 13, "isolate": None})
    environment = {k: v for k, v in os.environ.items()
                   if k not in {"GRAPHMINE_WORKER_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"}}
    environment["CUDA_VISIBLE_DEVICES"] = ""
    library = next(p.resolve() for p in (prefix / "lib").glob("libgraphmine_runtime.so.*") if p.is_file())
    license_file = prefix / "share/graphmine/licenses/lemon/LICENSE"
    before = {str(p): sha(p) for p in [library, license_file]}
    runs = []
    for language in ["c", "cpp"]:
        executable = build / f"consumer_{language}"
        linkage = subprocess.check_output(["ldd", executable], text=True, env=environment)
        assert str(prefix / "lib") in linkage and "not found" not in linkage
        assert "libpython" not in linkage and "libcuda" not in linkage
        trace = output / f"{language}-execve.log"
        result = subprocess.run(["strace", "-f", "-e", "trace=execve", "-o", trace, executable],
                                input="\n".join(map(json.dumps, requests)) + "\n",
                                capture_output=True, text=True, env=environment, timeout=30)
        result.check_returncode()
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(requests)
        for row, oracle in zip(rows, expected):
            assert "error" not in row, row
            assert row["backend"]["id"] == "lemon"
            assert row["backend"]["source_commit"] == "bdabbf66b2ad131199059736178664f44c69adaf"
            assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
            assert not row["backend"]["python_runtime_required"]
            assert row["complete"] and row["quality"] == "exact"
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
    report = {"scope": "Installed C and C++17 targets: nonnegative, signed and cutoff LEMON shortest paths",
              "passed_calls": sum(r["requests"] for r in runs), "binaries_and_license": before,
              "solver_in_process_no_child_execve": True, "binaries_unchanged": True,
              "consumer_source_sha256": {p.name: sha(p) for p in source.iterdir() if p.is_file()},
              "validator_sha256": sha(__file__), "runs": runs}
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed_calls": report["passed_calls"], "report": str(output / "summary.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validate(args.prefix, args.output)
