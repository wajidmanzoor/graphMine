#!/usr/bin/env python3
"""M5 phase 1: rows a batched reply leaves out, retried with context (docs/llm_m5_changes.md).

Asks "Is this airport located in Europe?" about whole airport nodes ({"label":"Airport",
"properties":{"code":...}}) in batches of 64, where Gemini often leaves rows out of its reply. The
runtime retries those rows; asked alone, a node with only a code is mostly answered "no" (the
model needs the other rows to see that the code is an IATA code), so the way rows are retried
shows in the accuracy. Ground truth: the airports' countries (airports in countries that span
continents or are listed separately are left out).

Usage:
    python3 scripts/llm/eval_m5_retry.py --lbug build/release/tools/shell/lbug \\
        --db ~/lbug_data/m2f/flights_code.lbdb --truth ~/lbug_data/m2f/flights_country.lbdb \\
        --label before --out ~/lbug_data/m2f/results/m5_phase1
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shell helpers, EUROPE, airport_gold)
from eval_m3_rewrites import lit  # noqa: E402

MODEL = "google/gemini-2.5-flash"
PROMPT = "Is this airport located in Europe? {{n}} {yes BOOLEAN}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--truth", required=True)
    parser.add_argument("--label", required=True, help="e.g. before / after")
    parser.add_argument("--out", required=True)
    parser.add_argument("--sample", type=int, default=640)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    for name in ("db", "truth", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    output, _ = bce.run_shell(args.lbug, args.truth,
                              "MATCH (a:Airport) RETURN a.code AS k, a.gt_country AS g;")
    gold = {}
    for code, country in bce.parse_tables(output)[0][1:]:
        label = bce.airport_gold(country)
        if label is not None:
            gold[code] = label
    codes = sorted(gold, key=lambda k: hashlib.md5(f"retry:{k}".encode()).hexdigest())[:args.sample]
    query = (f"MATCH (n:Airport) WHERE n.code IN {lit(codes)} "
             f"RETURN n.code, llm('{MODEL}', '{PROMPT}') AS yes;")
    results = []
    for repeat in range(args.repeats):
        script = (f"CALL llm_persistent_cache=false;\nCALL llm_max_calls=100000;\n"
                  f"CALL llm_batch_size={args.batch_size};\n{query}\n"
                  "CALL llm_usage() RETURN calls, llm_rows, failed_rows, prompt_tokens;\n")
        output, wall = bce.run_shell(args.lbug, args.db, script)
        tables = bce.parse_tables(output)
        usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
        answers = {code: value for code, value in tables[-2][1:]}
        tp = sum(1 for c in codes if answers.get(c) == "True" and gold[c])
        fp = sum(1 for c in codes if answers.get(c) == "True" and not gold[c])
        fn = sum(1 for c in codes if answers.get(c) != "True" and gold[c])
        correct = sum(1 for c in codes if (answers.get(c) == "True") == gold[c])
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        record = {"label": args.label, "repeat": repeat, "usage": usage, "wall_s": round(wall, 1),
                  "batches": math.ceil(len(codes) / args.batch_size),
                  # Not only retries: the rows reach the model in several parts (morsels and
                  # threads), each split into its own batches.
                  "calls_beyond_batches": usage["calls"] - math.ceil(len(codes) / args.batch_size),
                  "accuracy": round(correct / len(codes), 3), "precision": round(precision, 3),
                  "recall": round(recall, 3),
                  "f1": round(2 * precision * recall / (precision + recall), 3)
                  if precision + recall else 0.0,
                  "europe": sum(gold[c] for c in codes), "n": len(codes)}
        results.append(record)
        print(json.dumps(record), flush=True)
    with open(os.path.join(args.out, f"retry_{args.label}_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
