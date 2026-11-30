#!/usr/bin/env python3
"""G1: subgraphs as model inputs (docs/llm_g1_design.md).

On LDBC SNB SF0.1, the 384 persons with 4 to 10 friends; each person's friends and the knows
relationships among them. Two questions whose answers follow from the graph:

* isolated: is there a friend who knows none of the other friends (a node of degree 0 in the
  induced subgraph)?
* connected: are the friends connected into one group by the friendships among them?

Three ways to give the model a neighborhood:

* subgraph: subgraph(friends, knows among them), each friend with its first name only;
* lists: the friends' first names and the knows relationships as two inputs (before G1: the
  relationships carry no endpoints);
* names: the friends' first names only.

Diagnostic inputs (--inputs), to tell the format from the model's reading of it:

* <input>_steps (e.g. subgraph_steps, lists_steps): that input, with an output in which the model
  reasons before it answers;
* adjacency: built in Cypher without subgraph(): each friend's first name with the first names of
  the other friends they know (no references to resolve).

Also measured, with mock:echo (no model calls): the length of a neighborhood written as a subgraph
and as the list of its friends plus the list of the paths along its friendships.

Measured runs keep no answers across statements (llm_persistent_cache = false). By default
several neighborhoods share a call (llm_batch_size); --batch-size 1 asks about each on its own.

Usage:
    python3 scripts/llm/eval_g1.py --lbug build/release/tools/shell/lbug \\
        --db ~/lbug_data/m2f/ldbc.lbdb --out ~/lbug_data/m2f/results/g1
"""

import argparse
import json
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
import batch_context_experiment as bce  # noqa: E402  (shared shell helpers)

MODEL = "google/gemini-2.5-flash"  # --model mock checks the script without model calls
USAGE = ("CALL llm_usage() RETURN calls, input_rows, llm_rows, prompt_tokens, "
         "completion_tokens;")
PERSONS = ("MATCH (p:Person)-[:knows]-(f:Person) WITH p, count(DISTINCT f) AS k "
           "WHERE k >= 4 AND k <= 10 ")
NEIGHBORHOOD = (PERSONS +
                "MATCH (p)-[:knows]-(f:Person) "
                "WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids "
                "OPTIONAL MATCH (a:Person)-[e:knows]->(b:Person) "
                "WHERE id(a) IN ids AND id(b) IN ids "
                # Without the coalesce, a person whose friends share no knows would get no answer
                # in the lists inputs (an input that is NULL is not sent).
                "WITH p, fs, collect(e) AS ks0 WITH p, fs, coalesce(ks0, []) AS ks ")
QUESTIONS = {
    "isolated": "Is there a friend who has no friendship with any of the other friends listed? "
                "{yes BOOLEAN}",
    "connected": "Are all of these friends connected into one group through the friendships "
                 "among them, so that each friend can be reached from every other friend? "
                 "{yes BOOLEAN}",
}
# A friend who knows none of the others gets knows = NULL, as measured in docs/llm_g1_changes.md
# (coalesce(knows, []) before the next collect was a binder error until the G1 binder fix).
ADJACENCY = (PERSONS +
             "MATCH (p)-[:knows]-(f:Person) OPTIONAL MATCH (p)-[:knows]-(o:Person)-[:knows]-(f) "
             "WITH p, f, collect(DISTINCT o.firstName) AS knows "
             "WITH p, collect({name: f.firstName, knows: knows}) AS friends ")
SUBGRAPH_INTRO = ("Here are the friends of one person and the friendships among them, as a graph: "
                  "{{g {.firstName}}}.")
INPUTS = {  # name: (query up to the call, intro of the prompt)
    "subgraph": (NEIGHBORHOOD + "WITH p, subgraph(fs, ks) AS g ", SUBGRAPH_INTRO),
    "lists": (NEIGHBORHOOD + "WITH p, list_transform(fs, x -> x.firstName) AS names, ks ",
              "Here are the friends of one person: {{names}}. Here are the friendships among "
              "them: {{ks}}."),
    "names": (NEIGHBORHOOD + "WITH p, list_transform(fs, x -> x.firstName) AS names ",
              "Here are the friends of one person: {{names}}."),
    "adjacency": (ADJACENCY, "Here are the friends of one person; for each friend, the other "
                  "friends of that person whom they know: {{friends}}."),
}
MAIN_INPUTS = "subgraph,lists,names"
STEPS = " Before answering, reason step by step about the friendships in {steps STRING}."


def shell(args, script):
    script = ("CALL llm_max_calls=100000;\nCALL llm_threads=16;\n"
              "CALL llm_persistent_cache=false;\n" +
              (f"CALL llm_batch_size={args.batch_size};\n" if args.batch_size else "") + script)
    for attempt in range(4):
        output, wall = bce.run_shell(args.lbug, args.db, script)
        if "HTTP 429" not in output or attempt == 3:
            break
        time.sleep(120)
    if "Error" in output:
        raise RuntimeError(output[-3000:])
    return bce.parse_tables(output), round(wall, 1)


def truth(args):
    """{person: (isolated, connected)} from the friends and the knows among them."""
    tables, _ = shell(args, PERSONS + "MATCH (p)-[:knows]-(f:Person) RETURN DISTINCT p.id, f.id;\n" +
                      PERSONS + "MATCH (p)-[:knows]-(a:Person)-[e:knows]->(b:Person)-[:knows]-(p) "
                      "RETURN DISTINCT p.id, a.id, b.id;\n")
    friends, edges = defaultdict(set), defaultdict(list)
    for person, friend in tables[0][1:]:
        friends[person].add(friend)
    for person, a, b in tables[1][1:]:
        edges[person].append((a, b))
    result = {}
    for person, nodes in friends.items():
        neighbors = defaultdict(set)
        for a, b in edges[person]:
            neighbors[a].add(b)
            neighbors[b].add(a)
        start = next(iter(nodes))
        seen, stack = {start}, [start]
        while stack:
            for n in neighbors[stack.pop()] - seen:
                seen.add(n)
                stack.append(n)
        result[person] = (any(not neighbors[n] for n in nodes), seen == nodes)
    return result


def quality(answers, gold):
    tp = sum(1 for k, v in answers.items() if v and gold[k])
    fp = sum(1 for k, v in answers.items() if v and not gold[k])
    fn = sum(1 for k, v in answers.items() if not v and gold[k])
    correct = sum(1 for k, v in answers.items() if v == gold[k])
    return {"answered": len(answers), "accuracy": round(correct / len(gold), 3),
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "positives": sum(gold.values())}


def run_question(args, question, inputs, gold):
    steps = inputs.endswith("_steps")
    prefix, intro = INPUTS[inputs.removesuffix("_steps")]
    call = f"llm('{args.model}', '{intro}{STEPS if steps else ''} {QUESTIONS[question]}')"
    query = prefix + (f"WITH p, {call} AS a RETURN p.id, a.yes;\n" if steps else
                      f"RETURN p.id, {call} AS yes;\n")
    tables, wall = shell(args, "CALL llm_usage() RETURN calls;\n" + query + USAGE)
    answers = {row[0]: row[1] == "True" for row in tables[1][1:] if row[1] in ("True", "False")}
    usage = dict(zip(tables[2][0], (int(v) for v in tables[2][1])))
    return {"question": question, "inputs": inputs, "usage": usage, "wall_s": wall,
            **quality(answers, gold)}


def sizes(args):
    """Characters of each neighborhood as a subgraph and as friends + friendship paths."""
    query = (PERSONS +
             "MATCH (p)-[:knows]-(f:Person) "
             "WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids "
             "OPTIONAL MATCH q = (a:Person)-[e:knows]->(b:Person) "
             "WHERE id(a) IN ids AND id(b) IN ids "
             "WITH p, fs, collect(e) AS ks, collect(q) AS qs "
             "WITH p, fs, qs, subgraph(fs, ks) AS g "
             "RETURN p.id, size(llm('mock:echo', '{{g}} {s STRING}')), "
             "size(llm('mock:echo', '{{fs}} {s STRING}')), "
             "coalesce(size(llm('mock:echo', '{{qs}} {s STRING}')), 0);\n")
    tables, _ = shell(args, query)
    rows = [[int(v) for v in row[1:]] for row in tables[0][1:]]
    subgraph = sum(r[0] for r in rows)
    paths = sum(r[1] + r[2] for r in rows)
    return {"neighborhoods": len(rows), "subgraph_chars": subgraph, "paths_chars": paths,
            "ratio": round(paths / subgraph, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--batch-size", type=int, help="rows per call (default: the setting's)")
    parser.add_argument("--inputs", default=MAIN_INPUTS,
                        help=f"of {','.join(INPUTS)}, each also with _steps")
    parser.add_argument("--questions", default=",".join(QUESTIONS))
    args = parser.parse_args()
    for name in ("lbug", "db", "out"):
        setattr(args, name, os.path.expanduser(getattr(args, name)))
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, f"results_{int(time.time())}.json")
    gold = truth(args)
    results = {"model": args.model, "batch_size": args.batch_size, "persons": len(gold),
               "positives": {"isolated": sum(v[0] for v in gold.values()),
                             "connected": sum(v[1] for v in gold.values())},
               "sizes": sizes(args), "runs": []}
    print(json.dumps({k: results[k] for k in ("persons", "positives", "sizes")}), flush=True)
    for repeat in range(args.repeats):
        for question in args.questions.split(","):
            q = list(QUESTIONS).index(question)
            question_gold = {k: v[q] for k, v in gold.items()}
            for inputs in args.inputs.split(","):
                record = {"repeat": repeat, **run_question(args, question, inputs, question_gold)}
                results["runs"].append(record)
                print(json.dumps(record), flush=True)
                with open(out_path, "w") as f:
                    json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
