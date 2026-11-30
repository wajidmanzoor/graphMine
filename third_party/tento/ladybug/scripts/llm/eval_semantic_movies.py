#!/usr/bin/env python3
"""Evaluate llm() review-sentiment classification on the SemanticMovies graph.

Runs one Cypher query through the lbug shell, compares the model's answers with Review.sentiment_gt
and reports accuracy / precision / recall / F1 for the NEGATIVE class together with the model
usage reported by llm_usage().

Usage:
    python3 scripts/llm/eval_semantic_movies.py --lbug build/release/tools/shell/lbug \
        --db /tmp/semantic_movies.lbdb --model google/gemini-2.5-flash --limit 200

The model API key is read by Ladybug from OPENROUTER_API_KEY (or LLM_API_KEY).
"""

import argparse
import csv
import io
import subprocess
import sys
import time

PROMPT = "is the sentiment of the movie review {{r.text}} {negative BOOLEAN}"


def run_shell(lbug, db, script):
    result = subprocess.run([lbug, db, "--no_progress_bar", "-m", "csv"], input=script,
                            text=True, capture_output=True)
    output = result.stdout + result.stderr
    for line in output.splitlines():
        if "exception" in line.lower() or line.startswith("Error"):
            sys.exit("query failed: " + line)
    return output


def extract_table(output, header):
    """Rows of the CSV block that starts with the given header line."""
    lines = output.splitlines()
    start = lines.index(header)
    rows = []
    for line in lines[start + 1:]:
        if not line or line.startswith("(") or line.startswith("Time:"):
            break
        rows.append(next(csv.reader(io.StringIO(line))))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lbug", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--model", default="google/gemini-2.5-flash")
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--threads", type=int, default=16)
    args = parser.parse_args()

    script = f"""CALL llm_batch_size={args.batch_size};
CALL llm_threads={args.threads};
CALL llm_max_calls=100000;
CALL llm_persistent_cache=false;
CALL llm_usage() RETURN count(*);
MATCH (r:Review) WITH r ORDER BY r.id LIMIT {args.limit}
RETURN r.id AS id, r.sentiment_gt AS gt, llm('{args.model}', '{PROMPT}') AS negative;
CALL llm_usage() RETURN *;
"""
    start = time.time()
    output = run_shell(args.lbug, args.db, script)
    elapsed = time.time() - start

    rows = extract_table(output, "id,gt,negative")
    tp = fp = tn = fn = unanswered = 0
    for _, gt, negative in rows:
        if negative == "":
            unanswered += 1
            continue
        predicted = negative == "True"
        actual = gt == "NEGATIVE"
        tp += predicted and actual
        fp += predicted and not actual
        tn += not predicted and not actual
        fn += not predicted and actual
    answered = tp + fp + tn + fn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    usage_header = "calls,input_rows,llm_rows,cache_hits,failed_rows,prompt_tokens,completion_tokens"
    usage = dict(zip(usage_header.split(","), extract_table(output, usage_header)[0]))

    print(f"model={args.model} reviews={len(rows)} batch_size={args.batch_size} threads={args.threads}")
    print(f"accuracy={(tp + tn) / answered if answered else 0:.3f} precision={precision:.3f} "
          f"recall={recall:.3f} f1(negative)={f1:.3f} unanswered={unanswered}")
    print(f"confusion: tp={tp} fp={fp} tn={tn} fn={fn}")
    print("usage: " + " ".join(f"{k}={v}" for k, v in usage.items()))
    print(f"wall_time_s={elapsed:.1f}")


if __name__ == "__main__":
    main()
