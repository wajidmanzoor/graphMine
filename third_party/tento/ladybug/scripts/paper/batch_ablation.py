#!/usr/bin/env python3
"""Rows per request: Tentō with 1, 4, 16 (the default) and 64 rows in one model request, on Haiku 5.5
(user, 2026-11-14: an ablation study on Haiku only). W1 and W11 ask yes or no; W2 and W5 ask for
open answers (a genre; a genre and a year), W18 for a country. Neo4j and Memgraph send one row a
request; their medians on Haiku are the reference. Not part of Tables 3 and 4.

Runs: run_tento.py --models h55 --queries W1 W11 W2 W5 W18 \\
          --configs default batch4 batch1 batch64 no_batching --runs 3 \\
          --out ~/lbug_data/paper_eval/tento_batch_check
Each cell: the median over the runs, the quality with its range over the runs.

Usage: batch_ablation.py
"""
import glob
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.argv = sys.argv[:1]
import make_eval_table as t  # noqa: E402

E = os.path.expanduser("~/lbug_data/paper_eval")
OUT = f"{E}/tento_batch_check"
MODEL = "h55"
QUERIES = ["W1", "W11", "W2", "W5", "W18"]
ROWS = {"batch1": 1, "no_batching": 1, "batch4": 4, "default": 16, "batch64": 64}


def tento_runs(q, config):
    pin, pout = t.PRICE[MODEL]
    out = []
    for p in sorted(glob.glob(f"{OUT}/{q}-{config}-{MODEL}-run*.json")):
        d = json.load(open(p))
        if d.get("error") or d.get("timeout"):
            continue
        u = d.get("usage") or {}
        rows = d["results"][-1][-1]["rows"]
        out.append({"calls": u.get("calls"), "prompt": u.get("prompt_tokens") or 0,
                    "completion": u.get("completion_tokens") or 0,
                    "cost": (u.get("prompt_tokens") or 0) * pin
                    + (u.get("completion_tokens") or 0) * pout,
                    "seconds": float(d["seconds"]), "quality": t.quality(q, rows)})
    return out


def summary(rs):
    med = {k: statistics.median(r[k] for r in rs) for k in ("calls", "prompt", "completion",
                                                            "cost", "seconds")}
    qs = [r["quality"] for r in rs if r["quality"] is not None]
    med["quality"] = statistics.median(qs) if qs else None
    med["qmin"], med["qmax"] = (min(qs), max(qs)) if qs else (None, None)
    med["n"] = len(rs)
    return med


def main():
    print(f"{'query':5} {'rows':>4} {'n':>2} {'calls':>6} {'tokens in/out':>16} {'cost':>8} "
          f"{'time':>7}  quality (range)")
    for q in QUERIES:
        for config in ("batch1", "no_batching", "batch4", "default", "batch64"):
            rs = tento_runs(q, config)
            if not rs:
                continue
            s = summary(rs)
            qual = (f"{s['quality']:.3f} ({s['qmin']:.3f}-{s['qmax']:.3f})"
                    if s["quality"] is not None else "-")
            print(f"{q:5} {ROWS[config]:>4} {s['n']:>2} {s['calls']:>6.0f} "
                  f"{s['prompt']:>8.0f}/{s['completion']:<7.0f} ${s['cost']:7.4f} "
                  f"{s['seconds']:6.1f}s  {qual}")
        refs = []
        for system in ("neo4j", "memgraph"):
            rs = [r for r in t.runs(system, q, MODEL) if not r["timeout"]]
            qs = [r["quality"] for r in rs if r["quality"] is not None]
            if qs:
                refs.append(f"{system} {statistics.median(qs):.3f} "
                            f"({statistics.median(r['calls'] for r in rs):.0f} calls, "
                            f"${statistics.median(r['cost'] for r in rs):.4f}, "
                            f"{statistics.median(r['seconds'] for r in rs):.0f}s)")
        if refs:
            print(f"      one row a request: {'; '.join(refs)}")


if __name__ == "__main__":
    main()
