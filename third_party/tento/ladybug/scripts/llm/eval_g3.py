#!/usr/bin/env python3
"""G3: predicates of a recursive pattern that see more than the current edge (docs/llm_g3_design.md).

Each experiment runs, on a fresh copy of the database, the ground truth (the same recursive
pattern with a traditional predicate), the G3 form with a semantic predicate, and the form one had
to write before G3 (one fixed-length pattern per path length, joined with UNION ALL). It records
model calls, inputs and the returned rows, and compares the rows with the ground truth.

* step1 (LDBC SF0.1, ldbc.lbdb): from 300 comments, follow replyOf_Comment up 1-4 hops while the
  reply and the message it replies to discuss a common subject: start_node(e) / end_node(e) read
  both messages. Ground truth: one message's first "About X" topic appears in the other. Also
  judges every candidate edge once on its own, for the edge-level accuracy.
* step2 (OpenFlights, flights.lbdb): 2-3 flights from one airport, no flight landing in the
  country the previous flight left from: previous(r). Ground truth: gt_country.
* step3 (LDBC SF0.1): CALL semantic_traverse from 100 posts down their reply threads (messages
  starting with "About "), the state being the number of subject changes so far, dropped at 2.
  Ground truth: the same search in Python over the step1 label. Compared with judging every
  candidate edge once (the step1 question) and counting in the application, and with the same
  state written in the MATCH pattern, (e, n | STATE s = llm(...) INITIAL '0' WHERE s <> '2')
  (step 4, the g3_match row).

Usage:
    OPENROUTER_API_KEY=... python3 scripts/llm/eval_g3.py step1 --model gemini \\
        --lbug build/release/tools/shell/lbug --data ~/lbug_data/demo --out /tmp/g3
    python3 scripts/llm/eval_g3.py step2 --model gemini --source ANC ...
    python3 scripts/llm/eval_g3.py step3 --model gemini --posts 100 ...
"""
import argparse
import json
import os
import shutil
import subprocess
import time


def run(args, db_file, name, script):
    """Runs a script on a fresh copy of the database; returns the output and the seconds taken."""
    work = os.path.join(args.out, "work", name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    db = os.path.join(work, db_file)
    shutil.copy(os.path.join(args.data, db_file), db)
    full = (":mode csv\nCALL llm_persistent_cache=false;\nCALL llm_max_calls=100000;\n" + script +
            "\nCALL llm_usage() RETURN calls, input_rows;\n")
    start = time.time()
    p = subprocess.run([args.lbug, db, "-b"], input=full.encode(), capture_output=True,
                       env=os.environ)
    out = (p.stdout + p.stderr).decode("utf-8", "replace").replace("\x1b[6n", "")
    with open(os.path.join(args.out, f"{args.experiment}-{name}-{args.model}.txt"), "w") as f:
        f.write(out)
    shutil.rmtree(work, ignore_errors=True)
    if "Error" in out:
        raise RuntimeError(f"{name}: {out[-800:]}")
    return out, round(time.time() - start, 1)


def rows(out, header):
    lines = out.splitlines()
    result = []
    for line in lines[lines.index(header) + 1:]:
        if line.startswith("("):
            break
        result.append(line)
    return result


def usage(out):
    lines = out.splitlines()
    i = len(lines) - 1 - lines[::-1].index("calls,input_rows")
    calls, inputs = lines[i + 1].split(",")
    return int(calls), int(inputs)


def compare(results, truth):
    for name, r in results.items():
        if name == truth or "rows" not in r:
            continue
        got, gt = set(r["rows"]), set(results[truth]["rows"])
        tp = len(got & gt)
        r["precision"] = round(tp / max(1, len(got)), 3)
        r["recall"] = round(tp / max(1, len(gt)), 3)


def step1(args):
    out, _ = run(args, "ldbc.lbdb", "ids",
                 "MATCH (c:Comment)-[:replyOf_Comment*3..3]->(:Comment) WHERE c.content STARTS WITH "
                 f"'About ' WITH DISTINCT c ORDER BY c.id LIMIT {args.starts} RETURN c.id;")
    ids = "[" + ",".join(rows(out, "c.id")) + "]"
    about = "start_node(e).content STARTS WITH 'About ' AND end_node(e).content STARTS WITH 'About '"
    question = ("Do the reply {{%s}} and the message it replies to, {{%s}}, discuss a common "
                "subject? {yes BOOLEAN}")
    share = "(%s CONTAINS split_part(%s, ',', 1) OR %s CONTAINS split_part(%s, ',', 1))"
    ret = "RETURN c.id, x.id, length(r);"
    pattern = "MATCH (c:Comment)-[r:replyOf_Comment* 1..4 (e, n | WHERE {} AND {})]->(x:Comment) " \
              f"WHERE c.id IN {ids} {ret}"
    queries = {
        "truth": pattern.format(about, share % ("end_node(e).content", "start_node(e).content",
                                                "start_node(e).content", "end_node(e).content")),
        "g3": pattern.format(about, f"llm('{args.model}', '" +
                             question % ("start_node(e).content", "end_node(e).content") + "')"),
        "edges": ("MATCH (c:Comment)-[:replyOf_Comment*0..3]->(a:Comment)-[e:replyOf_Comment]->"
                  f"(b:Comment) WHERE c.id IN {ids} AND a.content STARTS WITH 'About ' AND "
                  "b.content STARTS WITH 'About ' WITH DISTINCT a, b RETURN a.id, b.id, " +
                  share % ("b.content", "a.content", "a.content", "b.content") + " AS truth, " +
                  f"llm('{args.model}', '" + question % ("a.content", "b.content") +
                  "') AS answer;"),
    }

    def hop(k):
        v = ["c"] + [f"m{i}" for i in range(1, k)] + ["x"]
        pat = "(c:Comment)" + "".join(f"-[:replyOf_Comment]->({x}:Comment)" for x in v[1:])
        conds = [f"{a}.content STARTS WITH 'About ' AND {b}.content STARTS WITH 'About ' AND "
                 f"llm('{args.model}', '" + question % (a + ".content", b + ".content") + "')"
                 for a, b in zip(v, v[1:])]
        return f"MATCH {pat} WHERE c.id IN {ids} AND " + " AND ".join(conds) + \
            f" RETURN c.id, x.id, {k} AS len"

    queries["before_g3"] = " UNION ALL ".join(hop(k) for k in range(1, 5)) + ";"
    headers = {"truth": "c.id,x.id,r._LENGTH", "g3": "c.id,x.id,r._LENGTH",
               "edges": "a.id,b.id,truth,answer", "before_g3": "c.id,x.id,len"}
    results = {}
    for name, query in queries.items():
        out, seconds = run(args, "ldbc.lbdb", name, query)
        calls, inputs = usage(out)
        results[name] = {"rows": rows(out, headers[name]), "calls": calls, "inputs": inputs,
                         "seconds": seconds}
    edges = [line.split(",") for line in results["edges"].pop("rows")]
    agree = sum(t.lower() == a.lower() for _, _, t, a in edges)
    results["edges"]["accuracy"] = round(agree / max(1, len(edges)), 3)
    results["edges"]["false_yes"] = sum(t == "False" and a == "True" for _, _, t, a in edges)
    results["edges"]["false_no"] = sum(t == "True" and a == "False" for _, _, t, a in edges)
    return results


def step2(args):
    question = ("A traveller flies from the airport with IATA code {{%s}} to {{%s}}, then on to "
                "{{%s}}. Is the last airport in a different country from the first one? "
                "{yes BOOLEAN}")
    ret = "RETURN list_concat(list_concat([s.code], list_transform(nodes(f), x -> x.code)), " \
          "[t.code]) AS route;"
    pattern = "MATCH (s:Airport)-[f:FLIGHT* 2..3 (r, n | WHERE {})]->(t:Airport) " \
              f"WHERE s.code = '{args.source}' {ret}"

    def fixed(k):
        v = ["s"] + [f"m{i}" for i in range(1, k)] + ["t"]
        pat = "(s:Airport)" + "".join(f"-[:FLIGHT]->({x}:Airport)" for x in v[1:])
        conds = [f"llm('{args.model}', '" + question % (a + ".code", b + ".code", c + ".code") +
                 "')" for a, b, c in zip(v, v[1:], v[2:])]
        return f"MATCH {pat} WHERE s.code = '{args.source}' AND " + " AND ".join(conds) + \
            " RETURN [" + ", ".join(x + ".code" for x in v) + "] AS route"

    queries = {
        "truth": pattern.format("end_node(r).gt_country <> start_node(previous(r)).gt_country"),
        "g3": pattern.format(f"llm('{args.model}', '" + question % (
            "start_node(previous(r)).code", "end_node(previous(r)).code", "end_node(r).code") +
            "')"),
        "before_g3": fixed(2) + " UNION ALL " + fixed(3) + ";",
    }
    results = {}
    for name, query in queries.items():
        out, seconds = run(args, "flights.lbdb", name, query)
        calls, inputs = usage(out)
        results[name] = {"rows": rows(out, "route"), "calls": calls, "inputs": inputs,
                         "seconds": seconds}
    return results


def step3(args, depth=4):
    about = "%s.content STARTS WITH 'About '"
    share = ("(%s.content CONTAINS split_part(%s.content, ',', 1) OR "
             "%s.content CONTAINS split_part(%s.content, ',', 1))")
    out, _ = run(args, "ldbc.lbdb", "ids",
                 "MATCH (p:Post)<-[:replyOf_Post]-(c:Comment)<-[:replyOf_Comment*2..2]-"
                 f"(d:Comment) WHERE {about % 'p'} AND {about % 'c'} AND {about % 'd'} "
                 f"WITH DISTINCT p ORDER BY p.id LIMIT {args.posts} RETURN p.id;")
    ids = rows(out, "p.id")
    idl = "[" + ",".join(ids) + "]"
    # The candidate edges (parent, reply) below the posts, with a value per edge.
    def edges(value):
        return (f"MATCH (p:Post)<-[:replyOf_Post]-(c:Comment) WHERE p.id IN {idl} AND "
                f"{about % 'p'} AND {about % 'c'} RETURN p.id AS a, c.id AS b, "
                f"{value('p', 'c')} AS v;\n"
                f"MATCH (p:Post)<-[:replyOf_Post]-(:Comment)<-[:replyOf_Comment*0..{depth - 2}]-"
                f"(a:Comment)<-[:replyOf_Comment]-(b:Comment) WHERE p.id IN {idl} AND "
                f"{about % 'a'} AND {about % 'b'} WITH DISTINCT a, b RETURN a.id AS a, "
                f"b.id AS b, {value('a', 'b')} AS v;")

    def edge_values(out):
        result = {}
        for part in out.split("a,b,v")[1:]:
            for line in part.splitlines()[1:]:
                if line.startswith("("):
                    break
                a, b, v = line.split(",")
                result[(a, b)] = v == "True"
        return result

    out, _ = run(args, "ldbc.lbdb", "edges", edges(lambda a, b: share % (a, b, b, a)))
    truth = edge_values(out)
    children = {}
    for a, b in truth:
        children.setdefault(a, []).append(b)

    def search(label):
        result, seen, frontier = set(), set(), [(s, s, 0) for s in ids]
        for _ in range(depth):
            following = []
            for source, node, count in frontier:
                for child in sorted(children.get(node, [])):
                    c = count + (0 if label[(node, child)] else 1)
                    if c > 1 or (source, child, c) in seen:
                        continue
                    seen.add((source, child, c))
                    result.add(",".join([source, child, str(c)]))
                    following.append((source, child, c))
            frontier = following
        return sorted(result)

    results = {"truth": {"rows": search(truth), "calls": 0, "inputs": 0, "seconds": 0}}
    prompt = ("We follow a forum thread from a post down through its replies and count how many "
              "times the subject changes. Changes so far: {{state}}. Message: "
              "{{end_node(rel).content}} Reply to it: {{start_node(rel).content}} If the reply "
              "and the message discuss no subject in common, the subject changes once more. "
              "Give the new count as {state STRING} (just the number).")
    query = ("CALL project_graph('T', {'Post': 'n.content STARTS WITH \"About \"', 'Comment': "
             "'n.content STARTS WITH \"About \"'}, ['replyOf_Comment', 'replyOf_Post']);\n"
             f"CALL semantic_traverse('T', {idl}, '{args.model}', '{prompt}', "
             f"source_table := 'Post', direction := 'bwd', max_depth := {depth}, width := 4, "
             "initial_state := '0', drop_states := ['2']) RETURN source.id, node.id, state;")
    out, seconds = run(args, "ldbc.lbdb", "g3", query)
    calls, inputs = usage(out)
    results["g3"] = {"rows": [line.replace('"', "") for line in
                              rows(out, "source.id,node.id,state")],
                     "calls": calls, "inputs": inputs, "seconds": seconds}
    # Step 4: the same state in the MATCH pattern. The thread below a post is a tree, so there is
    # one path, and one row, per message reached.
    # The variables are named as in semantic_traverse, so that the model gets the same prompt.
    about_edge = ("start_node(rel).content STARTS WITH \"About \" AND "
                  "end_node(rel).content STARTS WITH \"About \"")
    query = (f"MATCH (p:Post)<-[r:replyOf_Post|:replyOf_Comment* 1..{depth} (rel, node | STATE "
             f"state = llm('{args.model}', '{prompt}') INITIAL '0' WHERE state <> '2' AND "
             f"{about_edge})]-(c:Comment) WHERE p.id IN {idl} RETURN p.id, c.id, state;")
    out, seconds = run(args, "ldbc.lbdb", "g3_match", query)
    calls, inputs = usage(out)
    results["g3_match"] = {"rows": [line.replace('"', "") for line in
                                    rows(out, "p.id,c.id,state")],
                           "calls": calls, "inputs": inputs, "seconds": seconds}
    question = ("Do the reply {{%s.content}} and the message it replies to, {{%s.content}}, "
                "discuss a common subject? {yes BOOLEAN}")
    out, seconds = run(args, "ldbc.lbdb", "edgewise",
                       edges(lambda a, b: f"llm('{args.model}', '" + question % (b, a) + "')"))
    calls, inputs = usage(out)
    answers = edge_values(out)
    label = {k: answers.get(k, False) for k in truth}
    results["edgewise"] = {"rows": search(label), "calls": calls, "inputs": inputs,
                           "seconds": seconds,
                           "edge_accuracy": round(sum(label[k] == truth[k] for k in truth) /
                                                  max(1, len(truth)), 3)}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("experiment", choices=["step1", "step2", "step3"])
    parser.add_argument("--model", default="mock")
    parser.add_argument("--lbug", default="build/release/tools/shell/lbug")
    parser.add_argument("--data", default=os.path.expanduser("~/lbug_data/demo"))
    parser.add_argument("--out", default="/tmp/g3")
    parser.add_argument("--starts", type=int, default=300, help="step1: start comments")
    parser.add_argument("--source", default="ANC", help="step2: departure airport")
    parser.add_argument("--posts", type=int, default=100, help="step3: posts to start from")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    results = {"step1": step1, "step2": step2, "step3": step3}[args.experiment](args)
    compare(results, "truth")
    summary = {name: {k: v for k, v in r.items() if k != "rows"} |
               ({"rows": len(r["rows"])} if "rows" in r else {}) for name, r in results.items()}
    print(json.dumps(summary, indent=1))
    with open(os.path.join(args.out, f"{args.experiment}-{args.model}.json"), "w") as f:
        json.dump(summary, f, indent=1)


if __name__ == "__main__":
    main()
