#!/usr/bin/env python3
"""A stand-in for an OpenAI-compatible chat-completions endpoint, for timing and batching tests.

Every request waits LATENCY seconds, plus LATENCY_PER_1K_TOKENS seconds per 1,000 prompt tokens
(about 4 characters each) if given. Each row of a batched llm() request gets an answer that depends
only on a hash of its inputs (BOOLEAN outputs are true for PASS_PERCENT % of the inputs), never on
the other rows of the request, so query results do not depend on how rows are batched. A prompt
that contains "pass=N%" (N may have decimals) uses N instead of PASS_PERCENT, so one server can
answer predicates of different selectivities.

Usage:
    python3 scripts/llm/sim_llm_server.py --port 18732 --latency 1.0 --pass-percent 30 \
        [--request-log requests.jsonl]
    # then, in lbug: CALL llm_base_url='http://127.0.0.1:18732/v1';  (any model name but 'mock')

With --request-log, the input fields of the rows of every request are appended to the file, one
JSON array per request, which shows how the engine batched the rows.
"""

import argparse
import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROWS_RE = re.compile(r"Rows:\n(\[.*\])\n\nReply with", re.S)
PASS_RE = re.compile(r"pass=(\d+(?:\.\d+)?)%")


def make_handler(args):
    lock = threading.Lock()

    def answer(row, fields, pass_percent):
        inputs = json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True)
        h = int(hashlib.md5(inputs.encode()).hexdigest(), 16)
        out = {"id": row["id"]}
        for name, spec in fields.items():
            kind = spec.get("type")
            if kind == "boolean":
                # Whole percents keep the answers of earlier versions of this server.
                out[name] = ((h % 100) < pass_percent if pass_percent == int(pass_percent) else
                             (h % 10000) < pass_percent * 100)
            elif kind == "integer":
                out[name] = h % 1000
            elif kind == "number":
                out[name] = (h % 1000) / 10
            else:
                out[name] = "x"
        return out

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            user = body["messages"][-1]["content"]
            match = ROWS_RE.search(user)
            rows = json.loads(match.group(1)) if match else []
            schema = body.get("response_format", {}).get("json_schema", {}).get("schema", {})
            fields = schema.get("properties", {}).get("results", {}).get("items", {})
            fields = {k: v for k, v in fields.get("properties", {}).items() if k != "id"}
            if args.request_log:
                with lock, open(args.request_log, "a") as f:
                    f.write(json.dumps([{k: v for k, v in r.items() if k != "id"} for r in rows])
                            + "\n")
            prompt_tokens = len(user) // 4
            time.sleep(args.latency + args.latency_per_1k_tokens * prompt_tokens / 1000)
            marker = PASS_RE.search(user)
            pass_percent = float(marker.group(1)) if marker else args.pass_percent
            content = json.dumps({"results": [answer(r, fields, pass_percent) for r in rows]})
            reply = {"choices": [{"message": {"role": "assistant", "content": content}}],
                     "usage": {"prompt_tokens": prompt_tokens,
                               "completion_tokens": len(content) // 4}}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *unused):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=18732)
    parser.add_argument("--latency", type=float, default=1.0)
    parser.add_argument("--latency-per-1k-tokens", type=float, default=0.0)
    parser.add_argument("--pass-percent", type=float, default=30)
    parser.add_argument("--request-log")
    args = parser.parse_args()
    ThreadingHTTPServer.daemon_threads = True
    # The engine keeps up to llm_threads requests in flight per llm() expression.
    ThreadingHTTPServer.request_queue_size = 512
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args)).serve_forever()


if __name__ == "__main__":
    main()
