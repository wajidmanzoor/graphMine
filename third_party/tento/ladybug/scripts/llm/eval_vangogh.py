#!/usr/bin/env python3
"""M2f: the Van Gogh route scenario on the OpenFlights graph (docs/llm_roadmap.md, section 3.7).

Starting from New York, find routes of one to three flights on which every airport after the start
is in a European city with works by Vincent van Gogh on display. The graph has airport codes and
flights only (scripts/llm/load_openflights.py); everything about cities comes from the model.

Two ways to run it, each on a fresh copy of the database:
  direct       one path query that calls llm() on the start, on every hop (n) and on the end (t);
  materialize  (1) llm() maps every airport to its city, country and continent, written with SET;
               (2) llm() decides for every European city whether it shows Van Gogh works, written
               with SET; (3) a plain path query over the stored properties.

Also reported: how well step 1 recovers OpenFlights' own city and country (gt_city, gt_country),
how much the two ways agree, and how many airports a traversal actually has to label, which
bounds what labelling only the airports a traversal reaches (M3) could save.

Usage:
    python3 scripts/llm/eval_vangogh.py run --db ~/lbug_data/m2f/flights.lbdb \
        --out ~/lbug_data/m2f/results/vangogh --lbug ~/lbug_data/m2f/bin/lbug-m2f \
        [--lbug-m1 ~/lbug_data/m2f/bin/lbug-m1] --ways direct:CO,materialize --repeat 3
    python3 scripts/llm/eval_vangogh.py report --out ~/lbug_data/m2f/results/vangogh
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_m2f import CONFIGS, USAGE_COLUMNS, describe_llm_placement, parse_plan, parse_table, \
    run_shell, split_statements  # noqa: E402

MODEL = "google/gemini-2.5-flash"
VAN_GOGH_CODE = ("Is the city served by the airport with IATA code {{%s.code}} in Europe, and does a "
                 "museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}")
NEW_YORK = "Does the airport with IATA code {{s.code}} serve New York City? {yes BOOLEAN}"
# No apostrophes in prompts: they would end the Cypher string literal.
CITY = ("For the airport with IATA code {{a.code}}, give the main {city STRING} it serves (for an "
        "airport of a large metropolitan area, the main city of that area), its {country STRING} "
        "and its {continent STRING}")
VAN_GOGH_CITY = ("Do museums or galleries in {{a.city}}, {{a.country}} exhibit works by Vincent van "
                 "Gogh? Answer {yes BOOLEAN} and list those {museums STRING[]}")
USAGE = "CALL llm_usage() RETURN *;"
RESET = "CALL llm_usage() RETURN calls;"


def llm(model, prompt):
    return f"llm('{model}', '{prompt}')"


def direct_query(model):
    return ("MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE "
            f"{llm(model, VAN_GOGH_CODE % 'n')})]->(t:Airport) WHERE {llm(model, NEW_YORK)} AND "
            f"{llm(model, VAN_GOGH_CODE % 't')} RETURN properties(nodes(p), 'code') AS route")


def materialize_steps(model):
    return [
        ("airport -> city",
         "ALTER TABLE Airport ADD city STRING; ALTER TABLE Airport ADD country STRING; "
         "ALTER TABLE Airport ADD continent STRING; ALTER TABLE Airport ADD van_gogh BOOLEAN; "
         "ALTER TABLE Airport ADD museums STRING[];",
         f"MATCH (a:Airport) WITH a, {llm(model, CITY)} AS info SET a.city = info.city, "
         "a.country = info.country, a.continent = info.continent"),
        ("city -> Van Gogh", None,
         "MATCH (a:Airport) WHERE a.continent = 'Europe' WITH a, "
         f"{llm(model, VAN_GOGH_CITY)} AS vg SET a.van_gogh = vg.yes, a.museums = vg.museums"),
        ("route query", None,
         "MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE n.van_gogh)]->(t:Airport) "
         "WHERE s.city CONTAINS 'New York' AND t.van_gogh "
         "RETURN properties(nodes(p), 'code') AS route"),
    ]


def run_statements(binary, db, statements, read_only):
    """Runs the statements and returns, per statement, its result rows and execution seconds."""
    args = [binary, db, "-m", "csv", "-b"] + (["-r"] if read_only else [])
    start = time.time()
    proc = subprocess.run(args, input="\n".join(statements), text=True, capture_output=True)
    wall = time.time() - start
    output = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", proc.stdout + proc.stderr)
    blocks = split_statements(output, len(statements))
    if blocks is None or "Error" in output:
        error = next((line for line in output.splitlines() if "Error" in line), "unexpected output")
        raise RuntimeError(error)
    return [(parse_table(text), seconds / 1000) for text, seconds in blocks], wall, output


def usage_of(table):
    header, rows = table
    return {k: int(v) for k, v in zip(header, rows[0])}


def run_direct(args, config_name, rep):
    config = CONFIGS[config_name]
    binary = args.lbug_m1 if config["binary"] == "m1" else args.lbug
    settings = ["CALL llm_max_calls=200000;", "CALL llm_persistent_cache=false;"] + \
        [f"CALL {s};" for s in config["settings"]]
    query = direct_query(args.model)
    plan_output, _ = run_shell(binary, args.db, "\n".join(settings + [f"EXPLAIN LOGICAL {query};"]))
    placement = describe_llm_placement(parse_plan(plan_output))
    results, wall, output = run_statements(binary, args.db, settings + [RESET, query + ";", USAGE],
                                           read_only=True)
    (header, rows), seconds = results[-2]
    routes = sorted(rows)
    return dict(way="direct", config=config_name, rep=rep, placement=placement,
                routes=len(routes), exec_s=round(seconds, 2), wall_s=round(wall, 2),
                **usage_of(results[-1][0])), dict(routes=routes), output


def run_materialize(args, rep):
    work = tempfile.mkdtemp(prefix="vangogh-", dir=os.path.dirname(args.out.rstrip("/")))
    db = os.path.join(work, "flights.lbdb")
    shutil.copy(args.db, db)
    if os.path.exists(args.db + ".wal"):
        shutil.copy(args.db + ".wal", db + ".wal")
    record = dict(way="materialize", config="CO", rep=rep, steps=[])
    outputs = []
    try:
        for name, prepare, statement in materialize_steps(args.model):
            statements = ["CALL llm_max_calls=200000;", "CALL llm_persistent_cache=false;"]
            if prepare:
                statements += [s.strip() + ";" for s in prepare.split(";") if s.strip()]
            statements += [RESET, statement + ";", USAGE]
            results, wall, output = run_statements(args.lbug, db, statements, read_only=False)
            outputs.append(output)
            (header, rows), seconds = results[-2]
            step = dict(step=name, exec_s=round(seconds, 2), **usage_of(results[-1][0]))
            if name == "route query":
                step["routes"] = len(rows)
                routes = sorted(rows)
            record["steps"].append(step)
        labels, _, output = run_statements(args.lbug, db, [
            "MATCH (a:Airport) RETURN a.code, a.gt_city, a.gt_country, a.city, a.country, "
            "a.continent, a.van_gogh, a.museums;",
            # Airports whose label a traversal from New York has to know: every airport reached
            # through Van Gogh airports, i.e. a candidate for n or t.
            "MATCH (s:Airport)-[:FLIGHT* ACYCLIC 1..3 (r, n | WHERE n.van_gogh)]->(t:Airport) "
            "WHERE s.city CONTAINS 'New York' RETURN count(DISTINCT t) AS reached;",
            "MATCH (s:Airport) WHERE s.city CONTAINS 'New York' RETURN collect(s.code) AS start_codes;"],
            read_only=True)
        outputs.append(output)
        (_, label_rows), _ = labels[0]
        record["reached"] = int(labels[1][0][1][0][0])
        record["starts"] = labels[2][0][1][0][0]
        record["exec_s"] = round(sum(s["exec_s"] for s in record["steps"]), 2)
        for column in USAGE_COLUMNS:
            record[column] = sum(s.get(column, 0) for s in record["steps"])
        record["routes"] = record["steps"][-1]["routes"]
        return record, dict(routes=routes, labels=label_rows), "\n".join(outputs)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_run(args):
    os.makedirs(args.out, exist_ok=True)
    runs_path = os.path.join(args.out, "runs.jsonl")
    done = set()
    if os.path.exists(runs_path):
        with open(runs_path) as f:
            for line in f:
                r = json.loads(line)
                done.add((r["way"], r["config"], r["rep"]))
    for rep in range(1, args.repeat + 1):
        for way in args.ways.split(","):
            kind, _, config_name = way.partition(":")
            config_name = config_name or "CO"
            if (kind, config_name, rep) in done:
                continue
            if kind == "direct":
                record, detail, output = run_direct(args, config_name, rep)
            else:
                record, detail, output = run_materialize(args, rep)
            name = f"{kind}__{config_name}__{rep}"
            with open(os.path.join(args.out, name + ".txt"), "w") as f:
                f.write(output)
            with open(os.path.join(args.out, name + ".json"), "w") as f:
                json.dump(detail, f)
            with open(runs_path, "a") as f:
                f.write(json.dumps(record) + "\n")
            print(f"{name:24s} routes={record['routes']} exec={record['exec_s']}s "
                  f"calls={record['calls']} in={record['input_rows']} llm={record['llm_rows']} "
                  f"tok={record['prompt_tokens']}+{record['completion_tokens']}", flush=True)


def normalize(text):
    return " ".join((text or "").lower().replace("-", " ").replace(".", "").split())


def cmd_report(args):
    runs = [json.loads(line) for line in open(os.path.join(args.out, "runs.jsonl"))]
    details = {}
    for r in runs:
        name = f"{r['way']}__{r['config']}__{r['rep']}"
        with open(os.path.join(args.out, name + ".json")) as f:
            details[name] = json.load(f)
    print("| way | config | rep | placement | calls | rows sent | tokens | exec s | routes |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in runs:
        print(f"| {r['way']} | {r['config']} | {r['rep']} | {r.get('placement', '—')} | "
              f"{r['calls']:,} | {r['llm_rows']:,} | {r['prompt_tokens'] + r['completion_tokens']:,} "
              f"| {r['exec_s']} | {r['routes']:,} |")
    for r in runs:
        if r["way"] != "materialize":
            continue
        name = f"{r['way']}__{r['config']}__{r['rep']}"
        print(f"\n#### materialize rep {r['rep']}: steps")
        for step in r["steps"]:
            print(f"- {step['step']}: calls={step['calls']:,} rows_sent={step['llm_rows']:,} "
                  f"tokens={step['prompt_tokens'] + step['completion_tokens']:,} "
                  f"exec={step['exec_s']}s" + (f" routes={step['routes']:,}" if "routes" in step else ""))
        labels = details[name]["labels"]
        total = len(labels)
        country_ok = sum(1 for l in labels if normalize(l[2]) and normalize(l[2]) == normalize(l[4]))
        city_ok = sum(1 for l in labels if normalize(l[1]) and (normalize(l[1]) == normalize(l[3]) or
                      normalize(l[1]) in normalize(l[3]) or normalize(l[3]) in normalize(l[1])))
        has_city = sum(1 for l in labels if normalize(l[1]))
        europe = [l for l in labels if l[5] == "Europe"]
        van_gogh = sorted({(l[3], l[4]) for l in europe if l[6] == "True"})
        print(f"- country matches OpenFlights: {country_ok}/{total} ({country_ok / total:.1%})")
        print(f"- city matches OpenFlights (equal or contained): {city_ok}/{has_city} "
              f"({city_ok / has_city:.1%})")
        print(f"- European airports: {len(europe)}, distinct European cities: "
              f"{len({(l[3], l[4]) for l in europe})}, Van Gogh cities: {len(van_gogh)}")
        print(f"- start airports: {r['starts']}; airports a traversal must label: {r['reached']:,} "
              f"of {total:,}")
        print("- Van Gogh cities: " + ", ".join(f"{c} ({k})" for c, k in van_gogh))
    names = sorted(details)
    route_sets = {n: {tuple(x) for x in details[n]["routes"]} for n in names}
    print("\n#### route sets: Jaccard between runs")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            union = route_sets[a] | route_sets[b]
            j = len(route_sets[a] & route_sets[b]) / len(union) if union else 1.0
            print(f"- {a} vs {b}: {j:.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--db", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--lbug", required=True)
    run.add_argument("--lbug-m1")
    run.add_argument("--model", default=MODEL)
    run.add_argument("--ways", default="direct:CO,materialize",
                     help="comma-separated: direct:<config> (configs of eval_m2f.py) or materialize")
    run.add_argument("--repeat", type=int, default=1)
    report = sub.add_parser("report")
    report.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "run":
        if args.model != "mock" and not (os.environ.get("OPENROUTER_API_KEY")
                                         or os.environ.get("LLM_API_KEY")):
            sys.exit("set OPENROUTER_API_KEY (or LLM_API_KEY) in the environment")
        cmd_run(args)
    else:
        cmd_report(args)


if __name__ == "__main__":
    main()
