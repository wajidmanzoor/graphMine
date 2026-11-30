#!/usr/bin/env python3
"""M5 phase 1: llm() in UNWIND and SET, batched (docs/llm_m5_changes.md).

Runs the same statement with semantic_batching off (one model call per row, as before M5) and on
(the expensive expression is computed by a projection first, in batches):

* unwind: the themes of the 144 SemanticMovies plots whose titles start with G, `UNWIND llm(... {themes LIST<STRING>} ...)`;
* set: the country of the 296 OpenFlights airports with codes before ATZ written with `SET a.country = llm(...)`, on a
  writable copy of the database.

Usage:
    python3 scripts/llm/eval_m5_batching.py --lbug build/release/tools/shell/lbug \\
        --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights_code.lbdb \\
        --out ~/lbug_data/m2f/results/m5_phase1
"""

import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402

MODEL = "google/gemini-2.5-flash"
UNWIND = ("MATCH (m:Movie) WHERE m.title STARTS WITH 'G' AND m.plot IS NOT NULL "
          f"UNWIND llm('{MODEL}', 'list the main {{themes LIST<STRING>}} of the movie with the "
          "plot {{m.plot}}, at most three') AS t RETURN count(*) AS themes, count(DISTINCT t) AS "
          "distinct_themes;")
SET = (f"MATCH (a:Airport) WHERE a.code < 'ATZ' SET a.country = llm('{MODEL}', 'In which "
       "{country STRING} is the airport with IATA code {{a.code}}?');")
USAGE = "CALL llm_usage() RETURN calls, input_rows, llm_rows, prompt_tokens;"


def run(args, db, settings, statement, read_only):
    script = ("CALL llm_max_calls=100000;\nCALL llm_persistent_cache=false;\n" +
              "".join(s + "\n" for s in settings) + "CALL llm_usage() RETURN calls;\n" +
              statement + "\n" + USAGE + "\n")
    start = time.time()
    flags = ["-m", "csv", "-b"] + (["-r"] if read_only else [])
    proc = bce.subprocess.run([args.lbug, db] + flags, input=script, text=True,
                              capture_output=True)
    wall = time.time() - start
    output = bce.ANSI_RE.sub("", proc.stdout + proc.stderr)
    tables = bce.parse_tables(output)
    if "Error" in output or len(tables) < 2:
        raise RuntimeError(output[-2000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    return tables, usage, round(wall, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--movies", required=True)
    parser.add_argument("--flights", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--experiments", default="unwind,set")
    args = parser.parse_args()
    for name in ("movies", "flights", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    results = []
    experiments = args.experiments.split(",")
    for repeat in range(args.repeats):
        for batching in ("false", "true"):
            settings = [f"CALL semantic_batching={batching};"]
            if "unwind" in experiments:
                tables, usage, wall = run(args, args.movies, settings, UNWIND, True)
                record = {"experiment": "unwind", "batching": batching, "repeat": repeat,
                          "usage": usage, "wall_s": wall, "themes": int(tables[-2][1][0]),
                          "distinct_themes": int(tables[-2][1][1])}
                results.append(record)
                print(json.dumps(record), flush=True)
            if "set" not in experiments:
                continue
            work = os.path.join(args.out, "set_copy.lbdb")
            for suffix in ("", ".wal", ".llm_answers"):
                if os.path.exists(work + suffix):
                    os.remove(work + suffix)
            shutil.copy(args.flights, work)
            bce.subprocess.run([args.lbug, work, "-b"], input="ALTER TABLE Airport ADD country "
                               "STRING;\n", text=True, capture_output=True)
            _, usage, wall = run(args, work, settings, SET, False)
            check, _ = bce.run_shell(args.lbug, work,
                                     "MATCH (a:Airport) WHERE a.code < 'ATZ' RETURN count(*), "
                                     "count(a.country);")
            counts = bce.parse_tables(check)[0][1]
            record = {"experiment": "set", "batching": batching, "repeat": repeat,
                      "usage": usage, "wall_s": wall, "rows": int(counts[0]),
                      "written": int(counts[1])}
            results.append(record)
            print(json.dumps(record), flush=True)
    with open(os.path.join(args.out, f"batching_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
