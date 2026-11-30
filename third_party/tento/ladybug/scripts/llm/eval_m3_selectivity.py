#!/usr/bin/env python3
"""M3 phase 4: selectivity estimates by sampling at plan time (docs/llm_m3_changes.md).

Each experiment runs a query with semantic_selectivity_samples = 0 (the fixed default selectivity,
as before phase 4) and 32, alternating, and records the model usage, the wall time and the result:

* ordering: two predicates on the same reviews of SemanticMovies (the 2,941 reviews of 2001), a
  common one (negative opinion) and a rare one (discusses the music). Both read {{r.text}}, so they
  have the same distinct inputs; without estimates they run in name order, which puts the common
  one first. With estimates the rare one runs first and the other judges only what it keeps.
* vangogh: the direct Van Gogh route query (eval_vangogh.py) on OpenFlights, as a check that the
  estimates do not make a plan that worked worse.

Usage:
    python3 scripts/llm/eval_m3_selectivity.py --lbug build/release/tools/shell/lbug \\
        --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights.lbdb \\
        --out ~/lbug_data/m2f/results/m3_phase4
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers)
from eval_vangogh import direct_query  # noqa: E402

MODEL = "google/gemini-2.5-flash"
NEGATIVE = ("Does the movie review {{r.text}} express a negative opinion of the movie? "
            "{yes BOOLEAN}")
MUSIC = ("Is the music or the soundtrack of the movie discussed in the movie review {{r.text}}? "
         "{yes BOOLEAN}")
ORDERING_QUERY = (f"MATCH (r:Review) WHERE r.created_on STARTS WITH '2001' AND r.text IS NOT NULL "
                  f"AND llm('{MODEL}', '{NEGATIVE}') AND llm('{MODEL}', '{MUSIC}') "
                  "RETURN count(*) AS n;")
USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, prompt_tokens, "
         "completion_tokens;")


def run(args, db, samples, query):
    # Measured runs must not reuse answers kept by earlier runs (llm_persistent_cache).
    script = (f"CALL llm_max_calls=1000000;\nCALL llm_persistent_cache=false;\n"
              f"CALL semantic_selectivity_samples={samples};\n"
              f"{query}\n{USAGE}\n")
    output, wall = bce.run_shell(args.lbug, db, script)
    tables = bce.parse_tables(output)
    if len(tables) < 2:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    return tables[-2], usage, wall


def plan_of(args, db, samples, query):
    """The FILTER and lazy-predicate lines of EXPLAIN, in plan order (top first)."""
    output, _ = bce.run_shell(args.lbug, db, f"CALL semantic_selectivity_samples={samples};\n"
                                            f"EXPLAIN {query}\n")
    lines = []
    for line in output.splitlines():
        for marker in ("Lazy path node predicate", "Lazy output node predicate", "FILTER["):
            if marker in line:
                lines.append(" ".join(line.replace("│", " ").split())[:160])
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--movies", required=True)
    parser.add_argument("--flights", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--experiments", default="ordering,vangogh")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    args.movies = os.path.expanduser(args.movies)
    args.flights = os.path.expanduser(args.flights)
    args.out = os.path.expanduser(args.out)
    os.makedirs(args.out, exist_ok=True)
    experiments = []
    if "ordering" in args.experiments:
        experiments.append(("ordering", args.movies, ORDERING_QUERY,
                            lambda table: {"n": int(table[1][0])}))
    if "vangogh" in args.experiments:
        query = direct_query(MODEL) + ";"
        experiments.append(("vangogh", args.flights, query,
                            lambda table: {"routes": len(table) - 1,
                                           "ends": len({r[0].strip("[]").split(",")[-1]
                                                        for r in table[1:]})}))
    results = {}
    for name, db, query, summarize in experiments:
        for samples in (0, 32):
            results[f"{name}_plan_{samples}"] = plan_of(args, db, samples, query)
        for repeat in range(args.repeats):
            for samples in (0, 32):
                table, usage, wall = run(args, db, samples, query)
                key = f"{name}_{samples}_{repeat}"
                results[key] = {"usage": usage, "wall_s": round(wall, 1), **summarize(table)}
                print(key, results[key], flush=True)
    with open(os.path.join(args.out, f"results_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
