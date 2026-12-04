"""GraphMine conversations in the studio: own account only, exact inputs, reviewed targets."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import studio
from graphmine_agent.accounts import password_hash
from graphmine_agent.analytics_answers import choice_schema
from graphmine_agent.analytics_planning import generation_plan_schema, plan_schema, route_schema
from graphmine_agent.workflow_plan import to_workflow_plan
from graphmine_agent.analytics_plan_schema import validate_workflow_plan
from graphmine_agent.capture import TrainingCapture
from studio_auth import Auth, AuthError
from studio_captures import GraphMineAccounts, dataset_key
from test_analytics_integration import bundle  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "graphmine-password"
CARDS = [{"id": "k-core", "parameters": {"requested_k": {"kind": "integer", "minimum": 1, "default": 1}}, "output_ports": {"count": {"type": "scalar"}}}]
FACTS = [{"id": "f1", "statement": "The core has four members."}]
ROUTE = {"intent": "calculate", "problems": ["k-core"], "message": "Find the core."}
PLAN = {"status": "ready", "message": "Find the core.", "plan": {"version": 1, "device": "cpu", "steps": [
    {"problem": "k-core", "input": {"source": "input", "input": "main"},
     "arguments": [{"name": "requested_k", "value": {"literal": 2}}]}]}}
ANSWER = {"lead": "Here is the tightest core.", "fact_ids": ["f1"]}


def call(capture, session, turn, stage, output, schema, decoded=None, question="Who is in the core?", context=None):
    request = {"model": "planner", "messages": [
        {"role": "system", "content": f"SYSTEM {stage}"},
        {"role": "user", "content": json.dumps({"stage": stage, "question": question})}],
        "response_format": {"type": "json_schema", "json_schema": {"name": stage, "strict": True, "schema": schema}}}
    response = {"choices": [{"message": {"content": json.dumps(output), "reasoning": f"{stage} reasoning"}}]}
    capture.model_call(session, stage=stage, request=request, response=response, output=output, outcome="ok",
                       seconds=1.0, turn_id=turn, target_schema=schema, output_schema=decoded or schema, conversion_context=context)


def ask(capture, session, turn, question="Who is in the core?"):
    capture.record(session, "workflow.chat", {"turn_id": turn, "role": "user", "message": question,
                                              "inputs": {"main": {"file_id": "file_1", "kind": "graph"}}}, turn_id=turn)


def feedback(capture, session, turn, **values):
    capture.record(session, "feedback.saved", {"id": f"feedback_{len(values)}", "source": "user", **values}, turn_id=turn)


@pytest.fixture
def graphmine(tmp_path):
    store = tmp_path / "graphmine"
    store.mkdir()
    with closing(sqlite3.connect(store / "agent.sqlite3")) as db, db:
        db.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, "
                   "password_hash TEXT NOT NULL, created_at REAL NOT NULL, disabled INTEGER NOT NULL DEFAULT 0)")
        for account, name, disabled in (("acct_ana", "ana", 0), ("acct_ben", "ben", 0), ("acct_cy", "cy", 1)):
            db.execute("INSERT INTO accounts VALUES (?,?,?,0,?)", (account, name, password_hash(PASSWORD), disabled))
    owners = {"s_ana": {"id": "acct_ana", "username": "ana"}, "s_ben": {"id": "acct_ben", "username": "ben"}}
    capture = TrainingCapture(store / "captures", owner_of=owners.get)
    ask(capture, "s_ana", "t1")
    capture.record("s_ana", "dataset.used", {"file_id": "file_1", "sha256": "d" * 64, "name": "team.json"})
    call(capture, "s_ana", "t1", "route", ROUTE, route_schema(CARDS))
    decoded = plan_schema(CARDS, ["main"], "cpu")
    call(capture, "s_ana", "t1", "plan", PLAN, generation_plan_schema(decoded), decoded, context={"cards": CARDS})
    capture.record("s_ana", "workflow.answer", {"turn_id": "t1", "lead": ANSWER["lead"], "fact_ids": ["f1"],
                                                "facts": FACTS, "source": "model"}, turn_id="t1")
    call(capture, "s_ana", "t1", "answer", ANSWER, choice_schema(FACTS))
    feedback(capture, "s_ana", "t1", category="correction", what_went_wrong="Use k = 3.",
             expected_behavior="The 3-core.")
    ask(capture, "s_ben", "t9", "Ben's private question")
    call(capture, "s_ben", "t9", "route", ROUTE, route_schema(CARDS), question="Ben's private question")
    return GraphMineAccounts(store), capture


@pytest.fixture
def mine(tmp_path, graphmine):
    accounts, _capture = graphmine
    data = tmp_path / "data"
    data.mkdir()
    app = studio.Studio(data, tmp_path / "workspace", studio.Catalog(REPO), studio.Schemas(REPO / "agent"),
                        graphmine=accounts)
    studio.ACTOR.name = "ana"
    key = app.sync_captures({"id": "acct_ana", "username": "ana"})
    yield app, key
    studio.ACTOR.name = None


def by_stage(store):
    return {ex["capture"]["stage"]: ex for ex in store.all_effective()}


def revisions(store):
    return {e["id"]: e["revision"] for e in store.all_effective()}


def test_old_native_approval_uses_public_plan_without_mutating_evidence():
    from copy import deepcopy
    from graphmine_agent.workflow_plan import to_workflow_plan
    from studio_captures import _turns
    public = to_workflow_plan(PLAN["plan"], {})
    native = deepcopy(public)
    native["steps"][0].update(device="cpu", backend="native", budget={"max_output_items": 100})
    records = [{"kind": "workflow.saved", "turn_id": "t1", "data": {"id": "w1", "revision": 1,
        "mode": "expert", "approved_hash": "original-hash", "validation": {"plan": native}}}]
    original = deepcopy(records)
    run = _turns(records)["t1"]["runs"][0]
    assert run["approved_plan"] == public
    assert records == original


def test_graphmine_sign_in_links_the_account_and_never_takes_over_a_studio_account(tmp_path, graphmine):
    accounts, _ = graphmine
    auth = Auth(tmp_path / "auth", graphmine=accounts)
    auth.create_user("ben", "studio-only-password", role="admin")
    assert auth.login("ana", PASSWORD)
    assert auth.users["ana"]["graphmine"] == {"id": "acct_ana", "username": "ana"}
    assert auth.users["ana"]["password"] is None
    with pytest.raises(AuthError):
        auth.login("ana", "wrong password")
    # A GraphMine password never signs in to a studio account of the same name.
    with pytest.raises(AuthError):
        auth.login("ben", PASSWORD)
    auth.login("ben", "studio-only-password")
    assert "graphmine" not in auth.users["ben"]
    with pytest.raises(AuthError):
        auth.login("cy", PASSWORD)  # disabled in GraphMine
    # No studio password can be set, so nobody else can sign in as ana.
    with pytest.raises(AuthError):
        auth.update_user("ana", password="admin-chosen-password")
    with pytest.raises(AuthError):
        auth.change_password("ana", PASSWORD, "another-password")


def test_students_see_own_captures_and_supervisor_sees_every_student(tmp_path, graphmine):
    accounts, _ = graphmine
    auth = Auth(tmp_path / "auth", graphmine=accounts)
    auth.create_user("root", "studio-admin-password", role="admin")
    assert {link["id"] for link in auth.capture_links("root")} == {"acct_ana", "acct_ben"}
    auth.login("ana", PASSWORD)
    auth.login("ben", PASSWORD)
    ana, ben = dataset_key("acct_ana"), dataset_key("acct_ben")
    assert auth.can_access("ana", ana) and not auth.can_access("ana", ben)
    assert auth.can_access("ben", ben) and not auth.can_access("ben", ana)
    assert auth.can_access("root", ana) and auth.can_access("root", ben)
    assert {link["id"] for link in auth.capture_links("root")} == {"acct_ana", "acct_ben"}
    auth.grant("ben", ana)
    auth.update_user("ben", datasets=[ana])
    assert not auth.can_access("ben", ana)
    with closing(sqlite3.connect(accounts.database)) as db, db:
        db.execute("UPDATE accounts SET disabled=1 WHERE id='acct_ana'")
    assert not auth.can_access("ana", ana)
    assert auth.can_access("root", ana)


def test_studio_cannot_replay_even_if_an_executor_is_injected(mine):
    from types import SimpleNamespace
    from studio_engine import Engine, EngineUnavailable
    engine = Engine(REPO)
    assert engine.status()["available"] is False
    with pytest.raises(EngineUnavailable):
        engine.build({}, run=True, run_dir=None, tmp_root=None)
    def forbidden(*args, **kwargs):
        pytest.fail("Studio attempted to run GraphMine")
    store = mine[0].store_for(mine[1])
    store.engine = SimpleNamespace(available=True, build=forbidden)
    with pytest.raises(ValueError, match="does not execute"):
        store.build_context("t1", run=True)
    with pytest.raises(ValueError, match="captured model inputs"):
        store.preview_understanding(question="Q", domain_id="general", graph_id="main")


def test_each_model_call_is_a_row_with_its_exact_input_and_the_feedback(mine):
    app, key = mine
    store = app.store_for(key)
    rows = by_stage(store)
    assert {stage: (ex["schema"], ex["adapter"]) for stage, ex in rows.items()} == {
        "route": ("AnalyticsRoute", "planner"), "plan": ("AnalyticsPlanNormalized", "planner"),
        "answer": ("AnalyticsAnswer", "analyst")}
    assert {ex["group"] for ex in rows.values()} == {"t1"}
    assert rows["plan"]["output"] == {**PLAN, "plan": to_workflow_plan(PLAN["plan"], {})} and rows["plan"]["prompts"][0]["value"] == "Who is in the core?"
    assert store.context(rows["plan"]["id"])["system"] == "SYSTEM plan"
    capture = rows["answer"]["capture"]
    assert capture["feedback"][0]["expected_behavior"] == "The 3-core."
    assert capture["answer"]["lead"] == ANSWER["lead"] and capture["dataset"]["name"] == "team.json"
    assert capture["reasoning"] == "answer reasoning"
    assert not [i for ex in rows.values() for i in ex["issues"] if i["level"] == "error"]
    for folder in (app.workspace / key, app.workspace / "graphmine-captures" / key):
        assert folder.stat().st_mode & 0o077 == 0
    # Ben's question never reaches ana's dataset.
    assert "Ben's private question" not in json.dumps(store.all_effective())


def test_edits_are_checked_as_graphmine_checks_the_model_and_later_steps_are_held_back(mine, tmp_path):
    app, key = mine
    store = app.store_for(key)
    rows = by_stage(store)
    invented = json.loads(json.dumps(rows["plan"]["output"]))
    invented["plan"]["steps"][0]["problem"] = "made-up-operation"
    result = store.update(rows["plan"]["id"], {"output": invented}, rows["plan"]["revision"])
    rejected = [i["message"] for i in result["example"]["issues"] if "GraphMine would reject" in i["message"]]
    # The reason names the wrong field, not the whole plan.
    assert rejected and "'k-core' was expected (at plan/steps/0/problem)" in rejected[0]
    corrected = json.loads(json.dumps(rows["plan"]["output"]))
    corrected["plan"]["steps"][0]["parameters"]["requested_k"] = 3
    plan = store.update(rows["plan"]["id"], {"output": corrected}, store.effective(rows["plan"]["id"])["revision"])
    assert not [i for i in plan["example"]["issues"] if i["level"] == "error"]
    rows = by_stage(store)
    # The answer was written from facts of the original plan's result.
    assert any(i["level"] == "warning" and i["message"] == "Stale: the answer was produced from the uncorrected plan" for i in rows["answer"]["issues"])
    assert not [i for i in rows["route"]["issues"] if i["level"] == "error"]
    for stage in ("route", "plan"):
        ex = store.effective(rows[stage]["id"])
        store.update(ex["id"], {"review": "approved"}, ex["revision"])
    with pytest.raises(ValueError, match="Stale"):
        store.update(rows["answer"]["id"], {"review": "approved"}, rows["answer"]["revision"])
    exported = store.export("reviewed", expected_revisions=revisions(store))
    assert exported["counts"]["skipped_not_approved"] == 1
    planner = [json.loads(line) for line in (Path(exported["path"]) / "sft/planner/train.jsonl").read_text().splitlines()]
    trained = next(row for row in planner if row["messages"][0]["content"] == "SYSTEM plan")["messages"]
    assert json.loads(trained[1]["content"]) == {"stage": "plan", "question": "Who is in the core?"}
    assert json.loads(trained[2]["content"]) == corrected


def test_new_questions_and_late_feedback_arrive_without_losing_edits(mine, graphmine):
    app, key = mine
    _, capture = graphmine
    store = app.store_for(key)
    route = by_stage(store)["route"]
    store.update(route["id"], {"notes": "checked"}, route["revision"])
    feedback(capture, "s_ana", "t1", category="rating", rating=2, what_went_wrong="Slow.")
    ask(capture, "s_ana", "t2", "And the second core?")
    call(capture, "s_ana", "t2", "route", ROUTE, route_schema(CARDS), question="And the second core?")
    app.sync_captures({"id": "acct_ana", "username": "ana"})
    fresh = app.store_for(key)
    assert fresh is not store and len(fresh.order) == 4
    assert fresh.effective(route["id"])["notes"] == "checked"
    assert len(fresh.effective(route["id"])["capture"]["feedback"]) == 2
    # Rows indexed before the sync still read their own messages.
    assert fresh.context(route["id"])["system"] == "SYSTEM route"
    assert store.context(route["id"])["system"] == "SYSTEM route"


def test_structured_feedback_priorities_tags_and_selection_follow_the_route(mine, graphmine):
    from studio_captures import feedback_priority, skipped_top_card
    app, key = mine
    _, capture = graphmine
    ask(capture, "s_ana", "offer", "Which calculation?")
    call(capture, "s_ana", "offer", "route", ROUTE, route_schema(CARDS))
    shown = [{"card_id": "option_1", "problem": "triangle-counting", "rank": 1, "score_if_available": 0.9},
             {"card_id": "option_2", "problem": "k-core", "rank": 2, "score_if_available": 0.7}]
    capture.event("s_ana", "calculation_choice", {"turn_id": "offer", "shown": shown, "chosen": None})
    capture.event("s_ana", "calculation_choice", {"turn_id": "pick", "option_turn_id": "offer", "shown": shown,
        "chosen": {"card_id": "option_2", "problem": "k-core", "rank": 2}, "chose_top_ranked": False,
        "mode": "normal", "edited_parameters": True})
    capture.event("s_ana", "plan_approved", {"turn_id": "pick", "proposed_plan_hash": "proposed", "approved_plan_hash": "edited"})
    feedback(capture, "s_ana", "pick", right_analysis=False)
    feedback(capture, "s_ana", "pick", failure_tags=["misunderstood_question"])
    app.sync_captures({"id": "acct_ana", "username": "ana"})
    row = next(ex for ex in app.store_for(key).all_effective() if ex["group"] == "offer")
    assert row["capture"]["feedback"][0]["right_analysis"] is False
    assert row["capture"]["feedback_priority"] == 1
    assert row["capture"]["calculation_choices"][0]["shown"] == shown
    assert row["capture"]["plan_approvals"][0]["approved_plan_hash"] == "edited"
    assert len(row["capture"]["calculation_choices"]) == 1 and skipped_top_card(row["capture"])
    assert app.dataset(key)["failure_tag_counts"]["misunderstood_question"] == 1
    groups = [[{"category": "correction"}], [{"right_analysis": False}], [{"rating": 2}],
              [{"answer_quality": 2}], [{"failure_tags": ["too_slow"]}], [{"right_analysis": True}],
              [{"category": "note"}], []]
    assert [feedback_priority(group) for group in groups] == [0, 1, 2, 2, 3, 4, 5, 6]
    feedback(capture, "s_ana", "offer", category="rating", rating=2)
    app.sync_captures({"id": "acct_ana", "username": "ana"})
    row = next(ex for ex in app.store_for(key).all_effective() if ex["group"] == "offer")
    old = next(f for f in row["capture"]["feedback"] if f["rating"] == 2)
    assert old["answer_quality"] == 2 and old["right_analysis"] is None


def test_review_ui_sort_filter_and_wrong_problem_suggestion(tmp_path):
    import subprocess
    source = (REPO / "dataset-studio/static/review.js").read_text() + "\n" + (REPO / "dataset-studio/static/app.js").read_text().removesuffix("init();\n")
    # Exercise the actual no-build renderer/facets with only browser boot disabled.
    script = 'global.window = {}; global.document = {querySelector: () => null};\n' + source + '''
const assert = require("node:assert/strict");
const rows = [[], [{category: "note"}], [{right_analysis: true}], [{failure_tags: ["too_slow"]}],
  [{rating: 2}], [{right_analysis: false}], [{category: "correction"}]].map((feedback, id) => ({id, capture: {feedback}}));
S.examples = rows.slice(); S.sort = "feedback"; sortExamples(rows);
assert.deepEqual(rows.map(r => r.id), [6, 5, 4, 3, 2, 1, 0]);
assert.deepEqual(feedbackEntries([{right_analysis: false}]).map(e => [e.label, e.value]), [["Right analysis", false]]);
assert.match(feedbackHtml([{right_analysis: false}]), /feedback-negative">No/);
assert.ok(feedbackHtml([{rating: 2}]).includes('Rating:</b> <span>2/5'));
assert.deepEqual(FACET_BY_KEY.right_analysis.get(rows[1]), ["no"]);
assert.deepEqual(FACET_BY_KEY.failure_tag.get(rows[3]), ["too_slow"]);
const skipped = {capture: {calculation_choices: [{shown: [], chosen: {rank: 2}, chose_top_ranked: false}]}};
assert.deepEqual(FACET_BY_KEY.calculation_choice.get(skipped), ["Chose non-top option"]);
assert.deepEqual(FACET_BY_KEY.calculation_choice.get({capture: {calculation_choices: [{chosen: null, chose_top_ranked: false}]}}), []);
'''
    path = tmp_path / "review.cjs"
    path.write_text(script)
    subprocess.run(["node", str(path)], check=True, capture_output=True, text=True)


def test_legacy_permissions_and_capture_dedup_over_http(mine, graphmine, tmp_path, bundle):
    import threading
    from http.server import ThreadingHTTPServer
    import httpx
    from graphmine_agent.analytics_examples import digest

    app, key = mine
    accounts, capture = graphmine
    auth = Auth(tmp_path / "auth", graphmine=accounts)
    auth.login("ana", PASSWORD)
    auth.create_user("root", PASSWORD, role="admin")
    legacy = app.create_dataset("Old contracts", created_by="root")
    mixed = app.create_dataset("Mixed contracts", created_by="root")
    for info in (legacy, mixed):
        app.store_for(info["key"]).create_conversation({"steps": [{"schema": "RouteDecision", "output": {}, "question": "Old"}]})
        auth.grant("ana", info["key"])
    app.store_for(mixed["key"]).create_conversation({"steps": [{"schema": "AnalyticsRoute", "output": {}, "question": "Current"}]})
    old = app.store_for(mixed["key"]).all_effective()[0]
    handler = type("ReviewHandler", (studio.Handler,), {"studio": app, "auth": auth})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", cookies={studio.COOKIE: auth.login("ana", PASSWORD)}) as client:
            visible = client.get("/api/datasets").json()["datasets"]
            assert legacy["key"] not in {d["key"] for d in visible}
            assert mixed["key"] in {d["key"] for d in visible}
            assert "RouteDecision" not in client.get("/api/meta?show_legacy=1").json()["schemas"]
            assert client.post("/api/open", json={"key": mixed["key"]}).status_code == 200
            assert {ex["schema"] for ex in client.get("/api/examples?show_legacy=1").json()["examples"]} == {"AnalyticsRoute"}
            assert {ex["schema"] for ex in client.get("/api/changes?show_legacy=1").json()["changes"]} == {"AnalyticsRoute"}
            assert client.get("/api/context", params={"id": old["id"]}).status_code == 403
            assert client.post("/api/create-conversation", json={"steps": [{"schema": "PlanDraft", "output": {}}]}).status_code == 403
            assert client.post("/api/import-analytics", json={"content": "{}"}).status_code == 403
            # An explicit admin grant is separate from ordinary dataset access.
            auth.update_user("ana", legacy_datasets=[legacy["key"]])
            assert legacy["key"] in {d["key"] for d in client.get("/api/datasets").json()["datasets"]}
            assert client.post("/api/open", json={"key": legacy["key"]}).status_code == 200
            assert client.get("/api/examples").json()["examples"][0]["schema"] == "RouteDecision"
            # Promote the owner for an admin-only outside-file import; ownership remains fixed.
            auth.update_user("ana", role="admin")
            assert client.get("/api/examples").json()["examples"] == []
            assert client.get("/api/examples?show_legacy=1").json()["examples"][0]["schema"] == "RouteDecision"
            assert client.get("/api/changes").json()["changes"] == []
            assert client.get("/api/changes?show_legacy=1").json()["changes"][0]["schema"] == "RouteDecision"
            capture.workflow({"id": "w1", "session_id": "s_ana", "planning_turn_id": "t1", "status": "completed"})
            capture.result("s_ana", "w1", 3, bundle["example"]["evidence"]["result"])
            before = len(app.store_for(legacy["key"]).ids())
            response = client.post("/api/import-analytics", json={"content": json.dumps(bundle)})
            assert response.status_code == 200, response.text
            assert response.json()["already_captured"] and response.json()["dataset_key"] == key
            assert response.json()["message"] == "already in your captures dataset"
            assert response.json()["example"]["schema"] == "AnalyticsPlanNormalized"
            assert len(app.store_for(legacy["key"]).ids()) == before
            # A different workflow ID still matches an identical result.
            bundle["example"]["evidence"]["workflow_id"] = "outside-id"
            bundle["sha256"] = digest({k: v for k, v in bundle.items() if k != "sha256"})
            assert client.post("/api/import-analytics", json={"content": json.dumps(bundle)}).json()["already_captured"]
        with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", cookies={studio.COOKIE: auth.login("root", PASSWORD)}) as client:
            assert key in {d["key"] for d in client.get("/api/datasets").json()["datasets"]}
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


def test_every_materialized_analytics_plan_roundtrips_and_exports_unchanged(mine):
    from graphmine_agent.workflow_plan import to_model_plan, to_workflow_plan
    app, key = mine
    store = app.store_for(key)
    plans = [ex for ex in store.all_effective() if ex['schema'] == 'AnalyticsPlanNormalized']
    assert plans
    for ex in plans:
        context = store.plan_context(ex)
        model, plan = ex['output']['plan'], ex['workflow_plan']
        assert model == plan
        validate_workflow_plan(plan, ["main"])
        assert store.raw_row(ex["id"])["messages"][-1]["content"] == json.dumps(PLAN)
        editor = store.editor_contract(ex["id"])
        parameter = editor["plan_schema"]["properties"]["steps"]["items"]["oneOf"][0]["properties"]["parameters"]["properties"]["requested_k"]
        assert parameter["default"] == 1 and parameter["minimum"] == 1
        assert '"default"' not in json.dumps(context["target_schema"])
    before = {ex['id']: [*store.raw_row(ex['id'])['messages'][:-1], {'role': 'assistant', 'content': json.dumps(ex['output'], ensure_ascii=False)}] for ex in store.all_effective()}
    for ex in store.all_effective():
        store.update(ex['id'], {'review': 'approved'}, ex['revision'])
    result = store.export('unchanged', expected_revisions=revisions(store))
    for item in [json.loads(line) for line in (Path(result['path']) / 'sft-index.jsonl').read_text().splitlines()]:
        rows = (Path(result['path']) / item['file']).read_text().splitlines()
        actual, expected = json.loads(rows[item['row']])['messages'], before[item['id']]
        assert actual[:-1] == expected[:-1]
        assert json.loads(actual[-1]['content']) == json.loads(expected[-1]['content'])


def test_workflow_corrections_store_model_targets_and_block_unrepresentable_edits(mine):
    from copy import deepcopy
    app, key = mine
    store = app.store_for(key)
    row = by_stage(store)['plan']
    plan = deepcopy(row['workflow_plan'])
    plan['steps'][0]['parameters']['requested_k'] = 3
    saved = store.update(row['id'], {'workflow_plan': plan, 'message': 'Find the corrected core.'}, row['revision'])['example']
    assert saved['workflow_plan'] == plan
    assert saved['output']['plan']['steps'][0]['parameters'] == {'requested_k': 3}
    assert saved['output']['message'] == 'Find the corrected core.'
    answer = by_stage(store)['answer']
    assert answer['review'] == 'needs_fix' and answer['stale']
    with pytest.raises(ValueError, match='Stale'):
        store.update(answer['id'], {'review': 'approved'}, answer['revision'])
    plan['steps'][0]['problem'] = 'unknown'
    with pytest.raises(ValueError, match='expected'):
        store.update(row['id'], {'workflow_plan': plan}, saved['revision'])
    assert store.effective(row['id'])['revision'] == saved['revision']


def test_legacy_operation_capture_uses_workflow_views_and_retains_its_target(mine, graphmine):
    from graphmine_agent.workflow_plan import to_model_plan, to_workflow_plan
    app, key = mine
    _, capture = graphmine
    legacy = lambda value: json.loads(json.dumps(value).replace('"problem"', '"operation"'))
    decoded = legacy(plan_schema(CARDS, ["main"], "cpu"))
    target = legacy(generation_plan_schema(plan_schema(CARDS, ["main"], "cpu")))
    ask(capture, "s_ana", "legacy", "A historical captured plan")
    call(capture, "s_ana", "legacy", "plan", legacy(PLAN), target, decoded)
    app.sync_captures({"id": "acct_ana", "username": "ana"})
    store = app.store_for(key)
    row = next(row for row in store.all_effective() if row["capture"]["turn_id"] == "legacy" and row["capture"]["stage"] == "plan")
    assert row["workflow_plan"]["steps"][0]["problem"] == "k-core"
    assert not store._capture_error(row)
    context = store.plan_context(row)
    validate_workflow_plan(row["output"]["plan"], ["main"])
    assert "operation" in row["capture"]["model_output"]["plan"]["steps"][0]


def test_explicit_capture_sharing_persists_limits_and_revokes(tmp_path, graphmine):
    from studio_auth import Forbidden
    accounts, _ = graphmine
    auth = Auth(tmp_path / 'auth', graphmine=accounts)
    auth.login('ana', PASSWORD)
    auth.login('ben', PASSWORD)
    auth.create_user('root', PASSWORD, role='admin')
    key = dataset_key('acct_ana')
    with pytest.raises(Forbidden):
        auth.share_capture('ben', key, 'ben', 'editor')
    auth.share_capture('ana', key, 'ben', 'reviewer')
    assert auth.can_access('ben', key) and auth.capture_role('ben', key) == 'reviewer'
    assert auth.can_access('root', key)
    auth = Auth(tmp_path / 'auth', graphmine=accounts)
    assert auth.capture_access('ana', key)['grants']['ben']['by'] == 'ana'
    auth.share_capture('root', key, 'ben', 'editor')
    assert auth.capture_role('ben', key) == 'editor'
    auth.share_capture('ana', key, 'ben', None)
    assert not auth.can_access('ben', key)
