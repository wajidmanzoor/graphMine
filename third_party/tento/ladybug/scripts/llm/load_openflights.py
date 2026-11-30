#!/usr/bin/env python3
"""Convert the OpenFlights airports and routes into a flight graph and load it into Ladybug.

Each airport with an IATA code becomes an Airport node keyed by that code; each nonstop route
becomes a FLIGHT edge (one edge per ordered airport pair, however many airlines fly it). The
airport's name, city and country are kept only as ground-truth columns (gt_name, gt_city,
gt_country), which the M2f route queries do not read: the graph itself carries no city.

Data: https://github.com/jpatokal/openflights (data/airports.dat and data/routes.dat), published
under the Open Database License (ODbL). The routes are a snapshot from about 2014.

Usage:
    python3 scripts/llm/load_openflights.py --source ~/lbug_data/m2f/openflights \
        --out ~/lbug_data/m2f/openflights/csv \
        [--lbug build/release/tools/shell/lbug --db ~/lbug_data/m2f/flights.lbdb]

Without --lbug the script only writes the CSVs and load.cypher into --out.
"""

import argparse
import csv
import os
import subprocess
import sys

NULL = "\\N"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, help="directory with airports.dat, routes.dat")
    parser.add_argument("--out", required=True, help="directory for the CSVs and load.cypher")
    parser.add_argument("--lbug", help="path to the lbug shell binary; if set, the graph is loaded")
    parser.add_argument("--db", help="database path used with --lbug")
    args = parser.parse_args()
    if args.lbug and not args.db:
        sys.exit("--db is required with --lbug")
    os.makedirs(args.out, exist_ok=True)

    airports = {}
    with open(os.path.join(args.source, "airports.dat"), newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            iata = row[4]
            if iata in ("", NULL) or iata in airports:
                continue
            airports[iata] = (row[1], row[2] if row[2] != NULL else "", row[3])
    pairs = set()
    with open(os.path.join(args.source, "routes.dat"), newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            src, dst, stops = row[2], row[4], row[7]
            if stops == "0" and src in airports and dst in airports and src != dst:
                pairs.add((src, dst))

    airport_csv = os.path.join(args.out, "airport.csv")
    flight_csv = os.path.join(args.out, "flight.csv")
    with open(airport_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["code", "gt_name", "gt_city", "gt_country"])
        for code, (name, city, country) in sorted(airports.items()):
            writer.writerow([code, name, city, country])
    with open(flight_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["from", "to"])
        for src, dst in sorted(pairs):
            writer.writerow([src, dst])

    load = os.path.join(args.out, "load.cypher")
    with open(load, "w") as f:
        f.write("CREATE NODE TABLE Airport(code STRING PRIMARY KEY, gt_name STRING, gt_city STRING, "
                "gt_country STRING);\n")
        f.write("CREATE REL TABLE FLIGHT(FROM Airport TO Airport);\n")
        f.write(f"COPY Airport FROM '{airport_csv}' (HEADER=true);\n")
        f.write(f"COPY FLIGHT FROM '{flight_csv}' (HEADER=true);\n")
    print(f"airports={len(airports)} flights={len(pairs)}")
    print(f"wrote CSVs and load.cypher to {args.out}")
    if args.lbug:
        with open(load) as f:
            result = subprocess.run([args.lbug, args.db], stdin=f, capture_output=True, text=True)
        output = result.stdout + result.stderr
        if "Error" in output or "exception" in output.lower():
            sys.exit(output)
        print(f"loaded into {args.db}")


if __name__ == "__main__":
    main()
