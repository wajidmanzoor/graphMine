#!/usr/bin/env python3
"""Writes the paper's appendix of queries (paper/sections/appendix_queries.tex) from the code that
runs the experiments, so that the appendix shows exactly what was run.

For each query that the baselines also run, the appendix shows Tentō's Cypher (workload.py), the
LOTUS program, the FlockMTL SQL and the Memgraph Cypher (run_baselines.py); the queries only Tentō
runs follow, and then its Cypher for SemBench's Movie and E-Commerce queries
(workload.SEMBENCH_MOVIE, SEMBENCH_ECOMM). The model is written as m (Tentō, FlockMTL) or $cfg (Memgraph), and the questions
shared by the baselines are listed once at the start.

Usage:
    python3 scripts/paper/make_appendix.py
"""
import inspect
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_baselines as rb  # noqa: E402
import run_bigquery as rq  # noqa: E402
from workload import SEMBENCH_ECOMM, SEMBENCH_MOVIE, WORKLOAD  # noqa: E402
from make_eval_table import UNSUPPORTED  # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "paper", "sections",
                                   "appendix_queries.tex"))
TITLES = {
    "W1": "Semantic projection: is each review of one director's films negative?",
    "W2": "Semantic projection: the genre of 500 movies, from their plots.",
    "W3": "Semantic selection: the negative reviews of one director's films, counted per film.",
    "W4": "Semantic selection under LIMIT: five posts of friends of friends that mention an "
          "athlete.",
    "W5": "Several typed outputs: the genre and the release year of 500 movies.",
    "W6": "Semantic aggregation: one sentence per film on what the critics think.",
    "W7": "Semantic score: the five most negative of 83,706 reviews.",
    "W8": "Semantic score and aggregation: one director's films ranked by the average score of "
          "their reviews.",
    "W9": "Table generation: the US film maturity ratings.",
    "W10": "Semantic join: twelve airports and the country each lies in.",
    "W11": "Semantic selection over two variables: the negative reviews of one critic.",
    "W12": "Semantic predicates in a recursive pattern: routes of one to three flights from New "
           "York through cities that exhibit Van Gogh.",
    "W13": "Semantic predicate on the relationships of a recursive pattern, with their "
           "endpoints: domestic flights from Honolulu.",
    "W14": "Semantic predicate on a whole path: routes from JFK on which every stop is in "
           "Europe.",
    "W15": "Stateful traversal: reply threads under 100 posts that change subject at most once.",
    "W16": "Subgraph as model input: is there a friend who knows none of the other friends?",
    "W17": "Subgraph as model input: a summary and the central members of a community.",
    "W18": "Writing answers back: the country of 296 airports.",
    "W19": "Building a graph from a description: the model designs the schema, and the engine "
           "creates and fills it (universities, professors and their research areas).",
    "W20": "Semantic aggregation over paths: one summary of each of 100 reply threads.",
    "W21": "Semantic aggregation over a subgraph: what the members of each of 20 groups have in "
           "common, and the group's central members.",
    "W22": "Images as model input, with vector candidates: which of 500 product images fit each "
           "of 10 long product descriptions.",
    "W23": "Images as model input: the pairs of 28 products that show the same kind of object in "
           "the same dominant colour.",
    "W24": "Building a graph from images: a scene graph of the first 100 images of Visual Genome.",
}
# The system's SemBench queries (user, 2026-11-21: add them to the appendix): what each one asks.
# SMi and SEi are SemBench's Qi of the Movie and the E-Commerce scenario.
TITLES.update({
    "SM1": "Five clearly positive reviews.",
    "SM2": "Five clearly positive reviews of one film (Taken 3).",
    "SM3": "The number of positive reviews of that film.",
    "SM4": "The share of positive reviews of that film.",
    "SM5": "Ten pairs of reviews of one film (Ant-Man and the Wasp: Quantumania) with the same "
           "sentiment.",
    "SM6": "Ten pairs of reviews of that film with opposite sentiments.",
    "SM7": "All pairs of reviews of that film with opposite sentiments.",
    "SM8": "The reviews of Taken 3, counted by sentiment.",
    "SM9": "A score from 1 to 5 for each review of Ant-Man and the Wasp: Quantumania.",
    "SM10": "The average score of the reviews of each film.",
    "SE1": "The backpacks from Reebok, by title and description.",
    "SE2": "The sports shoes in yellow and silver, by image.",
    "SE3": "The brand of each product, from its title and description.",
    "SE4": "The primary colour of each product of six base colours, from its image.",
    "SE5": "Apparel classified into five categories, by title and description.",
    "SE6": "The same products classified by image.",
    "SE7": "The pairs of products of the same category and brand, by their descriptions.",
    "SE8": "The images that fit each of the longest descriptions, with vector candidates.",
    "SE9": "The pairs of products that show the same kind of object in the same dominant colour, "
           "by their images.",
    "SE10": "Outfits of shoes, a bottom and a top of one base colour and one brand.",
    "SE11": "Outfits of black shoes, a black bottom, a black top and an accessory, all of one "
            "brand.",
    "SE12": "The brand and the category of the products from Adidas or Puma, from description "
            "and image.",
    "SE13": "The products that match a customer's request for a running shirt, by image and "
            "description.",
    "SE14": "For each product, the image that fits its description best among those that fit it "
            "and show white socks, with vector candidates.",
})
# How the quality of a query is scored, where the tables' captions do not say it (user, 2026-11-18:
# one sentence under the query's title).
SCORING = {
    "W14": "Scored by F1 against the routes whose stops after JFK all lie in Europe, by a table of "
           "the airports' continents (the UN geoscheme, with Russia divided at the Urals and Turkey "
           "at the Bosporus; Cyprus, Madeira and the Canary Islands count as Europe, the Caucasus "
           "states do not).",
    "W15": "Scored by F1 over the triples of post, comment and number of subject changes, against "
           "the same traversal in Python, in which a reply changes the subject when neither of the "
           "two messages contains the other's first clause (``About~X'').",
    "W17": "Not scored: the summary is free text, and the query returns the size of each community "
           "but not its members, so the central members it names cannot be checked.",
}
# Feature 14, images as model input: a subsection of their own (user, 2026-11-15), with LOTUS's and
# FlockMTL's W22 and W23 since they run them (2026-11-16); BigQuery could express them but does not.
IMAGE_FEATURE = 14
SHARED = ["NEGATIVE", "GENRE", "ATHLETE", "SUMMARY", "HOW_NEGATIVE", "LIKED", "IN_COUNTRY",
          "NEG_OF_MOVIE", "YESNO", "TWELVE", "SQL_SHYAMALAN", "SQL_FOF_POSTS"]


def listing(code, caption):
    code = code.strip().replace("\t", "    ")
    return f"\\noindent\\textit{{{caption}}}\n\\begin{{lstlisting}}\n{code}\n\\end{{lstlisting}}\n"


def tento(name):
    # The settings of the configuration in the tables come first (W22: semantic_join_knn = 3);
    # {EXT} is the repository's extension directory, as run_tento.py fills it in.
    spec = WORKLOAD.get(name) or SEMBENCH_MOVIE.get(name) or SEMBENCH_ECOMM[name]
    statements = (spec.get("ablations", {}).get("default", []) + spec.get("setup", [])
                  + spec["query"])
    return "\n".join(s.replace("{M}", "m").replace("{POSTS}", "[...100 post ids...]")
                     .replace("{EXT}", "extension") for s in statements)


def lotus(name, functions):
    if name not in functions:
        return None
    source = inspect.getsource(functions[name])
    lines = source.splitlines()
    indent = len(lines[0]) - len(lines[0].lstrip())
    return "\n".join(line[indent:] for line in lines)


def shorten(sql):
    """SQL with the shared fragments written by name (they are listed once at the start)."""
    if sql is None:
        return None
    for fragment in ("SQL_SHYAMALAN", "SQL_FOF_POSTS"):
        sql = sql.replace(getattr(rb, fragment), "{" + fragment + "}")
    return sql


def bigquery(name):
    return shorten(rq.QUERIES.get(name))


def memgraph(name, queries):
    if name not in queries:
        return None
    q = queries[name]
    q = re.sub(r"\{model: 'openai/[^']*', api_base: '[^']*'\}", "$cfg", q)
    return q


def heading(name):
    """The bold title of a query, and the sentence on its scoring where there is one."""
    out = f"\\par\\medskip\\noindent\\textbf{{{name}. {TITLES[name]}}}\\par\\smallskip\n"
    if name in SCORING:
        out += f"\\noindent {SCORING[name]}\\par\\smallskip\n"
    return out


def main():
    lq = rb.lotus_queries()
    fq, _ = rb.flock_queries()
    mq = rb.memgraph_queries("g38", "http://host.docker.internal:18120")
    nq = rb.neo4j_queries()
    iq = rb.ipdb_queries()
    shared = "\n".join(f"{n} = {getattr(rb, n)!r}" for n in SHARED)
    parts = [
        "% Generated by ladybug/scripts/paper/make_appendix.py from the experiment code; do not "
        "edit by hand.\n",
        "\\section{Queries of the Evaluation}\n\\label{app:queries}\n",
        "This appendix lists every query of the evaluation as each system ran it. The model is "
        "written as \\texttt{m} for \\sys{}, iPDB and FlockMTL and as \\texttt{\\$cfg} for "
        "Memgraph and Neo4j (the model name, and the endpoint or the key); BigQuery runs only "
        "Gemini 3.8 Flash. LOTUS, iPDB, Memgraph, Neo4j and BigQuery receive the same questions "
        "as \\sys{}; the questions and the SQL shared by the baselines are defined once. iPDB, "
        "FlockMTL and BigQuery express the recursive patterns of W12 and W13 as recursive "
        "common table expressions:\n",
        listing(shared, "Questions and SQL fragments shared by the baselines (Python)"),
        "iPDB runs W11 with its join decomposition turned off "
        "(\\texttt{SET disabled\\_optimizers = 'join\\_decomposition'}): this rewrite asks "
        "the model to split a semantic predicate over two tables into one task per table, and on "
        "W11 the plan it builds fails with an internal error. iPDB's HTTP timeout is set to the "
        "two-hour cap of a run (\\texttt{SET GLOBAL http\\_timeout = 7200}); with the default of "
        "30\\,s it sends a slow request again and fails after three retries. FlockMTL sends W7, "
        "W12 and W13 straight to OpenRouter, with its own rate limit for Gemini~3.8 Flash "
        "(\\texttt{rate\\_limit} 280 requests a minute), and counts their calls itself.\n",
    ]
    relational = set(lq) | set(fq) | set(rq.QUERIES) | set(iq)
    graph_dbs = (set(mq) | set(nq)) - relational
    images = [n for n in WORKLOAD if WORKLOAD[n].get("feature") == IMAGE_FEATURE]
    graph_only = [n for n in WORKLOAD
                  if n not in relational and n not in graph_dbs and n not in images]
    for title, names in (("Queries Run by the Relational and the Graph Systems",
                          [n for n in WORKLOAD if n in relational and n not in images]),
                         ("Queries Run by \\sys{} and the Graph Databases",
                          [n for n in WORKLOAD if n in graph_dbs])):
        parts.append(f"\\subsection{{{title}}}\n")
        for name in names:
            parts.append(heading(name))
            parts.append(listing(tento(name), "\\sys{} (Cypher)"))
            for label, code in (("LOTUS (Python)", lotus(name, lq)),
                                ("FlockMTL (SQL)", shorten(fq.get(name))),
                                ("iPDB (SQL)", shorten(iq.get(name))),
                                ("BigQuery (SQL)", bigquery(name)),
                                ("Memgraph (Cypher)", memgraph(name, mq)),
                                ("Neo4j (Cypher)", nq.get(name))):
                # User, 2026-11-19: Memgraph's W5, W6, W8 and Neo4j's W8 count as not
                # expressible (make_eval_table.UNSUPPORTED); their text completions are left out.
                system = {"Memgraph (Cypher)": "memgraph", "Neo4j (Cypher)": "neo4j"}.get(label)
                if system and name in UNSUPPORTED[system]:
                    continue
                if code:
                    parts.append(listing(code, label))
    parts.append("\\subsection{Queries Only \\sys{} Can Express}\n")
    for name in graph_only:
        parts.append(heading(name))
        parts.append(listing(tento(name), "\\sys{} (Cypher)"))
    if images:
        parts.append("\\subsection{Queries on Images}\n")
        parts.append("W22 and W23 run on SemBench's sample of 500 products of its e-commerce "
                     "scenario, W24 on the first 100 images of Visual Genome. LOTUS and FlockMTL "
                     "pass images to the model and run W22 and W23 as below; BigQuery could "
                     "express them but does not run them. W24 needs images and a graph together, "
                     "which no other system offers.\n")
        for name in images:
            parts.append(heading(name))
            parts.append(listing(tento(name), "\\sys{} (Cypher)"))
            for label, code in (("LOTUS (Python)", lotus(name, lq)),
                                ("FlockMTL (SQL)", shorten(fq.get(name)))):
                if code:
                    parts.append(listing(code, label))
    # The system's SemBench queries (Tables 6 to 8); the other systems' are not listed.
    parts.append("\\subsection{\\sys{}'s Queries on SemBench}\n")
    parts.append("SM$i$ is query Q$i$ of SemBench's Movie scenario and SE$i$ query Q$i$ of its "
                 "E-Commerce scenario~\\cite{lao2026sembench}, as \\sys{} ran them for "
                 "Tables~\\ref{tab:sembench}, \\ref{tab:sembench-bigquery} "
                 "and~\\ref{tab:sembench-ecomm}. The questions are those of SemBench's queries "
                 "for BigQuery, with a typed output added, and the filters of its SQL are "
                 "traditional predicates here; the other systems receive the same questions in "
                 "their own query languages. The Movie queries run on a graph with a node for "
                 "each of SemBench's 116 movies and 2,000 review rows and a \\texttt{REVIEWS} "
                 "relationship from each review to its movie, the E-Commerce queries on the "
                 "products, descriptions and images of W22 and W23. SE8 and SE14 turn on "
                 "the vector candidates of Section~\\ref{sec:rowops}, as W22 does.\n")
    for name in list(SEMBENCH_MOVIE) + list(SEMBENCH_ECOMM):
        parts.append(heading(name))
        parts.append(listing(tento(name), "\\sys{} (Cypher)"))
    with open(OUT, "w") as f:
        f.write("\n".join(parts))
    print(f"wrote {OUT}: {len(WORKLOAD)} queries, {len(graph_only)} only for Tento, "
          f"{len(SEMBENCH_MOVIE) + len(SEMBENCH_ECOMM)} of SemBench")


if __name__ == "__main__":
    main()
