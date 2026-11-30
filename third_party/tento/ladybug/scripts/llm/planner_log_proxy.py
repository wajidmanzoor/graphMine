#!/usr/bin/env python3
"""Forwards chat-completion requests to OpenRouter and logs the planner's questions and answers.

The plan-time rewrites (docs/llm_m3_changes.md, phase 3) ask the model whether a semantic
predicate can be decomposed; the answer decides the plan but is not shown anywhere except as the
rewritten predicates in EXPLAIN. Pointing lbug at this proxy records each planner request and
reply as one JSON line; other requests are forwarded without logging.

Usage:
    python3 scripts/llm/planner_log_proxy.py --port 18111 --log planner.jsonl
    # then, in lbug: CALL llm_base_url='http://127.0.0.1:18111/v1';
"""

import argparse
import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://openrouter.ai/api/v1"


def make_handler(log_path):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            upstream = urllib.request.Request(
                UPSTREAM + self.path[len("/v1"):], data=body,
                headers={"Authorization": self.headers.get("Authorization", ""),
                         "Content-Type": "application/json"})
            try:
                reply, code = urllib.request.urlopen(upstream, timeout=300).read(), 200
            except urllib.error.HTTPError as e:
                reply, code = e.read(), e.code
            request = json.loads(body)
            if "query optimizer" in request["messages"][0]["content"]:
                with open(log_path, "a") as f:
                    f.write(json.dumps({"request": request, "response": json.loads(reply)}) + "\n")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=18111)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()
    # lbug keeps up to llm_threads requests in flight; the default listen backlog of 5 would
    # refuse most of them.
    ThreadingHTTPServer.request_queue_size = 1024
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.log)).serve_forever()


if __name__ == "__main__":
    main()
