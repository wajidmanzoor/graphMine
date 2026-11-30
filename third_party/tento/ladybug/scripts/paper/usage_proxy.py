#!/usr/bin/env python3
"""Counts the model requests and tokens of a baseline system, the same way for every system.

The baselines (LOTUS, FlockMTL, Memgraph, ...) report their model usage differently or not at all.
Each is pointed at this proxy as an OpenAI-compatible endpoint; the proxy forwards every request
unchanged to the upstream (OpenRouter or REALLMS) with the caller's Authorization header, and
appends one JSON line per request to the log: the current tag, the model, the HTTP status, the
seconds and the token counts the upstream reported. The runner sets the tag before each run:

    POST /_tag  {"tag": "W1-lotus-g38-run1"}

The proxy also treats every system the same way when the upstream refuses or fails a request.
OpenRouter limits Gemini 3.8 Flash to 300 requests a minute per account, and the systems react to
its 429 replies differently: Tentō's engine waits and retries, LOTUS retries a few times, Memgraph
not at all and loses the whole query. So the proxy keeps the requests of a model under a given rate
(--rpm) and retries a request that is rate-limited, fails upstream (5xx) or comes back as an
unreadable 200, up to 8 attempts with exponential backoff (1 s doubling to 32 s, with jitter), as
Tentō's engine does. Every attempt is logged as one request.

For tests only, --reasoning EFFORT adds OpenRouter's "reasoning": {"effort": EFFORT} to every
chat request that does not set it (the engine has no option for it), to measure how the model's
thinking effort changes latency, cost and quality. The paper's runs do not use it.

Usage:
    python3 scripts/paper/usage_proxy.py --upstream https://openrouter.ai/api/v1 --port 18120 \\
        --log ~/lbug_data/paper_eval/baselines/openrouter_requests.jsonl \\
        --rpm google/gemini-3.8-flash=280
    # then base URL http://127.0.0.1:18120/v1 (from Docker: http://host.docker.internal:18120/v1)
"""
import argparse
import collections
import json
import os
import random
import queue
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_ATTEMPTS = 8
RETRY_STATUS = {429, 500, 502, 503, 504}


def readable(reply, content_type):
    """Whether a 200 reply carries an answer: a JSON body without an error, or a stream with data."""
    text = reply.decode("utf-8", "replace")
    if "event-stream" in content_type:
        # FlockMTL fails a whole query on a stream that carries no answer ("attempting to parse
        # an empty input"): ask again unless some data line has choices and none has an error.
        data = [line for line in text.splitlines() if line.startswith("data:")]
        # A stream can also end with finish_reason "error" when the model fails midway.
        compact = [line.replace(" ", "") for line in data]
        return (any('"choices"' in line for line in data)
                and not any('"error":{' in line or '"finish_reason":"error"' in line
                            for line in compact))
    try:
        body = json.loads(text)
    except ValueError:
        return False
    # The Responses API (Neo4j) sends "error": null in a good reply.
    return isinstance(body, dict) and not body.get("error")


def with_reasoning(body, effort):
    """The request body with the reasoning effort set, unless it sets one or is not a chat request."""
    try:
        req = json.loads(body)
    except ValueError:
        return body
    if not isinstance(req, dict) or "messages" not in req or "reasoning" in req:
        return body
    req["reasoning"] = {"effort": effort}
    return json.dumps(req).encode()


def make_handler(upstream, log_path, rpm=None, reasoning=None):
    state = {"tag": ""}
    lock = threading.Lock()
    rpm = rpm or {}
    starts = {}  # model -> start times of its requests in the last minute
    pace_lock = threading.Lock()

    def pace(model):
        limit = rpm.get(model)
        if not limit:
            return
        while True:
            with pace_lock:
                recent = starts.setdefault(model, collections.deque())
                now = time.time()
                while recent and now - recent[0] >= 60:
                    recent.popleft()
                if len(recent) < limit:
                    recent.append(now)
                    return
                wait = 60 - (now - recent[0])
            time.sleep(max(wait, 0.05))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, content_type="application/json"):  # noqa: D401
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/_tag":
                return self.reply(200, json.dumps(state).encode())
            self.forward(None)

        def read_body(self):
            # Java's HTTP client (Neo4j) sends the body in chunks, without a Content-Length.
            if "chunked" not in self.headers.get("Transfer-Encoding", "").lower():
                return self.rfile.read(int(self.headers.get("Content-Length", 0)))
            chunks = []
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                        pass  # trailers
                    return b"".join(chunks)
                chunks.append(self.rfile.read(size))
                self.rfile.readline()

        def do_POST(self):
            body = self.read_body()
            if self.path == "/_tag":
                state["tag"] = json.loads(body)["tag"]
                return self.reply(200, b"{}")
            self.forward(body)

        def forward(self, body):
            path = self.path[len("/v1"):] if self.path.startswith("/v1") else self.path
            if reasoning and body:
                body = with_reasoning(body, reasoning)
            try:
                model = (json.loads(body) if body else {}).get("model")
            except ValueError:
                model = None
            for attempt in range(1, MAX_ATTEMPTS + 1):
                pace(model)
                reply, code, content_type = self.send_upstream(path, body, attempt)
                ok = code == 200 and readable(reply, content_type)
                if ok or (code != 200 and code not in RETRY_STATUS) or attempt == MAX_ATTEMPTS:
                    break
                time.sleep(min(32, 2 ** (attempt - 1)) * (1 + 0.25 * random.random()))
            self.reply(code, reply, content_type)

        def send_upstream(self, path, body, attempt):
            headers = {"Authorization": self.headers.get("Authorization", ""),
                       "Content-Type": "application/json"}
            request = urllib.request.Request(upstream + path, data=body, headers=headers,
                                             method="POST" if body is not None else "GET")
            start = time.time()
            content_type = "application/json"
            try:
                with urllib.request.urlopen(request, timeout=600) as r:
                    reply, code = r.read(), r.status
                    content_type = r.headers.get("Content-Type", content_type)
            except urllib.error.HTTPError as e:
                reply, code = e.read(), e.code
            except Exception as e:  # noqa: BLE001 - report as a gateway error
                reply, code = json.dumps({"error": {"message": str(e)}}).encode(), 502
            seconds = round(time.time() - start, 3)
            entry = {"tag": state["tag"], "path": path, "status": code, "seconds": seconds,
                     "time": round(start, 3), "attempt": attempt}
            try:
                req = json.loads(body) if body else {}
                entry["model"] = req.get("model")
                entry["stream"] = bool(req.get("stream"))
                if "reasoning" in req:
                    entry["reasoning"] = req["reasoning"]
                if "event-stream" in content_type:
                    # A streamed reply (FlockMTL asks for one): the usage, when the upstream
                    # sends it, is in one of the last data lines.
                    usage = {}
                    for line in reply.decode("utf-8", "replace").splitlines():
                        if line.startswith("data:") and '"usage"' in line:
                            try:
                                usage = json.loads(line[5:].strip()).get("usage") or usage
                            except ValueError:
                                pass
                else:
                    usage = json.loads(reply).get("usage") or {}
                # Chat completions report prompt/completion tokens; the Responses API (Neo4j's
                # OpenAI provider uses it) reports input/output tokens.
                entry["prompt_tokens"] = usage.get("prompt_tokens", usage.get("input_tokens"))
                entry["completion_tokens"] = usage.get("completion_tokens",
                                                       usage.get("output_tokens"))
                details = (usage.get("completion_tokens_details")
                           or usage.get("output_tokens_details") or {})
                entry["reasoning_tokens"] = details.get("reasoning_tokens")
                entry["cost"] = usage.get("cost")
            except Exception:  # noqa: BLE001 - a reply that is not JSON still counts
                # Keep the start of a reply that cannot be read, to tell where it went wrong.
                entry["unreadable"] = {"content_type": content_type, "length": len(reply),
                                       "start": reply[:200].decode("utf-8", "replace")}
            with lock, open(log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
            return reply, code, content_type

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--rpm", action="append", default=[], metavar="MODEL=N",
                        help="send at most N requests a minute for this model (repeatable)")
    parser.add_argument("--reasoning", metavar="EFFORT",
                        help="tests only: set OpenRouter's reasoning effort on every chat request")
    args = parser.parse_args()
    rpm = {m: int(n) for m, n in (x.rsplit("=", 1) for x in args.rpm)}
    # Connections are accepted in a process of their own. FlockMTL opens 300-400 connections
    # within half a second on W7, W12 and W13 (2026-11-14), and macOS caps the listen backlog at
    # kern.ipc.somaxconn (128). The stock server starts a thread per connection inside its accept
    # loop, so the backlog overflowed and the kernel dropped connections (FlockMTL fails the
    # whole query: "Empty streaming response ... HTTP 0"). An accept loop in this process that
    # hands connections to a thread pool was not enough either: it waits for the GIL behind the
    # pool's busy threads, and netstat -L showed the queue at 126/128 during FlockMTL's burst.
    # The acceptor process has no other work: it takes every connection at once and passes its
    # file descriptor to this process through a UNIX socket; the handlers run here as before.
    listener = socket.create_server(("127.0.0.1", args.port), backlog=1024)
    here, there = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    for end in (here, there):
        for opt in (socket.SO_SNDBUF, socket.SO_RCVBUF):
            try:
                end.setsockopt(socket.SOL_SOCKET, opt, 4 << 20)
            except OSError:
                pass
    parent = os.getpid()
    if os.fork() == 0:  # before any thread is started
        here.close()
        acceptor(listener, there, parent)
        os._exit(0)
    listener.close()
    there.close()

    class Server(ThreadingHTTPServer):
        """The handlers' side: a pool of threads started beforehand serves the connections that
        the acceptor process passes on."""
        daemon_threads = True
        WORKERS = 1024

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.jobs = queue.SimpleQueue()
            for _ in range(self.WORKERS):
                threading.Thread(target=self.work, daemon=True).start()

        def work(self):
            while True:
                request, address = self.jobs.get()
                try:
                    self.finish_request(request, address)
                except Exception:  # noqa: BLE001 - as the stock server does
                    self.handle_error(request, address)
                finally:
                    self.shutdown_request(request)

    server = Server(("127.0.0.1", args.port),
                    make_handler(args.upstream.rstrip("/"), args.log, rpm, args.reasoning),
                    bind_and_activate=False)
    while True:
        data, fds, _, _ = socket.recv_fds(here, 1, 1)
        if not data:
            break  # the acceptor has ended
        # The descriptor is now in this process's table: the acceptor may close its copy.
        here.sendall(b"a")
        if not fds:
            continue
        conn = socket.socket(fileno=fds[0])
        conn.setblocking(True)
        server.jobs.put((conn, ("127.0.0.1", 0)))


def acceptor(listener, channel, parent):
    """Accepts every connection as soon as it comes and passes it to the proxy process. Ends
    when the proxy process is gone. One thread, without locks: FlockMTL starts some 500
    connections within a millisecond or two, faster than a loop that shares the GIL with a
    second thread drains the 128 places of the queue. So every waiting connection is accepted
    first, and only then are the descriptors passed on, as far as the channel takes them.

    A connection is closed here only when the proxy process has acknowledged it (one byte back
    per descriptor, in order), not as soon as it is sent (2026-11-20). While a descriptor is in a
    message on its way, and no process holds it, macOS's garbage collector of descriptors in
    UNIX sockets may take it for garbage when any process on the machine closes a UNIX socket
    that carried descriptors, as each DNS lookup (through mDNSResponder) does; it then flushes the
    connection's receive buffer. The handler read end-of-file at once, the request was lost and
    the client got no answer: with DNS lookups running in another process, 129 of 320
    connections (16 at a time) failed; Tentō's engine resent such requests and counted each
    attempt. Held here until acknowledged, a descriptor is never only in flight."""
    import selectors
    listener.setblocking(False)
    channel.setblocking(False)
    pending = collections.deque()  # accepted, not yet sent
    sent = collections.deque()  # sent, not yet acknowledged by the proxy process
    sel = selectors.DefaultSelector()
    sel.register(listener, selectors.EVENT_READ)
    sel.register(channel, selectors.EVENT_READ)
    writing = False
    def take_all():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:  # BlockingIOError when none is waiting
                return
            pending.append(conn)

    def take_acks():
        while True:
            try:
                acks = channel.recv(65536)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                os._exit(0)
            if not acks:
                os._exit(0)  # the proxy process has ended
            for _ in range(len(acks)):
                sent.popleft().close()

    while True:
        sel.select(timeout=1.0)
        if os.getppid() != parent:
            os._exit(0)
        take_all()
        take_acks()
        while pending:
            try:
                socket.send_fds(channel, [b"c"], [pending[0].fileno()])
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                os._exit(0)
            sent.append(pending.popleft())
            take_all()  # connections that came meanwhile, before the queue fills
        events = selectors.EVENT_READ | (selectors.EVENT_WRITE if pending else 0)
        if bool(pending) != writing:
            sel.modify(channel, events)
            writing = bool(pending)


if __name__ == "__main__":
    main()
