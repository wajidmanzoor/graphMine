#!/usr/bin/env python3
"""M5 evaluation: the programs before and after M5 on the same queries (docs/llm_m5_evaluation.md).

Programs, each run in a fresh shell process, alternating within each repeat:
  before  commit 850e12d4ab (--baseline): every M3 optimization and M5 phase 1. Phase 1 changes
          none of the queries below except the UNWIND and SET statements, which run there with
          semantic_batching off (one model call per row, as before M5);
  M5      the current program (--lbug), defaults.

Workloads (Gemini 2.5 Flash):
  M3 evaluation (eval_m3.py): vangogh, europe_paths, airport_country, reviews_two, coworkers,
          ldbc_chain
  phase 1 (eval_m5_batching.py): unwind_themes, set_country
  phase 2 (eval_m5_cost.py): reviews_known (the answers of one predicate kept by an earlier
          statement), bo_iceland (search direction), west_coast (sampling under a cheap condition);
          the rare start predicate is the vangogh query's
  phase 3 (eval_m5_paths.py): vangogh_sp, iceland_sp, and domestic_inc / domestic_exc (the
          relationship with and without its endpoints; the program before M5 cannot express it)

Quality against the true countries where there are some: europe_paths and airport_country as in the
M3 evaluation; bo_iceland, iceland_sp and the domestic flights by the airports' countries.

Measured runs keep no answers across statements (llm_persistent_cache = false), except in
reviews_known, which works on a copy of the movies database; set_country writes to a copy.

Usage:
    python3 scripts/llm/eval_m5.py --lbug build/release/tools/shell/lbug \\
        --baseline ~/lbug_data/m5p1_build/tools/shell/lbug \\
        --data ~/lbug_data --out ~/lbug_data/m2f/results/m5_evaluation
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers, EUROPE)
from eval_m3 import Workloads as M3Workloads  # noqa: E402
from eval_m3_rewrites import lit  # noqa: E402
from eval_m5_batching import SET, UNWIND  # noqa: E402
from eval_m5_cost import (ICELAND, MUSIC, NEGATIVE, REVIEWS_2001, WEST_COAST, llm,  # noqa: E402
                          shell)
from eval_m5_paths import (iceland_sp_query, inc_query, truth_domestic,  # noqa: E402
                           vangogh_sp_query)

USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, stored_hits, "
         "prompt_tokens, completion_tokens;")
SELECTIVITY = "CALL semantic_selectivity() RETURN *;"
NEW_YORK = "['JFK', 'LGA', 'EWR']"


def run(binary, db, query, settings="", read_only=True, persistent=False):
    script = (f"CALL llm_max_calls=1000000;\nCALL llm_threads=16;\n"
              f"CALL llm_persistent_cache={'true' if persistent else 'false'};\n"
              f"{settings}{query}\n{USAGE}\n{SELECTIVITY}\n")
    for attempt in range(4):
        output, wall = shell(binary, db, script, read_only)
        if "HTTP 429" not in output or attempt == 3:
            break
        # Rate-limited upstream: the whole run is repeated after a pause.
        time.sleep(120)
    tables = bce.parse_tables(output)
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


def compare(found, truth):
    tp = len(found & truth)
    return {"found": len(found), "truth": len(truth), "true_positives": tp,
            "precision": round(tp / len(found), 3) if found else None,
            "recall": round(tp / len(truth), 3) if truth else None}


class Workloads:
    def __init__(self, args):
        self.args = args
        self.m3 = M3Workloads(args)
        self.dbs = self.m3.dbs
        self._truth = {}

    def all(self):
        """(name, programs, function(binary, program) -> record); programs: before, M5."""
        both = ("before", "M5")
        workloads = [(name, both, self.m3_workload(db_key, query, summarize))
                     for name, db_key, query, _, summarize in self.m3.all()]
        workloads += [
            ("unwind_themes", both, self.unwind_themes),
            ("set_country", both, self.set_country),
            ("reviews_known", both, self.reviews_known),
            ("bo_iceland", both, self.bo_iceland),
            ("west_coast", both, self.west_coast),
            ("vangogh_sp", both, self.vangogh_sp),
            ("iceland_sp", both, self.iceland_sp),
            ("domestic_inc", ("M5",), lambda binary, program: self.domestic(binary, "INC")),
            ("domestic_exc", ("M5",), lambda binary, program: self.domestic(binary, "EXC")),
        ]
        return workloads

    # --- the M3 evaluation's queries --------------------------------------------------------
    def m3_workload(self, db_key, query, summarize):
        def function(binary, program):
            record = run(binary, self.dbs[db_key], query)
            record.update(summarize(record.pop("result")))
            return record
        return function

    # --- phase 1 ----------------------------------------------------------------------------
    @staticmethod
    def batching(program):
        return "CALL semantic_batching=false;\n" if program == "before" else ""

    def unwind_themes(self, binary, program):
        record = run(binary, self.dbs["movies"], UNWIND, self.batching(program))
        header, row = record.pop("result")[:2]
        record.update({k: int(v) for k, v in zip(header, row)})
        return record

    def set_country(self, binary, program):
        with tempfile.TemporaryDirectory(dir=self.args.out) as scratch:
            db = os.path.join(scratch, "flights_code.lbdb")
            shutil.copy(self.dbs["flights_code"], db)
            query = SET.rstrip(";") + " RETURN count(*) AS rows, count(a.country) AS written;"
            record = run(binary, db, query, "ALTER TABLE Airport ADD country STRING;\n" +
                         self.batching(program), read_only=False)
        header, row = record.pop("result")[:2]
        record.update({k: int(v) for k, v in zip(header, row)})
        return record

    # --- phase 2 ----------------------------------------------------------------------------
    def reviews_known(self, binary, program):
        with tempfile.TemporaryDirectory(dir=self.args.out) as scratch:
            db = os.path.join(scratch, "movies.lbdb")
            shutil.copy(self.dbs["movies"], db)
            # Keep the answers of the common predicate, then run both.
            warm = run(binary, db, f"MATCH (r:Review) WHERE {REVIEWS_2001} AND {llm(NEGATIVE)} "
                                   "RETURN count(*) AS n;", read_only=False, persistent=True)
            record = run(binary, db, f"MATCH (r:Review) WHERE {REVIEWS_2001} AND {llm(NEGATIVE)} "
                                     f"AND {llm(MUSIC)} RETURN count(*) AS n;", read_only=False,
                         persistent=True)
        record["n"] = int(record.pop("result")[1][0])
        record["warm"] = {"usage": warm["usage"], "wall_s": warm["wall_s"],
                          "n": int(warm["result"][1][0])}
        return record

    def bo_iceland(self, binary, program):
        record = run(binary, self.dbs["flights"],
                     "MATCH (s:Airport)-[:FLIGHT*1..2]->(t:Airport) WHERE s.code STARTS WITH 'BO' "
                     f"AND {llm(ICELAND)} RETURN DISTINCT t.code;")
        found = {row[0] for row in record.pop("result")[1:]}
        record["result"] = sorted(found)
        record["quality"] = compare(found, self.truth_bo_iceland())
        return record

    def west_coast(self, binary, program):
        record = run(binary, self.dbs["flights"],
                     "MATCH (a:Airport)-[:FLIGHT]->(b:Airport) WHERE "
                     f"a.gt_country = 'United States' AND {llm(WEST_COAST)} AND "
                     "b.gt_country = 'Canada' "
                     "RETURN count(DISTINCT a) AS n;")
        record["n"] = int(record.pop("result")[1][0])
        return record

    # --- phase 3 ----------------------------------------------------------------------------
    def vangogh_sp(self, binary, program):
        record = run(binary, self.dbs["flights"], vangogh_sp_query())
        record.update(self.m3.routes_summary(record.pop("result")))
        return record

    def iceland_sp(self, binary, program):
        record = run(binary, self.dbs["flights"], iceland_sp_query())
        rows = record.pop("result")[1:]
        found = {(s, t) for s, t, _ in rows}
        record["rows"] = len(rows)
        record["result"] = sorted(rows)
        record["quality"] = compare(found, self.truth_iceland_sp())
        return record

    def domestic(self, binary, option):
        record = run(binary, self.dbs["flights"], inc_query(option))
        found = {row[0] for row in record.pop("result")[1:]}
        record["result"] = sorted(found)
        record["quality"] = compare(found, self.truth_domestic())
        return record

    # --- ground truth (flights.lbdb keeps the true countries; the prompts read only codes) ----
    def truth_rows(self, query):
        output, _ = bce.run_shell(self.args.lbug, self.dbs["flights"], query)
        return bce.parse_tables(output)[0][1:]

    def truth_bo_iceland(self):
        if "bo_iceland" not in self._truth:
            self._truth["bo_iceland"] = {row[0] for row in self.truth_rows(
                "MATCH (s:Airport)-[:FLIGHT*1..2]->(t:Airport) WHERE s.code STARTS WITH 'BO' AND "
                "t.gt_country = 'Iceland' RETURN DISTINCT t.code;")}
        return self._truth["bo_iceland"]

    def truth_iceland_sp(self):
        if "iceland_sp" not in self._truth:
            self._truth["iceland_sp"] = {(s, t) for s, t, _ in self.truth_rows(
                "MATCH (s:Airport)-[f:FLIGHT* SHORTEST 1..3 (r, n | WHERE n.gt_country IN "
                f"{lit(sorted(bce.EUROPE))})]->(t:Airport) WHERE s.code IN {NEW_YORK} AND "
                "t.gt_country = 'Iceland' RETURN s.code, t.code, length(f);")}
        return self._truth["iceland_sp"]

    def truth_domestic(self):
        if "domestic" not in self._truth:
            self._truth["domestic"] = truth_domestic(self.args.lbug, self.dbs["flights"])
        return self._truth["domestic"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--baseline", required=True, help="the program before M5 phases 2 and 3")
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workloads", default="")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    for name in ("lbug", "baseline", "data", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    binaries = {"before": args.baseline, "M5": args.lbug}
    out_path = os.path.join(args.out, f"results_{int(time.time())}.json")
    workloads = Workloads(args)
    results = []
    for repeat in range(args.repeats):
        for name, programs, function in workloads.all():
            if args.workloads and name not in args.workloads.split(","):
                continue
            for program in programs:
                try:
                    record = {"workload": name, "program": program, "repeat": repeat,
                              **function(binaries[program], program)}
                except Exception as error:  # noqa: BLE001  (record and go on)
                    record = {"workload": name, "program": program, "repeat": repeat,
                              "error": str(error)[-1000:]}
                results.append(record)
                print(json.dumps(record)[:3000], flush=True)
                with open(out_path, "w") as f:
                    json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
