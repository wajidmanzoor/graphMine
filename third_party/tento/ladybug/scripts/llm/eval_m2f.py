#!/usr/bin/env python3
"""M2f evaluation: the LLM semantic operators on SemanticMovies under different planner settings.

`run` executes every (query, configuration) pair in a fresh lbug shell process and stores, per run,
the llm_usage() counters, the execution time, where the plan evaluates the llm() predicate (from
EXPLAIN LOGICAL) and the result rows. `report` turns the stored runs into Markdown tables and
compares the answers with the ground truth of SemanticMovies (Review.sentiment_gt and
Movie.genre_gt).

Usage:
    python3 scripts/llm/eval_m2f.py run --db ~/lbug_data/m2f/semantic_movies.lbdb \
        --out ~/lbug_data/m2f/results/main --lbug build/release/tools/shell/lbug \
        --lbug-m1 ~/lbug_data/m2f/m1-src/ladybug/build/release/tools/shell/lbug \
        --queries S1,S2 --configs M1,CO [--semi-mask off] [--repeat 3]
    python3 scripts/llm/eval_m2f.py report --out ~/lbug_data/m2f/results/main

The model API key is read by Ladybug from OPENROUTER_API_KEY (or LLM_API_KEY) in the environment.
`--model mock` runs everything with the offline mock model, e.g. to check the queries.
"""

import argparse
import csv
import io
import json
import os
import re
import subprocess
import sys
import time

MODEL = "google/gemini-2.5-flash"
NEGATIVE = "is the sentiment of the movie review {{r.text}} {negative BOOLEAN}"
HORROR = "is the movie with the plot {{m.plot}} a {horror BOOLEAN} movie"
REVIEW_GOLD = "r.sentiment_gt = 'NEGATIVE' AS gold"
# Movies without a genre label are left out of the movie metrics (gold is NULL).
MOVIE_GOLD = ("CASE WHEN m.genre_gt IS NULL OR m.genre_gt = '' THEN NULL "
              "ELSE m.genre_gt CONTAINS 'Horror' END AS gold")


def llm(prompt):
    return f"llm('MODEL', '{prompt}')"


# kind: select = the query returns the ids that pass the predicate, compared with the gold ids of
#       the universe (precision / recall / F1);
#       limit = the query returns some passing ids, only precision is meaningful;
#       project = the query returns (id, v) with the model's answer v for every row (accuracy);
#       none = no ground truth (free text).
QUERIES = {
    "S1": dict(
        shape="FK side, selective join: negative reviews of one movie",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'The Big Sleep' AND "
               f"{llm(NEGATIVE)} RETURN r.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'The Big Sleep' AND "
                 f"r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="select"),
    "S2": dict(
        shape="FK side, 3-hop pattern: negative reviews of one director's films",
        cypher="MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) "
               "WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND "
               f"{llm(NEGATIVE)} RETURN r.id AS id",
        universe="MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) "
                 "WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND "
                 f"r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="select"),
    "S3": dict(
        shape="PK side: horror films among the movies one critic reviewed",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'Roger Ebert' AND "
               f"{llm(HORROR)} RETURN DISTINCT m.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'Roger Ebert' AND "
                 f"m.plot IS NOT NULL RETURN DISTINCT m.id AS id, {MOVIE_GOLD}",
        kind="select"),
    "S4": dict(
        shape="PK side, semi-mask points the other way: horror films with a 'masterpiece' review",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.text CONTAINS 'masterpiece' AND "
               f"{llm(HORROR)} RETURN DISTINCT m.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.text CONTAINS 'masterpiece' AND "
                 f"m.plot IS NOT NULL RETURN DISTINCT m.id AS id, {MOVIE_GOLD}",
        kind="select"),
    "S5": dict(
        shape="Join keeps every row: horror films among all reviewed movies",
        cypher=f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE {llm(HORROR)} RETURN DISTINCT m.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.plot IS NOT NULL "
                 f"RETURN DISTINCT m.id AS id, {MOVIE_GOLD}",
        kind="select"),
    "S6": dict(
        shape="Predicate over two variables (runs after the join): one critic's negative reviews",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'James Berardinelli' AND "
               "llm('MODEL', 'does the movie review {{r.text}} of the movie {{m.title}} express a "
               "{negative BOOLEAN} opinion of it') RETURN r.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'James Berardinelli' AND "
                 f"r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="select"),
    "S7": dict(
        shape="Projection after a join: sentiment of every review of one director's films",
        cypher="MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) "
               "WHERE p.name = 'Burton, Tim' AND w.role = 'director' "
               f"RETURN r.id AS id, {llm(NEGATIVE)} AS v",
        universe="MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) "
                 "WHERE p.name = 'Burton, Tim' AND w.role = 'director' AND r.text IS NOT NULL "
                 f"RETURN r.id AS id, {REVIEW_GOLD}",
        kind="project"),
    "S8": dict(
        shape="Predicate after an aggregate: horror films among movies with at least 50 reviews",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m, count(*) AS n "
               f"WHERE n >= 50 AND {llm(HORROR)} RETURN m.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m, count(*) AS n "
                 f"WHERE n >= 50 AND m.plot IS NOT NULL RETURN m.id AS id, {MOVIE_GOLD}",
        kind="select"),
    "S9": dict(
        shape="LIMIT over a filter on one table: any 10 negative reviews",
        cypher=f"MATCH (r:Review) WHERE {llm(NEGATIVE)} RETURN r.id AS id LIMIT 10",
        universe=f"MATCH (r:Review) WHERE r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="limit"),
    "S9L": dict(
        shape="LIMIT 100 over a filter on one table: any 100 negative reviews",
        cypher=f"MATCH (r:Review) WHERE {llm(NEGATIVE)} RETURN r.id AS id LIMIT 100",
        universe=f"MATCH (r:Review) WHERE r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="limit"),
    "S10": dict(
        shape="LIMIT over a filter on a join: any 10 negative reviews with their movie",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE "
               f"{llm(NEGATIVE)} RETURN r.id AS id, m.title AS title LIMIT 10",
        universe=f"MATCH (r:Review) WHERE r.text IS NOT NULL RETURN r.id AS id, {REVIEW_GOLD}",
        kind="limit"),
    "S11": dict(
        shape="Projection under ORDER BY ... LIMIT: is each of the first 20 movies a horror film",
        cypher=f"MATCH (m:Movie) WHERE m.plot IS NOT NULL RETURN m.id AS id, {llm(HORROR)} AS v "
               "ORDER BY m.title LIMIT 20",
        universe=f"MATCH (m:Movie) WHERE m.plot IS NOT NULL RETURN m.id AS id, {MOVIE_GOLD}",
        kind="project"),
    "S12": dict(
        shape="llm_agg under ORDER BY ... LIMIT: summarize the critics of the first 3 movies",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) RETURN m.id AS id, m.title AS title, "
               "llm_agg(r.text, 'MODEL', 'summarize what the critics think in one {sentence STRING}') "
               "AS v ORDER BY title LIMIT 3",
        universe=None,
        kind="none"),
    "S13": dict(
        shape="LIMIT over a rare predicate: any 10 horror films (about 8% of the movies)",
        cypher=f"MATCH (m:Movie) WHERE {llm(HORROR)} RETURN m.id AS id LIMIT 10",
        universe=f"MATCH (m:Movie) WHERE m.plot IS NOT NULL RETURN m.id AS id, {MOVIE_GOLD}",
        kind="limit"),
    "S14": dict(
        shape="Two llm() predicates, one per side of the join: negative reviews of horror films",
        cypher="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE "
               f"{llm(NEGATIVE)} AND {llm(HORROR)} RETURN r.id AS id",
        universe="MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.text IS NOT NULL AND "
                 "m.plot IS NOT NULL RETURN r.id AS id, CASE WHEN m.genre_gt IS NULL OR "
                 "m.genre_gt = '' THEN NULL ELSE r.sentiment_gt = 'NEGATIVE' AND "
                 "m.genre_gt CONTAINS 'Horror' END AS gold",
        kind="select"),
    # Runtime parameters (llm_batch_size, llm_threads) on a fixed workload: 480 reviews.
    "B1": dict(
        shape="Sentiment of 480 reviews (batch size and concurrency sweep)",
        cypher="MATCH (r:Review) WHERE r.text IS NOT NULL WITH r ORDER BY r.id LIMIT 480 "
               f"RETURN r.id AS id, {llm(NEGATIVE)} AS v",
        universe="MATCH (r:Review) WHERE r.text IS NOT NULL WITH r ORDER BY r.id LIMIT 480 "
                 f"RETURN r.id AS id, {REVIEW_GOLD}",
        kind="project"),
    # 2048 reviews reach the runtime as one vector, i.e. in one call with 128 requests.
    "B2": dict(
        shape="Sentiment of 2048 reviews in one vector (concurrency sweep)",
        cypher="MATCH (r:Review) WHERE r.text IS NOT NULL WITH r ORDER BY r.id LIMIT 2048 "
               f"RETURN r.id AS id, {llm(NEGATIVE)} AS v",
        universe="MATCH (r:Review) WHERE r.text IS NOT NULL WITH r ORDER BY r.id LIMIT 2048 "
                 f"RETURN r.id AS id, {REVIEW_GOLD}",
        kind="project"),
}

# LDBC SNB SF0.1 (dataset/ldbc-sf01; not an official LDBC benchmark run). Post texts are fragments
# "About <name>, ..." of the DBpedia abstracts of the post's tags, so whether a post mentions an
# athlete is known: a tag of an athlete class whose name appears as "About <name>,".
ATHLETE_CLASSES = ("['Athlete','TennisPlayer','SoccerPlayer','FormulaOneRacer','Cricketer',"
                   "'GolfPlayer','Cyclist','MartialArtist','IceHockeyPlayer','Wrestler',"
                   "'BasketballPlayer','NascarDriver','BaseballPlayer','Boxer',"
                   "'GridironFootballPlayer','AmericanFootballPlayer','SnookerPlayer','SnookerChamp']")
ATHLETE_POST = "does the post {{post.content}} mention an athlete (a sports player) {athlete BOOLEAN}"
ATHLETE_TAG = "is {{t.name}} the name of an athlete (a sports player) {athlete BOOLEAN}"
AGREE = "does the reply {{c.content}} express agreement or approval {agree BOOLEAN}"
# Start persons: P1 has 40 posts with text, P2 11 friends (400 posts), P3 2 friends and 85 friends
# of friends (2,315 posts), P4 294 friends who liked 870 posts 6,506 times.
P1, P2, P3, P4 = 10995116278291, 6597069767551, 35184372089981, 32985348834375


def post_gold(scope):
    """Universe of a post query: the posts matched by `scope` (which binds post) with their gold."""
    return (f"{scope} WITH DISTINCT post WHERE post.content <> '' "
            "OPTIONAL MATCH (post)-[:Post_hasTag]->(t:Tag)-[:hasType]->(c:TagClass) "
            f"WHERE c.name IN {ATHLETE_CLASSES} AND "
            "post.content CONTAINS ('About ' + replace(t.name, '_', ' ') + ',') "
            "RETURN post.id AS id, count(t) > 0 AS gold")


def tag_gold(scope):
    return (f"{scope} WITH DISTINCT t OPTIONAL MATCH (t)-[:hasType]->(c:TagClass) "
            f"WHERE c.name IN {ATHLETE_CLASSES} RETURN t.id AS id, count(c) > 0 AS gold")


QUERIES.update({
    "L1": dict(
        shape="LDBC, FK side (MANY_ONE): one person's posts that mention an athlete",
        cypher=f"MATCH (post:Post)-[:Post_hasCreator]->(p:Person) WHERE p.id = {P1} AND "
               f"post.content <> '' AND {llm(ATHLETE_POST)} RETURN post.id AS id",
        universe=post_gold(f"MATCH (post:Post)-[:Post_hasCreator]->(p:Person) WHERE p.id = {P1}"),
        kind="select"),
    "L2": dict(
        shape="LDBC, many-to-many + MANY_ONE: posts of one person's friends that mention an athlete",
        cypher=f"MATCH (p:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) WHERE p.id = {P2} "
               f"AND post.content <> '' AND {llm(ATHLETE_POST)} RETURN DISTINCT post.id AS id",
        universe=post_gold(f"MATCH (p:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
                           f"WHERE p.id = {P2}"),
        kind="select"),
    "L3": dict(
        shape="LDBC, two hops of knows: posts of friends of friends that mention an athlete",
        cypher=f"MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
               f"WHERE p.id = {P3} AND f.id <> {P3} AND post.content <> '' AND {llm(ATHLETE_POST)} "
               "RETURN DISTINCT post.id AS id",
        universe=post_gold(f"MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)"
                           f"<-[:Post_hasCreator]-(post:Post) WHERE p.id = {P3} AND f.id <> {P3}"),
        kind="select"),
    "L4": dict(
        shape="LDBC, variable-length knows*1..2: posts within two hops that mention an athlete",
        cypher=f"MATCH (p:Person)-[:knows*1..2]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
               f"WHERE p.id = {P3} AND post.content <> '' AND {llm(ATHLETE_POST)} "
               "RETURN DISTINCT post.id AS id",
        universe=post_gold(f"MATCH (p:Person)-[:knows*1..2]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
                           f"WHERE p.id = {P3}"),
        kind="select"),
    "L5": dict(
        shape="LDBC, many-to-many likes (each post liked 7.5 times): liked posts that mention an athlete",
        cypher=f"MATCH (p:Person)-[:knows]-(f:Person)-[:likes_Post]->(post:Post) WHERE p.id = {P4} "
               f"AND post.content <> '' AND {llm(ATHLETE_POST)} RETURN DISTINCT post.id AS id",
        universe=post_gold(f"MATCH (p:Person)-[:knows]-(f:Person)-[:likes_Post]->(post:Post) "
                           f"WHERE p.id = {P4}"),
        kind="select"),
    "L6": dict(
        shape="LDBC, PK side (tags shared by many posts): athletes among the tags of friends' posts",
        cypher=f"MATCH (p:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)-[:Post_hasTag]->"
               f"(t:Tag) WHERE p.id = {P2} AND {llm(ATHLETE_TAG)} RETURN DISTINCT t.id AS id",
        universe=tag_gold(f"MATCH (p:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)"
                          f"-[:Post_hasTag]->(t:Tag) WHERE p.id = {P2}"),
        kind="select"),
    "L7": dict(
        shape="LDBC, projection after joins over short repeated texts: replies to friends' posts",
        cypher=f"MATCH (p:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)"
               f"<-[:replyOf_Post]-(c:Comment) WHERE p.id = {P2} "
               f"RETURN c.id AS id, {llm(AGREE)} AS v",
        universe=None,
        kind="none"),
    "L8": dict(
        shape="LDBC, predicate after an aggregate: athletes among tags used by at least 20 posts",
        cypher="MATCH (post:Post)-[:Post_hasTag]->(t:Tag) WITH t, count(*) AS n "
               f"WHERE n >= 20 AND {llm(ATHLETE_TAG)} RETURN t.id AS id",
        universe=tag_gold("MATCH (post:Post)-[:Post_hasTag]->(t:Tag) WITH t, count(*) AS n "
                          "WHERE n >= 20"),
        kind="select"),
    "L9": dict(
        shape="LDBC, LIMIT over two hops: any 10 posts of friends of friends that mention an athlete",
        cypher=f"MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
               f"WHERE p.id = {P3} AND f.id <> {P3} AND post.content <> '' AND {llm(ATHLETE_POST)} "
               "RETURN post.id AS id LIMIT 10",
        universe=post_gold("MATCH (post:Post)"),
        kind="limit"),
    "L10": dict(
        shape="LDBC, llm_agg under ORDER BY ... LIMIT: topics of the posts of the first 3 persons",
        cypher="MATCH (post:Post)-[:Post_hasCreator]->(p:Person) WHERE post.content <> '' "
               "RETURN p.id AS id, llm_agg(post.content, 'MODEL', 'list the main {topics STRING} of "
               "these posts') AS v ORDER BY id LIMIT 3",
        universe=None,
        kind="none"),
})

# binary: m1 = the M1 baseline build; cur = the current build. Settings are CALL assignments.
CONFIGS = {
    "M1": dict(binary="m1", settings=[], label="M1 binary (always pushdown, no batching, no LIMIT)"),
    "R0": dict(binary="cur", settings=["semantic_placement='pushdown'", "semantic_batching=false",
                                       "semantic_limit=false"],
               label="current binary, every switch off (M1 + fixed M2c rules)"),
    "PD": dict(binary="cur", settings=["semantic_placement='pushdown'"],
               label="pushdown + batching + LIMIT"),
    "PU": dict(binary="cur", settings=["semantic_placement='pullup'"],
               label="pullup + batching + LIMIT"),
    "CN": dict(binary="cur", settings=["semantic_limit=false"],
               label="cost + batching, no LIMIT handling (M2c)"),
    "CO": dict(binary="cur", settings=[], label="defaults: cost + batching + LIMIT (M2d)"),
}
for batch in [1, 4, 16, 64, 256]:
    CONFIGS[f"B{batch}"] = dict(binary="cur", settings=[f"llm_batch_size={batch}"],
                                label=f"llm_batch_size={batch}, llm_threads=16")
for threads in [1, 2, 4, 8, 16, 32, 64, 128]:
    CONFIGS[f"T{threads}"] = dict(binary="cur", settings=[f"llm_threads={threads}"],
                                  label=f"llm_batch_size=16, llm_threads={threads}")

USAGE_COLUMNS = ["calls", "input_rows", "llm_rows", "cache_hits", "failed_rows", "prompt_tokens",
                 "completion_tokens"]
TIME_RE = re.compile(r"Time: ([0-9.]+)ms \(compiling\), ([0-9.]+)ms \(executing\)\n?")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def run_shell(binary, db, script):
    start = time.time()
    proc = subprocess.run([binary, db, "-m", "csv", "-b", "-r"], input=script, text=True,
                          capture_output=True)
    wall = time.time() - start
    return ANSI_RE.sub("", proc.stdout + proc.stderr), wall


def split_statements(output, num_statements):
    """Output blocks of the statements, in order, each with its execution time in ms."""
    parts = TIME_RE.split(output)
    blocks = [(parts[i], float(parts[i + 2])) for i in range(0, len(parts) - 2, 3)]
    if len(blocks) != num_statements:
        return None
    return blocks


def parse_table(block):
    lines = [line for line in block.splitlines()
             if line and not line.startswith("(") and not line.startswith("Opening the database")
             and not line.startswith("Enter \":help\"")]
    if not lines:
        return [], []
    rows = list(csv.reader(io.StringIO("\n".join(lines))))
    return rows[0], rows[1:]


def parse_plan(output):
    """The boxes of an EXPLAIN LOGICAL output as a tree of (name, params, children)."""
    lines = output.splitlines()
    boxes = []
    for r, line in enumerate(lines):
        for match in re.finditer("┌", line):
            c = match.start()
            end = line.find("┐", c)
            if end < 0:
                continue
            content = []
            rr = r + 1
            while rr < len(lines) and not (len(lines[rr]) > c and lines[rr][c] == "└"):
                segment = lines[rr][c + 1:end].strip() if len(lines[rr]) > end else ""
                if segment and not set(segment) <= set("-│"):
                    content.append(segment.strip("│ "))
                rr += 1
            if content and content[0] != "Logical Plan" and not content[0].startswith("┌"):
                boxes.append(dict(row=r, col=c, name=content[0], params=content[1:], children=[]))
    rows = sorted({b["row"] for b in boxes})
    by_row = {row: sorted([b for b in boxes if b["row"] == row], key=lambda b: b["col"])
              for row in rows}
    for i, row in enumerate(rows[:-1]):
        current = by_row[row]
        for j, box in enumerate(current):
            limit = current[j + 1]["col"] if j + 1 < len(current) else float("inf")
            box["children"] = [b for b in by_row[rows[i + 1]] if box["col"] <= b["col"] < limit]
    return by_row[rows[0]][0] if rows else None


JOIN_OPERATORS = {"HASH_JOIN", "EXTEND", "CROSS_PRODUCT", "INTERSECT", "RECURSIVE_EXTEND"}


def describe_llm_placement(plan):
    """Where each FILTER on an llm() call sits: on a node scan, after a join or after an
    aggregate; plus whether it stops early under a LIMIT."""
    found = []

    def operators_below(box):
        result = set()
        for child in box["children"]:
            result.add(child["name"])
            result |= operators_below(child)
        return result

    def visit(box):
        text = " ".join(box["params"])
        if box["name"] == "FILTER" and "_LLM_CALL" in text:
            below = operators_below(box)
            if "AGGREGATE" in below:
                where = "agg"
            elif below & JOIN_OPERATORS:
                where = "join"
            else:
                where = "scan"
            if "stops after" in text:
                where += "+stop"
            found.append(where)
        for child in box["children"]:
            visit(child)

    if plan is not None:
        visit(plan)
    return ",".join(found) if found else "-"


def settings_script(config, args):
    lines = ["CALL llm_max_calls=200000;", "CALL llm_persistent_cache=false;"]
    if args.semi_mask == "off":
        lines.append("CALL enable_semi_mask=false;")
    lines += [f"CALL {setting};" for setting in config["settings"]]
    return lines


def run_one(args, query_name, config_name, rep):
    query, config = QUERIES[query_name], CONFIGS[config_name]
    binary = args.lbug_m1 if config["binary"] == "m1" else args.lbug
    cypher = query["cypher"].replace("MODEL", args.model)
    settings = settings_script(config, args)
    # Placement from the optimized logical plan: no model call.
    plan_output, _ = run_shell(binary, args.db, "\n".join(settings + [f"EXPLAIN LOGICAL {cypher};"]))
    placement = describe_llm_placement(parse_plan(plan_output))
    statements = settings + ["CALL llm_usage() RETURN calls;", cypher + ";",
                             "CALL llm_usage() RETURN *;"]
    output, wall = run_shell(binary, args.db, "\n".join(statements))
    blocks = split_statements(output, len(statements))
    record = dict(query=query_name, config=config_name, semi_mask=args.semi_mask, rep=rep,
                  model=args.model, placement=placement, wall_s=round(wall, 2))
    if blocks is None or "Error" in output:
        error = next((line for line in output.splitlines() if "Error" in line or "xception" in line),
                     "unexpected shell output")
        record.update(error=error)
        return record, [], [], output
    header, rows = parse_table(blocks[-2][0])
    usage_header, usage_rows = parse_table(blocks[-1][0])
    usage = dict(zip(usage_header, usage_rows[0]))
    record.update(rows=len(rows), exec_s=round(blocks[-2][1] / 1000, 2),
                  **{c: int(usage.get(c, 0)) for c in USAGE_COLUMNS})
    return record, header, rows, output


def cmd_run(args):
    os.makedirs(os.path.join(args.out, "raw"), exist_ok=True)
    queries = args.queries.split(",")
    configs = args.configs.split(",")
    runs_path = os.path.join(args.out, "runs.jsonl")
    done = set()
    if os.path.exists(runs_path):
        with open(runs_path) as f:
            for line in f:
                r = json.loads(line)
                if "error" not in r:
                    done.add((r["query"], r["config"], r["semi_mask"], r["rep"]))
    # Ground truth once per query, with the current binary (no model call).
    for query_name in queries:
        query = QUERIES[query_name]
        gold_path = os.path.join(args.out, f"gold_{query_name}.json")
        if query["universe"] is None or os.path.exists(gold_path):
            continue
        output, _ = run_shell(args.lbug, args.db, query["universe"] + ";")
        blocks = split_statements(output, 1)
        header, rows = parse_table(blocks[0][0])
        gold = {row[0]: (None if row[1] == "" else row[1] == "True") for row in rows}
        with open(gold_path, "w") as f:
            json.dump(gold, f)
    for rep in range(1, args.repeat + 1):
        for query_name in queries:
            for config_name in configs:
                key = (query_name, config_name, args.semi_mask, rep)
                if key in done:
                    continue
                record, header, rows, output = run_one(args, query_name, config_name, rep)
                name = f"{query_name}__{config_name}__semi-{args.semi_mask}__{rep}"
                with open(os.path.join(args.out, "raw", name + ".txt"), "w") as f:
                    f.write(output)
                with open(os.path.join(args.out, "raw", name + ".json"), "w") as f:
                    json.dump(dict(header=header, rows=rows), f)
                with open(runs_path, "a") as f:
                    f.write(json.dumps(record) + "\n")
                status = record.get("error") or (
                    f"rows={record['rows']} exec={record['exec_s']}s calls={record['calls']} "
                    f"in={record['input_rows']} llm={record['llm_rows']} "
                    f"tok={record['prompt_tokens']}+{record['completion_tokens']}")
                print(f"{name:32s} [{record['placement']}] {status}", flush=True)


def quality(query_name, header, rows, gold):
    """Precision / recall / F1 (select), precision (limit) or accuracy (project)."""
    kind = QUERIES[query_name]["kind"]
    if kind == "none" or gold is None:
        return {}
    if kind == "project":
        answered = correct = 0
        for row in rows:
            g = gold.get(row[0])
            if g is None or row[1] == "":
                continue
            answered += 1
            correct += (row[1] == "True") == g
        return dict(accuracy=correct / answered if answered else None, answered=answered)
    predicted = {row[0] for row in rows}
    labeled = {i for i, g in gold.items() if g is not None}
    positives = {i for i, g in gold.items() if g}
    tp = len(predicted & positives)
    fp = len((predicted & labeled) - positives)
    precision = tp / (tp + fp) if tp + fp else None
    if kind == "limit":
        return dict(precision=precision)
    recall = tp / len(positives) if positives else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision and recall else 0.0 if precision is not None else None)
    return dict(precision=precision, recall=recall, f1=f1)


def load_runs(out):
    runs = []
    with open(os.path.join(out, "runs.jsonl")) as f:
        for line in f:
            runs.append(json.loads(line))
    golds = {}
    for query_name in QUERIES:
        path = os.path.join(out, f"gold_{query_name}.json")
        if os.path.exists(path):
            with open(path) as f:
                golds[query_name] = json.load(f)
    for run in runs:
        if "error" in run:
            continue
        name = f"{run['query']}__{run['config']}__semi-{run['semi_mask']}__{run['rep']}"
        with open(os.path.join(out, "raw", name + ".json")) as f:
            result = json.load(f)
        run["ids"] = sorted({row[0] for row in result["rows"]})
        run.update(quality(run["query"], result["header"], result["rows"], golds.get(run["query"])))
    return runs


def fmt(value, digits=2):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def cmd_report(args):
    runs = [r for r in load_runs(args.out) if "error" not in r]
    errors = [r for r in load_runs(args.out) if "error" in r]
    queries = [q for q in QUERIES if any(r["query"] == q for r in runs)]
    configs = [c for c in CONFIGS if any(r["config"] == c for r in runs)]
    for semi in ["on", "off"]:
        subset = [r for r in runs if r["semi_mask"] == semi and r["rep"] == 1]
        if not subset:
            continue
        print(f"\n### semi-mask {semi}: calls / execution time (s) / quality / placement\n")
        used = [c for c in configs if any(r["config"] == c for r in subset)]
        print("| query | " + " | ".join(used) + " |")
        print("|---|" + "---|" * len(used))
        for q in queries:
            cells = []
            for c in used:
                run = next((r for r in subset if r["query"] == q and r["config"] == c), None)
                if run is None:
                    cells.append("")
                    continue
                q_value = run.get("f1", run.get("accuracy", run.get("precision")))
                cells.append(f"{fmt(run['calls'])} / {fmt(run['exec_s'], 1)} / "
                             f"{fmt(q_value)} / {run['placement']}")
            if any(cells):
                print(f"| {q} | " + " | ".join(cells) + " |")
    repeated = [r for r in runs if r["rep"] > 1]
    if repeated:
        print("\n### Run-to-run variation (same configuration)\n")
        print("| query | config | runs | calls | exec s | quality | Jaccard of answers vs run 1 |")
        print("|---|---|---|---|---|---|---|")
        for q in queries:
            for c in configs:
                same = sorted([r for r in runs if r["query"] == q and r["config"] == c
                               and r["semi_mask"] == "on"], key=lambda r: r["rep"])
                if len(same) < 2:
                    continue
                first = set(same[0]["ids"])
                jaccards = [len(first & set(r["ids"])) / len(first | set(r["ids"]))
                            if first | set(r["ids"]) else 1.0 for r in same[1:]]
                quals = [r.get("f1", r.get("accuracy", r.get("precision"))) for r in same]
                print(f"| {q} | {c} | {len(same)} | "
                      f"{min(r['calls'] for r in same)}–{max(r['calls'] for r in same)} | "
                      f"{min(r['exec_s'] for r in same):.1f}–{max(r['exec_s'] for r in same):.1f} | "
                      f"{fmt(min(x for x in quals if x is not None) if any(x is not None for x in quals) else None)}–"
                      f"{fmt(max(x for x in quals if x is not None) if any(x is not None for x in quals) else None)} | "
                      + ", ".join(f"{j:.2f}" for j in jaccards) + " |")
    if errors:
        print("\n### Errors\n")
        for r in errors:
            print(f"- {r['query']} {r['config']} semi-{r['semi_mask']} rep {r['rep']}: {r['error']}")
    if args.csv:
        columns = ["query", "config", "semi_mask", "rep", "placement", "rows", "exec_s", "wall_s",
                   *USAGE_COLUMNS, "precision", "recall", "f1", "accuracy"]
        with open(args.csv, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            for r in runs:
                writer.writerow([r.get(c, "") for c in columns])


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
    run.add_argument("--queries",
                     default=",".join(q for q in QUERIES if q.startswith("S")),
                     help="S* run on SemanticMovies, L* on LDBC SNB SF0.1, B* are the sweeps")
    run.add_argument("--configs", default="M1,R0,PD,PU,CO")
    run.add_argument("--semi-mask", choices=["on", "off"], default="on")
    run.add_argument("--repeat", type=int, default=1)
    report = sub.add_parser("report")
    report.add_argument("--out", required=True)
    report.add_argument("--csv", help="also write every run as a CSV file")
    args = parser.parse_args()
    if args.command == "run":
        if any(CONFIGS[c]["binary"] == "m1" for c in args.configs.split(",")) and not args.lbug_m1:
            sys.exit("--lbug-m1 is required for configuration M1")
        if args.model != "mock" and not (os.environ.get("OPENROUTER_API_KEY")
                                         or os.environ.get("LLM_API_KEY")):
            sys.exit("set OPENROUTER_API_KEY (or LLM_API_KEY) in the environment")
        cmd_run(args)
    else:
        cmd_report(args)


if __name__ == "__main__":
    main()
