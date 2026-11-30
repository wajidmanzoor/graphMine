#!/usr/bin/env python3
"""SemBench Movie (SemBench, PVLDB 19(8), 2026; github.com/SemBench/SemBench, scenario `movie`, the
data of files/movie/data/sf_2000): data, ground truth and quality for the paper's runs.

The data are SemBench's two tables, 116 movies and 2,000 reviews of 105 movies. Both have exact
duplicate rows (11 movies twice; 135 reviews twice, among them every review of
ant_man_and_the_wasp_quantumania), which SemBench keeps: its gold SQL and its systems run on the
rows as they are. So every system here gets the same rows: the relational systems the two CSV
files unchanged, the graph systems one node per review row (key `rid`, the row number; reviewId
stays a property) linked to one node per movie (duplicate movie rows are identical and become one
node).

The ground truth is computed as SemBench's evaluator does (evaluate.py `_get_ground_truth`): its
gold SQL on the two tables in DuckDB. The ground_truth CSVs in SemBench's repository are not used
(Q7's has 5,000 rows, a cut). The quality follows SemBench's evaluator: Q1, Q2, Q5, Q6 precision
and recall against the LIMIT (recall counts at most LIMIT correct rows), Q7 F1 over unordered
pairs, Q3, Q4 and Q8 relative error, Q9 and Q10 Spearman's rank correlation.

Usage:
    python3 sembench_movie.py prepare <dir with SemBench's Movies.csv and Reviews.csv>
    python3 sembench_movie.py truth
"""
import csv
import json
import os
import shutil
import sys

E = os.path.expanduser("~/lbug_data/paper_eval")
DIR = os.path.join(E, "sembench_movie")          # SemBench's CSVs and the ground truth
EXPORT = os.path.join(E, "export")               # the graph systems and iPDB load from here
TENTO_DB = os.path.expanduser("~/lbug_data/demo/sembench_movie.lbdb")
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

TAKEN = "taken_3"
ANT_MAN = "ant_man_and_the_wasp_quantumania"

# SemBench's prompts (the BigQuery queries, files/movie/query/bigquery), the same for every system.
POSITIVE = "Determine if the following movie review is clearly positive, review: "
SAME = ("These two movie reviews express the same sentiment - either both are positive or both "
        "are negative. Review 1: ")
OPPOSITE = ("These two movie reviews express opposite sentiments - one is positive and the other "
            "is negative. Review 1: ")
REVIEW2 = ", Review 2: "
RUBRIC = ("Score from 1 to 5 how much did the reviewer like the movie based on provided rubrics. "
          "Rubrics: 5: Very positive. Strong positive sentiment, indicating high satisfaction. "
          "4: Positive. Noticeably positive sentiment, indicating general satisfaction. 3: Neutral. "
          "Expresses no clear positive or negative sentiment. May be factual or descriptive "
          "without emotional language. 2: Negative. Noticeably negative sentiment, indicating some "
          "level of dissatisfaction but without strong anger or frustration. 1: Very negative. "
          "Strong negative sentiment, indicating high dissatisfaction, frustration, or anger. "
          "Review: ")

# SemBench's gold SQL (files/movie/query/gold_sql), run on the tables Movies and Reviews.
GOLD = {
    "SM1": "SELECT reviewId FROM Reviews WHERE scoreSentiment = 'POSITIVE'",
    "SM2": f"SELECT reviewId FROM Reviews WHERE id = '{TAKEN}' AND scoreSentiment = 'POSITIVE'",
    "SM3": f"SELECT COUNT(*) AS positive_review_cnt FROM Reviews WHERE id = '{TAKEN}' AND "
           "scoreSentiment = 'POSITIVE'",
    "SM4": "SELECT CAST(SUM(CASE WHEN scoreSentiment = 'POSITIVE' THEN 1 ELSE 0 END) AS FLOAT) / "
           f"COUNT(*) AS positivity_ratio FROM Reviews WHERE id = '{TAKEN}'",
    "SM5": "SELECT R1.id, R1.reviewId AS reviewId1, R2.reviewId AS reviewId2 FROM Reviews AS R1 "
           "JOIN Reviews AS R2 ON R1.id = R2.id AND R1.reviewId <> R2.reviewId WHERE "
           f"R1.id = '{ANT_MAN}' AND R1.scoreSentiment = R2.scoreSentiment",
    "SM6": "SELECT R1.id, R1.reviewId AS reviewId1, R2.reviewId AS reviewId2 FROM Reviews AS R1 "
           "JOIN Reviews AS R2 ON R1.id = R2.id AND R1.reviewId <> R2.reviewId WHERE "
           f"R1.id = '{ANT_MAN}' AND R1.scoreSentiment <> R2.scoreSentiment",
    "SM7": "SELECT R1.id, R1.reviewId AS reviewId1, R2.reviewId AS reviewId2 FROM Reviews AS R1 "
           "JOIN Reviews AS R2 ON R1.id = R2.id AND R1.reviewId <> R2.reviewId WHERE "
           f"R1.id = '{ANT_MAN}' AND R1.scoreSentiment <> R2.scoreSentiment",
    "SM8": "SELECT scoreSentiment, COUNT(*) AS count FROM Reviews WHERE "
           f"id = '{TAKEN}' GROUP BY scoreSentiment",
    "SM9": "SELECT reviewId, CAST(SPLIT_PART(originalScore, '/', 1) AS FLOAT) AS reviewScore "
           f"FROM Reviews WHERE id = '{ANT_MAN}'",
    "SM10": "SELECT M.id AS movieId, M.audienceScore AS movieScore FROM Movies AS M",
}
QUERIES = list(GOLD)
LIMIT = {"SM1": 5, "SM2": 5, "SM5": 10, "SM6": 10}
# What the quality number of each query is (higher is better except the relative errors).
METRIC = {"SM1": "f1", "SM2": "f1", "SM3": "relative error", "SM4": "relative error",
          "SM5": "f1", "SM6": "f1", "SM7": "f1", "SM8": "relative error", "SM9": "spearman",
          "SM10": "spearman"}


def tables():
    import pandas as pd
    return (pd.read_csv(os.path.join(DIR, "Movies.csv")),
            pd.read_csv(os.path.join(DIR, "Reviews.csv")))


def prepare(src):
    """Copies SemBench's CSVs, writes the graph systems' CSVs and builds Tentō's database."""
    import pandas as pd
    os.makedirs(DIR, exist_ok=True)
    for name in ("Movies.csv", "Reviews.csv"):
        shutil.copy(os.path.join(src, name), os.path.join(DIR, name))
    movies, reviews = tables()
    # Graph systems: one node per movie (the duplicate rows are identical), one per review row.
    m = movies.drop_duplicates()
    assert m.id.is_unique
    m.to_csv(os.path.join(EXPORT, "sb_movie.csv"), index=False, quoting=csv.QUOTE_NONNUMERIC)
    r = reviews.rename(columns={"id": "movieId"})
    r.insert(0, "rid", range(len(r)))
    r.to_csv(os.path.join(EXPORT, "sb_review.csv"), index=False, quoting=csv.QUOTE_NONNUMERIC)
    # iPDB, FlockMTL and LOTUS read SemBench's tables as they are.
    reviews.to_csv(os.path.join(EXPORT, "sb_reviews_table.csv"), index=False,
                   quoting=csv.QUOTE_NONNUMERIC)
    movies.to_csv(os.path.join(EXPORT, "sb_movies_table.csv"), index=False,
                  quoting=csv.QUOTE_NONNUMERIC)
    build_tento(m, r)


def build_tento(movies, reviews):
    sys.path.insert(0, os.path.join(REPO, "tools", "python_api", "build"))
    import ladybug
    for p in (TENTO_DB, TENTO_DB + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    conn = ladybug.Connection(ladybug.Database(TENTO_DB))
    conn.execute("CREATE NODE TABLE Movie(id STRING PRIMARY KEY, title STRING, audienceScore "
                 "DOUBLE, tomatoMeter DOUBLE, rating STRING, genre STRING, director STRING, "
                 "releaseDateTheaters STRING)")
    conn.execute("CREATE NODE TABLE Review(rid INT64 PRIMARY KEY, reviewId INT64, movieId STRING, "
                 "creationDate STRING, criticName STRING, isTopCritic BOOLEAN, originalScore "
                 "STRING, reviewState STRING, publicatioName STRING, reviewText STRING, "
                 "scoreSentiment STRING)")
    conn.execute("CREATE REL TABLE REVIEWS(FROM Review TO Movie)")

    def clean(v):
        return None if v != v else v  # NaN -> null
    mrows = [{k: clean(v) for k, v in row.items()} for row in movies[
        ["id", "title", "audienceScore", "tomatoMeter", "rating", "genre", "director",
         "releaseDateTheaters"]].to_dict("records")]
    conn.execute("UNWIND $rows AS x CREATE (:Movie {id: x.id, title: x.title, audienceScore: "
                 "x.audienceScore, tomatoMeter: x.tomatoMeter, rating: x.rating, genre: x.genre, "
                 "director: x.director, releaseDateTheaters: x.releaseDateTheaters})",
                 {"rows": mrows})
    rrows = [{k: clean(v) for k, v in row.items()} for row in reviews[
        ["rid", "reviewId", "movieId", "creationDate", "criticName", "isTopCritic",
         "originalScore", "reviewState", "publicatioName", "reviewText",
         "scoreSentiment"]].to_dict("records")]
    for row in rrows:
        row["rid"], row["reviewId"] = int(row["rid"]), int(row["reviewId"])
        row["isTopCritic"] = bool(row["isTopCritic"])
    conn.execute("UNWIND $rows AS x CREATE (:Review {rid: x.rid, reviewId: x.reviewId, movieId: "
                 "x.movieId, creationDate: x.creationDate, criticName: x.criticName, isTopCritic: "
                 "x.isTopCritic, originalScore: x.originalScore, reviewState: x.reviewState, "
                 "publicatioName: x.publicatioName, reviewText: x.reviewText, scoreSentiment: "
                 "x.scoreSentiment})", {"rows": rrows})
    conn.execute("MATCH (r:Review), (m:Movie) WHERE r.movieId = m.id CREATE (r)-[:REVIEWS]->(m)")
    counts = [conn.execute(q).get_next()[0] for q in (
        "MATCH (m:Movie) RETURN count(*)", "MATCH (r:Review) RETURN count(*)",
        "MATCH ()-[e:REVIEWS]->() RETURN count(*)")]
    print("Tentō database", TENTO_DB, "movies, reviews, REVIEWS:", counts)
    assert counts == [len(movies), len(reviews), len(reviews)]


def truth():
    """The ground truth of every query from SemBench's gold SQL, as its evaluator computes it."""
    import duckdb
    movies, reviews = tables()
    con = duckdb.connect()
    con.register("Movies", movies)
    con.register("Reviews", reviews)
    os.makedirs(os.path.join(DIR, "ground_truth"), exist_ok=True)
    for q, sql in GOLD.items():
        df = con.execute(sql).fetchdf()
        df.to_csv(os.path.join(DIR, "ground_truth", f"{q}.csv"), index=False)
        print(q, len(df), "rows", df.head(2).values.tolist())


_TRUTH = {}


def ground_truth(q):
    if q not in _TRUTH:
        with open(os.path.join(DIR, "ground_truth", f"{q}.csv")) as f:
            _TRUTH[q] = list(csv.reader(f))[1:]
    return _TRUTH[q]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _pairs(rows):
    out = set()
    for r in rows:
        if len(r) >= 3 and None not in r[:3]:
            a, b = int(float(r[1])), int(float(r[2]))
            out.add((str(r[0]), tuple(sorted((a, b)))))
    return out


def quality(q, rows):
    """SemBench's metric for one query's rows (see METRIC), or None without rows to score."""
    gt = ground_truth(q)
    rows = [list(r) for r in (rows or [])]
    if METRIC[q] == "f1":
        if q == "SM7" or q in ("SM5", "SM6"):
            got, want = _pairs(rows[:LIMIT.get(q, len(rows))]), _pairs(gt)
        else:
            got = {int(float(r[0])) for r in rows[:LIMIT[q]] if r and r[0] is not None}
            want = {int(float(r[0])) for r in gt}
        if not got:
            return 0.0
        correct = len(got & want)
        precision = correct / len(got)
        if q in LIMIT:
            recall = min(correct, LIMIT[q]) / min(LIMIT[q], len(want))
        else:
            recall = correct / len(want)
        return 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    if q in ("SM3", "SM4"):
        vals = [_num(v) for r in rows for v in r if _num(v) is not None]
        if len(rows) != 1 or not vals:
            return 1.0
        actual = float(gt[0][0])
        return abs(vals[0] - actual) / abs(actual)
    if q == "SM8":
        got = {str(r[0]).strip().upper(): _num(r[1]) for r in rows
               if len(r) >= 2 and r[0] is not None and _num(r[1]) is not None}
        want = {r[0].strip().upper(): float(r[1]) for r in gt}
        if not got:
            return 1.0
        errors = []
        for s in set(got) | set(want):
            g, w = got.get(s, 0.0), want.get(s, 0.0)
            if w:
                errors.append(abs(g - w) / abs(w))
            elif g:
                errors.append(1.0)
        return sum(errors) / len(errors) if errors else 0.0
    # Spearman over the ids both sides score (the last score of an id wins, as in SemBench).
    from scipy.stats import spearmanr
    got = {str(r[0]): _num(r[1]) for r in rows if len(r) >= 2 and _num(r[1]) is not None}
    want = {str(r[0]): _num(r[1]) for r in gt if _num(r[1]) is not None}
    if q == "SM9":
        got = {str(int(float(k))): v for k, v in got.items()}
        want = {str(int(float(k))): v for k, v in want.items()}
    common = sorted(set(got) & set(want))
    if len(common) < 2:
        return 0.0
    rho = spearmanr([got[i] for i in common], [want[i] for i in common]).correlation
    return 0.0 if rho != rho else float(rho)


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(sys.argv[2])
    elif sys.argv[1] == "truth":
        truth()
    else:
        raise SystemExit(__doc__)
