#!/usr/bin/env python3
"""Link installed C and C++ consumers and verify NetworKit, LAGraph or approved private-fork profiles."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate(prefix, output, dependency="networkit"):
    prefix, output = prefix.resolve(), output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = output / "consumer"
    source.mkdir(exist_ok=True)
    (source / "CMakeLists.txt").write_text('''cmake_minimum_required(VERSION 3.24)
project(NetworkitInstalledConsumer LANGUAGES C CXX)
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
    graph = {"graph": {"id": "installed-networkit", "directed": False,
                        "allows_self_loops": False, "allows_parallel_edges": False},
             "vertices": [{"id": v} for v in ids],
             "edges": [{"id": i, "source": ids[i], "target": ids[(i+1) % 3]} for i in range(3)]}
    cases = [("closeness-centrality", {}), ("harmonic-centrality", {}),
             ("local-clustering-coefficient", {}), ("eccentricity-diameter-radius", {}),
             ("eigenvector-centrality", {"max_iterations": None}),
             ("katz-centrality", {"max_iterations": None, "baseline_mode": "neighbor_offset"}),
             ("community-detection", {"method": "label_propagation", "seed": 42})]
    if dependency == "networkit":
        cases += [("k-core", {}), ("betweenness-centrality", {}),
                  ("edge-betweenness-centrality", {}), ("group-centrality", {"vertices": [ids[0]]}),
                  ("community-detection", {"method": "objective_optimization", "seed": 42}),
                  ("degree-assortativity-distribution", {"mode": "assortativity"}),
                  ("community-quality-metrics", {"partition": [ids]})]
    if dependency == "lagraph":
        cases = [("local-clustering-coefficient", {}),
                 ("community-detection", {"method": "label_propagation"})]
    if dependency == "metis":
        cases = [("balanced-partitioning", {"num_parts": 2, "solution_quality": "approximate", "imbalance_tolerance": .34})]
    pin = ("7543de1f310371c540c23ff5da82705aa4e94ea0" if dependency == "lagraph"
           else "81664f058c5fab70683cd76e61202e76db0acf91")
    if dependency == "cugraph-gthinker":
        cases = [("k-plex", {"k": 2, "minimum_size": 3}),
                 ("quasi-cliques", {"gamma": .75, "minimum_size": 2})]
        pin = "5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e"
    if dependency == "metis":
        pin = "f86e4e1cd6f891a22676845f6f38a278b028919c"
    if dependency == "faiss":
        cases = [("knn-graph", {"k": 1, "search_mode": "approximate"})]
        pin = "07979b10e64d39a611196483f103b2d7b349b5f7"
        graph = {"dataset_id": "installed-faiss", "dimension": 1,
                 "vectors": [{"id": identifier, "values": [i]} for i, identifier in enumerate(ids)]}
    if dependency == "nauty":
        cases = [("graph-isomorphism-canonical-labeling", {"mode": "isomorphism", "other_graph": graph})]
        pin = "9fc4edae04f88a0f5883985be3b39cf7f898fd6cc96e96b9ee25452743cc1b5b"
    if dependency == "gbolt":
        cases = [("frequent-subgraphs", {"minimum_support_fraction": 1, "maximum_edges": 1, "connected_only": True, "include_supporting_graph_ids": True})]
        pin = "83774d171c99fc22756d790c39d0158ec613e786"
        graph = {"dataset_id": "installed-gbolt", "graphs": [graph]}
    if dependency == "cuvs":
        cases = [("knn-graph", {"k": 1, "search_mode": "approximate"})]
        pin = "24ee1bf1cb17cad0ac611e39643af39ee1870124"
        graph = {"dataset_id": "installed-cuvs", "dimension": 1,
                 "vectors": [{"id": id, "values": [i]} for i, id in enumerate(ids)]}
    if dependency == "kamis":
        cases = [("maximum-independent-set", {"mode": "heuristic", "time_limit_seconds": .005})]
        pin = "2e4b3861b8063f05e8520434b97ce59e21ca49e7"
    if dependency in {"mt-kahypar", "kahypar"}:
        pin = "d207276070d176097273f7d4ee94043067eb97f0" if dependency == "kahypar" else "efbd81d1d93f2177096d181946fcb2fc0ca3a997"
        graph = {"graph": {"id": "installed-hyper"}, "vertices": [{"id":v} for v in ids],
                 "hyperedges":[{"id":0,"vertices":ids}]}
        cases = [("hypergraph-partitioning", {"num_parts":2,"solution_quality":"approximate","imbalance_tolerance":.34})]
    if dependency == "infomap":
        pin = "6f0dc9547eddc810169c7b13423babbabc5ab31a"
        cases = [("community-detection", {"method":"infomap","seed":1})]
    requests = [{"command": "run", "problem": problem, "graph": graph,
                 "backend": dependency if dependency in {"faiss", "mt-kahypar", "kahypar", "kamis", "cuvs", "infomap", "gbolt", "nauty"} else "metis" if dependency == "metis" else ("cuplex" if problem == "k-plex" else "fastqc") if dependency == "cugraph-gthinker" else "lagraph" if dependency == "lagraph" else ("networkit-louvain-leiden-networkit" if parameters.get("method")=="objective_optimization" else "networkit-label-propagation-lpa") if problem == "community-detection" else "networkit-brandes-betweenness" if problem == "betweenness-centrality" else "networkit",
                 "device": "gpu" if dependency in {"cugraph-gthinker", "cuvs"} else "cpu", "parameters": parameters, "budget": {"timeout_seconds": 5}}
                for problem, parameters in cases]
    environment = {k: v for k, v in os.environ.items()
                   if k not in {"GRAPHMINE_WORKER_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"}}
    if dependency not in {"cugraph-gthinker", "cuvs"}:
        environment["CUDA_VISIBLE_DEVICES"] = ""
    worker = prefix / ("libexec/graphmine/graphmine-worker-" + dependency)
    libraries = list((prefix / "lib").glob("libgraphmine_runtime.so.*"))
    library = next(p.resolve() for p in libraries if p.is_file())
    before = {str(p): sha(p) for p in [worker, library]}
    worker_linkage = subprocess.check_output(["ldd", worker], text=True, env=environment)
    assert "not found" not in worker_linkage and "libpython" not in worker_linkage
    if dependency not in {"cugraph-gthinker", "cuvs"}:
        # A combined runtime may also expose GPU backends. CPU isolation is a
        # property of the selected worker, which executes with CUDA hidden.
        assert "libcuda" not in worker_linkage
    runs = []
    for language in ["c", "cpp"]:
        executable = build / f"consumer_{language}"
        linkage = subprocess.check_output(["ldd", executable], text=True, env=environment)
        assert str(prefix / "lib") in linkage and "not found" not in linkage
        assert "libpython" not in linkage
        trace = output / f"{language}-execve.log"
        result = subprocess.run(["strace", "-f", "-e", "trace=execve", "-o", trace, executable],
                                input="\n".join(map(json.dumps, requests)) + "\n",
                                capture_output=True, text=True, env=environment, timeout=60)
        result.check_returncode()
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(requests)
        for request, row in zip(requests, rows):
            assert "error" not in row, row
            assert row["backend"]["id"] == request["backend"]
            assert row["backend"]["source_commit"] == pin
            assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == request["device"]
            assert row["complete"] and all(p["complete"] for p in row["ports"].values())
            problem = request["problem"]
            if problem == "graph-isomorphism-canonical-labeling":
                assert row["result"]["isomorphic"] and len(row["result"]["mapping"]) == 3
                assert {r["source"] for r in row["result"]["mapping"]} == set(ids)
                assert {r["target"] for r in row["result"]["mapping"]} == set(ids)
            elif problem == "frequent-subgraphs":
                assert row["result"]["frequent_pattern_count"] == 1
                assert row["result"]["patterns"][0]["supporting_graph_ids"] == ["installed-networkit"]
            elif problem == "knn-graph":
                neighbors_result = row["ports"]["neighbors"]["value"]
                assert len(neighbors_result) == 3 and [r["vertex"] for r in neighbors_result] == ids
                assert all(len(r["neighbors"]) == 1 and r["neighbors"][0] != r["vertex"] for r in neighbors_result)
                assert all(r["distances"] == [1.0] for r in neighbors_result)
                assert row["backend"]["quality"] == "approximate"
            elif problem == "maximum-independent-set":
                vertices = row["ports"]["vertices"]["value"]
                assert len(vertices) == 1 and set(vertices) <= set(ids)
                assert not row["result"]["maximum_certified"] and row["backend"]["quality"] == "approximate"
            elif problem == "hypergraph-partitioning":
                assignment = row["ports"]["partition"]["value"]
                assert {r["vertex"] for r in assignment} == set(ids) and len({r["part"] for r in assignment}) == 2
                assert row["result"]["objective_value"] == 1 and row["result"]["feasible"]
                assert not row["result"]["optimal"]
            elif problem == "balanced-partitioning":
                groups = row["ports"]["groups"]["value"]
                assert len(groups) == 2 and set(v for g in groups for v in g["vertices"]) == set(ids)
                assert row["result"]["edge_cut"] == 2 and row["result"]["balanced"]
                assert row["backend"]["quality"] == "approximate" and not row["result"]["optimal"]
            elif problem == "k-plex":
                assert row["ports"]["count"]["value"] == 1
            elif problem == "quasi-cliques":
                groups = row["ports"]["groups"]["value"]
                assert len(groups) == 1 and set(groups[0]["vertices"]) == set(ids)
            elif problem == "community-detection":
                groups = row["ports"]["groups"]["value"]
                assert len(groups) == 1 and set(groups[0]["vertices"]) == set(ids)
                assert row["result"]["quality_score"] == 0
                if dependency == "infomap":
                    assert abs(row["result"]["codelength_bits"]-math.log2(3)) < 1e-8 and not row["result"]["optimal"]
            elif problem == "k-core":
                assert {r["vertex"]:r["core_number"] for r in row["ports"]["scores"]["value"]} == dict.fromkeys(ids,2)
            elif problem == "betweenness-centrality":
                assert {r["vertex"]:r["score"] for r in row["ports"]["scores"]["value"]} == dict.fromkeys(ids,0.)
            elif problem == "edge-betweenness-centrality":
                assert len(row["ports"]["scores"]["value"]) == 3
                assert all(abs(r["score"]-1/3)<1e-12 for r in row["ports"]["scores"]["value"])
            elif problem == "group-centrality":
                assert row["ports"]["value"]["value"] == 1 and row["ports"]["vertices"]["value"] == [ids[0]]
            elif problem == "degree-assortativity-distribution":
                assert row["ports"]["value"]["value"] is None
            elif problem == "community-quality-metrics":
                assert {r["metric"]:r["value"] for r in row["ports"]["metrics"]["value"]} == {"modularity":0.,"unweighted_coverage":1.,"unweighted_performance":1.}
            elif problem == "eccentricity-diameter-radius":
                assert row["result"]["diameter"] == row["result"]["radius"] == 1
                assert {r["vertex"]: r["eccentricity"] for r in row["ports"]["eccentricities"]["value"]} == dict.fromkeys(ids, 1)
            else:
                expected = (1 / math.sqrt(3) if problem in {"eigenvector-centrality", "katz-centrality"}
                            else 2 if problem == "harmonic-centrality" else 1)
                values = {r["vertex"]: r["score"] for r in row["ports"]["scores"]["value"]}
                assert set(values) == set(ids) and all(abs(v - expected) < 1e-10 for v in values.values())
        trace_text = trace.read_text()
        assert trace_text.count("libexec/graphmine/graphmine-worker-" + dependency) == len(requests) * (2 if dependency == "nauty" else 1)
        assert "python" not in trace_text
        result_file = output / f"{language}-results.json"
        result_file.write_text(json.dumps(rows, indent=2) + "\n")
        runs.append({"language": language, "requests": len(rows), "executable_sha256": sha(executable),
                     "execve_log": str(trace), "execve_sha256": sha(trace), "results_sha256": sha(result_file)})
    assert before == {p: sha(p) for p in before}
    notices = (["networkit/" + p for p in ["License.txt", "tlx/LICENSE", "ttmath/COPYRIGHT", "dhb/LICENSE"]]
               if dependency == "networkit" else ["lagraph/LICENSE", "lagraph/deps/json_h/LICENSE", "graphblas/LICENSE", "graphblas/cpu_features/LICENSE"])
    if dependency == "cugraph-gthinker":
        notices = ["cugraph-gthinker/LICENSE"]
    if dependency == "metis":
        notices = ["metis/LICENSE", "gklib/LICENSE.txt"]
    if dependency == "faiss":
        notices = ["faiss/LICENSE"]
    if dependency == "nauty":
        notices = ["nauty/COPYRIGHT", "nauty/LICENSE-2.0.txt"]
    if dependency == "gbolt":
        notices = ["gbolt/LICENSE", "gbolt/extern/cxxopts/LICENSE"]
    if dependency == "cuvs":
        notices = ["cuvs/LICENSE", "dlpack/LICENSE"]
    if dependency == "kamis":
        notices = ["kamis/LICENSE", "kamis/extern/argtable3-3.0.3/LICENSE",
                   "kamis/lib/mis/kernel/ParFastKer/fast_reductions/src/MaximumMatching.cpp"]
    if dependency == "mt-kahypar":
        notices = ["mt-kahypar/upstream/LICENSE", "mt-kahypar/dependencies/tbb/LICENSE.txt",
                   "mt-kahypar/dependencies/cli11/LICENSE", "mt-kahypar/dependencies/shared/LICENSE", "mt-kahypar/dependencies/whfc/LICENSE"]
    if dependency == "kahypar":
        notices = ["kahypar/upstream/LICENSE.txt", "kahypar/upstream/external_tools/WHFC/LICENSE",
                   "kahypar/upstream/external_tools/googletest/LICENSE", "kahypar/upstream/external_tools/kahypar-shared-resources/LICENSE",
                   "kahypar/PROGRAM_OPTIONS_LICENSE.txt"]
    if dependency == "infomap":
        notices = ["infomap/LICENSE_GPLv3.txt", "infomap/vendor/fmt/LICENSE", "infomap/vendor/nlohmann_json/LICENSE.MIT"]
    for relative in notices:
        assert (prefix / "share/graphmine/licenses" / relative).is_file()
    report = {"scope": "Installed C and C++17 targets, native " + dependency + " profiles",
              "passed_calls": sum(r["requests"] for r in runs), "binaries": before,
              "installed_workers_observed_in_execve": True, "binaries_unchanged": True,
              "validator_sha256": sha(__file__), "runs": runs}
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed_calls": report["passed_calls"], "report": str(output / "summary.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dependency", choices=["networkit", "lagraph", "cugraph-gthinker", "metis", "faiss", "nauty", "gbolt", "infomap", "cuvs", "kamis", "mt-kahypar", "kahypar"], default="networkit")
    args = parser.parse_args()
    validate(args.prefix, args.output, args.dependency)
