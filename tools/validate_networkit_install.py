#!/usr/bin/env python3
"""Link installed C and C++ consumers and verify native dependency profiles."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess


GPU_RESEARCH = {"topogpu", "matchmaker2", "gunrock-hits", "gunrock-gtf", "graphminer-fsm", "pangolin-fsm", "hornet-ktruss", "hyperblocker", "dygrass", "sgmgpu", "egsm", "vlsi-steiner", "wbpr", "galois-mis", "galois-mst", "component-mvc", "parallel-mvc", "mg-mis", "c-saw", "nextdoor", "skywalker", "curipples", "gim", "mbe-gpu-bitset", "axoncuda", "ghypart", "fastpartitioner", "bootcmatchg", "graphvite", "gpusteiner", "fast-bcc-on-gpus", "nvgraph", "gpugraphlayout", "graphbplus", "ecl-sgb", "ecl-cc", "ecl-mis", "graphminer", "graphblast", "gardenia", "hornet", "gunrock", "gunrock-legacy", "cuda-floyd-warshall"}
GPU_PROVIDERS = GPU_RESEARCH | {"cugraph-gthinker", "cuvs", "faiss-gpu"}


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate(prefix, output, dependency="networkit", focused_method=None):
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
    if dependency in {"faiss", "faiss-gpu"}:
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
    if dependency in {"graphbplus", "ecl-sgb"}:
        pin = ("85dc76604835484d9cbc0f12b243c9c290737e75" if dependency == "graphbplus"
               else "230b2e8b7e82a39e7e627424a77ae724f7f8a92c")
        for edge in graph["edges"]:
            edge["type"] = "negative"
        cases = [("signed-balance", {"task": "balance_check"})]
    if dependency == "gapbs-generate":
        pin = "941462c7c42e786e4e006a9211b0576ef78d23f7"
        cases = [("graph-generators", {"model": "erdos_renyi_gnm", "n": 8, "seed": 27491095,
                                       "directed": directed, "gnm_edges": 10})
                 for directed in (False, True)]
    if dependency == "gapbs-bc":
        pin = "941462c7c42e786e4e006a9211b0576ef78d23f7"
        graph["edges"] = graph["edges"][:2]
        cases = [("betweenness-centrality", {"normalized": flag}) for flag in (True, False)]
    if dependency == "gunrock-hits":
        pin = "386d04450b9ae11097e9789a648042d4d310f199"
        cases = [("hits", {}), ("hits", {"tolerance": 1e-11})]
    if dependency == "gunrock-gtf":
        pin = "386d04450b9ae11097e9789a648042d4d310f199"
        signal = [{"vertex": v, "value": x} for v, x in zip(ids, [-5, 5, 0])]
        cases = [("graph-signal-denoising", {"observed_signal": signal, "regularizer": mode,
                                            "regularization_strength": strength})
                 for mode, strength in (("total_variation", 1), ("trend_filtering", 3))]
    if dependency == "hornet-ktruss":
        pin = "6460a1d23ebe9964cd3cbf071945c99f0e527b13"
        cases = [("k-truss", {"requested_k": k}) for k in (3, 4)]
    if dependency == "gbbs-ktruss":
        pin = "4e51de437db324f7f7374851cdd7c2400d8ac467"
        cases = [("k-truss", {"requested_k": k}) for k in (3, 4)]
    if dependency in {"gbbs-parhac", "parhac"}:
        pin = ("382b069e8611cf3c4c6a1c611bf0179144c46c31" if dependency == "gbbs-parhac"
               else "feb0f7246c28dd8e771662bb64e2c7b405d6a05a")
        for edge, weight in zip(graph["edges"], (9, 2, 3)):
            edge["weight"] = weight
        cases = [("graph-hac", {"weight_mode": mode}) for mode in ("unweighted", "edge_weight")]
    if dependency == "ligra-luby":
        pin = "2a92c6e835648551e0f7e9bb79482d6b8c53b9e9"
        graph["edges"] = graph["edges"][:2]
        cases = [("maximal-independent-set", {"random_seed": value}) for value in (17, 4294967295)]
    if dependency in {"suitor", "matchbox-suitor"}:
        pin = ("da94fbb39a0ff37c20f5ad691a1570987ce18afc" if dependency == "matchbox-suitor" else
               "fee845cf7949a4947197cc93487634276bf69925")
        cases = [("weighted-matching", {"solution_quality": "approximate"})] * 2
    if dependency == "arb-nucleus":
        pin = "a08c9623a9143c0016d0ffa9f76aa79216e870c9"
        cases = [("nucleus-decomposition", p) for p in ({"r": 2, "s": 3}, {})]
    if dependency == "peregrine":
        pin = "0f68f0574280af165951ccda091a33dc6fad1333"
        wedge = {**graph, "graph": {**graph["graph"], "id": "wedge"}, "edges": graph["edges"][:2]}
        cases = [("motif-counting", {"motifs": [wedge], "list_instances": True}),
                 ("motif-counting", {"motifs": [graph], "induced": True, "list_instances": True,
                                     "occurrence_identity": "all_embeddings", "result_limit_per_motif": 2})]
    if dependency == "ppscan":
        pin = "691b39309da1c6b5df46b264b5a300a35d644f70"
        cases = [("structural-clustering-scan", {"epsilon": 1.0, "mu": 3})]
    if dependency == "gorder":
        pin = "7ccdfe9315641525dd3e4c445b208ad010260dd6"
        cases = [("graph-reordering", {"method": "gorder", "window": 3})]
    if dependency == "snap":
        pin = "6924a035aabd1ce0a547b94e995e142f29eb5040"
        cases = [("overlapping-communities", {"method": "bigclam", "community_count": 1})]
    if dependency == "flowcutter":
        pin = "7f94541b0119284ea9322d528cef420e041539b6"
        cases = [("treewidth-tree-decomposition", {"mode": mode})
                 for mode in ("flowcutter", "min_degree", "min_shortcut")]
    if dependency == "planarity-suite":
        pin = "cca46aad4d41eec5da24e3f0f0bca1126ff4d047"
        cases = [("planarity", {}), ("planarity", {"counterexample": True})]
    if dependency == "gbbs":
        pin = "dbd1dcad582c0a316c5ba0d5524319d596dd82da"
        cases = [("densest-subgraph", {"solution_quality": "approximate"}), ("set-cover", {}),
                 ("graph-spanners", {"stretch": 3}), ("graph-spanners", {"stretch": 1})]
    if dependency == "axoncuda":
        pin = "48bf283f7a370f57bacd7e88677fb4e099bb7f8a"
        ids.extend(range(3, 8192))
        graph = {"graph": {"id": "installed-axon"}, "vertices": [{"id": v} for v in ids],
                 "hyperedges": [{"id": i, "vertices": [ids[(i + j) % len(ids)] for j in range(3)]}
                                 for i in range(len(ids))]}
        cases = [("hypergraph-partitioning", {"num_parts": 4, "objective": "connectivity_minus_one",
                  "solution_quality": "approximate", "imbalance_tolerance": 0.25})]
    if dependency == "ripples":
        pin = "82b20dc261ea8d097ecd31c2d2ad07c218abc488"
        ids += ["é", -8, "isolate"]
        graph = {"graph": {"id": "installed-ripples", "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": ids[2], "target": ids[i], "weight": 1} for i in [0, 1, 3, 4]]}
        cases = [("influence-maximization", {"solution_quality": "heuristic", "diffusion_model": model,
                                             "seed_set_size": 1, "random_seed": 0, "sample_count": 16})
                 for model in ("independent_cascade", "linear_threshold")]
    if dependency in {"skywalker", "nextdoor", "c-saw"}:
        pin = ("b12bb95d01c5feabb69699985b85a6ea3cbdc944" if dependency == "skywalker"
               else "dcbc46d60bb9623616a10f5e7518fe5214575226" if dependency == "nextdoor"
               else "d91ff3ac896a90a3ea7b71e9251d5e79f67f8c6c")
        graph = {"graph": {"id": "installed-" + dependency, "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": True},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": ids[2], "target": ids[0], "weight": w}
                           for i, w in [(ids[2], 1), ("parallel", 3)]] +
                          [{"id": "to-sink", "source": ids[0], "target": ids[1], "weight": 1}]}
        cases = [("neighborhood-sampling", {"sampling_model": "weighted", "replacement": True,
                  "fanouts": [64], "seeds": [ids[2]], "random_seed": 4}),
                 ("random-walks", {"start_vertices": [ids[2], ids[1], ids[2]], "length": 8,
                  "walk_model": "weighted", "random_seed": 4})]
        if dependency == "nextdoor":
            cases[0][1].update(sampling_model="uniform", fanouts=[25])
            cases[1][1].update(length=7)
    if dependency == "curipples":
        pin = "82b20dc261ea8d097ecd31c2d2ad07c218abc488"
        ids += ["é", -8, "isolate"]
        graph = {"graph": {"id": "installed-curipples", "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": ids[2], "target": ids[i], "weight": 1} for i in [0, 1, 3, 4]]}
        cases = [("influence-maximization", {"solution_quality": "heuristic", "diffusion_model": model,
                                             "seed_set_size": 1, "random_seed": 0, "sample_count": 16})
                 for model in ("independent_cascade", "linear_threshold")]
    if dependency == "gim":
        pin = "d84b81a47606aa7912a8d1a96770568f92f5c98d"
        ids += ["é", -8, "isolate"]
        graph = {"graph": {"id": "installed-ris", "directed": True,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v} for v in ids],
                 "edges": [{"id": i, "source": ids[2], "target": ids[i], "weight": 1} for i in [0, 1, 3, 4]]}
        cases = [("influence-maximization", {"solution_quality": "heuristic", "diffusion_model": model,
                                             "seed_set_size": 1, "random_seed": 0})
                 for model in ("independent_cascade", "linear_threshold")]
    if dependency == "mbe-gpu-bitset":
        pin = "4ef91a0c8fd9f756d5bb086fd11ce3e4bfff9942"
        ids += ["é", -8, 7]
        graph = {"graph": {"id": "installed-bitmaps", "directed": False,
                            "allows_self_loops": False, "allows_parallel_edges": False},
                 "vertices": [{"id": v, "attributes": {"side": "left" if i < 3 else "right"}}
                              for i, v in enumerate(ids)],
                 "edges": [{"id": i, "source": ids[u], "target": ids[v]} for i, (u, v) in
                           enumerate([(0, 3), (1, 3), (2, 3), (0, 4), (1, 4), (1, 5), (2, 5)])]}
        cases = [("maximal-bicliques", {})]
    if dependency == "ghypart":
        pin = "97b517195c16afe1a8c46d5e3fc418109ed6972a"
        ids += ["x", -8, 7, "é", 8]
        graph = {"graph": {"id": "installed-uvm"}, "vertices": [{"id": v} for v in ids],
                 "hyperedges": [{"id": i, "vertices": [ids[(i + j) % 8] for j in range(3)]}
                                 for i in range(8)]}
        cases = [("hypergraph-partitioning", {"num_parts": 2, "solution_quality": "approximate", "imbalance_tolerance": 0})]
    if dependency == "fastpartitioner":
        pin = "6697fcbe5bd957fbe1aa7f20bee725bdc1dc4dc7"
        ids += ["x", -8, 7]
        graph = {"graph": {"id": "installed-hyper"}, "vertices": [{"id": v} for v in ids],
                 "hyperedges": [{"id": i, "vertices": [ids[v] for v in group]}
                                 for i, group in enumerate([[0, 2, 3], [1, 4, 5]])]}
        cases = [("hypergraph-partitioning", {"num_parts": 2, "solution_quality": "approximate", "imbalance_tolerance": 0})]
    if dependency == "bootcmatchg":
        pin = "e4636be918902feeb8dde63f3c5ee207ae3a5d94"
        for edge, weight in zip(graph["edges"], [2, 1, 7]):
            edge["weight"] = weight
        cases = [("weighted-matching", {"solution_quality": "approximate"})]
    if dependency == "graphvite":
        pin = "5aad6dcc5e6318396a13d1c6a05f44a833b9c3bc"
        cases = [("node-embedding", {"model": model, "dimensions": 8, "random_seed": 17,
                  "training_parameters": {"loss": "graphvite_sgns", "epochs": 3,
                                          "batch_size": 3, "negative_samples": 2}})
                 for model in ("deepwalk", "line", "node2vec")]
    if dependency == "hyperblocker":
        pin = "8f50c31e0a5b796624b9c709e623e503c8aee968"
        for vertex, name, zone in zip(graph["vertices"], ["Straße", "STRASSE", "other"], [5, 8, 5], strict=True):
            vertex["attributes"] = {"name": name, "zone": zone}
        rules = [{"id": 0, "all": [{"field": "name", "operator": "eq", "normalization": "casefold"}]},
                 {"id": "0", "all": [{"field": "zone", "operator": "eq"}]}]
        cases = [("entity-resolution", {"task": "blocking", "blocking_rules": spec})
                 for spec in (rules, [{"id": -3, "all": rules[0]["all"] + rules[1]["all"]}])]
    if dependency == "dygrass":
        pin = "3a69c8b45bf044fbf3b60b47cb5efa8c40576691"
        graph["edges"] = [{**e, "weight": 1} for e in graph["edges"]]
        initial = {**graph, "edges": graph["edges"][:2]}
        cases = [("spectral-sparsification",
                  {"initial_sparsifier": initial, "edge_budget": 2, "mode": "dynamic_updates",
                   "update_stream": [item]})
                 for item in ({"operation": "insert", "edge": graph["edges"][2]},
                              {"operation": "delete", "edge_id": 0})]
    if dependency == "sgmgpu":
        pin = "984be6b7920fe2c5e228488ac08c1d166885e468"
        cases = [("subgraph-isomorphism", {"query_graph": {**graph,
                  "vertices": graph["vertices"][:n], "edges": graph["edges"][:m]}})
                 for n, m in ((2, 1), (3, 2), (3, 3))]
    if dependency == "egsm":
        pin = "de854d589eef9744b01f395f95c03480f791e322"
        for record, label in zip(graph["vertices"], ["left", "center", "left"]):
            record["label"] = label
        path = {**graph, "edges": graph["edges"][:2]}
        cases = [("subgraph-isomorphism", {"query_graph": path, "vertex_predicates": preds})
                 for preds in ([], [{"field": "label", "operator": "eq_query"}])]
    if dependency == "vlsi-steiner":
        pin = "f3da24f2621b9dcde89f71f224e4ca49c5e5d4bc"
        for edge, weight in zip(graph["edges"], [2, 1, 7]):
            edge["weight"] = weight
        cases = [("group-steiner-tree", {"groups": [first, [ids[2]]],
                                         "solution_quality": "approximate"})
                 for first in ([ids[0]], ids[:2])]
    if dependency == "gpusteiner":
        pin = "61e2c94def74d84d4d79d59c7499218ab75d720e"
        for edge, weight in zip(graph["edges"], [2, 1, 7]):
            edge["weight"] = weight
        cases = [("group-steiner-tree", {"groups": [[ids[0]], [ids[2]]],
                                         "solution_quality": "approximate"})]
    if dependency == "fast-bcc-on-gpus":
        pin = "147db596535064ee6ea43efbcab315d5b224a1a6"
        graph["vertices"] += [{"id": -92}, {"id": "isolate"}]
        graph["edges"].append({"id": "tail", "source": ids[2], "target": -92})
        cases = [("biconnected-components", {})]
    if dependency == "nvgraph":
        pin = "1ea93b51387bd3ff149b6ac8fa91d64edd43d31c"
        for edge, weight in zip(graph["edges"], [1, 3, 2]):
            edge["weight"] = weight
        cases = [("widest-paths", {"source_vertex": ids[0]}),
                 ("graph-coarsening", {"cluster_assignment": [
                     {"vertex": v, "value": c} for v, c in zip(ids, [7, 7, -1])]})]
    if dependency == "gpugraphlayout":
        pin = "9da3af0b7ae72dbfb04b2a7b6eaf28f4d9c13344"
        cases = [("force-directed-layout", {"force_model": "forceatlas2", "iterations": 2, "random_seed": 44})]
    if dependency == "ecl-cc":
        pin = "ee55192dc0245324412b31c3d2697e36145698f4f776d93211736569fa11c9c4"
        cases = [("connected-components", {})]
    if dependency in {"component-mvc", "parallel-mvc"}:
        pin = ("9adba41659d320ca2fd0e01c6907916db1f4fdf5" if dependency == "component-mvc"
               else "075a4dda234f570a0258d8ea68b5586e73343550")
        cases = [("minimum-vertex-cover", {}), ("minimum-vertex-cover", {"mode": "decision", "k": 1})]
    if dependency == "topogpu":
        pin = "0f39a80e874dda736e90432ef1b4879f728b89d3"
        cases = [("topological-sort", {})] * 2
    if dependency == "matchmaker2":
        pin = "bdefbd0a4aa73c2134f9e5a924fe541a431969b4"
        cases = [("bipartite-matching", {"objective": "maximum_cardinality",
                                        "perfect_matching_required": True})] * 2
    if dependency == "wbpr":
        pin = "6c03c5b950ca689d67a7ec5177f920ce4e43bf0a"
        cases = [("max-flow-min-cut", {"source": ids[0], "sink": ids[2], "capacity_mode": "unit_capacity",
                                       "vertex_capacities": limits}) for limits in
                 (None, [{"vertex": ids[2], "capacity": 1}])]
    if dependency in {"galois-mis", "galois-mst"}:
        pin = "b67f94206a8c47fd414446621f6633a31c49fd98"
        cases = ([("maximal-independent-set", {})] if dependency == "galois-mis" else
                 [("spanning-tree-forest", {"objective": mode}) for mode in ("minimum", "maximum")])
    if dependency == "mg-mis":
        pin = "db7fb2355ac68c3cf96dd2b672ead516c33bf50f"
        cases = [("maximal-independent-set", {})]
    if dependency == "ecl-mis":
        pin = "e7fd16b707ea709843673bd008042b4ade92359fb866e436d3c082ed85cd443c"
        cases = [("maximal-independent-set", {})]
    if dependency == "ligra-components":
        pin = "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"
        component_solvers = {"ligra-bfs-cc": "BFSCC.C", "ligra-label-propagation": "Components.C",
                             "ligra-shortcut": "Components-Shortcut.C"}
        graph["graph"]["directed"] = True
        graph["edges"] = graph["edges"][:1]
        cases = [("connected-components", {"connectivity_mode": "weakly_connected"})] * 3
    if dependency == "ligra-bfs":
        pin = "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"
        cases = [("breadth-first-search", {"sources": [ids[0], ids[2]], "source_mode": "nearest_source"})]
    if dependency in {"graphminer-fsm", "pangolin-fsm"}:
        pin = "2a76e3f612e40e46a821d603ca11d10fcbc63ddd"
        for vertex in graph["vertices"]:
            vertex["label"] = "L"
        cases = [("single-graph-frequent-subgraphs", {"minimum_image_support": 3,
                  "max_pattern_edges": 2, "output_mode": "patterns", "include_images": True}),
                 ("single-graph-frequent-subgraphs", {"minimum_image_support": 4, "max_pattern_edges": 1})]
    if dependency == "graphminer":
        pin = "2a76e3f612e40e46a821d603ca11d10fcbc63ddd"
        cases = [("graphlet-counting", {"graphlet_sizes": [3, 4]}) for _ in range(2)]
    if dependency == "cuda-floyd-warshall":
        pin = "c21f114eb4da7d4900a6017e293fdb0f43d94141"
        cases = [("many-source-shortest-paths", {"origins": [ids[0], ids[2]]})]
    if dependency == "hornet":
        pin = "2441ccabd44a09dbf16f521dbd0bc856ab5001f8"
        cases = [("breadth-first-search", {"sources": [ids[0]]}),
                 ("single-source-shortest-paths", {"source": ids[0]}),
                 ("connected-components", {}), ("betweenness-centrality", {}),
                 ("triangle-counting", {}), ("k-core", {"requested_k": 2})]
    if dependency == "gardenia":
        pin = "5894df11cf47f8839945edadff43dc79e260216d"
        cases = [("breadth-first-search", {"sources": [ids[0]]}),
                 ("single-source-shortest-paths", {"source": ids[0]}), ("vertex-coloring", {}),
                 ("spanning-tree-forest", {"objective": "minimum"}),
                 ("spanning-tree-forest", {"objective": "maximum"})]
    if dependency == "graphblast":
        pin = "f56f9677276c574c6fe4f1cc104d51f13717e165"
        cases = [("breadth-first-search", {"sources": [ids[0]]}),
                 ("single-source-shortest-paths", {"source": ids[0]}),
                 ("connected-components", {}),
                 ("personalized-pagerank", {"seed_vertices": [ids[0]], "restart_probability": 0.2,
                                             "convergence_tolerance": 1e-5}),
                 ("triangle-counting", {}), ("maximal-independent-set", {"random_seed": 13}),
                 ("vertex-coloring", {"random_seed": 13})]
    if dependency == "gunrock-legacy":
        pins = {"connected-components": "386d04450b9ae11097e9789a648042d4d310f199",
                "salsa": "0c9a96dd64ddeecae9208644631983fc889b32b4"}
        cases = [("connected-components", {}), ("salsa", {"max_iterations": 16})]
    if dependency == "gunrock":
        pin = "748f79e66cc26762cd3f99422b028e742a737bde"
        cases = [("breadth-first-search", {"sources": [ids[0]]}),
                 ("single-source-shortest-paths", {"source": ids[0]}),
                 ("spanning-tree-forest", {}), ("k-core", {"requested_k": 2}),
                 ("betweenness-centrality", {}), ("pagerank", {}),
                 ("personalized-pagerank", {"seed_vertices": [ids[0]], "restart_probability": .2}),
                 ("triangle-counting", {}), ("vertex-coloring", {}),
                 ("graph-geolocation", {"method_family": "spatial_propagation",
                     "seed_locations": {"rows": [{"vertex": ids[0], "latitude": 0, "longitude": 1},
                                                 {"vertex": ids[1], "latitude": 0, "longitude": 3}]},
                     "method_definition": {"objective": "gunrock_spatial_median"}})]
    if dependency == "ortools":
        pin = "8dc64bbc69a739c55a2fa40a2ec5c18345acee7b"
        cases = [("traveling-salesperson", {"method": method, "cycle": method != "two_opt"})
                 for method in ("christofides", "two_opt", "guided_local_search")]
        cases.append(("min-cost-flow", {"demands": [{"vertex": v, "value": demand}
                                                     for v, demand in zip(ids, [-1, 0, 1])]}))
        cases += [("bipartite-matching", {"objective": objective, "weight_mode": "edge_weight",
                                          "perfect_matching_required": True})
                  for objective in ("minimum_cost", "maximum_weight")]
    if focused_method == "networkit-current-flow":
        if dependency != "networkit":
            raise ValueError("NetworKit current-flow requires networkit")
        cases = [("current-flow-centrality", {"mode": "betweenness", "weight_mode": "edge_weight",
                                              "normalized": norm}) for norm in (True, False)]
    if focused_method == "networkit-kemeny":
        if dependency != "networkit":
            raise ValueError("networkit-kemeny requires networkit")
        cases = [("resistance-distance", {"mode": "kemeny"})] * 2
    if focused_method == "networkit-sampled-betweenness":
        if dependency != "networkit":
            raise ValueError("NetworKit fixed samples require networkit")
        ids += ["tail", -3]
        graph = dict(graph, vertices=[{"id": v} for v in ids],
                     edges=[{"id": i, "source": u, "target": v}
                            for i, (u, v) in enumerate(zip(ids, ids[1:]))])
        cases = [("betweenness-centrality", {"sample_size": k, "normalized": norm, "random_seed": 11})
                 for k, norm in [(2, True), (4, False), (5, True)]]
    if focused_method == "networkit-kadabra":
        if dependency != "networkit":
            raise ValueError("networkit-kadabra requires networkit")
        ids += ["tail", -3]
        graph = dict(graph, vertices=[{"id": v} for v in ids],
                     edges=[{"id": i, "source": u, "target": v}
                            for i, (u, v) in enumerate(zip(ids, ids[1:]))])
        cases = [("betweenness-centrality", {"sampling_method": "kadabra", "normalized": flag})
                 for flag in (True, False)]
    if focused_method == "networkit-links":
        if dependency != "networkit":
            raise ValueError("networkit-links requires networkit")
        cases = [("link-prediction", {"scoring_measure": method, "method_parameters": options,
                                      "exclude_existing_edges": False})
                 for method, options in (("katz_index", {"max_path_length": 2}),
                                         ("rooted_pagerank", {"restart_probability": .5}))]
    if focused_method == "networkit-cut":
        if dependency != "networkit":
            raise ValueError("networkit-cut requires networkit")
        cases = [("community-quality-metrics", {"mode": "cut", "vertices": ids[:1]})]
        cases += [("community-quality-metrics", {"mode": mode, "partition": [ids[:1], ids[1:]]})
                  for mode in ("edge_cut", "ratio_cut", "modularity")]
        cases += [("graph-generators", {"model": "rmat", "n": 8, "seed": 1, "rmat_scramble": False,
                                       "rmat_edge_policy": "preserve", "rmat_edge_factor": 16}),
                  ("graph-generators", {"model": "lfr", "n": 64, "seed": 42})]
    if focused_method == "networkit-methods":
        if dependency != "networkit":
            raise ValueError("networkit-methods requires networkit")
        cases = [("community-detection", {"method": name, "seed": 7}) for name in ("leiden", "louvain")]
        cases += [("group-centrality", {"mode": "betweenness", "vertices": [ids[1]]}),
                  ("group-centrality", {"mode": "greedy_betweenness", "k": 1}),
                  ("group-centrality", {"mode": "degree", "vertices": [ids[1]]}),
                  ("degree-assortativity-distribution", {"mode": "histogram"}),
                  ("degree-assortativity-distribution", {"mode": "mixing_matrix"})]
    if focused_method == "top-closeness":
        if dependency != "networkit":
            raise ValueError("top-closeness requires networkit")
        cases = [("closeness-centrality", {"top_k": 1})]
    if focused_method == "traces" and dependency != "nauty":
        raise ValueError("traces requires nauty")
    if focused_method == "seeded-gpu":
        if dependency not in {"gunrock", "graphblast"}:
            raise ValueError("seeded-gpu requires gunrock or graphblast")
        cases = [("seeded-local-community", {"seeds": [ids[1]], "maximum_volume": bound,
                  "method_parameters": {"alpha": .8, "tolerance": 1e-5, "max_iterations": 1000}})
                 for bound in (2, None)]
    requests = [{"command": "run", "problem": problem, "graph": graph,
                 "backend": dependency if dependency in GPU_RESEARCH | {"gbbs-parhac", "parhac", "ligra-luby", "suitor", "matchbox-suitor", "arb-nucleus", "peregrine", "ppscan", "gorder", "snap", "flowcutter", "planarity-suite", "gbbs", "ortools", "faiss", "mt-kahypar", "kahypar", "kamis", "cuvs", "infomap", "gbolt", "nauty"} else "metis" if dependency == "metis" else ("cuplex" if problem == "k-plex" else "fastqc") if dependency == "cugraph-gthinker" else "lagraph" if dependency == "lagraph" else ("networkit-louvain-leiden-networkit" if parameters.get("method") in {"objective_optimization", "louvain", "leiden"} else "networkit-label-propagation-lpa") if problem == "community-detection" else "networkit-brandes-betweenness" if problem == "betweenness-centrality" else "networkit",
                 "device": "gpu" if dependency in GPU_PROVIDERS else "cpu", "parameters": parameters, "budget": {"timeout_seconds": 5}}
                for problem, parameters in cases]
    if focused_method == "networkit-current-flow":
        for request in requests:
            request["backend"] = "networkit-current-flow"
        full = [*ids, -19]
        requests[1]["graph"] = dict(graph, vertices=[{"id": v} for v in full],
                                    edges=[{"id": i, "source": full[i], "target": full[i + 1], "weight": w}
                                           for i, w in enumerate((.25, 2, 3))])
    if focused_method == "networkit-kemeny":
        for request in requests:
            request["backend"] = "networkit-kemeny"
        requests[1]["graph"] = dict(graph, edges=[dict(edge, weight=w)
                                      for edge, w in zip(graph["edges"][:2], (.5, 3.0))])
    if focused_method == "networkit-sampled-betweenness":
        for request in requests:
            request["backend"] = "networkit-sampled-betweenness"
    if focused_method == "networkit-kadabra":
        for request in requests:
            request["backend"] = "networkit-kadabra"
    if focused_method == "networkit-methods":
        for request in requests[2:]:
            request["graph"] = dict(graph, edges=graph["edges"][:2])
    if dependency == "planarity-suite":
        all_ids = ids + ["left", "right"]
        requests[1]["graph"] = {
            "graph": graph["graph"],
            "vertices": [{"id": v} for v in all_ids],
            "edges": [{"id": 5*i+j, "source": all_ids[i], "target": all_ids[j]}
                      for i in range(5) for j in range(i + 1, 5)]}
    if dependency == "dygrass":
        requests[0]["graph"] = requests[0]["parameters"]["initial_sparsifier"]
    if dependency == "gunrock-hits":
        requests[1]["graph"] = {**graph, "graph": {**graph["graph"], "directed": True},
                                "edges": [{"id": i, "source": ids[0], "target": ids[i]} for i in (1, 2)]}
    if dependency == "gapbs-generate":
        requests = [dict(request, backend="gapbs") for request in requests]
    if dependency == "gapbs-bc":
        requests = [dict(request, backend="gapbs") for request in requests]
        requests[0]["graph"] = {**graph, "graph": {**graph["graph"], "directed": True}}
    if dependency == "topogpu":
        all_ids = [*ids, "last", -3]
        arcs = [(0, 1), (0, 2), (2, 3), (1, 3), (2, 4)]
        for request, reverse in zip(requests, (False, True)):
            ordered = [(v, u) for u, v in arcs] if reverse else arcs
            request["graph"] = {
                "graph": {**graph["graph"], "directed": True},
                "vertices": [{"id": v} for v in all_ids],
                "edges": [{"id": i, "source": all_ids[u], "target": all_ids[v]}
                          for i, (u, v) in enumerate(ordered)]}
    if dependency == "matchmaker2":
        all_ids = [*ids, "right"]
        for request, count in zip(requests, [3, 1]):
            request["graph"] = {
                "graph": graph["graph"],
                "vertices": [{"id": k, "attributes": {"side": "left" if j < 2 else "right"}}
                             for j, k in enumerate(all_ids)],
                "edges": [{"id": f"edge{j}", "source": all_ids[u], "target": all_ids[v]}
                          for j, (u, v) in enumerate([(0, 2), (3, 0), (1, 2)][:count])]}
    if dependency in {"suitor", "matchbox-suitor"}:
        for request, weights in zip(requests, [(1., 1.0000000000000002, .5), (0., 0., 0.)]):
            request["graph"] = dict(graph, edges=[dict(edge, weight=weight, id=str(edge["id"]))
                                      for edge, weight in zip(graph["edges"], weights)])
    if dependency == "gbbs-ktruss":
        requests = [dict(request, backend="gbbs") for request in requests]
    if dependency == "gbbs":
        requests[3]["graph"] = dict(graph, edges=graph["edges"][:2])
        requests[1]["graph"] = {
            "graph": graph["graph"],
            "vertices": [{"id": v, "attributes": {"side": "left" if i == 0 else "right"}}
                         for i, v in enumerate(ids)],
            "edges": [{"id": i, "source": ids[0], "target": ids[i]} for i in [1, 2]]}
    if dependency == "ripples":
        requests = [{**r, "backend": backend} for r in requests
                    for backend in ("ripples-imm", "ripples-tim-plus")]
    if dependency == "ligra-components":
        for request, solver in zip(requests, component_solvers, strict=True):
            request["backend"] = solver
    if dependency == "ligra-bfs":
        requests[0]["backend"] = "ligra"
    if dependency in {"graphminer-fsm", "pangolin-fsm"}:
        for request in requests:
            request["backend"] = ("graphminer-scalable-pattern-mining" if dependency == "graphminer-fsm"
                                  else "graphminer-pangolin-flexible-pattern")
    if dependency == "graphminer":
        requests[0]["backend"] = "graphminer-scalable-pattern-mining"
        requests[1]["backend"] = "graphminer-pangolin-flexible-pattern"
    if dependency == "ortools":
        requests[3]["graph"] = {**graph, "graph": {**graph["graph"], "directed": True}}
        four = [*ids, "outside"]
        for request in requests[4:]:
            request["graph"] = {
                "graph": graph["graph"],
                "vertices": [{"id": v, "attributes": {"side": "left" if i < 2 else "right"}}
                             for i, v in enumerate(four)],
                "edges": [{"id": i, "source": four[i // 2], "target": four[2 + i % 2], "weight": w}
                          for i, w in enumerate([7, -2, 3, 4])]}
    graph_indexes = {
        "nn-descent": ("cuvs", ("cuvs-nn-descent",)),
        "cuvs-graphs": ("cuvs", ("cuvs-cagra", "cuvs-hnsw")),
        "faiss-graphs": ("faiss-gpu", ("faiss-gpu-ivf-flat", "faiss-gpu-cagra")),
    }
    if dependency == "faiss-gpu" and focused_method != "faiss-graphs":
        raise ValueError("faiss-gpu requires faiss-graphs")
    if focused_method in graph_indexes:
        provider, names = graph_indexes[focused_method]
        if dependency != provider:
            raise ValueError(f"{focused_method} requires {provider}")
        ids += [f"v{i}" for i in range(3, 256)]
        graph["vectors"] = [{"id": v, "values": [i]} for i, v in enumerate(ids)]
        requests = [{**requests[0], "backend": name, "budget": {"timeout_seconds": 30}}
                    for name in names]
    if focused_method == "traces":
        requests[0]["backend"] = "nauty-traces"
    if focused_method == "fork-enumeration":
        if dependency != "cugraph-gthinker":
            raise ValueError("fork-enumeration requires the private submodule")
        requests.extend([dict(requests[1], backend="quickplus"),
                         dict(requests[0], problem="maximal-cliques", backend="gthinker-mce",
                              parameters={"minimum_clique_size": 2})])
    environment = {k: v for k, v in os.environ.items()
                   if k not in {"GRAPHMINE_WORKER_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"}}
    if dependency not in GPU_PROVIDERS:
        environment["CUDA_VISIBLE_DEVICES"] = ""
    worker = prefix / ("libexec/graphmine/graphmine-worker-" + dependency)
    libraries = list((prefix / "lib").glob("libgraphmine_runtime.so.*"))
    library = next(p.resolve() for p in libraries if p.is_file())
    before = {str(p): sha(p) for p in [worker, library]}
    if dependency == "axoncuda":
        requests[0]["budget"]["timeout_seconds"] = 30
        initializer = worker.parent / "axoncuda/mtkahypar"
        before.update({str(p): sha(p) for p in initializer.parent.iterdir() if p.is_file()})
        init_links = subprocess.check_output(["ldd", initializer], text=True, env=environment)
        assert "not found" not in init_links and str(initializer.parent / "libtbb.so.12") in init_links
    worker_linkage = subprocess.check_output(["ldd", worker], text=True, env=environment)
    assert "not found" not in worker_linkage and "libpython" not in worker_linkage
    if dependency not in GPU_PROVIDERS:
        # A combined runtime may also expose GPU backends. CPU isolation is a
        # property of the selected worker, which executes with CUDA hidden.
        assert "libcuda" not in worker_linkage
    runs = []
    cpp_only = focused_method in graph_indexes or dependency in GPU_RESEARCH | {"ortools"}
    for language in (["cpp"] if cpp_only else ["c", "cpp"]):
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
            assert row["backend"]["source_commit"] == (pins[request["problem"]] if dependency == "gunrock-legacy" else pin)
            assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == request["device"]
            problem = request["problem"]
            assert row["complete"]
            if focused_method == "seeded-gpu":
                result, diag = row["result"], row["diagnostics"]
                assert diag["solver"] == {"graphblast": "graphblas::algorithm::lgc",
                                           "gunrock": "gunrock::ppr"}[dependency]
                assert diag["upstream_scope"] == "diffusion_only"
                assert diag["fixed_point_residual_l1"] <= 1e-5 and diag["mass_error"] <= 1e-5
                assert row["quality"] == "heuristic" and result["optimal"] is False
                assert row["ports"]["vertices"]["complete"]
                assert result["vertices"] == row["ports"]["vertices"]["value"] == [ids[1]]
                assert result["cut_weight"] == result["volume"] == 2 and result["conductance"] == 1
                capped = request["parameters"]["maximum_volume"] is not None
                assert diag["maximum_volume_enforced"] == capped
                assert len(result["sweep_candidates"]) == (1 if capped else 3)
                assert set(diag["sweep_order"]) == {ids[0], ids[2]}
                continue
            if dependency in {"graphblast", "hornet", "gunrock"} and problem == "triangle-counting":
                assert row["ports"]["count"]["complete"] and not row["ports"]["groups"]["complete"]
            elif dependency == "peregrine" and "result_limit_per_motif" in request["parameters"]:
                assert row["ports"]["counts"]["complete"] and not row["ports"]["instances"]["complete"]
            else:
                assert all(p["complete"] for p in row["ports"].values())
            if dependency == "ortools":
                ports = row["ports"]
                if problem == "traveling-salesperson":
                    tour = [item["vertex"] for item in ports["route"]["value"]]
                    cycle = request["parameters"]["cycle"]
                    assert len(tour) == 3 + cycle and set(tour) == set(ids)
                    assert (tour[0] == tour[-1]) == cycle and ports["weight"]["value"] == 2 + cycle
                elif problem == "min-cost-flow":
                    assert ports["cost"]["value"] == 2
                    assert {(r["source"], r["target"]): r["flow"] for r in ports["flows"]["value"]} == {
                        (ids[0], ids[1]): 1, (ids[1], ids[2]): 1, (ids[2], ids[0]): 0}
                else:
                    minimum = request["parameters"]["objective"] == "minimum_cost"
                    assert row["result"]["objective_value"] == (1 if minimum else 11)
                    assert {edge["id"] for edge in ports["edges"]["value"]} == ({1, 2} if minimum else {0, 3})
                continue
            if dependency == "gunrock-legacy" and problem == "salsa":
                for role in ("hubs", "authorities"):
                    scores = {v["vertex"]: v["score"] for v in row["ports"][role]["value"]}
                    assert set(scores) == set(ids) and all(abs(value - 1 / 3) < 1e-10 for value in scores.values())
                assert row["diagnostics"]["max_stationary_l1_error"] < 1e-10
                continue
            if dependency == "gapbs-generate":
                directed = request["parameters"]["directed"]
                value = row["ports"]["graph"]["value"]
                assert value == row["result"]["graph"] and value["graph"]["directed"] == directed
                assert value["vertices"] == [{"id": v} for v in range(8)]
                endpoints = [(e["source"], e["target"]) for e in value["edges"]]
                assert len(endpoints) == len(set(endpoints)) == 10 and all(u != v for u, v in endpoints)
                assert tuple(sorted(endpoints[0])) == (3, 4)
                if not directed:
                    assert endpoints[:4] == [(3, 4), (6, 7), (2, 4), (1, 5)]
                    assert row["diagnostics"]["inspected_draws"] == 14
                assert row["quality"] == "stochastic" and row["diagnostics"]["emitted_edges"] == 10
                continue
            if dependency == "gapbs-bc":
                directed = request["graph"]["graph"]["directed"]
                values = row["ports"]["scores"]["value"]
                assert values == row["result"]["vertices"] and [v["vertex"] for v in values] == ids
                assert [v["score"] for v in values] == [0, .5 if directed else 1, 0]
                assert row["diagnostics"]["source_mass_verified"] and row["quality"] == "numerical"
                assert row["diagnostics"]["ordered_interior_mass"] == (1 if directed else 2)
                continue
            if dependency == "gunrock-hits":
                star = request["graph"]["graph"]["directed"]
                expected = ([1, 0, 0], [0, .5, .5]) if star else ([1/3] * 3, [1/3] * 3)
                for key, oracle in zip(("hubs", "authorities"), expected):
                    values = row["ports"][key]["value"]
                    assert [v["vertex"] for v in values] == ids and row["result"][key] == values
                    assert all(abs(v["score"]-x) < 1e-11 for v, x in zip(values, oracle))
                assert row["quality"] == "numerical" and row["result"]["converged"]
                assert abs(row["diagnostics"]["singular_value"] - (2**.5 if star else 2)) < 1e-11
                assert row["diagnostics"]["residual_l1"] < 1e-11
                continue
            if dependency == "gunrock-gtf":
                fused = request["parameters"]["regularization_strength"] == 3
                signal = row["ports"]["signal"]["value"]
                assert row["result"]["estimated_signal"] == signal and row["result"]["converged"]
                assert [x["vertex"] for x in signal] == ids
                expected = [0, 0, 0] if fused else [-3, 3, 0]
                assert all(abs(x["value"]-v) < 1e-6 for x, v in zip(signal, expected))
                assert abs(row["result"]["objective_value"] - (25 if fused else 16)) < 1e-6
                assert 0 <= row["diagnostics"]["objective_gap_bound"] <= 1e-6
                assert row["diagnostics"]["solver"] == "gunrock_gtf"
                continue
            if dependency in {"gbbs-ktruss", "hornet-ktruss"}:
                live = request["parameters"]["requested_k"] == 3
                data = row["result"]
                assert data["maximum_truss_number"] == 3
                assert data["truss_number_by_edge"] == [{"edge": i, "truss_number": 3}
                                                        for i in (0, 2, 1)]
                assert data["selected_vertices"] == (ids if live else [])
                assert data["selected_edges"] == row["ports"]["edges"]["value"] == (
                    data["edges"] if live else [])
                continue
            if dependency == "topogpu":
                order = row["result"]["order"]
                diag = row["diagnostics"]
                assert diag["solver"] == "TopoGPU::topoSort_kernel2D" and row["quality"] == "exact"
                assert (diag["grid_width"], diag["grid_height"], diag["padded_cells"]) == (2, 3, 1)
                assert len(order) == 5 and set(order) == {v["id"] for v in request["graph"]["vertices"]}
                assert row["ports"]["vertices"]["value"] == order and row["ports"]["vertices"]["complete"]
                assert all(order.index(e["source"]) < order.index(e["target"])
                           for e in request["graph"]["edges"])
                continue
            if dependency == "matchmaker2":
                result, diag = row["result"], row["diagnostics"]
                assert diag["solver"] == "Matchmaker2::APFB_GPUBFS"
                assert diag["vertex_cover_certificate_checked"] and row["quality"] == "exact"
                cover = set(diag["vertex_cover"])
                edges = request["graph"]["edges"]
                assert all({e["source"], e["target"]} & cover for e in edges)
                if len(edges) == 3:
                    assert result["optimal"] and result["feasible"]
                    assert len(cover) == result["matching_size"] == 2
                    assert set(result["matching_edges"]) == {"edge1", "edge2"}
                    assert row["ports"]["edges"]["complete"]
                    assert {e["source"] for e in row["ports"]["edges"]["value"]} == {0, "0"}
                else:
                    assert result["infeasibility_certified"] and not result["feasible"]
                    assert result["maximum_matching_size"] == len(cover) == 1 and not row["ports"]
                continue
            if dependency in {"gbbs-parhac", "parhac"}:
                data, ports = row["result"], row["ports"]
                assert row["quality"] == "approximate" and not row["diagnostics"]["optimal"]
                assert data["root"] == ports["root"]["value"] == 4
                assert data["leaves"] == ports["leaves"]["value"] == [
                    {"cluster": i, "vertex": v} for i, v in enumerate(ids)]
                assert data["merges"] == ports["merges"]["value"] and len(data["merges"]) == 2
                first, last = data["merges"]
                assert first["cluster"] == 3 and first["size"] == 2
                assert last["cluster"] == 4 and last["size"] == 3 and last["right"] == 3
                assert {first["left"], first["right"], last["left"]} == {0, 1, 2}
                if request["parameters"]["weight_mode"] == "edge_weight":
                    assert (first["left"], first["right"]) == (0, 1)
                    assert first["similarity"] == 9 and last["similarity"] == 2.5
                    assert last["similarity_exact"] == {"numerator": "5", "denominator": "2"}
                else:
                    assert first["similarity"] == last["similarity"] == 1
                assert row["diagnostics"]["worst_best_to_chosen_ratio"] == 1
                continue
            if dependency == "ligra-luby":
                chosen = row["ports"]["vertices"]["value"]
                assert chosen == row["result"]["vertices"] and chosen in ([ids[1]], [ids[0], ids[2]])
                assert row["quality"] == "exact" and row["result"]["maximal"]
                assert row["diagnostics"]["random_seed"] == request["parameters"]["random_seed"]
                assert row["diagnostics"]["solver"] == "Ligra apps/Luby.C::Compute"
                assert row["diagnostics"]["maximum_cardinality_claimed"] is False
                continue
            if dependency in {"suitor", "matchbox-suitor"}:
                data, diag = row["result"], row["diagnostics"]
                assert diag["solver"] == ("MatchboxMT::algoEdgeApproxDominatingEdgesSuitorSerialNew"
                                          if dependency == "matchbox-suitor" else "ECP-ExaGraph::bSuitorBPQD")
                assert diag["capacity_per_vertex"] == 1 and diag["vertex_price_certificate_checked"]
                assert row["quality"] == "approximate" and data["optimal"] is False and data["feasible"]
                assert data["edges"] == row["ports"]["edges"]["value"]
                weight = request["graph"]["edges"][1]["weight"]
                assert data["total_weight"] == weight and data["matching_edges"] == (["1"] if weight else [])
                if weight:
                    one, = data["edges"]
                    assert {one["source"], one["target"]} == set(ids[1:]) and one["weight"] == weight
                continue
            if dependency == "arb-nucleus":
                from itertools import combinations
                triangles = row["parameters"]["r"] == 3
                live = 0 if triangles else 1
                expected = [{"vertices": list(c), "initial_support": live, "nucleus_number": live}
                            for c in combinations(ids, 3 if triangles else 2)]
                result, ports = row["result"], row["ports"]
                assert result["cliques"] == expected == ports["cliques"]["value"]
                assert result["s_clique_count"] == result["maximum_nucleus_number"] == live
                assert ports["maximum"]["value"] == live and result["selected_k"] == (live or None)
                assert ports["nuclei"]["value"] == ([] if triangles else [ids])
                if live:
                    assert result["nuclei"] == [{"clique_indices": [0, 1, 2],
                                                 "vertices": ids, "s_clique_count": 1}]
                continue
            if dependency == "peregrine":
                triangle = row["parameters"]["induced"]
                name = "installed-networkit" if triangle else "wedge"
                assert row["quality"] == "exact" and row["complete"]
                assert row["result"]["count_by_motif"] == {name: 6 if triangle else 3}
                assert row["result"]["instances_complete_by_motif"] == {name: not triangle}
                mappings = row["ports"]["instances"]["value"][name]
                assert len(mappings) == (2 if triangle else 3)
                for mapping in mappings:
                    assert {x["query_vertex"] for x in mapping} == set(ids)
                    assert {x["data_vertex"] for x in mapping} == set(ids)
                continue
            if dependency == "ppscan":
                assert row["quality"] == "numerical"
                assert row["ports"]["groups"]["value"] == [{"cluster": 0, "vertices": ids}]
                assert row["ports"]["membership"]["value"] == [{"vertex": v, "clusters": [0]} for v in ids]
                assert row["ports"]["unassigned"]["value"] == []
                assert row["diagnostics"]["minimum_neighbors"] == 2
                continue
            if dependency == "gorder":
                assert row["quality"] == "approximate" and row["parameters"]["window"] == 3
                ordered = [v["vertex"] for v in row["ports"]["ordering"]["value"]]
                assert set(ordered) == set(ids) and len(ordered) == 3
                assert row["ports"]["mapping"]["value"] == [
                    {"vertex": v, "position": ordered.index(v)} for v in ids]
                assert row["ports"]["bandwidth"]["value"] == 2
                assert row["diagnostics"]["solver"] == "Graph::GorderGreedy"
                continue
            if dependency == "snap":
                assert row["quality"] == "learned_estimate"
                assert len(row["ports"]["groups"]["value"]) == 1
                assert set(row["ports"]["groups"]["value"][0]["vertices"]) == set(ids)
                assert row["result"]["unassigned_vertices"] == []
                assert [r["vertex"] for r in row["result"]["affiliations"]] == ids
                assert row["result"]["training_summary"]["community_count"] == 1
                continue
            if dependency == "flowcutter":
                assert row["quality"] == "approximate" and row["diagnostics"]["decomposition_verified"]
                assert row["diagnostics"]["method"] == request["parameters"]["mode"]
                assert row["result"]["width"] == 2
                assert any(set(bag["vertices"]) == set(ids) for bag in row["ports"]["bags"]["value"])
                continue
            if dependency == "planarity-suite":
                assert row["quality"] == "exact" and row["diagnostics"]["upstream_integrity_checked"]
                if request["parameters"].get("counterexample"):
                    assert not row["result"]["planar"]
                    assert len(row["ports"]["counterexample"]["value"]) == 10
                else:
                    assert row["result"]["planar"]
                    assert {v["vertex"]: set(v["clockwise_neighbors"]) for v in row["ports"]["embedding"]["value"]} == {
                        u: set(ids) - {u} for u in ids}
                continue
            if dependency == "gbbs" and problem == "graph-spanners":
                data = row["ports"]["graph"]["value"]
                assert row["quality"] == "approximate" and row["result"]["graph"] == data
                assert [v["id"] for v in data["vertices"]] == ids
                source = request["graph"]["edges"]
                assert len(data["edges"]) == 2
                assert {v for e in data["edges"] for v in (e["source"], e["target"])} == set(ids)
                for e in data["edges"]:
                    assert e["weight"] == 1 and e == {**source[e["id"]], "weight": 1}
                diag = row["diagnostics"]
                assert diag["solver"] == "gbbs::spanner::Spanner" and diag["stretch_verified"]
                assert diag["maximum_replacement_hops"] == (2 if len(source) == 3 else 1)
                continue
            if dependency == "gbbs":
                vertices = row["ports"]["vertices"]["value"]
                assert row["quality"] == "approximate"
                if problem == "densest-subgraph":
                    assert set(vertices) == set(ids) and row["result"]["density"] == 1
                else:
                    assert vertices == [ids[0]] and row["result"]["covered_count"] == 2
                assert row["result"]["approximation_bound"] == 1 and row["result"]["optimal"]
                continue
            if dependency == "ligra-components":
                groups = row["ports"]["groups"]["value"]
                assert row["quality"] == "exact" and row["result"]["groups"] == groups
                assert [g["vertices"] for g in groups] == [ids[:2], ids[2:]]
                assert [g["size"] for g in groups] == [2, 1] and row["result"]["count"] == 2
                assert row["diagnostics"]["partition_verified"]
                app = component_solvers[request["backend"]]
                assert row["diagnostics"]["solver"] == f"Ligra apps/{app}::Compute"
                continue
            if dependency == "ligra-bfs":
                distances = {r["vertex"]: (r["source"], r["distance"], r["predecessor"])
                             for r in row["ports"]["distances"]["value"]}
                assert distances == {ids[0]: (ids[0], 0, None), ids[1]: (ids[0], 1, ids[0]),
                                     ids[2]: (ids[2], 0, None)}
                assert set(row["ports"]["vertices"]["value"]) == set(ids)
                continue
            if dependency in {"graphminer-fsm", "pangolin-fsm"}:
                assert row["diagnostics"]["image_source"] == dependency
                result = row["result"]
                assert row["ports"]["count"]["value"] == result["frequent_pattern_count"]
                if request["parameters"].get("include_images"):
                    assert result["frequent_pattern_count"] == 3
                    assert row["ports"]["patterns"]["value"] == result["patterns"]
                    assert sorted(p["edge_count"] for p in result["patterns"]) == [0, 1, 2]
                    for pattern in result["patterns"]:
                        assert pattern["minimum_image_support"] == 3
                        assert len(pattern["images"]) == pattern["edge_count"] + 1
                        assert all(x["host_vertices"] == ids for x in pattern["images"])
                else:
                    assert result["frequent_pattern_count"] == 0 and result["patterns"] is None
                continue
            if dependency == "graphminer":
                counts = {x["graphlet"]: x["count"] for x in row["ports"]["counts"]["value"]}
                assert counts == row["result"]["count_by_graphlet"] and sorted(counts.values()) == [0]*7 + [1]
                triangle = row["result"]["graphlet_dictionary"][max(counts, key=counts.get)]
                assert len(triangle["vertices"]) == len(triangle["edges"]) == 3
                assert row["diagnostics"]["classification"] == (
                    "pangolin_embedding" if "pangolin" in request["backend"] else "graphminer_warp")
                continue
            if dependency == "cuda-floyd-warshall":
                costs = {(x["source"], x["target"]): x["distance"] for x in row["ports"]["distances"]["value"]}
                assert costs == {(u, v): int(u != v) for u in [ids[0], ids[2]] for v in ids}
                assert row["diagnostics"]["solver"] == "cudaBlockedFW" and row["diagnostics"]["tight_path_check"]
                continue
            if dependency in {"graphbplus", "ecl-sgb"}:
                parts = {x["vertex"]: x["part"] for x in row["ports"]["partition"]["value"]}
                assert set(parts) == set(ids) and set(parts.values()) == {"A", "B"}
                assert row["quality"] == "exact" and row["result"]["optimal"]
                assert not row["result"]["balanced"] and row["result"]["frustrated_weight"] == 1
                assert row["diagnostics"]["trees"] == 1
                continue
            if dependency == "gpugraphlayout":
                pos = row["ports"]["positions"]["value"]
                assert pos == row["result"]["vertex_positions"] and [r["vertex"] for r in pos] == ids
                assert all(len(r["coordinates"]) == 2 and all(map(math.isfinite, r["coordinates"])) for r in pos)
                assert row["result"]["iterations_run"] == 2 and math.isfinite(row["result"]["final_energy"])
                assert row["diagnostics"]["barnes_hut"] and not row["diagnostics"]["optimality_claimed"]
                continue
            if dependency == "nvgraph":
                if problem == "widest-paths":
                    paths = row["ports"]["paths"]["value"]
                    assert paths == row["result"]["vertices"]
                    assert [v["vertex"] for v in paths] == ids
                    assert [v["bottleneck_capacity"] for v in paths] == [None, 2, 2]
                    assert [v["predecessor"] for v in paths] == [None, ids[2], ids[0]]
                else:
                    quotient = row["ports"]["graph"]["value"]
                    assert [(v["vertex"], v["cluster"]) for v in row["ports"]["mapping"]["value"]] == list(zip(ids, [7, 7, -1]))
                    assert [(e["source"], e["target"], e["weight"]) for e in quotient["edges"]] == [(-1, 7, 5), (7, 7, 1)]
                continue
            if dependency == "fast-bcc-on-gpus":
                assert row["ports"]["vertices"]["value"] == [ids[2]]
                assert row["result"]["isolated_vertices"] == ["isolate"]
                assert row["ports"]["edges"]["value"] == [{"id": "tail", "source": ids[2],
                    "target": -92, "source_edge_ids": ["tail"]}]
                assert row["ports"]["groups"]["value"] == row["result"]["groups"]
                assert [set(b) for b in row["result"]["blocks"]] == [{0, 1, 2}, {"tail"}]
                continue
            if dependency == "hyperblocker":
                n = len(request["parameters"]["blocking_rules"])
                expected = [{"source": ids[0], "target": ids[i+1], "rule_ids": [key]}
                            for i, key in enumerate([0, "0"])] if n == 2 else []
                assert row["result"]["candidate_pairs"] == row["ports"]["candidates"]["value"] == expected
                assert row["result"]["complete"] and row["ports"]["candidates"]["complete"]
                assert row["diagnostics"]["execution_plans"] == n and row["diagnostics"]["pairs_verified"]
                assert abs(row["result"]["reduction_ratio"] - (1 - len(expected)/3)) < 1e-12
                continue
            if dependency == "dygrass":
                adding = request["parameters"]["update_stream"][0]["operation"] == "insert"
                data = row["result"]
                sparse, summary = data["sparsifier"], data["quality_summary"]
                assert row["ports"]["graph"]["value"] == sparse
                assert [v["id"] for v in sparse["vertices"]] == ids
                assert [e["id"] for e in sparse["edges"]] == ([0, 1] if adding else [1, 2])
                assert summary["output_edge_count"] == 2 and summary["laplacian_rank"] == 2
                assert abs(summary["lower_quadratic_form_ratio"] - (1/3 if adding else 1)) < 1e-9
                assert abs(summary["upper_quadratic_form_ratio"] - 1) < 1e-9
                assert row["diagnostics"]["updates"][0]["action"] == ("omit" if adding else "repair")
                continue
            if dependency in {"egsm", "sgmgpu"}:
                from itertools import permutations
                filtered = request["parameters"].get("vertex_predicates")
                n = len(request["parameters"]["query_graph"]["vertices"])
                expected = [[{"query_vertex": q, "data_vertex": d} for q, d in zip(ids, data)]
                            for data in permutations(ids, n) if not filtered or data[1] == ids[1]]
                assert row["result"]["returned_count"] == len(expected)
                assert row["result"]["matches"] == row["ports"]["matches"]["value"] == expected
                assert row["ports"]["matches"]["query_graph_fingerprint"]
                continue
            if dependency == "vlsi-steiner":
                result = row["result"]
                assert row["quality"] == "approximate" and result["optimal"] is False
                assert row["ports"]["vertices"]["value"] == ids and row["ports"]["edges"]["value"] == [0, 1]
                assert result["tree_weight"] == 3 and result["tree_weight_fraction"] == "3"
                assert [g["vertex"] for g in result["group_representatives"]] == [ids[0], ids[2]]
                assert row["diagnostics"]["induced_mst_checked"] and row["diagnostics"]["metric_closure_checked"]
                continue
            if dependency == "gpusteiner":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["ports"]["vertices"]["value"] == ids and row["ports"]["edges"]["value"] == [0, 1]
                assert row["result"]["tree_weight"] == row["diagnostics"]["terminal_metric_mst_weight"] == 3
                assert row["diagnostics"]["tree_and_group_coverage_checked"]
                continue
            if dependency == "axoncuda":
                result, diagnostics = row["result"], row["diagnostics"]
                assert row["quality"] == "approximate" and result["optimal"] is False
                assert row["ports"]["partition"]["value"] == result["partition"]
                assert [r["vertex"] for r in result["partition"]] == ids
                blocks = [r["part"] for r in result["partition"]]
                assert [blocks.count(i) for i in range(4)] == result["part_weights"]
                assert min(result["part_weights"]) > 0 and max(result["part_weights"]) <= 2560
                spans = [len({blocks[(i + j) % len(ids)] for j in range(3)}) for i in range(len(ids))]
                assert diagnostics["reported_cut_net"] == sum(s > 1 for s in spans)
                assert diagnostics["reported_connectivity_minus_one"] == result["objective_value"] == sum(spans) - len(spans)
                assert diagnostics["refinement_levels"] >= 1 and diagnostics["initializer"] == "Mt-KaHyPar 1.7.1"
                continue
            if dependency == "ripples":
                method = "IMM" if request["backend"] == "ripples-imm" else "TIM+"
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["result"]["guarantee_met"] is False and row["result"]["rr_set_count"] > 0
                assert row["ports"]["vertices"]["value"] == row["result"]["seed_set"] == [ids[2]]
                assert row["ports"]["spread"]["value"] == row["result"]["expected_spread"] == 5
                assert row["diagnostics"]["seed_selection"] == "original Ripples sequential " + method
                if method == "TIM+":
                    assert row["diagnostics"]["holdout_sum"] == 80
                continue
            if dependency in {"skywalker", "nextdoor", "c-saw"}:
                assert row["quality"] == "stochastic" and dependency in row["diagnostics"]["generator"].lower()
                if problem == "neighborhood-sampling":
                    edges = row["ports"]["edges"]["value"]
                    assert len(edges) == request["parameters"]["fanouts"][0] and {x["edge_id"] for x in edges} == {ids[2], "parallel"}
                    assert all(x["seed"] == x["source"] == ids[2] and x["target"] == ids[0] for x in edges)
                else:
                    path = [ids[2], ids[0], ids[1]]
                    assert row["ports"]["walks"]["value"] == [path, [ids[1]], path]
                    assert row["result"]["lengths"] == [2, 0, 2]
                continue
            if dependency == "curipples":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["result"]["guarantee_met"] is False and row["result"]["rr_set_count"] > 0
                assert row["ports"]["vertices"]["value"] == row["result"]["seed_set"] == [ids[2]]
                assert row["ports"]["spread"]["value"] == row["result"]["expected_spread"] == 5
                assert row["diagnostics"]["gpu_walk_workers"] == 1 and not row["diagnostics"]["cpu_walk_workers"]
                assert row["diagnostics"]["holdout_sum"] == 80 and row["diagnostics"]["rr_set_bytes"] > 0
                continue
            if dependency == "gim":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["result"]["guarantee_met"] is False and row["result"]["rr_set_count"] > 0
                assert row["ports"]["vertices"]["value"] == row["result"]["seed_set"] == [ids[2]]
                assert row["ports"]["spread"]["value"] == row["result"]["expected_spread"] == 5
                assert row["diagnostics"]["spread_exact_for_selected_seeds"]
                assert row["result"]["seed_sets_evaluated"] == row["result"]["diffusion_states_evaluated"] == 1
                continue
            if dependency == "mbe-gpu-bitset":
                assert row["quality"] == "exact" and row["complete"]
                assert row["result"]["total_count"] == row["result"]["returned_count"] == 4
                groups = row["result"]["bicliques"]
                assert row["ports"]["bicliques"]["value"] == groups
                assert {(tuple(g["left_vertices"]), tuple(g["right_vertices"])) for g in groups} == {
                    (tuple(ids[:3]), (ids[3],)), (tuple(ids[:2]), tuple(ids[3:5])),
                    (tuple(ids[1:3]), (ids[3], ids[5])), ((ids[1],), tuple(ids[3:]))}
                continue
            if dependency == "ghypart":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["ports"]["partition"]["value"] == row["result"]["partition"]
                assert [r["vertex"] for r in row["result"]["partition"]] == ids
                blocks = [r["part"] for r in row["result"]["partition"]]
                assert [blocks.count(i) for i in range(2)] == row["result"]["part_weights"] == [4, 4]
                cost = sum(len({blocks[(i + j) % 8] for j in range(3)}) - 1 for i in range(8))
                assert row["diagnostics"]["reported_cut_net"] == row["result"]["objective_value"] == cost
                continue
            if dependency == "fastpartitioner":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["result"]["objective_value"] == 0 and row["result"]["part_weights"] == [3, 3]
                assert row["ports"]["partition"]["value"] == row["result"]["partition"]
                assert [r["vertex"] for r in row["result"]["partition"]] == ids
                assert [r["part"] for r in row["result"]["partition"]] == [0, 1, 0, 0, 1, 1]
                assert row["diagnostics"]["initial_cut_net"] == row["diagnostics"]["changed_vertices"] == 2
                continue
            if dependency == "bootcmatchg":
                assert row["quality"] == "approximate" and row["result"]["optimal"] is False
                assert row["result"]["matching_edges"] == [2] and row["result"]["total_weight"] == 7
                assert row["ports"]["edges"]["value"] == row["result"]["edges"]
                assert row["diagnostics"]["vertex_price_certificate_checked"]
                continue
            if dependency == "graphvite":
                assert row["quality"] == "learned_estimate"
                summary = row["result"]["training_summary"]
                assert summary["model"] == request["parameters"]["model"] and summary["batches"] == 3
                tables = []
                for name in ("embeddings", "context_embeddings"):
                    vectors = row["ports"][name]["value"]
                    assert [v["vertex"] for v in vectors] == ids and vectors == row["result"][name]
                    assert all(len(v["values"]) == 8 and all(map(math.isfinite, v["values"])) for v in vectors)
                    tables.append({v["vertex"]: v["values"] for v in vectors})
                assert tables[0] != tables[1] and any(any(v) for v in tables[1].values())
                terms = []
                for sample in summary["diagnostic_batch"]:
                    for v, sign in [(sample["positive"], 1)] + [(x, -1) for x in sample["negatives"]]:
                        score = sign * math.fsum(a * b for a, b in zip(tables[0][sample["vertex"]], tables[1][v]))
                        terms.append(-math.log(1 / (1 + math.exp(-score)) + 1e-15))
                assert len(terms) == 9 and math.isclose(sum(terms) / len(terms), summary["attained_sample_loss"], abs_tol=1e-12)
                continue
            if dependency in GPU_RESEARCH:
                ports = row["ports"]
                if problem in {"breadth-first-search", "single-source-shortest-paths"}:
                    assert {v["vertex"]: v["distance"] for v in ports["distances"]["value"]} == dict(zip(ids, (0, 1, 1)))
                elif problem == "max-flow-min-cut" and dependency == "wbpr":
                    limited = bool(request["parameters"]["vertex_capacities"])
                    expected = 1 if limited else 2
                    assert row["diagnostics"]["kernel_launches"] > 0
                    assert row["diagnostics"]["sink_excess"] == ports["value"]["value"] == expected
                    assert row["result"]["cut_capacity"] == expected
                    assert row["result"]["min_cut_vertices"] == ([ids[2]] if limited else [])
                    assert {f["edge"] for f in row["result"]["flow_assignment"]} == {0, 1, 2}
                    assert len(row["result"]["flow_assignment"]) == 6
                elif problem == "spanning-tree-forest":
                    assert row["result"]["total_weight"] == 2 and len(ports["edges"]["value"]) == 2
                    assert set(ports["vertices"]["value"]) == set(ids)
                elif problem == "k-core":
                    assert {v["vertex"]: v["core_number"] for v in ports["scores"]["value"]} == dict.fromkeys(ids, 2)
                    if dependency == "hornet":
                        assert row["diagnostics"]["removal_order_verified"] and row["diagnostics"]["support_verified"]
                    assert set(ports["vertices"]["value"]) == set(ids)
                elif problem in {"betweenness-centrality", "pagerank"}:
                    expected = 0 if problem == "betweenness-centrality" else 1 / 3
                    values = {v["vertex"]: v["score"] for v in ports["scores"]["value"]}
                    assert set(values) == set(ids) and all(abs(x - expected) < 1e-10 for x in values.values())
                elif problem == "graph-geolocation":
                    points = {v["vertex"]: v["location"] for v in ports["locations"]["value"]}
                    assert set(points) == set(ids) and abs(points[ids[2]]["longitude"] - 2) < 1e-5
                    assert abs(points[ids[2]]["latitude"]) < 1e-5
                elif problem == "connected-components":
                    assert [set(g["vertices"]) for g in ports["groups"]["value"]] == [set(ids)]
                elif problem == "personalized-pagerank":
                    scores = {v["vertex"]: v["score"] for v in ports["scores"]["value"]}
                    assert set(scores) == set(ids)
                    assert all(abs(scores[v] - expected) < 1e-5 for v, expected in zip(ids, (3/7, 2/7, 2/7)))
                    assert row["diagnostics"]["termination"] == "empty_frontier"
                elif problem == "triangle-counting":
                    assert ports["count"]["value"] == 1
                elif problem == "minimum-vertex-cover":
                    chosen = ports["vertices"]["value"]
                    assert set(chosen) < set(ids) and len(set(chosen)) == len(chosen) == 2
                    assert row["result"]["minimum_certified"] and row["result"]["size"] == 2
                    assert row["diagnostics"]["gpu_size_calls"] == 3
                    assert row["diagnostics"]["component_branching"] == (dependency == "component-mvc")
                    if row["parameters"]["mode"] == "decision":
                        assert row["result"]["exists"] is False
                elif problem == "maximal-independent-set":
                    if dependency in {"mg-mis", "galois-mis"}:
                        assert row["parameters"]["random_seed"] is None
                        assert row["result"]["maximal"] and not row["diagnostics"]["maximum_cardinality_claimed"]
                    assert len(ports["vertices"]["value"]) == 1 and ports["vertices"]["value"][0] in ids
                elif problem == "vertex-coloring":
                    colors = {v["vertex"]: v["color"] for v in ports["colors"]["value"]}
                    assert set(colors) == set(ids) and len(set(colors.values())) == 3
                else:
                    raise AssertionError(problem)
                continue
            if focused_method == "networkit-current-flow":
                scores = row["ports"]["scores"]["value"]
                expected = [1/3]*3 if request["parameters"]["normalized"] else [0, 2, 2, 0]
                assert [s["vertex"] for s in scores] == [v["id"] for v in request["graph"]["vertices"]]
                assert row["quality"] == "numerical" and row["ports"]["scores"]["complete"]
                bound = row["diagnostics"]["absolute_error_bound"]
                assert 0 <= bound <= 1e-6
                assert max(abs(s["score"] - x) for s, x in zip(scores, expected)) <= bound + 1e-14
                assert row["diagnostics"]["voltage_solves"] == len(expected) - 1
                continue
            elif focused_method == "networkit-kemeny":
                stat = row["ports"]["value"]["value"]
                expected = 4 / 3 if len(request["graph"]["edges"]) == 3 else 1.5
                diag = row["diagnostics"]
                assert diag["solver"] == "NetworKit::Lamg<CSRMatrix>::solve"
                assert diag["pair_count"] == 3 and diag["grounded_inverse_residual_inf"] < 1
                assert row["quality"] == "numerical" and stat == row["result"]["value"]
                assert 0 <= diag["absolute_error_bound"] <= 1e-6
                assert abs(stat - expected) <= diag["absolute_error_bound"] + 1e-14
                continue
            if focused_method == "networkit-sampled-betweenness":
                scores = row["ports"]["scores"]["value"]
                definition = row["result"]["score_definition"]
                sample = [ids.index(v) for v in definition["sampled_sources"]]
                k = request["parameters"]["sample_size"]
                assert len(sample) == len(set(sample)) == k
                assert [s["vertex"] for s in scores] == ids and row["complete"]
                assert row["quality"] == ("numerical" if k == 5 else "approximate")
                assert row["diagnostics"]["brandes_runs"] == 2
                assert row["diagnostics"]["max_arithmetic_error"] <= 1e-9
                for v, score in enumerate(scores):
                    # P5 has a unique path between every pair.
                    dep = sum(1 for s in sample for t in range(5) if min(s, t) < v < max(s, t))
                    raw = 2 * dep / (k - int(v in sample))
                    expected = raw / 6 if request["parameters"]["normalized"] else raw
                    assert abs(score["score"] - expected) <= 1e-12
            elif focused_method == "networkit-kadabra":
                scores = row["ports"]["scores"]["value"]
                assert [s["vertex"] for s in scores] == ids
                factor = 1 if request["parameters"]["normalized"] else 6
                error = max(abs(s["score"] / factor - i * (4 - i) / 6) for i, s in enumerate(scores))
                assert row["quality"] == "approximate" and error <= .01
                assert abs(row["diagnostics"]["max_normalized_absolute_error"] - error) < 1e-12
                assert row["diagnostics"]["sample_count_including_pilot"] > 0
                assert row["diagnostics"]["unique_shortest_paths_checked"]
            elif focused_method == "networkit-links":
                katz = request["parameters"]["scoring_measure"] == "katz_index"
                oracle = .75 if katz else .2
                pairs = row["ports"]["pairs"]["value"]
                assert row["result"]["pairs"] == pairs and row["result"]["candidate_count"] == 3
                assert {(v["source"], v["target"]) for v in pairs} == {
                    (ids[0], ids[1]), (ids[0], ids[2]), (ids[1], ids[2])}
                assert all(abs(v["score"] - oracle) < 1e-9 for v in pairs)
                assert row["complete"] and row["quality"] == "numerical"
                if katz:
                    assert row["diagnostics"]["walk_counts_verified"]
                else:
                    assert row["diagnostics"]["max_residual_over_restart"] <= 1e-9
            elif focused_method == "networkit-cut":
                opts = request["parameters"]
                if problem == "community-quality-metrics":
                    values = {m["metric"]: m["value"] for m in row["ports"]["metrics"]["value"]}
                    if opts["mode"] == "cut":
                        assert values == {"cut_size": 2, "conductance": 1}
                    else:
                        expected = {"edge_cut": 2, "ratio_cut": 3, "modularity": -2/9}
                        assert abs(values[opts["mode"]] - expected[opts["mode"]]) < 1e-12
                else:
                    graph = row["ports"]["graph"]["value"]
                    assert {v["id"] for v in graph["vertices"]} == set(range(opts["n"]))
                    if opts["model"] == "rmat":
                        assert len(graph["edges"]) == 128 and row["diagnostics"]["draws"] == 128
                        assert any(e["source"] == e["target"] for e in graph["edges"])
                    else:
                        groups = row["ports"]["groups"]["value"]
                        assert len(groups) >= 2 and graph["edges"]
                        assert sorted(v for g in groups for v in g["vertices"]) == list(range(opts["n"]))
            elif focused_method == "networkit-methods":
                options = request["parameters"]
                if problem == "community-detection":
                    solver = "PLM" if options["method"] == "louvain" else "ParallelLeiden"
                    assert row["diagnostics"]["solver"] == "NetworKit::" + solver
                    groups = row["ports"]["groups"]["value"]
                    assert len(groups) == 1 and set(groups[0]["vertices"]) == set(ids)
                    assert row["result"]["quality_score"] == 0 and not row["result"]["optimal"]
                elif problem == "group-centrality":
                    assert row["ports"]["vertices"]["value"] == [ids[1]]
                    assert row["ports"]["value"]["value"] == 1
                elif options["mode"] == "histogram":
                    assert row["ports"]["rows"]["value"] == [
                        {"degree": k, "count": c} for k, c in enumerate([0, 2, 1])]
                else:
                    assert row["ports"]["rows"]["value"] == [
                        {"source_degree": u, "target_degree": v, "count": 2 if u != v else 0}
                        for u in (1, 2) for v in (1, 2)]
            elif focused_method == "top-closeness":
                assert row["result"]["score_definition"]["algorithm"] == "NetworKit::TopCloseness"
                assert row["ports"]["scores"]["value"] == [{"vertex": 0, "score": 1.0}]
            elif problem == "graph-isomorphism-canonical-labeling":
                if focused_method == "traces":
                    assert row["diagnostics"]["canonical_namespace"] == "nauty-2.9.3-traces-v1"
                assert row["result"]["isomorphic"] and len(row["result"]["mapping"]) == 3
                assert {r["source"] for r in row["result"]["mapping"]} == set(ids)
                assert {r["target"] for r in row["result"]["mapping"]} == set(ids)
            elif problem == "frequent-subgraphs":
                assert row["result"]["frequent_pattern_count"] == 1
                assert row["result"]["patterns"][0]["supporting_graph_ids"] == ["installed-networkit"]
            elif focused_method in graph_indexes:
                rows_out = row["ports"]["neighbors"]["value"]
                positions = {v: i for i, v in enumerate(ids)}
                assert len(rows_out) == len(ids) and {r["vertex"] for r in rows_out} == set(ids)
                metadata = row["result"]["search_metadata"]
                if focused_method == "nn-descent":
                    assert metadata["algorithm"] == "cuVS NN-Descent"
                    assert metadata["graph_construction_device"] == "gpu"
                else:
                    assert metadata["query_device"] == ("cpu" if request["backend"] == "cuvs-hnsw" else "gpu")
                for r in rows_out:
                    assert len(r["neighbors"]) == 1 and r["neighbors"][0] != r["vertex"]
                    delta = positions[r["neighbors"][0]] - positions[r["vertex"]]
                    assert r["distances"] == [float(delta * delta)]
                assert sum(r["distances"] == [1.] for r in rows_out) >= 0.8 * len(ids)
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
            elif problem in {"quasi-cliques", "maximal-cliques"}:
                if request["backend"] in {"gthinker-mce", "quickplus"}:
                    assert row["diagnostics"]["memberships_verified"]
                    if request["backend"] == "quickplus":
                        assert row["diagnostics"]["gpu_results"] > 0
                        assert not row["diagnostics"]["cpu_results"]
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
        if dependency == "axoncuda":
            assert trace_text.count('execve("' + str(initializer) + '"') == 1
            assert "/bin/sh" not in trace_text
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
        if focused_method == "fork-enumeration":
            directory = prefix / "share/graphmine/licenses/cugraph-gthinker"
            lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
            assert lock["commit"] == json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin
            assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
            core = next(line.split("=>")[1].split()[0] for line in worker_linkage.splitlines()
                        if "libcugraph.so" in line and "=>" in line)
            assert sha(core) == lock["libcugraph_sha256"]
    if dependency == "metis":
        notices = ["metis/LICENSE", "gklib/LICENSE.txt"]
    if dependency == "faiss":
        notices = ["faiss/LICENSE"]
    if dependency == "faiss-gpu":
        notices = ["faiss-gpu/LICENSE"] + ["faiss-gpu/" + x + "/LICENSE" for x in
            ("libcuvs", "libraft", "librmm", "libkvikio", "rapids_logger")]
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
    if dependency == "graphblast":
        directory = prefix / "share/graphmine/licenses/graphblast"
        receipt = json.loads((directory / "graphmine-worker-graphblast.build.json").read_text())
        assert receipt["worker_sha256"] == sha(worker) and len(receipt["notices"]) == 5
        for name, digest in receipt["notices"].items():
            assert sha(directory / name) == digest
        notices = ["graphblast/PROVENANCE.json", "graphblast/SOURCE_LOCK.json"]
        for name in notices:
            assert sha(directory / Path(name).name) == receipt["inputs"][Path(name).name]
    if dependency == "gunrock-legacy":
        directory = prefix / "share/graphmine/licenses/gunrock-legacy"
        notices = ["gunrock-legacy/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json",
                                                         "JSON-SPIRIT-LICENSE.txt", "NOTICES.json")]
        receipt = json.loads((directory / "graphmine-worker-gunrock-legacy.build.json").read_text())
        assert receipt["worker_sha256"] == sha(worker)
        for name, digest in receipt["notices"].items():
            assert sha(directory / name) == digest
        for name in ("PROVENANCE.json", "SOURCE_LOCK.json"):
            assert sha(directory / name) == receipt["inputs"][name]
        meta = json.loads((directory / "PROVENANCE.json").read_text())
        assert meta["cc"]["commit"] == pins["connected-components"] and meta["salsa"]["commit"] == pins["salsa"]
    if dependency == "ripples":
        directory = prefix / "share/graphmine/licenses/ripples"
        notices = ["ripples/" + name for name in ("LICENSE.rst", "PROVENANCE.json", "SOURCE_LOCK.json",
                   "trng4/COPYING", "fmt/LICENSE.rst", "CLI11/LICENSE", "spdlog/LICENSE", "json/LICENSE.MIT")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["source_commit"] == pin and proof["license"] == "LicenseRef-Ripples"
        assert sha(directory / "LICENSE.rst") == lock["upstream/LICENSE.rst"]
        assert "upstream/include/ripples/tim.h" in lock
    if dependency in {"gbbs-parhac", "parhac"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json", "LICENSE-ParlayLib")]
        assert proof["commit"] == lock["commit"] == pin
        assert sha(directory / "SOURCE_LOCK.json") == proof["source_lock_sha256"]
        assert sha(directory / "LICENSE-ParlayLib") == lock["files"]["parlaylib/LICENSE"]
        if dependency == "gbbs-parhac":
            assert sha(directory / "LICENSE") == lock["files"]["upstream/LICENSE"]
            assert sha(directory / "LICENSE-PAM") == lock["files"]["PAM/copyright"]
            assert sha(directory / "pam-call-compatibility.patch") == lock["patch_sha256"]
        else:
            assert sha(directory / "NOTICE.txt") == proof["notice_sha256"]
    if dependency == "ligra-luby":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = [dependency + "/" + name for name in ("LICENSE", "NOTICE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        assert proof["commit"] == lock["commit"] == pin and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert sha(directory / "NOTICE") == lock["notice_sha256"] and "apps/Luby.C" in lock["files"]
        assert proof["worker"] == worker.name and proof["source_changes"] is False
    if dependency in {"gapbs-bc", "gapbs-generate"}:
        directory = prefix / "share/graphmine/licenses/gapbs"
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = ["gapbs/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        assert proof["commit"] == pin and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        if dependency == "gapbs-bc":
            assert proof["betweenness"]["worker"] == worker.name and "src/bc.cc" in lock["files"]
        else:
            assert proof["generators"]["worker"] == worker.name and "src/generator.h" in lock["files"]
    if dependency == "gbbs-ktruss":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", "LICENSE-ParlayLib")]
        assert lock["commit"] == pin and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert sha(directory / "LICENSE-ParlayLib") == lock["parlay_files"]["LICENSE"]
        assert lock["parlay_commit"] == "ab75a97531c665a20f600480ddad12f231c22482"
    if dependency == "matchbox-suitor":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        assert proof["commit"] == lock["commit"] == pin and proof["license"] == "GPL-2.0-or-later"
        assert sha(directory / "SOURCE_LOCK.json") == proof["source_lock_sha256"]
        assert sha(directory / "GPL-2") == lock["gpl_sha256"]
        notices = [dependency + "/" + name for name in
                   ("GPL-2", "PROVENANCE.json", "SOURCE_LOCK.json", "source/BUILD.md")]
        for name, digest in lock["files"].items():
            assert sha(directory / "source" / name) == digest
        for name, digest in lock["adapter_headers"].items():
            assert sha(directory / "source/matchbox_suitor" / name) == digest
        for name in ("matchbox_suitor_worker.cpp", "matchbox_suitor_protocol.hpp", "suitor_protocol.hpp"):
            assert (directory / "source" / name).is_file()
    if dependency == "suitor":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = [dependency + "/" + name for name in
                   ("LICENSE.md", "PROVENANCE.json", "SOURCE_LOCK.json", "README.md", "release-arrays.patch")]
        assert proof["commit"] == pin and sha(directory / "release-arrays.patch") == lock["patch"]
        for name in ("LICENSE.md", "README.md"):
            assert sha(directory / name) == lock["files"][name]
    if dependency == "arb-nucleus":
        directory = prefix / "share/graphmine/licenses/arb-nucleus"
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", "LICENSE-ParlayLib")]
        assert lock["commit"] == pin and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert sha(directory / "LICENSE-ParlayLib") == lock["parlay_files"]["LICENSE"]
        assert lock["parlay_commit"] == "40bb32c9d5335ed1d5d724cd36024c9d7fcbb59f"
    if dependency == "peregrine":
        directory = prefix / "share/graphmine/licenses/peregrine"
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        notices = ["peregrine/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json",
                                                     "COPYING", "COPYING.LESSER", "LICENSE.txt")]
        assert lock["source_commit"] == pin
        for name in ("LICENSE", "core/bliss-0.73/COPYING", "core/bliss-0.73/COPYING.LESSER"):
            assert sha(directory / Path(name).name) == lock["files"][name]
        assert sha(directory / "LICENSE.txt") == lock["tbb_headers"]["LICENSE.txt"]
    if dependency == "ppscan":
        directory = prefix / "share/graphmine/licenses/ppscan"
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        notices = ["ppscan/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", *lock["notices"])]
        assert lock["source_commit"] == pin
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        for name, record in lock["notices"].items():
            assert sha(directory / name) == record["sha256"]
    if dependency == "gorder":
        directory = prefix / "share/graphmine/licenses/gorder"
        notices = ["gorder/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert lock["source_commit"] == pin
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
    if dependency == "snap":
        directory = prefix / "share/graphmine/licenses/snap"
        notices = ["snap/" + name for name in ("License.txt", "PROVENANCE.json", "SOURCE_LOCK.json")]
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert lock["source_commit"] == pin
        assert sha(directory / "License.txt") == lock["files"]["License.txt"]
    if dependency == "flowcutter":
        directory = prefix / "share/graphmine/licenses/flowcutter"
        notices = ["flowcutter/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert lock["source_commit"] == pin
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
    if dependency == "planarity-suite":
        directory = prefix / "share/graphmine/licenses/planarity-suite"
        notices = ["planarity-suite/" + name for name in ("LICENSE.TXT", "PROVENANCE.json", "SOURCE_LOCK.json")]
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert lock["source_commit"] == pin
        assert sha(directory / "LICENSE.TXT") == lock["files"]["LICENSE.TXT"]
    if dependency == "gbbs":
        notices = ["GBBS-MIT.txt", "ParlayLib-MIT.txt"]
        lock = json.loads((prefix / "share/graphmine/dependency-builds/gbbs-sources.json").read_text())
        assert lock["source_commit"] == pin
        assert lock["parlaylib_commit"] == "352f5367a6b3bd2f0c6f05882cdd02e978e349ea"
        assert "upstream/benchmarks/Spanner/MPXV15/Spanner.h" in lock["files"]
        for name, tree in zip(notices, ["upstream", "parlaylib"]):
            assert sha(prefix / "share/graphmine/licenses" / name) == lock["files"][tree + "/LICENSE"]
    if dependency == "gpugraphlayout":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "BARNES-HUT-NOTICE.txt", "PROVENANCE.json", "SOURCE_LOCK.json", "headless.patch")]
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE") == lock["files"]["COPYING"]
        assert sha(directory / "headless.patch") == lock["patch_sha256"]
        assert "academic, research, experimental" in (directory / "BARNES-HUT-NOTICE.txt").read_text()
    if dependency in {"component-mvc", "parallel-mvc"}:
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json")]
        directory = prefix / "share/graphmine/licenses" / dependency
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        if dependency == "component-mvc":
            notices.append(dependency + "/LICENSE")
            assert proof["license"] == "MIT" and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        else:
            assert proof["license"] == "NOASSERTION" and not proof["license_file"]
    if dependency == "topogpu":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", "CITATION.cff",
                    "THIRD_PARTY_LICENSES.md", "CTPL_LICENSE")]
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "MIT"
        for name in proof["license_files"]:
            assert sha(directory / Path(name).name) == lock["files"][name]
    if dependency == "matchmaker2":
        directory = prefix / "share/graphmine/licenses" / dependency
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        notices = [dependency + "/" + name for name in
                   ("LICENSE.txt", "PROVENANCE.json", "SOURCE_LOCK.json", "README.txt", "GPL-3")]
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "GPL-3.0-or-later"
        assert sha(directory / "GPL-3") == lock["gpl_text"]
        for name in ("LICENSE.txt", "README.txt"):
            assert sha(directory / name) == lock["files"][name]
    if dependency == "wbpr":
        directory = prefix / "share/graphmine/licenses/wbpr"
        notices = ["wbpr/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "GPL-3.0-only"
        assert sha(directory / "LICENSE") == lock["files"]["maxflow-cuda/LICENSE"]
    if dependency in {"galois-mis", "galois-mst"}:
        directory = prefix / "share/graphmine/licenses/galois"
        notices = ["galois/" + name for name in ("LICENSE.txt", "COPYRIGHT", "PROVENANCE.json", "SOURCE_LOCK.json",
                                                 "LICENSE.md", "Apache-2.0.txt", "gbar.cuh", "cuda_launch_config.hpp",
                                                 "cutil_subset.h", "launch.cmake")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "BSD-3-Clause"
        for name in ("LICENSE.txt", "COPYRIGHT", "libgpu/include/gbar.cuh", "libgpu/include/cuda_launch_config.hpp",
                     "libgpu/include/cutil_subset.h"):
            assert sha(directory / Path(name).name) == lock["files"][name]
        assert sha(directory / "LICENSE.md") == lock["moderngpu"]["files"]["LICENSE.md"]
        assert sha(directory / "Apache-2.0.txt") == lock["apache_sha256"]
    if dependency == "mg-mis":
        notices = [dependency + "/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        directory = prefix / "share/graphmine/licenses" / dependency
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "BSD-3-Clause"
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
    if dependency in {"ecl-cc", "ecl-mis"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE", "ECLgraph-LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        assert json.loads((directory / "PROVENANCE.json").read_text())["source_sha256"] == pin
        assert pin in json.loads((directory / "SOURCE_LOCK.json").read_text())["files"].values()
        if dependency == "ecl-mis":
            assert "PATENT RIGHTS" in (directory / "LICENSE").read_text()
    if dependency in {"cuda-floyd-warshall", "graphminer", "graphminer-fsm", "pangolin-fsm", "ligra-bfs", "ligra-components", "graphbplus", "ecl-sgb"}:
        provider = "ligra" if dependency in {"ligra-bfs", "ligra-components"} else dependency
        if dependency in {"graphminer-fsm", "pangolin-fsm"}:
            provider = "graphminer"
        directory = prefix / "share/graphmine/licenses" / provider
        notices = [provider + "/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        assert json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin
        assert sha(directory / "LICENSE") == json.loads((directory / "SOURCE_LOCK.json").read_text())["files"]["LICENSE"]
    if dependency == "fast-bcc-on-gpus":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("NOTICE.txt", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert proof["license_file"] is None and proof["license_note"] in (directory / "NOTICE.txt").read_text()
        assert all(lock["files"][p] == digest for p, digest in proof["entrypoint_sha256"].items())
    if dependency == "hyperblocker":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in
                   ("PROVENANCE.json", "SOURCE_LOCK.json", "NOTICE.txt", "LICENSE-yaml-cpp")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["archive_sha256"] == lock["archive_sha256"]
        assert proof["license"] == "LicenseRef-No-Redistribution-Grant" and pin in (directory / "NOTICE.txt").read_text()
        assert lock["yaml_commit"] == proof["yaml_cpp"]["commit"]
        assert sha(directory / "LICENSE-yaml-cpp") == lock["yaml_files"]["LICENSE"]
    if dependency in {"egsm", "sgmgpu", "dygrass"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json", "LICENSE")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["archive_sha256"] == lock["archive_sha256"]
        assert proof["license"] == "MIT" and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        if dependency == "sgmgpu":
            name = "graphmine-worker-sgmgpu.build.json"
            receipt = json.loads((directory / name).read_text())
            assert sha(worker) == receipt["worker_sha256"]
            assert set(receipt["notices"]) == set(lock["notices"]) | {"CUDA-EULA.txt"}
            assert all(sha(directory / n) == digest for n, digest in receipt["notices"].items())
            notices += [dependency + "/" + n for n in [name, *receipt["notices"]] if n != "LICENSE"]
    if dependency == "vlsi-steiner":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["archive_sha256"] == lock["archive_sha256"]
        assert proof["license"] == "LicenseRef-No-Redistribution-Grant" and proof["license_file"] is None
    if dependency == "gpusteiner":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "IIIT-H-NOTICES.txt", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert (directory / "IIIT-H-NOTICES.txt").read_text().count("educational purpose") == 3
    if dependency == "axoncuda":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert proof["initializer"]["version"] == "1.7.1"
        for entry in [proof["initializer"], *proof["initializer"]["dependencies"]]:
            notice = "mt-kahypar/" + entry["license_path"]
            assert sha(directory.parent / notice) == entry["license_sha256"]
            notices.append(notice)
    if dependency in {"skywalker", "nextdoor", "c-saw"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and proof["license"] == "NOASSERTION"
        expected = (("src/offline_sample.cu", "src/offline_walk.cu", "include/alias_table_new.cuh")
                    if dependency == "skywalker" else
                    ("src/nextdoor.cu", "src/apps/khop/khop.cu", "src/apps/randomwalks/randomWalks.cu"))
        if dependency == "c-saw":
            expected = ("non-stream/functions.cuh", "non-stream/api.cuh", "non-stream/sample_class.cuh")
            assert sha(directory / "descriptors.patch") == proof["patches"][0]["sha256"]
            notices.append("c-saw/descriptors.patch")
        assert all(name in lock["files"] for name in expected)
    if dependency == "curipples":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE.rst", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE.rst") == lock["files"]["LICENSE.rst"]
        assert sha(directory.parent / "ripples/SOURCE_LOCK.json") == lock["dependency_lock_sha256"]
        notices += ["ripples/" + name for name in ("trng4/COPYING", "fmt/LICENSE.rst", "CLI11/LICENSE",
                                                    "spdlog/LICENSE", "json/LICENSE.MIT", "SOURCE_LOCK.json")]
    if dependency == "gim":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", "cuda12.patch")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert sha(directory / "cuda12.patch") == proof["patches"][0]["sha256"] == lock["patch_sha256"]
        for name, digest in lock["files"].items():
            assert sha(directory / ("" if name == "LICENSE" else "source") / name) == digest
    if dependency in {"ghypart", "mbe-gpu-bitset"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert proof["license"] == "NOASSERTION" and proof["license_file"] is None
    if dependency == "fastpartitioner":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
    if dependency == "bootcmatchg":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in ("LICENSE.txt", "PROVENANCE.json", "SOURCE_LOCK.json")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE.txt") == lock["files"]["LICENSE.txt"]
    if dependency == "graphvite":
        directory = prefix / "share/graphmine/licenses" / dependency
        notices = [dependency + "/" + name for name in
                   ("LICENSE", "GLOG-COPYING", "PROVENANCE.json", "SOURCE_LOCK.json", "standalone.patch")]
        proof = json.loads((directory / "PROVENANCE.json").read_text())
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert proof["commit"] == pin == lock["commit"] and sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert sha(directory / "GLOG-COPYING") == lock["glog"]["notice_sha256"]
        assert sha(directory / "standalone.patch") == lock["patch_sha256"]
    if dependency in {"hornet", "nvgraph", "hornet-ktruss", "gunrock-gtf", "gunrock-hits"}:
        directory = prefix / "share/graphmine/licenses" / dependency
        receipt = json.loads((directory / f"graphmine-worker-{dependency}.build.json").read_text())
        notices = [dependency + "/" + name for name in ("PROVENANCE.json", "SOURCE_LOCK.json", *receipt["notices"])]
        if dependency == "nvgraph":
            assert set(receipt["cublas"]) == {"libcublas.so.12", "libcublasLt.so.12"}
            for name, info in receipt["cublas"].items():
                lib = next(Path(line.split()[2]).resolve() for line in worker_linkage.splitlines()
                           if line.strip().startswith(name + " => /"))
                assert lib.name == info["version"] and sha(lib) == info["sha256"]
        assert receipt["worker_sha256"] == sha(worker)
        assert json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin
        for name in ("PROVENANCE.json", "SOURCE_LOCK.json"):
            assert sha(directory / name) == receipt["inputs"][name]
        for name, digest in receipt["notices"].items():
            assert sha(directory / name) == digest
    if dependency == "gardenia":
        notices = ["gardenia/" + name for name in ("LICENSE", "PROVENANCE.json", "SOURCE_LOCK.json", "Apache-2.0.txt", "diagnostic-return.patch")]
        directory = prefix / "share/graphmine/licenses/gardenia"
        lock = json.loads((directory / "SOURCE_LOCK.json").read_text())
        assert json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin == lock["commit"]
        assert sha(directory / "LICENSE") == lock["files"]["LICENSE"]
        assert sha(directory / "Apache-2.0.txt") == lock["apache_license_sha256"]
        assert sha(directory / "diagnostic-return.patch") == lock["patch_sha256"]
    if dependency == "gunrock":
        notices = ["gunrock/LICENSE", "gunrock/PROVENANCE.json", "gunrock/SOURCE_LOCK.json"]
        directory = prefix / "share/graphmine/licenses/gunrock"
        assert json.loads((directory / "PROVENANCE.json").read_text())["commit"] == pin
        assert sha(directory / "LICENSE") == json.loads((directory / "SOURCE_LOCK.json").read_text())["files"]["LICENSE"]
    if dependency == "ortools":
        directory = prefix / "share/graphmine/licenses/ortools"
        notices = ["ortools/LICENSE", "ortools/PROVENANCE.json", "ortools/SOURCE_LOCK.json"]
        receipt = json.loads((directory / "graphmine-worker-ortools.build.json").read_text())
        meta = json.loads((directory / "PROVENANCE.json").read_text())
        assert meta["commit"] == receipt["inputs"]["commit"] == pin
        assert receipt["worker_sha256"] == sha(worker)
        assert sha(directory / "LICENSE") == json.loads((directory / "SOURCE_LOCK.json").read_text())["files"]["LICENSE"]
        for name, item in meta["support_notices"].items():
            assert sha(directory / "dependencies" / (name + ".txt")) == item["sha256"]
        for name, digest in receipt["libraries"].items():
            library_path = worker.parent / "ortools-libs" / name
            assert f"{name} => {library_path} " in worker_linkage and sha(library_path) == digest
    for relative in notices:
        assert (prefix / "share/graphmine/licenses" / relative).is_file()
    report = {"focused_method": focused_method, "scope": (
                  "Installed C++17 consumer, native " if cpp_only
                  else "Installed C and C++17 targets, native ") + dependency + " profiles",
              "passed_calls": sum(r["requests"] for r in runs), "binaries": before,
              "installed_workers_observed_in_execve": True, "binaries_unchanged": True,
              "validator_sha256": sha(__file__), "runs": runs}
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed_calls": report["passed_calls"], "report": str(output / "summary.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dependency", choices=["networkit", "ligra-components", "ripples", "gbbs-parhac", "parhac", "topogpu", "matchmaker2", "gapbs-bc", "gapbs-generate", "gbbs-ktruss", "ligra-luby", "suitor", "matchbox-suitor", "arb-nucleus", "peregrine", "ppscan", "gorder", "snap", "flowcutter", "planarity-suite", "gbbs", "ligra-bfs", *sorted(GPU_RESEARCH), "ortools", "faiss-gpu", "lagraph", "cugraph-gthinker", "metis", "faiss", "nauty", "gbolt", "infomap", "cuvs", "kamis", "mt-kahypar", "kahypar"], default="networkit")
    parser.add_argument("--focused-method", choices=["seeded-gpu", "networkit-current-flow", "networkit-sampled-betweenness", "networkit-kemeny", "networkit-kadabra", "networkit-links", "networkit-cut", "networkit-methods", "fork-enumeration", "top-closeness", "traces", "cuvs-graphs", "faiss-graphs", "nn-descent"])
    args = parser.parse_args()
    validate(args.prefix, args.output, args.dependency, args.focused_method)
