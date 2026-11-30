#!/usr/bin/env python3
"""How the batch size, the number of requests in flight and the model's thinking effort set Tentō's
latency (Gemini 3.8 Flash, the simple per-row queries W1, W2, W11).

BigQuery answered the simple per-row queries (W1, W2, W11) faster than Tentō although it made 16
times as many calls. The first check (batch size and requests in flight, W1) showed that a query
takes as long as its slowest call, and the slowest calls are the ones where the model thinks for
thousands of tokens; batch size mattered little. Google's bill then showed that BigQuery's calls
barely think. The second check runs the queries with a lower thinking effort.

Each configuration is BATCH:THREADS[:EFFORT]. The engine has no option for the thinking effort, so
each effort goes through its own usage proxy started with --reasoning EFFORT (--ports names them);
"default" sends the requests unchanged. Every call's time and tokens are in the proxy's log; the
script reports the query's time with the distribution of its calls' times, the thinking share of
the output tokens, the cost and the answer quality.

Batch size 1 is left out: its 605 requests exceed OpenRouter's 300 requests a minute for this model,
so it would measure the rate limit.

Usage:
    P=scripts/paper/usage_proxy.py; U=https://openrouter.ai/api/v1; L=~/lbug_data/paper_eval/effort_test/requests.jsonl
    python3 $P --upstream $U --port 18123 --log $L &
    python3 $P --upstream $U --port 18124 --log $L --reasoning low &
    python3 $P --upstream $U --port 18125 --log $L --reasoning minimal &
    OPENROUTER_API_KEY=... python3 scripts/paper/batch_latency.py --queries W1 W2 W11 --runs 3 \\
        --configs 16:16 16:16:low 16:16:minimal --ports default=18123 low=18124 minimal=18125 \\
        --out ~/lbug_data/paper_eval/effort_test
"""
import argparse
import csv
import datetime
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from workload import MODELS, WORKLOAD  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
E = os.path.expanduser("~/lbug_data/paper_eval")
QUERIES = ("W1", "W2", "W11")


def run_one(args, query_name, batch, threads, port, k):
    sys.path.insert(0, os.path.join(REPO, "tools", "python_api", "build"))
    import ladybug
    work = os.path.join(args.out, "work", f"{query_name}-b{batch}-t{threads}-p{port}-run{k}")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    db = os.path.join(work, "semantic_movies.lbdb")
    shutil.copy(os.path.join(args.data, "semantic_movies.lbdb"), db)
    conn = ladybug.Connection(ladybug.Database(db))
    conn.execute(f"CREATE MACRO g38x() AS {{model: '{MODELS['g38']['model']}', temperature: 0, "
                 f"base_url: 'http://127.0.0.1:{port}/v1', threads: {threads}, "
                 f"batch_size: {batch}}};")
    for s in ("CALL llm_persistent_cache=false;", "CALL llm_max_calls=100000;",
              "CALL llm_timeout_ms=600000;"):
        conn.execute(s)
    [query] = WORKLOAD[query_name]["query"]
    query = query.replace("{M}", "g38x")
    start = time.time()
    result = conn.execute(query)
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    end = time.time()
    u = conn.execute("CALL llm_usage() RETURN *;")
    usage = dict(zip(u.get_column_names(), u.get_next()))
    shutil.rmtree(work, ignore_errors=True)
    return {"query_name": query_name, "batch_size": batch, "threads": threads, "run": k,
            "query": query, "start_time": start, "end_time": end,
            "seconds": round(end - start, 2), "usage": usage, "rows": rows}


def calls_in(log, start, end):
    out = []
    for line in open(log):
        e = json.loads(line)
        if e.get("model") == MODELS["g38"]["model"] and start <= e["time"] <= end:
            out.append(e)
    return out


# Answer quality against the ground truth of the export (the same measures as for the systems).
SYN = {"thriller": "mystery & thriller", "mystery": "mystery & thriller",
       "suspense": "mystery & thriller", "science fiction": "sci-fi", "scifi": "sci-fi",
       "sci fi": "sci-fi", "family": "kids & family", "kids": "kids & family",
       "children's": "kids & family", "biographical": "biography", "biopic": "biography",
       "animated": "animation", "romantic": "romance", "historical": "history",
       "sport": "sports & fitness", "sports": "sports & fitness"}


def quality(query_name, rows):
    reviews = {int(r["id"]): r for r in csv.DictReader(open(f"{E}/export/review.csv"))}
    if query_name == "W1":  # accuracy of the negative flags
        scored = [(rid, v) for rid, v in rows if reviews.get(rid, {}).get("text")]
        return sum(bool(v) == (reviews[rid]["sentiment_gt"] == "NEGATIVE")
                   for rid, v in scored) / len(scored)
    if query_name == "W2":  # genre accuracy, synonyms allowed
        movies = {int(r["id"]): r for r in csv.DictReader(open(f"{E}/export/movie.csv"))}
        ok = 0
        scored = [(mid, g) for mid, g in rows if movies[mid]["genre_gt"]]
        for mid, g in scored:
            labels = {x.strip().lower() for x in movies[mid]["genre_gt"].split(",") if x.strip()}
            a = re.sub(r"[^a-z&' -]", "", str(g or "").lower()).strip()
            ok += a in labels or SYN.get(a) in labels
        return ok / len(scored)
    if query_name == "W11":  # F1 of the returned negative reviews
        truth = {rid for rid, r in reviews.items() if r["critic"] == "James Berardinelli"
                 and r["text"] and r["sentiment_gt"] == "NEGATIVE"}
        got = {row[0] for row in rows}
        p, r = len(got & truth) / max(len(got), 1), len(got & truth) / len(truth)
        return 2 * p * r / (p + r) if p + r else 0.0
    return None


def summarize(record, log):
    calls = calls_in(log, record["start_time"], record["end_time"] + 1)
    ok = [c for c in calls if c["status"] == 200]
    secs = sorted(c["seconds"] for c in ok)
    outs = sorted(c.get("completion_tokens") or 0 for c in ok)
    completion = sum(c.get("completion_tokens") or 0 for c in ok)
    reasoning = sum(c.get("reasoning_tokens") or 0 for c in ok)
    record["calls"] = {
        "requests": len(calls), "refused": sum(c["status"] != 200 for c in calls),
        "efforts": sorted({json.dumps(c.get("reasoning")) for c in calls}),
        "median_s": statistics.median(secs), "p90_s": secs[int(0.9 * (len(secs) - 1))],
        "max_s": secs[-1], "median_out": statistics.median(outs), "max_out": outs[-1],
        "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in ok),
        "completion_tokens": completion, "reasoning_tokens": reasoning,
        "cost": round(sum(c.get("cost") or 0 for c in ok), 4)}
    record["quality"] = quality(record["query_name"], record["rows"])
    c = record["calls"]
    print(f"{record['query_name']:>3} batch {record['batch_size']:>2} threads {record['threads']:>2} "
          f"{record['effort']:>7} run{record['run']}: {record['seconds']:6.1f}s  "
          f"requests={c['requests']} refused={c['refused']}  "
          f"call s median/p90/max={c['median_s']:.1f}/{c['p90_s']:.1f}/{c['max_s']:.1f}  "
          f"out tokens median/max={c['median_out']:.0f}/{c['max_out']}  "
          f"thinking={reasoning / max(completion, 1):.0%}  "
          f"tokens in/out={c['prompt_tokens']}/{completion}  ${c['cost']}  "
          f"quality={record['quality']:.3f}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", nargs="+", default=["W1"], choices=QUERIES)
    parser.add_argument("--configs", nargs="+", default=["16:16", "16:64", "10:64", "4:64"],
                        metavar="BATCH:THREADS[:EFFORT]")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--ports", nargs="+", default=["default=18122"], metavar="EFFORT=PORT",
                        help="the usage proxy of each thinking effort")
    parser.add_argument("--proxy-log", help="the proxies' log (default: OUT/requests.jsonl)")
    parser.add_argument("--data", default=os.path.expanduser("~/lbug_data/demo"))
    parser.add_argument("--out", default=f"{E}/batch_test")
    parser.add_argument("--one", nargs=5, help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if args.one:
        q, batch, threads, port, k = args.one
        record = run_one(args, q, int(batch), int(threads), int(port), int(k))
        with open(os.path.join(args.out, "last.json"), "w") as f:
            json.dump(record, f, default=str)
        return
    ports = dict(x.split("=") for x in args.ports)
    log = args.proxy_log or os.path.join(args.out, "requests.jsonl")
    # Runs of the configurations alternate, so that a slow period of the upstream does not fall on
    # one configuration only.
    for k in range(1, args.runs + 1):
        for q in args.queries:
            for config in args.configs:
                batch, threads, *rest = config.split(":")
                effort = rest[0] if rest else "default"
                suffix = "" if effort == "default" else f"-{effort}"
                path = os.path.join(args.out, f"{q}-b{batch}-t{threads}{suffix}-run{k}.json")
                if os.path.exists(path):
                    continue
                # Each run in a fresh process, so that no answer is reused from an earlier run.
                subprocess.run([sys.executable, os.path.abspath(__file__), "--out", args.out,
                                "--data", args.data,
                                "--one", q, batch, threads, ports[effort], str(k)], check=True)
                record = json.load(open(os.path.join(args.out, "last.json")))
                record["effort"] = effort
                record["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
                time.sleep(2)  # the proxy writes a call's line after the reply
                summarize(record, log)
                with open(path, "w") as f:
                    json.dump(record, f, default=str)
                time.sleep(30)  # let the previous run's requests leave OpenRouter's rate window


if __name__ == "__main__":
    main()
