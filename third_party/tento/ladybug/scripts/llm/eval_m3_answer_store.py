#!/usr/bin/env python3
"""M3 phase 5: model answers kept across statements and processes (docs/llm_m3_changes.md).

Every run below is a new shell process on a writable copy of the database, with the answer store
on (llm_persistent_cache, the default), starting from an empty store:

* direct: the direct Van Gogh route query (eval_vangogh.py) run k times;
* materialize: against that, materializing first (eval_vangogh.py's two SET steps) and running
  the materialized route query k times.
* variants: queries that share questions: the Van Gogh query from New York, then the same query
  from London (a new start question, the same question on the stops), then the New York query
  limited to two flights.
* update: two predicates on the 2,941 reviews of 2001 in SemanticMovies (eval_m3_selectivity.py);
  then 100 of those reviews are edited and the query runs again.

Usage:
    python3 scripts/llm/eval_m3_answer_store.py --lbug build/release/tools/shell/lbug \\
        --flights ~/lbug_data/m2f/flights.lbdb --movies ~/lbug_data/semantic_movies.lbdb \\
        --out ~/lbug_data/m2f/results/m3_phase5
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers)
from eval_m3_selectivity import ORDERING_QUERY  # noqa: E402
from eval_vangogh import NEW_YORK, direct_query, materialize_steps  # noqa: E402

MODEL = "google/gemini-2.5-flash"
USAGE = "CALL llm_usage() RETURN calls, input_rows, llm_rows, stored_hits, prompt_tokens;"
LONDON = NEW_YORK.replace("New York City", "London")


def fresh_copy(src, work, name):
    """A writable copy of a database, without a store file."""
    db = os.path.join(work, name)
    for suffix in ("", ".wal", ".llm_answers"):
        if os.path.exists(db + suffix):
            os.remove(db + suffix)
    shutil.copy(src, db)
    if os.path.exists(src + ".wal"):
        shutil.copy(src + ".wal", db + ".wal")
    return db


def run(args, db, statements):
    """Runs the statements in a new read-write process; returns the result table of the last
    statement (None if it has none, e.g. SET), the usage, and the wall time."""
    script = ("CALL llm_max_calls=1000000;\nCALL llm_usage() RETURN calls;\n" +
              "\n".join(statements) + "\n" + USAGE + "\n")
    start = time.time()
    proc = subprocess.run([args.lbug, db, "-m", "csv", "-b"], input=script, text=True,
                          capture_output=True)
    wall = time.time() - start
    output = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", proc.stdout + proc.stderr)
    tables = bce.parse_tables(output)
    if len(tables) < 2 or "Error" in output:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    # The first table is the llm_usage() reset at the start.
    return (tables[-2] if len(tables) >= 3 else None), usage, round(wall, 1)


def direct_experiment(args, results, work):
    db = fresh_copy(args.flights, work, "flights_repeat.lbdb")
    query = direct_query(MODEL) + ";"
    for k in range(args.repeats):
        table, usage, wall = run(args, db, [query])
        results[f"repeat_direct_{k + 1}"] = {"usage": usage, "wall_s": wall,
                                             "routes": len(table) - 1}
        print(f"repeat_direct_{k + 1}", results[f"repeat_direct_{k + 1}"], flush=True)


def materialize_experiment(args, results, work):
    db = fresh_copy(args.flights, work, "flights_materialize.lbdb")
    for name, prepare, statement in materialize_steps(MODEL):
        statements = []
        if prepare:
            statements += [s.strip() + ";" for s in prepare.split(";") if s.strip()]
        repeats = args.repeats if name == "route query" else 1
        for k in range(repeats):
            table, usage, wall = run(args, db, statements + [statement + ";"])
            statements = []
            key = f"materialize_{name.replace(' ', '_').replace('->', 'to')}_{k + 1}"
            results[key] = {"usage": usage, "wall_s": wall,
                            "rows": len(table) - 1 if table is not None else 0}
            print(key, results[key], flush=True)


def variants_experiment(args, results, work):
    db = fresh_copy(args.flights, work, "flights_variants.lbdb")
    new_york = direct_query(MODEL)
    variants = [("new_york_1to3", new_york),
                ("london_1to3", new_york.replace(NEW_YORK, LONDON)),
                ("new_york_1to2", new_york.replace("ACYCLIC 1..3", "ACYCLIC 1..2"))]
    for name, query in variants:
        table, usage, wall = run(args, db, [query + ";"])
        results[f"variants_{name}"] = {"usage": usage, "wall_s": wall, "routes": len(table) - 1}
        print(f"variants_{name}", results[f"variants_{name}"], flush=True)


def update_experiment(args, results, work):
    db = fresh_copy(args.movies, work, "movies_update.lbdb")
    table, usage, wall = run(args, db, [ORDERING_QUERY])
    results["update_before"] = {"usage": usage, "wall_s": wall, "n": int(table[1][0])}
    print("update_before", results["update_before"], flush=True)
    edit = ("MATCH (r:Review) WHERE r.created_on STARTS WITH '2001' AND r.text IS NOT NULL "
            "WITH r ORDER BY r.id LIMIT 100 SET r.text = r.text + ' (edited)';")
    table, usage, wall = run(args, db, [edit, ORDERING_QUERY])
    results["update_after"] = {"usage": usage, "wall_s": wall, "n": int(table[1][0])}
    print("update_after", results["update_after"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--flights", required=True)
    parser.add_argument("--movies", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--experiments", default="direct,materialize,variants,update")
    parser.add_argument("--repeats", type=int, default=4)
    args = parser.parse_args()
    for name in ("flights", "movies", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    work = os.path.join(args.out, "work")
    os.makedirs(work, exist_ok=True)
    results = {}
    try:
        if "direct" in args.experiments:
            direct_experiment(args, results, work)
        if "materialize" in args.experiments:
            materialize_experiment(args, results, work)
        if "variants" in args.experiments:
            variants_experiment(args, results, work)
        if "update" in args.experiments:
            update_experiment(args, results, work)
    finally:
        with open(os.path.join(args.out, f"results_{int(time.time())}.json"), "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
