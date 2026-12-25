"""Browser uploads, role preservation and actual native pattern calculations.

The shared fixture replays only routing decisions; uploads and results are real.
"""

import json

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

from test_analytics_workspace import (authored_model_transport, browser, server,  # noqa: F401
                                    capture, chat, choose_device, data_files, manual)


def csv_upload(browser, tmp_path, name, edges, role, *, header="source,target", timestamp_unit="seconds"):
    data_files(browser)
    browser.execute_script("document.getElementById('upload-settings').open = true")
    Select(browser.find_element(By.ID, "upload-role")).select_by_value(role)
    Select(browser.find_element(By.ID, "csv-timestamp-unit")).select_by_value(timestamp_unit)
    path = tmp_path / name
    path.write_text(header + "\n" + "\n".join(edges) + "\n")
    before = browser.execute_script("return GraphMineWorkspace.state.files.length")
    browser.find_element(By.ID, "source-file-upload").send_keys(str(path))
    WebDriverWait(browser, 20).until(lambda d: d.find_element(By.ID, "confirm-import").is_enabled())
    browser.find_element(By.ID, "confirm-import").click()
    WebDriverWait(browser, 30).until(lambda d: d.execute_script(
        "return GraphMineWorkspace.state.files.length === arguments[0] + 1 && !document.getElementById('database-workspace')", before))
    return browser.execute_script("return GraphMineWorkspace.state.files.at(-1).id")


def test_primary_secondary_csv_acceptance(browser, tmp_path):
    choose_device(browser, "cpu")
    primary = csv_upload(browser, tmp_path, "data.csv",
        ["1,2", "2,3", "3,1", "3,4", "4,5", "5,3", "5,6", "6,7", "7,8", "8,5", "2,6"], "graph")
    secondary = csv_upload(browser, tmp_path, "triangle.csv", ["a,b", "b,c", "c,a"], "query_graph")
    assert browser.execute_script("return GraphMineWorkspace.state.active") == primary
    assert browser.execute_script("return document.getElementById('active-input').textContent").endswith("triangle.csv · Secondary")
    for question, problem, summary in [
        ("How many times does this triangle pattern appear in my graph?", "motif-counting", "triangle: 2"),
        ("find every match of this pattern", "subgraph-isomorphism", "2 matching vertex sets (12 vertex mappings)"),
    ]:
        chat(browser)
        before = browser.execute_script("return GraphMineWorkspace.state.record?.id")
        browser.find_element(By.ID, "question").send_keys(question)
        browser.find_element(By.ID, "plan-question").click()
        WebDriverWait(browser, 40).until(lambda d: d.execute_script(
            "return !GraphMineWorkspace.state.busy && [...document.querySelectorAll('[data-pick-option]')].some(b=>!b.disabled)"))
        browser.find_elements(By.CSS_SELECTOR, "[data-pick-option]")[-1].click()
        WebDriverWait(browser, 60).until(lambda d: d.execute_script(
            "const r=GraphMineWorkspace.state.record; return r && r.id !== arguments[0] && r.status === 'completed'", before))
        WebDriverWait(browser, 30).until(lambda d: summary.lower() in d.find_element(By.ID, "messages").text.lower())
        assert browser.execute_script("return GraphMineWorkspace.state.active") == primary
        refs = browser.execute_script("return GraphMineWorkspace.state.record.input_files")
        assert refs["main"]["file_id"] == primary
        assert next(ref for ref in refs.values() if ref["file_id"] == secondary)["role"] == "query_graph"
        assert browser.execute_script("return GraphMineWorkspace.state.record.validation.plan.steps[0].problem") == problem
    capture(browser, "primary-secondary-pattern-results.png")
    browser.refresh()
    WebDriverWait(browser, 30).until(lambda d: d.execute_script("return GraphMineWorkspace?.state.active === arguments[0] && !GraphMineWorkspace.state.busy", primary))
    assert browser.execute_script("return GraphMineWorkspace.state.files.find(f=>f.id===arguments[0]).role", secondary) == "query_graph"


def test_pattern_parameter_pickers_use_secondary_files_and_keep_json_fallback(browser, tmp_path):
    csv_upload(browser, tmp_path, "data.csv", ["1,2", "2,3", "3,1"], "graph")
    csv_upload(browser, tmp_path, "triangle.csv", ["a,b", "b,c", "c,a"], "query_graph")
    manual(browser)
    for problem, parameter in [("motif-counting", "motifs"), ("temporal-motifs", "temporal_motif"), ("subgraph-isomorphism", "query_graph")]:
        Select(browser.find_element(By.ID, "problem-select")).select_by_value(problem)
        picker = Select(browser.find_element(By.CSS_SELECTOR, f'[data-binding-parameter="{parameter}"]'))
        assert bool(picker.is_multiple) == (parameter == "motifs")
        assert "triangle.csv" in picker.first_selected_option.text
        assert not any("data.csv" in option.text for option in picker.options)
        textarea = browser.find_element(By.CSS_SELECTOR, f'[data-parameter="{parameter}"]')
        assert not textarea.is_enabled()
        if picker.is_multiple:
            picker.deselect_all()
        picker.select_by_value("")
        assert textarea.is_enabled()
    # Restricting the Primary to a selected subgraph must retain its pattern inputs.
    browser.execute_script("GraphMineWorkspace.state.pendingSelectionInput = GraphMineWorkspace.state.active")
    Select(browser.find_element(By.ID, "problem-select")).select_by_value("motif-counting")
    picker = Select(browser.find_element(By.CSS_SELECTOR, '[data-binding-parameter="motifs"]'))
    assert "triangle.csv" in picker.first_selected_option.text


def test_structured_upload_kinds_survive_reopening_without_browser_memory(browser, tmp_path):
    inputs = {
        "feature_vectors": {"dataset_id": "points", "dimension": 1,
            "vectors": [{"id": 0, "values": [0]}, {"id": 1, "values": [1]}]},
        "hypergraph": {"graph": {"id": "hyper"}, "vertices": [{"id": 0}, {"id": 1}],
            "hyperedges": [{"id": "edge", "vertices": [0, 1]}]},
        "graph_collection": {"dataset_id": "collection", "graphs": []},
    }
    files = {}
    for kind, value in inputs.items():
        data_files(browser)
        browser.execute_script("document.getElementById('upload-settings').open = true")
        Select(browser.find_element(By.ID, "upload-kind")).select_by_value(kind)
        if files:
            previous_kind = next(reversed(files))
            assert browser.execute_script("return GraphMineWorkspace.state.kinds[arguments[0]]", files[previous_kind]) == previous_kind
        path = tmp_path / f"{kind}.json"
        path.write_text(json.dumps(value))
        before = browser.execute_script("return GraphMineWorkspace.state.files.length")
        browser.find_element(By.ID, "source-file-upload").send_keys(str(path))
        WebDriverWait(browser, 30).until(lambda d: d.execute_script(
            "return GraphMineWorkspace.state.files.length === arguments[0] + 1 && !document.getElementById('database-workspace')", before))
        files[kind] = browser.execute_script("return GraphMineWorkspace.state.active")
    browser.execute_script("localStorage.removeItem(`graphmine.inputKinds.${GraphMineWorkspace.state.session.id}`)")
    browser.refresh()
    WebDriverWait(browser, 30).until(lambda d: d.execute_script(
        "return GraphMineWorkspace?.state.files.length === 3 && !GraphMineWorkspace.state.busy"))
    for kind, file in files.items():
        assert browser.execute_script("return GraphMineWorkspace.state.kinds[arguments[0]]", file) == kind
        assert browser.execute_script("return GraphMineWorkspace.state.files.find(f=>f.id===arguments[0]).provenance.kind", file) == kind


def test_csv_timestamp_unit_is_saved_from_upload_settings(browser, tmp_path):
    file = csv_upload(browser, tmp_path, "events.csv", ["0,1,1000", "1,2,1500"], "graph",
        header="source,target,timestamp", timestamp_unit="milliseconds")
    assert browser.execute_script(
        "return GraphMineWorkspace.state.files.find(f=>f.id===arguments[0]).metadata.semantic_context.timestamp_unit", file) == "milliseconds"
