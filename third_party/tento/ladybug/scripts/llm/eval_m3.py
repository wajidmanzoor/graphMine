#!/usr/bin/env python3
"""M3 evaluation: the M3 optimizations on and off on the same queries (docs/llm_m3_evaluation.md).

Configurations, each a fresh read-only shell process:
  M2      every M3 optimization off: llm_share_cache, semantic_path_pruning,
          semantic_path_decomposition and semantic_join_decomposition false,
          semantic_selectivity_samples 0;
  M3      the defaults;
  M3-<x>  the defaults with one optimization x off.
The answer store (phase 5) is off everywhere, so that every run starts cold; eval_m3_answer_store.py
measures it. Phase 1's JSON serialization has no switch and is the same in all configurations.

Workloads (Gemini 2.5 Flash):
  vangogh          Van Gogh routes from New York, three llm() predicates (eval_vangogh.py)
  europe_paths     {{p}} predicate on paths from JFK of one or two flights (eval_m3_rewrites.py),
                   on airports with codes only; F1 against the countries of the airports
  airport_country  airports x countries, "is the airport in the country", 200 airports and their
                   69 countries; F1 against the airports' countries
  reviews_two      two predicates on the 2,941 reviews of 2001 (eval_m3_selectivity.py)
  coworkers        two-hop coworkers of an actress on SemanticMovies, an llm() predicate on every
                   credit (relationship) of the path
  ldbc_chain       friends within three hops of a person on LDBC SNB SF0.1, every person on the
                   path and at the end with a common Chinese given name

Usage:
    python3 scripts/llm/eval_m3.py --lbug build/release/tools/shell/lbug \\
        --data ~/lbug_data --out ~/lbug_data/m2f/results/m3_evaluation
"""

import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers, EUROPE, AMBIGUOUS)
from eval_m3_rewrites import JOIN_PROMPT, PATH_PROMPT, f1, lit  # noqa: E402
from eval_m3_selectivity import ORDERING_QUERY  # noqa: E402
from eval_vangogh import direct_query  # noqa: E402

MODEL = "google/gemini-2.5-flash"
USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, prompt_tokens, completion_tokens;")
FEATURES = {
    "share": "CALL llm_share_cache=false;",
    "pruning": "CALL semantic_path_pruning=false;",
    "path_decomposition": "CALL semantic_path_decomposition=false;",
    "join_decomposition": "CALL semantic_join_decomposition=false;",
    "sampling": "CALL semantic_selectivity_samples=0;",
}
CHINESE = "Is {{%s.firstName}} a common Chinese given name? {yes BOOLEAN}"
ACTING = "Is the film credit {{e {.role, .note}}} an acting part on screen? {yes BOOLEAN}"


def llm(prompt):
    return f"llm('{MODEL}', '{prompt}')"


class Workloads:
    """The queries, their databases and how to score their results."""

    def __init__(self, args):
        self.args = args
        data = args.data
        self.dbs = {"flights": f"{data}/m2f/flights.lbdb",
                    "flights_code": f"{data}/m2f/flights_code.lbdb",
                    "flights_country": f"{data}/m2f/flights_country.lbdb",
                    "movies": f"{data}/semantic_movies.lbdb",
                    "ldbc": f"{data}/m2f/ldbc.lbdb"}
        self._truth = {}

    def all(self):
        return [
            ("vangogh", "flights", direct_query(MODEL) + ";", ["share", "pruning", "sampling"],
             self.routes_summary),
            ("europe_paths", "flights_code",
             "MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2]->(t:Airport) WHERE s.code = 'JFK' "
             f"AND {llm(PATH_PROMPT)} RETURN properties(nodes(p), 'code') AS route;",
             ["path_decomposition", "pruning"], self.europe_quality),
            ("airport_country", "flights_country", self.join_query(),
             ["join_decomposition"], self.join_quality),
            ("reviews_two", "movies", ORDERING_QUERY, ["sampling"],
             lambda table: {"n": int(table[1][0])}),
            ("coworkers", "movies",
             f"MATCH p = (a:Person)-[w:WORKED_ON* 2..2 (e, n | WHERE {llm(ACTING)})]-(b:Person) "
             "WHERE a.name = 'Flowers, Bess' RETURN count(*) AS paths, count(DISTINCT b) AS end_nodes;",
             ["pruning"], self.count_summary),
            ("ldbc_chain", "ldbc",
             f"MATCH p = (a:Person)-[k:knows* ACYCLIC 1..3 (r, n | WHERE {llm(CHINESE % 'n')})]-"
             f"(b:Person) WHERE a.id = 19791209301138 AND {llm(CHINESE % 'b')} "
             "RETURN count(*) AS paths, count(DISTINCT b) AS end_nodes;",
             ["pruning", "share"], self.count_summary),
        ]

    # --- airports x countries -------------------------------------------------------------
    def gold_countries(self):
        if "gold" not in self._truth:
            output, _ = bce.run_shell(self.args.lbug, self.dbs["flights_country"],
                                      "MATCH (a:Airport) RETURN a.code AS k, a.gt_country AS g;")
            self._truth["gold"] = {k: g for k, g in bce.parse_tables(output)[0][1:]}
        return self._truth["gold"]

    def join_subset(self):
        gold = self.gold_countries()
        codes = sorted(gold, key=lambda k: hashlib.md5(f"join:{k}".encode()).hexdigest())[:200]
        return codes, sorted({gold[k] for k in codes if gold[k]})

    def join_query(self):
        codes, countries = self.join_subset()
        return (f"MATCH (a:Airport), (c:Country) WHERE a.code IN {lit(codes)} AND c.name IN "
                f"{lit(countries)} AND {llm(JOIN_PROMPT)} RETURN a.code, c.name;")

    def join_quality(self, table):
        gold = self.gold_countries()
        codes, _ = self.join_subset()
        truth = {(k, gold[k]) for k in codes if gold[k]}
        return {"quality": f1({(a, c) for a, c in table[1:]}, truth)}

    # --- paths from JFK within Europe -------------------------------------------------------
    def europe_truth(self):
        if "europe" not in self._truth:
            europe = sorted(bce.EUROPE)
            query = (f"MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2 (r, n | WHERE n.gt_country IN "
                     f"{lit(europe)})]->(t:Airport) WHERE s.code = 'JFK' AND t.gt_country IN "
                     f"{lit(europe)} RETURN properties(nodes(p), 'code') AS route;")
            output, _ = bce.run_shell(self.args.lbug, self.dbs["flights_country"], query)
            truth = {row[0] for row in bce.parse_tables(output)[0][1:]}
            output, _ = bce.run_shell(self.args.lbug, self.dbs["flights_country"],
                                      f"MATCH (a:Airport) WHERE a.gt_country IN "
                                      f"{lit(sorted(bce.AMBIGUOUS))} RETURN a.code;")
            ambiguous = {row[0] for row in bce.parse_tables(output)[0][1:]}
            self._truth["europe"] = (truth, ambiguous)
        return self._truth["europe"]

    def europe_quality(self, table):
        truth, ambiguous = self.europe_truth()

        def clean(routes):
            return {r for r in routes
                    if not any(code in ambiguous for code in r.strip("[]").split(","))}

        predicted = {row[0] for row in table[1:]}
        return {"routes": len(predicted), "quality": f1(clean(predicted), clean(truth))}

    # --- summaries without ground truth ---------------------------------------------------
    @staticmethod
    def routes_summary(table):
        return {"routes": len(table) - 1,
                "ends": len({r[0].strip("[]").split(",")[-1] for r in table[1:]})}

    @staticmethod
    def count_summary(table):
        return dict(zip(table[0], (int(v) for v in table[1])))


def run(args, db, settings, query):
    script = ("CALL llm_max_calls=1000000;\nCALL llm_persistent_cache=false;\n" +
              "".join(s + "\n" for s in settings) + query + "\n" + USAGE + "\n")
    output, wall = bce.run_shell(args.lbug, db, script)
    tables = bce.parse_tables(output)
    if len(tables) < 2:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    return tables[-2], usage, round(wall, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workloads", default="")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    args.data = os.path.expanduser(args.data)
    args.out = os.path.expanduser(args.out)
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, f"results_{int(time.time())}.json")
    workloads = Workloads(args)
    results = []
    for name, db_key, query, ablations, summarize in workloads.all():
        if args.workloads and name not in args.workloads.split(","):
            continue
        configs = [("M2", list(FEATURES.values())), ("M3", [])]
        configs += [(f"M3-{feature}", [FEATURES[feature]]) for feature in ablations]
        for repeat in range(args.repeats):
            for config, settings in configs:
                try:
                    table, usage, wall = run(args, workloads.dbs[db_key], settings, query)
                    record = {"workload": name, "config": config, "repeat": repeat,
                              "usage": usage, "wall_s": wall, **summarize(table)}
                except Exception as error:  # noqa: BLE001  (record and go on)
                    record = {"workload": name, "config": config, "repeat": repeat,
                              "error": str(error)[-500:]}
                results.append(record)
                print(json.dumps(record), flush=True)
                with open(out_path, "w") as f:
                    json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
