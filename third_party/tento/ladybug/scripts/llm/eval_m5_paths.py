#!/usr/bin/env python3
"""M5 phase 3: graph traversal coverage (docs/llm_m5_phase3_design.md, docs/llm_m5_changes.md).

Runs the shortest path experiments with semantic_path_pruning off (the whole node table is judged
before the search, as shortest path searches did before phase 3; the end node predicate is not
handed to the search either) and on, and records the model usage, the wall time and the result:

* vangogh_sp: the direct Van Gogh route query (eval_vangogh.py) with shortest paths: from the New
  York airports, every airport after the start serves a European city with a Van Gogh museum.
* iceland_sp: shortest paths of up to three flights from the three New York airports to airports in
  Iceland, through airports in Europe.

The node predicate of a shortest path now applies to the intermediate nodes only; in both queries
the end node predicate implies it, so the results mean the same with either setting.

* same_answers: each shortest path query on a copy of the database that keeps answers, first with
  pruning off (the whole table is judged and the answers are kept), then with pruning on, which
  finds every answer stored: with the same answers the rows must be the same.

* inc: paths of one or two domestic US flights from Honolulu, judged per flight from its two
  airports ({{e, INC}}; FLIGHT has no properties). Before phase 3 a recursive pattern could not pass
  the relationship as a whole. Compared with the reachable airports by the ground-truth countries,
  and with {{e, EXC}}, which shows the model the flight without its airports.

Measured runs keep no answers across statements (llm_persistent_cache = false).

Usage:
    python3 scripts/llm/eval_m5_paths.py --lbug build/release/tools/shell/lbug \\
        --flights ~/lbug_data/m2f/flights.lbdb --out ~/lbug_data/m2f/results/m5_phase3
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
from eval_m5_cost import MODEL, llm, shell  # noqa: E402
from eval_vangogh import NEW_YORK, VAN_GOGH_CODE  # noqa: E402
import batch_context_experiment as bce  # noqa: E402

USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, prompt_tokens, "
         "completion_tokens;")
EUROPE = "Is the airport with IATA code {{n.code}} in Europe? {yes BOOLEAN}"
ICELAND = "Is the airport with IATA code {{t.code}} in Iceland? {yes BOOLEAN}"
DOMESTIC = ("Is the flight {{e, %s}} a domestic flight within the United States, i.e. are both of "
            "its airports in the United States? {yes BOOLEAN}")
SETTINGS = {"off": "CALL semantic_path_pruning=false;\n",
            "on": "CALL semantic_path_pruning=true;\n"}


def run(binary, db, query, settings, keep_answers=False):
    script = (f"CALL llm_max_calls=1000000;\nCALL llm_threads=16;\n"
              f"CALL llm_persistent_cache={'true' if keep_answers else 'false'};\n"
              f"{settings}{query}\n{USAGE}\n")
    for attempt in range(4):
        output, wall = shell(binary, db, script, read_only=not keep_answers)
        if "HTTP 429" not in output or attempt == 3:
            break
        # Rate-limited upstream: the whole run is repeated after a pause.
        time.sleep(120)
    tables = bce.parse_tables(output)
    if len(tables) < 2 or "Error:" in output:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    return {"result": tables[-2], "usage": usage, "wall_s": round(wall, 1)}


def vangogh_sp_query():
    return ("MATCH p = (s:Airport)-[f:FLIGHT* SHORTEST 1..3 (r, n | WHERE "
            f"{llm(VAN_GOGH_CODE % 'n')})]->(t:Airport) WHERE {llm(NEW_YORK)} AND "
            f"{llm(VAN_GOGH_CODE % 't')} RETURN properties(nodes(p), 'code') AS route;")


def iceland_sp_query():
    return ("MATCH (s:Airport)-[f:FLIGHT* SHORTEST 1..3 (r, n | WHERE "
            f"{llm(EUROPE)})]->(t:Airport) WHERE s.code IN ['JFK', 'LGA', 'EWR'] AND "
            f"{llm(ICELAND)} RETURN s.code, t.code, length(f);")


def inc_query(option):
    return ("MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE "
            f"{llm(DOMESTIC % option)})]->(t:Airport) WHERE s.code = 'HNL' RETURN DISTINCT t.code;")


def truth_domestic(binary, db):
    query = ("MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE n.gt_country = 'United States')]->"
             "(t:Airport) WHERE s.code = 'HNL' AND t.gt_country = 'United States' "
             "RETURN DISTINCT t.code;")
    record = run(binary, db, query, "")
    return {row[0] for row in record["result"][1:]}


def same_answers(args, queries):
    result = {}
    with tempfile.TemporaryDirectory(dir=args.out) as scratch:
        for name in ("vangogh_sp", "iceland_sp"):
            db = os.path.join(scratch, name + ".lbdb")
            shutil.copy(args.flights, db)
            runs = {label: run(args.lbug, db, queries[name], SETTINGS[label], keep_answers=True)
                    for label in ("off", "on")}
            rows = {label: sorted(tuple(row) for row in r["result"][1:])
                    for label, r in runs.items()}
            result[name] = {"same_rows": rows["off"] == rows["on"],
                            "num_rows": {label: len(r) for label, r in rows.items()},
                            "usage": {label: r["usage"] for label, r in runs.items()}}
    return result


def compare(found, truth):
    tp = len(found & truth)
    return {"found": len(found), "truth": len(truth), "true_positives": tp,
            "precision": round(tp / len(found), 3) if found else None,
            "recall": round(tp / len(truth), 3) if truth else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--flights", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--experiments", default="vangogh_sp,iceland_sp,inc,same_answers")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    for name in ("lbug", "flights", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    queries = {"vangogh_sp": vangogh_sp_query(), "iceland_sp": iceland_sp_query()}
    results = {}
    for name in args.experiments.split(","):
        if name == "same_answers":
            results[name] = same_answers(args, queries)
            print(json.dumps({"experiment": name, "record": results[name]}), flush=True)
            continue
        for repeat in range(args.repeats):
            if name == "inc":
                truth = truth_domestic(args.lbug, args.flights)
                for option in ("INC", "EXC"):
                    record = run(args.lbug, args.flights, inc_query(option), SETTINGS["on"])
                    found = {row[0] for row in record["result"][1:]}
                    record["quality"] = compare(found, truth)
                    record["result"] = sorted(found)
                    results.setdefault(name, []).append(
                        {"label": option, "repeat": repeat, "record": record})
                    print(json.dumps({"experiment": name, "label": option, "repeat": repeat,
                                      "usage": record["usage"], "wall_s": record["wall_s"],
                                      "quality": record["quality"]}), flush=True)
                continue
            for label in ("off", "on"):
                record = run(args.lbug, args.flights, queries[name], SETTINGS[label])
                results.setdefault(name, []).append(
                    {"label": label, "repeat": repeat, "record": record})
                print(json.dumps({"experiment": name, "label": label, "repeat": repeat,
                                  "record": record})[:4000], flush=True)
    with open(os.path.join(args.out, f"paths_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
