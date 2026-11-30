#!/usr/bin/env python3
"""Convert the iPDB SemanticMovies CSVs into a Ladybug graph.

Graph schema (columns ending in _gt are ground-truth labels used only for evaluation and must
never be passed to the model):

    Movie(id, title, runtime, plot, genre_gt, lang_gt)
    Person(id, name, gender)
    Review(id, text, critic, top_critic, created_on, sentiment_gt)
    (Person)-[:WORKED_ON {role, note}]->(Movie)   MANY_MANY
    (Review)-[:REVIEWS]->(Movie)            MANY_ONE

Usage:
    python3 scripts/llm/load_semantic_movies.py \
        --source ../ipdb/benchmark/semantic_benchmark/data --out /tmp/semantic_movies \
        [--lbug build/release/tools/shell/lbug --db /tmp/semantic_movies.lbdb]

Without --lbug the script only writes the CSVs and load.cypher into --out.
"""

import argparse
import csv
import os
import subprocess
import sys

csv.field_size_limit(sys.maxsize)

PLOT_INFO_TYPE = "plot"


def clean(text):
    """Keep every CSV record on one line so Ladybug's parallel CSV reader can split files."""
    return " ".join((text or "").split())


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        count = 0
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, help="directory with the iPDB SemanticMovies CSVs")
    parser.add_argument("--out", required=True, help="directory for the generated CSVs and load.cypher")
    parser.add_argument("--lbug", help="path to the lbug shell binary; if set, the graph is loaded")
    parser.add_argument("--db", help="database path used with --lbug")
    args = parser.parse_args()
    if args.lbug and not args.db:
        parser.error("--db is required with --lbug")

    src = os.path.abspath(args.source)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    # Movies, with the first plot summary of each movie.
    info_types = {r["id"]: r["info"] for r in read_rows(os.path.join(src, "info_type.csv"))}
    plot_type_ids = {k for k, v in info_types.items() if v == PLOT_INFO_TYPE}
    plots = {}
    for r in read_rows(os.path.join(src, "movie_info.csv")):
        if r["info_type_id"] in plot_type_ids and r["movie_id"] not in plots:
            plots[r["movie_id"]] = clean(r["info"])

    movie_ids = set()

    def movies():
        for r in read_rows(os.path.join(src, "movie.csv")):
            if r["id"] in movie_ids:  # the source file repeats a few movie ids
                continue
            movie_ids.add(r["id"])
            yield [r["id"], clean(r["title"]), r["runtime_mins"] or "", plots.get(r["id"], ""),
                   clean(r["genre"]), clean(r["lang"])]

    n_movies = write_csv(os.path.join(out, "movie.csv"),
                         ["id", "title", "runtime", "plot", "genre_gt", "lang_gt"], movies())

    # Cast edges, keeping only people and movies that exist.
    roles = {r["id"]: r["role"] for r in read_rows(os.path.join(src, "role_type.csv"))}
    cast_rows = []
    person_ids = set()
    for r in read_rows(os.path.join(src, "cast_info.csv")):
        if r["movie_id"] in movie_ids:
            cast_rows.append([r["person_id"], r["movie_id"], roles.get(r["role_id"], ""), clean(r["note"])])
            person_ids.add(r["person_id"])

    def people():
        for r in read_rows(os.path.join(src, "name.csv")):
            if r["id"] in person_ids:
                yield [r["id"], clean(r["name"]), r["gender"] or ""]

    known_people = set()

    def unique_people():
        for row in people():
            if row[0] not in known_people:
                known_people.add(row[0])
                yield row

    n_people = write_csv(os.path.join(out, "person.csv"), ["id", "name", "gender"], unique_people())
    n_cast = write_csv(os.path.join(out, "worked_on.csv"), ["from", "to", "role", "note"],
                       (row for row in cast_rows if row[0] in known_people))

    # Reviews and their movie edges; review_id is the primary key.
    review_rows, review_edges, seen = [], [], set()
    for r in read_rows(os.path.join(src, "review.csv")):
        rid = r["review_id"]
        if not rid or rid in seen or r["movie_id"] not in movie_ids:
            continue
        seen.add(rid)
        top = "true" if r["is_top_critic"].strip().lower() in ("true", "t", "1") else "false"
        review_rows.append([rid, clean(r["review"]), clean(r["critic_name"]), top,
                            r["created_on"], r["sentiment"]])
        review_edges.append([rid, r["movie_id"]])
    n_reviews = write_csv(os.path.join(out, "review.csv"),
                          ["id", "text", "critic", "top_critic", "created_on", "sentiment_gt"], review_rows)
    write_csv(os.path.join(out, "reviews.csv"), ["from", "to"], review_edges)

    load = f"""CREATE NODE TABLE Movie(id INT64 PRIMARY KEY, title STRING, runtime DOUBLE, plot STRING, genre_gt STRING, lang_gt STRING);
CREATE NODE TABLE Person(id INT64 PRIMARY KEY, name STRING, gender STRING);
CREATE NODE TABLE Review(id INT64 PRIMARY KEY, text STRING, critic STRING, top_critic BOOLEAN, created_on STRING, sentiment_gt STRING);
CREATE REL TABLE WORKED_ON(FROM Person TO Movie, role STRING, note STRING, MANY_MANY);
CREATE REL TABLE REVIEWS(FROM Review TO Movie, MANY_ONE);
COPY Movie FROM '{out}/movie.csv' (HEADER=true, QUOTE='"', ESCAPE='"');
COPY Person FROM '{out}/person.csv' (HEADER=true, QUOTE='"', ESCAPE='"');
COPY Review FROM '{out}/review.csv' (HEADER=true, QUOTE='"', ESCAPE='"');
COPY WORKED_ON FROM '{out}/worked_on.csv' (HEADER=true, QUOTE='"', ESCAPE='"');
COPY REVIEWS FROM '{out}/reviews.csv' (HEADER=true, QUOTE='"', ESCAPE='"');
"""
    with open(os.path.join(out, "load.cypher"), "w", encoding="utf-8") as f:
        f.write(load)

    print(f"movies={n_movies} people={n_people} worked_on_edges={n_cast} reviews={n_reviews}")
    print(f"wrote CSVs and load.cypher to {out}")

    if args.lbug:
        result = subprocess.run([args.lbug, args.db, "--no_progress_bar", "-m", "csv"],
                                input=load, text=True, capture_output=True)
        errors = [line for line in (result.stdout + result.stderr).splitlines()
                  if "exception" in line.lower() or line.lower().startswith("error")]
        if result.returncode != 0 or errors:
            sys.exit("loading failed:\n" + "\n".join(errors or [result.stderr]))
        print(f"loaded into {args.db}")


if __name__ == "__main__":
    main()
