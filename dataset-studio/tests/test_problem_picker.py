"""Catalog-backed correction choices, confidence and contract-aware resets."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess

import jsonschema
import studio
from graphmine_agent.analytics_plan_schema import plan_schema, validate_workflow_plan

REPO = Path(__file__).resolve().parents[2]


def test_picker_metadata_comes_from_the_local_catalog():
    catalog = studio.Catalog(REPO)
    maximum = catalog.problems['maximum-clique']
    assert maximum['family'] == 'dense' and 'Exact maximum clique' in maximum['description']
    assert maximum['quality'] == 'exact' and maximum['parameters']['return_all_ties']['default'] is False
    assert catalog.problems['community-detection']['quality'] == 'parameter_dependent'
    assert catalog.resolve_problem('LEIDEN')['id'] == 'community-detection'
    assert catalog.resolve_problem('maximal clique')['id'] == 'maximal-cliques'


def test_picker_resolution_suggestions_and_parameter_resets_use_real_frontend(tmp_path):
    catalog = studio.Catalog(REPO).public()
    cards = [deepcopy(row) for row in json.loads((REPO / 'catalog/site_runtime_snapshot.json').read_text())['catalog']['problems']
             if row['id'] in {'maximum-clique', 'maximal-cliques'}]
    maximal = next(card for card in cards if card['id'] == 'maximal-cliques')
    maximal['parameters']['minimum_clique_size'].update(required=True, default=3)
    schema = plan_schema(cards, ['main'], 'cpu')['properties']['plan']['anyOf'][0]
    variant = next(row for row in schema['properties']['steps']['items']['oneOf'] if row['properties']['problem']['const'] == 'maximal-cliques')
    variant['properties']['parameters']['required'] = ['minimum_clique_size']
    source = (REPO / 'dataset-studio/static/review.js').read_text() + '\n' + (REPO / 'dataset-studio/static/app.js').read_text().removesuffix('init();\n')
    script = 'global.window = {}; global.document = {querySelector: () => null};\n' + source
    script += '\nconst pickerCatalog = ' + json.dumps(catalog) + ';\n'
    script += 'const pickerContract = ' + json.dumps({'plan_schema': schema, 'cards': cards}) + ';\n'
    script += r'''
const assert = require('node:assert/strict');
pickerCatalog.problems.forEach(problem => S.problems.set(problem.id, problem));
pickerCatalog.families.forEach(family => S.families.set(family.id, family));
assert.equal(resolveProblem('louvain'), 'community-detection');
assert.equal(resolveProblem('LEIDEN'), 'community-detection');
assert.equal(resolveProblem('maximal cliques'), 'maximal-cliques');
assert.equal(resolveProblem('Please use Louvain instead'), 'community-detection');
assert.equal(resolveProblem('page rank'), 'pagerank');
assert.equal(resolveProblem('xqzzblorf'), null);
assert.equal(resolveProblem(''), null);
assert.equal(resolveProblem('louvain', true).confidence, 1);
const ambiguous = resolveProblem('clique', true);
assert.ok(ambiguous.confidence < .85);
assert.equal(ambiguous.candidates.length, 3);
assert.ok(matchesProblemSearch(S.problems.get('community-detection'), 'COMMUNITY'));
assert.ok(matchesProblemSearch(S.problems.get('community-detection'), 'leiden'));
assert.ok(matchesProblemSearch(S.problems.get('pagerank'), 'dangling restart'));
assert.match(highlightProblemMatch('<script>community</script>', 'community'), /&lt;script&gt;<mark>community<\/mark>/);
const cap = {expected_problems: [{text: 'louvain', problem: null}],
  runs: [{mode: 'expert', revision: 2, approved_plan: {steps: [{problem: 'maximal-cliques'}]}}],
  choice_reviews: [{non_top: true, chosen: {problems: ['k-core']}}]};
assert.deepEqual(problemSuggestions({capture: cap}).map(item => item.id), ['community-detection', 'maximal-cliques', 'k-core']);
S.editing = {text: JSON.stringify({steps: [{id: 'answer'}]})};
assert.deepEqual(problemSuggestions({capture: {runs: [{mode: 'expert', approved_plan: {steps: [
  {id: 'prep', problem: 'k-core'}, {id: 'answer', problem: 'maximal-cliques'}]}}]}}, 0).map(item => item.id), ['maximal-cliques']);
assert.equal(problemSuggestions({capture: {expected_problems: [{text: 'clique'}]}}).length, 3);
assert.deepEqual(problemSuggestions({capture: {}}), []);
const step = {id: 's1', problem: 'maximum-clique', input: {input: 'main'}, parameters: {return_all_ties: true}, bindings: {}};
const input = step.input, bindings = step.bindings;
const reset = resetPlanProblem(step, 'maximal-cliques', pickerContract);
assert.deepEqual(step.parameters, {minimum_clique_size: 3});
assert.deepEqual(reset.dropped, ['return_all_ties']);
assert.equal(step.input, input); assert.equal(step.bindings, bindings);
assert.equal(problemParameterFields('maximal-cliques', pickerContract).specs.result_limit.default, null);
assert.equal(resetPlanProblem(step, 'maximal-cliques', pickerContract), null);
const good = JSON.parse(JSON.stringify(step));
step.bindings = {old_parameter: {input: 'main'}};
resetPlanProblem(step, 'maximum-clique', pickerContract);
assert.deepEqual(step.bindings, {old_parameter: {input: 'main'}});
assert.match(planReferencesHtml(step, problemParameterFields(step.problem, pickerContract), 0), /reference-invalid/);
assert.equal(problemParameterFields('pagerank', pickerContract).source, 'catalog');
assert.equal(problemParameterFields('pagerank', pickerContract).specs.alpha.default, .85);
resetPlanProblem(step, 'pagerank', pickerContract);
assert.deepEqual(step.parameters, {});
S.problems.set('without-metadata', {id: 'without-metadata', name: 'No recorded parameters'});
assert.equal(problemParameterFields('without-metadata', pickerContract).source, 'missing');
resetPlanProblem(step, 'without-metadata', pickerContract);
assert.deepEqual(step.parameters, {});
assert.equal(step.input, input);
console.log(JSON.stringify({version: 1, device: 'cpu', steps: [good]}));
'''
    path = tmp_path / 'picker.cjs'
    path.write_text(script)
    result = subprocess.run(['node', str(path)], check=True, capture_output=True, text=True)
    plan = json.loads(result.stdout)
    jsonschema.Draft202012Validator(schema).validate(plan)
    validate_workflow_plan(plan, ['main'])
