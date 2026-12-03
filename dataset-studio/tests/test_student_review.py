"""Student correction workflow, real HTTP access checks, and browser interaction."""
from copy import deepcopy
import json
from http.server import ThreadingHTTPServer
import threading
from types import SimpleNamespace

import httpx
import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

import studio
from studio_auth import Auth
from graphmine_agent.analytics_choice_capture import plan_hash
from graphmine_agent.analytics_answers import choice_schema
from graphmine_agent.workflow_plan import to_workflow_plan, to_model_plan
from test_graphmine_captures import graphmine, mine, ask, call, ROUTE, PLAN, CARDS, PASSWORD, revisions  # noqa: F401
from graphmine_agent.analytics_planning import route_schema, plan_schema, generation_plan_schema


@pytest.fixture
def review_web(mine, graphmine, tmp_path):
    app, key = mine
    accounts, capture = graphmine
    original = to_workflow_plan(PLAN["plan"], {})
    edited = deepcopy(original)
    edited["steps"][0]["parameters"]["requested_k"] = 3
    for revision, plan, mode in [(1, original, "normal"), (2, edited, "expert")]:
        capture.workflow({"id": "workflow-one", "session_id": "s_ana", "planning_turn_id": "t1",
            "revision": revision, "mode": mode, "status": "completed", "approved_hash": plan_hash(plan),
            "proposed_plan": original, "approved_plan": plan, "validation": {"plan": plan}})
        capture.event("s_ana", "plan_approved", {"workflow_id": "workflow-one", "turn_id": "t1", "revision": revision,
            "mode": mode, "proposed_plan": original, "approved_plan": plan, "proposed_plan_hash": plan_hash(original),
            "approved_plan_hash": plan_hash(plan), "approved_by": {"name": "ana", "id": "acct_ana"}})
    capture.event("s_ana", "workflow.answer", {"workflow_id": "workflow-one", "revision": 2, "mode": "expert", "turn_id": "t1",
        "text": "There are 9 vertices.", "display_snapshot": {"text": "There are 9 vertices."}, "fact_ids": ["f2"],
        "facts": [{"id": "f2", "statement": "The core has 7 vertices.", "value": 7}]})
    target = {"lead": "The corrected core.", "fact_ids": ["f2"]}
    capture.model_call("s_ana", stage="answer", request={"messages": [{"role": "user", "content": json.dumps({"question": "Who is in the core?"})}]},
        response={"choices": [{"message": {"content": json.dumps(target)}}]}, output=target, outcome="ok", seconds=0,
        turn_id="t1", workflow_id="workflow-one", revision=2, mode="expert", target_schema=choice_schema([{"id": "f2"}]))
    capture.event("s_ana", "calculation_choice", {"turn_id": "t1", "mode": "normal", "shown": [
        {"rank": 1, "card_id": "top", "problem": "maximal-cliques"}, {"rank": 2, "card_id": "chosen", "problem": "k-core"}],
        "chosen": {"rank": 2, "card_id": "chosen", "problem": "k-core"}, "chose_top_ranked": False})
    cards = [{"id": name, "parameters": {}, "output_ports": {"vertices": {"type": "vertex_set"}}}
             for name in ("maximal-cliques", "maximum-clique")]
    ask(capture, "s_ana", "t2", "Find the largest clique")
    call(capture, "s_ana", "t2", "route", {**ROUTE, "problems": ["maximal-cliques"]}, route_schema(cards), question="Find the largest clique")
    target = {**PLAN, "plan": {"version": 1, "device": "cpu", "steps": [
        {"problem": "maximal-cliques", "input": {"source": "input", "input": "main"}, "arguments": []}]}}
    contract = plan_schema(cards, ["main"], "cpu")
    call(capture, "s_ana", "t2", "plan", target, generation_plan_schema(contract), contract, question="Find the largest clique")
    app.sync_captures({"id": "acct_ana", "username": "ana"})
    auth = Auth(tmp_path / "auth", graphmine=accounts)
    token = auth.login("ana", PASSWORD)
    auth.login("ben", PASSWORD)
    handler = type("ReviewHandler", (studio.Handler,), {"studio": app, "auth": auth})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", app=app, key=key, auth=auth, token=token, edited=edited)
    server.shutdown(); server.server_close(); thread.join(timeout=5)


@pytest.fixture
def review_browser(review_web, tmp_path):
    options = Options()
    options.binary_location = "/snap/firefox/current/usr/lib/firefox/firefox"
    options.add_argument("-headless")
    driver = webdriver.Firefox(options=options, service=Service(
        executable_path="/snap/firefox/current/usr/lib/firefox/geckodriver", log_output=str(tmp_path / "gecko.log")))
    driver.set_window_size(1400, 1000)
    driver.get(review_web.url + "/login.html")
    driver.add_cookie({"name": studio.COOKIE, "value": review_web.token, "path": "/"})
    driver.get(review_web.url)
    WebDriverWait(driver, 10).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".row.conv"))
    driver.find_element(By.CSS_SELECTOR, ".row.conv").click()
    yield driver
    driver.quit()


def test_revision_capture_has_same_turn_answers_and_stale_original(review_web):
    store = review_web.app.store_for(review_web.key)
    rows = store.all_effective()
    for row in rows:
        if row["schema"] == "AnalyticsPlan":
            context, plan = store.plan_context(row), row["workflow_plan"]
            assert to_workflow_plan(to_model_plan(plan, context), context) == plan
            assert to_model_plan(to_workflow_plan(row["output"]["plan"], context), context) == row["output"]["plan"]
    answers = [e for e in rows if e["schema"] == "AnalyticsAnswer"]
    assert len(answers) == 2 and len({e["capture"]["turn_id"] for e in answers}) == 1
    assert answers[0]["stale"] and answers[0]["review"] == "needs_fix"
    assert "stale" not in answers[1] and answers[1]["capture"]["origin"] == "expert-revision"
    assert [r["revision"] for r in answers[0]["capture"]["runs"]] == [1, 2]
    assert answers[1]["capture"]["answer"]["display_snapshot"]["text"] == "There are 9 vertices."


def test_shared_reviewer_http_cannot_edit_and_revocation_applies(review_web):
    web = review_web
    web.auth.share_capture("ana", web.key, "ben", "reviewer")
    with httpx.Client(base_url=web.url, cookies={studio.COOKIE: web.auth.login("ben", PASSWORD)}) as client:
        assert client.post("/api/open", json={"key": web.key}).status_code == 200
        rows = client.get("/api/examples").json()["examples"]
        row = next(e for e in rows if e["schema"] == "AnalyticsPlan")
        body = {"id": row["id"], "expected_revision": row["revision"]}
        denied = client.post("/api/update", json={**body, "patch": {"workflow_plan": web.edited}})
        assert denied.status_code == 403
        saved = client.post("/api/update", json={**body, "patch": {"notes": "checked by ben", "review": "needs_fix"}})
        assert saved.status_code == 200 and saved.json()["example"]["updated_by"] == "ben"
        assert client.post("/api/bulk", json={"ids": [row["id"]], "patch": {"review": "approved"}, "expected_revisions": {row["id"]: 1}}).status_code == 403
        web.auth.share_capture("ana", web.key, "ben", "editor")
        saved = client.post("/api/update", json={**body, "expected_revision": 1, "patch": {"workflow_plan": web.edited}})
        assert saved.status_code == 200, saved.text
        web.auth.share_capture("ana", web.key, "ben", None)
        assert client.post("/api/open", json={"key": web.key}).status_code == 403
        assert client.post("/api/update", json={**body, "expected_revision": 2, "patch": {"notes": "after revocation"}}).status_code != 200


def test_chat_student_controls_and_expert_correction_editor(review_browser, review_web):
    driver = review_browser
    wait = WebDriverWait(driver, 10)
    wait.until(lambda d: "Turn 1 of 2" in d.find_element(By.ID, "detail-body").text)
    text = driver.find_element(By.ID, "detail-body").text
    assert "Expert revision · plan edited" in text and "user skipped top card" in text
    assert "Numbers not found in cited facts: 9" in text
    assert text.count("Feedback for this turn") == 1
    assert "not recorded" in text  # Older graph capture.
    assert "Schema check" not in driver.find_element(By.ID, "status-strip").text
    assert review_web.app.workspace.as_posix() not in driver.find_element(By.TAG_NAME, "body").text
    for selector in (".split", '[data-act="conv-delete"]', '[data-sact="delete"]', '[data-creview="approved"]', '#bulk-topic'):
        assert not any(el.is_displayed() for el in driver.find_elements(By.CSS_SELECTOR, selector))
    driver.find_element(By.CSS_SELECTOR, '[data-turn="1"]').click()
    assert "Turn 2 of 2" in driver.find_element(By.ID, "detail-body").text
    driver.find_element(By.CSS_SELECTOR, '[data-turn="-1"]').click()
    driver.find_element(By.CSS_SELECTOR, '[data-use-revision]').click()
    wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '[data-plan-param="requested_k"]'))
    assert driver.find_element(By.CSS_SELECTOR, '[data-plan-param="requested_k"]').get_attribute('value') == '3'
    raw = json.loads(driver.find_element(By.ID, "output-editor").get_attribute("value"))
    assert raw == review_web.edited and "status" not in raw
    wait.until(lambda d: d.find_element(By.ID, "save-output").is_enabled())
    button = driver.find_element(By.ID, "save-output")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'})", button)
    button.click()
    wait.until(lambda d: not d.find_elements(By.ID, "output-editor"))
    store = review_web.app.store_for(review_web.key)
    plan = next(e for e in store.all_effective() if e["schema"] == "AnalyticsPlan")
    assert plan["output"]["plan"]["steps"][0]["arguments"][0]["value"] == {"literal": 3}
    assert "Original vs edited plan" in driver.find_element(By.ID, "detail-body").text


def test_answer_display_preserves_markdown_fact_values_and_read_only_charts(review_browser):
    driver = review_browser
    answer = {"text": "**Found 7** vertices.", "fact_ids": ["f1"],
        "facts": [{"id": "f1", "statement": "Found vertices", "value": 7}],
        "sources": [{"id": "f1", "title": "Result"}],
        "display_snapshot": {"text": "**Found 7** vertices.", "chart": {"mark": "bar",
            "encoding": {"x": {"field": "group"}, "y": {"field": "count"}},
            "data": {"values": [{"group": "A", "count": 7}, {"group": "B", "count": 2}]}}}}
    driver.execute_script("document.getElementById('detail-body').innerHTML = answerEvidenceHtml(arguments[0])", answer)
    assert driver.find_element(By.CSS_SELECTOR, ".answer-text strong").text == "Found 7"
    assert driver.find_element(By.CSS_SELECTOR, ".fact-list b").text == "7"
    assert len(driver.find_elements(By.CSS_SELECTOR, ".answer-chart svg rect")) == 2
    assert not driver.find_elements(By.CSS_SELECTOR, ".number-warning")


def test_structured_problem_correction_updates_route_and_plan(review_browser, review_web):
    driver = review_browser
    wait = WebDriverWait(driver, 10)
    driver.find_element(By.CSS_SELECTOR, '[data-turn="1"]').click()
    route = next(e for e in review_web.app.store_for(review_web.key).all_effective()
                 if e["capture"]["turn_id"] == "t2" and e["schema"] == "AnalyticsRoute")
    driver.find_element(By.CSS_SELECTOR, f'[data-review-step="{route["id"]}"]').click()
    driver.find_element(By.CSS_SELECTOR, '[data-act="edit-output"]').click()
    picker = wait.until(lambda d: d.find_element(By.ID, "route-problem"))
    picker.clear(); picker.send_keys("maximum-clique")
    driver.find_element(By.ID, "apply-route-plan").click()
    wait.until(lambda d: d.find_element(By.ID, "save-output").is_enabled())
    driver.find_element(By.ID, "save-output").click()
    wait.until(lambda d: not d.find_elements(By.ID, "output-editor"))
    store = review_web.app.store_for(review_web.key)
    rows = [e for e in store.all_effective() if e["capture"]["turn_id"] == "t2"]
    assert next(e for e in rows if e["schema"] == "AnalyticsRoute")["output"]["problems"] == ["maximum-clique"]
    plan = next(e for e in rows if e["schema"] == "AnalyticsPlan")
    assert plan["output"]["plan"]["steps"][0]["problem"] == "maximum-clique"
    assert not store._capture_error(plan)
    assert all(issue["field"] == "stale" for issue in store.validate(plan) if issue["level"] == "error")


def test_admin_override_expires_when_another_upstream_correction_changes(review_web):
    store = review_web.app.store_for(review_web.key)
    answer = next(e for e in store.all_effective() if e["schema"] == "AnalyticsAnswer" and e["capture"]["revision"] == 1)
    with pytest.raises(ValueError, match="Stale"):
        store.update(answer["id"], {"review": "approved"}, expected_revision=answer["revision"])
    studio.ACTOR.admin = True
    try:
        store.update(answer["id"], {"review": "approved", "stale_override": True}, expected_revision=answer["revision"])
        assert store.effective(answer["id"])["review"] == "approved"
        route = next(e for e in store.all_effective() if e["schema"] == "AnalyticsRoute" and e["capture"]["turn_id"] == "t1")
        store.update(route["id"], {"notes": "Notes do not change downstream inputs"}, expected_revision=route["revision"])
        assert store.effective(answer["id"])["review"] == "approved"
        route = store.effective(route["id"])
        store.update(route["id"], {"output": {**route["output"], "message": "A new upstream correction"}}, expected_revision=route["revision"])
        assert store.effective(answer["id"])["review"] == "needs_fix"
    finally:
        studio.ACTOR.admin = False
