#!/usr/bin/env python3
"""Reference answers from Claude Opus 5.5 for the queries whose data has no ground truth: W4 (the
posts that any system returned), W5's release years (500 movies) and W12 (the routes themselves).
Decided 2026-11-12: Opus answers one row per request (llm_batch_size = 1), so that no batch context
can sway an answer; the other optimizations of the engine do not change answers and stay on.

Each part writes <out>/<part>.json with the statement, the rows, the usage and the time.
W4 is incremental: it asks only about posts not judged yet, so it can run again once more systems
have run W4, and it merges the answers into W4.json.

Usage:
    OPENROUTER_API_KEY=... python3 scripts/paper/reference_opus.py --parts W5_year W12 W4
"""
import argparse
import glob
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from run_tento import execute, ladybug, usage  # noqa: E402
from workload import WORKLOAD, macro_statement  # noqa: E402

E = os.path.expanduser("~/lbug_data/paper_eval")
ATHLETE = "Does the post {{post.content}} mention an athlete (a sports player)? {yes BOOLEAN}"


def statement(part, posts=None):
    if part == "W5_year":
        return ("semantic_movies.lbdb",
                "MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 "
                "RETURN m.id, llm('o55', 'Give the release {year INT64} of the movie {{m.title}} "
                "with the plot {{m.plot}}') AS year;")
    if part == "W12":
        [q] = WORKLOAD["W12"]["query"]
        return WORKLOAD["W12"]["db"], q.replace("{M}", "o55")
    if part == "W4":
        return ("ldbc.lbdb", f"MATCH (post:Post) WHERE post.id IN [{', '.join(map(str, posts))}] "
                f"RETURN post.id, llm('o55', '{ATHLETE}') AS athlete;")
    raise ValueError(part)


def returned_w4_posts():
    """Every post id that any run of any system returned for W4."""
    ids = set()
    for f in glob.glob(f"{E}/tento/W4-*.json"):
        d = json.load(open(f))
        if "results" in d:
            ids |= {row[0] for row in d["results"][-1][-1]["rows"]}
    for f in glob.glob(f"{E}/baselines/results/W4-*.json") + glob.glob(f"{E}/bigquery/W4-*.json"):
        ids |= {row[0] for row in json.load(open(f)).get("rows") or []}
    return sorted(ids)


def run(args, part):
    path = os.path.join(args.out, f"{part}.json")
    old = json.load(open(path)) if os.path.exists(path) else None
    posts = None
    if part == "W4":
        judged = {row[0] for row in (old or {}).get("rows", [])}
        posts = [p for p in returned_w4_posts() if p not in judged]
        if not posts:
            print("W4: no new posts")
            return
    elif old:
        print(f"{part}: done already")
        return
    db_name, stmt = statement(part, posts)
    work = os.path.join(args.out, "work", part)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    db = os.path.join(work, db_name)
    shutil.copy(os.path.join(args.data, db_name), db)
    conn = ladybug.Connection(ladybug.Database(db))
    execute(conn, macro_statement("o55"))
    for s in ("CALL llm_persistent_cache=false;", "CALL llm_max_calls=100000;",
              "CALL llm_timeout_ms=600000;", "CALL llm_batch_size=1;"):
        execute(conn, s)
    start = time.time()
    [r] = execute(conn, stmt)
    record = {"part": part, "statement": stmt, "rows": r["rows"],
              "seconds": round(time.time() - start, 2), "usage": usage(conn)}
    shutil.rmtree(work, ignore_errors=True)
    if part == "W4" and old:  # merge with the posts judged before
        record["rows"] = old["rows"] + record["rows"]
        record["usage"] = [old["usage"], record["usage"]]
    with open(path, "w") as f:
        json.dump(record, f, default=str)
    u = record["usage"] if isinstance(record["usage"], dict) else record["usage"][-1]
    print(f"{part}: {len(r['rows'])} rows in {record['seconds']} s, calls={u.get('calls')} "
          f"tokens={u.get('prompt_tokens')}/{u.get('completion_tokens')}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", nargs="+", default=["W5_year", "W12", "W4"],
                        choices=["W5_year", "W12", "W4"])
    parser.add_argument("--data", default=os.path.expanduser("~/lbug_data/demo"))
    parser.add_argument("--out", default=f"{E}/reference")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    for part in args.parts:
        run(args, part)


if __name__ == "__main__":
    main()
