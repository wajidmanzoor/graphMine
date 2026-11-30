#!/usr/bin/env python3
"""G4: graph-aware batching, an ablation (docs/llm_g4_design.md).

Every configuration runs the same query on a fresh copy of the database with the answer store off,
and records model calls, prompt tokens (as the provider reports them), request_chars (the rows and
shared values the requests carried), time and accuracy against a ground truth.

* reviews (SemanticMovies): reviews of movies with 8-15 reviews each, with the movie's plot as
  context; the rows arrive in the order of the review scan, the reviews of one movie scattered.
  "Given the plot, is the review negative?" against sentiment_gt.
* replies (LDBC SF0.1): the 701 candidate reply edges of the G3 step 1 measurement (both messages
  start with "About "), "do the two messages discuss a common subject?" against the label of
  docs/llm_g3_changes.md section 1.4. The rows arrive edge by edge, already near each other.
* circles (LDBC SF0.1): subgraph inputs (G1). For each person with 4-10 friends, the friends and
  the friendships among them as one subgraph, each friend with first name, last name and browser;
  "is there a friend who knows none of the other friends?", with the reasoning asked first
  (docs/llm_g1_changes.md). A person is in the circles of all their friends, so the subgraphs of a
  request can share node properties. Ground truth from the friendships.

Configurations: llm_batch_order arrival / sort / cluster, each with llm_shared_context off and on;
optionally a token budget (--tokens).

Usage:
    OPENROUTER_API_KEY=... python3 scripts/llm/eval_g4.py reviews --model gemini \\
        --lbug build/release/tools/shell/lbug --data ~/lbug_data/demo --out /tmp/g4
"""
import argparse
import json
import os
import shutil
import subprocess
import time


def run(args, db_file, name, settings, query):
    work = os.path.join(args.out, "work", name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    src = os.path.join(args.data, db_file)
    db = os.path.join(work, db_file)
    (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, db)
    script = (":mode csv\nCALL llm_persistent_cache=false;\nCALL llm_max_calls=100000;\n" +
              settings + "\nCALL llm_usage() RETURN count(*);\n" + query +
              "\nCALL llm_usage() RETURN calls, prompt_tokens, completion_tokens, "
              "request_chars;\n")
    start = time.time()
    p = subprocess.run([args.lbug, db, "-b"], input=script.encode(), capture_output=True,
                       env=os.environ)
    seconds = round(time.time() - start, 1)
    out = (p.stdout + p.stderr).decode("utf-8", "replace").replace("\x1b[6n", "")
    with open(os.path.join(args.out, f"{args.workload}-{name}-{args.model}.txt"), "w") as f:
        f.write(out)
    shutil.rmtree(work, ignore_errors=True)
    if "Error" in out:
        raise RuntimeError(f"{name}: {out[-800:]}")
    lines = out.splitlines()
    i = len(lines) - 1 - lines[::-1].index("calls,prompt_tokens,completion_tokens,request_chars")
    calls, tokens, completion, chars = (int(x) for x in lines[i + 1].split(","))
    return out, {"calls": calls, "prompt_tokens": tokens, "completion_tokens": completion,
                 "request_chars": chars, "seconds": seconds}


def rows(out, header):
    lines = out.splitlines()
    result = []
    for line in lines[lines.index(header) + 1:]:
        if line.startswith("("):
            break
        result.append(line.split(","))
    return result


def reviews(args):
    out, _ = run(args, "semantic_movies.lbdb", "ids", "",
                 "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.plot IS NOT NULL AND r.text IS NOT "
                 "NULL WITH m, count(r) AS n WHERE n >= 8 AND n <= 15 RETURN m.id ORDER BY m.id "
                 f"LIMIT {args.movies};")
    ids = "[" + ",".join(r[0] for r in rows(out, "m.id")) + "]"
    question = ("Given the plot of the movie {{m.plot}}, is the review {{r.text}} a negative "
                "review of the movie? {yes BOOLEAN}")
    query = (f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.id IN {ids} AND r.text IS NOT NULL "
             f"RETURN r.sentiment_gt = 'NEGATIVE' AS truth, llm('{args.model}', '{question}') AS "
             "answer;")
    return "semantic_movies.lbdb", query, "truth,answer"


def replies(args):
    about = "%s.content STARTS WITH 'About '"
    share = ("(%s.content CONTAINS split_part(%s.content, ',', 1) OR "
             "%s.content CONTAINS split_part(%s.content, ',', 1))")
    question = ("Do the reply {{b.content}} and the message it replies to, {{a.content}}, "
                "discuss a common subject? {yes BOOLEAN}")
    query = ("MATCH (c:Comment)-[:replyOf_Comment*3..3]->(:Comment) WHERE " + about % "c" +
             " WITH DISTINCT c ORDER BY c.id LIMIT 300 "
             "MATCH (c)-[:replyOf_Comment*0..3]->(b:Comment)-[e:replyOf_Comment]->(a:Comment) "
             f"WHERE {about % 'a'} AND {about % 'b'} WITH DISTINCT a, b RETURN " +
             share % ("a", "b", "b", "a") + f" AS truth, llm('{args.model}', '{question}') AS "
             "answer;")
    return "ldbc.lbdb", query, "truth,answer"


def circles(args):
    persons = ("MATCH (p:Person)-[:knows]-(f:Person) WITH p, count(DISTINCT f) AS k "
               "WHERE k >= 4 AND k <= 10 ")
    out, _ = run(args, "ldbc.lbdb", "truth", "",
                 persons + "MATCH (p)-[:knows]-(f:Person) RETURN DISTINCT p.id AS p, f.id AS f;\n" +
                 persons + "MATCH (p)-[:knows]-(a:Person)-[e:knows]->(b:Person)-[:knows]-(p) "
                 "RETURN DISTINCT p.id AS q, a.id AS a, b.id AS b;")
    friends, linked = {}, {}
    for person, friend in rows(out, "p,f"):
        friends.setdefault(person, set()).add(friend)
    for person, a, b in rows(out, "q,a,b"):
        linked.setdefault(person, set()).update((a, b))
    # Whether some friend has no friendship with another friend of the person.
    truth = {person: bool(nodes - linked.get(person, set())) for person, nodes in friends.items()}
    question = ("Here are the friends of one person and the friendships among them, as a graph: "
                "{{g {.firstName, .lastName, .browserUsed}}}. Before answering, reason step by "
                "step about the friendships in {steps STRING}. Is there a friend who has no "
                "friendship with any of the other friends listed? {yes BOOLEAN}")
    query = (persons + "MATCH (p)-[:knows]-(f:Person) "
             "WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids "
             "OPTIONAL MATCH (a:Person)-[e:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids "
             "WITH p, fs, collect(e) AS ks0 WITH p, fs, coalesce(ks0, []) AS ks "
             f"WITH p, subgraph(fs, ks) AS g WITH p, llm('{args.model}', '{question}') AS a "
             "RETURN p.id AS person, a.yes AS answer;")

    def score(answers):
        return sum(str(truth[person]) == answer for person, answer in answers) / max(1, len(truth))

    return "ldbc.lbdb", query, "person,answer", score


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workload", choices=["reviews", "replies", "circles"])
    parser.add_argument("--model", default="mock")
    parser.add_argument("--lbug", default="build/release/tools/shell/lbug")
    parser.add_argument("--data", default=os.path.expanduser("~/lbug_data/demo"))
    parser.add_argument("--out", default="/tmp/g4")
    parser.add_argument("--movies", type=int, default=40, help="reviews: movies")
    parser.add_argument("--tokens", type=int, default=0,
                        help="also run cluster + shared context with this llm_batch_tokens "
                             "(and llm_batch_size 64)")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    workload = {"reviews": reviews, "replies": replies, "circles": circles}[args.workload](args)
    db_file, query, header = workload[:3]
    # By default the rows are (truth, answer).
    score = workload[3] if len(workload) > 3 else lambda answers: (
        sum(t == a for t, a in answers) / max(1, len(answers)))
    configs = [(f"{order}-{'shared' if shared else 'plain'}",
                f"CALL llm_batch_order='{order}';\nCALL llm_shared_context={str(shared).lower()};")
               for order in ("arrival", "sort", "cluster") for shared in (False, True)]
    if args.tokens > 0:
        configs.append((f"cluster-shared-{args.tokens}tokens",
                        "CALL llm_batch_order='cluster';\nCALL llm_shared_context=true;\n"
                        f"CALL llm_batch_size=64;\nCALL llm_batch_tokens={args.tokens};"))
    results = {}
    for name, settings in configs:
        out, result = run(args, db_file, name, settings, query)
        answers = rows(out, header)
        result["rows"] = len(answers)
        result["answered"] = sum(a != "" for _, a in answers)
        result["accuracy"] = round(score(answers), 3)
        results[name] = result
        print(name, json.dumps(result), flush=True)
    with open(os.path.join(args.out, f"{args.workload}-{args.model}.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
