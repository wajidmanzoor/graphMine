#!/usr/bin/env python3
"""G evaluation: the programs before G1 and after G4 on the same queries (docs/llm_g_evaluation.md).

Programs, each run in a fresh shell process:
  M5  the program before G1 (--baseline): commit 981361b8f9, i.e. M1-M5 with the two fixes made
      after the M5 evaluation;
  G   the current program (--lbug): G1-G4, the state in MATCH patterns and the fixes after G4.

Parts (--parts):
  regress  Did the queries M1-M5 optimized get worse? The 15 queries of the M5 evaluation
           (eval_m5.py) and the LIMIT query of the quickstart (section 9.3), the two programs
           alternating within each repeat, defaults on both.
  new      What G1-G4 added, on the current program (the program before G1 cannot express it),
           each against a ground truth and against the form one had to write before:
           eval_g1.py (subgraph inputs), eval_g3.py step1-step3 (endpoint properties,
           previous(r), the state as semantic_traverse and in the pattern), eval_g4.py (batch
           order, shared context, token budget on three workloads). Their own outputs are kept
           under --out and summarized in new_<time>.json.

G2's sweep runs on the simulated server and is started on its own (eval_g2.py).

The databases are copied once into --out/dbs (the M3/M5 evaluation's from --data, opened
read-only there); the G scripts copy theirs from --demo for every run. No answers are kept across
statements, except where a workload says so.

Usage:
    OPENROUTER_API_KEY=... python3 scripts/llm/eval_g.py --lbug build/release/tools/shell/lbug \\
        --baseline ~/lbug_data/geval_build/tools/shell/lbug --data ~/lbug_data \\
        --demo ~/lbug_data/demo --out ~/lbug_data/g_evaluation
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import eval_m5  # noqa: E402

PROGRAMS = ("M5", "G")
LIMIT_QUERY = (
    "MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
    "WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' AND "
    "llm('google/gemini-2.5-flash', 'Does the post {{post.content}} mention an athlete (a sports "
    "player)? {yes BOOLEAN}') "
    "RETURN f.firstName + ' ' + f.lastName AS author, left(post.content, 60) AS post LIMIT 5;")


class Workloads(eval_m5.Workloads):
    """The M5 evaluation's queries, every one on both programs, plus the LIMIT query."""

    def all(self):
        workloads = [(name, function) for name, _, function in super().all()]
        workloads.append(("fof_limit", self.fof_limit))
        return workloads

    def fof_limit(self, binary, program):
        record = eval_m5.run(binary, self.dbs["ldbc"], LIMIT_QUERY)
        record["rows"] = len(record.pop("result")) - 1
        return record


def copy_databases(args):
    """The evaluation's own copies, laid out as eval_m3.Workloads expects them under --data."""
    dbs = os.path.join(args.out, "dbs")
    os.makedirs(os.path.join(dbs, "m2f"), exist_ok=True)
    for name in ("m2f/flights.lbdb", "m2f/flights_code.lbdb", "m2f/flights_country.lbdb",
                 "m2f/ldbc.lbdb", "semantic_movies.lbdb"):
        target = os.path.join(dbs, name)
        if not os.path.exists(target):
            shutil.copy(os.path.join(args.data, name), target)
    return dbs


def regress(args, stamp):
    binaries = {"M5": args.baseline, "G": args.lbug}
    workloads = Workloads(args)
    out_path = os.path.join(args.out, f"regress_{stamp}.json")
    results = []
    for repeat in range(args.repeats):
        for name, function in workloads.all():
            if args.workloads and name not in args.workloads.split(","):
                continue
            for program in PROGRAMS:
                try:
                    record = {"workload": name, "program": program, "repeat": repeat,
                              **function(binaries[program], program)}
                except Exception as error:  # noqa: BLE001  (record and go on)
                    record = {"workload": name, "program": program, "repeat": repeat,
                              "error": str(error)[-1000:]}
                results.append(record)
                print(json.dumps(record)[:2000], flush=True)
                with open(out_path, "w") as f:
                    json.dump(results, f, indent=1)


def new(args, stamp):
    here = os.path.dirname(os.path.abspath(__file__))
    ldbc = os.path.join(args.data, "m2f", "ldbc.lbdb")
    runs = []
    for repeat in range(args.repeats):
        tag = f"r{repeat}"
        runs += [
            (f"g1_{tag}", ["eval_g1.py", "--lbug", args.lbug, "--db", ldbc, "--out",
                           os.path.join(args.out, f"g1_{tag}"), "--repeats", "1", "--inputs",
                           "subgraph_steps,subgraph,names_steps"]),
        ]
        for step in ("step1", "step2", "step3"):
            runs.append((f"g3_{step}_{tag}",
                         ["eval_g3.py", step, "--model", "gemini", "--lbug", args.lbug, "--data",
                          args.demo, "--out", os.path.join(args.out, f"g3_{step}_{tag}")]))
        for workload in ("reviews", "replies", "circles"):
            runs.append((f"g4_{workload}_{tag}",
                         ["eval_g4.py", workload, "--model", "gemini", "--tokens", "6000",
                          "--lbug", args.lbug, "--data", args.demo, "--out",
                          os.path.join(args.out, f"g4_{workload}_{tag}")]))
    out_path = os.path.join(args.out, f"new_{stamp}.json")
    results = {}
    for name, command in runs:
        if args.workloads and not any(name.startswith(w) for w in args.workloads.split(",")):
            continue
        start = time.time()
        proc = subprocess.run([sys.executable, os.path.join(here, command[0])] + command[1:],
                              capture_output=True, text=True, env=os.environ)
        results[name] = {"seconds": round(time.time() - start, 1), "exit": proc.returncode,
                         "output": (proc.stdout + proc.stderr)[-6000:]}
        print(name, results[name]["exit"], results[name]["seconds"], flush=True)
        print(results[name]["output"][-1500:], flush=True)
        with open(out_path, "w") as f:
            json.dump(results, f, indent=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--baseline", required=True, help="the program before G1")
    parser.add_argument("--data", required=True, help="has m2f/*.lbdb and semantic_movies.lbdb")
    parser.add_argument("--demo", default="~/lbug_data/demo", help="databases of the G scripts")
    parser.add_argument("--out", required=True)
    parser.add_argument("--parts", default="regress,new")
    parser.add_argument("--workloads", default="", help="names (regress) or name prefixes (new)")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    for name in ("lbug", "baseline", "data", "demo", "out"):
        setattr(args, name, os.path.abspath(os.path.expanduser(getattr(args, name))))
    os.makedirs(args.out, exist_ok=True)
    args.data = copy_databases(args)
    stamp = int(time.time())
    if "regress" in args.parts.split(","):
        regress(args, stamp)
    if "new" in args.parts.split(","):
        new(args, stamp)


if __name__ == "__main__":
    main()
