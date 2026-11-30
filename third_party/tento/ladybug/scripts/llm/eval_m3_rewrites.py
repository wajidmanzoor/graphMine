#!/usr/bin/env python3
"""M3 phase 3: plan-time rewrites of semantic predicates on OpenFlights (docs/llm_m3_changes.md).

Two experiments, each run with the rewrite on and off where that is affordable:

* join: "is the airport {{a.code}} located in {{c.name}}" over airports x countries. Without
  semantic join decomposition every pair is a model input; with it, the predicate becomes an
  equality of a country extracted from each airport and a country name normalized from each
  country row. Ground truth: Airport.gt_country. A subset (200 airports x their countries) is run
  both ways; the whole table (6,072 x 235) only with the rewrite.
* path: "is {{p}} a trip on which every stop after the start is in Europe" for paths from JFK.
  Without semantic path decomposition every path is a model input; with it, the predicate becomes
  conditions on the end node and on every intermediate node, judged during the path search.
  Ground truth: gt_country in Europe. Paths of one to two flights are run both ways; one to three
  flights (about 830,000 paths) only with the rewrite. The model must not see the ground truth,
  which {{p}} would serialize with every airport, so these queries run on --path-db, a copy of the
  graph whose airports have only a code.

* planner: the planner's decision for a few path and join questions, some decomposable and some
  not, each asked in several processes (the answer is cached per process). Needs --base-url
  pointing at scripts/llm/planner_log_proxy.py and --planner-log naming its log.

Usage:
    python3 scripts/llm/eval_m3_rewrites.py --lbug build/release/tools/shell/lbug \
        --db ~/lbug_data/m2f/flights_country.lbdb --path-db ~/lbug_data/m2f/flights_code.lbdb \
        --out ~/lbug_data/m2f/results/m3_phase3
--db is flights.lbdb plus a Country(name) table filled from the distinct gt_country values;
--path-db has Airport(code) and FLIGHT only, copied from it.
"""

import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers, EUROPE list)

MODEL = "google/gemini-2.5-flash"
JOIN_PROMPT = ("Is the airport with IATA code {{a.code}} located in the country {{c.name}}? "
               "{yes BOOLEAN}")
PATH_PROMPT = ("Is {{p}} a trip on which every stop after the start is an airport located in "
               "Europe? {yes BOOLEAN}")
USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, prompt_tokens, "
         "completion_tokens;")


def run(args, statements, db=None):
    # Measured runs must not reuse answers kept by earlier runs (llm_persistent_cache).
    setup = "CALL llm_max_calls=1000000;\nCALL llm_persistent_cache=false;\n"
    if args.base_url:
        setup += f"CALL llm_base_url='{args.base_url}';\n"
    script = setup + "\n".join(statements) + "\n" + USAGE + "\n"
    output, wall = bce.run_shell(args.lbug, db or args.db, script)
    tables = bce.parse_tables(output)
    if len(tables) < 2:
        raise RuntimeError(output[-3000:])
    usage = dict(zip(tables[-1][0], (int(v) for v in tables[-1][1])))
    return tables[-2], usage, wall, output


def lit(values):
    return "[" + ", ".join("'" + v.replace("'", "\\'") + "'" for v in values) + "]"


def f1(predicted, truth):
    tp = len(predicted & truth)
    precision = tp / len(predicted) if predicted else 0.0
    recall = tp / len(truth) if truth else 0.0
    return {"tp": tp, "predicted": len(predicted), "truth": len(truth),
            "precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3)
            if precision + recall else 0.0}


def join_experiment(args, results):
    output, _ = bce.run_shell(args.lbug, args.db,
                              "MATCH (a:Airport) RETURN a.code AS k, a.gt_country AS g;")
    gold = {k: g for k, g in bce.parse_tables(output)[0][1:]}
    codes = sorted(gold, key=lambda k: hashlib.md5(f"join:{k}".encode()).hexdigest())[:200]
    countries = sorted({gold[k] for k in codes if gold[k]})
    cases = [("join_subset", codes, countries, mode) for mode in ("off", "on")]
    cases.append(("join_full", None, None, "on"))
    for name, subset_codes, subset_countries, mode in cases:
        where = []
        if subset_codes is not None:
            where += [f"a.code IN {lit(subset_codes)}", f"c.name IN {lit(subset_countries)}"]
        where.append(f"llm('{MODEL}', '{JOIN_PROMPT}')")
        statements = [f"CALL semantic_join_decomposition={'true' if mode == 'on' else 'false'};",
                      f"MATCH (a:Airport), (c:Country) WHERE {' AND '.join(where)} "
                      "RETURN a.code, c.name;"]
        table, usage, wall, _ = run(args, statements)
        predicted = {(a, c) for a, c in table[1:]}
        keys = gold if subset_codes is None else {k: gold[k] for k in subset_codes}
        truth = {(k, g) for k, g in keys.items() if g}
        results[f"{name}_{mode}"] = {"usage": usage, "wall_s": round(wall, 1),
                                     "pairs": len(keys) * (len(subset_countries) if
                                                           subset_countries else 235),
                                     "quality": f1(predicted, truth)}
        print(name, mode, results[f"{name}_{mode}"], flush=True)


# (name, question, expected decision); {{p}} is a path from JFK of one to three flights.
PLANNER_PATH_QUESTIONS = [
    ("europe", PATH_PROMPT, "end + intermediate all"),
    ("van_gogh", "Is {{p}} a trip on which every stop after the start is in a city with a museum "
                 "that shows Van Gogh paintings? {yes BOOLEAN}", "end + intermediate all"),
    ("connection_japan", "Does {{p}} have at least one connection (a stop strictly between the "
                         "start and the end) in Japan? {yes BOOLEAN}", "intermediate any"),
    ("na_to_asia", "Does {{p}} start in North America and end in Asia? {yes BOOLEAN}",
     "start + end"),
    ("country_changes", "Does {{p}} change country at most once? {yes BOOLEAN}", "no"),
    ("same_country", "Are all airports of {{p}} in the same country? {yes BOOLEAN}", "no"),
    ("tourist", "Is {{p}} a reasonable itinerary for a tourist? {yes BOOLEAN}", "no"),
]
# (name, question about a:Airport and c:Country, expected decision).
PLANNER_JOIN_QUESTIONS = [
    ("in_country", JOIN_PROMPT, "yes"),
    ("same_continent", "Is the airport with IATA code {{a.code}} on the same continent as the "
                       "country {{c.name}}? {yes BOOLEAN}", "yes"),
    ("larger_country", "Is the country {{c.name}} larger in area than the country of the airport "
                       "with IATA code {{a.code}}? {yes BOOLEAN}", "no"),
    ("border", "Does the country {{c.name}} share a land border with the country of the airport "
               "with IATA code {{a.code}}? {yes BOOLEAN}", "no"),
]


def planner_experiment(args, results):
    def ask(db, query):
        before = os.path.getsize(args.planner_log) if os.path.exists(args.planner_log) else 0
        bce.run_shell(args.lbug, db, f"CALL llm_base_url='{args.base_url}';\nEXPLAIN {query}\n")
        with open(args.planner_log) as f:
            f.seek(before)
            lines = f.readlines()
        replies = []
        for line in lines:
            content = json.loads(line)["response"]["choices"][0]["message"]["content"]
            replies.append(json.loads(content))
        return replies

    cases = [(name, args.path_db, "MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3]->(t:Airport) "
              f"WHERE s.code = 'JFK' AND llm('{MODEL}', '{q}') RETURN count(*);", expected)
             for name, q, expected in PLANNER_PATH_QUESTIONS]
    cases += [(name, args.db, f"MATCH (a:Airport), (c:Country) WHERE llm('{MODEL}', '{q}') "
               "RETURN count(*);", expected) for name, q, expected in PLANNER_JOIN_QUESTIONS]
    for name, db, query, expected in cases:
        answers = [ask(db, query) for _ in range(args.repeats)]
        results[f"planner_{name}"] = {"expected": expected, "answers": answers}
        for replies in answers:
            for r in replies:
                parts = {k: r[k] for k in ("comparison", "start", "end", "intermediate",
                                           "intermediate_quantifier", "edges", "left", "right",
                                           "values") if r.get(k)}
                print(name, f"expected={expected}", r["decomposable"], parts, flush=True)


def path_experiment(args, results):
    europe = sorted(bce.EUROPE)
    ambiguous = sorted(bce.AMBIGUOUS)
    for hops, modes in ((2, ("off", "on")), (3, ("on",))):
        # Ground truth: every stop after the start in Europe. Paths through an airport of an
        # ambiguous country are left out of both sides.
        truth_query = (f"MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..{hops} (r, n | WHERE "
                       f"n.gt_country IN {lit(europe)})]->(t:Airport) WHERE s.code = 'JFK' AND "
                       f"t.gt_country IN {lit(europe)} "
                       "RETURN properties(nodes(p), 'code') AS route;")
        output, _ = bce.run_shell(args.lbug, args.db, truth_query)
        truth = {row[0] for row in bce.parse_tables(output)[0][1:]}
        output, _ = bce.run_shell(args.lbug, args.db,
                                  f"MATCH (a:Airport) WHERE a.gt_country IN {lit(ambiguous)} "
                                  "RETURN a.code;")
        ambiguous_codes = {row[0] for row in bce.parse_tables(output)[0][1:]}

        def clean(routes):
            return {r for r in routes
                    if not any(code in ambiguous_codes for code in r.strip("[]").split(","))}

        for mode in modes:
            setting = "true" if mode == "on" else "false"
            statements = [f"CALL semantic_path_decomposition={setting};",
                          f"MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..{hops}]->(t:Airport) "
                          f"WHERE s.code = 'JFK' AND llm('{MODEL}', '{PATH_PROMPT}') "
                          "RETURN properties(nodes(p), 'code') AS route;"]
            table, usage, wall, _ = run(args, statements, args.path_db)
            predicted = {row[0] for row in table[1:]}
            key = f"path_{hops}hops_{mode}"
            results[key] = {"usage": usage, "wall_s": round(wall, 1), "routes": len(predicted),
                            "quality": f1(clean(predicted), clean(truth))}
            print(key, results[key], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--path-db", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--experiments", default="join,path")
    parser.add_argument("--base-url", default="",
                        help="e.g. a local proxy that logs the planner's questions and answers")
    parser.add_argument("--planner-log", default="")
    parser.add_argument("--repeats", type=int, default=5, help="processes per planner question")
    args = parser.parse_args()
    args.db = os.path.expanduser(args.db)
    args.path_db = os.path.expanduser(args.path_db)
    args.out = os.path.expanduser(args.out)
    os.makedirs(args.out, exist_ok=True)
    results = {}
    if "join" in args.experiments:
        join_experiment(args, results)
    if "path" in args.experiments:
        path_experiment(args, results)
    if "planner" in args.experiments:
        planner_experiment(args, results)
    with open(os.path.join(args.out, f"results_{int(time.time())}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
