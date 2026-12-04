"""The shared correction picker, actual validation and saved public plans in Firefox."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
import threading
from types import SimpleNamespace

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

import studio
from studio_auth import Auth
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
from graphmine_agent.analytics_planning import route_schema, plan_schema
from graphmine_agent.capture import TrainingCapture
from test_graphmine_captures import graphmine, ask, call, REPO, PASSWORD  # noqa: F401
from test_review_page_browser import click


@pytest.fixture
def picker_page(tmp_path, graphmine):
    accounts, _ = graphmine
    capture = TrainingCapture(accounts.captures, owner_of=lambda _: {'id': 'acct_ana', 'username': 'ana'})
    cards = [deepcopy(card) for card in json.loads((REPO / 'catalog/site_runtime_snapshot.json').read_text())['catalog']['problems']
             if card['id'] in {'maximum-clique', 'maximal-cliques', 'betweenness-centrality', 'k-core'}]
    next(card for card in cards if card['id'] == 'maximal-cliques')['parameters']['minimum_clique_size'].update(required=True, default=3)
    contract = plan_schema(cards, ['main'], 'cpu')
    variants = contract['properties']['plan']['anyOf'][0]['properties']['steps']['items']['oneOf']
    next(v for v in variants if v['properties']['problem']['const'] == 'maximal-cliques')['properties']['parameters']['required'] = ['minimum_clique_size']
    for turn, question, problem in [('dense', 'Pick the right dense calculation', 'maximum-clique'),
                                    ('importance', 'Review the betweenness calculation', 'betweenness-centrality')]:
        ask(capture, 'picker-session', turn, question)
        call(capture, 'picker-session', turn, 'route', {'intent': 'calculate', 'problems': [problem], 'message': ''}, route_schema(cards), question=question)
        plan = {'version': 1, 'device': 'cpu', 'steps': [{'id': 'answer', 'problem': problem, 'input': {'input': 'main'},
                'parameters': {'return_all_ties': True} if turn == 'dense' else {}, 'bindings': {}}]}
        call(capture, 'picker-session', turn, 'plan', {'status': 'ready', 'message': '', 'plan': plan}, contract,
             question=question, context={'cards': cards, 'aliases': ['main']})
        if turn == 'dense':
            capture.record('picker-session', 'feedback.saved', {'id': 'picker-feedback', 'expected_behavior': 'louvain',
                           'failure_tags': ['wrong_problem'], 'rating': 1}, turn_id=turn)
            expert = deepcopy(plan)
            expert['steps'][0].update(problem='maximal-cliques', parameters={'minimum_clique_size': 3})
            capture.record('picker-session', 'plan_approved', {'turn_id': turn, 'workflow_id': 'picker-expert', 'revision': 2,
                           'mode': 'expert', 'proposed_plan': plan, 'approved_plan': expert}, turn_id=turn)
            capture.record('picker-session', 'calculation_choice', {'turn_id': turn, 'shown': [
                {'card_id': 'top', 'rank': 1, 'problem': 'maximum-clique'}, {'card_id': 'second', 'rank': 2, 'problem': 'k-core'}],
                'chosen': {'card_id': 'second', 'rank': 2, 'problem': 'k-core'}, 'chose_top_ranked': False}, turn_id=turn)
    data = tmp_path / 'data'; data.mkdir()
    catalog = studio.Catalog(REPO)
    catalog.problems['unrecorded-analysis'] = {'id': 'unrecorded-analysis', 'name': 'Unrecorded analysis', 'family': 'dense', 'backends': []}
    app = studio.Studio(data, tmp_path / 'workspace', catalog, studio.Schemas(REPO / 'agent'), graphmine=accounts)
    key = app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    auth = Auth(tmp_path / 'auth', graphmine=accounts)
    token = auth.login('ana', PASSWORD)
    server = ThreadingHTTPServer(('127.0.0.1', 0), type('PickerServer', (studio.Handler,), {'studio': app, 'auth': auth}))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    options = Options(); options.binary_location = '/snap/firefox/current/usr/lib/firefox/firefox'; options.add_argument('-headless')
    driver = webdriver.Firefox(options=options, service=Service(executable_path='/snap/firefox/current/usr/lib/firefox/geckodriver', log_output=str(tmp_path / 'gecko.log')))
    try:
        driver.set_window_size(1500, 1100)
        base = f'http://127.0.0.1:{server.server_port}'
        driver.get(base + '/login.html')
        driver.add_cookie({'name': studio.COOKIE, 'value': token, 'path': '/'})
        driver.get(base)
        wait = WebDriverWait(driver, 15)
        wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '.row.conv'))
        next(row for row in driver.find_elements(By.CSS_SELECTOR, '.row.conv') if 'Pick the right dense calculation' in row.text).click()
        wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, '.turn-review-card')) == 2)
        driver.execute_script('''window.validationCalls = []; const originalFetch = window.fetch;
            window.fetch = async (...args) => { if (args[0] === '/api/validate') window.validationCalls.push(JSON.parse(args[1].body)); return originalFetch(...args); };
            Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {window.copiedPlan = text;}}});''')
        yield SimpleNamespace(driver=driver, app=app, key=key, wait=wait, folder=tmp_path)
    finally:
        driver.quit(); server.shutdown(); server.server_close(); thread.join(timeout=5)


def row_for(web, turn, stage):
    return next(row for row in web.app.store_for(web.key).all_effective() if row['capture']['session_id'] == 'picker-session'
                and row['capture']['turn_id'] == turn and row['capture']['stage'] == stage)


def edit(web, turn='dense', stage='plan'):
    driver = web.driver
    panel = driver.find_element(By.CSS_SELECTOR, f'[data-review-turn="{turn}"] .training-targets')
    if not panel.get_attribute('open'):
        click(driver, f'[data-review-turn="{turn}"] .training-targets > summary')
    row = row_for(web, turn, stage)
    click(driver, f'[data-sact="edit"][data-for="{row["id"]}"]')
    web.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '[data-problem-picker]'))
    return row


def choose(web, problem, trigger='[data-plan-problem="0"]'):
    click(web.driver, trigger)
    web.driver.find_element(By.CSS_SELECTOR, '.problem-search').send_keys(problem)
    click(web.driver, f'.problem-option[data-problem-id="{problem}"]')


def draft(web):
    return json.loads(web.driver.find_element(By.ID, 'output-editor').get_attribute('value'))


def test_family_order_suggestions_search_keyboard_and_themes(picker_page):
    web, driver = picker_page, picker_page.driver
    edit(web, stage='route')
    assert driver.find_element(By.ID, 'route-problem').tag_name == 'button'
    assert ' '.join(driver.find_element(By.ID, 'route-problem').text.split()) == 'Maximum clique · Dense ▾'
    click(driver, '#route-problem')
    suggested = driver.find_element(By.CSS_SELECTOR, '.problem-group.suggested')
    assert 'From feedback' in suggested.text and 'From expert revision' in suggested.text and 'Student’s chosen option' in suggested.text
    assert [el.get_attribute('data-problem-id') for el in suggested.find_elements(By.CSS_SELECTOR, '[role="option"]')] == ['community-detection', 'maximal-cliques', 'k-core']
    groups = driver.find_elements(By.CSS_SELECTOR, '[data-picker-family]')
    assert groups[0].get_attribute('data-picker-family') == 'dense'
    assert groups[0].find_element(By.CSS_SELECTOR, '.problem-group-toggle').get_attribute('aria-expanded') == 'true'
    assert all(group.find_element(By.CSS_SELECTOR, '.problem-group-toggle').get_attribute('aria-expanded') == 'false' for group in groups[1:])
    assert len(groups[0].find_elements(By.CSS_SELECTOR, '[role="option"]')) == sum(p.get('family') == 'dense' for p in web.app.catalog.problems.values())
    maximum = driver.find_element(By.CSS_SELECTOR, '.problem-option[data-problem-id="maximum-clique"]')
    assert 'model’s choice' in maximum.text and maximum.find_element(By.CSS_SELECTOR, '.problem-description').text
    assert maximum.find_element(By.CSS_SELECTOR, '.problem-guarantee').text == 'Exact'
    assert driver.execute_script("return document.querySelector('.problem-picker-results').scrollTop") == 0
    driver.save_screenshot(str(web.folder / 'problem-picker-open.png'))
    click(driver, '[data-toggle-family="importance"]')
    assert driver.find_element(By.CSS_SELECTOR, '[data-picker-family="importance"] [role="option"]')
    for theme in ('light', 'dark'):
        driver.execute_script('document.documentElement.dataset.theme = arguments[0]', theme)
        driver.save_screenshot(str(web.folder / f'problem-picker-{theme}.png'))
    driver.find_element(By.CSS_SELECTOR, '.problem-search').send_keys(Keys.ESCAPE)
    assert not driver.find_elements(By.CSS_SELECTOR, '.problem-popover')
    assert driver.find_elements(By.ID, 'output-editor') and driver.switch_to.active_element.get_attribute('id') == 'route-problem'
    driver.switch_to.active_element.send_keys(Keys.ESCAPE)
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    edit(web, 'importance', 'route')
    click(driver, '#route-problem')
    assert not driver.find_elements(By.CSS_SELECTOR, '.problem-group.suggested')
    assert driver.find_elements(By.CSS_SELECTOR, '[data-picker-family]')[0].get_attribute('data-picker-family') == 'importance'
    search = driver.find_element(By.CSS_SELECTOR, '.problem-search')
    assert driver.switch_to.active_element == search
    search.send_keys('COMMUNITY')
    option = driver.find_element(By.CSS_SELECTOR, '.problem-option[data-problem-id="community-detection"]')
    assert option.find_elements(By.TAG_NAME, 'mark')
    driver.save_screenshot(str(web.folder / 'problem-picker-search.png'))
    assert all(el.get_attribute('aria-expanded') == 'true' for el in driver.find_elements(By.CSS_SELECTOR, '.problem-group-toggle'))
    search.send_keys(Keys.ARROW_DOWN)
    assert search.get_attribute('aria-activedescendant') == driver.find_elements(By.CSS_SELECTOR, '[role="option"]')[1].get_attribute('id')
    search.send_keys(Keys.ARROW_UP)
    assert search.get_attribute('aria-activedescendant') == driver.find_elements(By.CSS_SELECTOR, '[role="option"]')[0].get_attribute('id')
    search.send_keys(Keys.CONTROL, 'a'); search.send_keys('leiden')
    assert driver.find_element(By.CSS_SELECTOR, '.problem-aliases mark').text.lower() == 'leiden'
    search.send_keys(Keys.ENTER)
    assert draft(web)['problems'] == ['community-detection']
    assert not driver.find_elements(By.CSS_SELECTOR, '.problem-popover')
    click(driver, '#route-problem')
    assert driver.find_elements(By.CSS_SELECTOR, '[data-picker-family]')[0].get_attribute('data-picker-family') == 'importance'
    assert driver.find_element(By.CSS_SELECTOR, '.problem-option[data-problem-id="betweenness-centrality"] .model-choice')


def test_plan_reset_defaults_validation_save_and_copy(picker_page):
    web, driver = picker_page, picker_page.driver
    row = edit(web)
    original = draft(web)
    choose(web, 'maximal-cliques')
    plan = draft(web)
    step = plan['steps'][0]
    assert step['problem'] == 'maximal-cliques' and step['parameters'] == {'minimum_clique_size': 3}
    assert step['input'] == original['steps'][0]['input'] and step['bindings'] == original['steps'][0]['bindings']
    assert 'Parameters reset for Maximal cliques (1 dropped: return_all_ties)' in driver.find_element(By.CSS_SELECTOR, '.parameter-reset-note').text
    assert driver.find_element(By.CSS_SELECTOR, '[data-plan-param="minimum_clique_size"]').get_attribute('value') == '3'
    assert driver.find_element(By.CSS_SELECTOR, '[data-plan-param="result_limit"]').get_attribute('placeholder') == 'default: null'
    web.wait.until(lambda d: d.find_element(By.ID, 'save-output').is_enabled())
    assert any(request.get('workflow_plan') == plan for request in driver.execute_script('return window.validationCalls'))
    assert row_for(web, 'dense', 'plan')['expected_output'] is None
    click(driver, '#save-output')
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    saved = row_for(web, 'dense', 'plan')
    assert saved['workflow_plan'] == plan and saved['edit_source'] == 'manual'
    validate_workflow_plan(plan, ['main'])
    assert not web.app.store_for(web.key)._capture_error(saved)
    click(driver, f'[data-sact="copy"][data-for="{row["id"]}"]')
    copied = json.loads(web.wait.until(lambda d: d.execute_script('return window.copiedPlan')))
    assert copied == plan
    (web.folder / 'corrected-public-plan.json').write_text(json.dumps(copied))


def test_route_checkbox_resets_and_validates_both_targets(picker_page):
    web, driver = picker_page, picker_page.driver
    route = edit(web, stage='route')
    original = deepcopy(row_for(web, 'dense', 'plan')['workflow_plan'])
    choose(web, 'maximal-cliques', '#route-problem')
    click(driver, '#apply-route-plan')
    web.wait.until(lambda d: d.find_element(By.ID, 'save-output').is_enabled())
    assert '1 dropped: return_all_ties' in driver.find_element(By.ID, 'route-plan-reset').text
    assert row_for(web, 'dense', 'plan')['workflow_plan'] == original
    checks = driver.execute_script('return window.validationCalls')
    assert any(request['id'] == route['id'] for request in checks)
    assert any(request.get('workflow_plan', {}).get('steps', [{}])[0].get('parameters') == {'minimum_clique_size': 3} for request in checks)
    click(driver, '#save-output')
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    assert row_for(web, 'dense', 'route')['expected_output']['problems'] == ['maximal-cliques']
    saved = row_for(web, 'dense', 'plan')['workflow_plan']
    assert saved['steps'][0]['parameters'] == {'minimum_clique_size': 3}
    assert saved['steps'][0]['input'] == original['steps'][0]['input'] and saved['steps'][0]['bindings'] == {}
    validate_workflow_plan(saved, ['main'])


def test_missing_variants_and_invalid_references_stay_editable(picker_page):
    web, driver = picker_page, picker_page.driver
    edit(web)
    choose(web, 'pagerank')
    assert 'saved catalog' in driver.find_element(By.CSS_SELECTOR, '.parameter-source').text
    assert driver.find_element(By.CSS_SELECTOR, '[data-plan-param="alpha"]').get_attribute('placeholder') == 'default: 0.85'
    assert draft(web)['steps'][0]['parameters'] == {}
    choose(web, 'unrecorded-analysis')
    assert driver.find_element(By.CSS_SELECTOR, '.parameter-missing').text == 'Parameters for this problem aren’t in the recorded contract. Edit in Advanced JSON.'
    assert draft(web)['steps'][0]['parameters'] == {}
    web.wait.until(lambda d: 'fails validation' in d.find_element(By.ID, 'editor-state').text)
    assert not driver.find_element(By.ID, 'save-output').is_enabled()
    invalid = draft(web)
    invalid['steps'][0]['input'] = {'input': 'missing-graph'}
    invalid['steps'][0]['bindings'] = {'old_parameter': {'input': 'main'}}
    driver.execute_script('''const editor = document.getElementById('output-editor');
        editor.closest('details').open = true; editor.focus(); editor.value = JSON.stringify(arguments[0]); editor.dispatchEvent(new Event('input'));''', invalid)
    choose(web, 'maximal-cliques')
    result = draft(web)
    assert result['steps'][0]['input'] == invalid['steps'][0]['input'] and result['steps'][0]['bindings'] == invalid['steps'][0]['bindings']
    assert len(driver.find_elements(By.CSS_SELECTOR, '.reference-invalid')) == 2
    web.wait.until(lambda d: 'fails validation' in d.find_element(By.ID, 'editor-state').text)
    assert not driver.find_element(By.ID, 'save-output').is_enabled()
    assert driver.find_element(By.ID, 'editor-issues').text
    assert row_for(web, 'dense', 'plan')['expected_output'] is None
