"""Real browser → API → CPU library, with Node absent from the server PATH."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest
from graphmine_agent._families import PROBLEM_FAMILY
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import Select, WebDriverWait

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def browser_evidence(request):
    package = (
        Path(os.environ.get("GRAPHMINE_BROWSER_APP_PATH", str(ROOT / "agent")))
        / "graphmine_agent"
    )

    def snapshot():
        files = list(package.rglob("*.py"))
        files += list((package / "static").glob("analytics*"))
        files += [
            package / "static/vendor/cytoscape.min.js",
            Path(__file__),
            ROOT / "catalog/native_execution_evidence.json",
        ]
        return {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(files)
        }

    before = snapshot()
    yield
    unchanged = before == snapshot()
    report = getattr(request.config.option, "xmlpath", None)
    if report:
        metadata = {
            "scope": "Firefox, actual API/library calculations, Node absent from server PATH; question-planning transport uses authored model responses, not model accuracy evidence",
            "source_files": before,
            "sources_unchanged_during_run": unchanged,
            "collected_test_count": len(request.session.items),
            "python": sys.version,
            "browser": "Firefox via geckodriver",
            "node_in_server_path": False,
        }
        Path(str(report) + ".metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n"
        )
    assert unchanged, "Browser/application sources changed during verification"


@pytest.fixture(scope="module")
def authored_model_transport():
    """A transport fixture tests browser routing wiring; it is not an LLM."""
    seen = []
    payloads = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            value = ({"is_sleeping": False} if self.path == "/is_sleeping" else
                     {"data": [{"id": "Qwen/Qwen3.8-27B-FP8"}]})
            raw = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            is_writer = body.get('response_format', {}).get('json_schema', {}).get('name') == 'AnalyticsAnswer'
            payload = json.loads(body["messages"][1 if is_writer else -1]["content"])
            question = payload.get("question", "").lower()
            problem = ("maximal-biclique-counting" if question.startswith("count") else "maximal-bicliques") if "biclique" in question else "triangle-counting"
            if question == "how many times does this triangle pattern appear in my graph?":
                problem = "motif-counting"
            elif question == "find every match of this pattern":
                problem = "subgraph-isomorphism"
            if "k-cliques" in payload.get("question", ""):
                problem = "k-cliques"
            elif "subgraph-isomorphism" in payload.get("question", ""):
                problem = "subgraph-isomorphism"
            elif payload.get("question") == "What is a k-core?":
                problem = "k-core"
            elif payload.get("question") == "How many vertices are loaded?":
                problem = "graph-aggregate"
            if "stage" in payload:
                seen.append(payload["stage"])
                payloads.append(payload)
            if "sources" in payload:
                identifiers = [f["id"] for f in payload["sources"][:6]]
                result = {
                    "text": "\n".join("{{" + key + "}}" for key in identifiers),
                    "source_ids": identifiers,
                }
            elif payload["stage"] == "family":
                result = {"family_id": PROBLEM_FAMILY[problem], "reason": "Authored family selection."}
            elif payload["stage"] == "clarify":
                result = {"message": payload["prompt"]} if payload["task"] == "word_question" else {"choice_id": None}
            elif payload["stage"] == "inspect":
                result = {"intent": "continue", "reason": "new_calculation"}
            elif payload["stage"] == "candidates":
                if "k-cliques" in payload["question"]:
                    problem = "k-cliques"
                elif "subgraph-isomorphism" in payload["question"]:
                    problem = "subgraph-isomorphism"
                offered = next(row for row in payload["choices"] if row["problem"] == problem)
                result = {"problem": problem, "parameter_choice": offered["choices"][0]["id"],
                          "interpretation": "Find the requested connections."}
            elif payload["stage"] == "route":
                if payload["question"] == "What is a k-core?":
                    result = {"intent": "reply", "source_ids": ["doc.core-truss"],
                              "message": "{{doc.core-truss}}"}
                elif payload["question"] == "How many vertices are loaded?":
                    fact = next(row for row in payload["input_facts"] if row["property"] == "vertices_count")
                    result = {"intent": "describe_input", "fact_ids": [fact["id"]], "message": "Use the snapshot count."}
                elif "k-cliques" in payload["question"]:
                    result = {"intent": "options", "problems": ["k-cliques"], "message": "Find complete groups."}
                elif "subgraph-isomorphism" in payload["question"]:
                    result = {"intent": "needs_information", "problem": "subgraph-isomorphism", "message": "Which query graph?"}
                else:
                    result = {"intent": "options", "problems": [problem], "message": "Choose the requested shape."}
            else:
                result = {
                    "status": "ready",
                    "message": "The calculation is ready.",
                    "plan": {
                        "version": 1,
                        "device": payload["device_policy"],
                        "steps": [
                            {
                                "problem": problem,
                                "input": {"source": "input", "input": "main"},
                                "arguments": [],
                            }
                        ],
                    },
                }
            raw = json.dumps(
                {
                    "choices": [
                        {
                            "index": index,
                            "finish_reason": "stop",
                            "message": {
                                "content": json.dumps(result),
                                "reasoning": "Authored reasoning for the browser transport check.",
                            },
                            "logprobs": {"content": [{"token": json.dumps(result), "logprob": -.01}]},
                        }
                        for index in range(body.get("n", 1))
                    ]
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", seen, payloads
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.fixture(scope="module")
def server(tmp_path_factory, authored_model_transport):
    root = tmp_path_factory.mktemp("analytics-browser-server")
    executables = root / "without-node"
    executables.mkdir()
    (executables / "python3").symlink_to(sys.executable)
    # Native evidence inspects ELF dependencies; table construction queries
    # physical GPU memory. Neither utility introduces a Node runtime.
    for utility in ("ldd", "nvidia-smi"):
        executable = shutil.which(utility)
        if executable:
            (executables / utility).symlink_to(executable)
    assert shutil.which("node", path=str(executables)) is None
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "GRAPHMINE_ACCOUNTS_ENABLED": "false",
        "PATH": str(executables),
        "GRAPHMINE_LLM_ENABLED": "true",
        "GRAPHMINE_LLM_BASE_URL": authored_model_transport[0],
        "GRAPHMINE_AGENT_DATA_ROOT": str(root / "data"),
        "GRAPHMINE_BINARY": str(root / "no-native-binary"),
        "GRAPHMINE_API_TOKEN": "analytics-browser-secret",
        "GRAPHMINE_GRAPH_GPU_UUID": "",
        "GRAPHMINE_LLM_GPU_UUID": "",
        "GRAPHMINE_ALLOWED_ORIGINS": base,
        "PYTHONPATH": str(root)
        + os.pathsep
        + os.environ.get("GRAPHMINE_BROWSER_APP_PATH", str(ROOT / "agent")),
        "GRAPHMINE_TEST_REPOSITORY_ROOT": os.environ.get(
            "GRAPHMINE_TEST_RUNTIME_ROOT", str(ROOT)
        ),
    }
    (root / "browser_server_entry.py").write_text(
        "import os\nfrom pathlib import Path\nfrom graphmine_agent.api import create_app\nfrom graphmine_agent.config import Settings\napp=create_app(Settings.from_env(Path(os.environ['GRAPHMINE_TEST_REPOSITORY_ROOT'])))\n"
    )
    with (root / "server.log").open("w") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "browser_server_entry:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(150):
                if process.poll() is not None:
                    pytest.fail((root / "server.log").read_text())
                try:
                    with urlopen(base, timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail("Browser server did not start")
            yield base, root
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@pytest.fixture
def browser(server, tmp_path):
    firefox = (Path(os.getenv("GRAPHMINE_TEST_BROWSER_ROOT", "/snap/firefox/current/usr/lib/firefox")) / "firefox")
    driver_path = (Path(os.getenv("GRAPHMINE_TEST_BROWSER_ROOT", "/snap/firefox/current/usr/lib/firefox")) / "geckodriver")
    assert firefox.is_file() and driver_path.is_file(), (
        "The browser gate requires Firefox and geckodriver"
    )
    options = Options()
    options.add_argument("-headless")
    options.binary_location = str(firefox)
    options.set_preference("browser.download.folderList", 2)
    options.set_preference("browser.download.dir", str(tmp_path))
    options.set_preference("browser.helperApps.neverAsk.saveToDisk", "application/json")
    driver = webdriver.Firefox(
        options=options, service=Service(executable_path=str(driver_path))
    )
    driver.set_window_size(1500, 1050)
    driver.set_script_timeout(30)
    driver.get(server[0])
    # Let the initial unauthenticated request settle before installing a token;
    # its late 401 must not race the authenticated page's capability request.
    WebDriverWait(driver, 10).until(lambda d: d.find_element(By.ID, "connection-state").text == "Offline")
    driver.execute_script(
        "localStorage.setItem('graphmine.apiToken','analytics-browser-secret')"
    )
    driver.refresh()
    try:
        WebDriverWait(driver, 40).until(
            lambda d: (
                d.find_element(By.ID, "connection-state").get_attribute("data-state")
                == "ready"
            )
        )
        capture(driver, "domain-selection.png")
        driver.find_element(By.CSS_SELECTOR, '[data-domain="general"]').click()
        WebDriverWait(driver, 20).until(
            lambda d: d.execute_script(
                "return !!window.GraphMineWorkspace.state.session && !window.GraphMineWorkspace.state.busy"
            )
        )
        capture(driver, "workspace-overview.png")
        yield driver
    finally:
        driver.quit()


def typed_graph():
    ids = [0, "0", 9007199254740993, 9007199254740994, "isolated"]
    return {
        "graph": {
            "id": "typed-test",
            "directed": False,
            "allows_self_loops": False,
            "allows_parallel_edges": False,
        },
        "vertices": [
            {"id": value, "label": f"Node {i}"} for i, value in enumerate(ids)
        ],
        "edges": [
            {"id": i, "source": ids[a], "target": ids[b]}
            for i, (a, b) in enumerate([(0, 1), (1, 2), (2, 0), (2, 3)])
        ],
    }


def chat(browser):
    for dialog in browser.find_elements(By.ID, "database-workspace"):
        if dialog.is_displayed():
            browser.find_element(By.ID, "close-data-source").click()
    for selector in ["#activity-sidebar"]:
        if browser.find_element(By.CSS_SELECTOR, selector).is_displayed():
            browser.find_element(By.CSS_SELECTOR, selector + " [data-close-panel]").click()
    if not browser.find_element(By.ID, "workspace-view").is_displayed():
        browser.find_element(By.ID, "chat-page-link").click()
        WebDriverWait(browser, 15).until(
            lambda d: d.find_element(By.ID, "workspace-view").is_displayed()
        )


def manual(browser):
    chat(browser)
    question = browser.find_element(By.ID, "question")
    question.clear()
    question.send_keys("/calculate")
    WebDriverWait(browser, 5).until(lambda d: d.find_element(By.ID, "command-menu").is_displayed())
    browser.find_element(By.ID, "command-option-calculate").click()
    WebDriverWait(browser, 5).until(lambda d: d.find_element(By.ID, "problem-dialog").is_displayed())
    Select(browser.find_element(By.ID, "problem-select")).select_by_value("")


def choose_device(browser, value):
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, "#compute-settings > summary").click()
    Select(browser.find_element(By.ID, "device")).select_by_value(value)
    browser.find_element(By.CSS_SELECTOR, "#compute-settings > summary").click()


def upload(browser, tmp_path, graph=None, kind="graph", *, role="graph"):
    chat(browser)
    data_files(browser)
    before = browser.execute_script(
        "return window.GraphMineWorkspace.state.files.length"
    )
    active = browser.execute_script("return window.GraphMineWorkspace.state.active")
    notice = "Secondary graph ready" if role == "query_graph" else "Your data is ready"
    path = tmp_path / "typed-graph.json"
    path.write_text(json.dumps(graph or typed_graph()))
    browser.execute_script("document.getElementById('upload-settings').open = true")
    Select(browser.find_element(By.ID, "upload-kind")).select_by_value(kind)
    if kind == "graph":
        Select(browser.find_element(By.ID, "upload-role")).select_by_value(role)
    browser.find_element(By.ID, "source-file-upload").send_keys(str(path))
    WebDriverWait(browser, 30).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.files.length")
            == before + 1
            and notice in d.find_element(By.ID, "notice").text
        )
    )
    if role == "query_graph":
        assert browser.execute_script("return window.GraphMineWorkspace.state.active") == active
    if kind == "graph":
        WebDriverWait(browser, 10).until(
            lambda d: d.execute_script(
                "return window.GraphMineWorkspace.state.previews.has(window.GraphMineWorkspace.state.active)"
            )
        )


def data_files(browser):
    browser.find_element(By.ID, "data-page-link").click()
    WebDriverWait(browser, 15).until(
        lambda d: d.find_element(By.ID, "source-files-tab").is_displayed()
    )
    browser.find_element(By.ID, "source-files-tab").click()


def status(browser, expected):
    WebDriverWait(browser, 35).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.record?.status")
            == expected
            and (expected != "ready" or d.execute_script("return !GraphMineWorkspace.state.busy && !document.getElementById('approve-plan').disabled"))
        )
    )


def done(browser):
    status(browser, "completed")
    chat(browser)
    WebDriverWait(browser, 15).until(
        lambda d: d.execute_script("return !!window.GraphMineWorkspace.state.port")
    )
    browser.find_element(By.ID, "results-page-link").click()
    WebDriverWait(browser, 15).until(
        lambda d: d.find_element(By.ID, "results-view").is_displayed()
    )
    WebDriverWait(browser, 10).until(
        lambda d: d.execute_script(
            "return !window.GraphMineWorkspace.state.resultViewPending && (window.GraphMineWorkspace.state.graph === null || !!window.GraphMineWorkspace.state.cy)"
        )
    )


def values(browser):
    return browser.execute_script(
        "return window.GraphMineWorkspace.state.port.value.map(r=>[typeof r.vertex,String(r.vertex),r.score])"
    )


def capture(browser, name):
    browser.execute_async_script(
        "const done=arguments[0];requestAnimationFrame(()=>requestAnimationFrame(()=>done()));"
    )
    destination = Path(
        os.environ.get(
            "GRAPHMINE_BROWSER_ARTIFACTS", "/tmp/graphmine-analytics-browser"
        )
    )
    destination.mkdir(parents=True, exist_ok=True)
    browser.save_screenshot(str(destination / name))


def pick_first_option(browser, reload=False):
    WebDriverWait(browser, 45).until(lambda d: 1 <= len(d.find_elements(By.CSS_SELECTOR, "[data-pick-option]")) <= 2)
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    capture(browser, "phase2-two-options.png")
    if reload:
        browser.refresh()
        WebDriverWait(browser, 45).until(lambda d: 1 <= len(d.find_elements(By.CSS_SELECTOR, "[data-pick-option]")) <= 2)
        assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    button = browser.find_elements(By.CSS_SELECTOR, "[data-pick-option]")[0]
    WebDriverWait(browser, 15).until(lambda d: button.is_enabled())
    button.click()


@pytest.mark.parametrize("lost_response", [False, True])
def test_biclique_conversion_uses_confirmed_snapshot(browser, tmp_path, authored_model_transport, lost_response):
    graph = {
        "graph": {"id": "directed-biclique", "directed": True,
                  "allows_self_loops": False, "allows_parallel_edges": False},
        "vertices": [{"id": i, "type": "User" if i < 2 else "Business"} for i in range(4)],
        "edges": [{"id": f"{u}-{v}", "source": u, "target": v} for u in range(2) for v in range(2, 4)],
    }
    upload(browser, tmp_path, graph)
    chat(browser)
    original = browser.execute_script("return window.GraphMineWorkspace.state.active")
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys("Find all maximal bicliques.", Keys.ENTER)
    button = WebDriverWait(browser, 45).until(
        lambda d: d.find_element(By.CSS_SELECTOR, '#clarification-panel [data-choice^="Treat these connections"]')
    )
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    if lost_response:
        browser.execute_script("""
            const originalFetch = window.fetch;
            window.fetch = async (...args) => {
                const response = await originalFetch(...args);
                if (String(args[0]).endsWith('/analytics/plan')) {
                    window.fetch = originalFetch;
                    throw new TypeError('Simulated lost conversion response');
                }
                return response;
            };
        """)
    button.click()
    pick_first_option(browser)
    status(browser, "completed")
    assert authored_model_transport[1][start:] == ["family", "route", "clarify"]
    WebDriverWait(browser, 15).until(lambda d: d.execute_script("return !!window.GraphMineWorkspace.state.result"))
    state = browser.execute_script("""
        const s = window.GraphMineWorkspace.state;
        return {inputs:s.record.input_files, plan:s.record.validation.plan,
                result:s.result.steps.answer || Object.values(s.result.steps)[0]};
    """)
    converted_alias = state["plan"]["steps"][0]["input"]["input"]
    assert state["inputs"][converted_alias]["file_id"] != original
    assert state["inputs"]["main"]["file_id"] == original
    assert state["result"]["result"]["result"]["total_count"] == 1
    assert len(state["result"]["result"]["parameters"]["left_partition"]) == 2


def test_two_preparations_keep_the_saved_analysis_inputs(browser, tmp_path):
    graph = {"graph": {"id": "two-preparations", "directed": True,
                       "allows_self_loops": False, "allows_parallel_edges": False},
             "vertices": [{"id": i, "type": "User" if i < 2 else "Business"} for i in range(4)],
             "edges": [{"id": f"{u}-{v}", "source": u, "target": v} for u in range(2) for v in range(2, 4)]}
    upload(browser, tmp_path, graph)
    chat(browser)
    original = browser.execute_script("return window.GraphMineWorkspace.state.active")
    browser.find_element(By.ID, "question").send_keys("Count all maximal bicliques.", Keys.ENTER)
    WebDriverWait(browser, 30).until(lambda d: d.find_element(By.CSS_SELECTOR, '[data-choice^="Use an undirected copy"]')).click()
    WebDriverWait(browser, 30).until(lambda d: d.find_element(By.CSS_SELECTOR, '[data-choice*="as the two sides"]')).click()
    assert browser.execute_script("return GraphMineWorkspace.state.workflows.length") == 0
    pick_first_option(browser)
    done(browser)
    record = browser.execute_script("return window.GraphMineWorkspace.state.record")
    steps = {step["problem"]: step for step in record["validation"]["plan"]["steps"]}
    assert set(steps) == {"maximal-biclique-counting"}
    assert record["input_files"]["main"]["file_id"] == original
    alias = steps["maximal-biclique-counting"]["input"]["input"]
    assert alias == "prepared_2" and record["input_files"][alias]["file_id"] != original
    assert browser.execute_script("return window.GraphMineWorkspace.state.result.steps[arguments[0]].result.ports.count.value", steps["maximal-biclique-counting"]["id"]) == 1


def test_clarification_at_composer_survives_reload_accepts_text_and_tracks_each_call(browser, tmp_path, authored_model_transport):
    upload(browser, tmp_path)
    chat(browser)
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys("Run k-cliques.", Keys.ENTER)
    WebDriverWait(browser, 45).until(lambda d: d.find_element(By.ID, "clarification-panel").is_displayed())
    assert browser.execute_script("return document.querySelector('#question-form').contains(document.querySelector('#clarification-panel'))")
    assert "What value" in browser.find_element(By.ID, "clarification-question").text
    assert "What value" not in browser.find_element(By.ID, "messages").text
    browser.refresh()
    WebDriverWait(browser, 30).until(lambda d: d.find_element(By.ID, "clarification-panel").is_displayed())
    browser.find_element(By.ID, "question").send_keys("1", Keys.ENTER)
    WebDriverWait(browser, 30).until(lambda d: d.find_element(By.CSS_SELECTOR, '.clarification-error').is_displayed())
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    # Polling must preserve a partially written free answer and its focus.
    browser.find_element(By.ID, "question").send_keys("3")
    browser.execute_async_script("setTimeout(arguments[0], 2200)")
    assert browser.find_element(By.ID, "question").get_attribute("value") == "3"
    browser.set_window_size(500, 850)
    assert browser.execute_script("return document.documentElement.scrollWidth <= innerWidth")
    browser.find_element(By.ID, "question").send_keys(Keys.ENTER)
    pick_first_option(browser, reload=True)
    status(browser, "completed")
    assert authored_model_transport[1][start:] == ["family", "route", "clarify"]
    browser.find_element(By.ID, "toggle-activity").click()
    assert "Authored reasoning" not in browser.find_element(By.ID, "activity-list").text
    # Both real call IDs retain their reasoning; invalid/valid numeric answers
    # and option selection add no fake model calls.
    assert browser.execute_script("return window.GraphMineWorkspace.state.events.filter(e => e.type === 'workflow.model_call' && ['route','clarify'].includes(e.payload.stage)).length") == 2


def test_pending_composer_question_can_be_cancelled(browser, tmp_path, authored_model_transport):
    upload(browser, tmp_path)
    chat(browser)
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys("Run k-cliques.", Keys.ENTER)
    WebDriverWait(browser, 45).until(lambda d: d.find_element(By.CSS_SELECTOR, '[data-cancel-clarification]')).click()
    WebDriverWait(browser, 30).until(lambda d: not d.find_element(By.ID, "clarification-panel").is_displayed())
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    assert authored_model_transport[1][start:] == ["family", "route", "clarify"]


def test_new_query_input_can_be_confirmed_with_free_text(browser, tmp_path, authored_model_transport):
    upload(browser, tmp_path)
    chat(browser)
    original = browser.execute_script("return window.GraphMineWorkspace.state.active")
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys("Run subgraph-isomorphism.", Keys.ENTER)
    WebDriverWait(browser, 45).until(lambda d: d.find_element(By.ID, 'clarification-panel').is_displayed())
    query = {"graph": {"id": "query", "directed": False, "allows_self_loops": False, "allows_parallel_edges": False},
             "vertices": [{"id": "query-vertex"}], "edges": []}
    upload(browser, tmp_path, query, role="query_graph")
    chat(browser)
    browser.find_element(By.ID, "question").send_keys("Use the newly uploaded Secondary graph.", Keys.ENTER)
    WebDriverWait(browser, 45).until(lambda d: 1 <= len(d.find_elements(By.CSS_SELECTOR, '[data-pick-option]')) <= 2)
    saved = browser.execute_script("return window.GraphMineWorkspace.state.events.filter(e=>e.type==='workflow.chat' && e.payload.role==='assistant').at(-1).payload")
    assert saved["inputs"]["main"]["file_id"] == original
    assert saved["clarification_context"]["bindings"]["query_graph"] == {"input": "added_input"}
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    assert authored_model_transport[1][start:] == ["family", "route", "clarify"]


def test_lookup_family_filters_and_links_original_ids(browser, tmp_path):
    upload(browser, tmp_path)
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "node-lookup"
    )
    browser.find_element(
        By.CSS_SELECTOR, "#problem-parameters details summary"
    ).click()
    field = browser.find_element(By.ID, "parameter-vertex_filters")
    field.clear()
    field.send_keys('[{"field":"id","op":"eq","value":"0"}]')
    browser.find_element(By.ID, "use-problem").click()
    done(browser)
    Select(browser.find_element(By.ID, "result-port")).select_by_value("rows")
    WebDriverWait(browser, 15).until(lambda d: d.execute_script(
        "return GraphMineWorkspace.state.resultView?.port === 'rows' && !GraphMineWorkspace.state.busy"
    ))
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.rows.map(r=>[typeof r.id,String(r.id)])"
    ) == [["string", "0"]]
    browser.find_element(
        By.CSS_SELECTOR, '#result-table tr[data-result-row="0"] button'
    ).click()
    WebDriverWait(browser, 15).until(lambda d: d.execute_script(
        "return GraphMineWorkspace.state.resultView?.index === 0 && GraphMineWorkspace.state.cy?.nodes().length === 1"
    ))
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.cy.nodes().map(n=>n.id())"
    ) == ["s:0"]
    # Viewing an item does not select its entities for follow-up work.
    assert browser.execute_script("return GraphMineWorkspace.state.selected.size") == 0
    capture(browser, "query-lookup-linked.png")


def test_aggregate_exact_values_and_query_truncation_views(browser, tmp_path):
    graph = typed_graph()
    graph["graph"]["directed"] = True
    for edge, weight in zip(graph["edges"], [0.1, 0.2, 0.3, 0.4], strict=True):
        edge["weight"] = weight
    upload(browser, tmp_path, graph)
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "graph-aggregate"
    )
    browser.find_element(
        By.CSS_SELECTOR, "#problem-parameters details summary"
    ).click()
    Select(browser.find_element(By.ID, "parameter-metric")).select_by_value('"avg"')
    browser.find_element(By.ID, "parameter-field").send_keys("weight")
    browser.find_element(By.ID, "parameter-group_by").send_keys("vertex")
    browser.find_element(By.ID, "use-problem").click()
    done(browser)
    assert "≈" in browser.find_element(By.ID, "result-table").text
    assert (
        "numerators and denominators" in browser.find_element(By.ID, "table-scope").get_attribute("textContent")
    )
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.port.exact_score_field"
        )
        == "exact_value"
    )
    capture(browser, "query-aggregate-exact.png")
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "node-lookup"
    )
    browser.find_element(
        By.CSS_SELECTOR, "#problem-parameters details summary"
    ).click()
    browser.find_element(By.ID, "parameter-result_limit").send_keys("1")
    previous_workflow = browser.execute_script(
        "return window.GraphMineWorkspace.state.record.id"
    )
    browser.find_element(By.ID, "use-problem").click()
    WebDriverWait(browser, 20).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.record?.id")
            != previous_workflow
        )
    )
    done(browser)
    assert "Add filters" in browser.find_element(
        By.ID, "result-completeness"
    ).get_attribute("textContent")
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.port.complete")
        is False
    )


def test_expert_review_edit_linked_views_and_large_ids(browser, tmp_path):
    upload(browser, tmp_path)
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "degree-centrality"
    )
    browser.find_element(By.ID, "use-problem").click()
    status(browser, "ready")
    assert browser.execute_script("return JSON.parse(document.getElementById('plan-editor').value).steps[0].problem") == "degree-centrality"
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.result") is None
    )
    assert (
        browser.execute_script(
            "return Object.keys(window.GraphMineWorkspace.state.record.steps).length"
        )
        == 0
    )
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert values(browser) == [
        ["number", "0", 0.5],
        ["string", "0", 0.5],
        ["bigint", "9007199254740993", 0.75],
        ["bigint", "9007199254740994", 0.25],
        ["string", "isolated", 0],
    ]
    target = browser.find_element(
        By.CSS_SELECTOR, '#result-table tr[data-result-row="2"] button'
    )
    target.send_keys(Keys.ENTER)
    WebDriverWait(browser, 15).until(lambda d: d.execute_script("return GraphMineWorkspace.state.resultView?.index === 2 && !GraphMineWorkspace.state.resultViewPending"))
    assert browser.execute_script(
        "return GraphMineWorkspace.state.resultView.selected_vertices.map(v => [typeof v, String(v)])"
    ) == [["bigint", "9007199254740993"]]
    browser.find_element(By.CSS_SELECTOR, '#chart [data-result-row="1"]').click()
    WebDriverWait(browser, 15).until(lambda d: d.execute_script("return GraphMineWorkspace.state.resultView?.index === 1 && !GraphMineWorkspace.state.resultViewPending"))
    assert browser.execute_script(
        "return GraphMineWorkspace.state.resultView.selected_vertices.map(v => [typeof v, String(v)])"
    ) == [["string", "0"]]
    browser.execute_script("document.getElementById('evidence-panel').scrollIntoView()")
    capture(browser, "linked-results-desktop.png")
    chat(browser)
    browser.find_element(By.ID, "open-visual-editor").click()
    WebDriverWait(browser, 5).until(lambda d: d.find_element(By.ID, "visual-editor").is_displayed())
    Select(browser.find_element(By.ID, "visual-analysis-normalized")).select_by_value("false")
    browser.find_element(By.ID, "visual-save").click()
    WebDriverWait(browser, 15).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.record.revision")
            == 2
        )
    )
    status(browser, "ready")
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.result") is None
    )
    assert "no new result" in browser.find_element(
        By.ID, "result-completeness"
    ).get_attribute("textContent")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert [r[2] for r in values(browser)] == [2, 2, 3, 1, 0]
    browser.find_element(By.CSS_SELECTOR, "#result-download-menu > summary").click()
    browser.find_element(By.ID, "download-result").click()
    WebDriverWait(browser, 10).until(
        lambda _: bool(list(tmp_path.glob("graphmine-*.json")))
    )
    exported = json.loads(next(tmp_path.glob("graphmine-*.json")).read_text())
    assert (
        exported["steps"]["analysis"]["result"]["ports"]["scores"]["value"][2]["vertex"]
        == 9007199254740993
    )
    # Use Firefox's supported narrow desktop viewport, checking its actual
    # width. This exercises the mobile breakpoint without claiming emulation
    # of a 390-pixel phone (desktop Firefox enforces a larger window minimum).
    browser.set_window_size(500, 844)
    WebDriverWait(browser, 5).until(
        lambda d: d.execute_script(
            "return innerWidth <= 760 && document.documentElement.scrollWidth <= innerWidth"
        )
    )
    browser.execute_script("document.getElementById('evidence-panel').scrollIntoView()")
    capture(browser, "linked-results-mobile.png")
    dimensions = browser.execute_script(
        """return {viewport: innerWidth, content: document.documentElement.scrollWidth,
        outside: [...document.querySelectorAll('body *')].filter(e =>
        e.getBoundingClientRect().right > innerWidth + 1).slice(0,15).map(e =>
        [e.tagName, e.id, e.className, e.getBoundingClientRect().right])};"""
    )
    assert dimensions["viewport"] <= 760, dimensions
    assert dimensions["content"] <= dimensions["viewport"], dimensions
    assert browser.execute_script("""
        const cy=window.GraphMineWorkspace.state.cy, box=cy.elements().renderedBoundingBox();
        return cy.nodes().length===5 && box.x1>=0 && box.y1>=0 && box.x2<=cy.width() && box.y2<=cy.height();
    """)


def test_expert_dependent_plan_and_incomplete_output(browser, tmp_path):
    upload(browser, tmp_path)
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {
                "id": "core",
                "problem": "k-core",
                "input": {"input": "main"},
                "parameters": {"requested_k": 2},
                "bindings": {},
            },
            {
                "id": "sub",
                "problem": "induced-subgraph",
                "input": {"input": "main"},
                "parameters": {"mode": "induced"},
                "bindings": {"vertices_or_seeds": {"step": "core", "port": "vertices"}},
            },
            {
                "id": "rank",
                "problem": "pagerank",
                "input": {"step": "sub", "port": "graph"},
                "parameters": {},
                "bindings": {},
            },
        ],
    }
    editor = browser.find_element(By.ID, "plan-editor")
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    assert len(browser.find_elements(By.CSS_SELECTOR, ".workflow-step")) == 3
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert [r[2] for r in values(browser)] == pytest.approx([1 / 3] * 3)
    assert "3 vertices" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.cy.nodes().map(n=>n.id())"
    ) == ["i:0", "s:0", "i:9007199254740993"]
    chat(browser)
    browser.execute_script("document.getElementById('workflow-panel').scrollIntoView()")
    capture(browser, "dependent-workflow.png")
    plan["steps"] = [
        {
            "id": "pairs",
            "problem": "k-cliques",
            "input": {"input": "main"},
            "parameters": {"k": 2, "mode": "enumerate", "result_limit": 1},
            "bindings": {},
        }
    ]
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    WebDriverWait(browser, 15).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.record.revision")
            == 2
        )
    )
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert "incomplete" in browser.find_element(
        By.ID, "result-completeness"
    ).get_attribute("textContent")
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.result.complete")
        is False
    )
    assert "1 of 1 items" in browser.find_element(By.ID, "table-count").text


def test_normal_mode_paging_and_complete_saved_view_fixed_renderers(browser, tmp_path):
    graph = {
        "graph": {
            "id": "large-preview",
            "directed": False,
            "allows_self_loops": False,
            "allows_parallel_edges": False,
        },
        "vertices": [{"id": i} for i in range(502)],
        "edges": [{"id": i, "source": 501, "target": i} for i in range(501)],
    }
    upload(browser, tmp_path, graph)
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "degree-centrality"
    )
    browser.find_element(By.ID, "use-problem").click()
    done(browser)
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.record.mode")
        == "normal"
    )
    Select(browser.find_element(By.ID, "graph-layout")).select_by_value("circle")
    assert "502 vertices" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")
    browser.find_element(By.CSS_SELECTOR, '#chart [data-result-row="501"]').click()
    WebDriverWait(browser, 10).until(lambda d: d.execute_script("return GraphMineWorkspace.state.resultView?.index === 501 && !GraphMineWorkspace.state.resultViewPending"))
    assert browser.execute_script("return GraphMineWorkspace.state.cy.getElementById('i:501').length") == 1
    browser.find_element(By.ID, "table-next").click()
    assert browser.find_element(By.ID, "table-page").text == "2 / 17"
    browser.find_element(By.ID, "table-search").send_keys("vertex:501")
    assert browser.find_element(By.ID, "table-page").text == "1 / 1"
    assert browser.execute_script("return typeof window.vega") == "undefined"
    assert browser.execute_script(
        "return Array.from(document.scripts).map(s=>s.src).every(s=>!s.includes('vega'))"
    )
    chat(browser)
    browser.find_element(By.ID, "nav-new-chat").click()
    WebDriverWait(browser, 10).until(
        lambda d: d.execute_script(
            "return window.GraphMineWorkspace.state.session===null"
        )
    )
    assert "Upload a graph" in browser.find_element(
        By.ID, "result-completeness"
    ).get_attribute("textContent")
    assert not browser.find_element(By.ID, "download-result").is_enabled()
    assert not browser.find_elements(
        By.CSS_SELECTOR, "#result-table tr[data-result-row]"
    )


def test_pattern_input_can_bind_another_uploaded_graph(browser, tmp_path):
    upload(browser, tmp_path)
    data_id = browser.execute_script("return window.GraphMineWorkspace.state.active")
    query = {
        "graph": {
            "id": "edge-pattern",
            "directed": False,
            "allows_self_loops": False,
            "allows_parallel_edges": False,
        },
        "vertices": [{"id": "u"}, {"id": "v"}],
        "edges": [{"id": "uv", "source": "u", "target": "v"}],
    }
    upload(browser, tmp_path, query, role="query_graph")
    data_files(browser)
    Select(browser.find_element(By.ID, "active-input")).select_by_value(data_id)
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "subgraph-isomorphism"
    )
    Select(
        browser.find_element(By.CSS_SELECTOR, '[data-binding-parameter="query_graph"]')
    ).select_by_value("data_2")
    browser.find_element(By.ID, "use-problem").click()
    done(browser)
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.record.validation.plan.steps[0].bindings.query_graph.input"
        )
        == "data_2"
    )
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.result.steps.analysis.result.ports.matches.value.length"
        )
        == 8
    )


def test_collection_patterns_have_independent_graph_views_and_can_feed_workflow(
    browser, tmp_path
):
    source = typed_graph()
    source["vertices"] = source["vertices"][:3]
    source["edges"] = source["edges"][:3]
    other = json.loads(json.dumps(source))
    other["graph"]["id"] = "path"
    other["edges"].pop()
    upload(
        browser,
        tmp_path,
        {"dataset_id": "observations", "graphs": [source, other]},
        kind="graph_collection",
    )
    assert "Each collection member" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")
    assert browser.execute_script("return window.GraphMineWorkspace.state.cy") is None
    manual(browser)
    Select(browser.find_element(By.ID, "problem-select")).select_by_value(
        "frequent-subgraphs"
    )
    browser.find_element(By.ID, "parameter-minimum_support_fraction").send_keys("1")
    browser.find_element(By.ID, "parameter-maximum_edges").send_keys("2")
    browser.find_element(By.ID, "use-problem").click()
    done(browser)
    rows = browser.execute_script(
        "return window.GraphMineWorkspace.state.rows.map(r=>[r.vertex_count,r.edge_count,r.support_graph_count,r.support_fraction])"
    )
    assert sorted(rows) == [[2, 1, 2, 1], [3, 1, 2, 1], [3, 2, 2, 1]]
    assert "Pattern-local IDs" in browser.execute_script("return GraphMineWorkspace.state.resultView.note")
    for index in range(3):
        browser.find_element(
            By.CSS_SELECTOR, f'#result-table [data-result-row="{index}"] button'
        ).click()
        observed = browser.execute_script(
            "const s=window.GraphMineWorkspace.state;return [s.graph.vertices.length,s.graph.edges.length,s.cy.nodes().map(n=>n.id()),s.patternId===s.rows[arguments[0]].pattern_id]",
            index,
        )
        assert observed[:2] == rows[index][:2]
        assert observed[2] == [f"i:{i}" for i in range(rows[index][0])]
        assert observed[3]
        selected = browser.find_elements(
            By.CSS_SELECTOR, '#result-table tr[aria-selected="true"]'
        )
        assert len(selected) == 1 and selected[0].get_attribute(
            "data-result-row"
        ) == str(index)
    capture(browser, "frequent-pattern-graph.png")
    # A fixed selector supplies a graph to another registered calculation.
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    plan = browser.execute_script(
        "return window.GraphMineWorkspace.state.record.validation.workflow_plan"
    )
    selected_index = next(i for i, row in enumerate(rows) if row[:2] == [3, 2])
    plan["steps"].append(
        {
            "id": "degree",
            "problem": "degree-centrality",
            "input": {
                "step": plan["steps"][0]["id"],
                "port": "patterns",
                "select": {"kind": "pattern_graph", "index": selected_index},
            },
            "parameters": {},
            "bindings": {},
        }
    )
    editor = browser.find_element(By.ID, "plan-editor")
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert sorted(row[2] for row in values(browser)) == [0.5, 0.5, 1]
    assert "3 vertices" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")


def test_mni_pattern_images_and_count_only_output(browser, tmp_path):
    source = typed_graph()
    source["vertices"] = source["vertices"][:3]
    source["edges"] = source["edges"][:3]
    for vertex in source["vertices"]:
        vertex["label"] = "same"
    upload(browser, tmp_path, source)
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {
                "id": "mni",
                "problem": "single-graph-frequent-subgraphs",
                "input": {"input": "main"},
                "bindings": {},
                "parameters": {
                    "minimum_image_support": 3,
                    "max_pattern_edges": 3,
                    "match_mode": "induced",
                    "output_mode": "patterns",
                    "include_images": True,
                },
            },
        ],
    }
    editor = browser.find_element(By.ID, "plan-editor")
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.rows.map(r=>r.minimum_image_support)"
    ) == [3, 3, 3]
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.rows[0].images[0].host_vertices.map(v=>[typeof v,String(v)])"
    ) == [["number", "0"], ["string", "0"], ["bigint", "9007199254740993"]]
    plan["steps"][0]["parameters"].update(output_mode="count", include_images=False)
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert [
        option.get_attribute("value")
        for option in browser.find_elements(By.CSS_SELECTOR, "#result-port option")
    ] == ["count"]
    assert browser.find_element(By.CSS_SELECTOR, "#metrics strong").get_attribute("textContent") == "3"
    assert "Canonical pattern" not in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")


def test_graph_comparison_exact_cost_and_edit_script_views(browser, tmp_path):
    a = typed_graph()
    a["vertices"] = a["vertices"][:3]
    a["edges"] = a["edges"][:2]
    for row in a["vertices"]:
        row["label"] = "A"
    for row in a["edges"]:
        row["type"] = "x"
    b = json.loads(json.dumps(a))
    b["graph"]["id"] = "target"
    b["vertices"].append({"id": 9007199254740994, "label": "A"})
    b["edges"].append(
        {"id": "new", "source": 9007199254740993, "target": 9007199254740994}
    )
    for edge, category in zip(b["edges"], ["y", "x", "y"], strict=True):
        edge["type"] = category
    upload(browser, tmp_path, a)
    upload(browser, tmp_path, b)
    first_input = browser.execute_script(
        "return window.GraphMineWorkspace.state.files[0].id"
    )
    data_files(browser)
    Select(browser.find_element(By.ID, "active-input")).select_by_value(first_input)
    WebDriverWait(browser, 10).until(
        lambda d: (
            d.execute_script(
                "return window.GraphMineWorkspace.state.graph?.vertices.length"
            )
            == 3
        )
    )
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {
                "id": "compare",
                "problem": "graph-edit-distance",
                "input": {"input": "main"},
                "bindings": {"other_graph": {"input": "data_2"}},
                "parameters": {
                    "edit_costs": {"edge_substitution": 1e-200, "edge_insertion": 0}
                },
            },
        ],
    }
    editor = browser.find_element(By.ID, "plan-editor")
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert browser.find_element(By.CSS_SELECTOR, "#answer-metrics strong").text == "≈ 1"
    assert "Display rounded" in browser.find_element(By.ID, "answer-metrics").text
    assert browser.execute_script(
        "const v=window.GraphMineWorkspace.state.port.value;return [typeof v.numerator,String(v.numerator),String(v.denominator)]"
    ) == ["string", str(10**200 + 1), str(10**200)]
    browser.execute_script(
        "document.getElementById('result-controls').scrollIntoView()"
    )
    capture(browser, "graph-edit-cost.png")
    Select(browser.find_element(By.ID, "result-port")).select_by_value("edits")
    WebDriverWait(browser, 10).until(
        lambda d: (
            d.execute_script("return window.GraphMineWorkspace.state.port.type")
            == "table"
        )
    )
    assert "vertex_insertion" in browser.find_element(By.ID, "result-table").text
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.rows.some(r=>r.vertex_record && typeof r.vertex_record.id==='bigint')"
    )
    browser.execute_script(
        "document.getElementById('result-controls').scrollIntoView()"
    )
    capture(browser, "graph-edit-script.png")
    plan["steps"] = [
        {
            "id": "common",
            "problem": "maximum-common-subgraph",
            "input": {"input": "main"},
            "bindings": {"other_graph": {"input": "data_2"}},
            "parameters": {},
        },
        {
            "id": "degree",
            "problem": "degree-centrality",
            "input": {"step": "common", "port": "graph"},
            "parameters": {},
            "bindings": {},
        },
    ]
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert "2 vertices" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")
    assert len(values(browser)) == 2
    assert browser.execute_script(
        "return window.GraphMineWorkspace.state.cy.nodes().map(n=>n.id()).every(k=>['i:0','s:0','i:9007199254740993'].includes(k))"
    )


def test_lossless_json_rejects_invalid_values_and_preserves_export(browser):
    result = browser.execute_script("""
      const w=window.AnalyticsWire;
      const input='{"v":[0,"0",9007199254740993,9007199254740994],"__proto__":{"p":true}}';
      const value=w.parse(input);
      return [w.stringify(value),value.v.map(w.idKey),Object.getPrototypeOf(value)===null,({}).p===undefined];
    """)
    assert json.loads(result[0])["v"] == [0, "0", 9007199254740993, 9007199254740994]
    assert result[1] == ["i:0", "s:0", "i:9007199254740993", "i:9007199254740994"]
    assert result[2:] == [True, True]
    rejected = browser.execute_script(
        """return ['[1,]','{"x":1,}','01','1e999','undefined','[NaN]','\\u00a0{}'].every(x=>{try{window.AnalyticsWire.parse(x);return false}catch{return true}})"""
    )
    assert rejected


def test_force_layout_displays_computed_coordinates_with_explicit_projection(
    browser, tmp_path
):
    upload(browser, tmp_path)
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    coordinates = [[0, 0, 0], [1, 0, 1], [0, 2, 3], [-1, 0, 1], [3, 3, 0]]
    ids = [v["id"] for v in typed_graph()["vertices"]]
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {
                "id": "drawing",
                "problem": "force-directed-layout",
                "input": {"input": "main"},
                "bindings": {},
                "parameters": {
                    "iterations": 0,
                    "dimensions": 3,
                    "initial_positions": [
                        {"vertex": v, "value": p}
                        for v, p in zip(ids, coordinates, strict=True)
                    ],
                },
            }
        ],
    }
    editor = browser.find_element(By.ID, "plan-editor")
    chat(browser)
    editor.clear()
    editor.send_keys(json.dumps(plan))
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert (
        Select(
            browser.find_element(By.ID, "graph-layout")
        ).first_selected_option.get_attribute("value")
        == "computed"
    )
    assert "XY projection of 3D" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")
    stored = browser.execute_script(
        "return window.GraphMineWorkspace.state.port.value.map(r=>r.coordinates)"
    )
    assert stored == coordinates
    displayed = browser.execute_script(
        "return window.GraphMineWorkspace.state.cy.nodes().map(n=>[n.position('x'),n.position('y')])"
    )
    scale = displayed[1][0] / coordinates[1][0]
    assert scale > 0
    for actual, expected in zip(displayed, coordinates, strict=True):
        assert actual == pytest.approx([expected[0] * scale, expected[1] * scale])
    Select(browser.find_element(By.ID, "graph-layout")).select_by_value("circle")
    assert "for display only" in browser.find_element(
        By.ID, "preview-scope"
    ).get_attribute("textContent")


def test_reply_without_input_and_description_need_no_workflow(browser, tmp_path, authored_model_transport):
    chat(browser)
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys("What is a k-core?", Keys.ENTER)
    WebDriverWait(browser, 30).until(lambda d: "A k-core retains vertices" in d.find_element(By.ID, "messages").text)
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    assert authored_model_transport[1][start:] == ["family", "route"]
    browser.find_element(By.CSS_SELECTOR, "#messages .answer-details").click()
    assert browser.find_element(By.ID, "activity-sidebar").is_displayed()
    assert "k-core" in browser.find_element(By.ID, "messages").text
    upload(browser, tmp_path)
    chat(browser)
    browser.find_element(By.ID, "question").send_keys("How many vertices are loaded?", Keys.ENTER)
    WebDriverWait(browser, 30).until(lambda d: "contains 5 vertices" in d.find_element(By.ID, "messages").text)
    assert browser.execute_script("return window.GraphMineWorkspace.state.workflows.length") == 0
    assert authored_model_transport[1][start:] == ["family", "route", "family", "route"]
    browser.find_element(By.ID, "toggle-activity").click()
    assert not browser.find_elements(By.CSS_SELECTOR, "#activity-list .reasoning-record")
    # The documentation reply invokes a writer in addition to the four
    # routing calls. The input count comes directly from recorded facts.
    assert browser.execute_script(
        "return GraphMineWorkspace.state.events.filter(e => e.type === 'workflow.model_call')"
        ".map(e => e.payload.stage)"
    ) == ["family", "route", "answer", "family", "route"]
    assert browser.find_element(By.ID, "reasoning-count").text == "5"
    assert browser.find_elements(By.CSS_SELECTOR, '#activity-list [data-stage="grounding"][data-state="done"]')
    capture(browser, "phase2-code-facts.png")


def test_question_waits_for_relevant_options_then_runs_without_planning_call(
    browser, tmp_path, authored_model_transport
):
    upload(browser, tmp_path)
    choose_device(browser, "cpu")
    start = len(authored_model_transport[1])
    browser.find_element(By.ID, "question").send_keys(
        "How many three-way connections are in this data?"
    )
    browser.find_element(By.ID, "plan-question").click()
    pick_first_option(browser, reload=True)
    done(browser)
    assert authored_model_transport[1][start:] == ["family", "route"]
    chat(browser)
    browser.find_element(By.ID, "toggle-activity").click()
    assert (
        "Authored reasoning"
        not in browser.find_element(By.ID, "activity-list").text
    )
    assert (
        "How many three-way connections" in browser.find_element(By.ID, "messages").text
    )
    assert browser.find_element(By.ID, "reasoning-count").text == "2"
    browser.find_element(By.CSS_SELECTOR, "#activity-sidebar [data-close-panel]").click()
    browser.find_element(By.ID, "results-page-link").click()
    assert (
        browser.execute_script("return window.GraphMineWorkspace.state.port.value") == 1
    )
    assert (
        browser.execute_script(
            "return Object.values(window.GraphMineWorkspace.state.result.steps)[0].result.backend.device"
        )
        == "cpu"
    )


def test_domain_chat_reasoning_persists_and_results_have_their_own_page(
    browser, tmp_path, authored_model_transport
):
    browser.find_element(By.ID, "nav-new-chat").click()
    WebDriverWait(browser, 10).until(
        lambda d: d.find_element(By.ID, "domain-view").is_displayed()
    )
    assert not browser.find_element(By.ID, "workspace-view").is_displayed()
    browser.find_element(By.CSS_SELECTOR, ".conversation-options summary").click()
    browser.find_element(By.ID, "session-name").send_keys("Account network review")
    browser.find_element(By.CSS_SELECTOR, '[data-domain="fraud_detection"]').click()
    WebDriverWait(browser, 15).until(
        lambda d: d.execute_script(
            "return window.GraphMineWorkspace.state.session?.domain_id === 'fraud_detection' && !window.GraphMineWorkspace.state.busy"
        )
    )
    assert "fraud" in browser.find_element(By.ID, "chat-domain-label").text.lower()
    assert not browser.find_elements(By.CSS_SELECTOR, "[data-family], #family-cards")
    upload(browser, tmp_path)
    chat(browser)
    start = len(authored_model_transport[2])
    question = "Count triangles in these accounts."
    # Lose the response after the real server has accepted and planned the turn.
    # Recovery must read saved events, not run the model request a second time.
    browser.execute_script("""
        const originalFetch = window.fetch;
        window.fetch = async (...args) => {
            const response = await originalFetch(...args);
            if (String(args[0]).endsWith('/analytics/plan')) {
                window.fetch = originalFetch;
                throw new TypeError('Simulated lost planning response');
            }
            return response;
        };
    """)
    browser.find_element(By.ID, "question").send_keys(question, Keys.ENTER)
    pick_first_option(browser)
    status(browser, "completed")
    browser.find_element(By.ID, "toggle-activity").click()
    WebDriverWait(browser, 15).until(
        lambda d: d.find_element(By.ID, "reasoning-count").text == "3"
    )
    calls = (
        "return GraphMineWorkspace.state.events.filter(e => e.type === 'workflow.model_call')"
        ".map(e => [e.payload.stage, e.payload.call_id])"
    )
    recorded = browser.execute_script(calls)
    assert [stage for stage, _ in recorded] == ["family", "route", "answer"]
    assert browser.find_element(By.ID, "workspace-view").is_displayed()
    assert not browser.find_element(By.ID, "results-view").is_displayed()
    assert question in browser.find_element(By.ID, "messages").text
    WebDriverWait(browser, 15).until(lambda d: any(
        text in d.find_element(By.ID, "messages").text.casefold()
        for text in ("count: 1", "count is 1")
    ))
    assert len(authored_model_transport[2][start:]) == 2
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.workflows.length"
        )
        == 1
    )
    assert all(
        payload["domain"]["id"] == "fraud_detection"
        for payload in authored_model_transport[2][start:] if payload["stage"] == "route"
    )
    assert not browser.find_elements(By.CSS_SELECTOR, "#activity-list .reasoning-record")
    assert "Authored reasoning" not in browser.find_element(By.ID, "activity-list").text
    assert browser.find_elements(By.CSS_SELECTOR, "#activity-list .activity-step")
    capture(browser, "domain-chat-reasoning.png")
    browser.find_element(By.CSS_SELECTOR, "#activity-sidebar [data-close-panel]").click()
    link = browser.find_element(By.CSS_SELECTOR, "#messages .result-link")
    link.click()
    WebDriverWait(browser, 15).until(
        lambda d: d.find_element(By.ID, "results-view").is_displayed()
    )
    assert "/results/" in browser.current_url
    assert not browser.find_element(By.ID, "workspace-view").is_displayed()
    capture(browser, "separate-results-page.png")
    url = browser.current_url
    browser.refresh()
    WebDriverWait(browser, 40).until(
        lambda d: (
            d.find_element(By.ID, "results-view").is_displayed()
            and d.find_element(By.ID, "download-result").is_enabled()
        )
    )
    assert browser.current_url == url
    assert browser.find_element(By.ID, "result-port").get_attribute("value") == "count"
    assert "1" in browser.find_element(By.ID, "answer-metrics").text
    browser.find_element(By.ID, "back-to-chat").click()
    WebDriverWait(browser, 10).until(
        lambda d: d.find_element(By.ID, "workspace-view").is_displayed()
    )
    assert question in browser.find_element(By.ID, "messages").text
    browser.find_element(By.ID, "toggle-activity").click()
    assert browser.find_element(By.ID, "reasoning-count").text == "3"
    assert browser.execute_script(calls) == recorded
    browser.find_element(By.CSS_SELECTOR, "#activity-sidebar [data-close-panel]").click()
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.session.domain_id"
        )
        == "fraud_detection"
    )
    browser.set_window_size(500, 844)
    WebDriverWait(browser, 10).until(
        lambda d: d.execute_script(
            "return innerWidth <= 760 && document.documentElement.scrollWidth <= innerWidth"
        )
    )
    capture(browser, "domain-chat-mobile.png")


def test_native_csv_projection_preserves_ids_and_computes_in_browser(browser, tmp_path):
    table = tmp_path / "transfers.csv"
    table.write_text("sender,recipient,capacity\n001,002,4\n001,002,5\n002,003,2\n")
    data_files(browser)
    browser.find_element(By.ID, "open-projection").click()
    browser.find_element(By.ID, "table-upload").send_keys(str(table))
    WebDriverWait(browser, 30).until(
        lambda d: len(Select(d.find_element(By.ID, "projection-source")).options) == 4
    )
    Select(browser.find_element(By.ID, "projection-source")).select_by_visible_text(
        "sender"
    )
    Select(browser.find_element(By.ID, "projection-target")).select_by_visible_text(
        "recipient"
    )
    Select(browser.find_element(By.ID, "projection-task")).select_by_value("max_flow")
    Select(browser.find_element(By.ID, "projection-weight")).select_by_visible_text(
        "capacity"
    )
    Select(browser.find_element(By.ID, "projection-duplicates")).select_by_value("sum")
    capture(browser, "table-construction.png")
    browser.find_element(
        By.CSS_SELECTOR, "#projection-form button[type=submit]"
    ).click()
    WebDriverWait(browser, 30).until(
        lambda d: not d.find_element(By.ID, "projection-dialog").is_displayed()
    )
    browser.find_element(By.ID, "results-page-link").click()
    WebDriverWait(browser, 15).until(
        lambda d: d.execute_script(
            "return window.GraphMineWorkspace.state.cy?.nodes().length === 3"
        )
    )
    assert sorted(
        browser.execute_script(
            "return window.GraphMineWorkspace.state.cy.nodes().map(n=>n.data('entity'))"
        )
    ) == ["001", "002", "003"]
    chat(browser)
    browser.find_element(By.CSS_SELECTOR, '[data-mode="expert"]').click()
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {
                "id": "flow",
                "problem": "max-flow-min-cut",
                "input": {"input": "main"},
                "bindings": {},
                "parameters": {
                    "source": "001",
                    "sink": "003",
                    "capacity_mode": "edge_weight",
                },
            }
        ],
    }
    editor = browser.find_element(By.ID, "plan-editor")
    browser.execute_script(
        "arguments[0].value=arguments[1];arguments[0].dispatchEvent(new Event('input',{bubbles:true}));",
        editor,
        json.dumps(plan),
    )
    browser.find_element(By.ID, "save-editor").click()
    status(browser, "ready")
    browser.find_element(By.ID, "approve-plan").click()
    done(browser)
    assert (
        browser.execute_script(
            "return window.GraphMineWorkspace.state.result.steps.flow.result.result.flow_value"
        )
        == 2
    )
    capture(browser, "table-flow-result.png")
