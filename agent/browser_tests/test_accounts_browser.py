"""Real browser login against an isolated API, without model or GPU work."""

import os

import shutil
import socket
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
import httpx
import uvicorn
from graphmine_agent.analytics import AnalyticsService
from graphmine_agent.api import create_app
from graphmine_agent.config import Settings
from graphmine_agent.identity import Principal, identity_scope
from graphmine_agent.models import SessionRecord
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "browser-test-password-42"


def test_account_login_logout_and_private_workspaces(tmp_path, monkeypatch):
    snap = Path(os.getenv("GRAPHMINE_TEST_BROWSER_ROOT", "/snap/firefox/current/usr/lib/firefox"))
    firefox = (
        str(snap / "firefox")
        if (snap / "firefox").exists()
        else shutil.which("firefox")
    )
    gecko = (
        str(snap / "geckodriver")
        if (snap / "geckodriver").exists()
        else shutil.which("geckodriver")
    )
    if not firefox or not gecko:
        pytest.skip("Firefox and geckodriver are required")

    async def capabilities(_self, refresh=False):
        return {
            "problems": [],
            "question_planner_enabled": False,
            "device_configuration": {"gpu_configured": False},
        }

    monkeypatch.setattr(AnalyticsService, "capabilities", capabilities)
    settings = replace(
        Settings.from_env(ROOT),
        data_root=tmp_path / "data",
        accounts_enabled=True,
        account_cookie_secure=False,
        llm_enabled=False,
        graph_gpu_uuid="",
        llm_gpu_uuid="",
        graphmine_binary=tmp_path / "no-binary",
    )
    app = create_app(settings)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    driver = None
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        runtime = app.state.runtime
        power_state = {'sleeping': True, 'calls': []}
        async def power_response(request):
            assert request.headers['Authorization'] == f'Bearer {settings.llm_api_key}'
            power_state['calls'].append(request.url.path)
            if request.url.path == '/is_sleeping':
                return httpx.Response(200, json={'is_sleeping': power_state['sleeping']})
            if request.url.path == '/wake_up':
                power_state['sleeping'] = False
            elif request.url.path == '/sleep':
                power_state['sleeping'] = True
            elif request.url.path != '/v1/models':
                raise AssertionError(request.url)
            return httpx.Response(200, json={})
        power = runtime.llm_power.for_url()
        power.configured = power.enabled = True
        power.sleeping = True
        power._directory = tmp_path / 'power-leases'
        power._transport = httpx.MockTransport(power_response)
        alice = runtime.accounts.create_user("alice", PASSWORD, admin=True)["id"]
        runtime.accounts.create_user("bob", PASSWORD)
        runtime.accounts.settle_tokens(
            runtime.accounts.reserve_tokens(alice, 14000), 12500
        )
        with identity_scope(Principal(alice, "alice", runtime.accounts)):
            runtime.database.create_session(
                SessionRecord(domain_id="general", title="Alice private research")
            )

        options = Options()
        options.add_argument("-headless")
        options.enable_bidi = True
        options.binary_location = firefox
        driver = webdriver.Firefox(
            options=options, service=Service(executable_path=gecko)
        )
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 1400, "height": 1000})
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        driver.get(base)
        wait = WebDriverWait(driver, 20)
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-dialog").is_displayed()
        )
        assert (
            "provided by your administrator"
            in driver.find_element(By.CSS_SELECTOR, ".account-dialog").text
        )

        def sign_in(name, password=PASSWORD):
            field = driver.find_element(By.ID, "account-username")
            field.clear()
            field.send_keys(name)
            driver.find_element(By.ID, "account-password").send_keys(password)
            driver.find_element(By.ID, "account-sign-in").click()

        sign_in("alice", "incorrect-password")
        wait.until(lambda d: "Incorrect" in d.find_element(By.ID, "account-error").text)
        assert (
            driver.find_element(By.ID, "account-password").get_attribute("value") == ""
        )
        driver.save_screenshot(str(tmp_path / "login.png"))
        sign_in("alice")
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-name").text == "alice"
        )
        driver.find_element(By.ID, "account-settings-button").click()
        wait.until(lambda d: "50,000" in d.find_element(By.ID, "account-quota").text)
        meter = driver.find_element(By.CSS_SELECTOR, "#account-quota progress")
        assert meter.get_attribute("value") == "12500"
        assert meter.get_attribute("max") == "50000"
        assert "37,500" in driver.find_element(By.ID, "account-quota").text
        assert driver.execute_script("return document.getElementById('legacy-studio-export').hidden")
        driver.find_element(By.ID, "account-legacy-studio-export").click()
        assert not driver.execute_script("return document.getElementById('legacy-studio-export').hidden")
        driver.save_screenshot(str(tmp_path / "usage.png"))
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 390, "height": 844})
        assert driver.execute_script(
            "return document.querySelector('.account-settings-dialog').scrollWidth <= document.querySelector('.account-settings-dialog').clientWidth"
        )
        driver.save_screenshot(str(tmp_path / "usage-mobile.png"))
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 1400, "height": 1000})
        driver.find_element(By.ID, "account-close-settings").click()
        wait.until(
            lambda d: (
                "Alice private research"
                in d.find_element(By.ID, "recent-sessions").get_attribute("textContent")
            )
        )
        assert not driver.find_element(By.ID, "connection-button").is_displayed()
        assert (
            driver.execute_script("return localStorage.getItem('graphmine.apiToken')")
            is None
        )
        assert "graphmine_session" not in driver.execute_script(
            "return document.cookie"
        )
        driver.refresh()
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-name").text == "alice"
        )
        wait.until(lambda d: not d.execute_script("return document.getElementById('legacy-studio-export').hidden"))

        driver.find_element(By.ID, "account-settings-button").click()
        driver.find_element(By.ID, "account-manage-users").click()
        # Administration now has a dedicated console. Its create/edit/delete
        # flows are exercised in test_admin_browser.py; this test checks the
        # authenticated hand-off and model controls from account settings.
        driver.find_element(By.CSS_SELECTOR, '#account-panel-users a[href="/admin"]').click()
        driver.get(base + "/admin#users")
        wait.until(lambda d: d.find_element(By.XPATH, "//button[normalize-space()='alice']").is_displayed())
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 390, "height": 844})
        assert driver.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        driver.save_screenshot(str(tmp_path / "administrator-mobile.png"))
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 1400, "height": 1000})
        driver.get(base + "/admin#model")
        model_status = driver.execute_async_script("""
            const done = arguments[0];
            fetch('/api/admin/model').then(async r => done({status:r.status, body:await r.text()}));
        """)
        assert model_status["status"] == 200, model_status
        wait.until(lambda d: 'Asleep' in d.find_element(By.CSS_SELECTOR, '.model-strip').text)
        assert '/wake_up' not in power_state['calls']
        driver.find_element(By.XPATH, "//button[normalize-space()='Wake now']").click()
        wait.until(lambda d: 'Awake' in d.find_element(By.CSS_SELECTOR, '.model-strip').text)
        driver.find_element(By.XPATH, "//button[normalize-space()='Sleep now']").click()
        wait.until(lambda d: 'Asleep' in d.find_element(By.CSS_SELECTOR, '.model-strip').text)
        assert power_state['calls'].count('/wake_up') == power_state['calls'].count('/sleep') == 1
        driver.get(base)
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, '.account-name').text == 'alice')
        driver.find_element(By.ID, "account-settings-button").click()
        driver.find_element(By.ID, "account-tab-profile").click()

        driver.find_element(By.ID, "account-sign-out").click()
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-dialog").is_displayed()
        )
        sign_in("bob")
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-name").text == "bob"
        )
        driver.find_element(By.ID, "account-settings-button").click()
        assert not driver.find_element(By.ID, "account-manage-users").is_displayed()
        assert not driver.find_elements(By.ID, "account-legacy-studio-export")
        assert driver.execute_script("return document.getElementById('legacy-studio-export').hidden")
        driver.find_element(By.ID, "account-close-settings").click()
        wait.until(
            lambda d: (
                "Calculations unavailable"
                in d.find_element(By.ID, "connection-state").text
            )
        )
        assert "Alice private research" not in driver.find_element(
            By.ID, "recent-sessions"
        ).get_attribute("textContent")
        driver.save_screenshot(str(tmp_path / "workspace.png"))
        driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport={"width": 390, "height": 844})
        assert driver.execute_script(
            "return document.documentElement.scrollWidth <= window.innerWidth"
        )

        driver.get(base + "/classic")
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-name").text == "bob"
        )
        assert not driver.find_element(By.ID, "settings-button").is_displayed()
        driver.find_element(By.ID, "account-settings-button").click()
        assert driver.find_element(
            By.CSS_SELECTOR, "#account-quota progress"
        ).is_displayed()
        driver.find_element(By.ID, "account-tab-profile").click()
        assert (
            driver.find_element(By.ID, "account-profile-username").get_attribute(
                "value"
            )
            == "bob"
        )
        driver.find_element(By.ID, "account-current-password").send_keys(PASSWORD)
        driver.find_element(By.ID, "account-change-password").send_keys(
            PASSWORD + "-new"
        )
        driver.find_element(By.ID, "account-confirm-password").send_keys(
            PASSWORD + "-new"
        )
        driver.find_element(By.ID, "account-save-password").click()
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-dialog").is_displayed()
        )
        wait.until(
            lambda d: "Password changed" in d.find_element(By.ID, "account-error").text
        )
        sign_in("bob", PASSWORD + "-new")
        wait.until(
            lambda d: (
                not d.find_element(By.CSS_SELECTOR, ".account-dialog").is_displayed()
                and d.find_element(By.CSS_SELECTOR, ".account-name").text == "bob"
            )
        )
        driver.find_element(By.ID, "account-settings-button").click()
        driver.find_element(By.ID, "account-tab-profile").click()
        driver.find_element(By.ID, "account-sign-out").click()
        wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, ".account-dialog").is_displayed()
        )
    finally:
        if driver:
            driver.quit()
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
