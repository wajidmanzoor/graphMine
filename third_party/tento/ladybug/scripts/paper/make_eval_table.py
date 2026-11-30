#!/usr/bin/env python3
"""Writes the paper's comparison tables from the results of the runs: for each query, model and
system, the model calls and the cost, the quality of the answer and the latency: the median over
the finished runs, but in Table 3 Tentō shows its best finished run (highest quality, then lowest
cost, then shortest time; user, 2026-11-14; Tables 4-6 the median for Tentō too since 2026-11-18).

- paper/sections/eval_systems.tex: every system but BigQuery, on Gemini 3.8 Flash and Haiku 5.5
  at their default thinking.
- paper/sections/eval_bigquery.tex: BigQuery against Tentō at low thinking effort (model g38low).
  Google's bill showed that BigQuery's AI functions barely think, so it is compared with Tentō
  under the same condition rather than in the main table. Tentō's runs at low thinking (here and
  in eval_sembench_bigquery.tex) are three runs on engine adeeb8ceba (2026-11-20, user) through
  the usage proxy of 843f56ab73 (~/lbug_data/paper_eval/usage_proxy_843f56ab73.py): the current
  proxy, with its acceptor process, dropped some connections under concurrency, which the engine
  sent again and counted although they never reached OpenRouter.
- paper/sections/eval_sembench.tex: SemBench's Movie scenario on Gemini 3.8 Flash (2026-11-17; Tentō
  three runs on engine adeeb8ceba, 2026-11-20), the systems at default thinking; quality from sembench_movie.quality (relative errors as 1 minus the
  error).
- paper/sections/eval_sembench_bigquery.tex: BigQuery against Tentō at low thinking on SemBench's
  Movie scenario (a table of its own since 2026-11-17, user).

- Calls: the requests that returned an answer (Tentō: the engine's count; the other systems: the
  usage proxy's or Cloud Monitoring's count, without refused and retried requests).
- Cost: the tokens at the model's OpenRouter list price, the same for every system (Vertex AI bills
  Gemini 3.8 Flash at the same price).
- Quality: against the ground truth of the exported data (see quality()). Queries whose reference
  answers come from a reference model at the end of the experiments (W4, W12) or whose scorer is not
  written yet show "pending"; summaries (W6, W20) and the generated graph (W19) have no score.
- A run that reached the two-hour cap is a timeout; a query whose first run timed out runs once.

Usage:
    python3 scripts/paper/make_eval_table.py            # writes the tables, prints a summary
"""
import contextlib
import csv
import glob
import io
import json
import os
import re
import statistics
import sys

E = os.path.expanduser("~/lbug_data/paper_eval")
SECTIONS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "paper",
                                        "sections"))
OUT = os.path.join(SECTIONS, "eval_systems.tex")
OUT_BIGQUERY = os.path.join(SECTIONS, "eval_bigquery.tex")
OUT_SEMBENCH = os.path.join(SECTIONS, "eval_sembench.tex")
OUT_SEMBENCH_BQ = os.path.join(SECTIONS, "eval_sembench_bigquery.tex")
OUT_SEMBENCH_ECOMM = os.path.join(SECTIONS, "eval_sembench_ecomm.tex")
OUT_ABLATION = os.path.join(SECTIONS, "eval_ablation.tex")

MODELS = [("g38", "M1"), ("h55", "M2")]
PRICE = {"g38": (0.825e-6, 4.125e-6), "g38low": (0.825e-6, 4.125e-6),  # OpenRouter, per token
         "h55": (0.10e-6, 0.50e-6)}
SYSTEMS = [("lotus", "LOTUS"), ("flock", "FlockMTL"), ("ipdb", "iPDB"),
           ("neo4j", r"Neo4j$^{\dagger}$"), ("memgraph", "Memgraph"), ("tento", r"\sys{}")]
# Not run on a model (user, 2026-11-13): iPDB's batched requests carry a JSON-schema field that
# Anthropic's API rejects (HTTP 400), so it falls back to one call per row on Haiku 5.5.
SKIPPED = {("ipdb", "h55")}
ROW_QUERIES = ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8", "W9", "W10", "W11"]
GRAPH_QUERIES = ["W12", "W13", "W14", "W15", "W16", "W17", "W18", "W19", "W20", "W21"]
# Images as model input (feature 14; user, 2026-11-15: into Table 3). M2 ran with the engine of
# the merged branch llm-build-graph (W22 and W23 again after the join fixes, 2026-11-16), M1 with
# the main tree at ddb676dba8 (lane G8, 2026-11-16); the records carry an engine field. W22 and W23
# ran again on SemBench's sf500 instead of fashion500 (user, 2026-11-18): Tentō and LOTUS on both
# models with the main tree (Tentō: ddb676dba8 and the uncommitted changes of 2026-11-17/18).
IMAGE_QUERIES = ["W22", "W23", "W24"]

# What each system cannot express (Table 1 and the appendix), and what it expresses only with a
# plain text completion whose answer the client parses (no native operator; marked in the table).
# iPDB, FlockMTL and BigQuery express W12 and W13 as recursive CTEs (user, 2026-11-13).
RECURSIVE_CTE = {"W12", "W13"}
# Images (checked 2026-11-15 in the installed versions and the docs): LOTUS (ImageArray), FlockMTL
# (context_columns of type 'image', since v0.4.0) and BigQuery (ObjectRef) pass images to the
# model, so W22 and W23 are expressible there (LOTUS runs them since 2026-11-16, as SemBench's
# LOTUS code for ecomm Q8/Q9; FlockMTL and BigQuery not run); iPDB, Neo4j (completion takes text;
# only an image embedding) and Memgraph (llm.complete takes text) send text only. W24 builds a
# graph from images, which needs both.
IMAGES_TEXT_ONLY = set(IMAGE_QUERIES)
UNSUPPORTED = {
    "lotus": {"W9", "W24"} | set(GRAPH_QUERIES),
    "flock": {"W9", "W24"} | (set(GRAPH_QUERIES) - RECURSIVE_CTE),
    "ipdb": (set(GRAPH_QUERIES) - RECURSIVE_CTE) | IMAGES_TEXT_ONLY,
    "neo4j": {"W8", "W9", "W14", "W15", "W16", "W17", "W19", "W20", "W21"} | IMAGES_TEXT_ONLY,
    "memgraph": {"W5", "W6", "W8", "W9", "W14", "W15", "W16", "W17", "W19", "W20", "W21"}
                | IMAGES_TEXT_ONLY,
    "tento": set(),
    "bigquery": {"W9", "W24"} | (set(GRAPH_QUERIES) - RECURSIVE_CTE),
}
# User, 2026-11-19: Memgraph's W5 and W6 and Neo4j's and Memgraph's W8 are not expressible (as in
# Table 2: Memgraph has no typed outputs and no semantic aggregation, neither system a semantic
# score). They were run as plain text completions that the client parsed (marked with a double
# dagger until then); those records stay in baselines/ but are no longer shown.
# W24 is not scored in the table (user, 2026-11-15): its lexical precision and recall against Visual
# Genome's objects and relationships are in Section 6.3 (user, 2026-11-19), from
# tento_images/score_w24.py on the three runs of the table.
# W17 (user, 2026-11-18): not scored, since its query does not return the members and the summary
# is free text; W14 and W15 have scorers since that day (w14_truth, w15_truth).
NOT_SCORED = {"W6", "W17", "W19", "W20", "W24"}
PENDING = set()
BIGQUERY_QUERIES = ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8", "W10", "W11", "W12", "W13"]
# SemBench's Movie scenario (sembench_movie.py; user, 2026-11-16): Gemini 3.8 Flash only; the
# baselines run SM5-SM7 once (run_baselines.ONCE), Tentō three times. FlockMTL since 2026-11-17
# (user); it sends them straight to OpenRouter (run_baselines.FLOCK_DIRECT).
SEMBENCH_QUERIES = [f"SM{i}" for i in range(1, 11)]
# All of them since 2026-11-17 20:10: through the proxy its client lost requests on the small ones
# too (run_baselines.FLOCK_DIRECT).
SEMBENCH_FLOCK_DIRECT = SEMBENCH_QUERIES
SEMBENCH_SYSTEMS = [("lotus", "LOTUS"), ("flock", "FlockMTL"), ("ipdb", "iPDB"),
                    ("neo4j", r"Neo4j$^{\dagger}$"),
                    ("memgraph", "Memgraph"), ("tento", r"\sys{}")]
# SemBench's E-Commerce scenario (sembench_ecomm.py; user, 2026-11-18): its sample sf500, Gemini
# 3.8 Flash, Tentō against LOTUS and FlockMTL only; every cell the median of three runs. Tentō's
# records are in sembench_ecomm/tento: three runs on engine adeeb8ceba (2026-11-20, user; the older
# ones in sembench_ecomm/tento.bak-20261120-before-adeeb8ceba).
ECOMM_QUERIES = [f"SE{i}" for i in range(1, 15)]
ECOMM_SYSTEMS = [("lotus", "LOTUS"), ("flock", "FlockMTL"), ("tento", r"\sys{}")]
# The pairs of SM5-SM7: the 256 review rows of one movie (128 distinct reviews, each twice) with
# every row of another reviewId.
SEMBENCH_PAIRS = 65024
# Cells on a purple fill, apart from the comparison of quality (user, 2026-11-17): BigQuery does not
# stop at the LIMIT of SM5 and SM6 and asks the model about some 19,000 pairs to return 10. Its 10
# pairs are still the first ones its model accepted, not chosen among the others; the note says
# what each system asked.
NO_LIMIT_STOP = {("bigquery", "SM5"), ("bigquery", "SM6")}
NOLIMIT = r"\cellcolor{nolimit}"

# ------------------------------------------------------------------------------- ground truth

def rows_of(path):
    return list(csv.DictReader(open(os.path.join(E, "export", path))))


REVIEWS = {int(r["id"]): r for r in rows_of("review.csv")}
MOVIES = {int(r["id"]): r for r in rows_of("movie.csv")}
GT_COUNTRY = {r["code"]: r["gt_country"] for r in rows_of("airport.csv")}
SHYAMALAN = {r["id"] for r in rows_of("person.csv") if r["name"] == "Shyamalan, M. Night"}
SHY_FILMS = {int(w["movie_id"]) for w in rows_of("worked_on.csv")
             if w["person_id"] in SHYAMALAN and w["role"] == "director"}
TWELVE = ['JFK', 'LHR', 'CDG', 'NRT', 'SYD', 'GRU', 'YYZ', 'FRA', 'MAD', 'DEL', 'JNB', 'MEX']
RATINGS = {"G", "PG", "PG-13", "R", "NC-17"}

SYN = {"thriller": "mystery & thriller", "mystery": "mystery & thriller",
       "suspense": "mystery & thriller", "science fiction": "sci-fi", "scifi": "sci-fi",
       "sci fi": "sci-fi", "family": "kids & family", "kids": "kids & family",
       "children's": "kids & family", "biographical": "biography", "biopic": "biography",
       "animated": "animation", "romantic": "romance", "historical": "history",
       "sport": "sports & fitness", "sports": "sports & fitness"}
COUNTRY_ALIAS = {"usa": "united states", "united states of america": "united states", "us": "united states",
                 "uk": "united kingdom", "great britain": "united kingdom", "england": "united kingdom",
                 "scotland": "united kingdom", "wales": "united kingdom",
                 "northern ireland": "united kingdom",
                 "democratic republic of the congo": "congo (kinshasa)", "dr congo": "congo (kinshasa)",
                 "drc": "congo (kinshasa)", "republic of the congo": "congo (brazzaville)",
                 "congo": "congo (brazzaville)", "ivory coast": "cote d'ivoire",
                 "côte d'ivoire": "cote d'ivoire", "south korea": "south korea",
                 "republic of korea": "south korea", "korea": "south korea",
                 "czechia": "czech republic", "russian federation": "russia",
                 "burma": "burma", "myanmar": "burma", "eswatini": "swaziland",
                 "north macedonia": "macedonia", "türkiye": "turkey", "turkiye": "turkey",
                 "cabo verde": "cape verde", "the bahamas": "bahamas", "the gambia": "gambia",
                 "timor-leste": "east timor", "vatican city": "vatican"}


def norm_country(name):
    a = str(name or "").strip().strip(".").lower()
    a = re.sub(r"^the ", "", a)
    return COUNTRY_ALIAS.get(a, a)


def truthy(v):
    if isinstance(v, str):
        return v.strip().lower().startswith(("true", "yes"))
    return bool(v)


def genre_ok(answer, mid):
    labels = {g.strip().lower() for g in MOVIES[mid]["genre_gt"].split(",") if g.strip()}
    a = re.sub(r"[^a-z&' -]", "", str(answer or "").lower()).strip()
    return a in labels or SYN.get(a) in labels


def genre_of(row):
    """The genre of a W5 row: a column, or a field of a JSON answer (FlockMTL, Memgraph)."""
    if len(row) >= 3:
        return row[1]
    m = re.search(r"\{.*\}", str(row[1] or ""), re.S)
    try:
        return json.loads(m.group(0)).get("genre") if m else None
    except ValueError:
        return None


def f1(got, truth):
    got, truth = set(got), set(truth)
    hit = len(got & truth)
    if not hit:
        return 0.0
    p, r = hit / len(got), hit / len(truth)
    return 2 * p * r / (p + r)


def negative_truth():
    return {rid for rid, r in REVIEWS.items() if r["text"] and r["sentiment_gt"] == "NEGATIVE"}


def w13_truth():
    adj = {}
    for f in rows_of("flight.csv"):
        if (GT_COUNTRY.get(f["src"]) == "United States"
                and GT_COUNTRY.get(f["dst"]) == "United States"):
            adj.setdefault(f["src"], set()).add(f["dst"])
    one = adj.get("HNL", set())
    return one | {t for m in one for t in adj.get(m, set())}


def w14_truth():
    """The routes of W14 (the stops after JFK) whose stops all lie in Europe, by w14_europe.csv
    (user, 2026-11-18; Cyprus, the Canary Islands and Madeira count as Europe, by the user's choice): the airports of JFK's one- and two-flight routes through a European or
    transcontinental country, each with its continent decided by the UN geoscheme and, in
    transcontinental countries and remote islands, by where the airport lies (the rule column)."""
    europe = {r["code"] for r in csv.DictReader(open(os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "w14_europe.csv"))) if r["europe"] == "yes"}
    adj = {}
    for f in rows_of("flight.csv"):
        adj.setdefault(f["src"], set()).add(f["dst"])
    one = {a for a in adj.get("JFK", set()) if a in europe}
    return {(a,) for a in one} | {(a, b) for a in one for b in adj.get(a, set())
                                  if b in europe and b != "JFK"}


def w15_truth():
    """(post, comment, subject changes) of W15's reply paths, from export/ldbc_w15_truth.csv,
    written by export_w15_truth.py (the rule of the G3 evaluation: a reply keeps the subject when
    one of the two messages contains the other's first clause, "About X")."""
    return {(int(r["post"]), int(r["comment"]), r["state"]) for r in rows_of("ldbc_w15_truth.csv")}


def w16_truth():
    nbr = {}
    for k in rows_of("ldbc_knows.csv"):
        a, b = int(k["src"]), int(k["dst"])
        nbr.setdefault(a, set()).add(b)
        nbr.setdefault(b, set()).add(a)
    out = {}
    for p, fs in nbr.items():
        fs = fs - {p}
        if 4 <= len(fs) <= 10:
            out[p] = any(not (nbr.get(f, set()) & (fs - {f})) for f in fs)
    return out


def w21_truth():
    """Per company: the country, and each employee's number of friends among the employees.
    export/ldbc_w21_truth.csv was written from ldbc.lbdb (2026-11-13) by
        MATCH (o:Organisation)<-[:workAt]-(m:Person) WITH o, collect(DISTINCT m) AS ms,
          count(DISTINCT m) AS n WHERE n >= 20 AND n <= 40
        MATCH (o)-[:Organisation_isLocatedIn]->(c:Place) UNWIND ms AS m
        OPTIONAL MATCH (m)-[e:knows]-(x:Person) WHERE x IN ms
        RETURN o.name AS company, c.name AS country, m.firstName + ' ' + m.lastName AS name,
          count(e) AS deg;"""
    degrees, country = {}, {}
    for r in rows_of("ldbc_w21_truth.csv"):
        degrees.setdefault(r["company"], {})[r["name"]] = int(r["deg"])
        country[r["company"]] = r["country"]
    return degrees, country


def w21_score(rows):
    """Per group, the share of right answers among the country and the three central members (a
    member is right if it has friends in the group and as many as the third most connected);
    averaged over all groups, a missing group counting 0."""
    degrees, country = w21_truth()
    total = 0.0
    for company, _, answer in rows:
        if company not in degrees or not isinstance(answer, dict):
            continue
        d = degrees[company]
        third = sorted(d.values(), reverse=True)[2]
        names = {str(n).strip() for n in (answer.get("central") or [])}
        hits = sum(1 for n in names if d.get(n, 0) >= max(third, 1))
        ok = norm_country(answer.get("country")) == norm_country(country[company])
        total += (ok + min(hits, 3)) / 4
    return total / len(degrees)


def reference(part):
    """The reference model's answers (reference_opus.py): Claude Opus 5.5, one row per request."""
    path = os.path.join(E, "reference", f"{part}.json")
    return json.load(open(path))["rows"] if os.path.exists(path) else None


def year_of(row):
    """The year of a W5 row: a column, or a field of a JSON answer (FlockMTL, Memgraph)."""
    value = row[2] if len(row) >= 3 else None
    if len(row) == 2:
        m = re.search(r"\{.*\}", str(row[1] or ""), re.S)
        try:
            value = json.loads(m.group(0)).get("year") if m else None
        except ValueError:
            value = None
    try:
        return int(str(value).strip()[:4])
    except (TypeError, ValueError):
        return None


FASHION = os.path.expanduser("~/lbug_data/ecomm_sf500/products.json")
SIMPLE_COLOURS = ["Black", "Blue", "Red", "White", "Orange", "Green"]


def fashion_truth(q):
    """The answer pairs of W22 and W23 on SemBench's ecomm sample sf500 (fashion500 until
    2026-11-18), as in tento_images/score_w22_w23.py: W22, each description of 2,000 characters or
    more with its own product's image; W23, the ordered pairs of the 28 products of the query's
    filter with the same article type and base colour."""
    products = json.load(open(FASHION))
    if q == "W22":
        return {(p["id"], p["id"]) for p in products if len(p["description"]) >= 2000}
    sel = [p for p in products if p["base_colour"] in SIMPLE_COLOURS and not p["colour1"]
           and not p["colour2"] and p["price"] < 800]
    return {(a["id"], b["id"]) for a in sel for b in sel if a["id"] != b["id"]
            and a["base_colour"] == b["base_colour"] and a["article_type"] == b["article_type"]}


def sembench_quality(q, rows):
    """SemBench's metric (sembench_movie.quality), its relative errors turned into 1 minus the
    error (at least 0), so that higher is better throughout, as for W3."""
    import sembench_movie
    if rows is None:
        return None
    v = sembench_movie.quality(q, rows)
    return max(0.0, 1.0 - v) if sembench_movie.METRIC[q] == "relative error" else v


def w24_object_recall(record):
    """W24 in the ablation table: the share of the objects that Visual Genome annotates in the 100
    images that the scene graph of a run names. Matched by word, as the object recall of Section
    6.3 (~/lbug_data/paper_eval/tento_images/score_w24.py, whose object part this repeats). The
    systems table leaves W24 unscored (NOT_SCORED)."""
    def singular(w):
        if len(w) > 4 and w.endswith("ies"):
            return w[:-3] + "y"
        if len(w) > 4 and re.search(r"(sses|xes|ches|shes)$", w):
            return w[:-2]
        if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
            return w[:-1]
        return w

    def norm(t):
        t = re.sub(r"^\d+/", "", (t or "").lower())
        t = re.sub(r"[\s_#-]*\d+$", "", t)
        ws = [w for w in re.sub(r"[^a-z ]", " ", t).split() if w not in ("a", "an", "the")]
        return " ".join(ws[:-1] + [singular(ws[-1])]) if ws else ""

    def head(t):
        return t.split()[-1] if t else ""

    def match(labels, accepted):
        return any(x in accepted or head(x) in accepted for x in labels if x)

    objs = {}
    for img, _, n in record["results"][1][0]["rows"]:
        labels = [norm(n.get("name") or n.get("key"))] + [
            norm(v) for k, v in n.items()
            if isinstance(v, str) and re.search(r"type|kind|category|species", k) and v]
        objs.setdefault(img, []).append(labels)
    found = annotated = 0
    for g in json.load(open(os.path.expanduser("~/lbug_data/vg100/gt.json"))):
        names = {}
        for o in g["objects"]:
            n = norm(o["name"])
            if n:
                names.setdefault(n, set()).update(
                    {norm(x.split(".")[0].replace("_", " ")) for x in o["synsets"]}
                    | {n, head(n)})
        annotated += len(names)
        found += sum(1 for accepted in names.values()
                     if any(match(x, accepted) for x in objs.get(g["image_id"], [])))
    return found / annotated


def quality(q, rows):
    if q in SEMBENCH_QUERIES:
        return sembench_quality(q, rows)
    if q in ECOMM_QUERIES:  # SemBench's metric: F1 or the adjusted Rand index
        import sembench_ecomm
        return sembench_ecomm.quality(q, rows)
    if q in NOT_SCORED or q in PENDING or rows is None:
        return None
    if q in ("W22", "W23"):
        return f1({tuple(row) for row in rows}, fashion_truth(q))
    if q == "W21":
        return w21_score(rows)
    if q == "W4":  # share of the returned posts that mention an athlete
        ref = reference("W4")
        judged = {r[0]: bool(r[1]) for r in ref or []}
        ids = [row[0] for row in rows]
        if not ids or any(i not in judged for i in ids):
            return None  # the reference model has not judged these posts yet
        return sum(judged[i] for i in ids) / len(ids)
    if q == "W12":  # F1 of the end airports against the reference model's
        ref = reference("W12")
        if not ref or not rows:
            return None
        return f1(set(rows[0][2] or []), set(ref[0][2]))
    neg = negative_truth()
    if q == "W1":
        scored = [(rid, v) for rid, v in rows if REVIEWS.get(rid, {}).get("text")]
        return sum(truthy(v) == (rid in neg) for rid, v in scored) / len(scored)
    if q in ("W2", "W5"):
        scored = [(row[0], row[1] if q == "W2" else genre_of(row)) for row in rows
                  if MOVIES[row[0]]["genre_gt"]]
        genre = sum(genre_ok(g, mid) for mid, g in scored) / len(scored)
        if q == "W2":
            return genre
        # W5: the mean of the genre accuracy and the share of years equal to the reference's
        years = {r[0]: r[1] for r in reference("W5_year") or []}
        if not years:
            return None
        got = {row[0]: year_of(row) for row in rows}
        return (genre + sum(got.get(m) == y for m, y in years.items()) / len(years)) / 2
    if q == "W3":  # 1 - relative error of the per-film counts
        truth = {}
        for rid in neg:
            mid = int(REVIEWS[rid]["movie_id"])
            if mid in SHY_FILMS:
                truth[MOVIES[mid]["title"]] = truth.get(MOVIES[mid]["title"], 0) + 1
        got = {t: c for t, c in rows}
        return 1 - sum(abs(got.get(t, 0) - c) for t, c in truth.items()) / sum(truth.values())
    if q == "W7":  # precision of the five returned reviews
        return sum(row[0] in neg for row in rows[:5]) / 5
    if q == "W8":  # pairs of films in the order of their share of positive reviews
        share = {}
        for rid, r in REVIEWS.items():
            mid = int(r["movie_id"])
            if mid in SHY_FILMS and r["text"]:
                pos, n = share.get(MOVIES[mid]["title"], (0, 0))
                share[MOVIES[mid]["title"]] = (pos + (r["sentiment_gt"] == "POSITIVE"), n + 1)
        truth = {t: p / n for t, (p, n) in share.items()}
        got = {t: s for t, s in rows if s is not None}
        titles = sorted(truth)
        pairs = [(a, b) for i, a in enumerate(titles) for b in titles[i + 1:]]
        return sum((got.get(a, 0) - got.get(b, 0)) * (truth[a] - truth[b]) > 0
                   for a, b in pairs) / len(pairs)
    if q == "W9":
        return f1({str(r[0]).strip().upper().replace(" ", "") for r in rows}, RATINGS)
    if q == "W10":
        return f1({(c, norm_country(n)) for c, n in rows},
                  {(c, norm_country(GT_COUNTRY[c])) for c in TWELVE})
    if q == "W11":
        truth = {rid for rid in neg if REVIEWS[rid]["critic"] == "James Berardinelli"}
        return f1({row[0] for row in rows}, truth)
    if q == "W13":
        return f1({row[0] for row in rows}, w13_truth())
    if q == "W14":  # F1 of the routes, as the stops after JFK
        return f1({tuple(row[0][1:]) for row in rows}, w14_truth())
    if q == "W15":  # F1 of (post, comment, number of subject changes)
        return f1({(int(p), int(c), str(s).strip()) for p, c, s in rows}, w15_truth())
    if q == "W16":
        truth = w16_truth()
        scored = [(p, v) for p, v in rows if p in truth]
        return sum(truthy(v) == truth[p] for p, v in scored) / len(truth)
    if q == "W18":
        codes = [c for c in GT_COUNTRY if c < "ATZ"]
        got = {c: n for c, n in rows}
        return sum(norm_country(got.get(c)) == norm_country(GT_COUNTRY[c]) for c in codes) / len(codes)
    return None

# ----------------------------------------------------------------------------------- results

# Further runs of Tentō with the settings of Table 3 (16 rows a request, 16 requests at a time,
# default thinking), made for side checks. User, 2026-11-14: Tentō's cell takes the best of all
# its runs with these settings (the caption says so). batch_test and effort_test: Gemini,
# batch_latency.py at batch 16, threads 16, default effort; tento_batch_check: Haiku, the default
# configuration of the rows-per-request check.
# User, 2026-11-19: Tentō reran W1-W24 three times on engine adeeb8ceba, and every table shows the
# median of these runs, as for the other systems; the side-check runs no longer count (the earlier
# runs are in tento.bak-20261119-before-adeeb8ceba/).
EXTRA_TENTO = {}


def run_paths(system, q, model):
    """The records of one cell's runs, without Tentō's side-check runs."""
    if system == "tento":
        sub = ("sembench_movie/tento" if q in SEMBENCH_QUERIES else
               "sembench_ecomm/tento" if q in ECOMM_QUERIES else "tento")
        return glob.glob(f"{E}/{sub}/{q}-default-{model}-run*.json")
    if system == "bigquery":
        return glob.glob(f"{E}/bigquery/{q}-bigquery-{model}-run*.json")
    return glob.glob(f"{E}/baselines/results/{q}-{system}-{model}-run*.json")


def runs(system, q, model):
    if system == "tento":
        paths = run_paths(system, q, model)
        if q not in SEMBENCH_QUERIES:
            for pattern in EXTRA_TENTO.get(model, []):
                paths += glob.glob(f"{E}/" + pattern.format(q=q))
    else:
        paths = glob.glob(f"{E}/baselines/results/{q}-{system}-{model}-run*.json")
    if system == "bigquery":
        paths = glob.glob(f"{E}/bigquery/{q}-bigquery-{model}-run*.json")
    out = []
    pin, pout = PRICE[model]
    for p in sorted(paths):
        d = json.load(open(p))
        if d.get("skipped"):
            continue
        u = d.get("usage") or {}
        # The baselines' calls are counted at the proxy or in Cloud Monitoring, one per request
        # sent; requests refused with HTTP 429 (rate limit) and sent again are not counted (user,
        # 2026-11-13; the tables say so). Tentō's engine counts its own requests, retries included.
        if system != "tento" and u and "rate_limited_calls" not in u:
            print(f"warning: {p} has no rate_limited_calls; rerun --recount / --usage")
        calls = u.get("calls") if system == "tento" else (
            (u.get("calls") or 0) - (u.get("rate_limited_calls") or 0))
        cost = (u.get("prompt_tokens") or 0) * pin + (u.get("completion_tokens") or 0) * pout
        if d.get("timeout"):
            # The calls and tokens up to the cap, where the runner counted them.
            out.append({"timeout": True, "calls": calls if u else None, "cost": cost})
            continue
        if d.get("error") or "seconds" not in d:
            continue
        rows = d["results"][-1][-1]["rows"] if "results" in d else d.get("rows")
        out.append({"timeout": False, "seconds": float(d["seconds"]), "calls": calls, "cost": cost,
                    "quality": quality(q, rows)})
    return out


def failed_runs(system, q, model):
    """The errors of the runs that ended with a runtime error (not a timeout)."""
    errors = []
    for p in sorted(run_paths(system, q, model)):
        d = json.load(open(p))
        if not d.get("skipped") and not d.get("timeout") and d.get("error"):
            errors.append(str(d["error"]))
    return errors


# Short reasons for the table note, by a phrase of the system's error message.
FAILURE_REASONS = [
    ("No matching JSON end found", "it cannot parse an answer of the model"),
    ("Output extraction error", "an empty or unreadable answer of the model ends the query, "
                                "since FlockMTL does not retry"),
    ("Empty streaming response", "a request ends without an answer"),
    # FlockMTL's message when OpenRouter's stream ends with finish_reason "error" (SemBench SM5,
    # 2026-11-17): the same failure as an empty answer.
    ("did not finish successfully", "an empty or unreadable answer of the model ends the query, "
                                    "since FlockMTL does not retry"),
]


# Cells whose error message hides the cause, with the cause found by hand (user, 2026-11-16):
# FlockMTL reports Anthropic's HTTP 400 for an image labelled image/png that is a JPEG as an empty
# answer (seen by sending its captured request to OpenRouter as it is).
FAILURE_CAUSE = {("flock", "W22", "h55"): "it labels the JPEG images as PNG, which Anthropic's "
                                          "API refuses",
                 ("flock", "W23", "h55"): "it labels the JPEG images as PNG, which Anthropic's "
                                          "API refuses",
                 # 2026-11-17: FlockMTL sends every request of a batch at once (W22's first: 125
                 # requests, 236 MB; W23's: 228, about 1 GB). Replaying W22's first batch with curl
                 # (HTTP/2, google/gemini-2.5-flash-lite) three times, 3, 1 and 0 of the 125
                 # uploads ended with a TLS alert (bad record mac). FlockMTL does not read curl's
                 # result: a request without a reply shows as an empty response with the last
                 # status seen, 100 (Continue, the answer to Expect: 100-continue).
                 ("flock", "W22", "g38"): "it uploads all requests of a batch at once, 125 "
                                          "requests with 236\\,MB of images in W22's first, and "
                                          "does not retry when a few of these uploads end with a "
                                          "TLS error, as 0 to 3 of the 125 did in each of three "
                                          "replays of that batch",
                 ("flock", "W23", "g38"): "it uploads all requests of a batch at once, 125 "
                                          "requests with 236\\,MB of images in W22's first, and "
                                          "does not retry when a few of these uploads end with a "
                                          "TLS error, as 0 to 3 of the 125 did in each of three "
                                          "replays of that batch"}


def failure_reason(errors):
    reasons = []
    for e in errors:
        reasons.append(next((r for phrase, r in FAILURE_REASONS if phrase in e),
                            "a runtime error"))
    return max(set(reasons), key=reasons.count)


# The cells shown as runtime failures while a table is written: (system, query, model, reason).
FAILED = []
# Cells shown as failures although some of their runs finished: (system, query, model) -> (runs
# that failed, all runs). User, 2026-11-20: a cell of another system whose runs mostly failed is a
# runtime failure too (iPDB's W12 with M1 finished in three of five runs and stays a number;
# FlockMTL's SE7 with M1 and W13 with M2 finished in one of three).
PARTIAL = {}
# Cells shown as runtime failures without a run on that model, by the user's decision: the query
# failed in every run on the other model (user, 2026-11-16: FlockMTL's W12, and its W7 after two
# more runs on Haiku failed as well, since it does not retry). The note says that they were not run.
FAILED_UNRUN = {("flock", "W7", "g38"): "h55", ("flock", "W12", "g38"): "h55"}


def cell(system, q, model, tento_best=True):
    """('unsupported' | 'skipped' | 'pending-run' | 'timeout' | 'ok', medians, number of runs);
    tento_best=False gives Tentō's median as for the other systems (Tables 4-6)."""
    if q in UNSUPPORTED[system]:
        return "unsupported", None, 0
    if (system, model) in SKIPPED:
        return "skipped", None, 0
    rs = runs(system, q, model)
    errors = failed_runs(system, q, model)
    if not rs or (system != "tento" and len(errors) > len(rs)):
        # Every run, or most runs, ended with a runtime error (user, 2026-11-14: a cross on
        # another fill than the one of a query the system cannot express, as in Table 6 of the
        # iPDB paper; user, 2026-11-20: most runs).
        if errors:
            reason = FAILURE_CAUSE.get((system, q, model)) or failure_reason(errors)
            if rs:
                PARTIAL[(system, q, model)] = (len(errors), len(errors) + len(rs))
            return "failed", {"reason": reason}, len(errors)
        if (system, q, model) in FAILED_UNRUN:
            return "failed", {"reason": None, "unrun": FAILED_UNRUN[(system, q, model)]}, 0
        return "pending-run", None, 0
    finished = [r for r in rs if not r["timeout"]]
    if system == "tento" and finished and tento_best:
        # User, 2026-11-14: of the runs of one configuration, Tentō's cell shows its best run
        # (the highest quality, then the lowest cost, then the shortest time), the other systems'
        # cells the median of their runs. The captions say so.
        best = min(finished, key=lambda r: (-r["quality"] if r["quality"] is not None else 0,
                                            r["cost"], r["seconds"]))
        return "ok", {k: best[k] for k in ("seconds", "calls", "cost", "quality")}, len(rs)
    if any(r["timeout"] for r in rs):
        t = [r for r in rs if r["timeout"] and r["calls"]]
        med = {"calls": statistics.median(r["calls"] for r in t),
               "cost": statistics.median(r["cost"] for r in t)} if t else None
        return "timeout", med, len(rs)
    med = {k: statistics.median(r[k] for r in rs) for k in ("seconds", "calls", "cost")}
    qs = [r["quality"] for r in rs if r["quality"] is not None]
    med["quality"] = statistics.median(qs) if qs else None
    return "ok", med, len(rs)

# ------------------------------------------------------------------------------------- LaTeX

BEST = r"\cellcolor{best}"


def best_cell(c):
    """A best cell: bold on light blue (user, 2026-11-14: readable in grayscale and with red-green
    colour blindness, where the earlier light green looked like the light red and the grey)."""
    return c if c.startswith(BEST) else BEST + r"\textbf{" + c + "}"


def fmt_calls(n):
    return f"{n / 1000:.1f}K" if n >= 1000 else f"{n:.0f}"


def fmt_cost(c):
    return r"\$<0.001" if c < 0.0005 else f"\\${c:.3f}"


def fmt_secs(s):
    return f"{s:,.0f}\\,s" if s >= 100 else f"{s:.1f}\\,s"


def row_cells(q, entries, bar_after_last=False, tento_best=True):
    """The LaTeX cells of one row; entries are the (system, model) of its column groups, and
    bar_after_last draws the rule after the last group (another block of groups follows);
    tento_best=False shows Tentō's median (Tables 4-6; user, 2026-11-18)."""
    cells = {s: cell(s, q, model, tento_best) for s, model in entries}
    last = None if bar_after_last else entries[-1][0]
    ok = {s: m for s, (kind, m, _) in cells.items() if kind == "ok"}
    # Tentō is the only system that answers: every other system cannot express the query, was
    # skipped, or reached the cap. All of Tentō's cells are then shaded (user, 2026-11-14). A
    # system not run yet keeps the row unshaded.
    others = [kind for s, (kind, _, _) in cells.items() if s != "tento"]
    only_tento = (cells.get("tento", ("",))[0] == "ok" and bool(others)
                  and all(kind in ("unsupported", "skipped", "timeout", "failed")
                          for kind in others))
    # 2026-11-15: the best values are compared as printed, so every cell that shows the best cost,
    # quality or time is marked. Before, the unrounded values decided: in W6, Tentō's 1 call at
    # $0.003 was not marked next to Neo4j's 3 calls at $0.003 (unrounded $0.00002 lower).
    best = {}
    if len(ok) >= 2:
        best["cost"] = fmt_cost(min(m["cost"] for m in ok.values()))
        best["seconds"] = fmt_secs(min(m["seconds"] for m in ok.values()))
        qs = [m["quality"] for s, m in ok.items()
              if m["quality"] is not None and (s, q) not in NO_LIMIT_STOP]
        if len(qs) >= 2:
            best["quality"] = f"{max(qs):.3f}"
    out = []
    for s, _ in entries:
        kind, m, n = cells[s]
        bar = "|" if s != last else ""
        if kind == "unsupported":
            out.append(rf"\multicolumn{{3}}{{c{bar}}}{{\cellcolor{{nosupport}}\no}}")
            continue
        if kind == "skipped":
            out.append(rf"\multicolumn{{3}}{{c{bar}}}{{\cellcolor{{notrun}}skipped$^{{\S}}$}}")
            continue
        if kind == "failed":
            out.append(rf"\multicolumn{{3}}{{c{bar}}}{{\cellcolor{{failed}}\no}}")
            FAILED.append((s, q, dict(entries)[s], m["reason"]))
            continue
        if kind == "pending-run":
            out.append(rf"\multicolumn{{3}}{{c{bar}}}{{\cellcolor{{notrun}}\textit{{not run yet}}}}")
            continue
        if kind == "timeout":
            spent = (f" after {fmt_calls(m['calls'])}\\,|\\,{fmt_cost(m['cost'])}" if m else "")
            out.append(rf"\multicolumn{{3}}{{c{bar}}}{{\cellcolor{{timeout}}Timeout $>$ 2\,h{spent}}}")
            continue
        c1 = f"{fmt_calls(m['calls'])}\\,|\\,{fmt_cost(m['cost'])}"
        if "cost" in best and fmt_cost(m["cost"]) == best["cost"]:
            c1 = best_cell(c1)
        if q in NOT_SCORED:
            c2 = "--"
        elif q in PENDING or m["quality"] is None:
            c2 = r"\textit{pend.}"
        else:
            c2 = f"{m['quality']:.3f}"
            if "quality" in best and c2 == best["quality"]:
                c2 = best_cell(c2)
        c3 = fmt_secs(m["seconds"])
        if "seconds" in best and c3 == best["seconds"]:
            c3 = best_cell(c3)
        if s == "tento" and only_tento:
            c1, c2, c3 = (best_cell(c) for c in (c1, c2, c3))
        if (s, q) in NO_LIMIT_STOP:
            c1, c2, c3 = (NOLIMIT + c.replace(BEST, "") for c in (c1, c2, c3))
        out.append(f"{c1} & {c2} & {c3}")
    return out, cells


def header(names):
    """The two header lines over the column groups, named in order."""
    groups = [rf"\multicolumn{{3}}{{c{'|' if i < len(names) - 1 else ''}}}{{\textbf{{{n}}}}}"
              for i, n in enumerate(names)]
    return [" & ".join(groups), " & ".join([r"Calls\,|\,Cost & Quality & Latency"] * len(names))]


def summarize(label, raw):
    parts = []
    for s, (kind, m, n) in raw.items():
        if kind == "ok":
            qual = "-" if m["quality"] is None else f"{m['quality']:.3f}"
            parts.append(f"{s}:{m['calls']:.0f}c ${m['cost']:.3f} q={qual} {m['seconds']:.0f}s n={n}")
        elif kind != "unsupported":
            parts.append(f"{s}:{kind}")
    print(label, " | ".join(parts))


# Queries scored against the reference model's answers, not a ground truth of the data: marked
# after the query's name, with a note under each table (user, 2026-11-13).
NEAR_TRUTH = {"W4", "W5", "W12"}
NEAR_TRUTH_TEXT = (r"$^{*}$\,Quality against a near-ground truth from Claude Opus~5.5, asked one "
                   r"row per request (W5: the release years; its genres come from the data).")
NEAR_TRUTH_NOTE = rf"\par\smallskip{{\raggedright\footnotesize {NEAR_TRUTH_TEXT}\par}}"
# Notes under the main table: the near-ground truth, Neo4j's configuration, iPDB on Haiku.
SYSTEMS_NOTE = (rf"\par\smallskip{{\raggedright\footnotesize {NEAR_TRUTH_TEXT}\\"
                r"$^{\dagger}$\,We changed the configuration of Neo4j's GenAI plugin so that it can "
                r"call the models through OpenRouter (its OpenAI provider's base URL, "
                r"\texttt{genai.openai.baseurl}); its code is unchanged.\\"
                r"$^{\S}$\,Skipped: Haiku~5.5 does not accept iPDB's request format (Anthropic's "
                r"API rejects a field of the JSON schema of iPDB's batched requests).\\"
                # User, 2026-11-14 (run_baselines.FLOCK_DIRECT and ipdb_run).
                r"FlockMTL's calls on W7, W12, W13, W22 and W23 are its own count "
                r"(\texttt{flock\_get\_metrics}): it sent these queries straight to OpenRouter, "
                r"since the proxy that counts the calls of the other runs lost part of the some "
                r"500 connections that FlockMTL opens at once for a vector of 2,048 rows. iPDB runs with its HTTP timeout set to the two-hour cap; with the default "
                r"of 30\,s it sends a slow request again and fails after three retries.\\"
                # User, 2026-11-15: W22-W24 in Table 3 (on M1 too since 2026-11-16); W22 and W23
                # on SemBench's sf500 instead of fashion500 since 2026-11-18 (user).
                r"The data of W22 and W23 are SemBench's ecomm sample of 500 products of the "
                r"Fashion Product Images dataset~\cite{aggarwal2019fashion} with an image each, "
                r"the data of W24 vg100, the first 100 images of Visual "
                r"Genome~v1.2~\cite{krishna2017visualgenome}.\par}")


def failure_note(one_model=False):
    """The runtime failures of a table, grouped by system and reason; one_model leaves out the
    model of each cell."""
    if not FAILED:
        return ""
    names, labels = dict(SYSTEMS + [("bigquery", "BigQuery")]), dict(MODELS)
    groups = {}
    for system, q, model, reason in FAILED:
        if reason is not None:
            cell = q if one_model else f"{q} with {labels[model]}"
            if (system, q, model) in PARTIAL:
                cell += " in {} of {} runs".format(*PARTIAL[(system, q, model)])
            groups.setdefault((system, reason), []).append(cell)
    parts = [f"{names[system]} on {', '.join(cells)} ({reason})"
             for (system, reason), cells in groups.items()]
    unrun = {}
    for system, q, model, reason in FAILED:
        if reason is None:
            unrun.setdefault((system, model, FAILED_UNRUN[(system, q, model)]), []).append(q)
    sentences = []
    for (system, model, other), qs in unrun.items():
        many = len(qs) > 1
        sentences.append(f" {names[system]}'s {' and '.join(qs)} with {labels[model]} "
                         f"{'were' if many else 'was'} not run, since {'they' if many else 'it'} "
                         f"failed in every run with {labels[other]}.")
    return (r"\\\colorbox{failed}{\no}\,Failed with a runtime error in every run, or in most "
            r"runs where their number is given: "
            + "; ".join(parts) + "." + "".join(sentences))


def qlabel(q):
    return q + r"$^{*}$" if q in NEAR_TRUTH else q


def rate_limit_note():
    """The note under the BigQuery table: Vertex AI's 429 refusals per counted call, by query
    (median over the runs)."""
    parts = []
    for q in BIGQUERY_QUERIES:
        ratios = []
        for p in glob.glob(f"{E}/bigquery/{q}-bigquery-g38-run*.json"):
            u = json.load(open(p)).get("usage") or {}
            limited = u.get("rate_limited_calls")
            if limited is not None and u.get("calls"):
                ratios.append(limited / (u["calls"] - limited))
        if ratios and statistics.median(ratios) >= 0.005:
            parts.append(f"{statistics.median(ratios) * 100:.0f}\\% in {q}")
    listed = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)
    return (r"Calls do not count the requests that Vertex AI refused with HTTP 429 (its rate "
            r"limit) and BigQuery sent again. Measured against the counted calls, these "
            r"refusals were " + listed + r"; the other queries had none.")


def bigquery_table():
    """BigQuery against Tentō at low thinking effort, on the queries BigQuery runs."""
    entries = [("bigquery", "g38"), ("tento", "g38low")]
    lines = [r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
             r"~/lbug_data/paper_eval; do not edit by hand.",
             r"\begin{table}[t]",
             r"\caption{BigQuery against \sys{} with Gemini~3.8 Flash at low thinking effort "
             r"(the median over three runs, but W3, W7, W12 "
             r"and W13 ran once on BigQuery, since their "
             r"first run reached the cap). BigQuery's AI functions "
             r"barely think, so \sys{} asks OpenRouter for reasoning effort \texttt{low}, under "
             r"which the model does not think either. Columns, quality and shading as in "
             r"Table~\ref{tab:systems}; a timeout shows the calls and cost up to the cap.}",
             r"\label{tab:bigquery}",
             r"\resizebox{\columnwidth}{!}{%",
             r"\begin{tabular}{l|rcr|rcr}",
             r"\toprule"]
    top, second = header(["BigQuery", r"\sys{} (low thinking)"])
    lines += [" & " + top + r" \\", "Query & " + second + r" \\", r"\midrule"]
    for q in BIGQUERY_QUERIES:
        cells, raw = row_cells(q, entries, tento_best=False)
        lines.append(f"{qlabel(q)} & " + " & ".join(cells) + r" \\")
        summarize(f"{q} g38 vs g38low", raw)
    note = (rf"\par\smallskip{{\raggedright\footnotesize {NEAR_TRUTH_TEXT}\\"
            rf"{rate_limit_note()}\par}}")
    lines += [r"\bottomrule", r"\end{tabular}}", note, r"\end{table}"]
    with open(OUT_BIGQUERY, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT_BIGQUERY)


def bigquery_pairs(q):
    """BigQuery's median counted calls on q, or None."""
    calls = []
    for p in run_paths("bigquery", q, "g38"):
        u = json.load(open(p)).get("usage") or {}
        if u.get("calls") is not None:
            calls.append(u["calls"] - (u.get("rate_limited_calls") or 0))
    return statistics.median(calls) if calls else None


def sembench_table():
    """SemBench Movie on Gemini 3.8 Flash, the systems at the model's default thinking. BigQuery
    against Tentō at low thinking has a table of its own (user, 2026-11-17: the one table with
    eight column groups was too small to read), from sembench_bigquery_table()."""
    entries = [(s, "g38") for s, _ in SEMBENCH_SYSTEMS]
    names = [n for _, n in SEMBENCH_SYSTEMS]
    lines = [r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
             r"~/lbug_data/paper_eval; do not edit by hand.",
             r"\begin{table*}[t]",
             r"\caption{SemBench's Movie scenario~\cite{lao2026sembench} (its data \texttt{sf\_2000}: "
             r"116 movies and 2,000 reviews; SM$i$ is its query Q$i$) with Gemini~3.8 Flash through "
             r"OpenRouter at the model's default thinking (BigQuery: "
             r"Table~\ref{tab:sembench-bigquery}). The median over three runs, but SM5--SM7 ran "
             r"once on the systems other than \sys{}. Quality as "
             r"SemBench's evaluator computes it, against the result of its gold SQL on the same "
             r"data: F1 (SM1, SM2, SM5 and SM6 with the recall measured against their "
             r"\texttt{LIMIT}; SM7 over unordered pairs), 1 minus the relative error (SM3, SM4; "
             r"SM8 averaged over its two sentiments), Spearman's rank correlation with the stored "
             r"scores (SM9: the reviews' own scores, SM10: the movies' audience scores). Calls, "
             r"cost, latency and shading as in Table~\ref{tab:systems}; a timeout shows the calls "
             r"and cost up to the cap.}",
             r"\label{tab:sembench}",
             r"\resizebox{\textwidth}{!}{%",
             r"\begin{tabular}{l|" + "|".join(["rcr"] * len(names)) + "}",
             r"\toprule"]
    top, second = header(names)
    lines += [" & " + top + r" \\", "Query & " + second + r" \\", r"\midrule"]
    FAILED.clear()
    for q in SEMBENCH_QUERIES:
        cells, raw = row_cells(q, entries, tento_best=False)
        lines.append(f"{q} & " + " & ".join(cells) + r" \\")
        summarize(f"{q} g38", raw)
    direct = ("all of these queries" if SEMBENCH_FLOCK_DIRECT == SEMBENCH_QUERIES else
              ", ".join(SEMBENCH_FLOCK_DIRECT[:-1]) + " and " + SEMBENCH_FLOCK_DIRECT[-1])
    notes = [r"$^{\dagger}$\,With the configuration of Table~\ref{tab:systems}.",
             r"FlockMTL's calls are its own count, as on W7 in Table~\ref{tab:systems}: it sent "
             + direct + r" straight to OpenRouter."]
    failures = failure_note(one_model=True)
    note = (r"\par\smallskip{\raggedright\footnotesize " + r"\\".join(notes) + failures
            + r"\par}")
    lines += [r"\bottomrule", r"\end{tabular}}", note, r"\end{table*}"]
    with open(OUT_SEMBENCH, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT_SEMBENCH)


def sembench_bigquery_table():
    """BigQuery against Tentō at low thinking on SemBench Movie, as eval_bigquery.tex on the
    workload."""
    entries = [("bigquery", "g38"), ("tento", "g38low")]
    lines = [r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
             r"~/lbug_data/paper_eval; do not edit by hand.",
             r"\begin{table}[t]",
             r"\caption{BigQuery against \sys{} on SemBench's Movie scenario with Gemini~3.8 Flash "
             r"at low thinking effort, as in Table~\ref{tab:bigquery} (the median over three "
             r"runs, but SM5--SM7 ran once on BigQuery). Quality "
             r"as in Table~\ref{tab:sembench}; columns and shading as in "
             r"Table~\ref{tab:systems}; \colorbox{nolimit}{purple}: BigQuery did not stop at the "
             r"\texttt{LIMIT} (see the note).}",
             r"\label{tab:sembench-bigquery}",
             r"\resizebox{\columnwidth}{!}{%",
             r"\begin{tabular}{l|rcr|rcr}",
             r"\toprule"]
    top, second = header(["BigQuery", r"\sys{} (low thinking)"])
    lines += [" & " + top + r" \\", "Query & " + second + r" \\", r"\midrule"]
    FAILED.clear()
    for q in SEMBENCH_QUERIES:
        cells, raw = row_cells(q, entries, tento_best=False)
        lines.append(f"{q} & " + " & ".join(cells) + r" \\")
        summarize(f"{q} g38 vs g38low", raw)
    notes = []
    asked = [bigquery_pairs(q) for q in ("SM5", "SM6")]
    with contextlib.redirect_stdout(io.StringIO()):
        bq = [cell("bigquery", q, "g38") for q in ("SM5", "SM6")]
        low = [cell("tento", q, "g38low", tento_best=False) for q in ("SM5", "SM6")]
    if all(asked) and all(c[0] == "ok" for c in bq + low):
        notes.append(r"\colorbox{nolimit}{\phantom{\no}}\,BigQuery does not stop at the "
                     r"\texttt{LIMIT} of SM5 and SM6: to return 10 pairs it asked the model about "
                     rf"{asked[0]:,.0f} and {asked[1]:,.0f} of the {SEMBENCH_PAIRS:,} pairs "
                     rf"(\${bq[0][1]['cost']:.2f} and \${bq[1][1]['cost']:.2f}), one question per "
                     r"pair, and returned 10 of those the model accepted. \sys{} (low "
                     rf"thinking) made {low[0][1]['calls']:.0f} and {low[1][1]['calls']:.0f} calls: it "
                     r"asks for the sentiment of each review and pairs the reviews by it, so a review "
                     r"whose sentiment it misjudges puts wrong pairs into its answer. The quality of "
                     r"these BigQuery cells is not marked as best.")
    failures = failure_note(one_model=True)
    text = r"\\".join(notes) + (failures if notes else failures.removeprefix(r"\\"))
    note = (r"\par\smallskip{\raggedright\footnotesize " + text + r"\par}") if text else ""
    lines += [r"\bottomrule", r"\end{tabular}}", note, r"\end{table}"]
    with open(OUT_SEMBENCH_BQ, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT_SEMBENCH_BQ)


def sembench_ecomm_table():
    """SemBench E-Commerce on Gemini 3.8 Flash: Tentō against LOTUS and FlockMTL (user,
    2026-11-18), the median of three runs in every cell."""
    entries = [(s, "g38") for s, _ in ECOMM_SYSTEMS]
    names = [n for _, n in ECOMM_SYSTEMS]
    lines = [r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
             r"~/lbug_data/paper_eval; do not edit by hand.",
             r"\begin{table}[t]",
             r"\caption{SemBench's E-Commerce scenario~\cite{lao2026sembench} (its sample "
             r"\texttt{sf\_500}: 500 products of the Fashion Product Images "
             r"dataset~\cite{aggarwal2019fashion} with an image each; SE$i$ is its query Q$i$) with "
             r"Gemini~3.8 Flash through OpenRouter at the model's default thinking; the median "
             r"over three runs. The questions are SemBench's (its BigQuery queries) for every "
             r"system. Quality as SemBench's evaluator computes it, against the result of its "
             r"gold SQL on the same data: F1 over the returned products, pairs and outfits, the "
             r"adjusted Rand index for SE3--SE6. \sys{} judges SE8 and SE14 on the three images "
             r"nearest to each description in a vector index; LOTUS and FlockMTL judge every "
             r"pair. Calls, cost, latency and shading as in Table~\ref{tab:systems}; a timeout "
             r"shows the calls and cost up to the cap.}",
             r"\label{tab:sembench-ecomm}",
             # One column, as Table 7 (user, 2026-11-19: the full-width table was scaled up beyond the
             # text's size once the task column went); narrower column padding, and rows stretched
             # to the height of Table 7's rows.
             r"\setlength{\tabcolsep}{2pt}",
             r"\renewcommand{\arraystretch}{1.24}",
             r"\resizebox{\columnwidth}{!}{%",
             r"\begin{tabular}{l|" + "|".join(["rcr"] * len(names)) + "}",
             r"\toprule"]
    top, second = header(names)
    lines += [" & " + top + r" \\", "Query & " + second + r" \\", r"\midrule"]
    FAILED.clear()
    for q in ECOMM_QUERIES:
        cells, raw = row_cells(q, entries, tento_best=False)
        lines.append(f"{q} & " + " & ".join(cells) + r" \\")
        summarize(f"{q} g38", raw)
    notes = [r"FlockMTL's calls are its own count, as on W7 in Table~\ref{tab:systems}: it sent "
             r"all of these queries straight to OpenRouter."]
    failures = failure_note(one_model=True)
    note = (r"\par\smallskip{\raggedright\footnotesize " + r"\\".join(notes) + failures
            + r"\par}")
    lines += [r"\bottomrule", r"\end{tabular}}", note, r"\end{table}"]
    with open(OUT_SEMBENCH_ECOMM, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT_SEMBENCH_ECOMM)


# Each optimization with and without it (Section 6, user 2026-11-19: write the evaluation), in the
# order of Section 5. SWITCHED: a setting switches the optimization off on a query of the
# workload; W13's semantic_path_pruning run is left out, since that query asked the model the same
# 2,393 inputs with and without it. User, 2026-11-23: the table of development stages in Section 5
# is gone, so this table also shows batching across vectors (W11), placement (W4), shared answers
# (W12), join decomposition on images (W23) and the images of a request (W24); the kNN candidates
# of W22 are not run (user: not for now). The same day (user), two rows without a rerun of the
# off side, where "off" is the engine before the change:
#   join decomposition within a pattern: SM7 on Haiku before and after the change (the test runs
#     of 2026-11-16 in sembench_movie/test_h55 and test_h55_decomp3), and the final engine's runs
#     on M1 as in the SemBench table.
#   joins across patterns: SE11 ran out of memory in all three runs before the change (Gemini 3.8
#     Flash); on is the final engine's runs as in the SemBench E-Commerce table.
# The capped and shuffled slices of the early stop (W4: 29 requests before, 3 after, on Gemini 2.5
# Flash) had a row for an hour and lost it again (user): Section 5.5 tells that story in the text.
SWITCHED = [
    ("W18", "no_batching", "Batching (16 rows a request)"),
    ("W11", "no_vector_batching", "Batching across vectors"),
    ("W4", "pushdown", "Cost-based placement"),
    ("W4", "no_limit_stop", r"Stop at \texttt{LIMIT}"),
    ("W7", "no_limit_stop", r"Stop under \texttt{ORDER BY} \ldots{} \texttt{LIMIT}"),
    ("W12", "no_share_cache", "Shared answers"),
    ("W12", "no_path_pruning", "Judging during the search"),
    ("W14", "no_path_rewrite", "Path decomposition"),
    ("W10", "no_join_rewrite", "Join decomposition"),
    ("W24", "images16", "Four images a request (off: 16)"),
    ("W23", "no_decomposition", "Join decomposition on images"),
]


def record_runs(paths, q, model):
    """The finished runs among run_tento.py's records at `paths`, priced for `model`."""
    out = []
    pin, pout = PRICE[model]
    for p in sorted(paths):
        d = json.load(open(p))
        if d.get("timeout") or d.get("error") or "seconds" not in d:
            continue
        u = d.get("usage") or {}
        rows = d["results"][-1][-1]["rows"] if "results" in d else d.get("rows")
        out.append({"seconds": float(d["seconds"]), "calls": u.get("calls"),
                    "cost": (u.get("prompt_tokens") or 0) * pin
                    + (u.get("completion_tokens") or 0) * pout,
                    "quality": (w24_object_recall(d) if q == "W24" and "results" in d
                                else quality(q, rows))})
    return out


def config_runs(q, config, model):
    """Tentō's runs of one configuration in tento/ (no side-check runs), as runs() gives them."""
    return record_runs(glob.glob(f"{E}/tento/{q}-{config}-{model}-run*.json"), q, model)


def config_median(rs):
    med = {k: statistics.median(r[k] for r in rs) for k in ("seconds", "calls", "cost")}
    qs = [r["quality"] for r in rs if r["quality"] is not None]
    med["quality"] = statistics.median(qs) if qs else None
    return med


def ablation_groups():
    """The groups of the ablation table: a title and its lines (query, model label, on, off). A
    side is a list of runs (shown by their median), "failed" or None."""
    groups = []
    for q, config, name in SWITCHED:
        groups.append((name, [(q, label, config_runs(q, "default", model),
                               config_runs(q, config, model)) for model, label in MODELS]))
    sm = f"{E}/sembench_movie"
    groups.append(("Join decomposition within a pattern", [
        ("SM7", "M1", record_runs(run_paths("tento", "SM7", "g38"), "SM7", "g38"), None),
        ("SM7", "M2",
         record_runs([f"{sm}/test_h55_decomp3/SM7-default-h55-run1.json"], "SM7", "h55"),
         record_runs([f"{sm}/test_h55/SM7-default-h55-run1.json"], "SM7", "h55"))]))
    groups.append(("Semantic joins across patterns", [
        ("SE11", "M1", record_runs(run_paths("tento", "SE11", "g38"), "SE11", "g38"),
         "failed")]))
    return groups


def ablation_cell(side):
    if side == "failed":
        return r"\multicolumn{3}{c}{\cellcolor{failed}\no}"
    if not side:
        return r"\multicolumn{3}{c}{--}"
    c = config_median(side)
    qual = "--" if c["quality"] is None else f"{c['quality']:.3f}"
    return (f"{fmt_calls(c['calls'])}\\,|\\,{fmt_cost(c['cost'])} & {qual} & "
            f"{fmt_secs(c['seconds'])}")


def ablation_table():
    """Tentō with and without each optimization: see SWITCHED and ablation_groups()."""
    lines = [r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
             r"~/lbug_data/paper_eval; do not edit by hand.",
             r"\begin{table}[t]",
             # User, 2026-11-23: the caption does not say how the numbers were obtained.
             r"\caption{\sys{} with each optimization (on) and without it (off), in the order of "
             r"Section~\ref{sec:optimizations}. Columns as in Table~\ref{tab:systems}; quality as "
             r"there and, for SM7 and SE11, as in Tables~\ref{tab:sembench} "
             r"and~\ref{tab:sembench-ecomm}; for W24, the recall of the objects that Visual "
             r"Genome annotates (Section~\ref{sec:eval-graph}).}",
             r"\label{tab:ablation}",
             r"\setlength{\tabcolsep}{3pt}",
             r"\resizebox{\columnwidth}{!}{%",
             r"\begin{tabular}{ll|rcr|rcr}",
             r"\toprule"]
    top, second = header(["On", "Off"])
    lines += [" & & " + top + r" \\", "Query & Model & " + second + r" \\"]
    for name, group in ablation_groups():
        lines += [r"\midrule", rf"\multicolumn{{8}}{{l}}{{\textit{{{name}}}}} \\"]
        for i, (q, label, on, off) in enumerate(group):
            cells = [ablation_cell(on), ablation_cell(off)]
            lines.append(f"{q if i == 0 else ''} & {label} & " + " & ".join(cells) + r" \\")
            print(f"{name} {q} {label}: on {cells[0]} | off {cells[1]}".replace("\\,", " "))
    # W10 with M2: in all three default runs the model answered at plan time that the condition
    # cannot be split (llm_rows 2,820 = every pair), so the join was not decomposed.
    note = (r"\par\smallskip{\raggedright\footnotesize With M2, the model answered at plan time "
            r"that W10's condition cannot be split, in every run, so W10 asked about all 2,820 "
            r"pairs with the decomposition on as well.\\"
            r"W24: a request holds at most four distinct images; off, it holds up to 16, one "
            r"for each of its rows.\\"
            r"For SM7 with M2 and for SE11, off is the engine before the change. "
            r"\colorbox{failed}{\no}\,Ran out of memory in every run.\par}")
    lines += [r"\bottomrule", r"\end{tabular}}", note, r"\end{table}"]
    with open(OUT_ABLATION, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT_ABLATION)


def main():
    bigquery_table()
    lines = []
    lines.append(r"% Generated by ladybug/scripts/paper/make_eval_table.py from the runs in "
                 r"~/lbug_data/paper_eval; do not edit by hand.")
    # [tp]: the table fills most of a page, and with [t] alone LaTeX held it (and every table
    # after it) back until the end of the paper (2026-11-15).
    lines.append(r"\begin{table*}[tp]")
    lines.append(r"\caption{Model calls and cost, answer quality and latency of each system on "
                 r"the queries of Appendix~\ref{app:queries} (each system: the median over three "
                 r"runs). Models: "
                 r"M1 Gemini~3.8 Flash, M2 Claude Haiku~5.5, both through OpenRouter. Cost is "
                 r"the tokens at the model's list price. Quality: accuracy (W1, W2, W16, W18), "
                 r"1 minus the relative error of the counts (W3), precision of the returned rows "
                 r"(W4, W7), mean of the genre accuracy and of the share of right years (W5), "
                 r"share of film pairs in the right order (W8), F1 (W9, W10, W11, W13, W22, W23; "
                 r"W12 on the end airports), share of right answers among the country and the "
                 r"three central members of each group (W21); W6, W19 and W20 are not scored "
                 r"(--), and W24 is scored in Section~\ref{sec:eval-graph}. A timeout shows the calls and cost up to the cap. "
                 r"Calls do not count requests that the model provider refused with HTTP 429 "
                 r"(rate limit) and that were sent again; \sys{}'s own count includes them. "
                 r"\colorbox{best}{\textbf{Bold on blue}}: best of the row as printed (calls and cost: "
                 r"the lowest cost; equal printed values are all marked), or every "
                 r"cell of \sys{} when no "
                 r"other system answers (it cannot express the query, was skipped, or reached "
                 r"the cap); \colorbox{nosupport}{\no} not "
                 r"expressible; \colorbox{failed}{\no} failed with a runtime error in every run "
                 r"or in most runs.}")
    lines.append(r"\label{tab:systems}")
    # 2026-11-15: with the rows of W22-W24 the table was 37pt taller than a page; slightly
    # tighter rows keep it on one.
    lines.append(r"\renewcommand{\arraystretch}{0.86}")
    lines.append(r"\resizebox{\textwidth}{!}{%")
    # No @{} at the ends: a shaded cell in the last column would reach past the rules.
    lines.append(r"\begin{tabular}{ll|" + "|".join(["rcr"] * len(SYSTEMS)) + "}")
    lines.append(r"\toprule")
    top, second = header([name for _, name in SYSTEMS])
    lines.append(" & & " + top + r" \\")
    lines.append(r"Query & Model & " + second + r" \\")
    FAILED.clear()
    for title, queries in ((r"Operators on rows (features 1--7)", ROW_QUERIES),
                           (r"Operators on the structure of the graph (features 8--13)",
                            GRAPH_QUERIES),
                           (r"Images as model input (feature 14)", IMAGE_QUERIES)):
        lines.append(r"\midrule")
        lines.append(rf"\multicolumn{{{2 + 3 * len(SYSTEMS)}}}{{c}}{{\textbf{{{title}}}}} \\")
        for q in queries:
            lines.append(r"\midrule")
            for i, (model, label) in enumerate(MODELS):
                cells, raw = row_cells(q, [(s, model) for s, _ in SYSTEMS], tento_best=False)
                lines.append(f"{qlabel(q) if i == 0 else ''} & {label} & " + " & ".join(cells)
                             + r" \\")
                summarize(f"{q} {model}", raw)
    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}}")
    lines.append(SYSTEMS_NOTE[:-len(r"\par}")] + failure_note() + r"\par}")
    lines.append(r"\end{table*}")
    with open(OUT, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT)
    sembench_table()
    sembench_bigquery_table()
    sembench_ecomm_table()
    ablation_table()


if __name__ == "__main__":
    sys.exit(main())
