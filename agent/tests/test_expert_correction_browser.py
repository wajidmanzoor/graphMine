"""Real Expert UI/API revision flow with a deterministic in-process result.

Native algorithm accuracy is covered by the native suites. This test checks the
completed-run action, public JSON, approval, conversation identity and captures.
"""
from copy import deepcopy
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

from graphmine_agent.analytics import AnalyticsService
from graphmine_agent.analytics_choice_capture import plan_hash
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
from graphmine_agent.api import create_app
from graphmine_agent.capture import TrainingCapture
from graphmine_agent.models import ConversationEvent


@pytest.mark.parametrize("case", ["planned", "manual", "followup"])
def test_completed_run_edit_approve_and_answer_stay_in_same_conversation(settings, triangle_graph, monkeypatch, tmp_path, case):
    manual, followup = case == "manual", case == "followup"
    card = {"id": "k-core", "title": "K core", "description": "Find a core", "family": "cores",
        "input_kind": "graph", "parameters": {"requested_k": {"kind": "integer", "minimum": 1, "default": 1}},
        "output_ports": {"count": {"type": "scalar"}}, "execution": {"cpu": True, "gpu": False},
        "backends": [], "quality": "exact"}
    async def capabilities(self, refresh=False):
        return {"problems": [deepcopy(card)], "task_families": [], "question_planner_enabled": False,
                "device_configuration": {"cpu": True, "gpu_available": False}}
    async def validate(self, session, references, plan, inputs):
        validate_workflow_plan(plan, references)
        native = deepcopy(plan)
        for step in native["steps"]:
            step.update(device="cpu", backend="test-native", budget={"max_output_items": None})
        return {"plan": native, "workflow_hash": plan_hash(native), "inputs": {}, "order": [s["id"] for s in native["steps"]]}
    async def preview(self, *args):
        return None
    async def execute(self, workflow_id, admission):
        record = self.get(workflow_id)
        value = record["validation"]["plan"]["steps"][0]["parameters"]["requested_k"]
        result = {"problem": "k-core", "quality": "exact", "complete": True,
                  "ports": {"count": {"type": "scalar", "value": value, "complete": True}}}
        saved = {"order": ["step_1"], "steps": {"step_1": {"status": "completed", "result": result}}}
        record.update(status="completed", complete=True, steps={"step_1": {"status": "completed", "quality": "exact"}})
        self._write(self._directory(record) / "result.json", saved)
        self._save(record)
        await self._answer(record)
    monkeypatch.setattr(AnalyticsService, "capabilities", capabilities)
    monkeypatch.setattr(AnalyticsService, "validate", validate)
    monkeypatch.setattr(AnalyticsService, "_preview", preview)
    monkeypatch.setattr(AnalyticsService, "_execute", execute)
    app = create_app(settings)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    driver = None
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(.05)
        assert server.started
        service = app.state.runtime.analytics
        service.database.capture = TrainingCapture(tmp_path / "captures", owner_of=service.database.session_owner)
        with httpx.Client(base_url=base, headers={"Authorization": "Bearer test-secret"}) as client:
            session = client.post("/api/sessions", json={"domain_id": "general"}).json()["id"]
            file = client.post(f"/api/sessions/{session}/files", files={"file": ("triangle.json", triangle_graph)}, data={"role": "graph"}).json()
            plan = {"version": 1, "device": "cpu", "steps": [{"id": "step_1", "problem": "k-core", "input": {"input": "main"},
                    "parameters": {"requested_k": 2}, "bindings": {}}]}
            for role, message in ([] if manual else [("user", "Who is in the core?"), ("assistant", "Find the core.")]):
                service.database.add_event(ConversationEvent(session_id=session, type="workflow.chat", payload={"turn_id": "t1",
                    "role": role, "message": message, "status": "ready", "plan": plan}))
            response = client.post(f"/api/sessions/{session}/workflows", json={"mode": "normal", "planning_turn_id": None if manual else "t1",
                "plan": plan, "inputs": {"main": {"file_id": file["id"]}}})
            assert response.status_code == 201, response.text
            workflow = response.json()["id"]
            deadline = time.monotonic() + 10
            while service.get(workflow)["status"] != "completed" and time.monotonic() < deadline:
                time.sleep(.05)
            while not service.database.events(session, types=("workflow.answer",)) and time.monotonic() < deadline:
                time.sleep(.05)
            if followup:
                original_answer = deepcopy(next(e.payload for e in service.database.events(session, types=("workflow.answer",)) if not e.payload.get("pending")))
                original_answer.update(turn_id="t2", answer_source="saved_facts")
                for role, message in [("user", "What about all of those members?"), ("assistant", "Count is 2.")]:
                    payload = {"turn_id": "t2", "role": role, "message": message, "status": "answered"}
                    if role == "assistant":
                        payload["answer"] = original_answer
                    service.database.add_event(ConversationEvent(session_id=session, type="workflow.chat", payload=payload))
                    service.database.capture.event(session, "workflow.chat", payload)
                for command in ("/analysis no", "/rate 1", "/tag wrong_problem", "/feedback wrong result | k-core"):
                    response = client.post(f"/api/sessions/{session}/chat", json={"message": command})
                    assert response.status_code == 200, response.text
            original_workflow = workflow
            options = Options()
            options.binary_location = "/snap/firefox/current/usr/lib/firefox/firefox"
            options.add_argument("-headless")
            driver = webdriver.Firefox(options=options, service=Service(
                executable_path="/snap/firefox/current/usr/lib/firefox/geckodriver", log_output=str(tmp_path / "gecko.log")))
            driver.set_window_size(1440, 1100)
            driver.get(base + "/static/analytics-wire.js")
            driver.execute_script("localStorage.setItem('graphmine.apiToken', 'test-secret')")
            driver.get(f"{base}/#workspace/{session}/chat")
            wait = WebDriverWait(driver, 20)
            selector = ('[data-turn="t2"] ' if followup else "") + f'[data-edit-workflow="{workflow}"]'
            edit = wait.until(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, selector) if b.is_displayed()), None))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'})", edit)
            edit.click()
            wait.until(lambda d: d.find_element(By.ID, "expert-panel").is_displayed())
            if followup:
                summary = driver.find_element(By.CSS_SELECTOR, '[data-turn="t2"] .feedback-summary')
                assert "rating 1" in summary.text and "wrong_problem" in summary.text
                assert len(driver.find_elements(By.CSS_SELECTOR, '.chat-message.user')) == 2
            editor = driver.find_element(By.ID, "plan-editor")
            edited = json.loads(editor.get_attribute("value"))
            assert edited == plan
            edited["steps"][0]["parameters"]["requested_k"] = 3
            editor.clear(); editor.send_keys(json.dumps(edited))
            driver.find_element(By.ID, "save-editor").click()
            if followup:
                revised = wait.until(lambda d: next((r for r in service.list(session) if r.get("planning_turn_id") == "t2"), None))
                workflow = revised["id"]
                assert workflow != original_workflow and service.get(original_workflow)["revision"] == 1
            wait.until(lambda d: service.get(workflow)["revision"] == 2)
            assert driver.find_element(By.ID, "result-count").text == "1"
            assert service.get(workflow)["mode"] == "expert"
            approve = wait.until(lambda d: d.find_element(By.ID, "approve-plan") if d.find_element(By.ID, "approve-plan").is_enabled() and d.find_element(By.ID, "approve-plan").is_displayed() else None)
            driver.execute_script("arguments[0].scrollIntoView({block:'center'})", approve)
            approve.click()
            wait.until(lambda d: service.get(workflow)["status"] == "completed")
            wait.until(lambda d: len([e for e in service.database.events(session, types=("workflow.answer",)) if not e.payload.get("pending")]) == 2)
            final = service.get(workflow)
            assert final["session_id"] == session and final["planning_turn_id"] == (None if manual else "t2" if followup else "t1")
            assert final["approved_plan"] == edited and final["proposed_plan"] == plan
            assert final["validation"]["workflow_plan"] == edited
            assert final["validation"]["plan"]["steps"][0]["backend"] == "test-native"
            assert final["approved_hash"] == plan_hash(final["validation"]["plan"])
            records = [json.loads(line) for line in (tmp_path / "captures/users/local/sessions" / f"{session}.jsonl").read_text().splitlines()]
            answers = [r for r in records if r["kind"] == "workflow.answer" and not r["data"].get("pending")]
            assert [r["data"]["revision"] for r in answers] == [1, 2]
            assert {r["turn_id"] for r in answers} == ({"t1", "t2"} if followup else {f"workflow:{workflow}" if manual else "t1"})
            if followup:
                first = driver.find_element(By.CSS_SELECTOR, '.chat-message.assistant[data-turn="t1"]')
                assert "Count is 2" in first.text and "Count is 3" not in first.text
                second = driver.find_element(By.CSS_SELECTOR, '.chat-message.assistant[data-turn="t2"]')
                wait.until(lambda d: "Expert revision 2" in d.find_element(By.CSS_SELECTOR, '.chat-message.assistant[data-turn="t2"]').text)
                second = driver.find_element(By.CSS_SELECTOR, '.chat-message.assistant[data-turn="t2"]')
                assert "Count is 2" in second.text and "Count is 3" in second.text
    except Exception:
        if driver:
            (tmp_path / "page.html").write_text(driver.page_source)
            (tmp_path / "visible.txt").write_text(driver.find_element(By.TAG_NAME, "body").text)
            driver.save_screenshot(str(tmp_path / "page.png"))
        raise
    finally:
        if driver:
            driver.quit()
        server.should_exit = True
        thread.join(15)
        assert not thread.is_alive()
