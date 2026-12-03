"""Admin power controls use the real UI/API with a simulated remote service."""

from graphmine_agent.admin_neo4j import BackendSwitch
from graphmine_agent.remote_neo4j import RemoteNeo4j
from test_admin_browser import browser_app, pw, screenshot, sign_in  # noqa: F401


def test_admin_wakes_confirms_sleep_and_refreshes_status(browser_app, monkeypatch):
    browser, base, _, _ = browser_app
    state = {"up": False, "jobs": False}
    actions = []

    def remote_status(_):
        return {"vpn_reachable": True, "is_up": state["up"], "power_configured": True,
                "active_sessions": 0, "active_jobs": state["jobs"], "autowake": False,
                "idle_minutes": 30, "started_by_graphmine": False, "last_used": None}

    def status(controller):
        return {"active_backend": "iu-remote", "switching": False, "running_jobs": [],
                "local": {"units": [], "rss_bytes": 0}, "remote": remote_status(controller.remote),
                "record_counts": {"local": {"connections": 1}, "iu-remote": {"connections": 1}}}

    def wake(_, *, manual=False):
        assert manual
        state["up"] = True
        actions.append("wake")

    def sleep(_):
        state["up"] = False
        actions.append("sleep")

    monkeypatch.setattr(BackendSwitch, "status", status)
    monkeypatch.setattr(RemoteNeo4j, "status", remote_status)
    monkeypatch.setattr(RemoteNeo4j, "ensure_awake", wake)
    monkeypatch.setattr(RemoteNeo4j, "sleep_database", sleep)
    page = browser.new_page(viewport={"width": 1440, "height": 1100}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    sign_in(page, base, "review-admin")
    page.goto(base + "/admin#data")
    card = page.get_by_role("region", name="Neo4j backend", exact=True)
    pw.expect(card.get_by_role("button", name="Wake", exact=True)).to_be_enabled()
    pw.expect(card.get_by_role("button", name="Sleep…", exact=True)).to_be_disabled()
    card.get_by_role("button", name="Wake", exact=True).click()
    pw.expect(card).to_contain_text("running and ready for queries")
    pw.expect(card.get_by_role("button", name="Wake", exact=True)).to_be_disabled()
    state["jobs"] = True
    card.get_by_role("button", name="Refresh status", exact=True).click()
    pw.expect(card.get_by_role("button", name="Sleep…", exact=True)).to_be_disabled()
    state["jobs"] = False
    card.get_by_role("button", name="Refresh status", exact=True).click()
    pw.expect(card.get_by_role("button", name="Sleep…", exact=True)).to_be_enabled()
    screenshot(page, "neo4j-power-desktop")
    card.get_by_role("button", name="Sleep…", exact=True).click()
    dialog = page.get_by_role("dialog", name="Sleep the IU database?")
    pw.expect(dialog).to_contain_text("everyone using it")
    assert actions == ["wake"]
    dialog.get_by_role("button", name="Sleep database", exact=True).click()
    pw.expect(card).to_contain_text("database is asleep")
    assert actions == ["wake", "sleep"]
    page.set_viewport_size({"width": 390, "height": 844})
    screenshot(page, "neo4j-power-mobile")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert errors == []
    page.close()
