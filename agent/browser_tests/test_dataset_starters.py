"""A starter includes its graph settings and never silently replaces a draft."""

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from test_query_drafts import choose, edit
from test_query_previews import open_source_fixture
from test_workspace_loading import loading_browser, loading_server, wait_for  # noqa: F401


@pytest.mark.parametrize("width", [1440, 390])
def test_starter_settings_drafts_and_explicit_restore(loading_browser, loading_server, width):
    browser = loading_browser
    browser.browsing_context.set_viewport(context=browser.current_window_handle,
                                         viewport={"width": width, "height": 1000})
    query = "MATCH (a:Airport)-[:FLIGHT]->(b:Airport) RETURN DISTINCT a AS source, b AS target LIMIT 100"
    starters = {
        "default": {"default_query": query, "default_direction": "undirected",
                    "default_projection": "rows", "starter_description": "Airport routes · up to 200 nodes · try k-core and community detection."},
        "second": {"default_query": "MATCH p=(:User)-[:FRIEND]->(:User) RETURN p LIMIT 100",
                   "default_direction": "undirected", "default_projection": "elements"},
    }
    open_source_fixture(browser, loading_server, multiple=True, starters=starters)
    assert browser.find_element(By.ID, "cypher-editor").get_attribute("value") == query
    assert "200 nodes" in browser.find_element(By.ID, "query-starter-description").text
    assert Select(browser.find_element(By.ID, "query-graph-direction")).first_selected_option.get_attribute("value") == "undirected"
    assert Select(browser.find_element(By.ID, "query-graph-projection")).first_selected_option.get_attribute("value") == "rows"
    browser.find_element(By.ID, "preview-cypher").click()
    wait_for(browser, "previewQueries.length === 1")
    payload = browser.execute_script("return previewQueries[0]")
    assert payload["statement"] == query and payload["projection"] == "rows"
    assert payload["directed"] is False and payload["parameters"] == {}
    choose(browser, "database-dataset", "second")
    assert Select(browser.find_element(By.ID, "query-graph-projection")).first_selected_option.get_attribute("value") == "elements"
    choose(browser, "database-dataset", "default")
    edit(browser, "MATCH (n) RETURN n LIMIT 7")
    open_source_fixture(browser, loading_server, multiple=True, starters=starters)
    assert browser.find_element(By.ID, "cypher-editor").get_attribute("value") == "MATCH (n) RETURN n LIMIT 7"
    starter = browser.find_element(By.ID, "load-starter-query")
    browser.execute_script("arguments[0].scrollIntoView({block:'center'})", starter)
    starter.click()
    assert browser.find_element(By.ID, "cypher-editor").get_attribute("value") == query
    assert browser.find_element(By.ID, "cypher-parameters").get_attribute("value") == "{}"
    assert browser.execute_script("return previewQueries.length") == 0
    assert browser.execute_script("const w=document.getElementById('database-workspace');return w.scrollWidth <= w.clientWidth")
