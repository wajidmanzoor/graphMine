"""One request per isolated process. Protocol output is bounded by the parent."""

from __future__ import annotations

import contextlib
import json
import os
import sys

from .evidence import capabilities, require_workflow_evidence
from .exceptions import GraphMineError, ResourceLimit
from .workflows import execute_workflow, validate_workflow


def handle(request, emit):
    if not isinstance(request, dict) or set(request) - {
        "command",
        "plan",
        "inputs",
        "resume",
        "expected_hash",
    }:
        raise GraphMineError("Invalid worker request")
    command = request.get("command")
    root = os.environ.get("GRAPHMINE_REPOSITORY_ROOT")
    if not root:
        raise GraphMineError("The worker requires a configured repository root")
    caps = capabilities(root)
    if command == "run":
        visible = os.environ.get("CUDA_VISIBLE_DEVICES", "")
        for card in caps["problems"]:
            allowed_cpu = {backend["id"] for backend in card["backends"]
                           if backend.get("verified") and backend["device"] == "cpu"}
            allowed_gpu = {
                backend["id"]
                for backend in card["backends"]
                if backend.get("verified")
                and backend["device"] == "gpu"
                and visible in backend.get("verified_devices", [])
            }
            card["verified_backends"] = [
                backend
                for backend in card.get("verified_backends", [])
                if backend in allowed_cpu or backend in allowed_gpu
            ]
            card["execution"]["gpu"] = bool(allowed_gpu)
    if command == "capabilities":
        return caps
    if command not in ("validate", "run"):
        raise GraphMineError("Unknown worker command")
    checked = validate_workflow(request.get("plan"), request.get("inputs"))
    require_workflow_evidence(checked, caps)
    # Auto must not use GPU code lacking current GPU oracle evidence.
    gpu_verified = {
        card["id"] for card in caps["problems"] if card["execution"]["gpu"]
    }
    if command == "validate":
        return checked
    if request.get("expected_hash") != checked["workflow_hash"]:
        raise GraphMineError(
            "The reviewed workflow changed; validate and review it again"
        )
    return execute_workflow(
        request["plan"],
        request["inputs"],
        emit=emit,
        resume=request.get("resume"),
        verified_gpu_problems=gpu_verified,
        verified_backends={
            card["id"]: card["verified_backends"] for card in caps["problems"]
        },
    )


def main():
    # A dedicated fd survives redirection of native-library stdout. Library
    # diagnostics go to stderr and cannot corrupt the NDJSON event stream.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())

    def emit(value):
        protocol.write(json.dumps(value, allow_nan=False, separators=(",", ":")) + "\n")

    try:
        configured = os.environ.get("GRAPHMINE_WORKER_INPUT_BYTES", "none")
        limit = None if configured.strip().lower() in {"", "none"} else int(configured)
        if limit is not None and limit < 1:
            raise ValueError("Worker input budget must be positive or none")
        raw = sys.stdin.buffer.read(-1 if limit is None else limit + 1)
        if limit is not None and len(raw) > limit:
            raise ResourceLimit("Workflow input exceeds the worker byte budget")
        with contextlib.redirect_stdout(sys.stderr):
            result = handle(json.loads(raw), emit)
        emit({"event": "complete", "result": result})
    except (GraphMineError, ValueError, TypeError) as exc:
        emit(
            {
                "event": "error",
                "error": {
                    "code": getattr(exc, "code", "invalid_input"),
                    "message": str(exc),
                },
            }
        )
        return 2
    except Exception as exc:  # noqa: BLE001 - process boundary must emit a terminal failure
        print(f"Worker failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        emit(
            {
                "event": "error",
                "error": {
                    "code": "worker_failure",
                    "message": "The library worker failed; no successful result was recorded",
                },
            }
        )
        return 3
    finally:
        protocol.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
