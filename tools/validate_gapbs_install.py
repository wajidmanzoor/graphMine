#!/usr/bin/env python3
"""One small installed C++ consumer check per GAPBS profile."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prefix, output = args.prefix.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = output / "consumer.cpp"
    source.write_text('#include <graphmine/runtime.hpp>\n#include <iostream>\n#include <string>\n'
        'int main(){std::string s;while(std::getline(std::cin,s))'
        'std::cout<<graphmine::runtime::request(s)<<"\\n";}\n')
    binary = output / "consumer"
    library_dir = next(p for p in (prefix / "lib", prefix / "lib64") if (p / "libgraphmine_runtime.so").exists())
    subprocess.run(["c++", "-std=c++17", str(source), "-I"+str(prefix / "include"),
        "-L"+str(library_dir), "-Wl,-rpath,"+str(library_dir), "-lgraphmine_runtime", "-o", str(binary)], check=True)
    graph = {"graph": {"id": "installed-gapbs", "directed": False,
        "allows_self_loops": False, "allows_parallel_edges": False},
        "vertices": [{"id": v} for v in [0, "0", 2**62+1]],
        "edges": [{"id": i, "source": u, "target": v, "weight": 1}
                  for i, (u,v) in enumerate([(0,"0"),("0",2**62+1),(2**62+1,0)])]}
    cases = [("breadth-first-search", {"sources": [0]}),
             ("single-source-shortest-paths", {"source": 0}),
             ("connected-components", {}), ("triangle-counting", {}),
             ("pagerank", {"tolerance": 1e-6})]
    cases = [(p, "gapbs", parameters) for p, parameters in cases] + [("connected-components", "gapbs-shiloach-vishkin", {})]
    requests = [{"command": "run", "problem": p, "backend": backend, "device": "cpu",
                 "graph": graph, "parameters": parameters} for p, backend, parameters in cases]
    env = os.environ.copy()
    for key in ("GRAPHMINE_WORKER_DIR", "GRAPHMINE_NATIVE_LIBRARY", "PYTHONPATH"):
        env.pop(key, None)
    started = time.perf_counter()
    result = subprocess.run([str(binary)], input="".join(json.dumps(r)+"\n" for r in requests),
        text=True, capture_output=True, check=True, timeout=30, env=env)
    (output / "stdout.jsonl").write_text(result.stdout)
    (output / "stderr.log").write_text(result.stderr)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(rows) == len(cases)
    for row, (problem, backend, _) in zip(rows, cases):
        assert "error" not in row, row
        assert row["problem"] == problem and row["backend"]["id"] == backend
        assert row["backend"]["source_commit"] == "941462c7c42e786e4e006a9211b0576ef78d23f7"
    assert rows[3]["result"]["count"] == 1
    assert all(abs(x["score"]-1/3) < 1e-6 for x in rows[4]["ports"]["scores"]["value"])
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted((prefix / "libexec/graphmine").glob("graphmine-worker-gapbs-*"))}
    report = {"passed": len(rows), "consumer": "installed C++17 ABI", "seconds": time.perf_counter()-started,
              "worker_sha256": hashes, "broad_regression": "deferred by user"}
    (output / "summary.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k != "worker_sha256"}))

if __name__ == "__main__":
    main()
