#!/usr/bin/env python3
"""Writes the ground truth of W15 (export/ldbc_w15_truth.csv): for each of its 100 start posts,
every reply path of one to four replies on which all messages start with "About ", with the number
of subject changes along it, as long as the count stays below 2 (W15 drops a path when it reaches
2). A reply keeps the subject when one of the two messages contains the other's first clause (up to
the first comma, "About X ..."), the rule of the G3 evaluation (scripts/llm/eval_g3.py, step1).

Usage (on a copy of the database):
    python3 scripts/paper/export_w15_truth.py <ldbc.lbdb copy> ~/lbug_data/paper_eval/export/ldbc_w15_truth.csv
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "python_api", "build"))
sys.path.insert(0, HERE)
import ladybug  # noqa: E402
from workload import W15_POSTS  # noqa: E402


def same_subject(a, b):
    return b.find(a.split(",")[0]) >= 0 or a.find(b.split(",")[0]) >= 0


def main():
    db, out = sys.argv[1:3]
    conn = ladybug.Connection(ladybug.Database(db))
    q = lambda s, p=None: conn.execute(s, p or {}).get_all()
    posts = [r[0] for r in q(W15_POSTS)]
    content = {i: c for i, c in q("MATCH (p:Post) WHERE p.id IN $ids RETURN p.id, p.content",
                                  {"ids": posts})}
    replies = {}  # message id -> the comments that reply to it
    level = q("MATCH (c:Comment)-[:replyOf_Post]->(p:Post) WHERE p.id IN $ids "
              "RETURN p.id, c.id, c.content", {"ids": posts})
    for _ in range(4):
        for parent, child, text in level:
            replies.setdefault(parent, []).append(child)
            content[child] = text
        frontier = [child for _, child, _ in level]
        level = q("MATCH (c:Comment)-[:replyOf_Comment]->(d:Comment) WHERE d.id IN $ids "
                  "RETURN d.id, c.id, c.content", {"ids": frontier}) if frontier else []
    rows = []

    def walk(post, message, state, depth):
        for reply in replies.get(message, []):
            a, b = content[message] or "", content[reply] or ""
            if not (a.startswith("About ") and b.startswith("About ")):
                continue
            s = state + (0 if same_subject(a, b) else 1)
            if s >= 2:
                continue
            rows.append((post, reply, s))
            if depth < 4:
                walk(post, reply, s, depth + 1)

    for p in posts:
        walk(p, p, 0, 1)
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["post", "comment", "state"])
        w.writerows(rows)
    print(f"{len(posts)} posts, {len(rows)} paths -> {out}")


if __name__ == "__main__":
    main()
