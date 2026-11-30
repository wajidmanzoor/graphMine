#!/usr/bin/env python3
"""Put every dataset of the quickstart guide (docs/llm_quickstart.md) into one directory, for demos.

The large databases (SemanticMovies, the three OpenFlights versions, LDBC SF0.1) are copied from
where the guide builds them; the small ones (reviews, roads, people, the two knowledge-graph
databases) are built from the guide's own setup blocks, so they match what the guide describes.
Every database gets the gemini() macro and starts without saved model answers. catalog.json lists
the databases; Ladybug Explorer reads it to offer them in its Database dialog.

Usage:
    python3 scripts/llm/build_demo_dbs.py [--out ~/lbug_data/demo] \
        [--lbug build/release/tools/shell/lbug] [--force]

Without --force, databases that already exist in --out are kept. Close the shells and the Explorer
server that have them open before rebuilding with --force.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GUIDE = os.path.join(HERE, "..", "..", "docs", "llm_quickstart.md")
MACRO = "CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};"
DATA = os.path.expanduser("~/lbug_data")
# Movies whose plots go into kg_edges.lbdb (guide 10.8).
KG_EDGES_MOVIES = [1682149, 2438174, 1749793, 1761343, 1682150, 2469355, 1961288, 2360583, 1703394]

# file, name shown in Explorer, description, quickstart chapter, source (a database to copy, or the
# heading of the guide section whose first cypher block builds it)
DATABASES = [
    ("demo.lbdb", "Reviews (tiny)", "3 movies, 7 reviews: the four semantic operators, inputs, "
     "errors", "4", ("guide", "### 4.1 建库")),
    ("roads.lbdb", "City roads (tiny)", "6 cities, 8 roads: semantic predicates in paths and "
     "shortest paths", "5", ("guide", "### 5.1 建库")),
    ("people.lbdb", "People (tiny)", "7 people, 4 residents: relationship types, relationship "
     "predicates", "6", ("guide", "### 6.1 建库")),
    ("semantic_movies.lbdb", "SemanticMovies", "4,999 movies, 178,472 people, 91,258 reviews",
     "7", ("copy", os.path.join(DATA, "semantic_movies.lbdb"))),
    ("flights.lbdb", "OpenFlights", "6,072 airports, 37,041 routes, with ground-truth columns",
     "8", ("copy", os.path.join(DATA, "m2f", "flights.lbdb"))),
    ("flights_code.lbdb", "OpenFlights (codes only)", "airport codes and routes only: whole-path "
     "predicates, SET", "8", ("copy", os.path.join(DATA, "m2f", "flights_code.lbdb"))),
    ("flights_country.lbdb", "OpenFlights + countries", "airports plus 235 countries: join "
     "decomposition", "8", ("copy", os.path.join(DATA, "m2f", "flights_country.lbdb"))),
    ("ldbc.lbdb", "LDBC SNB SF0.1", "1,528 people, 135,701 posts: multi-hop patterns, LIMIT, "
     "subgraphs", "9", ("copy", os.path.join(DATA, "m2f", "ldbc.lbdb"))),
    ("kg.lbdb", "Knowledge graph (empty)", "schema only: the model generates universities, "
     "professors, students", "10", ("guide", "### 10.1 建表")),
    ("kg_edges.lbdb", "Movie ratings", "9 movies with plots: two ways to build edges", "10",
     ("kg_edges", "### 10.8")),
]


def guide_block(heading):
    """The first cypher block after `heading` in the quickstart guide."""
    with open(GUIDE, encoding="utf-8") as f:
        text = f.read()
    start = text.find("\n" + heading)
    if start < 0:
        sys.exit(f"heading not found in {GUIDE}: {heading}")
    match = re.compile(r"```cypher\n(.*?)```", re.S).search(text, start)
    if match is None:
        sys.exit(f"no cypher block after {heading}")
    return match.group(1)


def run(lbug, db, script, read_only=False):
    command = [lbug, db, "-b"] + (["-r"] if read_only else [])
    result = subprocess.run(command, input=script, text=True, capture_output=True)
    if result.returncode != 0 or "Error" in result.stdout:
        sys.exit(f"{os.path.basename(db)} failed:\n{result.stdout[-2000:]}{result.stderr[-2000:]}")
    return result.stdout


def has_macro(lbug, db):
    output = run(lbug, db, "CALL show_macros() RETURN name;", read_only=True)
    return re.search(r"\bgemini\b", output, re.I) is not None


def build_kg_edges(lbug, db, out, heading):
    # The guide exports the plots from SemanticMovies, then creates the tables and copies them in;
    # the model calls after the COPY are the demo itself.
    csv_path = os.path.join(out, "movies_with_plot.csv")
    ids = ", ".join(str(i) for i in KG_EDGES_MOVIES)
    run(lbug, os.path.join(out, "semantic_movies.lbdb"),
        f"COPY (MATCH (m:Movie) WHERE m.id IN [{ids}] RETURN m.id AS id, m.title AS title, "
        f"m.plot AS plot ORDER BY m.id) TO '{csv_path}' (header=true);\n", read_only=True)
    statements = []
    for line in guide_block(heading).splitlines():
        if line.startswith("COPY Movie FROM"):
            statements.append(f"COPY Movie FROM '{csv_path}' (header=true);")
            break
        statements.append(line)
    run(lbug, db, "\n".join(statements) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="~/lbug_data/demo")
    parser.add_argument("--lbug", default=os.path.join(HERE, "..", "..", "build", "release",
                                                       "tools", "shell", "lbug"))
    parser.add_argument("--force", action="store_true", help="rebuild databases that exist")
    args = parser.parse_args()
    out = os.path.expanduser(args.out)
    os.makedirs(out, exist_ok=True)
    catalog = []
    for file, name, description, chapter, (kind, source) in DATABASES:
        db = os.path.join(out, file)
        if args.force:
            for suffix in ("", ".wal", ".llm_answers"):
                if os.path.exists(db + suffix):
                    os.remove(db + suffix)
        if os.path.exists(db):
            print(f"kept    {file}")
        else:
            if kind == "copy":
                shutil.copyfile(source, db)
            elif kind == "guide":
                run(args.lbug, db, guide_block(source))
            else:
                build_kg_edges(args.lbug, db, out, source)
            if not has_macro(args.lbug, db):
                run(args.lbug, db, MACRO + "\n")
            print(f"built   {file}")
        catalog.append({"file": file, "name": name, "description": description,
                        "chapter": chapter})
    with open(os.path.join(out, "catalog.json"), "w", encoding="utf-8") as f:
        json.dump({"databases": catalog}, f, indent=2)
        f.write("\n")
    print(f"wrote   {os.path.join(out, 'catalog.json')}")


if __name__ == "__main__":
    main()
