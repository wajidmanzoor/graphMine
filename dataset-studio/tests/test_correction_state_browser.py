"""Each of the nine correction/display regressions against the three-turn capture."""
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
from test_graphmine_captures import graphmine, PASSWORD  # noqa: F401
from test_correction_state import correction_case, correct, REVISION_ANSWER  # noqa: F401
from test_review_page_browser import click


@pytest.fixture
def correction_browser(correction_case):
    case = correction_case
    auth = Auth(case.folder / 'auth', graphmine=case.accounts)
    token = auth.login('ana', PASSWORD)
    server = ThreadingHTTPServer(('127.0.0.1', 0), type('CorrectionServer', (studio.Handler,), {'studio': case.app, 'auth': auth}))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    options = Options(); options.binary_location = '/snap/firefox/current/usr/lib/firefox/firefox'; options.add_argument('-headless')
    driver = webdriver.Firefox(options=options, service=Service(executable_path='/snap/firefox/current/usr/lib/firefox/geckodriver', log_output=str(case.folder / 'gecko.log')))
    try:
        driver.set_window_size(1500, 1100)
        url = f'http://127.0.0.1:{server.server_port}'
        driver.get(url + '/login.html'); driver.add_cookie({'name': studio.COOKIE, 'value': token, 'path': '/'})
        driver.get(url)
        wait = WebDriverWait(driver, 15)
        wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '.row.conv'))
        next(row for row in driver.find_elements(By.CSS_SELECTOR, '.row.conv') if 'Explain the meaning of a k-core' in row.text).click()
        wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, '.turn-review-card')) == 3)
        yield SimpleNamespace(case=case, driver=driver, wait=wait)
    finally:
        driver.save_screenshot(str(case.folder / 'last-state.png'))
        driver.quit(); server.shutdown(); server.server_close(); thread.join(timeout=5)


def target(web, turn='communities', stage='route', revision=None):
    row = web.case.row(turn, stage, revision)
    details = web.driver.find_element(By.CSS_SELECTOR, f'[data-review-turn="{turn}"] .training-targets')
    if not details.get_attribute('open'):
        click(web.driver, f'[data-review-turn="{turn}"] .training-targets > summary')
    return row, f'[data-step="{row["id"]}"]'


def edit(web, turn='communities', stage='route'):
    row, selector = target(web, turn, stage)
    click(web.driver, f'{selector} [data-sact="edit"]')
    web.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '[data-problem-picker]'))
    web.wait.until(lambda d: d.find_element(By.ID, 'save-output').is_enabled())
    return row, selector


def pick(web, problem):
    click(web.driver, '#route-problem')
    web.driver.find_element(By.CSS_SELECTOR, '.problem-search').send_keys(problem)
    click(web.driver, f'.problem-option[data-problem-id="{problem}"]')


def refresh(web):
    web.driver.execute_async_script('window.DatasetStudio.state.editing = null; loadExamples().then(() => arguments[0]())')
    web.wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, '.turn-review-card')) == 3)


@pytest.mark.parametrize('action', ['approved', 'feedback', 'chosen', 'selected', 'revert', 'plan'])
def test_1_one_click_closes_editor_and_stale_save_is_rejected(correction_browser, action):
    web, driver = correction_browser, correction_browser.driver
    if action == 'revert':
        row = web.case.row('communities', 'route')
        correct(web.case, 'communities', 'route', {'expected_output': {**row['output'], 'problems': ['community-detection']}})
        refresh(web)
    row, selector = edit(web, stage='plan' if action == 'plan' else 'route')
    driver.execute_script('window.oldEditor = JSON.parse(JSON.stringify(window.DatasetStudio.state.editing))')
    if action == 'selected':
        pick(web, 'community-detection')
    attribute = {'approved': 'data-use-approved-route', 'feedback': 'data-use-expected-route', 'chosen': 'data-use-chosen-route',
                 'selected': 'data-use-picked-route', 'revert': 'data-revert-target', 'plan': 'data-use-revision'}[action]
    click(driver, f'{selector} [{attribute}]')
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    saved = deepcopy(web.case.store.effective(row['id'])['expected_output'])
    # A stale tab, including one whose row cache has refreshed, must still use
    # the version captured when its editor opened.
    driver.execute_script('window.DatasetStudio.state.editing = window.oldEditor; renderDetail()')
    web.wait.until(lambda d: d.find_element(By.ID, 'save-output').is_enabled())
    click(driver, '#save-output')
    web.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '.editor-conflict'))
    assert 'This row was changed after you opened the editor. Reload to see the latest.' in driver.find_element(By.CSS_SELECTOR, '.editor-conflict').text
    assert not driver.find_element(By.ID, 'save-output').is_enabled()
    assert web.case.store.effective(row['id'])['expected_output'] == saved
    click(driver, '[data-reload-editor]')
    web.wait.until(lambda d: not d.find_elements(By.CSS_SELECTOR, '.editor-conflict'))
    assert driver.execute_script('return window.DatasetStudio.state.editing.versions.expected_target_revision') == web.case.store.effective(row['id'])['target_revision']


def test_2_route_has_one_grouped_picker_and_only_different_source_buttons(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    _, selector = target(web)
    assert not driver.find_elements(By.CSS_SELECTOR, '[data-problem-picker], [data-feedback-problem]')
    assert not driver.find_elements(By.CSS_SELECTOR, f'{selector} datalist')
    assert driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-approved-route]')
    edit(web)
    assert len(driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-problem-picker]')) == 1
    assert not driver.find_elements(By.CSS_SELECTOR, '[data-feedback-problem]')
    assert not driver.find_elements(By.CSS_SELECTOR, f'{selector} datalist')
    pick(web, 'community-detection')
    assert not driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-approved-route], {selector} [data-use-expected-route], {selector} [data-use-chosen-route]')
    click(driver, f'{selector} [data-use-picked-route]')
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    assert not driver.find_elements(By.CSS_SELECTOR, '[data-problem-picker]')
    assert 'Community detection' in driver.find_element(By.CSS_SELECTOR, f'{selector} .route-current').text
    edit(web)
    pick(web, 'k-core')
    # A source matching the saved target differs from this new draft.
    assert driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-expected-route]')
    click(driver, '[data-act="cancel-edit"]')
    _, selector = edit(web, 'core', 'route')
    assert not driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-chosen-route]')
    pick(web, 'community-detection')
    # A recorded top choice is also available when it differs from the draft.
    assert driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-chosen-route]')


@pytest.mark.parametrize('concurrent_plan_change', [False, True])
def test_one_click_apply_to_plan_is_atomic_and_uses_opened_versions(correction_browser, concurrent_plan_change):
    web, driver = correction_browser, correction_browser.driver
    route, selector = edit(web)
    click(driver, '#apply-route-plan')
    web.wait.until(lambda d: d.find_element(By.ID, 'save-output').is_enabled())
    if concurrent_plan_change:
        plan = correct(web.case, 'communities', 'plan', {'workflow_plan': web.case.expert_core})
    click(driver, f'{selector} [data-use-approved-route]')
    if concurrent_plan_change:
        web.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '.editor-conflict [data-reload-editor]'))
        assert web.case.row('communities', 'route')['expected_output'] == route['expected_output']
        assert web.case.row('communities', 'plan')['expected_output'] == plan['expected_output']
    else:
        web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
        assert web.case.row('communities', 'route')['expected_output']['problems'] == ['community-detection']
        saved = web.case.row('communities', 'plan')
        assert saved['workflow_plan'] == web.case.expert_communities and not saved.get('stale')


def test_3_corrected_rows_and_ready_turns_share_list_and_facet_status(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    row, selector = target(web, 'core', 'plan')
    click(driver, f'{selector} [data-use-revision]')
    web.wait.until(lambda _: web.case.row('core', 'plan')['corrected'])
    header = driver.find_element(By.CSS_SELECTOR, selector + ' > header')
    assert 'Corrected by ana' in header.text and 'Needs fix' not in header.text
    correct(web.case, 'core', 'plan', {'review': 'needs_fix'}); refresh(web)
    _, selector = target(web, 'core', 'plan')
    assert driver.find_element(By.CSS_SELECTOR, f'{selector} > header .status-badge').get_attribute('title') == 'Needs fix'
    turn_header = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="core"] > header')
    assert turn_header.text.count('Needs fix') == 1
    correct(web.case, 'communities', 'plan', {'workflow_plan': web.case.expert_communities})
    route = web.case.row('communities', 'route')
    correct(web.case, 'communities', 'route', {'expected_output': {**route['output'], 'problems': ['community-detection']}})
    # Approvals of stale evidence need the existing explicit admin override.
    studio.ACTOR.admin = True
    try:
        for row in web.case.store.all_effective():
            if row['capture']['session_id'] == web.case.session:
                web.case.store.update(row['id'], {'review': 'approved', 'stale_override': True}, row['revision'])
    finally:
        studio.ACTOR.admin = False
    refresh(web)
    assert len(driver.find_elements(By.CSS_SELECTOR, '.turn-review-card > header .status-badge[title="Ready"]')) == 3
    selected = driver.find_element(By.CSS_SELECTOR, '.row.conv.current')
    assert selected.find_element(By.CSS_SELECTOR, '.status-badge[title="Ready"]')
    if not driver.find_element(By.CSS_SELECTOR, '.facet[data-key="review"]').get_attribute('open'):
        click(driver, '.facet[data-key="review"] > summary')
    click(driver, '[data-facet="review"][value="ready"]')
    assert len(driver.find_elements(By.CSS_SELECTOR, '.row.conv')) == 1


def test_4_agreeing_plan_is_fresh_mismatch_reset_and_stale_counts_are_separate(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    correct(web.case, 'communities', 'plan', {'workflow_plan': web.case.expert_communities})
    refresh(web)
    _, selector = target(web)
    click(driver, f'{selector} [data-use-approved-route]')
    web.wait.until(lambda _: web.case.row('communities', 'route')['corrected'])
    plan = web.case.row('communities', 'plan')
    assert not plan.get('stale')
    _, plan_selector = target(web, 'communities', 'plan')
    assert not driver.find_elements(By.CSS_SELECTOR, plan_selector + ' [data-use-revision]')
    route = web.case.row('core', 'route')
    correct(web.case, 'core', 'route', {'expected_output': {**route['output'], 'message': 42}})
    refresh(web)
    listed = driver.find_element(By.CSS_SELECTOR, '.row.conv.current').text
    assert '1 step with errors' in listed and '2 stale' in listed
    correct(web.case, 'communities', 'plan', {'expected_output': None}); refresh(web)
    _, plan_selector = edit(web, 'communities', 'plan')
    mismatch = driver.find_element(By.CSS_SELECTOR, '.route-plan-mismatch')
    assert 'Plan uses k-core but the corrected route is community-detection' in mismatch.text
    click(driver, '[data-apply-route-problem]')
    web.wait.until(lambda d: not d.find_elements(By.ID, 'output-editor'))
    saved = web.case.row('communities', 'plan')
    assert saved['workflow_plan']['steps'][0]['parameters'] == {}
    assert saved['workflow_plan']['steps'][0]['input'] == {'input': 'main'}
    assert not saved.get('stale') and not driver.find_elements(By.CSS_SELECTOR, '.route-plan-mismatch')
    assert web.case.row('communities', 'answer', 1)['stale']
    assert not web.case.row('communities', 'answer', 3).get('stale')


def test_5_false_feedback_is_no_with_negative_style(correction_browser):
    driver = correction_browser.driver
    no = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="communities"] [data-feedback-label="Right analysis"]')
    assert 'Right analysis: No' in ' '.join(no.text.split())
    assert no.find_element(By.CSS_SELECTOR, '.feedback-negative').text == 'No'
    yes = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="concept"] [data-feedback-label="Right analysis"]')
    assert 'Right analysis: Yes' in ' '.join(yes.text.split())
    assert not driver.find_elements(By.CSS_SELECTOR, '[data-review-turn="core"] [data-feedback-label="Right analysis"]')


def test_6_captured_revision_text_once_and_deduplicated_readable_facts(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    revision = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="communities"] .expert-revision')
    assert revision.text.count(REVISION_ANSWER) == 1
    assert 'Calculation completed. See Facts used' not in revision.text
    click(driver, '[data-review-turn="communities"] .expert-revision .facts-used > summary')
    chips = [el.text for el in revision.find_elements(By.CSS_SELECTOR, '.fact-chip')]
    assert set(chips) == {'Groups: 6', 'Largest sizes: 80, 33, 32, 30, 21', 'Vertices: 200'}
    assert len(chips) == 3 and 'returned count' not in revision.text
    original = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="communities"] .turn-answer')
    assert original.text.count('The core contains 200 vertices.') == 1
    for theme in ('light', 'dark'):
        driver.execute_script('document.documentElement.dataset.theme = arguments[0]', theme)
        driver.save_screenshot(str(web.case.folder / f'correction-state-{theme}.png'))


def test_7_expected_hints_distinguish_problem_parameters_unresolved_and_concept(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    communities = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="communities"] .turn-feedback')
    assert 'Expected problem: Divide a network into communities (community-detection)' in communities.text
    unresolved = next(el for el in communities.find_elements(By.CSS_SELECTOR, '[data-feedback-label="Expected answer"]') if 'Explain the result' in el.text)
    assert not unresolved.find_elements(By.CSS_SELECTOR, '.expected-hint')
    assert not driver.find_elements(By.CSS_SELECTOR, '[data-review-turn="concept"] .expected-hint')
    parameters = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="core"] .expected-hint')
    assert 'Same problem; check the Plan parameters' in parameters.text
    core_route = web.case.row('core', 'route')
    hint = lambda text: driver.execute_script('return expectedHint(arguments[0], window.DatasetStudio.state.byId.get(arguments[1]))', text, core_route['id'])
    assert hint('requested_k should be 3')['kind'] == 'parameters'
    assert hint('community-detection with requested_k = 3')['kind'] == 'problem'
    click(driver, '[data-review-turn="core"] [data-open-plan]')
    web.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, '[data-plan-problem]'))
    click(driver, '[data-act="cancel-edit"]')
    _, selector = target(web)
    click(driver, f'{selector} [data-use-expected-route]')
    web.wait.until(lambda _: web.case.row('communities', 'route')['corrected'])
    hints = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="communities"] .turn-feedback').text
    assert 'Same problem; check the Plan parameters' in hints and 'Expected problem:' not in hints
    assert not driver.find_elements(By.CSS_SELECTOR, f'{selector} [data-use-expected-route]')


def test_8_feedback_labels_order_and_sources(correction_browser):
    driver = correction_browser.driver
    items = driver.find_elements(By.CSS_SELECTOR, '[data-review-turn="concept"] .turn-feedback [data-feedback-label]')
    assert [item.get_attribute('data-feedback-label') for item in items] == ['Rating', 'Right analysis', 'Tags', 'Note', 'Research note', 'Expected answer', 'Correction']
    assert 'Explain the neighbors more clearly.' in items[3].text
    assert 'Compare this definition with the lecture.' in items[4].text
    assert items[4].find_element(By.CSS_SELECTOR, '.feedback-source').text == 'command'
    assert items[-1].find_element(By.CSS_SELECTOR, '.feedback-source').text == 'command'
    assert 'User supplied a corrected answer' not in driver.find_element(By.TAG_NAME, 'body').text


def test_9_concept_turn_has_no_calculation_sections(correction_browser):
    web, driver = correction_browser, correction_browser.driver
    summary = driver.find_element(By.CSS_SELECTOR, '[data-review-turn="concept"] .system-summary')
    assert 'No calculation in this turn' in summary.text
    assert 'Backend:' not in summary.text and 'Plan:' not in summary.text and 'Calculation options' not in summary.text
    assert not summary.find_elements(By.CSS_SELECTOR, '.shown-option, [data-copy-original-plan]')
    target(web, 'concept', 'route')
    assert [el.text.split(' · ')[1] for el in driver.find_elements(By.CSS_SELECTOR, '[data-review-turn="concept"] .training-target > header > b')] == ['Route row', 'Answer row']
