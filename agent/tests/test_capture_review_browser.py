"""The reported two-question conversation, reviewed in the real Studio browser."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from test_capture_turn_regression import two_questions, QUESTION, FOLLOWUP, PLAN  # noqa: F401
from graphmine_agent.analytics import WorkflowRequest
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
import studio
from studio_auth import Auth
from studio_captures import GraphMineAccounts


async def test_two_turn_review_copy_validation_corrections_and_keyboard(two_questions, tmp_path):
    r = two_questions
    repo = Path(__file__).resolve().parents[2]
    data = tmp_path / "datasets"
    data.mkdir()
    app = studio.Studio(data, tmp_path / "review", studio.Catalog(repo), studio.Schemas(repo / "agent"),
                       graphmine=GraphMineAccounts(r["settings"].data_root))
    key = app.sync_captures({"id": "local", "username": "Student"})
    auth = Auth(tmp_path / "auth", graphmine=app.graphmine)
    auth.create_user("supervisor", "test-password", role="admin")
    token = auth.login("supervisor", "test-password")
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("ReviewServer", (studio.Handler,), {"studio": app, "auth": auth}))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    driver = None
    try:
        opts = Options()
        opts.binary_location = "/snap/firefox/current/usr/lib/firefox/firefox"
        opts.add_argument("-headless")
        driver = webdriver.Firefox(options=opts, service=Service(
            executable_path="/snap/firefox/current/usr/lib/firefox/geckodriver", log_output=str(tmp_path / "gecko.log")))
        driver.set_window_size(1500, 1100)
        base = f"http://127.0.0.1:{server.server_port}"
        driver.get(base + "/login.html")
        driver.add_cookie({"name": studio.COOKIE, "value": token, "path": "/"})
        driver.get(base)
        wait = WebDriverWait(driver, 15)
        wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, ".row.conv"))[0].click()
        cards = wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, ".turn-review-card"))
        assert len(cards) == 2
        assert QUESTION in cards[0].text and FOLLOWUP in cards[1].text
        assert "wrong_problem" not in cards[0].text and "Expert revision 2" not in cards[0].text
        assert "wrong_problem" in cards[1].text
        assert cards[1].find_element(By.CSS_SELECTOR, '[data-feedback-label="Rating"] > span').text == "1/5"
        assert cards[1].text.count("Expert revision 2") == 1
        assert cards[1].find_element(By.CSS_SELECTOR, ".turn-answer").text
        assert "maximal-cliques" in cards[1].find_element(By.CSS_SELECTOR, ".changed-plan").text
        assert all("Training rows: Route · Plan · Answer" in c.text for c in cards)
        assert "2 turns" in driver.find_element(By.CSS_SELECTOR, ".row.conv").text
        assert driver.find_element(By.CSS_SELECTOR, 'input[data-facet="conv"][value="multi-turn"]')
        assert not driver.find_elements(By.CSS_SELECTOR, '[data-act="run"]')
        assert "Model plan step not recorded" not in driver.page_source
        assert QUESTION in driver.find_element(By.CSS_SELECTOR, ".row.conv").text

        # Copy exactly the public plan, then submit those bytes to the Expert service.
        driver.execute_script("Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {window.copiedPlan = text;}}})")
        copy = cards[1].find_element(By.CSS_SELECTOR, '[data-copy-revision="2"]')
        driver.execute_script("arguments[0].scrollIntoView({block:'center'})", copy); copy.click()
        copied = json.loads(wait.until(lambda d: d.execute_script("return window.copiedPlan")))
        assert copied == r["corrected"]
        validate_workflow_plan(copied, r["workflow"]["input_files"])

        # Review actions operate on the focused turn, preserving the first turn.
        cards[0].click()
        driver.find_element(By.TAG_NAME, "body").send_keys("j")
        assert driver.find_element(By.CSS_SELECTOR, ".focused-turn").get_attribute("data-turn-index") == "1"
        reviewed_card = driver.find_elements(By.CSS_SELECTOR, ".turn-review-card")[1]
        driver.find_element(By.TAG_NAME, "body").send_keys("f")
        store = app.store_for(key)
        wait.until(lambda d: all(e["review"] == "needs_fix" for e in store.all_effective() if e["capture"]["turn_id"] == r["followup"]["turn_id"]))
        assert all(e["review"] == "unreviewed" for e in store.all_effective() if e["capture"]["turn_id"] == r["first"]["turn_id"])
        wait.until(EC.staleness_of(reviewed_card))
        cards = driver.find_elements(By.CSS_SELECTOR, ".turn-review-card")
        note = cards[1].find_element(By.CSS_SELECTOR, "[data-turn-note]")
        note.send_keys("Use maximal groups"); note.send_keys(Keys.TAB)
        wait.until(lambda d: all(e["notes"] == "Use maximal groups" for e in store.all_effective() if e["capture"]["turn_id"] == r["followup"]["turn_id"]))
        # Persistence completes before the browser receives and renders the response.
        wait.until(EC.staleness_of(note))
        summary = driver.find_elements(By.CSS_SELECTOR, ".training-targets > summary")[1]
        driver.execute_script("arguments[0].scrollIntoView({block:'center'})", summary); summary.click()
        action = driver.find_element(By.CSS_SELECTOR, "[data-use-revision]")
        driver.execute_script("arguments[0].scrollIntoView({block:'center'})", action); action.click()
        wait.until(lambda d: any(e.get("workflow_plan") == copied and "corrected" in e["labels"] for e in store.all_effective()))
        wait.until(EC.staleness_of(action))
        assert not driver.find_elements(By.ID, "output-editor")
        action = driver.find_element(By.CSS_SELECTOR, "[data-use-expected-route]")
        driver.execute_script("arguments[0].scrollIntoView({block:'center'})", action); action.click()
        wait.until(lambda d: any(e["capture"]["stage"] == "route" and e["output"].get("problems") == ["maximal-cliques"] and "corrected" in e["labels"] for e in store.all_effective()))
        for theme in ("light", "dark"):
            driver.execute_script("document.documentElement.dataset.theme = arguments[0]", theme)
            driver.save_screenshot(str(tmp_path / f"review-{theme}.png"))
        expert = await r["service"].create(r["session"], WorkflowRequest(plan=copied, inputs=r["workflow"]["input_files"], mode="expert"))
        assert expert["validation"]["plan"] == copied
    except Exception:
        if driver:
            (tmp_path / "review-page.html").write_text(driver.page_source)
            (tmp_path / "review-visible.txt").write_text(driver.find_element(By.TAG_NAME, "body").text)
            driver.save_screenshot(str(tmp_path / "review-failure.png"))
        raise
    finally:
        if driver:
            driver.quit()
        server.shutdown(); server.server_close(); thread.join(timeout=5)
