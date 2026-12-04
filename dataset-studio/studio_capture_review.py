"""Readable, offline views of recorded choices, feedback and answer evidence."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
import re

ELEMENT_ID = re.compile(r"neo4j:[A-Za-z0-9_:.\-]+")


def display_names(evidence):
    """Use explicit ID/name pairs anywhere in this conversation's captured data."""
    names = {}

    def remember(key, value):
        if isinstance(key, str) and ELEMENT_ID.fullmatch(key) and isinstance(value, str) and value.strip() and not ELEMENT_ID.search(value):
            names.setdefault(key, value.strip())

    def walk(value):
        if isinstance(value, dict):
            attributes = {**(value.get('attributes') or {}), **(value.get('properties') or {}), **value} if all(
                isinstance(value.get(k, {}), dict) for k in ('attributes', 'properties')) else value
            name = next((attributes[k] for k in ('display_name', 'label', 'name', 'title') if isinstance(attributes.get(k), str) and not ELEMENT_ID.search(attributes[k])), None)
            for key in ('id', 'element_id', 'elementId', 'vertex_id', 'member_id', 'vertex', 'member', 'node'):
                remember(value.get(key), name)
            for key, item in value.items():
                remember(key, item)
                if isinstance(item, dict):
                    remember(key, next((item[k] for k in ('display_name', 'label', 'name', 'title') if isinstance(item.get(k), str)), None))
                walk(item)
            ids, labels = value.get('members'), value.get('member_names')
            if isinstance(ids, list) and isinstance(labels, list) and len(ids) == len(labels):
                for key, name in zip(ids, labels):
                    remember(key, name)
            # A fact's own rendered member list can preserve the same ordered
            # values with names, even when no ID/name table was captured.
            ids = value.get('value')
            text = value.get('text') or value.get('statement') or ''
            if isinstance(ids, list) and ids and all(isinstance(key, str) and ELEMENT_ID.fullmatch(key) for key in ids):
                match = re.search(r'(?:members|vertices|people)\s*:\s*([^\n.]+)', text, re.I)
                if match and not re.search(r'\bmore\b|…|neo4j:', match[1]):
                    labels = [label.strip() for label in re.split(r',\s*|;\s*|\s+and\s+', match[1]) if label.strip()]
                    if len(labels) == len(ids):
                        for key, name in zip(ids, labels):
                            remember(key, name)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and 'neo4j:' in value:
            if value.startswith(('{', '[')):
                try:
                    walk(json.loads(value))
                except (ValueError, RecursionError):
                    pass
            # Names explicitly paired with IDs in prose; proximity alone is not
            # enough evidence to assign a person's name to an element ID.
            for name, key in re.findall(r'([\w][\w .\-]{0,60})\s*[\[(](neo4j:[A-Za-z0-9_:.\-]+)[\])]', value):
                remember(key, name)
            for key, name in re.findall(r'(neo4j:[A-Za-z0-9_:.\-]+)\s*\(([\w][\w .\-]{0,60})\)', value):
                remember(key, name)
    walk(evidence)
    return names


def readable_value(value, names, hidden):
    if isinstance(value, str):
        def replace(match):
            key = match.group().rstrip('.')
            if key in names:
                return names[key]
            hidden.add(key)
            return '[ID hidden]'
        value = ELEMENT_ID.sub(replace, value)
        # Some older captures serialized an exact score into a fact sentence.
        def ratio(match):
            a, b = map(float, match.groups())
            return f'{a / b:.8g}' if b else 'undefined'
        return re.sub(r'numerator\s*[:=]\s*(-?[\d.]+)\s*[;,]\s*denominator\s*[:=]\s*(-?[\d.]+)', ratio, value, flags=re.I)
    if isinstance(value, list):
        if value and all(isinstance(item, str) and ELEMENT_ID.fullmatch(item) for item in value):
            unknown = [item for item in value if item not in names]
            hidden.update(unknown)
            labels = [names[item] for item in value if item in names]
            if unknown:
                labels.append(f'{len(unknown)} members (IDs hidden)')
            return ', '.join(labels)
        return [readable_value(item, names, hidden) for item in value]
    if isinstance(value, dict):
        if 'numerator' in value and 'denominator' in value:
            try:
                numerator, denominator = Decimal(str(value['numerator'])), Decimal(str(value['denominator']))
                return float(numerator / denominator) if denominator else 'undefined'
            except (InvalidOperation, ValueError, OverflowError):
                pass
        return {readable_value(key, names, hidden): readable_value(item, names, hidden) for key, item in value.items()
                if not (key.endswith('_exact') and key[:-6] in value)}
    return value


def fact_values(fact):
    """Turn known recorded aggregates into chips without interpreting arbitrary IDs."""
    statement = fact.get('text') or fact.get('statement') or ''
    label = fact.get('label') or fact.get('title') or fact.get('name')
    value = fact.get('value')
    pieces = []
    def counts(raw, name=None):
        if not isinstance(raw, dict):
            return
        for key, item in raw.items():
            normalized = key.replace('_', ' ').lower()
            if normalized in {'partition', 'groups', 'communities', 'vertices'} and isinstance(item, dict):
                counts(item, normalized)
            elif normalized in {'returned count', 'count'} and isinstance(item, (int, float)) and not isinstance(item, bool):
                if name in {'partition', 'vertices'}:
                    pieces.append(('Vertices', item))
                elif name in {'groups', 'communities'}:
                    pieces.append(('Groups', item))
            elif normalized == 'largest sizes' and isinstance(item, list):
                pieces.append(('Largest sizes', item))
    counts(value, (label or fact.get('id') or '').lower())
    raw = statement or (value if isinstance(value, str) else '')
    for name, number in re.findall(r'\b(partition|groups|communities|vertices)\s*:\s*returned[ _]count\s*[:=]?\s*([\d,]+)', raw, re.I):
        pieces.append(('Vertices' if name.lower() in {'partition', 'vertices'} else 'Groups', int(number.replace(',', ''))))
    sizes = re.search(r'largest[ _]sizes\s*[:=]\s*\[?([\d, ]+)', raw, re.I)
    if sizes:
        pieces.append(('Largest sizes', [int(part.strip()) for part in sizes[1].strip().rstrip(',').split(',') if part.strip()]))
    if pieces:
        return pieces
    label = label or (statement.split(':', 1)[0] if ':' in statement else fact.get('id')) or 'Fact'
    if value is None:
        value = statement.split(':', 1)[-1].strip() if ':' in statement else statement or 'not recorded'
    return [(str(label).replace('_', ' '), value)]


def answer_view(answer, names=None):
    if not answer:
        return None
    names, hidden = names or {}, set()
    facts = answer.get('facts') or answer.get('sources') or []
    selected = set(answer.get('fact_ids') or [f.get('id') for f in answer.get('citations') or []])
    selected_facts = [f for f in facts if not selected or f.get('id') in selected]
    snapshot = answer.get('display_snapshot') or {}
    raw_fact = re.compile(r'^(?:(?:partition|groups|communities|vertices)\s*:\s*returned[ _]count\b|(?:score[ _]exact|numerator|denominator|returned[ _]count|saved calculation settings)\s*:)', re.I)
    def readable_text(raw):
        lines, seen = [], set()
        for line in str(raw or '').splitlines():
            clean = line.strip().lstrip('-* ').strip()
            if not clean or clean in seen or raw_fact.match(clean) or clean == 'Calculation completed. See Facts used for details.':
                continue
            seen.add(clean); lines.append(line)
        return '\n'.join(lines)
    # display_snapshot is the exact text shown for this execution revision.
    text = next((clean for raw in (snapshot.get('text'), answer.get('text'), answer.get('lead')) if (clean := readable_text(raw))), '')
    chips, seen_facts, seen_chips = [], set(), set()
    for fact in selected_facts:
        content = {key: fact[key] for key in ('text', 'statement', 'value', 'label', 'title', 'name') if key in fact}
        signature = json.dumps(content, sort_keys=True, ensure_ascii=False)
        if signature in seen_facts:
            continue
        seen_facts.add(signature)
        for label, value in fact_values(fact):
            fact_hidden = set()
            label = readable_value(label, names, fact_hidden)
            value = readable_value(value, names, fact_hidden)
            hidden.update(fact_hidden)
            signature = json.dumps([label, value], sort_keys=True, ensure_ascii=False)
            if signature in seen_chips:
                continue
            seen_chips.add(signature)
            chips.append({'label': label, 'value': value, 'hidden_ids': sorted(fact_hidden)})
    if not text:
        statements = list(dict.fromkeys(clean for fact in selected_facts if (clean := readable_text(fact.get('text') or fact.get('statement')))))
        if statements:
            text = ' '.join(statements)
        else:
            metrics = {chip['label']: chip['value'] for chip in chips}
            parts = []
            if 'Groups' in metrics:
                parts.append(f"Found {metrics['Groups']} groups.")
            if isinstance(metrics.get('Largest sizes'), list) and metrics['Largest sizes']:
                parts.append(f"The largest has {metrics['Largest sizes'][0]} members.")
                parts.append('Largest sizes: ' + ', '.join(map(str, metrics['Largest sizes'])) + '.')
            if 'Vertices' in metrics:
                parts.append(f"Vertices: {metrics['Vertices']}.")
            text = ' '.join(parts) or ' '.join(f"{chip['label']}: {chip['value']}." for chip in chips) or 'Answer text not recorded.'
    text = readable_value(text, names, hidden)
    displays = [snapshot.get('table'), snapshot.get('chart'), *snapshot.get('tables', []), *snapshot.get('charts', [])]
    displays = [readable_value(spec, names, hidden) for spec in displays if spec]
    return {'text': text, 'facts': chips, 'displays': displays, 'hidden_ids': sorted(hidden)}


def expected_feedback(feedback, catalog):
    result, seen = [], set()
    for item in feedback or []:
        raw = item.get('expected_behavior') or item.get('expected')
        if not raw:
            text = item.get('what_went_wrong') or item.get('text') or item.get('message') or ''
            raw = text.split('|', 1)[1].strip() if '|' in text else None
        if not raw or str(raw) in seen:
            continue
        raw = str(raw).strip()
        seen.add(raw)
        resolved = catalog.resolve_problem(raw)
        result.append({'text': raw, 'problem': resolved['id'] if resolved else None,
                       'title': resolved.get('name', resolved['id']) if resolved else None})
    return result


def choice_view(choice, catalog):
    value = deepcopy(choice)
    def option(raw):
        raw = raw if isinstance(raw, dict) else {'problem': str(raw)}
        problems = raw.get('problems') or ([raw['problem']] if raw.get('problem') else [])
        if isinstance(problems, str):
            problems = [problems]
        return {**raw, 'problems': problems, 'title': ' → '.join(catalog.problems.get(p, {}).get('name', p) for p in problems)
                or raw.get('title') or 'Calculation not recorded'}
    shown = [option(item) for item in value.get('shown') or []]
    shown.sort(key=lambda item: (item.get('rank') is None, item.get('rank') if isinstance(item.get('rank'), (int, float)) else 999))
    chosen = option(value['chosen']) if value.get('chosen') else None
    parameters_after = (value.get('chosen') or {}).get('parameters', value.get('edited_parameter_values'))
    if chosen:
        before = next((item for item in shown if (chosen.get('card_id') and item.get('card_id') == chosen['card_id'])
                       or (chosen.get('rank') is not None and chosen.get('rank') == item.get('rank'))), {})
        chosen = {**before, **chosen}
        if not chosen.get('problems'):
            chosen.update(problems=before.get('problems', []), title=before.get('title', chosen['title']))
        top_rank = min((item.get('rank') for item in shown if isinstance(item.get('rank'), (int, float))), default=None)
        non_top = value.get('chose_top_ranked') is False or (value.get('chose_top_ranked') is None and top_rank is not None and chosen.get('rank') is not None and chosen['rank'] != top_rank)
    else:
        before, non_top = {}, False
    considered = value.get('hidden_candidates') or value.get('also_considered') or value.get('candidates') or []
    if not isinstance(considered, list):
        considered = []
    shown_ids = {item.get('card_id') for item in shown if item.get('card_id')}
    considered = [option(item) for item in considered if not isinstance(item, dict) or item.get('card_id') not in shown_ids]
    return {**value, 'shown': shown, 'chosen': chosen, 'non_top': non_top,
            'also_considered': considered, 'parameters_before': before.get('parameters', value.get('original_parameters')),
            'parameters_after': parameters_after}


def capture_view(capture, catalog):
    if not capture:
        return capture
    result = {**capture}
    result['expected_problems'] = expected_feedback(capture.get('feedback'), catalog)
    result['choice_reviews'] = [choice_view(item, catalog) for item in capture.get('calculation_choices') or []]
    result['options_shown'] = sorted({len(item['shown']) for item in result['choice_reviews'] if item['shown']})
    result['chose_non_top'] = any(item['non_top'] for item in result['choice_reviews'])
    saved_problems = (capture.get('workflow') or {}).get('problems') or [s.get('problem') for s in (capture.get('plan') or {}).get('steps', [])]
    wrong = any('wrong_problem' in (f.get('failure_tags') or []) for f in capture.get('feedback') or [])
    different = any(e['problem'] and saved_problems and e['problem'] not in saved_problems for e in result['expected_problems'])
    result['answered_from_old_result'] = capture.get('answer_source') == 'saved_facts' and bool(wrong or different)
    result['approved_route'] = next(([step['problem'] for step in run['approved_plan'].get('steps', [])]
        for run in reversed(capture.get('runs') or []) if run.get('mode') == 'expert' and run.get('approved_plan') and run.get('revision', 1) > 1), [])
    names = capture.get('display_names') or display_names(capture)
    result['answer_views'] = [{**answer, 'review_view': answer_view(answer, names)} for answer in capture.get('answers') or []]
    result['answer_view'] = answer_view(capture.get('answer'), names)
    return result
