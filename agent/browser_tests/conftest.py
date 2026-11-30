"""Fail required browser gates when their prerequisites are missing."""

import os
import hashlib
import json
from pathlib import Path
import tempfile

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    for value in item.funcargs.values():
        driver = value[0] if isinstance(value, tuple) and value else value
        if not callable(getattr(driver, "save_screenshot", None)):
            continue
        directory = Path(os.getenv("GRAPHMINE_BROWSER_ARTIFACTS", str(item.funcargs.get("tmp_path", "/tmp/graphmine-browser-failures"))))
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(item.nodeid.encode()).hexdigest()[:12]
        artifact = directory / f"{name}.json"
        artifact.write_text(json.dumps({"test": item.nodeid}))
        try:
            driver.save_screenshot(str(directory / f"{name}.png"))
            data = driver.execute_script("""
                const s = window.GraphMineWorkspace?.state;
                return JSON.stringify({text:document.body.innerText, viewError:s?.resultViewError,
                  index:s?.resultView?.index, selected:s ? Array.from(s.selected) : [],
                  view:s?.resultView, port:s?.port},
                  (_, value) => typeof value === 'bigint' ? value.toString() : value);
            """)
            artifact.write_text(json.dumps({"test": item.nodeid, "page": json.loads(data)}, indent=2))
        except Exception:
            pass  # Keep the original test failure if its browser already quit.
        break


@pytest.fixture(scope="session", autouse=True)
def isolated_backend_state():
    # Run logs deliberately reject /tmp and Git worktrees. Use a disposable
    # sibling of the checkout, never the operator's configured model store.
    parent = Path(os.getenv("GRAPHMINE_TEST_STATE_ROOT", str(Path(__file__).resolve().parents[3])))
    with tempfile.TemporaryDirectory(prefix=".graphmine-browser-", dir=parent) as directory:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("GRAPHMINE_BACKEND_DATA_DIR", str(Path(directory) / "runs"))
            patch.setenv("GRAPHMINE_BACKEND_MODEL_DIR", str(Path(directory) / "models"))
            patch.setenv("GRAPHMINE_BACKEND_SELECTION", "native")
            yield


@pytest.fixture(scope="session", autouse=True)
def required_browsers():
    required = os.getenv("GRAPHMINE_REQUIRE_BROWSER_TESTS")
    if required not in {"1", "chromium"}:
        return
    if required == "1":
        root = Path(os.getenv("GRAPHMINE_TEST_BROWSER_ROOT", "/snap/firefox/current/usr/lib/firefox"))
        assert all((root / name).is_file() for name in ("firefox", "geckodriver")), "Install Firefox and geckodriver for the required browser gate"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        assert Path(playwright.chromium.executable_path).is_file(), "Install Playwright Chromium for the required browser gate"
