#!/usr/bin/env python3
"""M5 phase 2: the cost model (docs/llm_m5_phase2_design.md, docs/llm_m5_changes.md).

Runs each experiment with the binary before phase 2 (--baseline) and after it (--lbug), and records
the model usage, the wall time, the result and the planner's selectivity estimates:

* rare: the direct Van Gogh route query (eval_vangogh.py). Its start predicate keeps 3 of 6,072
  airports; 32 samples could not tell it from a 1% predicate. Compared with the true fractions
  (start 3/6,072; end and intermediate about 113/6,072, from M2f).
* answers: two predicates on the 2,941 reviews of 2001 (eval_m3_selectivity.py). The answers of
  the common one (negative opinion) are kept from an earlier query; the rare one (music) would run
  first by selectivity, but the common one costs nothing now.
* direction: paths of one or two flights from the three New York airports, given as an IN list,
  to airports in Europe, and from the 17 airports whose code starts with BO to airports in
  Iceland.
* conditions: an llm() predicate on airports that also have a cheap condition on their country
  (flights.lbdb keeps the true countries; the prompts read only the code). Compared with the true
  fraction among the airports passing the condition.

Measured runs keep no answers across statements (llm_persistent_cache = false), except in
"answers", which works on a copy of the movies database.

Usage:
    python3 scripts/llm/eval_m5_cost.py --lbug build/release/tools/shell/lbug \\
        --baseline ~/lbug_data/m5p1_build/tools/shell/lbug \\
        --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights.lbdb \\
        --out ~/lbug_data/m2f/results/m5_phase2
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers)
from eval_vangogh import direct_query  # noqa: E402

MODEL = "google/gemini-2.5-flash"
USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, stored_hits, "
         "prompt_tokens, completion_tokens;")
SELECTIVITY = "CALL semantic_selectivity() RETURN *;"
NEGATIVE = ("Does the movie review {{r.text}} express a negative opinion of the movie? "
            "{yes BOOLEAN}")
MUSIC = ("Is the music or the soundtrack of the movie discussed in the movie review {{r.text}}? "
         "{yes BOOLEAN}")
REVIEWS_2001 = "r.created_on STARTS WITH '2001' AND r.text IS NOT NULL"
EUROPE = "Is the airport with IATA code {{t.code}} in Europe? {yes BOOLEAN}"
ICELAND = "Is the airport with IATA code {{t.code}} in Iceland? {yes BOOLEAN}"
WEST_COAST = ("Is the airport with IATA code {{a.code}} in California, Oregon or Washington State? "
              "{yes BOOLEAN}")


def llm(prompt):
    return f"llm('{MODEL}', '{prompt}')"


def shell(binary, db, script, read_only=True):
    start = time.time()
    command = [binary, db, "-m", "csv", "-b"] + (["-r"] if read_only else [])
    proc = subprocess.run(command, input=script, text=True, capture_output=True)
    return bce.ANSI_RE.sub("", proc.stdout + proc.stderr), time.time() - start


def run(binary, db, query, prefix="CALL llm_persistent_cache=false;\n", read_only=True):
    # Fewer requests in flight than the default, so that the provider limits fewer of them; the
    # same for both binaries.
    script = (f"CALL llm_max_calls=1000000;\nCALL llm_threads=16;\n{prefix}{query}\n{USAGE}\n"
              f"{SELECTIVITY}\n")
    for attempt in range(4):
        output, wall = shell(binary, db, script, read_only)
        tables = bce.parse_tables(output)
        if "HTTP 429" not in output or attempt == 3:
            break
        # Rate-limited upstream: the whole run is repeated after a pause.
        time.sleep(120)
    if len(tables) < 3 or "Error:" in output:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-2][0], (int(v) for v in tables[-2][1])))
    estimates = [dict(zip(tables[-1][0], row)) for row in tables[-1][1:]]
    for estimate in estimates:
        # The model configuration in the printed predicate is long and the same everywhere.
        predicate = estimate.get("predicate", "")
        if predicate.startswith("_LLM_CALL({"):
            estimate["predicate"] = "_LLM_CALL(" + predicate[predicate.index("},") + 2:]
    return {"result": tables[-3], "usage": usage, "wall_s": round(wall, 1),
            "estimates": estimates}


def truth_fraction(binary, db, match, where, prompt):
    """Fraction of the rows of `match` WHERE `where` that the model passes, asked for all of them."""
    query = (f"{match} WHERE {where} RETURN count(*) AS n, "
             f"sum(CASE WHEN {llm(prompt)} THEN 1 ELSE 0 END) AS passed;")
    record = run(binary, db, f"CALL semantic_selectivity_samples=0;\n{query}")
    n, passed = (int(v) for v in record["result"][1])
    return {"n": n, "passed": passed, "fraction": passed / n if n else None}


def experiment_rare(args, binary):
    return run(binary, args.flights, direct_query(MODEL) + ";")


def experiment_answers(args, binary):
    with tempfile.TemporaryDirectory(dir=args.out) as scratch:
        db = os.path.join(scratch, "movies.lbdb")
        shutil.copy(args.movies, db)
        # Keep the answers of the common predicate, then run both.
        warm = run(binary, db, f"MATCH (r:Review) WHERE {REVIEWS_2001} AND {llm(NEGATIVE)} "
                               "RETURN count(*) AS n;", prefix="", read_only=False)
        both = run(binary, db, f"MATCH (r:Review) WHERE {REVIEWS_2001} AND {llm(NEGATIVE)} AND "
                               f"{llm(MUSIC)} RETURN count(*) AS n;", prefix="", read_only=False)
    return {"warm": warm, "both": both}


def experiment_direction(args, binary):
    new_york = run(binary, args.flights,
                   "MATCH (s:Airport)-[:FLIGHT*1..2]->(t:Airport) WHERE s.code IN ['JFK', 'LGA', "
                   f"'EWR'] AND {llm(EUROPE)} RETURN count(DISTINCT t) AS n;")
    # 17 airports start with BO, but STARTS WITH is estimated at 10% of 6,072; the rare end
    # predicate looks more selective. Their paths of one or two flights reach 1,966 airports.
    iceland = run(binary, args.flights,
                  "MATCH (s:Airport)-[:FLIGHT*1..2]->(t:Airport) WHERE s.code STARTS WITH 'BO' AND "
                  f"{llm(ICELAND)} RETURN count(DISTINCT t) AS n;")
    return {"new_york_europe": new_york, "bo_to_iceland": iceland}


def experiment_conditions(args, binary):
    query = (f"MATCH (a:Airport)-[:FLIGHT]->(b:Airport) WHERE a.gt_country = 'United States' AND "
             f"{llm(WEST_COAST)} AND b.gt_country = 'Canada' RETURN count(DISTINCT a) AS n;")
    return run(binary, args.flights, query)


EXPERIMENTS = {"rare": experiment_rare, "answers": experiment_answers,
               "direction": experiment_direction, "conditions": experiment_conditions}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--baseline", required=True, help="the binary before M5 phase 2")
    parser.add_argument("--movies", required=True)
    parser.add_argument("--flights", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--experiments", default="rare,answers,direction,conditions")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--truth", action="store_true",
                        help="also ask the model about every row behind the conditions estimate")
    args = parser.parse_args()
    for name in ("lbug", "baseline", "movies", "flights", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    results = {}
    for name in args.experiments.split(","):
        for repeat in range(args.repeats):
            for label, binary in (("before", args.baseline), ("after", args.lbug)):
                record = EXPERIMENTS[name](args, binary)
                results.setdefault(name, []).append(
                    {"label": label, "repeat": repeat, "record": record})
                print(json.dumps({"experiment": name, "label": label, "repeat": repeat,
                                  "record": record})[:4000], flush=True)
    if args.truth:
        results["truth_west_coast"] = truth_fraction(args.lbug, args.flights, "MATCH (a:Airport)",
                                                     "a.gt_country = 'United States'", WEST_COAST)
        print(json.dumps(results["truth_west_coast"]), flush=True)
    with open(os.path.join(args.out, f"cost_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
