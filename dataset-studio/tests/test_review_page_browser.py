"""Recorded options, human corrections and safe answer display in the real UI."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
import threading
from types import SimpleNamespace

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

import studio
from studio_auth import Auth
from graphmine_agent.capture import TrainingCapture
from graphmine_agent.analytics_planning import route_schema, plan_schema
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
from test_graphmine_captures import graphmine, ask, call, REPO, PASSWORD  # noqa: F401


@pytest.fixture
def review_page(tmp_path, graphmine):
    accounts, _ = graphmine
    capture = TrainingCapture(accounts.captures, owner_of=lambda _: {'id': 'acct_ana', 'username': 'ana'})
    session = 'review-page'
    cards = [{'id': p, 'title': p, 'parameters': {'requested_k': {'kind': 'integer', 'minimum': 1}} if p == 'k-core' else {},
              'output_ports': {'count': {'type': 'scalar'}}} for p in ('k-core', 'maximum-clique', 'maximal-cliques')]
    plan = {'version': 1, 'device': 'cpu', 'steps': [{'id': 'answer', 'problem': 'k-core', 'input': {'input': 'main'},
                                                 'parameters': {'requested_k': 2}, 'bindings': {}}]}
    capture.record(session, 'dataset.used', {'file_id': 'file_1', 'name': 'Friends', 'graph_context': {'vertex_count': 5, 'edge_count': 8}})
    for number, question in enumerate(('Review the friend network', 'Find its communities', 'Choose a calculation'), 1):
        turn = f'r{number}'
        ask(capture, session, turn, question)
        route = {'intent': 'options', 'problems': ['maximum-clique', 'k-core', 'maximal-cliques'] if number == 1 else ['k-core'], 'message': 'Choose a calculation.'}
        call(capture, session, turn, 'route', route, route_schema(cards), question=question)
        capture.record(session, 'workflow.plan', {'turn_id': turn, 'plan': plan, 'cards': cards,
                       'source': 'saved_facts' if number == 2 else 'model', 'aliases': ['main']}, turn_id=turn)
        call(capture, session, turn, 'plan', {'status': 'ready', 'message': '', 'plan': plan}, plan_schema(cards, ['main'], 'cpu'),
             question=question, context={'cards': cards, 'aliases': ['main']})
        shown = [{'card_id': f'option_{i}', 'problem': problem, 'rank': i, 'score_if_available': 1 / i,
                  'parameters': {'requested_k': 2} if problem == 'k-core' else {}}
                 for i, problem in enumerate(route['problems'][:2] if number == 2 else route['problems'], 1)]
        if number == 2:
            shown.append({'card_id': 'option_2', 'problem': 'maximal-cliques', 'rank': 2})
        capture.record(session, 'calculation_choice', {'turn_id': turn, 'shown': shown,
            'hidden_candidates': [{'problem': 'community-detection', 'score': .1}] if number == 1 else []}, turn_id=turn)
        if number == 1:
            capture.record(session, 'calculation_choice', {'turn_id': turn, 'chosen': {'card_id': 'option_2', 'rank': 2,
                'problem': 'k-core', 'parameters': {'requested_k': 3}}, 'chose_top_ranked': False, 'edited_parameters': True}, turn_id=turn)
            capture.record(session, 'workflow.saved', {'id': 'first-run', 'revision': 1, 'mode': 'normal',
                'status': 'completed', 'validation': {'plan': plan}, 'input_files': {'main': {'file_id': 'file_1'}}}, turn_id=turn)
        if number < 3:
            answer = {'turn_id': turn, 'workflow_id': 'first-run', 'revision': 1, 'answer_source': 'saved_facts' if number == 2 else 'calculation',
                      'text': 'The answer paragraph.\nThe answer paragraph.\npartition: returned count 3',
                      'fact_ids': ['members', 'score'], 'facts': [
                          {'id': 'members', 'label': 'Members', 'value': ['neo4j:1', 'neo4j:2', 'neo4j:3']},
                          {'id': 'score', 'label': 'Score', 'value': {'numerator': '1', 'denominator': '4'}}],
                      'display_snapshot': {'table': {'rows': [{'id': 'neo4j:1', 'name': 'Alice'}]}}}
            capture.record(session, 'workflow.answer', answer, turn_id=turn)
        edited = deepcopy(plan)
        edited['steps'][0]['parameters']['requested_k'] = 3
        if number == 2:
            edited['steps'][0].update(problem='maximal-cliques', parameters={})
        capture.record(session, 'plan_approved', {'turn_id': turn, 'workflow_id': f'expert-{number}', 'revision': 2,
            'mode': 'expert', 'approved_plan': edited, 'proposed_plan': plan}, turn_id=turn)
        if number == 2:
            capture.record(session, 'feedback.saved', {'id': 'expected-route', 'expected_behavior': 'louvain',
                'failure_tags': ['wrong_problem'], 'rating': 1}, turn_id=turn)
    capture.record(session, 'workflow.chat', {'role': 'user', 'message': 'A legacy question'})
    call(capture, session, None, 'route', {'intent': 'options', 'problems': ['k-core'], 'message': ''}, route_schema(cards), question='A legacy question')
    data = tmp_path / 'data'
    data.mkdir()
    app = studio.Studio(data, tmp_path / 'workspace', studio.Catalog(REPO), studio.Schemas(REPO / 'agent'), graphmine=accounts)
    key = app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    auth = Auth(tmp_path / 'auth', graphmine=accounts)
    token = auth.login('ana', PASSWORD)
    server = ThreadingHTTPServer(('127.0.0.1', 0), type('ReviewServer', (studio.Handler,), {'studio': app, 'auth': auth}))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opts = Options()
    opts.binary_location = '/snap/firefox/current/usr/lib/firefox/firefox'
    opts.add_argument('-headless')
    driver = webdriver.Firefox(options=opts, service=Service(executable_path='/snap/firefox/current/usr/lib/firefox/geckodriver', log_output=str(tmp_path / 'gecko.log')))
    try:
        driver.set_window_size(1500, 1100)
        base = f'http://127.0.0.1:{server.server_port}'
        driver.get(base + '/login.html')
        driver.add_cookie({'name': studio.COOKIE, 'value': token, 'path': '/'})
        driver.get(base)
        wait = WebDriverWait(driver, 15)
        wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '.row.conv'))
        next(row for row in driver.find_elements(By.CSS_SELECTOR, '.row.conv') if 'Review the friend network' in row.text).click()
        wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, '.turn-review-card')) == 4)
        yield SimpleNamespace(driver=driver, app=app, key=key, wait=wait, folder=tmp_path)
    finally:
        driver.quit()
        server.shutdown(); server.server_close(); thread.join(timeout=5)


def click(driver, selector):
    element = driver.find_element(By.CSS_SELECTOR, selector)
    driver.execute_script("arguments[0].scrollIntoView({block:'center'})", element)
    element.click()


def row_for(web, turn, stage):
    return next(row for row in web.app.store_for(web.key).all_effective() if row['capture']['session_id'] == 'review-page'
                and row['capture']['turn_id'] == turn and row['capture']['stage'] == stage)


def test_options_facts_and_corrections_in_the_review_page(review_page):
    web, driver = review_page, review_page.driver
    body = driver.find_element(By.TAG_NAME, 'body').text
    assert 'Student chose option 2 of 3 (not the top pick)' in body
    assert 'parameters edited' in body and 'No option chosen, replaced by expert plan (revision 2)' in body
    assert 'Only one option was shown' in body and 'Legacy capture' in body
    assert 'Expected problem: Divide a network into communities (community-detection)' in body
    assert 'Answered from old result' in body
    summary = driver.find_element(By.CSS_SELECTOR, '.capture-page-header .capture-counts').text
    assert '1 turn with only one option' in summary and '1 turn chose a non-top option' in summary and '1 answered from old result' in summary
    answer = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="r2"] .turn-answer')
    assert answer.text.count('The answer paragraph.') == 1
    assert 'neo4j:' not in body and 'numerator' not in body and 'returned count' not in answer.text
    click(driver, '[data-review-turn="r2"] .facts-used > summary')
    assert 'Alice, 2 members (IDs hidden)' in driver.find_element(By.CSS_SELECTOR, '[data-review-turn="r2"] .fact-chips').text
    assert 'Score: 0.25' in driver.find_element(By.CSS_SELECTOR, '[data-review-turn="r2"] .fact-chips').text
    assert 'neo4j:' not in driver.find_element(By.TAG_NAME, 'body').text
    click(driver, '[data-review-turn="r2"] .hidden-identifiers > summary')
    assert 'neo4j:2' in driver.find_element(By.CSS_SELECTOR, '[data-review-turn="r2"] .hidden-identifiers').text
    click(driver, '[data-review-turn="r2"] .facts-used > summary')
    click(driver, '[data-review-turn="r1"] .training-targets > summary')
    route = row_for(web, 'r1', 'route')
    click(driver, f'[data-step="{route["id"]}"] .target-output > summary')
    target = driver.find_element(By.CSS_SELECTOR, f'[data-step="{route["id"]}"]')
    assert target.find_element(By.CSS_SELECTOR, '.target-output > summary').text == 'Model output'
    assert len(target.find_elements(By.CSS_SELECTOR, '.single-model-output')) == 1
    click(driver, '[data-use-chosen-route]')
    web.wait.until(lambda _: row_for(web, 'r1', 'route')['edit_source'] == 'chosen_option')
    assert row_for(web, 'r1', 'route')['expected_output']['problems'] == ['k-core']
    target = driver.find_element(By.CSS_SELECTOR, f'[data-step="{route["id"]}"]')
    assert 'Corrected by ana' in target.text and 'Model output → corrected' in target.text
    assert target.find_elements(By.CSS_SELECTOR, '.output-diff mark')
    click(driver, f'[data-revert-target="{route["id"]}"]')
    web.wait.until(lambda _: row_for(web, 'r1', 'route')['expected_output'] is None)
    assert 'Needs fix: no expected output yet' in driver.find_element(By.CSS_SELECTOR, f'[data-step="{route["id"]}"]').text
    click(driver, '[data-review-turn="r1"] [data-use-revision]')
    web.wait.until(lambda _: row_for(web, 'r1', 'plan')['edit_source'] == 'approved_plan')
    assert row_for(web, 'r1', 'plan')['corrected']
    click(driver, '[data-review-turn="r2"] .training-targets > summary')
    route = row_for(web, 'r2', 'route')
    assert route['review'] == 'needs_fix' and route['expected_output'] is None
    click(driver, '[data-review-turn="r2"] [data-use-expected-route]')
    web.wait.until(lambda _: row_for(web, 'r2', 'route')['edit_source'] == 'feedback_route')
    assert row_for(web, 'r2', 'route')['expected_output']['problems'] == ['community-detection']
    click(driver, '[data-review-turn="r2"] [data-use-approved-route]')
    web.wait.until(lambda _: row_for(web, 'r2', 'route')['edit_source'] == 'approved_plan')
    assert row_for(web, 'r2', 'route')['expected_output']['problems'] == ['maximal-cliques']
    for theme in ('light', 'dark'):
        driver.execute_script('document.documentElement.dataset.theme = arguments[0]', theme)
        driver.save_screenshot(str(web.folder / f'correction-review-{theme}.png'))
    driver.execute_script("document.querySelector('[data-review-turn=r1]').scrollIntoView({block:'start'})")
    driver.save_screenshot(str(web.folder / 'recorded-options.png'))


def test_facets_manual_picker_copy_and_legacy_export_control(review_page):
    web, driver = review_page, review_page.driver
    assert driver.find_elements(By.CSS_SELECTOR, '[data-facet="options_shown"][value="1"]')
    assert driver.find_elements(By.CSS_SELECTOR, '[data-facet="options_shown"][value="2"]')
    assert driver.find_elements(By.CSS_SELECTOR, '[data-facet="options_shown"][value="3"]')
    click(driver, '.facet[data-key="options_shown"] > summary')
    click(driver, '[data-facet="options_shown"][value="3"]')
    assert len(driver.find_elements(By.CSS_SELECTOR, '.row.conv')) == 1
    click(driver, '[data-facet="options_shown"][value="3"]')
    driver.execute_script("Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {window.copiedPlan = text;}}})")
    click(driver, '[data-review-turn="r1"] [data-copy-original-plan]')
    copied = json.loads(web.wait.until(lambda d: d.execute_script('return window.copiedPlan')))
    validate_workflow_plan(copied, ['main'])
    assert copied == row_for(web, 'r1', 'plan')['model_output']['plan']
    # Resolve an existing unresolved feedback string without changing captures.
    row = next(r for r in driver.find_elements(By.CSS_SELECTOR, '.row.conv') if 'Who is in the core?' in r.text)
    row.click()
    click(driver, '.training-targets > summary')
    route = next(e for e in web.app.store_for(web.key).all_effective() if e['schema'] == 'AnalyticsRoute' and 'Who is in the core?' in e['capture']['question'])
    click(driver, f'[data-sact="edit"][data-for="{route["id"]}"]')
    web.wait.until(lambda d: d.find_elements(By.ID, 'route-problem'))
    click(driver, '#route-problem')
    driver.find_element(By.CSS_SELECTOR, '.problem-search').send_keys('louvain')
    click(driver, '.problem-option[data-problem-id="community-detection"]')
    click(driver, '[data-use-picked-route]')
    store = web.app.store_for(web.key)
    web.wait.until(lambda _: any(e['edit_source'] == 'manual' and e['expected_output']['problems'] == ['community-detection'] for e in store.all_effective()))
    assert driver.find_elements(By.CSS_SELECTOR, '[data-facet="correction"][value="Corrected"]')
    click(driver, '#export-btn')
    assert not driver.find_element(By.ID, 'export-include-legacy').is_selected()
    assert 'corrected' in driver.find_element(By.ID, 'export-summary').text and 'excluded' in driver.find_element(By.ID, 'export-summary').text
