#!/usr/bin/env python3
"""Runs the workload's queries on BigQuery's AI functions (AI.IF, AI.GENERATE, AI.AGG, AI.SCORE)
with Gemini 3.8 Flash, the only test model BigQuery offers (decided 2026-11-12).

The tables are in tento-514600.tento_eval (US), uploaded from ~/lbug_data/paper_eval/export. The
model is pinned with endpoint => 'gemini-3.8-flash'; BigQuery calls it on Vertex AI with the
caller's credentials (application default credentials). The query cache is off, and each record
keeps BigQuery's own AI statistics (rows processed, rows answered from its cache, errors).

BigQuery does not report the model calls or tokens of a query. They are read afterwards from Cloud
Monitoring (Vertex AI's model_invocation_count and token_count for gemini-3.8-flash), by the time
window of each run, with --usage; the metrics arrive a few minutes late. Runs are separated by a
pause so that their windows do not share a sample. Nothing else in the project calls the model
while the runs go on.

Each run is limited to two hours (job_timeout_ms), like every run of every system. The runs stop
when the estimated model cost of the project since --since passes --budget dollars.

One JSON file per run: <out>/<query>-bigquery-g38-run<k>.json. Existing files are skipped unless
they hold an error.

Usage (with the baselines' Python, ~/lbug_data/paper_eval/venv):
    python scripts/paper/run_bigquery.py --out ~/lbug_data/paper_eval/bigquery
    python scripts/paper/run_bigquery.py --out ~/lbug_data/paper_eval/bigquery --usage
"""
import argparse
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_baselines import (ATHLETE, DOMESTIC, GENRE, HOW_NEGATIVE, IN_COUNTRY,  # noqa: E402
                           LIKED, NEG_OF_MOVIE, NEGATIVE, SERVES_NYC, SQL_FOF_POSTS,
                           SQL_SHYAMALAN, SUMMARY, TWELVE, VANGOGH)

PROJECT = "tento-514600"
DATASET = "tento-514600.tento_eval"
MODEL = "gemini-3.8-flash"
TIMEOUT_MIN = 120
PAUSE = 120
MAX_ROWS = 20000
# Dollars per token for the budget guard: Google's list price of Gemini 3.8 Flash as OpenRouter
# passes it through (2026-11-12); output includes thinking tokens.
PRICE_IN, PRICE_OUT = 0.825e-6, 4.125e-6

E = f"endpoint => '{MODEL}'"


def q(text):
    """A SQL string literal."""
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


QUERIES = {
    "W1": f"SELECT r.id, AI.IF(({q(NEGATIVE + ' Review: ')}, r.text), {E}) AS negative "
          f"{SQL_SHYAMALAN} AND r.text IS NOT NULL",
    "W2": f"SELECT id, AI.GENERATE(CONCAT({q(GENRE + ' Plot: ')}, plot), {E}).result AS genre "
          "FROM (SELECT * FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500)",
    "W3": f"SELECT m.title, count(*) AS negative_reviews {SQL_SHYAMALAN} AND r.text IS NOT NULL "
          f"AND AI.IF(({q(NEGATIVE + ' Review: ')}, r.text), {E}) GROUP BY m.title ORDER BY m.title",
    "W4": f"SELECT DISTINCT po.id {SQL_FOF_POSTS} AND AI.IF(({q(ATHLETE + ' Post: ')}, "
          f"po.content), {E}) LIMIT 5",
    "W5": "SELECT id, info.genre, info.year FROM (SELECT id, AI.GENERATE(CONCAT("
          f"{q('Give the main genre (one word) and the release year of the movie. Title: ')}, "
          f"title, ' Plot: ', plot), {E}, output_schema => 'genre STRING, year INT64') AS info "
          "FROM (SELECT * FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500))",
    "W6": f"SELECT m.title, AI.AGG(r.text, {q(SUMMARY)}, {E}) AS summary {SQL_SHYAMALAN} AND "
          "r.text IS NOT NULL GROUP BY m.title",
    "W7": f"SELECT id, AI.SCORE(({q(HOW_NEGATIVE + ' Review: ')}, text), {E}) AS score FROM "
          "review WHERE text IS NOT NULL ORDER BY score DESC LIMIT 5",
    "W8": f"SELECT m.title, AVG(AI.SCORE(({q(LIKED + ' Review: ')}, r.text), {E})) AS score "
          f"{SQL_SHYAMALAN} AND r.text IS NOT NULL GROUP BY m.title ORDER BY score DESC",
    "W10": f"SELECT a.code, c.name FROM airport a JOIN country c ON AI.IF(("
           f"{q(IN_COUNTRY + ' IATA code: ')}, a.code, ' Country: ', c.name), {E}) WHERE a.code IN "
           f"({', '.join(q(x) for x in TWELVE)})",
    "W11": f"SELECT r.id FROM review r JOIN movie m ON m.id = r.movie_id WHERE r.critic = "
           f"'James Berardinelli' AND r.text IS NOT NULL AND AI.IF(("
           f"{q(NEG_OF_MOVIE + ' Movie: ')}, m.title, ' Review: ', r.text), {E})",
}


def ask(template, *columns):
    """AI.IF on a question whose {} are filled with the given columns."""
    parts = template.split("{}")
    items = [q(parts[0])]
    for column, part in zip(columns, parts[1:]):
        items += [column, q(part)]
    return f"AI.IF(({', '.join(items)}), {E})"


# W12 and W13 as recursive CTEs, as for iPDB and FlockMTL (run_baselines.recursive_sql; user,
# 2026-11-13); arrays in place of lists.
QUERIES["W12"] = (
    "WITH RECURSIVE route AS ("
    f"SELECT f.src AS start, f.dst AS last, [f.src, f.dst] AS path, 1 AS hops FROM flight f "
    f"WHERE {ask(SERVES_NYC, 'f.src')} AND {ask(VANGOGH, 'f.dst')} "
    "UNION ALL SELECT r.start, f.dst, ARRAY_CONCAT(r.path, [f.dst]), r.hops + 1 "
    "FROM flight f JOIN route r ON f.src = r.last "
    f"WHERE r.hops < 3 AND f.dst NOT IN UNNEST(r.path) AND {ask(VANGOGH, 'f.dst')}) "
    "SELECT COUNT(*) AS routes, COUNT(DISTINCT last) AS end_airports, "
    "ARRAY_AGG(DISTINCT last) AS end_codes FROM route")
QUERIES["W13"] = (
    "WITH RECURSIVE reach AS ("
    f"SELECT f.dst AS last, 1 AS hops FROM flight f WHERE f.src = 'HNL' AND "
    f"{ask(DOMESTIC, 'f.src', 'f.dst')} "
    "UNION ALL SELECT f.dst, r.hops + 1 FROM flight f JOIN reach r ON f.src = r.last "
    f"WHERE r.hops < 2 AND {ask(DOMESTIC, 'f.src', 'f.dst')}) "
    "SELECT DISTINCT last AS code FROM reach")
# SemBench Movie: SemBench's own BigQuery SQL (files/movie/query/bigquery) on its two tables as they
# are (sb_reviews, sb_movies; upload_sembench), with the model pinned as in the queries above.
from run_baselines import (SB_ANT_MAN, SB_OPPOSITE, SB_POSITIVE, SB_REVIEW2,  # noqa: E402
                           SB_RUBRIC, SB_SAME, SB_TAKEN)
_SB_POS = f"AI.IF(({q(SB_POSITIVE)}, r.reviewText), {E})"
_SB_SCORE = f"AI.SCORE(({q(SB_RUBRIC)}, reviewText), {E})"


def _sb_pairs(instruction):
    return ("SELECT r1.id, r1.reviewId, r2.reviewId FROM sb_reviews AS r1 JOIN sb_reviews AS r2 "
            f"ON r1.id = r2.id AND r1.reviewId <> r2.reviewId WHERE r1.id = '{SB_ANT_MAN}' AND "
            f"AI.IF(({q(instruction)}, r1.reviewText, {q(SB_REVIEW2)}, r2.reviewText), {E})")


QUERIES.update({
    "SM1": f"SELECT reviewId FROM sb_reviews AS r WHERE {_SB_POS} LIMIT 5",
    "SM2": f"SELECT reviewId FROM sb_reviews AS r WHERE r.id = '{SB_TAKEN}' AND {_SB_POS} LIMIT 5",
    "SM3": f"SELECT COUNT(*) AS positive_review_cnt FROM sb_reviews AS r WHERE r.id = "
           f"'{SB_TAKEN}' AND {_SB_POS}",
    "SM4": f"SELECT CAST(SUM(CASE WHEN {_SB_POS} THEN 1 ELSE 0 END) AS FLOAT64) / COUNT(*) AS "
           f"positivity_ratio FROM sb_reviews AS r WHERE r.id = '{SB_TAKEN}'",
    "SM5": _sb_pairs(SB_SAME) + " LIMIT 10",
    "SM6": _sb_pairs(SB_OPPOSITE) + " LIMIT 10",
    "SM7": _sb_pairs(SB_OPPOSITE),
    "SM8": "SELECT sentiment_label AS scoreSentiment, COUNT(*) AS count FROM (SELECT CASE WHEN "
           f"{_SB_POS} THEN 'POSITIVE' ELSE 'NEGATIVE' END AS sentiment_label FROM sb_reviews AS r "
           f"WHERE r.id = '{SB_TAKEN}') GROUP BY sentiment_label",
    "SM9": f"SELECT reviewId, {_SB_SCORE} AS reviewScore FROM sb_reviews WHERE id = '{SB_ANT_MAN}'",
    "SM10": f"SELECT id AS movieId, AVG(score) AS movieScore FROM (SELECT id, {_SB_SCORE} AS score "
            "FROM sb_reviews) GROUP BY id",
})


def upload_sembench():
    """Loads SemBench Movie's two tables (sembench_movie.py prepare) into the dataset."""
    from google.cloud import bigquery
    client = bigquery.Client(project=PROJECT)
    export = os.path.expanduser("~/lbug_data/paper_eval/export")
    for table, name in (("sb_reviews", "sb_reviews_table.csv"), ("sb_movies", "sb_movies_table.csv")):
        config = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.CSV, autodetect=True,
                                        skip_leading_rows=1, allow_quoted_newlines=True,
                                        write_disposition="WRITE_TRUNCATE")
        with open(os.path.join(export, name), "rb") as f:
            client.load_table_from_file(f, f"{DATASET}.{table}", job_config=config).result()
        print(table, client.get_table(f"{DATASET}.{table}").num_rows, "rows")


# W7 scores all 83,706 reviews (BigQuery does not stop early); it is run once, separately, at the
# end of the BigQuery runs.
DEFAULT_QUERIES = ["W1", "W2", "W3", "W4", "W5", "W6", "W8", "W10", "W11"]
# Queries that BigQuery evaluates on a whole table run once, like the other large queries (user,
# 2026-11-12): its plan evaluates AI.IF before the join in W3, on all 83,706 reviews instead of the
# 605 of one director's films (seen 2026-11-12), and W7 scores every review. At ~800 model calls a
# minute (with many 429s) both reach the two-hour cap. (W4 was in this set until its first run
# finished in 34 minutes: AI.IF runs after the joins there, on 15,445 rows with duplicates.)
ONCE = {"W3", "W7"}
# SemBench Movie's pair queries, as on the other systems (user, 2026-11-16).
ONCE |= {"SM5", "SM6", "SM7"}


def session():
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return AuthorizedSession(credentials)


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace(
        "+00:00", "Z")


def monitoring_points(start, end):
    """The raw Vertex AI samples of the model between two epoch times: a list of
    (metric, label, end epoch, value), label being the response code or the token type."""
    s = session()
    out = []
    for metric in ("model_invocation_count", "token_count"):
        params = {"filter": f'metric.type="aiplatform.googleapis.com/publisher/online_serving/'
                            f'{metric}" AND resource.labels.model_user_id="{MODEL}"',
                  "interval.startTime": iso(start), "interval.endTime": iso(end)}
        while True:
            r = s.get(f"https://monitoring.googleapis.com/v3/projects/{PROJECT}/timeSeries",
                      params=params, headers={"x-goog-user-project": PROJECT}, timeout=60)
            r.raise_for_status()
            body = r.json()
            for ts in body.get("timeSeries", []):
                labels = ts["metric"].get("labels", {})
                label = labels.get("type") or labels.get("response_code")
                for p in ts["points"]:
                    t = datetime.datetime.fromisoformat(
                        p["interval"]["endTime"].replace("Z", "+00:00")).timestamp()
                    out.append((metric, label, t, int(p["value"].get("int64Value", 0))))
            if not body.get("nextPageToken"):
                break
            params["pageToken"] = body["nextPageToken"]
    return out


def usage_in(points, start, end):
    """Calls and tokens of the samples in a run's window. A sample is written up to a minute
    after its requests, hence the margin after the end."""
    u = {"calls": 0, "failed_calls": 0, "rate_limited_calls": 0, "prompt_tokens": 0,
         "completion_tokens": 0}
    for metric, label, t, v in points:
        if not start <= t <= end + 90:
            continue
        if metric == "model_invocation_count":
            u["calls"] += v
            u["failed_calls"] += v if label != "200" else 0
            # Refused by Vertex AI's rate limit (BigQuery retries them); the paper does not count
            # them as model calls.
            u["rate_limited_calls"] += v if label == "429" else 0
        elif label == "input":
            u["prompt_tokens"] += v
        elif label == "output":
            u["completion_tokens"] += v
    u["cost_estimate"] = round(u["prompt_tokens"] * PRICE_IN + u["completion_tokens"] * PRICE_OUT,
                               4)
    return u


def spent(since):
    """Estimated dollars of model use in the project since an epoch time (the samples of the
    last few minutes are not in yet)."""
    return usage_in(monitoring_points(since, time.time()), since, time.time())["cost_estimate"]


def run_one(client, name, k):
    from google.cloud import bigquery
    sql = QUERIES[name]
    record = {"query": name, "system": "bigquery", "model": "g38", "model_id": MODEL, "run": k,
              "sql": sql, "started": datetime.datetime.now().isoformat(timespec="seconds"),
              "start_time": time.time()}
    config = bigquery.QueryJobConfig(default_dataset=DATASET, use_query_cache=False,
                                     job_timeout_ms=TIMEOUT_MIN * 60 * 1000)
    try:
        job = client.query(sql, job_config=config)
        record["job_id"] = job.job_id
        rows = [[v if isinstance(v, (int, float, str, bool, type(None))) else str(v)
                 for v in r.values()] for r in job.result()]
        record["rows"] = rows[:MAX_ROWS]
        record["num_rows"] = len(rows)
        stats = job._properties.get("statistics", {}).get("query", {})
        record["bytes_billed"] = int(stats.get("totalBytesBilled", 0))
        record["slot_ms"] = int(stats.get("totalSlotMs", 0))
        record["gen_ai_stats"] = stats.get("genAiStats")
    except Exception as e:  # noqa: BLE001 - record the failure, go on
        record["error"] = str(e)[:2000]
        if "timeout" in record["error"].lower() or "timed out" in record["error"].lower():
            record["timeout"] = True
    record["end_time"] = time.time()
    record["seconds"] = round(record["end_time"] - record["start_time"], 2)
    record["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    return record


def fill_usage(out):
    """Fills in the usage of the runs whose metrics have arrived (finished over 10 minutes ago)."""
    records = []
    for f in sorted(os.listdir(out)):
        if f.endswith(".json"):
            path = os.path.join(out, f)
            records.append((path, json.load(open(path))))
    # Also the runs counted before the 429 count was added.
    todo = [(p, r) for p, r in records
            if "rate_limited_calls" not in (r.get("usage") or {}) and "end_time" in r
            and r["end_time"] < time.time() - 600]
    if not todo:
        return
    points = monitoring_points(min(r["start_time"] for _, r in todo) - 60,
                               max(r["end_time"] for _, r in todo) + 180)
    for path, r in todo:
        r["usage"] = usage_in(points, r["start_time"], r["end_time"])
        with open(path, "w") as f:
            json.dump(r, f, default=str)
        print(f"{os.path.basename(path)}: {r['usage']}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", nargs="+", default=DEFAULT_QUERIES, choices=sorted(QUERIES))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", required=True)
    parser.add_argument("--budget", type=float, default=80.0,
                        help="stop when the estimated model cost since --since passes this")
    parser.add_argument("--since", default="2026-11-12T21:30:00",
                        help="local time from which the cost is counted")
    parser.add_argument("--usage", action="store_true",
                        help="only fill in the usage of finished runs from Cloud Monitoring")
    parser.add_argument("--upload-sembench", action="store_true",
                        help="only load SemBench Movie's tables into the dataset")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if args.upload_sembench:
        upload_sembench()
        return
    if args.usage:
        fill_usage(args.out)
        return
    from google.cloud import bigquery
    client = bigquery.Client(project=PROJECT)
    since = datetime.datetime.fromisoformat(args.since).timestamp()
    first = True
    for k in range(1, args.runs + 1):
        for name in args.queries:
            if k > 1 and name in ONCE:
                continue
            # A query whose first run reached the two-hour limit runs once, as on the other
            # systems.
            run1 = os.path.join(args.out, f"{name}-bigquery-g38-run1.json")
            if k > 1 and os.path.exists(run1) and json.load(open(run1)).get("timeout"):
                continue
            path = os.path.join(args.out, f"{name}-bigquery-g38-run{k}.json")
            if os.path.exists(path):
                old = json.load(open(path))
                if "error" not in old or old.get("timeout"):
                    continue
            if not first:
                time.sleep(PAUSE)  # keeps the windows of two runs apart in the metrics
            first = False
            cost = spent(since)
            if cost > args.budget:
                print(f"stopping: estimated model cost ${cost:.2f} > ${args.budget}", flush=True)
                return
            record = run_one(client, name, k)
            with open(path, "w") as f:
                json.dump(record, f, default=str)
            g = (record.get("gen_ai_stats") or {}).get("functionStats") or [{}]
            status = ("TIMEOUT" if record.get("timeout") else
                      "ERROR " + record["error"][:160] if "error" in record else "")
            print(f"{record['finished']} {name} bigquery g38 run{k}: {record['seconds']}s "
                  f"rows={record.get('num_rows')} processed="
                  f"{g[0].get('numProcessedRows', '-')} cache_hits="
                  f"{(g[0].get('cacheStats') or {}).get('numCacheHitRows', '-')} "
                  f"spent~${cost:.2f} {status}", flush=True)
    time.sleep(660)
    fill_usage(args.out)


if __name__ == "__main__":
    main()
