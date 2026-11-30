#!/usr/bin/env python3
"""G2: judge first or traverse first? A sweep on synthetic graphs (docs/llm_g2_design.md).

Synthetic graphs V(id, grp, text) -[:E]-> V with N nodes and out-degree d (each node points to d
random others). The simulator (sim_llm_server.py) answers the semantic predicates: each predicate
carries its pass rate in its prompt ("pass=S%"), so one server serves every selectivity, and the
answers depend only on the input, never on the plan.

Shapes (partner slides pages 47-50 and 136):

* start: MATCH (a)-[e:E*1..K]->(b) WHERE b.id IN [m ids] AND llm(... {{a.text}} ...)
  RETURN count(DISTINCT a). A semantic predicate on the start, a cheap selective condition on the
  end.
* both: MATCH (a)-[e:E*1..K]->(b) WHERE llm(... {{a.text}} ...) AND llm(... {{b.text}} ...)
  RETURN count(*). Semantic predicates on both ends, pass rates S (start) and T (end).
* size: MATCH (a) WHERE llm(... {{a.id}} ...) AND llm(... {{a.text}} ...) RETURN count(*). Two
  predicates on the same node, one with a short input (pass rate S), one with the node's text
  (pass rate T; --words sets its length). A WITH between them forces either order.

Every configuration runs the plans the planner can choose from, forced with semantic_placement
(pushdown or pullup) and a join hint that fixes the end the search starts from, and then the
planner's own choice (semantic_placement = cost, no hint). Each run records the execution time,
model calls, inputs and prompt tokens; all plans of a configuration must return the same result.
Each configuration also records the planner's sampled estimates (semantic_selectivity()), to tell
a wrong choice from a wrong estimate.

Usage:
    python3 scripts/llm/eval_g2.py --lbug build/release/tools/shell/lbug \\
        --data ~/lbug_data/g2 --out ~/lbug_data/g2/results --latency 0.2
"""

import argparse
import itertools
import json
import os
import random
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers)

TIME_RE = re.compile(r"Time: ([\d.]+)ms \(compiling\), ([\d.]+)ms \(executing\)")
USAGE = "CALL llm_usage() RETURN calls, input_rows, llm_rows, prompt_tokens;"
ESTIMATES = ("CALL semantic_selectivity() RETURN predicate, samples, passed, selectivity, "
             "input_tokens;")
PASS_RE = re.compile(r"pass=[\d.]+%")
START_PLANS = {  # name: (semantic_placement, hint)
    "judge_first": ("pushdown", "HINT (a JOIN e) JOIN b"),
    "lazy_from_end": ("pushdown", "HINT (b JOIN e) JOIN a"),
    "traverse_first": ("pullup", "HINT (a JOIN e) JOIN b"),
    "pullup_from_end": ("pullup", "HINT (b JOIN e) JOIN a"),
    "cost": ("cost", ""),
}
SIZE_PLANS = {  # name: (semantic_placement, the predicates' order: short/long first or both in one)
    "short_first": ("cost", "short"),
    "long_first": ("cost", "long"),
    "cost": ("cost", ""),
}
BOTH_PLANS = {
    "from_start": ("pushdown", "HINT (a JOIN e) JOIN b"),
    "from_end": ("pushdown", "HINT (b JOIN e) JOIN a"),
    "pullup_from_start": ("pullup", "HINT (a JOIN e) JOIN b"),
    "pullup_from_end": ("pullup", "HINT (b JOIN e) JOIN a"),
    "cost": ("cost", ""),
}


def build_graph(args, degree):
    """The database of an N-node graph with out-degree `degree`, built once."""
    db = os.path.join(args.data, f"v{args.nodes}_d{degree}_w{args.words}.lbdb")
    if os.path.exists(db):
        return db
    csv_dir = os.path.join(args.data, f"csv_v{args.nodes}_d{degree}_w{args.words}")
    os.makedirs(csv_dir, exist_ok=True)
    rng = random.Random(42)
    vocab = [f"w{i}" for i in range(200)]
    with open(os.path.join(csv_dir, "V.csv"), "w") as f:
        for i in range(args.nodes):
            words = " ".join(rng.choice(vocab) for _ in range(args.words))
            f.write(f'{i},{rng.randrange(1000)},"item {i} {words}"\n')
    with open(os.path.join(csv_dir, "E.csv"), "w") as f:
        for i in range(args.nodes):
            for target in rng.sample(range(args.nodes), degree):
                f.write(f"{i},{target}\n")
    script = ("CREATE NODE TABLE V(id INT64 PRIMARY KEY, grp INT64, text STRING);\n"
              "CREATE REL TABLE E(FROM V TO V);\n"
              f"COPY V FROM '{csv_dir}/V.csv' (header=false);\n"
              f"COPY E FROM '{csv_dir}/E.csv' (header=false);\n")
    subprocess.run([args.lbug, db, "-b"], input=script, text=True, capture_output=True,
                   check=True)
    return db


def query(shape, hops, ends, start_pass, end_pass, hint):
    if shape == "size":
        short = f"llm('sim', 'pass={start_pass}% Is the code {{{{a.id}}}} valid? {{yes BOOLEAN}}')"
        long = f"llm('sim', 'pass={end_pass}% Is the item {{{{a.text}}}} relevant? {{yes BOOLEAN}}')"
        first, second = (short, long) if hint == "short" else (long, short)
        if hint:
            return f"MATCH (a:V) WHERE {first} WITH a WHERE {second} RETURN count(*) AS result"
        # Written long first, so that only the cost model can put the short one first.
        return f"MATCH (a:V) WHERE {long} AND {short} RETURN count(*) AS result"
    path = f"MATCH (a:V)-[e:E*1..{hops}]->(b:V) "
    start = f"llm('sim', 'pass={start_pass}% Is the item {{{{a.text}}}} relevant? {{yes BOOLEAN}}')"
    if shape == "start":
        ids = ", ".join(str(i) for i in range(ends))
        return (path + f"WHERE b.id IN [{ids}] AND {start} {hint} "
                "RETURN count(DISTINCT a) AS result")
    end = f"llm('sim', 'pass={end_pass}% Is the target {{{{b.text}}}} useful? {{yes BOOLEAN}}')"
    return path + f"WHERE {start} AND {end} {hint} RETURN count(*) AS result"


def run_config(args, db, shape, hops, ends, start_pass, end_pass):
    plans = {"start": START_PLANS, "both": BOTH_PLANS, "size": SIZE_PLANS}[shape]
    script = ("CALL llm_base_url='http://127.0.0.1:%d/v1';\nCALL llm_max_calls=10000000;\n"
              "CALL llm_persistent_cache=false;\n" % args.port)
    names = []
    for name in args.plans.split(",") if args.plans else plans:
        placement, hint = plans[name]
        script += (f"CALL semantic_placement='{placement}';\n"
                   + query(shape, hops, ends, start_pass, end_pass, hint) + ";\n" + USAGE + "\n")
        names.append(name)
    script += ESTIMATES + "\n"
    output, wall = bce.run_shell(args.lbug, db, script)
    if "Error" in output:
        raise RuntimeError(output[-2000:])
    times = [float(m.group(2)) for m in TIME_RE.finditer(output)]
    tables = bce.parse_tables(output)
    records = []
    for i, name in enumerate(names):
        result = tables[2 * i][1][0]
        usage = dict(zip(tables[2 * i + 1][0], (int(v) for v in tables[2 * i + 1][1])))
        # Statements: 3 settings, then per plan: placement, query, usage.
        records.append({"plan": name, "result": result, "exec_ms": times[3 + 3 * i + 1],
                        **usage})
    header, *rows = tables[2 * len(names)]
    estimates = []
    for row in rows:
        estimate = dict(zip(header, row))
        marker = PASS_RE.search(estimate.pop("predicate"))
        estimates.append({"pass": marker.group(0) if marker else "",
                          **{k: float(v) if v else None for k, v in estimate.items()}})
    return records, estimates, round(wall, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--nodes", type=int, default=10000)
    parser.add_argument("--words", type=int, default=5, help="words of text per node")
    parser.add_argument("--degrees", default="2,4,8,16")
    parser.add_argument("--hops", default="1,2,3")
    parser.add_argument("--ends", default="10,100,1000", help="end ids (start shape)")
    parser.add_argument("--start-pass", default="1,10,50,90")
    parser.add_argument("--end-pass", default="1,10,50,90", help="end pass rates (both shape)")
    parser.add_argument("--shapes", default="start,both")
    parser.add_argument("--plans", default="", help="plan names to run (default: all)")
    parser.add_argument("--latency", type=float, default=0.2, help="simulator seconds per call")
    parser.add_argument("--latency-per-1k-tokens", type=float, default=0.0)
    parser.add_argument("--port", type=int, default=18741)
    args = parser.parse_args()
    for name in ("lbug", "data", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.data, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    os.environ.setdefault("LLM_API_KEY", "simulator")
    server = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(__file__), "sim_llm_server.py"),
         "--port", str(args.port), "--latency", str(args.latency),
         "--latency-per-1k-tokens", str(args.latency_per_1k_tokens)])
    out_path = os.path.join(args.out, f"g2_{int(time.time())}.jsonl")
    try:
        time.sleep(1)
        ints = lambda text: [int(x) for x in text.split(",")]  # noqa: E731
        for shape in args.shapes.split(","):
            ends_list = ints(args.ends) if shape == "start" else [0]
            end_passes = ints(args.end_pass) if shape in ("both", "size") else [0]
            # The size shape reads one node: the degree and hops do not matter.
            degrees = ints(args.degrees)[:1] if shape == "size" else ints(args.degrees)
            hops_list = [0] if shape == "size" else ints(args.hops)
            for degree, hops, ends, start_pass, end_pass in itertools.product(
                    degrees, hops_list, ends_list, ints(args.start_pass), end_passes):
                db = build_graph(args, degree)
                records, estimates, wall = run_config(args, db, shape, hops, ends, start_pass,
                                                      end_pass)
                config = {"shape": shape, "nodes": args.nodes, "degree": degree, "hops": hops,
                          "ends": ends, "start_pass": start_pass, "end_pass": end_pass,
                          "latency": args.latency,
                          "latency_per_1k_tokens": args.latency_per_1k_tokens,
                          "words": args.words, "wall_s": wall}
                results = {r["result"] for r in records}
                line = {**config, "consistent": len(results) == 1, "plans": records,
                        "estimates": estimates}
                with open(out_path, "a") as f:
                    f.write(json.dumps(line) + "\n")
                best = min((r for r in records if r["plan"] != "cost"),
                           key=lambda r: r["exec_ms"])
                cost = next(r for r in records if r["plan"] == "cost")
                print(json.dumps({**{k: config[k] for k in ("shape", "degree", "hops", "ends",
                                                              "start_pass", "end_pass")},
                                  "best": best["plan"], "best_ms": best["exec_ms"],
                                  "cost_ms": cost["exec_ms"],
                                  "regret": round(cost["exec_ms"] / max(best["exec_ms"], 1), 2),
                                  "inputs": {r["plan"]: r["llm_rows"] for r in records},
                                  "tokens": {r["plan"]: r["prompt_tokens"] for r in records},
                                  "consistent": line["consistent"]}), flush=True)
    finally:
        server.terminate()
    print(out_path)


if __name__ == "__main__":
    main()
