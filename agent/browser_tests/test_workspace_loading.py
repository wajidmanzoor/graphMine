"""Real browser loading regressions with controlled API response timing."""

from __future__ import annotations

import os

import json
import mimetypes
import threading
import time
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

STATIC = Path(__file__).resolve().parents[1] / "graphmine_agent/static"
SESSION = {"id": "saved-session", "domain_id": "general", "title": "Saved conversation"}
CAPABILITIES = {
    "problems": [
        {
            "id": "k-core",
            "title": "K-core",
            "input_kind": "graph",
            "execution": {"cpu": True, "gpu": False},
            "parameters": {"requested_k": {"kind": "integer"}},
        }
    ],
    "device_configuration": {"gpu_configured": False},
    "question_planner_enabled": True,
}
WORKFLOW = {
    "id": "saved-analysis",
    "status": "ready",
    "mode": "expert",
    "revision": 1,
    "input_files": {},
    "steps": {},
    "approved_hash": None,
    "validation": {
        "plan": {
            "device": "cpu",
            "steps": [
                {
                    "id": "core",
                    "problem": "k-core",
                    "input": {"input": "main"},
                    "parameters": {"requested_k": 2},
                    "bindings": {},
                }
            ],
        },
        "order": ["core"],
        "inputs": {},
        "workflow_hash": "authored-browser-fixture",
    },
}


def capability_response(status=200):
    return SimpleNamespace(
        started=threading.Event(),
        release=threading.Event(),
        finished=threading.Event(),
        status=status,
    )


@pytest.fixture
def loading_server():
    state = SimpleNamespace(
        responses=[capability_response()],
        calls=0,
        saved_analysis=False,
        files=[],
        datasets=[],
        templates=[],
        workflow_history=[],
        events=[],
        messages=[],
        feedback_count=0,
        workflows=[],
        results={},
        graph=None,
        preview_failures=[],
        preview_calls=0,
        plan_handler=None,
        post_handler=None,
        route_handler=None,
        event_times=[],
        requests=[],
        domains=[{"id": "general", "name": "General", "description": "Explore a network"}],
        sessions=[SESSION],
        session_requests=[],
        group_graph=None,
        group_requests=[],
        port_requests=[],
        port_page=None,
        events_status=200,
    )

    class Handler(BaseHTTPRequestHandler):
        def respond(self, value, status=200):
            self.send(json.dumps(value).encode(), "application/json", status)

        def send(self, raw, content_type, status=200):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if state.route_handler and state.route_handler(self, "GET"):
                return
            path = self.path.split("?", 1)[0]
            if path == "/api/auth/config":
                self.respond({"enabled": False})
            elif path == "/api/analytics/capabilities":
                response = state.responses[min(state.calls, len(state.responses) - 1)]
                state.calls += 1
                response.started.set()
                response.release.wait(20)
                self.respond(
                    CAPABILITIES
                    if response.status == 200
                    else {"error": {"message": "The native runtime is unavailable"}},
                    response.status,
                )
                response.finished.set()
            elif path == "/api/domains":
                self.respond(state.domains)
            elif path == "/api/sessions":
                params = parse_qs(urlsplit(self.path).query)
                state.session_requests.append(params)
                query = params.get("q", [""])[0].strip().casefold()
                archived = params.get("include_archived", ["true"])[0] == "true"
                rows = [row for row in state.sessions if (archived or not row.get("archived")) and query in (row.get("title") or "").casefold()]
                offset = int(params.get("offset", [0])[0])
                limit = int(params.get("limit", [100])[0])
                self.respond(rows[offset:offset + limit])
            elif path == "/api/datasets":
                self.respond(state.datasets)
            elif path == "/api/datasets/page":
                state.requests.append(("GET", self.path, None))
                params = parse_qs(urlsplit(self.path).query)
                query = params.get("q", [""])[0].strip().casefold()
                kind = params.get("kind", [None])[0]
                rows = list(reversed(state.datasets))
                if params.get("latest", ["false"])[0] == "true":
                    seen = set(); latest = []
                    for item in rows:
                        if item.get("dataset_id", item["id"]) not in seen:
                            latest.append(item); seen.add(item.get("dataset_id", item["id"]))
                    rows = latest
                rows = [item for item in rows if (kind is None or item["kind"] == kind) and query in (item["name"] + " " + item["kind"]).casefold()]
                offset, limit = int(params.get("offset", [0])[0]), int(params.get("limit", [20])[0])
                self.respond({"items": [{key: value for key, value in item.items() if key != "source"} for item in rows[offset:offset+limit]],
                              "offset": offset, "limit": limit, "has_more": offset + limit < len(rows)})
            elif path.startswith("/api/datasets/") and path.endswith("/provenance"):
                state.requests.append(("GET", self.path, None))
                item = next((item for item in state.datasets if item["id"] == path.split("/")[3]), None)
                self.respond(item or {"error": {"message": "Dataset not found"}}, status=200 if item else 404)
            elif path.startswith("/api/workspace/recent/"):
                self.respond({"items": [], "has_more": False, "offset": 0, "limit": 4})
            elif path == "/api/workflow-templates":
                self.respond(state.templates)
            elif path == "/api/workflow-history":
                self.respond(state.workflow_history)
            elif path.endswith("/workspace"):
                self.respond(
                    {
                        "session": SESSION,
                        "files": state.files,
                        "messages": state.messages,
                        "feedback_count": state.feedback_count,
                        "events": state.events,
                    }
                )
            elif path.endswith(("/history/archive", "/feedback/export")):
                state.requests.append(("GET", path, None))
                self.send(b"test download", "application/octet-stream")
            elif path.endswith("/workflows"):
                self.respond([WORKFLOW] if state.saved_analysis else state.workflows)
            elif "/groups/" in path and path.endswith("/graph"):
                state.group_requests.append(path)
                self.respond(state.group_graph)
            elif "/ports/" in path:
                state.port_requests.append(self.path)
                self.respond(state.port_page)
            elif path.startswith("/api/workflows/") and path.endswith("/result"):
                self.respond(state.results[path.split("/")[-2]])
            elif path.startswith("/api/workflows/") and state.workflows:
                self.respond(
                    next(
                        row
                        for row in state.workflows
                        if row["id"] == path.split("/")[-1]
                    )
                )
            elif path == "/api/workflows/saved-analysis":
                self.respond(WORKFLOW)
            elif path.endswith("/events"):
                state.event_times.append(time.monotonic())
                if state.events_status != 200:
                    self.respond(
                        {"error": {"code": "unauthorized"}}, state.events_status
                    )
                    return
                after = int(parse_qs(urlsplit(self.path).query).get("after", [0])[0])
                self.respond(
                    [event for event in state.events if event["sequence"] > after]
                )
            elif path.endswith("/graph-preview"):
                state.preview_calls += 1
                if state.preview_failures:
                    code = state.preview_failures.pop(0)
                    self.respond({"error": {"code": code, "message": code}}, 429)
                else:
                    self.respond(state.graph)
            else:
                file = STATIC / ("analytics.html" if path == "/" else path.lstrip("/"))
                if file.is_file() and file.resolve().is_relative_to(STATIC):
                    self.send(
                        file.read_bytes(),
                        mimetypes.guess_type(file)[0] or "application/octet-stream",
                    )
                else:
                    self.respond({}, 404)

        def do_POST(self):
            if state.route_handler and state.route_handler(self, "POST"):
                return
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path.endswith("/analytics/plan") and state.plan_handler:
                self.respond(state.plan_handler(json.loads(body)))
            elif state.post_handler:
                if "multipart/form-data" in self.headers.get("Content-Type", ""):
                    message = BytesParser(policy=default).parsebytes(
                        (
                            "Content-Type: " + self.headers["Content-Type"] + "\r\n\r\n"
                        ).encode()
                        + body
                    )
                    payload = {
                        part.get_param(
                            "name", header="content-disposition"
                        ): part.get_payload(decode=True).decode()
                        for part in message.iter_parts()
                    }
                else:
                    payload = json.loads(body or b"{}")
                state.requests.append(("POST", self.path, payload))
                self.respond(state.post_handler(self.path, payload))
            else:
                self.respond(SESSION, 201)

        def do_PATCH(self):
            body = json.loads(
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
            )
            state.requests.append(("PATCH", self.path, body))
            self.respond({**SESSION, **body})

        def do_PUT(self):
            if state.route_handler and state.route_handler(self, "PUT"):
                return
            self.respond({}, 404)

        def do_DELETE(self):
            if state.route_handler and state.route_handler(self, "DELETE"):
                return
            state.requests.append(("DELETE", self.path, None))
            self.send(b"", "application/json", 204)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.url = f"http://127.0.0.1:{server.server_port}"
    try:
        yield state
    finally:
        for response in state.responses:
            response.release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.fixture
def loading_browser():
    root = Path(os.getenv("GRAPHMINE_TEST_BROWSER_ROOT", "/snap/firefox/current/usr/lib/firefox"))
    if not (root / "firefox").is_file() or not (root / "geckodriver").is_file():
        pytest.skip("Firefox and geckodriver are required for the browser gate")
    options = Options()
    options.add_argument("-headless")
    options.enable_bidi = True
    options.binary_location = str(root / "firefox")
    driver = webdriver.Firefox(
        options=options, service=Service(executable_path=str(root / "geckodriver"))
    )
    driver.set_window_size(1440, 1000)
    try:
        yield driver
    finally:
        driver.quit()


def wait_for(browser, expression):
    try:
        return WebDriverWait(browser, 5, poll_frequency=0.05).until(
            lambda driver: driver.execute_script(f"return {expression}")
        )
    except TimeoutException:
        pytest.fail(
            str(
                browser.execute_script(
                    "return {status: document.getElementById('connection-state').textContent, notice: document.getElementById('notice').textContent, errors: window.testErrors}"
                )
            )
        )


def open_domains(browser, server):
    browser.get(server.url)
    wait_for(
        browser,
        "document.querySelectorAll('.domain-card').length === 1 && !GraphMineWorkspace.state.busy",
    )
    assert server.responses[0].started.wait(1)
    assert not server.responses[0].release.is_set()


def reconnect(browser):
    previous = browser.execute_script("return location.hash")
    browser.find_element(By.CSS_SELECTOR, ".sidebar-brand .brand").click()
    wait_for(browser, "document.body.dataset.page === 'domains'")
    browser.find_element(By.ID, "connection-button").click()
    browser.find_element(By.CSS_SELECTOR, "#connection-form [type=submit]").click()
    wait_for(browser, "GraphMineWorkspace.state.caps && !GraphMineWorkspace.state.busy")
    browser.execute_script("location.hash = arguments[0]", previous)


def test_domains_and_new_conversation_do_not_wait_for_capabilities(
    loading_browser, loading_server
):
    browser, server = loading_browser, loading_server
    open_domains(browser, server)
    browser.find_element(By.CSS_SELECTOR, ".domain-card").click()
    wait_for(
        browser,
        "GraphMineWorkspace.state.session?.id === 'saved-session' && !GraphMineWorkspace.state.busy",
    )
    assert browser.find_element(By.ID, "workspace-view").is_displayed()
    assert browser.find_element(By.ID, "data-upload").is_enabled()
    assert not browser.find_element(By.ID, "plan-question").is_enabled()
    assert not browser.find_element(By.ID, "use-problem").is_enabled()
    assert (
        browser.find_element(By.ID, "connection-state").get_attribute("textContent") == "Checking calculations…"
    )
    server.responses[0].release.set()
    wait_for(
        browser,
        "document.getElementById('connection-state').dataset.state === 'ready'",
    )
    assert browser.find_element(By.ID, "plan-question").is_enabled()
    assert browser.find_element(By.ID, "use-problem").is_enabled()


def test_capability_failure_preserves_navigation_and_can_reconnect(
    loading_browser, loading_server
):
    browser, server = loading_browser, loading_server
    server.responses[0].status = 503
    open_domains(browser, server)
    server.responses[0].release.set()
    wait_for(
        browser,
        "document.getElementById('connection-state').textContent === 'Analysis unavailable'",
    )
    assert browser.find_element(By.CSS_SELECTOR, ".domain-card").is_displayed()
    browser.find_element(By.CSS_SELECTOR, ".recent-session").click()
    wait_for(browser, "GraphMineWorkspace.state.session?.id === 'saved-session'")
    assert not browser.find_element(By.ID, "plan-question").is_enabled()
    server.responses.append(capability_response())
    server.responses[1].release.set()
    reconnect(browser)
    wait_for(
        browser,
        "document.getElementById('connection-state').dataset.state === 'ready' && !GraphMineWorkspace.state.busy",
    )
    assert browser.find_element(By.ID, "plan-question").is_enabled()


def test_saved_analysis_opens_before_capabilities_and_gains_edit_controls(
    loading_browser, loading_server
):
    browser, server = loading_browser, loading_server
    server.saved_analysis = True
    browser.get(server.url + "/#workspace/saved-session/chat")
    wait_for(
        browser,
        "GraphMineWorkspace.state.record?.id === 'saved-analysis' && !GraphMineWorkspace.state.busy",
    )
    assert browser.find_element(By.ID, "workflow-panel").is_displayed()
    assert browser.find_element(By.ID, "notice").get_attribute("hidden")
    assert not browser.find_element(By.ID, "approve-plan").is_enabled()
    assert not browser.find_elements(By.CSS_SELECTOR, "[data-edit-step]")
    browser.execute_script(
        "window.testErrors = []; console.error = (...args) => testErrors.push(args.map(String));"
    )
    server.responses[0].release.set()
    wait_for(browser, "document.querySelector('[data-edit-step]') !== null")
    assert browser.find_element(By.ID, "approve-plan").is_enabled()


def test_old_capability_failure_cannot_overwrite_reconnected_state(
    loading_browser, loading_server
):
    browser, server = loading_browser, loading_server
    server.responses[0].status = 503
    open_domains(browser, server)
    server.responses.append(capability_response())
    server.responses[1].release.set()
    reconnect(browser)
    wait_for(
        browser,
        "document.getElementById('connection-state').dataset.state === 'ready'",
    )
    server.responses[0].release.set()
    assert server.responses[0].finished.wait(1)
    assert (
        browser.find_element(By.ID, "connection-state").get_attribute("data-state")
        == "ready"
    )
    assert browser.find_element(By.ID, "notice").get_attribute("hidden")
