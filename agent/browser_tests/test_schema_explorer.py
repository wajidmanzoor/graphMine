"""Select real rendered circles, inspect attributes, and navigate a schema."""

import pytest
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select

from test_query_previews import open_source_fixture
from test_workspace_loading import loading_browser, loading_server, wait_for  # noqa: F401


SCHEMA = {
    "entities": [
        {"id": "user", "label": "User", "properties": [{"name": "name", "type": "STRING"}, {"name": "review_count", "type": "INTEGER"}, {"name": "joined_at"}]},
        {"id": "review", "label": "Review", "properties": [{"name": "text"}, {"name": "stars"}]},
        {"id": "business", "label": "Business", "properties": [{"name": "name"}, {"name": "rating"}]},
        {"id": "category", "label": "Category", "properties": []},
    ],
    "relationships": [
        {"id": "wrote", "label": "WROTE", "source_entity": "user", "target_entity": "review", "properties": [{"name": "date", "type": "DATE"}]},
        {"id": "reviews", "label": "REVIEWS", "source_entity": "review", "target_entity": "business", "properties": []},
        {"id": "friend", "label": "FRIEND", "source_entity": "user", "target_entity": "user", "properties": []},
    ],
    "message": "All catalog labels are shown. Attributes are sampled.",
}


def fixture(browser, server, schema=SCHEMA):
    open_source_fixture(browser, server)
    browser.execute_script("""
      const original = window.fetch; window.schemaFixture = arguments[0]; window.schemaReads = 0;
      window.schemaFail = false; window.schemaDefer = false;
      window.fetch = (path, options) => {
        if (String(path).includes('/schema?') && String(path).includes('diagram=true')) {
          window.schemaReads++;
          if (window.schemaFail) return Promise.resolve(new Response(JSON.stringify({error:{message:'Schema temporarily unavailable',code:'database_schema'}}), {status:502,headers:{'Content-Type':'application/json'}}));
          const reply = () => new Response(JSON.stringify(window.schemaFixture), {headers:{'Content-Type':'application/json'}});
          if (window.schemaDefer) return new Promise(resolve => {window.resolveSchema = () => resolve(reply());});
          return Promise.resolve(reply());
        }
        return original(path, options);
      };
    """, schema)


def open_schema(browser):
    browser.execute_script("document.getElementById('open-dataset-schema').click()")
    wait_for(browser, "document.querySelector('.workspace-schema-canvas')?._cyreg?.cy?.nodes().length > 0")
    wait_for(browser, "document.querySelector('.workspace-schema-canvas').getAttribute('aria-busy') === 'false'")
    wait_for(browser, "document.querySelector('.workspace-schema-canvas')._cyreg.cy.nodes().every(n => n.renderedPosition('x') > 0 && n.renderedPosition('x') < n.cy().width())")


def test_circle_click_attributes_relationship_navigation_and_zoom(loading_browser, loading_server, tmp_path):
    browser = loading_browser
    fixture(browser, loading_server)
    original_query = browser.find_element(By.ID, 'cypher-editor').get_attribute('value')
    open_schema(browser)
    canvas = browser.find_element(By.CLASS_NAME, 'workspace-schema-canvas')
    browser.execute_script("arguments[0].scrollIntoView({block:'center'})", canvas)
    shape = browser.execute_script("""
      const cy=document.querySelector('.workspace-schema-canvas')._cyreg.cy;
      const n=cy.nodes().filter(n=>n.data('original').id==='user');
      const rect=cy.container().getBoundingClientRect(), position=n.renderedPosition();
      return {shape:n.style('shape'),w:n.width(),h:n.height(),label:n.data('label'),x:rect.x+position.x,y:rect.y+position.y};
    """)
    assert shape['shape'] == 'ellipse' and shape['w'] == shape['h'] and shape['label'] == 'User'
    actions = ActionBuilder(browser)
    actions.pointer_action.move_to_location(round(shape['x']), round(shape['y']))
    actions.pointer_action.click(); actions.perform()
    wait_for(browser, "document.querySelector('#schema-inspector h3')?.textContent === 'User'")
    before = browser.execute_script("return document.querySelector('.workspace-schema-canvas')._cyreg.cy.nodes().filter(n=>n.data('original').id==='user').position('y')")
    drag = ActionBuilder(browser)
    drag.pointer_action.move_to_location(round(shape['x']), round(shape['y']))
    drag.pointer_action.pointer_down()
    drag.pointer_action.move_to_location(round(shape['x']), round(shape['y'] + 35))
    drag.pointer_action.release(); drag.perform()
    after = browser.execute_script("return document.querySelector('.workspace-schema-canvas')._cyreg.cy.nodes().filter(n=>n.data('original').id==='user').position('y')")
    assert after > before + 10
    assert [item.text for item in browser.find_elements(By.CSS_SELECTOR, '.schema-attributes code')] == ['joined_at', 'name', 'review_count']
    assert 'Relationships (2)' in browser.find_element(By.ID, 'schema-inspector').text
    assert not browser.find_elements(By.CSS_SELECTOR, '#schema-inspector pre, .workspace-schema-cards')
    browser.find_element(By.CSS_SELECTOR, '[aria-label="Inspect WROTE from User to Review"]').click()
    assert browser.find_element(By.CSS_SELECTOR, '#schema-inspector h3').text == 'WROTE'
    assert browser.find_element(By.CSS_SELECTOR, '.schema-attributes code').text == 'date'
    browser.find_element(By.CSS_SELECTOR, '.schema-endpoints [aria-label="Inspect Review node type"]').click()
    assert browser.find_element(By.CSS_SELECTOR, '#schema-inspector h3').text == 'Review'
    zoom = browser.execute_script("return document.querySelector('.workspace-schema-canvas')._cyreg.cy.zoom()")
    zoom_button = browser.find_element(By.CSS_SELECTOR, '[aria-label="Zoom in"]')
    browser.execute_script("arguments[0].scrollIntoView({block:'nearest'})", zoom_button); zoom_button.click()
    assert browser.execute_script("return document.querySelector('.workspace-schema-canvas')._cyreg.cy.zoom()") > zoom
    Select(browser.find_element(By.CSS_SELECTOR, '[aria-label="Schema layout"]')).select_by_value('circle')
    assert browser.execute_script('return schemaReads') == 1
    assert browser.execute_script('return previewActions') == []
    browser.save_screenshot(str(tmp_path/'schema-selected.png'))
    browser.find_element(By.CSS_SELECTOR, '[aria-label="Close Dataset schema"]').click()
    assert browser.find_element(By.ID, 'cypher-editor').get_attribute('value') == original_query


@pytest.mark.parametrize('width', [1440, 390, 320])
def test_search_keyboard_large_attribute_lists_and_safe_text(loading_browser, loading_server, width, tmp_path):
    browser = loading_browser
    browser.browsing_context.set_viewport(context=browser.current_window_handle, viewport={'width': width, 'height': 950})
    malicious = '<img src=x onerror=window.schemaInjected=true>'
    data = {**SCHEMA, 'entities': [*SCHEMA['entities'],
        {'id': 'vehicle', 'label': 'Vehicle', 'properties': [{'name': f'attribute_{i:03d}'} for i in range(128)] + [{'name': malicious}]},
        *[{'id': f'type-{i}', 'label': f'Long_node_type_{i}', 'properties': []} for i in range(25)],
    ]}
    fixture(browser, loading_server, data); open_schema(browser)
    search = browser.find_element(By.CSS_SELECTOR, '.schema-search')
    search.send_keys('rating')
    assert [button.text for button in browser.find_elements(By.CLASS_NAME, 'schema-type-button') if button.is_displayed()] == ['Business']
    search.send_keys(Keys.ENTER)
    assert browser.find_element(By.CSS_SELECTOR, '#schema-inspector h3').text == 'Business'
    search.clear(); search.send_keys('Vehicle'); search.send_keys(Keys.ENTER)
    assert browser.find_element(By.CSS_SELECTOR, '#schema-inspector h3').text == 'Vehicle'
    assert len(browser.find_elements(By.CSS_SELECTOR, '.schema-attributes code')) == 129
    assert not browser.find_elements(By.CSS_SELECTOR, '#schema-inspector img')
    assert browser.execute_script('return window.schemaInjected || false') is False
    assert browser.execute_script("const d=document.querySelector('dialog.schema-explorer-dialog');return d.scrollWidth <= d.clientWidth && document.documentElement.scrollWidth <= innerWidth")
    browser.save_screenshot(str(tmp_path/f'schema-{width}.png'))
    browser.execute_script("document.querySelector('.schema-search').scrollIntoView({block:'nearest'})")
    search.clear(); search.send_keys('no_such_attribute')
    assert browser.find_element(By.CLASS_NAME, 'schema-search-count').text == 'No matching node types'
    assert not [b for b in browser.find_elements(By.CLASS_NAME, 'schema-type-button') if b.is_displayed()]
    assert browser.execute_script('return schemaReads') == 1


def test_empty_schema_retry_and_close_during_loading(loading_browser, loading_server):
    browser = loading_browser
    fixture(browser, loading_server, {'entities': [], 'relationships': []})
    browser.execute_script("window.schemaFail=true;document.getElementById('open-dataset-schema').click()")
    wait_for(browser, "document.querySelector('dialog.schema-explorer-dialog')?.textContent.includes('Schema temporarily unavailable')")
    browser.execute_script('window.schemaFail=false')
    browser.find_element(By.XPATH, "//button[text()='Retry schema']").click()
    wait_for(browser, "document.querySelector('dialog.schema-explorer-dialog')?.textContent.includes('No node types found')")
    assert not browser.find_element(By.CSS_SELECTOR, '.schema-search').is_displayed()
    browser.find_element(By.CSS_SELECTOR, '[aria-label="Close Dataset schema"]').click()
    browser.execute_script("window.schemaDefer=true;document.getElementById('open-dataset-schema').click()")
    wait_for(browser, 'Boolean(window.resolveSchema)')
    browser.find_element(By.CSS_SELECTOR, '[aria-label="Close Dataset schema"]').click()
    browser.execute_script('window.resolveSchema()')
    wait_for(browser, "!document.querySelector('dialog.workspace-tool-dialog')")
    assert not browser.find_elements(By.CLASS_NAME, 'schema-inspector')
