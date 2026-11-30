#!/usr/bin/env python3
"""Batch-context experiment: do the other rows of a batched llm() request change a row's answer?

llm() packs llm_batch_size rows into one model request. This experiment asks the same yes/no
question about a fixed sample of items while varying what shares a request with each item:

* the batch size (1 = every item alone, the context-free reference; 4, 16, 64), and
* the order in which rows reach llm(), which decides who shares a request: table order, two fixed
  random orders, and "grouped" (all ground-truth positives first, then all negatives, so most
  requests contain only one class).

Every condition is repeated, so that the disagreement between two runs of the same condition (the
model's own run-to-run noise) can be told apart from the disagreement caused by a different batch
context. A separate pair of tasks compares, for the airports reachable from JFK in two hops, the
answers they get when the whole airport table is judged with those they get when only the reachable
airports are judged, which is how semantic path pruning (docs/llm_m3_changes.md) batches them.

`run` executes every (task, batch size, order, repetition) in a fresh lbug shell process and stores
each item's answer; existing results are kept, so an interrupted run can be resumed. `report`
prints Markdown tables: quality against the ground truth, and agreement within and between
conditions.

Usage:
    python3 scripts/llm/batch_context_experiment.py run --out ~/lbug_data/m2f/results/batch_context \
        --lbug build/release/tools/shell/lbug --data ~/lbug_data/m2f [--jobs 3] [--sample 1200]
        [--base-url http://127.0.0.1:18732/v1 --model sim]  # local stand-in, see sim_llm_server.py
    python3 scripts/llm/batch_context_experiment.py report --out ~/lbug_data/m2f/results/batch_context

The model API key is read by Ladybug from OPENROUTER_API_KEY (or LLM_API_KEY) in the environment.
"""

import argparse
import concurrent.futures
import csv
import hashlib
import io
import itertools
import json
import os
import re
import subprocess
import sys
import time

MODEL = "google/gemini-2.5-flash"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# Countries counted as Europe for the airport question. Countries on two continents, and territories
# listed as countries of their own that lie outside Europe, are ambiguous and left out of the
# quality metrics (they are still asked, and still count for agreement).
EUROPE = {
    "Albania", "Austria", "Belarus", "Belgium", "Bosnia and Herzegovina", "Bulgaria", "Croatia",
    "Czech Republic", "Denmark", "Estonia", "Faroe Islands", "Finland", "France", "Germany",
    "Gibraltar", "Greece", "Guernsey", "Hungary", "Iceland", "Ireland", "Isle of Man", "Italy",
    "Jersey", "Latvia", "Lithuania", "Luxembourg", "Macedonia", "Malta", "Moldova", "Montenegro",
    "Netherlands", "Norway", "Poland", "Portugal", "Romania", "Serbia", "Slovakia", "Slovenia",
    "Spain", "Sweden", "Switzerland", "Ukraine", "United Kingdom",
}
AMBIGUOUS = {
    "Russia", "Turkey", "Kazakhstan", "Georgia", "Azerbaijan", "Armenia", "Cyprus", "Greenland",
    "French Guiana", "Reunion", "Guadeloupe", "Martinique", "Mayotte", "Saint Pierre and Miquelon",
}


def airport_gold(country):
    if country in EUROPE:
        return True
    if country in AMBIGUOUS or not country:
        return None
    return False


# The prompts of the review and movie questions are those of the M2f evaluation (eval_m2f.py).
TASKS = {
    "airport_europe": {
        "db": "flights.lbdb", "table": "Airport", "key": "code", "filter": "true",
        "gold_column": "x.gt_country", "gold": airport_gold,
        "prompt": "Is the airport with IATA code {{x.code}} located in Europe? {yes BOOLEAN}",
    },
    "review_negative": {
        "db": "semantic_movies.lbdb", "table": "Review", "key": "id",
        "filter": "x.text IS NOT NULL AND x.text <> ''",
        "gold_column": "x.sentiment_gt", "gold": lambda v: v == "NEGATIVE",
        "prompt": "is the sentiment of the movie review {{x.text}} {negative BOOLEAN}",
    },
    "movie_horror": {
        "db": "semantic_movies.lbdb", "table": "Movie", "key": "id",
        "filter": "x.plot IS NOT NULL AND x.plot <> ''",
        "gold_column": "x.genre_gt", "gold": lambda v: None if not v else "Horror" in v,
        "prompt": "is the movie with the plot {{x.plot}} a {horror BOOLEAN} movie",
    },
}
# The semantic path pruning comparison: all airports in table order, as a whole-table predicate
# batches them, against only the airports reachable from JFK in one or two hops, in table order,
# as the intermediate-node predicate of a pruned two-hop search batches them.
REACH_QUERY = ("MATCH (s:Airport)-[:FLIGHT*1..2]->(m:Airport) WHERE s.code = 'JFK' "
               "RETURN DISTINCT m.code AS k;")

MATRIX = (
    [("{t}", 1, "table", r) for r in (1, 2)]
    + [("{t}", 4, "table", 1), ("{t}", 4, "randomA", 1)]
    + [("{t}", 16, o, r) for o in ("table", "randomA", "grouped") for r in (1, 2)]
    + [("{t}", 16, "randomB", 1)]
    + [("{t}", 64, "table", 1), ("{t}", 64, "randomA", 1)]
)
PRUNING_MATRIX = [("airport_full", 16, "table", r) for r in (1, 2)] + \
                 [("airport_reach", 16, "table", r) for r in (1, 2)]


def md5(text):
    return hashlib.md5(text.encode()).hexdigest()


def run_shell(binary, db, script):
    start = time.time()
    proc = subprocess.run([binary, db, "-m", "csv", "-b", "-r"], input=script, text=True,
                          capture_output=True)
    return ANSI_RE.sub("", proc.stdout + proc.stderr), time.time() - start


def parse_tables(output):
    """The result tables of a csv-mode shell output, as lists of rows (header first)."""
    tables, current = [], []
    for line in output.splitlines():
        if not line or line.startswith(("Opening the database", 'Enter ":help"', "Time:")):
            continue
        if line.startswith("(") or line.startswith("Error"):
            if current:
                tables.append(list(csv.reader(io.StringIO("\n".join(current)))))
                current = []
            continue
        current.append(line)
    if current:
        tables.append(list(csv.reader(io.StringIO("\n".join(current)))))
    return tables


def literal(key):
    return str(key) if isinstance(key, int) else "'" + key.replace("'", "\\'") + "'"


def load_items(args, task):
    """All items of a task: {key: (offset, gold)}."""
    spec = TASKS[task]
    db = os.path.join(args.data, spec["db"])
    script = (f"MATCH (x:{spec['table']}) WHERE {spec['filter']} "
              f"RETURN x.{spec['key']} AS k, offset(id(x)) AS o, {spec['gold_column']} AS g;")
    output, _ = run_shell(args.lbug, db, script)
    tables = parse_tables(output)
    items = {}
    for k, o, g in tables[0][1:]:
        key = int(k) if spec["key"] == "id" else k
        items[key] = (int(o), spec["gold"](g))
    return items


def order_keys(keys, items, order):
    if order == "table":
        return sorted(keys, key=lambda k: items[k][0])
    if order.startswith("random"):
        return sorted(keys, key=lambda k: md5(f"{order}:{k}"))
    if order == "grouped":
        rank = {True: 0, False: 1, None: 2}
        return sorted(keys, key=lambda k: (rank[items[k][1]], items[k][0]))
    raise ValueError(order)


def task_keys(args, task, items):
    """The items a task asks about."""
    if task in TASKS:
        return sorted(items, key=lambda k: md5(f"sample:{k}"))[:args.sample]
    if task == "airport_full":
        return list(items)
    if task == "airport_reach":
        output, _ = run_shell(args.lbug, os.path.join(args.data, "flights.lbdb"), REACH_QUERY)
        return [row[0] for row in parse_tables(output)[0][1:]]
    raise ValueError(task)


def run_one(args, task, batch_size, order, rep, items, keys):
    path = os.path.join(args.out, task, f"bs{batch_size}_{order}_{rep}.json")
    if os.path.exists(path):
        return
    spec = TASKS["airport_europe" if task.startswith("airport") else task]
    ordered = order_keys(keys, items, order)
    settings = [f"CALL llm_batch_size={batch_size};", "CALL llm_max_calls=1000000;",
                "CALL llm_persistent_cache=false;"]
    if args.base_url:
        settings.append(f"CALL llm_base_url='{args.base_url}';")
    query = (f"WITH [{', '.join(literal(k) for k in ordered)}] AS L "
             f"UNWIND range(1, size(L)) AS i WITH i, L[i] AS key "
             f"MATCH (x:{spec['table']}) WHERE x.{spec['key']} = key "
             f"WITH x, i ORDER BY i LIMIT 1000000 "
             f"RETURN x.{spec['key']} AS k, llm('{args.model}', '{spec['prompt']}') AS ans;")
    usage = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, failed_rows, "
             "prompt_tokens, completion_tokens;")
    script = "\n".join(settings + [query, usage]) + "\n"
    output, wall = run_shell(args.lbug, os.path.join(args.data, spec["db"]), script)
    tables = [t for t in parse_tables(output) if t and t[0] and t[0][0] in ("k", "calls")]
    if len(tables) != 2:
        print(f"FAILED {task} bs{batch_size} {order} {rep}:\n{output[-2000:]}", file=sys.stderr)
        return
    answers = {}
    for k, ans in tables[0][1:]:
        key = int(k) if spec["key"] == "id" else k
        answers[str(key)] = None if ans == "" else ans == "True"
    usage_row = dict(zip(tables[1][0], (int(v) for v in tables[1][1])))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"task": task, "batch_size": batch_size, "order": order, "rep": rep,
                   "model": args.model, "wall_s": round(wall, 2), "usage": usage_row,
                   "answers": answers}, f)
    print(f"done {task} bs{batch_size} {order} {rep}: {len(answers)} answers, "
          f"{usage_row['calls']} calls, {wall:.1f}s", flush=True)


def cmd_run(args):
    os.makedirs(args.out, exist_ok=True)
    tasks = [t for t in args.tasks.split(",")]
    jobs = {}
    for task in tasks:
        base = "airport_europe" if task.startswith("airport") else task
        items = load_items(args, base)
        keys = task_keys(args, task, items)
        with open(os.path.join(args.out, f"{task}_items.json"), "w") as f:
            json.dump({"keys": [str(k) for k in keys],
                       "gold": {str(k): items[k][1] for k in keys}}, f)
        matrix = PRUNING_MATRIX if task in ("airport_full", "airport_reach") else \
            [(task, bs, o, r) for _, bs, o, r in MATRIX]
        jobs[task] = [(m, items, keys) for m in matrix if m[0] == task]

    def run_task(task):
        for (t, bs, order, rep), items, keys in jobs[task]:
            run_one(args, t, bs, order, rep, items, keys)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(run_task, jobs))


# --------------------------------------------------------------------------------------------
# report


def load_runs(out, task):
    runs = {}
    folder = os.path.join(out, task)
    if not os.path.isdir(folder):
        return runs
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name)) as f:
            run = json.load(f)
        runs[(run["batch_size"], run["order"], run["rep"])] = run
    return runs


def quality(answers, gold):
    tp = fp = fn = tn = failed = 0
    for key, g in gold.items():
        a = answers.get(key)
        if g is None:
            continue
        if a is None:
            failed += 1
            continue
        tp += a and g
        fp += a and not g
        fn += (not a) and g
        tn += (not a) and (not g)
    n = tp + fp + fn + tn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"acc": (tp + tn) / n if n else 0.0, "precision": precision, "recall": recall,
            "f1": f1, "yes_rate": (tp + fp) / n if n else 0.0, "failed": failed}


def disagreement(a, b, keys):
    """Fraction of the keys answered by both runs on which the answers differ."""
    both = [k for k in keys if a.get(k) is not None and b.get(k) is not None]
    return sum(a[k] != b[k] for k in both) / len(both) if both else 0.0


def condition_name(bs, order):
    return f"{bs} / {order}"


def report_task(out, task):
    with open(os.path.join(out, f"{task}_items.json")) as f:
        items = json.load(f)
    keys, gold = items["keys"], items["gold"]
    runs = load_runs(out, task)
    if not runs:
        return
    labeled = sum(g is not None for g in gold.values())
    positives = sum(bool(g) for g in gold.values())
    print(f"\n### {task}\n")
    print(f"{len(keys)} items, {labeled} with a ground truth ({positives} positive).\n")
    print("| batch size / order | runs | accuracy | precision | recall | F1 | yes rate | "
          "calls | prompt tokens |")
    print("|---|---|---|---|---|---|---|---|---|")
    conditions = sorted({(bs, o) for bs, o, _ in runs},
                        key=lambda c: (c[0], ["table", "randomA", "randomB", "grouped"].index(c[1])))

    def fmt_range(values, digits=3):
        lo, hi = min(values), max(values)
        return f"{lo:.{digits}f}" if abs(hi - lo) < 10 ** -digits else \
            f"{lo:.{digits}f}–{hi:.{digits}f}"

    for bs, order in conditions:
        group = [r for (b, o, _), r in runs.items() if (b, o) == (bs, order)]
        qs = [quality(r["answers"], gold) for r in group]
        print(f"| {condition_name(bs, order)} | {len(group)} | "
              + " | ".join(fmt_range([q[m] for q in qs]) for m in
                           ("acc", "precision", "recall", "f1", "yes_rate"))
              + f" | {fmt_range([r['usage']['calls'] for r in group], 0)} | "
              f"{fmt_range([r['usage']['prompt_tokens'] for r in group], 0)} |")
    # Agreement: each condition's runs against the context-free reference (batch size 1), and
    # repetitions of the same condition against each other (the model's own noise).
    print("\n| batch size / order | differs from batch size 1 (per run pair) | "
          "differs between its own repetitions |")
    print("|---|---|---|")
    reference = [r["answers"] for (b, _, _), r in runs.items() if b == 1]
    for bs, order in conditions:
        group = [r["answers"] for (b, o, _), r in runs.items() if (b, o) == (bs, order)]
        vs_ref = [disagreement(g, ref, keys) for g in group for ref in reference
                  if g is not ref]
        own = [disagreement(a, b, keys) for a, b in itertools.combinations(group, 2)]
        print(f"| {condition_name(bs, order)} | "
              f"{fmt_range([100 * v for v in vs_ref], 1) + '%' if vs_ref else '—'} | "
              f"{fmt_range([100 * v for v in own], 1) + '%' if own else '—'} |")


def report_pruning(out):
    runs_full, runs_reach = load_runs(out, "airport_full"), load_runs(out, "airport_reach")
    if not runs_full or not runs_reach:
        return
    with open(os.path.join(out, "airport_reach_items.json")) as f:
        items = json.load(f)
    keys, gold = items["keys"], items["gold"]
    full = [r["answers"] for r in runs_full.values()]
    reach = [r["answers"] for r in runs_reach.values()]
    print("\n### airports reachable from JFK: whole table vs reachable subset\n")
    print(f"{len(keys)} reachable airports, judged in batches of 16 in table order.\n")
    print("| comparison | answers that differ |")
    print("|---|---|")
    pairs = {
        "whole table, run 1 vs run 2": [disagreement(full[0], full[1], keys)],
        "subset, run 1 vs run 2": [disagreement(reach[0], reach[1], keys)],
        "whole table vs subset (4 run pairs)": [disagreement(a, b, keys) for a in full
                                                 for b in reach],
    }
    for name, values in pairs.items():
        print(f"| {name} | {', '.join(f'{100 * v:.1f}%' for v in values)} |")
    print("\n| | accuracy | precision | recall | F1 | yes rate |")
    print("|---|---|---|---|---|---|")
    for name, group in (("whole table", full), ("subset", reach)):
        for i, answers in enumerate(group, 1):
            q = quality(answers, gold)
            print(f"| {name}, run {i} | " + " | ".join(
                f"{q[m]:.3f}" for m in ("acc", "precision", "recall", "f1", "yes_rate")) + " |")


def consistent_flips(group_a, group_b, keys, gold):
    """Items that every run of A answers one way and every run of B the other way, which the
    model's run-to-run noise alone does not explain. Returns (flips, to_yes, became_right,
    became_wrong); the last two count only items with a ground truth."""
    flips = to_yes = right = wrong = 0
    for k in keys:
        a = {r.get(k) for r in group_a}
        b = {r.get(k) for r in group_b}
        if len(a) != 1 or len(b) != 1 or None in a or None in b or a == b:
            continue
        flips += 1
        new = b.pop()
        to_yes += new
        g = gold.get(k)
        if g is not None:
            right += new == g
            wrong += new != g
    return flips, to_yes, right, wrong


def report_flips(out):
    print("\n### consistent flips (all runs of one condition agree, all runs of the other "
          "disagree)\n")
    print("| task | from → to | items flipped | to yes | became right | became wrong |")
    print("|---|---|---|---|---|---|")
    for task in TASKS:
        runs = load_runs(out, task)
        if not runs:
            continue
        with open(os.path.join(out, f"{task}_items.json")) as f:
            items = json.load(f)

        def group(bs, order):
            return [r["answers"] for (b, o, _), r in runs.items() if (b, o) == (bs, order)]

        for a, b in (((1, "table"), (16, "table")), ((16, "table"), (16, "randomA")),
                     ((16, "table"), (16, "grouped"))):
            flips, to_yes, right, wrong = consistent_flips(group(*a), group(*b), items["keys"],
                                                           items["gold"])
            print(f"| {task} | {condition_name(*a)} → {condition_name(*b)} | {flips} "
                  f"({100 * flips / len(items['keys']):.1f}%) | {to_yes} | {right} | {wrong} |")
    runs_full, runs_reach = load_runs(out, "airport_full"), load_runs(out, "airport_reach")
    if runs_full and runs_reach:
        with open(os.path.join(out, "airport_reach_items.json")) as f:
            items = json.load(f)
        flips, to_yes, right, wrong = consistent_flips(
            [r["answers"] for r in runs_full.values()],
            [r["answers"] for r in runs_reach.values()], items["keys"], items["gold"])
        print(f"| airports reachable from JFK | whole table → subset | {flips} "
              f"({100 * flips / len(items['keys']):.1f}%) | {to_yes} | {right} | {wrong} |")


def cmd_report(args):
    for task in TASKS:
        report_task(args.out, task)
    report_pruning(args.out)
    report_flips(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--out", required=True)
    run.add_argument("--lbug", required=True)
    run.add_argument("--data", required=True, help="folder with flights.lbdb and "
                     "semantic_movies.lbdb")
    run.add_argument("--tasks", default="airport_europe,review_negative,movie_horror,"
                     "airport_full,airport_reach")
    run.add_argument("--sample", type=int, default=1200)
    run.add_argument("--jobs", type=int, default=3)
    run.add_argument("--model", default=MODEL)
    run.add_argument("--base-url")
    report = sub.add_parser("report")
    report.add_argument("--out", required=True)
    args = parser.parse_args()
    args.out = os.path.expanduser(args.out)
    if args.command == "run":
        args.data = os.path.expanduser(args.data)
        cmd_run(args)
    else:
        cmd_report(args)


if __name__ == "__main__":
    main()
