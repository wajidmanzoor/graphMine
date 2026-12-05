"""Isolated Java/MATLAB transport. Executables come only from operator config."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from .exceptions import BackendUnavailable, GraphMineError, ResourceLimit


def command(runtime):
    if runtime not in {"java", "matlab"}:
        raise BackendUnavailable(f"Unsupported worker runtime {runtime}")
    name = f"GRAPHMINE_{runtime.upper()}_COMMAND"
    try:
        argv = json.loads(os.environ.get(name, "null"))
    except ValueError as exc:
        raise BackendUnavailable(f"{name} must be a JSON argument array") from exc
    if not isinstance(argv, list) or not argv or any(not isinstance(v, str) or not v for v in argv):
        raise BackendUnavailable(f"Configure {name} with an installed {runtime} worker")
    executable = shutil.which(argv[0])
    if not executable:
        raise BackendUnavailable(f"The configured {runtime} executable is unavailable")
    return [executable, *argv[1:]]


def run(backend, request, *, cancel=None):
    argv = command(backend["runtime"])
    seconds = request.get("budget", {}).get("timeout_seconds")
    deadline = None if seconds is None else time.monotonic() + seconds
    byte_limit = int(os.environ.get("GRAPHMINE_RUNTIME_OUTPUT_BYTES", "16777216"))
    if byte_limit < 1:
        raise GraphMineError("Runtime output budget must be positive")
    with tempfile.TemporaryDirectory(prefix="graphmine-worker-") as directory:
        root = Path(directory)
        source, output, errors = (root / name for name in ("input.json", "output.json", "stderr.log"))
        source.write_text(json.dumps(request, allow_nan=False))
        with source.open("rb") as stdin, output.open("wb") as stdout, errors.open("wb") as stderr:
            # Inherit the job's process group: cancelling a managed workflow
            # terminates this worker and its children together with the parent.
            process = subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=stderr,
                                       cwd=root, start_new_session=False)
            try:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise ResourceLimit("Runtime worker cancelled")
                    if deadline is not None and time.monotonic() >= deadline:
                        raise ResourceLimit("Runtime worker exceeded the job deadline")
                    if output.stat().st_size + errors.stat().st_size > byte_limit:
                        raise ResourceLimit("Runtime worker exceeded the output byte budget")
                    try:
                        process.wait(timeout=0.025)
                        break
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        if output.stat().st_size + errors.stat().st_size > byte_limit:
            raise ResourceLimit("Runtime worker exceeded the output byte budget")
        try:
            response = json.loads(output.read_text())
            if not isinstance(response, dict):
                raise ValueError("Expected an object")
            if response.get("event") == "complete":
                response = response["result"]
            if "error" in response:
                error = GraphMineError(response["error"]["message"])
                error.code = response["error"]["code"]
                raise error
            if process.returncode != 0 or response.get("problem") != request["problem"]:
                raise ValueError("Worker failed or returned a different problem")
            if response.get("backend", {}).get("id") != backend["id"]:
                raise ValueError("Worker substituted the requested backend")
            if not isinstance(response.get("ports"), dict) or type(response.get("complete")) is not bool:
                raise ValueError("Missing result contract")
            json.dumps(response, allow_nan=False)
            return response
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            if isinstance(exc, GraphMineError):
                raise
            raise GraphMineError(f"Invalid {backend['runtime']} worker response: {exc}") from exc
