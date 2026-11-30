#!/usr/bin/env python3
"""Runs the workload's queries on the baseline systems (docs/llm_paper_workload.md, section 3).

Each system runs only the queries it supports natively; the questions are worded as in the Tentō
queries (scripts/paper/workload.py). Model usage is counted by scripts/paper/usage_proxy.py, which
every system uses as its OpenAI-compatible endpoint, so that calls and tokens are counted the same
way for every system. One JSON file per run: <out>/<query>-<system>-<model>-run<k>.json.

Systems: lotus (pandas over the tables in data.duckdb), flock (FlockMTL in DuckDB), memgraph
(llm.complete in Cypher, Docker container tento-memgraph, data loaded with --load-memgraph).

Usage (run with the baselines' Python, ~/lbug_data/paper_eval/venv):
    OPENROUTER_API_KEY=... python scripts/paper/run_baselines.py --systems lotus flock memgraph \\
        --models g38 h55 --proxy http://127.0.0.1:18120 --out ~/lbug_data/paper_eval/baselines
"""
import argparse
import datetime
import json
import os
import re
import time
import urllib.request

DATA = os.path.expanduser("~/lbug_data/paper_eval/baselines/data.duckdb")
EXPORT = os.path.expanduser("~/lbug_data/paper_eval/export")
# The flights, for FlockMTL's recursive W12 and W13: a file of their own, since the main file was
# in use by running baselines when these queries were added (2026-11-13).
GRAPH_DATA = os.path.expanduser("~/lbug_data/paper_eval/baselines/graph.duckdb")

MODELS = {
    "g38": {"id": "google/gemini-3.8-flash", "key": "OPENROUTER_API_KEY", "parallel": 16},
    "h55": {"id": "anthropic/claude-haiku-5.5", "key": "OPENROUTER_API_KEY", "parallel": 16},
    "r_gemma": {"id": "gemma-4-31B-it", "key": "REALLMS_API_KEY", "parallel": 3},
    "r_gptoss": {"id": "gpt-oss-120b", "key": "REALLMS_API_KEY", "parallel": 3},
    "r_qwen": {"id": "qwen3.8-27b", "key": "REALLMS_API_KEY", "parallel": 3},
}

# The questions, as in the Tentō queries.
NEGATIVE = "Does the movie review express a negative opinion of the movie?"
GENRE = "What is the main genre (one word) of the movie with this plot?"
ATHLETE = "Does the post mention an athlete (a sports player)?"
SUMMARY = "These are reviews of one film. Summarize in one sentence what the critics think of it."
HOW_NEGATIVE = ("How negative is this movie review? Answer with an integer from 1 to 10, where 1 "
                "is the least and 10 is the most.")
LIKED = ("How much did the reviewer like the movie? Answer with an integer from 1 to 5, where 1 "
         "is the least and 5 is the most.")
IN_COUNTRY = "Is the airport with this IATA code located in this country?"
NEG_OF_MOVIE = "Does the movie review of this movie express a negative opinion of it?"
TWELVE = ['JFK', 'LHR', 'CDG', 'NRT', 'SYD', 'GRU', 'YYZ', 'FRA', 'MAD', 'DEL', 'JNB', 'MEX']
YESNO = " Answer with yes or no only."
# SemBench Movie (sembench_movie.py): SemBench's prompts and the two movies its queries name.
from sembench_movie import ANT_MAN as SB_ANT_MAN, OPPOSITE as SB_OPPOSITE  # noqa: E402
from sembench_movie import POSITIVE as SB_POSITIVE, REVIEW2 as SB_REVIEW2  # noqa: E402
from sembench_movie import RUBRIC as SB_RUBRIC, SAME as SB_SAME, TAKEN as SB_TAKEN  # noqa: E402
NUMBER_ONLY = " Answer with the number only."
# Images (W22, W23; SemBench's ecomm sample sf500, ~/lbug_data/ecomm_sf500/products.json with each
# product's image file; user, 2026-11-18: it replaces fashion500, our own sample of 497 products), with
# the questions of Tentō's W22 and W23.
# FASHION_PRODUCTS_TEST: a smaller products file for test runs of the code (2026-11-18).
FASHION_PRODUCTS = (os.environ.get("FASHION_PRODUCTS_TEST")
                    or os.path.expanduser("~/lbug_data/ecomm_sf500/products.json"))
FITS = "The image {} fits the description: {} {}"
SAME_OBJECT = ("Determine whether both images display objects of the same category (e.g., both are "
               "shoes, both are bags, etc.) and whether these objects share the same dominant "
               "surface color. Disregard any logos, text, or printed graphics on the objects. There "
               "might be other objects in the images. Only focus on the main object. Base your "
               "comparison solely on object type and overall surface color. {} {}")
SIMPLE_COLOURS = ["Black", "Blue", "Red", "White", "Orange", "Green"]
# For FlockMTL, whose prompts name the inputs instead of placeholders.
FASHION_SQL = f"read_json('{FASHION_PRODUCTS}')"
FITS_COL = "The image fits the description given by this title and this description."
SAME_OBJECT_COL = SAME_OBJECT.replace(" {} {}", "")

# SemBench E-Commerce (user, 2026-11-18: SemBench's sample sf500, the products of W22 and W23;
# Tentō, LOTUS and FlockMTL only, on Gemini). The questions are Tentō's (workload.SEMBENCH_ECOMM,
# SemBench's BigQuery prompts), taken from its queries so that every system gets the same words:
# LOTUS with its column placeholders in their place, FlockMTL with the inputs as named context
# columns and the question without them (as for SemBench Movie).
from workload import SEMBENCH_ECOMM  # noqa: E402
COLOURS4 = ["Black", "Blue", "Red", "White"]
APPAREL_OUT = ["Saree", "Apparel Set", "Loungewear and Nightwear"]
_TYPED = re.compile(r"\s*\{\w+ (?:BOOLEAN|STRING|INT64|DOUBLE)\}")


def ecomm_prompts(q):
    """The prompts of the llm() and llm_score() calls of Tentō's query q, in order."""
    return re.findall(r"llm(?:_score)?\('\{M\}', '([^']*)'", SEMBENCH_ECOMM[q]["query"][0])


def lotus_prompt(prompt, suffix):
    """A Tentō prompt for LOTUS: {{v.prop}} becomes {prop + suffix[v]} (Image.file is the column
    image), and the typed outputs are dropped."""
    def column(m):
        prop = "image" if m.group(2) == "file" else m.group(2)
        return "{" + prop + suffix[m.group(1)] + "}"
    return re.sub(r"\{\{(\w+)\.(\w+)(?:, IMAGE)?\}\}", column, _TYPED.sub("", prompt))


_INPUT_INTRO = re.compile(r"\s*(The description of the first product|The first product description "
                          r"is|The product has the following image|The description of the product "
                          r"is as follows).*$", re.S)


def flock_question(prompt):
    """A Tentō prompt for FlockMTL, whose inputs are context columns: without the inputs, the
    sentences that introduce them and the typed outputs, ending with a full stop."""
    text = re.sub(r"\{\{[^}]*\}\}", " ", _TYPED.sub("", prompt))
    text = _INPUT_INTRO.sub("", text)
    text = re.sub(r"The product description is as follows:\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(":").rstrip()
    return text if text.endswith((".", "?")) else text + "."
# The graph queries (W12, W13, W18), which only the graph databases run.
VANGOGH = ("Is the city served by the airport with IATA code {} in Europe, and does a museum or "
           "gallery in that city exhibit works by Vincent van Gogh?")
SERVES_NYC = "Does the airport with IATA code {} serve New York City?"
DOMESTIC = ("Is the flight from the airport with IATA code {} to the airport with IATA code {} a "
            "domestic flight within the United States, i.e. are both of its airports in the "
            "United States?")
# The same questions with the codes as context columns (FlockMTL passes data apart from the
# prompt, as for W10).
VANGOGH_COL = VANGOGH.replace("with IATA code {}", "with this IATA code")
SERVES_NYC_COL = SERVES_NYC.replace("with IATA code {}", "with this IATA code")
DOMESTIC_COL = DOMESTIC.replace("from the airport with IATA code {} to the airport with IATA "
                                "code {}", "from the first airport to the second airport (IATA "
                                "codes)")


def recursive_sql(nyc, vangogh, domestic):
    """W12 and W13 as recursive CTEs, for iPDB and FlockMTL (BigQuery's are in run_bigquery.py;
    user, 2026-11-13), given each system's semantic predicate on the flight f: nyc on f.src,
    vangogh on f.dst, domestic on both. A row of route is a route of one to three flights from an
    airport that serves New York City, each airport after the start passing vangogh; the path list
    keeps it acyclic, as Tentō's ACYCLIC. W13, like Tentō's, has no such condition.
    The recursive part names flight before the CTE: with the CTE first, iPDB's split of a semantic
    predicate over a join fails to bind (INTERNAL Error, inequal types; tested 2026-11-13)."""
    w12 = ("WITH RECURSIVE route(start, last, path, hops) AS ("
           f"SELECT f.src, f.dst, [f.src, f.dst], 1 FROM flight f WHERE {nyc} AND {vangogh} "
           "UNION ALL SELECT r.start, f.dst, list_append(r.path, f.dst), r.hops + 1 "
           "FROM flight f JOIN route r ON f.src = r.last "
           f"WHERE r.hops < 3 AND NOT list_contains(r.path, f.dst) AND {vangogh}) "
           "SELECT count(*) AS routes, count(DISTINCT last) AS end_airports, "
           "list(DISTINCT last) AS end_codes FROM route")
    w13 = ("WITH RECURSIVE reach(last, hops) AS ("
           f"SELECT f.dst, 1 FROM flight f WHERE f.src = 'HNL' AND {domestic} "
           "UNION ALL SELECT f.dst, r.hops + 1 FROM flight f JOIN reach r ON f.src = r.last "
           f"WHERE r.hops < 2 AND {domestic}) SELECT DISTINCT last AS code FROM reach")
    return {"W12": w12, "W13": w13}
COUNTRY_OF = "In which country is the airport with IATA code {}? Answer with the country name only."

SQL_SHYAMALAN = ("FROM person p JOIN worked_on w ON w.person_id = p.id JOIN movie m ON "
                 "m.id = w.movie_id JOIN review r ON r.movie_id = m.id WHERE "
                 "p.name = 'Shyamalan, M. Night' AND w.role = 'director'")
SQL_FOF_POSTS = (
    "FROM ldbc_person p JOIN (SELECT src AS a, dst AS b FROM ldbc_knows UNION ALL SELECT dst, src "
    "FROM ldbc_knows) k1 ON k1.a = p.id JOIN (SELECT src AS a, dst AS b FROM ldbc_knows UNION ALL "
    "SELECT dst, src FROM ldbc_knows) k2 ON k2.a = k1.b JOIN ldbc_person f ON f.id = k2.b JOIN "
    "ldbc_post po ON po.creator_id = f.id WHERE p.id = 35184372089981 AND f.id <> 35184372089981 "
    "AND po.content <> ''")


def parse_int(text, low, high):
    m = re.search(r"-?\d+", str(text or ""))
    return None if m is None else max(low, min(high, int(m.group())))


def is_yes(text):
    return str(text or "").strip().lower().startswith(("yes", "true"))


# --------------------------------------------------------------------------------------- LOTUS

def lotus_setup(model, proxy):
    import lotus
    from lotus.models import LM
    m = MODELS[model]
    lotus.settings.configure(lm=LM(model="openai/" + m["id"], api_base=proxy + "/v1",
                                   api_key=os.environ[m["key"]], temperature=0,
                                   max_batch_size=m["parallel"]))


def lotus_queries():
    import duckdb
    import pandas as pd  # noqa: F401 - used through DataFrames

    def df(sql):
        con = duckdb.connect(DATA, read_only=True)
        out = con.execute(sql).df()
        con.close()
        return out

    def w1():
        d = df(f"SELECT r.id, r.text {SQL_SHYAMALAN}").dropna(subset=["text"])
        out = d.sem_filter("{text}: " + NEGATIVE, return_all=True, suffix="negative")
        return out[["id", "negative"]].values.tolist()

    def w2():
        d = df("SELECT id, plot FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500")
        out = d.sem_map(GENRE + " Plot: {plot}", suffix="genre")
        return out[["id", "genre"]].values.tolist()

    def w3():
        d = df(f"SELECT m.title, r.text {SQL_SHYAMALAN}").dropna(subset=["text"])
        out = d.sem_filter("{text}: " + NEGATIVE)
        return out.groupby("title").size().reset_index().values.tolist()

    def w4():
        d = df(f"SELECT DISTINCT po.id, po.content {SQL_FOF_POSTS}")
        out = d.sem_filter("{content}: " + ATHLETE)
        return out.head(5)[["id"]].values.tolist()

    def w5():
        d = df("SELECT id, title, plot FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500")
        out = d.sem_extract(["title", "plot"], {"genre": "the main genre of the movie (one word)",
                                                "year": "the release year of the movie"})
        return out[["id", "genre", "year"]].values.tolist()

    def w6():
        d = df(f"SELECT m.title, r.text {SQL_SHYAMALAN}").dropna(subset=["text"])
        out = d.sem_agg(SUMMARY + " Reviews: {text}", group_by=["title"])
        return out.values.tolist()

    def w7():
        # The large query: every review is scored (LOTUS sends one request per row), then sorted.
        d = df("SELECT id, text FROM review WHERE text IS NOT NULL")
        out = d.sem_map(HOW_NEGATIVE + " Review: {text}", suffix="score")
        out["score"] = out["score"].map(lambda s: parse_int(s, 1, 10))
        return out.sort_values("score", ascending=False).head(5)[["id", "score"]].values.tolist()

    def w8():
        d = df(f"SELECT m.title, r.text {SQL_SHYAMALAN}").dropna(subset=["text"])
        out = d.sem_map(LIKED + " Review: {text}", suffix="score")
        out["score"] = out["score"].map(lambda s: parse_int(s, 1, 5))
        return out.groupby("title")["score"].mean().reset_index().values.tolist()

    def w10():
        a = df(f"SELECT code FROM airport WHERE code IN {tuple(TWELVE)}")
        c = df("SELECT name FROM country")
        out = a.sem_join(c, "The airport with IATA code {code:left} is located in the country "
                            "{name:right}")
        return out[["code", "name"]].values.tolist()

    def w11():
        d = df("SELECT r.id, r.text, m.title FROM review r JOIN movie m ON m.id = r.movie_id "
               "WHERE r.critic = 'James Berardinelli'").dropna(subset=["text"])
        out = d.sem_filter("The review {text} of the movie {title}: " + NEG_OF_MOVIE)
        return out[["id"]].values.tolist()

    # SemBench Movie on SemBench's Reviews table as it is (its 2,000 rows, duplicates included),
    # with SemBench's prompts; a LIMIT is applied after the semantic operator, as in SemBench's
    # own LOTUS runner.
    def sb(movie=None):
        d = pd.read_csv(os.path.join(EXPORT, "sb_reviews_table.csv"))
        return d if movie is None else d[d["id"] == movie]

    def positive(d, **kw):
        return d.sem_filter(SB_POSITIVE + "{reviewText}", **kw)

    def sm_pairs(instruction, limit=None):
        d = sb(SB_ANT_MAN)
        j = d.sem_join(d, instruction + "{reviewText:left}" + SB_REVIEW2 + "{reviewText:right}")
        j = j[j["reviewId:left"] != j["reviewId:right"]]
        if limit:
            j = j.head(limit)
        return j[["id:left", "reviewId:left", "reviewId:right"]].values.tolist()

    def sm_scores(d):
        out = d.sem_map(SB_RUBRIC + "{reviewText}" + NUMBER_ONLY, suffix="score")
        out["score"] = out["score"].map(lambda s: parse_int(s, 1, 5))
        return out

    def sm8():
        out = positive(sb(SB_TAKEN), return_all=True, suffix="positive")
        labels = out["positive"].map(lambda v: "POSITIVE" if v else "NEGATIVE")
        return labels.value_counts().reset_index().values.tolist()

    # Images (user, 2026-11-16: LOTUS W22 and W23 for Table 3), written as SemBench's own LOTUS
    # code for ecomm Q8 and Q9 (files/ecomm/queries/dialects/lotus/q8.py, q9.py), on sf500:
    # the image files as an ImageArray (LOTUS sends each as an image) and a sem_join, one request
    # per pair, with no index. W22: the 10 descriptions of 2,000 characters or more against the
    # 500 images (5,000 pairs). W23: the 28 products of the filter against themselves (784 pairs,
    # pairs of a product with itself removed afterwards, as in SemBench's q9.py).
    def fashion():
        return pd.DataFrame(json.load(open(FASHION_PRODUCTS)))

    def images(d):
        from lotus.dtype_extensions import ImageArray
        out = d[["id", "image"]].copy()
        out["image"] = ImageArray(out["image"])
        return out

    def w22():
        p = fashion()
        d = p[p["description"].str.len() >= 2000][["id", "title", "description"]]
        out = d.sem_join(images(p), FITS.format("{image}", "{title}", "{description}"))
        return out[["id:left", "id:right"]].values.tolist()

    def w23():
        p = fashion()
        p = p[p["base_colour"].isin(SIMPLE_COLOURS) & (p["colour1"] == "") & (p["colour2"] == "")
              & (p["price"] < 800)]
        i = images(p)
        out = i.sem_join(i, SAME_OBJECT.format("{image:left}", "{image:right}"))
        out = out[out["id:left"] != out["id:right"]]
        return out[["id:left", "id:right"]].values.tolist()

    # SemBench E-Commerce, written as SemBench's own LOTUS code (files/ecomm/queries/dialects/
    # lotus): sem_filter, sem_map, sem_extract (SE12), sem_join (one request per pair, no index:
    # SE8 and SE14 join every description with every image), sem_topk (SE14); SE10 and SE11 join
    # their filtered sides in SemBench's order. The questions are Tentō's (ecomm_prompts).
    from lotus.dtype_extensions import ImageArray

    def ec(image=False, where=None):
        d = fashion()
        if where is not None:
            d = d[where(d)].reset_index(drop=True)
        if image:
            d["image"] = ImageArray(d["image"])
        return d

    def ids(d, col="id"):
        return d[[col]].values.tolist()

    def labelled(d, prompt):
        out = d.sem_map(prompt, suffix="category")
        return out[["id", "category"]].values.tolist()

    apparel = lambda d: (d["master_category"] == "Apparel") & ~d["sub_category"].isin(APPAREL_OUT)  # noqa: E731
    P = {q: ecomm_prompts(q) for q in SEMBENCH_ECOMM}
    one = {v: "" for v in "pdi"}

    def se7():
        d = ec(where=lambda d: d["price"] <= 500)[["id", "title", "description"]]
        j = d.sem_join(d, lotus_prompt(P["SE7"][0], {"a": ":left", "b": ":right"}))
        return j[["id:left", "id:right"]].values.tolist()

    def se8():
        d = ec(where=lambda d: d["description"].str.len() >= 3000)[["id", "title", "description"]]
        j = d.sem_join(ec(True)[["id", "image"]], lotus_prompt(P["SE8"][0], one))
        return j[["id:left", "id:right"]].values.tolist()

    def se9():
        i = ec(True, lambda d: d["base_colour"].isin(SIMPLE_COLOURS) & (d["colour1"] == "")
               & (d["colour2"] == "") & (d["price"] < 800))[["id", "image"]]
        j = i.sem_join(i, lotus_prompt(P["SE9"][0], {"a": ":left", "b": ":right"}))
        j = j[j["id:left"] != j["id:right"]]
        return j[["id:left", "id:right"]].values.tolist()

    def se10():
        p = ec(True, lambda d: d["base_colour"].isin(COLOURS4) & (d["price"] <= 1000))
        q = P["SE10"]
        shoes = p.sem_filter(lotus_prompt(q[0], {"s": ""}))
        lower = p.sem_filter(lotus_prompt(q[1], {"l": ""}))
        upper = p.sem_filter(lotus_prompt(q[2], {"u": ""}))
        j = shoes.sem_join(lower, lotus_prompt(q[3], {"s": ":left", "l": ":right"}))
        j = j.rename(columns=lambda c: c.replace(":", "_"))
        j = j.sem_join(upper, lotus_prompt(q[4], {"l": "_right", "u": ""}))
        return j[["id_left", "id_right", "id"]].values.tolist()

    def se11():
        p, q = ec(True), P["SE11"]
        shoes = p.sem_filter(lotus_prompt(q[0], {"s": ""}))
        lower = p.sem_filter(lotus_prompt(q[1], {"l": ""}))
        upper = p.sem_filter(lotus_prompt(q[2], {"u": ""}))
        extra = ec(True, lambda d: d["price"] <= 500).sem_filter(lotus_prompt(q[3], {"x": ""}))
        j1 = shoes.sem_join(extra, lotus_prompt(q[4], {"s": ":left", "l": ":right"}))
        j1 = j1.rename(columns=lambda c: c.replace(":", "_"))
        j2 = lower.sem_join(upper, lotus_prompt(q[5], {"l": ":left", "u": ":right"}))
        j2 = j2.rename(columns=lambda c: c.replace(":", "_"))
        j = j1.sem_join(j2, lotus_prompt(q[6], {"u": "_right:left", "x": "_left:right"}))
        return j[["id_left:left", "id_left:right", "id_right:right", "id_right:left"]].values.tolist()

    def se12():
        d = ec(True, lambda d: d["master_category"].isin(["Accessories", "Apparel", "Footwear"]))
        d = d.sem_filter(lotus_prompt(P["SE12"][0], one))
        # Only the inputs: the products' own brand column would otherwise stand for the
        # extracted one (the output columns are named brand and category).
        d = d[["id", "title", "description", "image"]]
        out = d.sem_extract(
            input_cols=["title", "description", "image"],
            output_cols={"brand": "the brand name of the product, from the description and/or "
                                  "the image, in lower-case letters",
                         "category": "the category of the product: accessories, apparel or "
                                     "footwear"})
        return out[["id", "brand", "category"]].values.tolist()

    def se14():
        d = ec(where=lambda d: d["price"] < 130)[["id", "title", "description"]]
        i = ec(True)[["id", "image"]].sem_filter(lotus_prompt(P["SE14"][1], one))
        j = d.sem_join(i, lotus_prompt(P["SE14"][0], one))
        top = j.sem_topk(lotus_prompt(P["SE14"][2], one), K=1, group_by=["id:left"])
        return top[["id:right"]].values.tolist()

    se = {
        "SE1": lambda: ids(ec().sem_filter(lotus_prompt(P["SE1"][0], one))),
        "SE2": lambda: ids(ec(True).sem_filter(lotus_prompt(P["SE2"][0], one))),
        "SE3": lambda: labelled(ec(), lotus_prompt(P["SE3"][0], one)),
        "SE4": lambda: labelled(ec(True, lambda d: d["base_colour"].isin(SIMPLE_COLOURS)),
                                lotus_prompt(P["SE4"][0], one)),
        "SE5": lambda: labelled(ec(where=apparel), lotus_prompt(P["SE5"][0], one)),
        "SE6": lambda: labelled(ec(True, apparel), lotus_prompt(P["SE6"][0], one)),
        "SE7": se7, "SE8": se8, "SE9": se9, "SE10": se10, "SE11": se11, "SE12": se12,
        "SE13": lambda: ids(ec(True).sem_filter(lotus_prompt(P["SE13"][0], one))),
        "SE14": se14,
    }

    sm = {
        "SM1": lambda: positive(sb()).head(5)[["reviewId"]].values.tolist(),
        "SM2": lambda: positive(sb(SB_TAKEN)).head(5)[["reviewId"]].values.tolist(),
        "SM3": lambda: [[len(positive(sb(SB_TAKEN)))]],
        "SM4": lambda: [[len(positive(sb(SB_TAKEN))) / len(sb(SB_TAKEN))]],
        "SM5": lambda: sm_pairs(SB_SAME, 10),
        "SM6": lambda: sm_pairs(SB_OPPOSITE, 10),
        "SM7": lambda: sm_pairs(SB_OPPOSITE),
        "SM8": sm8,
        "SM9": lambda: sm_scores(sb(SB_ANT_MAN))[["reviewId", "score"]].values.tolist(),
        "SM10": lambda: sm_scores(sb()).groupby("id")["score"].mean().reset_index()
        .values.tolist(),
    }
    return {"W1": w1, "W2": w2, "W3": w3, "W4": w4, "W5": w5, "W6": w6, "W7": w7, "W8": w8,
            "W10": w10, "W11": w11, "W22": w22, "W23": w23, **sm, **se}


# ------------------------------------------------------------------------------------ FlockMTL

# FlockMTL's W7, W12 and W13 go straight to OpenRouter and are counted by FlockMTL's own
# statistics, flock_get_metrics() (user, 2026-11-14). FlockMTL puts 4 rows in a request
# (DEFAULT_MAX_BATCH_SIZE) and sends the requests of a DuckDB vector at once, so a vector of up to
# 2,048 rows becomes some 500 concurrent HTTP/1.1 connections to the proxy. On these queries
# about half of them were closed by FlockMTL's client without a request and the query failed
# ("Empty streaming response ... HTTP 0"), through every version of the proxy, while the same
# queries ran when FlockMTL talked to OpenRouter directly (HTTP/2, few connections) or to a
# local asyncio server. Without the proxy there is no retry of a failed or empty reply, and
# Gemini 3.8 Flash is kept under OpenRouter's limit by FlockMTL's own rate limiter (model
# argument rate_limit, requests a minute) at the proxy's rate.
# W22 and W23 (user, 2026-11-16): FlockMTL sends 4 pairs with 8 full-size images, 2.5-6.5 MB, in
# one request and starts some 50-100 at once; straight to OpenRouter like its other large queries.
# SemBench Movie (user, 2026-11-17): SM1 and SM10 (2,000 reviews) and SM5-SM7 (65,024 pairs) fill
# vectors of 2,048 rows like W7, so they go straight to OpenRouter too. Its other SemBench queries
# (9 to 45 requests at once) went through the proxy on 2026-11-17 and lost 30-70% of their
# requests the same way in 14 of 15 runs (the proxy logged none of them; the same proxy answered 30
# parallel curl requests to a local upstream without a loss), so all of SemBench goes straight.
# The losses were the proxy's (found 2026-11-20): the queue of 128 connections before 2026-11-14
# 22:59, then the acceptor process, whose connections in flight to the handlers macOS's collector
# of descriptors in UNIX sockets flushed when a DNS lookup ran (the local upstream needed none);
# usage_proxy.py now holds each one until the handler process has it.
FLOCK_DIRECT = {"W7", "W12", "W13", "W22", "W23", "SM1", "SM2", "SM3", "SM4", "SM5", "SM6", "SM7",
                "SM8", "SM9", "SM10"}
# SemBench E-Commerce (user, 2026-11-18): straight to OpenRouter like the rest of SemBench.
FLOCK_DIRECT |= {f"SE{i}" for i in range(1, 15)}
FLOCK_PAUSED = os.path.expanduser("~/lbug_data/paper_eval/flock_paused")
OPENROUTER = "https://openrouter.ai/api/v1"
FLOCK_RATE_LIMIT = {"g38": 280}


def flock_connect(model, proxy, direct=False):
    import duckdb
    m = MODELS[model]
    # The data is attached read-only to an in-memory database: FlockMTL keeps its models in the
    # database it runs in, which must be writable.
    con = duckdb.connect()
    con.execute("LOAD flock;")
    con.execute(f"ATTACH '{DATA}' AS d (READ_ONLY);")
    con.execute(f"ATTACH '{GRAPH_DATA}' AS g (READ_ONLY);")
    con.execute("SET search_path = 'd.main,g.main';")
    # SemBench's Reviews table, loaded into a table as SemBench's own FlockMTL setup does
    # (src/scenario/movie/setup/flockmtl.py): on read_csv in the query, DuckDB evaluated llm_filter
    # before the condition on the movie in SM2 and SM3 (500 calls for 120 reviews; 2026-11-17).
    con.execute("CREATE TABLE memory.main.sb_reviews AS SELECT * FROM "
                f"read_csv('{os.path.join(EXPORT, 'sb_reviews_table.csv')}');")
    base = OPENROUTER if direct else f"{proxy}/v1"
    con.execute(f"CREATE SECRET (TYPE OPENAI, API_KEY '{os.environ[m['key']]}', "
                f"BASE_URL '{base}');")
    model_args = ""
    if direct and model in FLOCK_RATE_LIMIT:
        model_args = ", " + json.dumps({"rate_limit": FLOCK_RATE_LIMIT[model]})
    con.execute(f"CREATE MODEL('m', '{m['id']}', 'openai'{model_args});")
    return con


def flock_usage(metrics):
    """The usage of a direct FlockMTL run from flock_get_metrics(): requests and tokens."""
    if isinstance(metrics, str):
        metrics = json.loads(metrics)

    def total(key):
        found = []

        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == key and isinstance(v, (int, float)):
                        found.append(v)
                    elif isinstance(v, (dict, list)):
                        walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(metrics.get("total", metrics) if isinstance(metrics, dict) else metrics)
        return int(sum(found))
    return {"calls": total("api_calls"), "prompt_tokens": total("input_tokens"),
            "completion_tokens": total("output_tokens"), "reasoning_tokens": None,
            "rate_limited_calls": 0, "source": "flock_get_metrics"}


def flock_queries():
    def f(prompt, cols):
        ctx = ", ".join("{'data': %s}" % c for c in cols)
        return f"{{'model_name': 'm'}}, {{'prompt': '{prompt}', 'context_columns': [{ctx}]}}"

    q = {
        "W1": f"SELECT r.id, llm_filter({f(NEGATIVE, ['r.text'])}) AS negative {SQL_SHYAMALAN} "
              "AND r.text IS NOT NULL",
        "W2": f"SELECT id, llm_complete({f(GENRE, ['plot'])}) AS genre FROM (SELECT * FROM movie "
              "WHERE plot IS NOT NULL ORDER BY id LIMIT 500)",
        "W3": f"SELECT m.title, count(*) {SQL_SHYAMALAN} AND r.text IS NOT NULL AND "
              f"llm_filter({f(NEGATIVE, ['r.text'])}) GROUP BY m.title ORDER BY m.title",
        "W4": f"SELECT DISTINCT po.id {SQL_FOF_POSTS} AND llm_filter({f(ATHLETE, ['po.content'])}) "
              "LIMIT 5",
        "W5": "SELECT id, llm_complete(" + f("Give the main genre (one word) and the release year "
              "of the movie as JSON with keys genre and year.", ["title", "plot"]) + ") AS info "
              "FROM (SELECT * FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500)",
        "W6": f"SELECT m.title, llm_reduce({f(SUMMARY, ['r.text'])}) AS summary {SQL_SHYAMALAN} "
              "AND r.text IS NOT NULL GROUP BY m.title",
        "W7": f"SELECT id, score FROM (SELECT id, llm_complete({f(HOW_NEGATIVE, ['text'])}) AS "
              "score FROM review WHERE text IS NOT NULL)",
        "W8": f"SELECT title, score FROM (SELECT m.title, llm_complete({f(LIKED, ['r.text'])}) AS "
              f"score {SQL_SHYAMALAN} AND r.text IS NOT NULL)",
        "W10": f"SELECT a.code, c.name FROM airport a JOIN country c ON "
               f"llm_filter({f(IN_COUNTRY, ['a.code', 'c.name'])}) WHERE a.code IN "
               f"{tuple(TWELVE)}",
        "W11": f"SELECT r.id FROM review r JOIN movie m ON m.id = r.movie_id WHERE r.critic = "
               f"'James Berardinelli' AND r.text IS NOT NULL AND "
               f"llm_filter({f(NEG_OF_MOVIE, ['r.text', 'm.title'])})",
        # Images (user, 2026-11-16): FlockMTL's image context columns ({'data': ..., 'type':
        # 'image'}; a local file is sent as base64), with the prompts of the other systems and the
        # data file LOTUS reads. A pair of a product with itself is ruled out in the join, as SQL
        # writes it. FlockMTL labels every local image image/png; the product images are JPEG,
        # and Anthropic's API refuses the request (HTTP 400, which FlockMTL reports as an empty
        # answer).
        "W22": f"SELECT d.id, i.id FROM (SELECT id, title, description FROM {FASHION_SQL} WHERE "
               f"length(description) >= 2000) AS d JOIN (SELECT id, image FROM {FASHION_SQL}) AS i "
               f"ON llm_filter({{'model_name': 'm'}}, {{'prompt': '{FITS_COL}', 'context_columns': "
               "[{'data': i.image, 'type': 'image'}, {'data': d.title, 'name': 'title'}, "
               "{'data': d.description, 'name': 'description'}]})",
        "W23": f"WITH p AS (SELECT id, image FROM {FASHION_SQL} WHERE base_colour IN "
               f"{tuple(SIMPLE_COLOURS)} AND colour1 = '' AND colour2 = '' AND price < 800) "
               "SELECT a.id, b.id FROM p AS a JOIN p AS b ON a.id <> b.id AND "
               f"llm_filter({{'model_name': 'm'}}, {{'prompt': '{SAME_OBJECT_COL}', "
               "'context_columns': [{'data': a.image, 'type': 'image'}, "
               "{'data': b.image, 'type': 'image'}]})",
        **recursive_sql(f"llm_filter({f(SERVES_NYC_COL, ['f.src'])})",
                        f"llm_filter({f(VANGOGH_COL, ['f.dst'])})",
                        f"llm_filter({f(DOMESTIC_COL, ['f.src', 'f.dst'])})"),
    }

    # SemBench Movie (user, 2026-11-17): the prompts of the other systems, with the review in a
    # named context column instead of after "review:" (as SemBench's own FlockMTL queries,
    # files/movie/query/flockmtl, pass it), on SemBench's Reviews table (flock_connect; the 2,000
    # rows, duplicates included). SM9 and SM10 ask for the score as text and parse it.
    def call(fn, prompt, cols):
        ctx = ", ".join("{'data': %s, 'name': '%s'}" % c for c in cols)
        return "%s({'model_name': 'm'}, {'prompt': '%s', 'context_columns': [%s]})" % (
            fn, prompt.replace("'", "''"), ctx)

    reviews = "memory.main.sb_reviews"
    pos = call("llm_filter", SB_POSITIVE.rstrip().removesuffix(", review:") + ".",
               [("r.reviewText", "review")])
    score = call("llm_complete", SB_RUBRIC.rstrip().removesuffix(" Review:") + NUMBER_ONLY,
                 [("r.reviewText", "review")])
    taken = f"FROM {reviews} AS r WHERE r.id = '{SB_TAKEN}'"

    def pairs(instruction):
        return (f"SELECT r1.id, r1.reviewId, r2.reviewId FROM {reviews} AS r1 JOIN {reviews} AS r2 "
                f"ON r1.id = r2.id AND r1.reviewId <> r2.reviewId WHERE r1.id = '{SB_ANT_MAN}' AND "
                + call("llm_filter", instruction.rstrip().removesuffix(" Review 1:"),
                       [("r1.reviewText", "review 1"), ("r2.reviewText", "review 2")]))
    q.update({
        "SM1": f"SELECT r.reviewId FROM {reviews} AS r WHERE {pos} LIMIT 5",
        "SM2": f"SELECT r.reviewId {taken} AND {pos} LIMIT 5",
        "SM3": f"SELECT count(*) AS positive_review_cnt {taken} AND {pos}",
        "SM4": f"SELECT avg(CASE WHEN {pos} THEN 1.0 ELSE 0.0 END) AS positivity_ratio {taken}",
        "SM5": pairs(SB_SAME) + " LIMIT 10",
        "SM6": pairs(SB_OPPOSITE) + " LIMIT 10",
        "SM7": pairs(SB_OPPOSITE),
        "SM8": "SELECT scoreSentiment, count(*) AS count FROM (SELECT CASE WHEN "
               f"{pos} THEN 'POSITIVE' ELSE 'NEGATIVE' END AS scoreSentiment {taken}) "
               "GROUP BY scoreSentiment",
        "SM9": f"SELECT r.reviewId, {score} AS reviewScore FROM {reviews} AS r "
               f"WHERE r.id = '{SB_ANT_MAN}'",
        "SM10": f"SELECT r.id, {score} AS score FROM {reviews} AS r",
    })

    # SemBench E-Commerce (user, 2026-11-18): Tentō's questions without their inputs
    # (flock_question), the inputs as named context columns (images of type image), on the
    # products LOTUS reads; pairs and outfits as joins whose condition is llm_filter. SE12 asks
    # for brand and category as JSON (parsed in post); SE14 scores each fitting image from 1 to
    # 10 and keeps the best one per product (post), as SemBench's AI.SCORE.
    def ctx(v, text=True, image=False, n=""):
        cols = []
        if text:
            cols += ["{'data': %s.title, 'name': 'title%s'}" % (v, n),
                     "{'data': %s.description, 'name': 'description%s'}" % (v, n)]
        if image:
            cols.append("{'data': %s.image, 'type': 'image'}" % v)
        return cols

    def fl(fn, question, cols):
        return "%s({'model_name': 'm'}, {'prompt': '%s', 'context_columns': [%s]})" % (
            fn, question.replace("'", "''"), ", ".join(cols))

    P = {q: [flock_question(x) for x in ecomm_prompts(q)] for q in SEMBENCH_ECOMM}
    prod = f"(SELECT * FROM {FASHION_SQL})"
    two_img = lambda a, b: ctx(a, image=True, n=" 1") + ctx(b, image=True, n=" 2")  # noqa: E731
    simple = "base_colour IN " + str(tuple(SIMPLE_COLOURS))
    apparel = ("master_category = 'Apparel' AND sub_category NOT IN "
               + str(tuple(APPAREL_OUT)))
    q.update({
        "SE1": f"SELECT p.id FROM {prod} AS p WHERE " + fl("llm_filter", P["SE1"][0], ctx("p")),
        "SE2": f"SELECT p.id FROM {prod} AS p WHERE "
               + fl("llm_filter", P["SE2"][0], ctx("p", False, True)),
        "SE3": f"SELECT p.id, " + fl("llm_complete", P["SE3"][0], ctx("p")) + f" FROM {prod} AS p",
        "SE4": f"SELECT p.id, " + fl("llm_complete", P["SE4"][0], ctx("p", False, True))
               + f" FROM {prod} AS p WHERE p.{simple}",
        "SE5": f"SELECT p.id, " + fl("llm_complete", P["SE5"][0], ctx("p"))
               + f" FROM {prod} AS p WHERE p.{apparel}",
        "SE6": f"SELECT p.id, " + fl("llm_complete", P["SE6"][0], ctx("p", False, True))
               + f" FROM {prod} AS p WHERE p.{apparel}",
        "SE7": f"WITH p AS (SELECT * FROM {prod} WHERE price <= 500) SELECT a.id, b.id FROM p AS a "
               "JOIN p AS b ON " + fl("llm_filter", P["SE7"][0], ctx("a", n=" 1") + ctx("b", n=" 2")),
        "SE8": f"SELECT d.id, i.id FROM (SELECT * FROM {prod} WHERE length(description) >= 3000) "
               f"AS d JOIN {prod} AS i ON " + fl("llm_filter", FITS_COL, ctx("i", False, True)
                                                + ctx("d")),
        "SE9": f"WITH p AS (SELECT * FROM {prod} WHERE {simple} AND colour1 = '' AND colour2 = '' "
               "AND price < 800) SELECT a.id, b.id FROM p AS a JOIN p AS b ON a.id <> b.id AND "
               + fl("llm_filter", SAME_OBJECT_COL, ctx("a", False, True) + ctx("b", False, True)),
        "SE10": f"WITH p AS (SELECT * FROM {prod} WHERE base_colour IN {tuple(COLOURS4)} AND "
                "price <= 1000), "
                + ", ".join(f"{v} AS (SELECT * FROM p WHERE "
                            + fl("llm_filter", P["SE10"][k], ctx("p", False, True)) + ")"
                            for k, v in enumerate("slu"))
                + " SELECT s.id, l.id, u.id FROM s JOIN l ON "
                + fl("llm_filter", P["SE10"][3], two_img("s", "l")) + " JOIN u ON "
                + fl("llm_filter", P["SE10"][4], two_img("l", "u")),
        "SE11": "WITH " + ", ".join(
                    f"{v} AS (SELECT * FROM {prod} AS p WHERE {where}"
                    + fl("llm_filter", P["SE11"][k], ctx("p", True, True)) + ")"
                    for k, (v, where) in enumerate([("s", ""), ("l", ""), ("u", ""),
                                                    ("x", "price <= 500 AND ")]))
                + " SELECT s.id, l.id, u.id, x.id FROM s JOIN l ON "
                + fl("llm_filter", P["SE11"][4], two_img("s", "l")) + " JOIN u ON "
                + fl("llm_filter", P["SE11"][5], two_img("l", "u")) + " JOIN x ON "
                + fl("llm_filter", P["SE11"][6], two_img("u", "x")),
        "SE12": f"SELECT p.id, " + fl(
                    "llm_complete", "You are given a product description and an image of the "
                    "product. The product contains a fashion item (clothing, shoes, accessories, "
                    "etc). There might be multiple fashion items in the image, especially when a "
                    "model is presenting them. If this is the case, focus only on the primary "
                    "fashion item and use the description to determine which item in the image is "
                    "of interest. Extract the brand name from the description and/or image, in "
                    "lower-case letters, and classify the product into a category: accessories, "
                    "apparel or footwear. Answer with a JSON object with the keys brand and "
                    "category.", ctx("p", True, True))
                + f" FROM {prod} AS p WHERE p.master_category IN ('Accessories', 'Apparel', "
                "'Footwear') AND " + fl("llm_filter", P["SE12"][0], ctx("p")),
        "SE13": f"SELECT p.id FROM {prod} AS p WHERE "
                + fl("llm_filter", P["SE13"][0], ctx("p", False, True) + ctx("p")),
        "SE14": f"WITH d AS (SELECT * FROM {prod} WHERE price < 130), i AS (SELECT * FROM {prod} "
                "AS p WHERE " + fl("llm_filter", P["SE14"][1], ctx("p", False, True)) + ") "
                "SELECT d.id, i.id, " + fl("llm_complete", FITS_COL + " Score from 1 to 10 how "
                                         "well it fits." + NUMBER_ONLY,
                                         ctx("i", False, True) + ctx("d"))
                + " FROM d JOIN i ON " + fl("llm_filter", FITS_COL, ctx("i", False, True) + ctx("d")),
    })

    def post(name, rows):
        if name == "W7":  # the top 5 of the parsed scores
            scored = [[i, parse_int(v, 1, 10)] for i, v in rows]
            return sorted([r for r in scored if r[1] is not None], key=lambda r: -r[1])[:5]
        if name == "SM9":
            return [[i, parse_int(v, 1, 5)] for i, v in rows]
        if name in ("W8", "SM10"):  # the average is taken over the parsed scores
            scores = {}
            for title, s in rows:
                v = parse_int(s, 1, 5)
                if v is not None:
                    scores.setdefault(title, []).append(v)
            return [[t, sum(v) / len(v)] for t, v in scores.items()]
        if name == "SE12":  # the JSON answer, as [id, brand, category]
            out = []
            for i, v in rows:
                m = re.search(r"\{.*\}", str(v), re.S)
                try:
                    d = json.loads(m.group(0)) if m else {}
                except ValueError:
                    d = {}
                out.append([i, d.get("brand"), d.get("category")])
            return out
        if name == "SE14":  # per product, the fitting image with the highest score
            best = {}
            for did, iid, v in rows:
                score = parse_int(v, 1, 10) or 0
                if did not in best or score > best[did][1]:
                    best[did] = (iid, score)
            return [[iid] for iid, _ in best.values()]
        return rows

    return q, post


# ------------------------------------------------------------------------------------ Memgraph

def memgraph_session():
    from neo4j import GraphDatabase
    return GraphDatabase.driver("bolt://localhost:7688", auth=("", "")).session()


MEMGRAPH_LOAD = [
    "STORAGE MODE IN_MEMORY_ANALYTICAL",
    "MATCH (n) DETACH DELETE n",
    "CREATE INDEX ON :Movie(id)", "CREATE INDEX ON :Person(id)", "CREATE INDEX ON :Person(name)",
    "CREATE INDEX ON :Review(critic)", "CREATE INDEX ON :Airport(code)",
    "CREATE INDEX ON :LPerson(id)",
    "LOAD CSV FROM '/data/export/movie.csv' WITH HEADER AS row CREATE (:Movie {id: "
    "toInteger(row.id), title: row.title, plot: CASE row.plot WHEN '' THEN null ELSE row.plot "
    "END})",
    "LOAD CSV FROM '/data/export/person.csv' WITH HEADER AS row CREATE (:Person {id: "
    "toInteger(row.id), name: row.name})",
    "LOAD CSV FROM '/data/export/review.csv' WITH HEADER AS row MATCH (m:Movie {id: "
    "toInteger(row.movie_id)}) CREATE (r:Review {id: toInteger(row.id), text: CASE row.text WHEN "
    "'' THEN null ELSE row.text END, critic: row.critic})-[:REVIEWS]->(m)",
    "LOAD CSV FROM '/data/export/worked_on.csv' WITH HEADER AS row MATCH (p:Person {id: "
    "toInteger(row.person_id)}), (m:Movie {id: toInteger(row.movie_id)}) CREATE "
    "(p)-[:WORKED_ON {role: row.role}]->(m)",
    "LOAD CSV FROM '/data/export/airport.csv' WITH HEADER AS row CREATE (:Airport {code: "
    "row.code})",
    "LOAD CSV FROM '/data/export/country.csv' WITH HEADER AS row CREATE (:Country {name: "
    "row.name})",
    "LOAD CSV FROM '/data/export/flight.csv' WITH HEADER AS row MATCH (a:Airport {code: "
    "row.src}), (b:Airport {code: row.dst}) CREATE (a)-[:FLIGHT]->(b)",
    "LOAD CSV FROM '/data/export/ldbc_person.csv' WITH HEADER AS row CREATE (:LPerson {id: "
    "toInteger(row.id), firstName: row.firstName, lastName: row.lastName})",
    "LOAD CSV FROM '/data/export/ldbc_knows.csv' WITH HEADER AS row MATCH (a:LPerson {id: "
    "toInteger(row.src)}), (b:LPerson {id: toInteger(row.dst)}) CREATE (a)-[:knows]->(b)",
    "LOAD CSV FROM '/data/export/ldbc_post.csv' WITH HEADER AS row MATCH (c:LPerson {id: "
    "toInteger(row.creator_id)}) CREATE (:Post {id: toInteger(row.id), content: "
    "row.content})-[:Post_hasCreator]->(c)",
]


# SemBench Movie as a graph, under labels of its own: one SBReview per review row (SemBench keeps
# duplicate rows) linked to its SBMovie (sembench_movie.py writes the two files).
MEMGRAPH_SB_LOAD = [
    "CREATE INDEX ON :SBMovie(id)",
    "LOAD CSV FROM '/data/export/sb_movie.csv' WITH HEADER AS row CREATE (:SBMovie {id: row.id, "
    "title: row.title})",
    "LOAD CSV FROM '/data/export/sb_review.csv' WITH HEADER AS row MATCH (m:SBMovie {id: "
    "row.movieId}) CREATE (:SBReview {rid: toInteger(row.rid), reviewId: toInteger(row.reviewId), "
    "reviewText: row.reviewText})-[:SB_REVIEWS]->(m)",
]


# Every run of every system, model and query is limited to two hours (decided 2026-11-12); a run
# that takes longer is stopped and recorded as a timeout. Memgraph, which calls the model once per
# row, one row after another, also aborts a query itself after 600 s by default, so its own limit
# is set to the same two hours.
TIMEOUT_MIN = 120
MEMGRAPH_TIMEOUT = TIMEOUT_MIN * 60


def memgraph_start(key_env):
    """(Re)creates the Memgraph container with the model API key in its environment (its llm
    module reads OPENAI_API_KEY; the key only reaches the proxy, which forwards it) and loads the
    exported tables (~/lbug_data/paper_eval/export) as a graph."""
    import subprocess
    # Keep a running container that already has this key and the data (another runner may be
    # using it).
    inspect = subprocess.run(["docker", "inspect", "-f",
                              "{{range .Config.Env}}{{println .}}{{end}}", "tento-memgraph"],
                             capture_output=True, text=True)
    if f"OPENAI_API_KEY={os.environ[key_env]}" in inspect.stdout.splitlines():
        try:
            with memgraph_session() as s:
                if s.run("MATCH (n:Review) RETURN count(n) AS c").single()["c"] > 0:
                    if s.run("MATCH (n:SBReview) RETURN count(n) AS c").single()["c"] == 0:
                        memgraph_copy_export()
                        for q in MEMGRAPH_SB_LOAD:
                            s.run(q).consume()
                    s.run(f"SET DATABASE SETTING 'query.timeout' TO "
                          f"'{MEMGRAPH_TIMEOUT}'").consume()
                    return
        except Exception:  # noqa: BLE001 - not reachable: recreate it
            pass
    subprocess.run(["docker", "rm", "-f", "tento-memgraph"], capture_output=True)
    env = dict(os.environ, OPENAI_API_KEY=os.environ[key_env])
    subprocess.run(["docker", "run", "-d", "--name", "tento-memgraph", "-p", "7688:7687", "-e",
                    "OPENAI_API_KEY", "tento/memgraph-mage-litellm:latest",
                    "--log-level=WARNING", f"--query-execution-timeout-sec={MEMGRAPH_TIMEOUT}"],
                   check=True, capture_output=True, env=env)
    time.sleep(8)
    memgraph_copy_export()
    with memgraph_session() as s:
        for q in MEMGRAPH_LOAD + MEMGRAPH_SB_LOAD:
            s.run(q).consume()


def memgraph_copy_export():
    import subprocess
    subprocess.run(["docker", "exec", "-u", "root", "tento-memgraph", "sh", "-c",
                    "mkdir -p /data/export && chmod 777 /data/export"], check=True)
    for name in os.listdir(EXPORT):
        if name.endswith(".csv"):
            subprocess.run(["docker", "cp", os.path.join(EXPORT, name),
                            f"tento-memgraph:/data/export/{name}"], check=True,
                           capture_output=True)
    subprocess.run(["docker", "exec", "-u", "root", "tento-memgraph", "sh", "-c",
                    "chmod 644 /data/export/*.csv"], check=True)


def memgraph_queries(model, proxy_in_docker):
    m = MODELS[model]
    cfg = "{model: 'openai/%s', api_base: '%s/v1'}" % (m["id"], proxy_in_docker)

    def llm(text_expr):
        return f"llm.complete({text_expr}, {cfg})"

    return {
        **graph_queries(llm, "memgraph"),
        **sembench_graph_queries(llm),
        "W1": f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE "
              f"p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL "
              f"RETURN r.id, {llm(repr(NEGATIVE + YESNO + ' Review: ') + ' + r.text')} AS a",
        "W2": f"MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 "
              f"RETURN m.id, {llm(repr(GENRE + ' Answer with the genre only. Plot: ') + ' + m.plot')} AS a",
        "W3": f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE "
              f"p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL "
              f"WITH m, r WHERE "
              f"toLower({llm(repr(NEGATIVE + YESNO + ' Review: ') + ' + r.text')}) STARTS WITH 'yes' "
              f"RETURN m.title, count(*) ORDER BY m.title",
        "W4": f"MATCH (p:LPerson)-[:knows]-(:LPerson)-[:knows]-(f:LPerson)<-[:Post_hasCreator]-(post:Post) "
              f"WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' "
              f"WITH DISTINCT post WHERE toLower({llm(repr(ATHLETE + YESNO + ' Post: ') + ' + post.content')}) "
              f"STARTS WITH 'yes' RETURN post.id LIMIT 5",
        "W5": f"MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 RETURN m.id, "
              f"{llm(repr('Give the main genre (one word) and the release year of the movie as JSON with keys genre and year. Title: ') + ' + m.title + ' + repr(' Plot: ') + ' + m.plot')} AS a",
        "W6": f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE "
              f"p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL "
              f"WITH m, collect(r.text) AS texts RETURN m.title, "
              f"{llm(repr(SUMMARY + ' Reviews: ') + ' + reduce(acc = \"\", t IN texts | acc + t + \"\\n\")')} AS a",
        "W7": f"MATCH (r:Review) WHERE r.text IS NOT NULL WITH r RETURN r.id, "
              f"{llm(repr(HOW_NEGATIVE + ' Answer with the number only. Review: ') + ' + r.text')} AS a",
        "W8": f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE "
              f"p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL "
              f"RETURN m.title, {llm(repr(LIKED + ' Answer with the number only. Review: ') + ' + r.text')} AS a",
        "W10": f"MATCH (a:Airport), (c:Country) WHERE a.code IN {TWELVE} AND toLower("
               f"{llm(repr(IN_COUNTRY + YESNO + ' IATA code: ') + ' + a.code + ' + repr(' Country: ') + ' + c.name')}"
               f") STARTS WITH 'yes' RETURN a.code, c.name",
        "W11": f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'James Berardinelli' AND "
               f"r.text IS NOT NULL WITH r, m WHERE toLower({llm(repr(NEG_OF_MOVIE + YESNO + ' Movie: ') + ' + m.title + ' + repr(' Review: ') + ' + r.text')}) "
               f"STARTS WITH 'yes' RETURN r.id",
    }


def cypher_text(template, *exprs):
    """A Cypher string expression for a question with the given Cypher expressions filled in."""
    parts = template.split("{}")
    out = repr(parts[0])
    for expr, part in zip(exprs, parts[1:]):
        out += f" + {expr} + {repr(part)}"
    return out


def yes(call):
    return f"toLower({call}) STARTS WITH 'yes'"


# Acyclic, as in Tentō's W12: no airport twice on a route.
ACYCLIC = "all(i IN range(0, size(nodes(p)) - 2) WHERE NOT nodes(p)[i] IN nodes(p)[i + 1..])"


def graph_queries(llm, system):
    """W12, W13 and W18 for Neo4j (a semantic predicate in each hop of a quantified path pattern)
    and Memgraph (a semantic predicate in the filter lambda of a variable-length expansion)."""
    def ask(template, *exprs):
        return llm(cypher_text(template + YESNO, *exprs))

    nyc = yes(ask(SERVES_NYC, "s.code"))
    country = llm(cypher_text(COUNTRY_OF, "a.code"))
    if system == "neo4j":
        w12 = (f"MATCH p = (s:Airport) ((x:Airport)-[:FLIGHT]->(y:Airport) WHERE "
               f"{yes(ask(VANGOGH, 'y.code'))}){{1,3}} (t:Airport) WHERE {nyc} AND {ACYCLIC} ")
        w13 = (f"MATCH (s:Airport {{code: 'HNL'}}) ((x:Airport)-[:FLIGHT]->(y:Airport) WHERE "
               f"{yes(ask(DOMESTIC, 'x.code', 'y.code'))}){{1,2}} (t:Airport) ")
    else:
        w12 = (f"MATCH p = (s:Airport)-[:FLIGHT *1..3 (e, n | {yes(ask(VANGOGH, 'n.code'))})]->"
               f"(t:Airport) WHERE {nyc} AND {ACYCLIC} ")
        w13 = (f"MATCH (s:Airport {{code: 'HNL'}})-[:FLIGHT *1..2 (e, n | "
               f"{yes(ask(DOMESTIC, 'startNode(e).code', 'endNode(e).code'))})]->(t:Airport) ")
    return {
        "W12": w12 + "RETURN count(*) AS routes, count(DISTINCT t) AS end_airports, "
                     "collect(DISTINCT t.code) AS end_codes",
        "W13": w13 + "RETURN DISTINCT t.code",
        "W18": f"MATCH (a:Airport) WHERE a.code < 'ATZ' SET a.country = {country} "
               "RETURN a.code, a.country",
    }


def sembench_graph_queries(llm):
    """SemBench Movie for Neo4j and Memgraph: a text completion per row whose answer the query
    reads (yes or no; a number for SM9 and SM10, parsed and averaged in memgraph_post)."""
    def ask(template, *exprs):
        return llm(cypher_text(template, *exprs))

    pos = yes(ask(SB_POSITIVE + "{}" + YESNO, "r.reviewText"))
    taken = f"MATCH (r:SBReview)-[:SB_REVIEWS]->(m:SBMovie {{id: '{SB_TAKEN}'}}) "
    ant_man = f"MATCH (r:SBReview)-[:SB_REVIEWS]->(m:SBMovie {{id: '{SB_ANT_MAN}'}}) "

    def pairs(instruction):
        cond = yes(ask(instruction + "{}" + SB_REVIEW2 + "{}" + YESNO, "r1.reviewText",
                       "r2.reviewText"))
        return (f"MATCH (r1:SBReview)-[:SB_REVIEWS]->(m:SBMovie {{id: '{SB_ANT_MAN}'}})"
                f"<-[:SB_REVIEWS]-(r2:SBReview) WHERE r1.reviewId <> r2.reviewId AND {cond} "
                "RETURN m.id, r1.reviewId, r2.reviewId")
    score = ask(SB_RUBRIC + "{}" + NUMBER_ONLY, "r.reviewText")
    return {
        "SM1": f"MATCH (r:SBReview) WHERE {pos} RETURN r.reviewId LIMIT 5",
        "SM2": f"{taken}WHERE {pos} RETURN r.reviewId LIMIT 5",
        "SM3": f"{taken}WHERE {pos} RETURN count(*) AS positive_review_cnt",
        "SM4": f"{taken}RETURN toFloat(sum(CASE WHEN {pos} THEN 1 ELSE 0 END)) / count(*) "
               "AS positivity_ratio",
        "SM5": pairs(SB_SAME) + " LIMIT 10",
        "SM6": pairs(SB_OPPOSITE) + " LIMIT 10",
        "SM7": pairs(SB_OPPOSITE),
        "SM8": f"{taken}WITH CASE WHEN {pos} THEN 'POSITIVE' ELSE 'NEGATIVE' END AS s "
               "RETURN s AS scoreSentiment, count(*) AS count",
        "SM9": f"{ant_man}RETURN r.reviewId, {score} AS a",
        "SM10": f"MATCH (r:SBReview)-[:SB_REVIEWS]->(m:SBMovie) RETURN m.id, {score} AS a",
    }


# W18 writes into the graph: the answers of an earlier run are removed first.
GRAPH_RESET = {"W18": "MATCH (a:Airport) WHERE a.country IS NOT NULL REMOVE a.country"}


def memgraph_post(name, rows):
    if name == "SM9":
        return [[i, parse_int(a, 1, 5)] for i, a in rows]
    if name == "SM10":
        scores = {}
        for movie, a in rows:
            v = parse_int(a, 1, 5)
            if v is not None:
                scores.setdefault(movie, []).append(v)
        return [[m, sum(v) / len(v)] for m, v in scores.items()]
    if name == "W7":
        scored = [[i, parse_int(a, 1, 10)] for i, a in rows]
        return sorted([r for r in scored if r[1] is not None], key=lambda r: -r[1])[:5]
    if name == "W1":
        return [[i, is_yes(a)] for i, a in rows]
    if name == "W8":
        scores = {}
        for title, a in rows:
            v = parse_int(a, 1, 5)
            if v is not None:
                scores.setdefault(title, []).append(v)
        return [[t, sum(v) / len(v)] for t, v in scores.items()]
    return rows


# --------------------------------------------------------------------------------------- Neo4j
#
# Neo4j (community, with its GenAI plugin; Docker container tento-neo4j) reaches the models through
# the plugin's OpenAI provider, whose address is a server setting: genai.openai.baseurl in
# conf/genai.conf, read at startup; the provider posts to <baseurl>/responses (the OpenAI
# Responses API, which OpenRouter and REALLMS serve). It is pointed at the usage proxy. The model
# and the key are passed as the query parameter $cfg, so the key is in no query text or record.

NEO4J_LOAD = [
    "CREATE INDEX movie_id IF NOT EXISTS FOR (n:Movie) ON (n.id)",
    "CREATE INDEX person_id IF NOT EXISTS FOR (n:Person) ON (n.id)",
    "CREATE INDEX person_name IF NOT EXISTS FOR (n:Person) ON (n.name)",
    "CREATE INDEX review_critic IF NOT EXISTS FOR (n:Review) ON (n.critic)",
    "CREATE INDEX airport_code IF NOT EXISTS FOR (n:Airport) ON (n.code)",
    "CREATE INDEX lperson_id IF NOT EXISTS FOR (n:LPerson) ON (n.id)",
    "CALL db.awaitIndexes(600)",
    "LOAD CSV WITH HEADERS FROM 'file:///movie.csv' AS row CALL (row) { CREATE (:Movie {id: "
    "toInteger(row.id), title: row.title, plot: CASE row.plot WHEN '' THEN null ELSE row.plot "
    "END}) } IN TRANSACTIONS OF 10000 ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///person.csv' AS row CALL (row) { CREATE (:Person {id: "
    "toInteger(row.id), name: row.name}) } IN TRANSACTIONS OF 10000 ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///review.csv' AS row CALL (row) { MATCH (m:Movie {id: "
    "toInteger(row.movie_id)}) CREATE (r:Review {id: toInteger(row.id), text: CASE row.text WHEN "
    "'' THEN null ELSE row.text END, critic: row.critic})-[:REVIEWS]->(m) } IN TRANSACTIONS OF "
    "10000 ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///worked_on.csv' AS row CALL (row) { MATCH (p:Person {id: "
    "toInteger(row.person_id)}), (m:Movie {id: toInteger(row.movie_id)}) CREATE "
    "(p)-[:WORKED_ON {role: row.role}]->(m) } IN TRANSACTIONS OF 10000 ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///airport.csv' AS row CREATE (:Airport {code: row.code})",
    "LOAD CSV WITH HEADERS FROM 'file:///country.csv' AS row CREATE (:Country {name: row.name})",
    "LOAD CSV WITH HEADERS FROM 'file:///flight.csv' AS row CALL (row) { MATCH (a:Airport {code: "
    "row.src}), (b:Airport {code: row.dst}) CREATE (a)-[:FLIGHT]->(b) } IN TRANSACTIONS OF 10000 "
    "ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///ldbc_person.csv' AS row CREATE (:LPerson {id: "
    "toInteger(row.id), firstName: row.firstName, lastName: row.lastName})",
    "LOAD CSV WITH HEADERS FROM 'file:///ldbc_knows.csv' AS row CALL (row) { MATCH (a:LPerson {id: "
    "toInteger(row.src)}), (b:LPerson {id: toInteger(row.dst)}) CREATE (a)-[:knows]->(b) } IN "
    "TRANSACTIONS OF 10000 ROWS",
    "LOAD CSV WITH HEADERS FROM 'file:///ldbc_post.csv' AS row CALL (row) { MATCH (c:LPerson {id: "
    "toInteger(row.creator_id)}) CREATE (:Post {id: toInteger(row.id), content: "
    "row.content})-[:Post_hasCreator]->(c) } IN TRANSACTIONS OF 10000 ROWS",
]


NEO4J_SB_LOAD = [
    "CREATE INDEX sbmovie_id IF NOT EXISTS FOR (n:SBMovie) ON (n.id)",
    "CALL db.awaitIndexes(600)",
    "LOAD CSV WITH HEADERS FROM 'file:///sb_movie.csv' AS row CREATE (:SBMovie {id: row.id, "
    "title: row.title})",
    "LOAD CSV WITH HEADERS FROM 'file:///sb_review.csv' AS row CALL (row) { MATCH (m:SBMovie {id: "
    "row.movieId}) CREATE (:SBReview {rid: toInteger(row.rid), reviewId: toInteger(row.reviewId), "
    "reviewText: row.reviewText})-[:SB_REVIEWS]->(m) } IN TRANSACTIONS OF 10000 ROWS",
]


def neo4j_session():
    from neo4j import GraphDatabase
    return GraphDatabase.driver("bolt://localhost:7687").session()


def neo4j_start(proxy_in_docker):
    """Points the container's GenAI plugin at the proxy (restarting Neo4j if the address
    changes) and loads the exported tables as a graph if they are not loaded yet."""
    import subprocess
    conf = f"genai.openai.baseurl={proxy_in_docker}/v1\n"
    subprocess.run(["docker", "start", "tento-neo4j"], check=True, capture_output=True)
    current = subprocess.run(["docker", "exec", "tento-neo4j", "cat",
                              "/var/lib/neo4j/conf/genai.conf"], capture_output=True, text=True)
    if current.stdout != conf:
        subprocess.run(["docker", "exec", "tento-neo4j", "sh", "-c",
                        f"printf '%s' '{conf}' > /var/lib/neo4j/conf/genai.conf"], check=True)
        subprocess.run(["docker", "restart", "tento-neo4j"], check=True, capture_output=True)
    for _ in range(60):
        try:
            with neo4j_session() as s:
                s.run("RETURN 1").consume()
            break
        except Exception:  # noqa: BLE001 - still starting
            time.sleep(3)
    with neo4j_session() as s:
        loaded = s.run("MATCH (n:Review) RETURN count(n) AS c").single()["c"] > 0
        sb_loaded = s.run("MATCH (n:SBReview) RETURN count(n) AS c").single()["c"] > 0
    if loaded and sb_loaded:
        return
    for name in os.listdir(EXPORT):
        if name.endswith(".csv"):
            subprocess.run(["docker", "cp", os.path.join(EXPORT, name),
                            f"tento-neo4j:/var/lib/neo4j/import/{name}"], check=True,
                           capture_output=True)
    with neo4j_session() as s:
        for q in ([] if loaded else NEO4J_LOAD) + ([] if sb_loaded else NEO4J_SB_LOAD):
            s.run(q).consume()


def neo4j_queries():
    def llm(text_expr):
        return f"ai.text.completion({text_expr}, 'OpenAI', $cfg)"

    shyamalan = ("MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE "
                 "p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL ")
    schema = ("{type: 'object', properties: {genre: {type: 'string'}, year: {type: 'integer'}}, "
              "required: ['genre', 'year'], additionalProperties: false}")
    q = {
        **graph_queries(llm, "neo4j"),
        **sembench_graph_queries(llm),
        "W1": f"{shyamalan}RETURN r.id, {llm(repr(NEGATIVE + YESNO + ' Review: ') + ' + r.text')} AS a",
        "W2": f"MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 "
              f"RETURN m.id, {llm(repr(GENRE + ' Answer with the genre only. Plot: ') + ' + m.plot')} AS a",
        "W3": f"{shyamalan}WITH m, r WHERE "
              f"toLower({llm(repr(NEGATIVE + YESNO + ' Review: ') + ' + r.text')}) STARTS WITH 'yes' "
              f"RETURN m.title, count(*) ORDER BY m.title",
        "W4": f"MATCH (p:LPerson)-[:knows]-(:LPerson)-[:knows]-(f:LPerson)<-[:Post_hasCreator]-(post:Post) "
              f"WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' "
              f"WITH DISTINCT post WHERE toLower({llm(repr(ATHLETE + YESNO + ' Post: ') + ' + post.content')}) "
              f"STARTS WITH 'yes' RETURN post.id LIMIT 5",
        "W5": f"MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 RETURN m.id, "
              f"ai.text.structuredCompletion({repr('Give the main genre (one word) and the release year of the movie. Title: ')} "
              f"+ m.title + {repr(' Plot: ')} + m.plot, {schema}, 'OpenAI', $cfg) AS a",
        "W6": f"{shyamalan}RETURN m.title, ai.text.aggregateCompletion(r.text, {repr(SUMMARY)}, "
              f"'OpenAI', $cfg) AS a",
        "W7": f"MATCH (r:Review) WHERE r.text IS NOT NULL RETURN r.id, "
              f"{llm(repr(HOW_NEGATIVE + ' Answer with the number only. Review: ') + ' + r.text')} AS a",
        "W8": f"{shyamalan}RETURN m.title, "
              f"{llm(repr(LIKED + ' Answer with the number only. Review: ') + ' + r.text')} AS a",
        "W10": f"MATCH (a:Airport), (c:Country) WHERE a.code IN {TWELVE} AND toLower("
               f"{llm(repr(IN_COUNTRY + YESNO + ' IATA code: ') + ' + a.code + ' + repr(' Country: ') + ' + c.name')}"
               f") STARTS WITH 'yes' RETURN a.code, c.name",
        "W11": f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'James Berardinelli' AND "
               f"r.text IS NOT NULL WITH r, m WHERE toLower({llm(repr(NEG_OF_MOVIE + YESNO + ' Movie: ') + ' + m.title + ' + repr(' Review: ') + ' + r.text')}) "
               f"STARTS WITH 'yes' RETURN r.id",
    }
    # The ai.* functions are in Cypher 25.
    return {k: "CYPHER 25 " + v for k, v in q.items()}


def neo4j_post(name, rows):
    if name == "W5":
        return [[i, (a or {}).get("genre"), (a or {}).get("year")] for i, a in rows]
    return memgraph_post(name, rows)


# ---------------------------------------------------------------------------------------- iPDB
#
# iPDB (purduedb/iPDb) runs in the Docker container tento-ipdb (scripts/paper/ipdb/Dockerfile, the
# prebuilt CLI of release v1.2.0). Each run is one CLI session: the exported tables are attached
# read-only from /data/data.db (built once from the export), the key comes in on stdin as a session
# secret (iPDB ignores OPENAI_API_KEY when a model names its API), and the model is defined against
# the usage proxy. Not run on Haiku 5.5: Anthropic's API rejects a field of the JSON schema of
# iPDB's batched requests (user, 2026-11-13).

IPDB_CONTAINER = "tento-ipdb"
IPDB_DATA = "/data/data.db"  # ~/lbug_data/paper_eval/ipdb/data.db on the host
IPDB_TABLES = ["airport", "country", "flight", "movie", "person", "review", "worked_on",
               "ldbc_person", "ldbc_knows", "ldbc_post"]
IPDB_MARK = "tento-query-starts"


def ipdb_start():
    """Starts the container and builds the data file from the export if it is missing."""
    import subprocess
    subprocess.run(["docker", "start", IPDB_CONTAINER], check=True, capture_output=True)
    if not os.path.exists(os.path.expanduser("~/lbug_data/paper_eval/ipdb/data.db")):
        sql = "".join(f"CREATE TABLE {t} AS SELECT * FROM read_csv('/export/{t}.csv');\n"
                      for t in IPDB_TABLES)
        subprocess.run(["docker", "exec", "-i", IPDB_CONTAINER, "ipdb", IPDB_DATA], input=sql,
                       text=True, check=True, capture_output=True)
    # SemBench Movie's two tables as they are (added 2026-11-16 to the existing file).
    sql = "".join(f"CREATE TABLE IF NOT EXISTS {t} AS SELECT * FROM read_csv('/export/{f}');\n"
                  for t, f in (("sb_reviews", "sb_reviews_table.csv"),
                               ("sb_movies", "sb_movies_table.csv")))
    subprocess.run(["docker", "exec", "-i", IPDB_CONTAINER, "ipdb", IPDB_DATA], input=sql,
                   text=True, check=True, capture_output=True)


def ipdb_queries():
    """The queries in iPDB's SQL (W1-W11 written 2026-11-14, user: run iPDB first). A semantic
    operator is LLM m PROMPT '...' with the input columns as {{column}} and one typed output as
    {name TYPE}; several typed outputs need the table-source form LLM m (PROMPT '...' ON rel)
    (W5), which also generates a table without input (W9); AGG LLM m (PROMPT '...') aggregates
    (W6). The questions are the Tentō queries' and the rows FlockMTL's (r.text IS NOT NULL).
    The scores are typed integers, so the ranking (W7) and the average (W8) are plain SQL."""
    def llm(prompt):
        return "LLM m PROMPT '" + prompt + "'"

    def yes(question):
        return llm(question + " {yes BOOLEAN}")
    negative = yes("Does the movie review {{r.text}} express a negative opinion of the movie?")
    first500 = "(SELECT * FROM movie WHERE plot IS NOT NULL ORDER BY id LIMIT 500)"
    q = {
        "W1": f"SELECT r.id, {negative} AS negative {SQL_SHYAMALAN} AND r.text IS NOT NULL",
        "W2": "SELECT id, " + llm("What is the main {genre VARCHAR} (one word) of the movie with "
                                  "the plot {{plot}}?") + f" AS genre FROM {first500}",
        "W3": f"SELECT m.title, count(*) {SQL_SHYAMALAN} AND r.text IS NOT NULL AND {negative} "
              "GROUP BY m.title ORDER BY m.title",
        "W4": f"SELECT DISTINCT po.id {SQL_FOF_POSTS} AND "
              + yes("Does the post {{po.content}} mention an athlete (a sports player)?")
              + " LIMIT 5",
        "W5": "SELECT id, genre, year FROM LLM m (PROMPT 'Give the main {genre VARCHAR} (one "
              "word) and the release {year INTEGER} of the movie {{title}} with the plot "
              f"{{{{plot}}}}' ON {first500})",
        "W6": "SELECT m.title, AGG LLM m (PROMPT 'These are reviews of one film: {{r.text}}. "
              "Summarize in one {sentence VARCHAR} what the critics think of it.') AS summary "
              f"{SQL_SHYAMALAN} AND r.text IS NOT NULL GROUP BY m.title",
        "W7": "SELECT id, " + llm("How negative is the movie review {{text}}? Answer with an "
                                  "{score INTEGER} from 1 to 10, where 1 is the least and 10 is "
                                  "the most.") +
              " AS score FROM review WHERE text IS NOT NULL ORDER BY score DESC LIMIT 5",
        "W8": "SELECT title, avg(score) AS score FROM (SELECT m.title, "
              + llm("How much did the reviewer like the movie in the review {{r.text}}? Answer "
                    "with an {score INTEGER} from 1 to 5, where 1 is the least and 5 is the most.")
              + f" AS score {SQL_SHYAMALAN} AND r.text IS NOT NULL) GROUP BY title "
              "ORDER BY score DESC",
        "W9": "SELECT label, description FROM LLM m PROMPT 'List the US film maturity ratings "
              "(MPAA) as {label VARCHAR} with a short {description VARCHAR}'",
        "W10": "SELECT a.code, c.name FROM airport a JOIN country c ON "
               + yes("Is the airport with IATA code {{a.code}} located in the country "
                     "{{c.name}}?") + f" WHERE a.code IN {tuple(TWELVE)} ORDER BY a.code",
        "W11": "SELECT r.id FROM review r JOIN movie m ON m.id = r.movie_id WHERE r.critic = "
               "'James Berardinelli' AND r.text IS NOT NULL AND "
               + yes("Does the movie review {{r.text}} of the movie {{m.title}} express a "
                     "negative opinion of it?"),
    }
    q.update(recursive_sql(yes(SERVES_NYC.format("{{f.src}}")), yes(VANGOGH.format("{{f.dst}}")),
                           yes(DOMESTIC.format("{{f.src}}", "{{f.dst}}"))))
    # SemBench Movie: its SQL with iPDB's operator and a typed output in place of AI.IF/AI.SCORE.
    pos = llm(SB_POSITIVE + "{{reviewText}} {positive BOOLEAN}")
    taken = f"FROM sb_reviews WHERE id = '{SB_TAKEN}'"
    score = llm(SB_RUBRIC + "{{reviewText}} {score INTEGER}")

    # The two review ids are named as in SemBench's SQL: iPDB's JSON output keys a row by its column
    # names, and with two columns named reviewId one was lost (SM5 and SM6, 2026-11-18).
    def pairs(instruction, name):
        return ("SELECT r1.id, r1.reviewId AS reviewId1, r2.reviewId AS reviewId2 FROM sb_reviews r1 "
                "JOIN sb_reviews r2 ON "
                f"r1.id = r2.id AND r1.reviewId <> r2.reviewId WHERE r1.id = '{SB_ANT_MAN}' AND "
                + llm(instruction + "{{r1.reviewText}}" + SB_REVIEW2 + "{{r2.reviewText}} {"
                      + name + " BOOLEAN}"))
    q.update({
        "SM1": f"SELECT reviewId FROM sb_reviews WHERE {pos} LIMIT 5",
        "SM2": f"SELECT reviewId {taken} AND {pos} LIMIT 5",
        "SM3": f"SELECT count(*) AS positive_review_cnt {taken} AND {pos}",
        "SM4": "SELECT avg(CASE WHEN p THEN 1.0 ELSE 0.0 END) AS positivity_ratio FROM "
               f"(SELECT {pos} AS p {taken})",
        "SM5": pairs(SB_SAME, "same") + " LIMIT 10",
        "SM6": pairs(SB_OPPOSITE, "opposite") + " LIMIT 10",
        "SM7": pairs(SB_OPPOSITE, "opposite"),
        "SM8": "SELECT CASE WHEN p THEN 'POSITIVE' ELSE 'NEGATIVE' END AS scoreSentiment, "
               f"count(*) AS count FROM (SELECT {pos} AS p {taken}) GROUP BY scoreSentiment",
        "SM9": f"SELECT reviewId, {score} AS reviewScore FROM sb_reviews WHERE id = '{SB_ANT_MAN}'",
        "SM10": "SELECT id AS movieId, avg(score) AS movieScore FROM (SELECT id, "
                f"{score} AS score FROM sb_reviews) GROUP BY id",
    })
    return q


# Settings for single queries. W11: iPDB's join decomposition (SplitPredictJoin, which asks the
# model at planning time to split a semantic predicate over two tables into one task per table)
# splits W11's predicate into "extract the reviewed_movie" and "extract the sentiment" of the
# review, compared for equality, and then fails to bind (INTERNAL Error: inequal types, BIGINT !=
# VARCHAR; tested 2026-11-14 with gemini-3.5-flash). Each review has one movie, so the split could
# not save calls; it is turned off for this query only.
IPDB_SETTINGS = {"W11": "SET disabled_optimizers = 'join_decomposition';"}


def ipdb_run(sql, model, proxy_in_docker, settings=""):
    """Runs one query in a fresh CLI session and returns its rows. The CLI stops at the time
    limit too (a minute after the runner), so that a stopped run does not keep calling the model.
    iPDB's model client takes DuckDB's http_timeout (default 30 s) and http_retries (3): a model
    request that takes longer than 30 s is sent again, and after the retries the query fails
    ("Batch call failed! Connection error: Failed to read connection"; W2 and W4, 2026-11-14,
    where Gemini 3.8 Flash took 100-160 s on some batches). User, 2026-11-14: iPDB's client must
    not time out, so the timeout is set to the two-hour cap of a run (SET GLOBAL: the client reads
    the database's settings; tested with a server that answers after 45 s: no second request)."""
    import subprocess
    m = MODELS[model]
    script = (f"SET GLOBAL http_timeout = {int(TIMEOUT_MIN * 60)};\n"
              f"CREATE SECRET orkey (TYPE http, bearer_token '{os.environ[m['key']]}');\n"
              f"CREATE LLM MODEL m PATH '{m['id']}' ON PROMPT API '{proxy_in_docker}/v1/' "
              "SECRET orkey;\n"
              f"ATTACH '{IPDB_DATA}' AS d (READ_ONLY);\nSET search_path = 'd.main';\n"
              f"SET enable_progress_bar = false;\n{settings}\n"
              f"SELECT '{IPDB_MARK}' AS mark;\n{sql};\n")
    p = subprocess.run(["docker", "exec", "-i", IPDB_CONTAINER, "timeout",
                        str(TIMEOUT_MIN * 60 + 60), "ipdb", "-json", "-bail"],
                       input=script, text=True, capture_output=True)
    if p.returncode != 0 or "Error" in p.stderr:
        raise RuntimeError(f"ipdb exit {p.returncode}: {(p.stderr or p.stdout)[-1500:]}")
    # The output is one JSON array per statement with rows; the query's is the last one after
    # the mark (none if it returned no rows).
    out = p.stdout[p.stdout.find(IPDB_MARK):]
    decoder, arrays, i = json.JSONDecoder(), [], out.find("[")
    while i != -1:
        try:
            value, end = decoder.raw_decode(out, i)
            if isinstance(value, list):
                arrays.append(value)
            i = out.find("[", end)
        except ValueError:
            i = out.find("[", i + 1)
    rows = arrays[-1] if arrays else []
    return [list(r.values()) for r in rows if isinstance(r, dict)]


# ------------------------------------------------------------------------------------- runner

def set_tag(proxy, tag):
    req = urllib.request.Request(proxy + "/_tag", data=json.dumps({"tag": tag}).encode(),
                                 method="POST")
    urllib.request.urlopen(req, timeout=10).read()


def run_name(record):
    return f"{record['query']}-{record['system']}-{record['model']}-run{record['run']}"


def usage_of(log, model_id, start, end, name=None):
    """The requests of one run: those of its model sent between its start and its end.

    The proxy keeps one tag for all callers, so when two lanes run baselines at the same time
    each lane's requests carry the other's tag as often as its own. Two runs never use the same
    model at the same time (the lanes are split by model), so the model and the time tell the runs
    apart. One exception: a request tagged with ANOTHER run of the same model (name: this run's
    "<query>-<system>-<model>-run<k>") belongs to that run. Old records keep their times only to
    the second, so their windows reach a second or two into the next run of their lane, whose
    first requests (LOTUS and FlockMTL send dozens at once) carry its tag."""
    calls = failed = rate_limited = prompt = completion = reasoning = 0
    model = name.split("-")[2] if name else None
    if os.path.exists(log):
        with open(log) as f:
            for line in f:
                e = json.loads(line)
                if e.get("model") != model_id or not start <= e.get("time", 0) <= end:
                    continue
                tag = e.get("tag") or ""
                if (name and tag.count("-") >= 3 and tag.split("-")[2] == model
                        and tag != name and not tag.startswith(name + "-")):
                    continue
                calls += 1
                failed += e.get("status") != 200 or "unreadable" in e
                # Refused by the upstream's rate limit and retried; not counted in the paper.
                rate_limited += e.get("status") == 429
                prompt += e.get("prompt_tokens") or 0
                completion += e.get("completion_tokens") or 0
                reasoning += e.get("reasoning_tokens") or 0
    return {"calls": calls, "failed_calls": failed, "rate_limited_calls": rate_limited,
            "prompt_tokens": prompt,
            "completion_tokens": completion, "reasoning_tokens": reasoning}


def run_once(args, name, system, model, k, tag):
    """One run in this process; writes its record and returns it, or None if the system does
    not support the query."""
    proxy_in_docker = args.proxy.replace("127.0.0.1", "host.docker.internal")
    lq = lotus_queries()
    fq, fpost = flock_queries()
    # User, 2026-11-14 16:40: FlockMTL paused. While the flag file exists, FlockMTL runs are
    # skipped without a record (the lanes go on with the other systems).
    # FLOCK_UNPAUSE=1 runs it anyway, for the single queries the user decided on (2026-11-16: W22
    # and W23).
    if system == "flock" and os.path.exists(FLOCK_PAUSED) and not os.environ.get("FLOCK_UNPAUSE"):
        print(f"{name} flock {model} run{k}: skipped, FlockMTL paused ({FLOCK_PAUSED})",
              flush=True)
        return None
    if (system == "lotus" and name not in lq) or (system == "flock" and name not in fq) or (
            system == "memgraph" and name not in memgraph_queries(model, proxy_in_docker)) or (
            system == "neo4j" and name not in neo4j_queries()) or (
            system == "ipdb" and name not in ipdb_queries()):
        return None
    record = {"query": name, "system": system, "model": model, "tag": tag,
              "model_id": MODELS[model]["id"], "run": k,
              "started": datetime.datetime.now().isoformat(timespec="seconds"),
              "start_time": time.time()}
    set_tag(args.proxy, tag)
    start = time.time()
    try:
        if system == "lotus":
            lotus_setup(model, args.proxy)
            rows = lq[name]()
        elif system == "flock":
            direct = name in FLOCK_DIRECT
            con = flock_connect(model, args.proxy, direct)
            if direct:
                con.execute("SELECT flock_reset_metrics()").fetchall()
            try:
                rows = fpost(name, [list(r) for r in con.execute(fq[name]).fetchall()])
            finally:
                if direct:  # also when the query failed: the requests it made
                    record["flock_metrics"] = con.execute(
                        "SELECT flock_get_metrics()").fetchone()[0]
                con.close()
        elif system == "ipdb":
            rows = ipdb_run(ipdb_queries()[name], model, proxy_in_docker,
                            IPDB_SETTINGS.get(name, ""))
        elif system == "neo4j":
            from neo4j import Query
            m = MODELS[model]
            cfg = {"token": os.environ[m["key"]], "model": m["id"]}
            # The server stops the query at the two-hour limit too, so that a stopped run does
            # not keep calling the model.
            with neo4j_session() as s:
                if name in GRAPH_RESET:
                    s.run(GRAPH_RESET[name]).consume()
                rows = neo4j_post(name, [list(r.values()) for r in
                                         s.run(Query(neo4j_queries()[name], timeout=TIMEOUT_MIN * 60),
                                               cfg=cfg)])
        else:
            with memgraph_session() as s:
                if name in GRAPH_RESET:
                    s.run(GRAPH_RESET[name]).consume()
                rows = memgraph_post(name, [list(r.values()) for r in
                                            s.run(memgraph_queries(model, proxy_in_docker)[name])])
        record["rows"] = rows
        record["num_rows"] = len(rows)
    except Exception as e:  # noqa: BLE001 - record the failure, go on
        msg = str(e)
        for key in ("OPENROUTER_API_KEY", "REALLMS_API_KEY"):
            if os.environ.get(key):
                msg = msg.replace(os.environ[key], "<key>")
        record["error"] = msg[:2000]
    record["seconds"] = round(time.time() - start, 2)
    return finish(args, record, tag)


def window(record):
    """The epoch seconds a run started and finished, from the record."""
    def epoch(iso):
        return datetime.datetime.fromisoformat(iso).timestamp()
    end = record.get("end_time") or epoch(record["finished"]) + 1
    start = record.get("start_time") or (epoch(record["started"]) if "started" in record
                                         else end - record["seconds"] - 1)
    return start, end


def finish(args, record, tag):
    set_tag(args.proxy, "")
    time.sleep(1)
    record["end_time"] = time.time()
    record["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    if record["system"] == "flock" and record["query"] in FLOCK_DIRECT:
        # Counted by FlockMTL itself; unknown when the run was stopped at the cap.
        record["usage"] = (flock_usage(record["flock_metrics"]) if "flock_metrics" in record
                           else {})
    else:
        record["usage"] = usage_of(args.proxy_log, record["model_id"], *window(record),
                                   run_name(record))
    path = os.path.join(args.out, f"{record['query']}-{record['system']}-{record['model']}-"
                                  f"run{record['run']}.json")
    with open(path, "w") as f:
        json.dump(record, f, default=str)
    u = record["usage"]
    status = ("TIMEOUT" if record.get("timeout") else
              "ERROR " + record["error"][:160] if "error" in record else "")
    print(f"{record['finished']} {record['query']} {record['system']} {record['model']} "
          f"run{record['run']}: {record['seconds']}s calls={u.get('calls')} "
          f"rows={record.get('num_rows')} {status}", flush=True)
    return record


# SemBench Movie's pair queries (65,024 pairs of one film's reviews) are its large queries: one
# run per system, as W7 (user, 2026-11-16).
ONCE = {"SM5", "SM6", "SM7"}


def main():
    import subprocess
    import sys
    parser = argparse.ArgumentParser()
    parser.add_argument("--systems", nargs="+", required=True, choices=["lotus", "flock",
                                                                         "memgraph", "neo4j",
                                                                         "ipdb"])
    parser.add_argument("--models", nargs="+", required=True, choices=sorted(MODELS))
    parser.add_argument("--queries", nargs="+",
                        default=["W1", "W2", "W3", "W4", "W5", "W6", "W8", "W10", "W11"])
    parser.add_argument("--runs", type=int, default=3)
    # User, 2026-11-16: FlockMTL W7 on Haiku tried twice more, keeping the failed run 1
    # (an error record is otherwise redone).
    parser.add_argument("--from-run", type=int, default=1,
                        help="the first run number to make; earlier runs are left as they are")
    parser.add_argument("--timeout-min", type=float, default=TIMEOUT_MIN,
                        help="a run that takes longer is stopped and recorded as a timeout")
    parser.add_argument("--proxy", required=True, help="the usage proxy, e.g. http://127.0.0.1:18120")
    parser.add_argument("--proxy-log", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--one", nargs=5, metavar=("QUERY", "SYSTEM", "MODEL", "RUN", "TAG"),
                        help=argparse.SUPPRESS)
    parser.add_argument("--recount", action="store_true",
                        help="count the usage of the recorded runs again from the proxy log")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if args.recount:
        recount(args)
        return
    if args.one:
        name, system, model, k, tag = args.one
        run_once(args, name, system, model, int(k), tag)
        return
    if "memgraph" in args.systems:
        keys = {MODELS[m]["key"] for m in args.models}
        if len(keys) != 1:
            raise SystemExit("memgraph: run the models of one platform at a time")
        memgraph_start(keys.pop())
    if "neo4j" in args.systems:
        neo4j_start(args.proxy.replace("127.0.0.1", "host.docker.internal"))
    if "ipdb" in args.systems:
        ipdb_start()
    common =["--systems", "lotus", "--models", "g38", "--proxy", args.proxy, "--proxy-log",
              args.proxy_log, "--out", args.out]
    for k in range(args.from_run, args.runs + 1):
        for name in args.queries:
            for system in args.systems:
                for model in args.models:
                    if k > 1 and name in ONCE:
                        continue
                    path = os.path.join(args.out, f"{name}-{system}-{model}-run{k}.json")
                    if os.path.exists(path):
                        old = json.load(open(path))
                        if "error" not in old or old.get("timeout"):
                            continue
                    # A query that reaches the two-hour limit runs once, like the large queries
                    # (user, 2026-11-12, for BigQuery's whole-table queries).
                    first = os.path.join(args.out, f"{name}-{system}-{model}-run1.json")
                    if k > 1 and os.path.exists(first) and json.load(open(first)).get("timeout"):
                        continue
                    # Unique per attempt: a redone run must not count the requests of an earlier
                    # attempt that wrote to the same log.
                    tag = f"{name}-{system}-{model}-run{k}-{int(time.time())}"
                    # Each run in its own process, so that a run of any system can be stopped.
                    child = subprocess.Popen([sys.executable, os.path.abspath(__file__)] + common +
                                             ["--one", name, system, model, str(k), tag])
                    started = time.time()
                    try:
                        child.wait(timeout=args.timeout_min * 60)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                        finish(args, {"query": name, "system": system, "model": model,
                                      "tag": tag, "model_id": MODELS[model]["id"], "run": k,
                                      "started": datetime.datetime.fromtimestamp(
                                          started).isoformat(timespec="seconds"),
                                      "start_time": started, "timeout": True,
                                      "seconds": args.timeout_min * 60,
                                      "error": f"timeout after {args.timeout_min} min"}, tag)


def recount(args):
    """Counts the usage of every recorded run again from the proxy log (see usage_of)."""
    for f in sorted(os.listdir(args.out)):
        if not f.endswith(".json"):
            continue
        path = os.path.join(args.out, f)
        record = json.load(open(path))
        old = record.get("usage", {})
        if old.get("source") == "flock_get_metrics" or (
                record.get("system") == "flock" and record.get("query") in FLOCK_DIRECT):
            continue  # counted by FlockMTL itself, not at the proxy
        record["usage"] = usage_of(args.proxy_log, record["model_id"], *window(record),
                                   run_name(record))
        if old != record["usage"]:
            print(f"{f}: calls {old.get('calls')} -> {record['usage']['calls']}")
            with open(path, "w") as out:
                json.dump(record, out, default=str)


if __name__ == "__main__":
    main()
