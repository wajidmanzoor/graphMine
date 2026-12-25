"""Build-time inputs to the shared runtime catalog (no optional dependencies)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/graphmine"))
from graphmine.catalog import merge_catalogs, quality, read_json  # noqa: E402


def native_sources():
    names = subprocess.check_output([
        "git", "ls-files", "--cached", "--others", "--exclude-standard",
        "library/runtime", "library/include", "library/src", "library/cmake", "library/CMakeLists.txt",
        "library/third_party/cugraph/CYCLES.json", "library/third_party/cugraph/cycle_renumber.cu",
        "library/third_party/cugraph/PROVENANCE.json", "library/third_party/cugraph-gthinker/PROVENANCE.json",
        "library/third_party/cugraph-gthinker/SOURCE_LOCK.json",
        "library/third_party/networkit/PROVENANCE.json",
        "library/third_party/cuda-floyd-warshall", "problems/_sources/apsp_blocked_lic-c21f114eb4da/lib",
        "problems/_sources/apsp_blocked_lic-c21f114eb4da/LICENSE",
        "library/third_party/planarity-suite",
        "library/third_party/flowcutter",
        "library/third_party/snap",
        "library/third_party/ripples", "library/third_party/curipples",
        *("problems/_sources/curipples-82b20dc261ea/" + name for name in
          ("src/gpu", "include", "CMakeLists.txt", "tools/imm.cc", "LICENSE.rst", "README.rst")),
        "library/third_party/component-mvc", "problems/_sources/mvc_components-9adba41659d3",
        "library/third_party/parallel-mvc",
        "library/third_party/vlsi-steiner",
        "library/third_party/sgmgpu",
        "library/third_party/gapbs",
        "library/third_party/hyperblocker",
        "library/third_party/dygrass", "problems/_sources/dygrass.json",
        *("problems/_sources/dygrass-3a69c8b45bf0/" + name for name in
          ("LICENSE", "README.md", "dynamic_update/README.md", "dynamic_update/main.cu",
           "dynamic_update/functions.cpp", "dynamic_update/functions.h", "dynamic_update/gpu_graph.cuh",
           "dynamic_update/header.h", "dynamic_update/herror.h")),
        "library/third_party/egsm",
        "library/third_party/wbpr",
        "library/third_party/galois", "problems/_sources/galois-b67f94206a8c",
        "library/third_party/mg-mis", "problems/_sources/mg_mis-db7fb2355ac6",
        "library/third_party/c-saw", "problems/_sources/csaw-d91ff3ac896a/README.md",
        *("problems/_sources/csaw-d91ff3ac896a/non-stream/" + name for name in
          ("api.cuh", "functions.cuh", "gpu_graph.cuh", "graph.h", "graph.hpp", "header.h", "herror.h",
           "sample_class.cuh", "sampler.cuh", "util.h", "wtime.h", "main.cu")),
        "library/third_party/nextdoor", "problems/_sources/nextdoor-dcbc46d60bb9/src",
        "problems/_sources/nextdoor-dcbc46d60bb9/README.md", "problems/_sources/nextdoor-dcbc46d60bb9/.gitmodules",
        "library/third_party/skywalker",
        *("problems/_sources/skywalker-b12bb95d01c5/" + name for name in
          ("include", "src/api/bias_static.cu", "src/offline_walk.cu", "src/offline_sample.cu", ".gitmodules", "README.md")),
        "library/third_party/gim", "problems/_sources/gim-d84b81a47606",
        "library/third_party/mbe-gpu-bitset",
        "library/third_party/axoncuda",
        *("problems/_sources/axon_cuda-48bf283f7a37/" + name for name in
          ("makefile", "sources", "includes", "headers", "kernels", "LICENSE", "README.md")),
        "library/third_party/ghypart",
        *("problems/_sources/ghypart-97b517195c16/" + name for name in
          ("main.cu", "include", "utility", "use_uvm_impl", "kernels", "no_uvm_impl/use_no_uvm.cuh", "README.md")),
        "library/third_party/fastpartitioner",
        *("problems/_sources/fastpartitioner-6697fcbe5bd9/" + name for name in
          ("CN/gpu_partition.cu", "README.md", "LICENSE")),
        "library/third_party/bootcmatchg",
        *("problems/_sources/bootcmatch-e4636be91890/" + name for name in
          ("src/AMG/suitor.cu", "src/matrix/vector.cu", "src/utility/utils.h", "src/utility/setting.h",
           "src/matrix/CSR.h", "src/AMG/matching.cu", "README.md", "LICENSE.txt")),
        "library/third_party/gorder",
        "library/third_party/ppscan",
        "library/third_party/peregrine",
        "library/third_party/suitor", "library/third_party/matchbox-suitor",
        "library/third_party/arb-nucleus",
        "library/third_party/gbbs-parhac", "library/third_party/parhac",
        "library/third_party/gbbs-ktruss",
        "library/third_party/graphvite", "problems/_sources/graphvite-5aad6dcc5e63/include",
        "problems/_sources/graphvite-5aad6dcc5e63/LICENSE",
        "library/third_party/gpusteiner",
        *("problems/_sources/gpu_steiner-61e2c94def74/" + name for name in
          ("CUDAMST.cu", "CUDAMST.h", "CUDAMST_kernel.cu", "gpuSteiner6-oddAgainWithKtimer2Sh3.cu",
           "LICENSE", "README.md", "Makefile")),
        "library/third_party/fast-bcc-on-gpus", "problems/_sources/fast_bcc-147db5965350/gpu/with_filter",
        "problems/_sources/fast_bcc-147db5965350/README.md",
        "library/third_party/nvgraph", "problems/_sources/nvgraph-1ea93b51387b",
        "library/third_party/gpugraphlayout", "problems/_sources/gpu_layout-9da3af0b7ae7/src",
        "problems/_sources/gpu_layout-9da3af0b7ae7/COPYING",
        "library/third_party/gbbs",
        "library/third_party/graphbplus", "library/third_party/ecl-sgb",
        "problems/_sources/graphbplus-85dc76604835/graphBplus_02.cu", "problems/_sources/graphbplus-85dc76604835/LICENSE",
        "problems/_sources/ecl_sgb-230b2e8b7e82/src/ECL-SGB.cu", "problems/_sources/ecl_sgb-230b2e8b7e82/LICENSE",
        "library/third_party/ecl-cc", "library/third_party/ecl-mis", "problems/_sources/ecl_mis-1.3",
        "library/third_party/ligra", "library/third_party/graphminer",
        *(f"problems/_sources/graphminer-2a76e3f612e4/{name}" for name in
          ("LICENSE", "include", "src/common/graph.cc", "src/common/VertexSet.cc",
           "src/motif/gpu_kernels", "src/pangolin/motif/base.cu", "src/pangolin/motif/motif.h",
           "src/fsm/gpu_base.cu", "src/pangolin/fsm/base.cu", "src/pangolin/fsm/fsm.h")),
        "library/third_party/hornet-ktruss",
        "library/third_party/hornet", *["problems/_sources/hornet-2441ccabd44a/" + part for part in
            ("LICENSE", "hornet", "xlib", "hornetsnest", "primitives", "externals")],
        "library/third_party/gardenia", "problems/_sources/gardenia-5894df11cf47",
        "library/third_party/ortools", "problems/_sources/ortools-8dc64bbc69a7",
        "library/third_party/gunrock-hits",
        *("problems/_sources/gunrock_legacy-386d04450b9a/" + name for name in
          read_json(ROOT / "library/third_party/gunrock-hits/SOURCE_LOCK.json")["files"]),
        "library/third_party/gunrock-gtf",
        *("problems/_sources/gunrock_legacy-386d04450b9a/" + name for name in
          read_json(ROOT / "library/third_party/gunrock-gtf/SOURCE_LOCK.json")["files"]),
        "library/third_party/gunrock-legacy", "problems/_sources/gunrock-0c9a96dd64dd",
        "problems/_sources/gunrock_legacy-386d04450b9a/gunrock/app/cc",
        "problems/_sources/gunrock_legacy-386d04450b9a/LICENSE.TXT",
        "library/third_party/gunrock", "problems/_sources/gunrock-748f79e66cc2/include",
        "problems/_sources/gunrock-748f79e66cc2/LICENSE",
        "library/third_party/graphblast", "problems/_sources/graphblast-f56f9677276c/graphblas",
        "problems/_sources/graphblast-f56f9677276c/LICENSE",
        "library/third_party/infomap/PROVENANCE.json",
        "library/third_party/kahypar/PROVENANCE.json",
        "library/third_party/mt-kahypar/PROVENANCE.json",
        "library/third_party/metis/PROVENANCE.json", "library/third_party/gklib/PROVENANCE.json",
        "library/third_party/lagraph/PROVENANCE.json", "library/third_party/graphblas/PROVENANCE.json",
        "library/third_party/lemon/PROVENANCE.json", "library/third_party/lemon/SOURCE_LOCK.json",
        "library/third_party/lemon/upstream",
        "library/third_party/boost_graph/PROVENANCE.json", "library/third_party/boost_graph/SOURCE_LOCK.json",
        "library/third_party/boost_graph/upstream",
        "catalog/family.json", "catalog/problems.json", "catalog/topics.json",
        "tools/generate_families.py", "tools/validate_families.py", "tools/family_catalog.py",
    ], cwd=ROOT, text=True).splitlines()
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in sorted(set(names)) if (ROOT / name).is_file()}


def enrich_native(native):
    records = read_json(ROOT / "catalog/backend_registry.json")
    providers = {(p["id"], b["id"]): b for p in records["problems"] for b in p["backends"]}
    artifacts = read_json(ROOT / "catalog/artifact_sources.json")["artifacts"]
    by_commit = {a["code_commit"]: a for a in artifacts if a.get("code_commit")}
    for card in native["problems"]:
        for backend in card["backends"]:
            bid = backend["id"]
            record = providers.get((card["id"], bid), {})
            revision = record.get("source_commit")
            commit = revision if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision) else None
            if revision and commit is None:
                matches = {value for value in by_commit if value.startswith(revision)
                           and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value)}
                if len(matches) == 1:
                    commit = matches.pop()
            artifact = by_commit.get(commit, {})
            upstream = artifact.get("code_url") or ("GraphMine" if bid == "cpp" else bid)
            # Preserve existing declarations; an absent license is not inferred
            # from the repository name or a proposed extension dependency pin.
            # Exact is the default native problem label. A separately
            # registered approximate solver must retain its own guarantee.
            profile_quality = card["quality"]
            if profile_quality == "exact" and record.get("quality") == "approximate":
                profile_quality = record["quality"]
            backend.update(runtime="native", language=record.get("language", backend.get("language", "C++" if backend["device"] == "cpu" else "CUDA/C++")),
                           library=record.get("library", "graphmine-native" if bid == "cpp" else bid),
                           quality=record.get("quality", quality(card["id"], card["quality"], bid)),
                           license=record.get("license", "NOASSERTION"),
                           source=record.get("source", upstream), source_commit=commit,
                           limits={"profile_quality": profile_quality,
                                   "evidence_status": "requires_matching_validation_report",
                                   **record.get("limits", {})})
            if card["id"] == "knowledge-graph-embedding" and bid == "cpp":
                backend["limits"].setdefault("parameters", {}).update(
                    model={"choices": ["distmult"]},
                    training_parameters={"json_schema": card["parameters"]["training_parameters"]["json_schema"]["oneOf"][0]})
            if card["id"] == "spectral-sparsification" and bid == "cpp":
                backend["limits"].setdefault("parameters", {})["mode"] = {"choices": ["static"]}
            if card["id"] == "graph-edit-distance" and bid == "cpp":
                backend["limits"].setdefault("parameters", {})["solution_quality"] = {"choices": ["exact"]}
            if card["id"] == "graph-condensation" and bid == "cpp":
                backend["limits"].setdefault("parameters", {})["method"] = {"choices": ["gradient_matching_linear_sgc_v1"]}
            if card["id"] == "overlapping-communities" and bid == "cpp":
                backend["limits"].update(profile_quality="exact", parameters={
                    "method": {"choices": ["clique_percolation"]},
                    "k": {"minimum": 2, "requires_explicit_value": True}, "community_count": {"choices": [None]}})
            if card["id"] == "motif-counting" and bid != "igraph":
                backend["limits"].setdefault("parameters", {})["allow_disconnected_triads"] = {"choices": [False]}
            if artifact.get("license_file"):
                backend["limits"]["license_file"] = artifact["license_file"]
            if revision and commit is None:
                backend["limits"]["historical_source_revision"] = revision
    return native


def build(native, taxonomy, topics):
    native = enrich_native(native)
    with tempfile.TemporaryDirectory(prefix="graphmine-catalog-") as temporary:
        path = Path(temporary) / "native.json"
        path.write_text(json.dumps(native, allow_nan=False))
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "python/graphmine")}
        python = json.loads(subprocess.check_output(
            [sys.executable, "-m", "graphmine", "catalog", "--contracts", str(path)],
            env=environment, text=True))
    merged = merge_catalogs(native, python, families=taxonomy["families"], topics=topics)
    merged["native_implementation_sha256"] = native["implementation_sha256"]
    merged["native_source_sha256"] = native_sources()
    return merged
