"""Explicit, offline recovery of one account's archived Studio capture rows.

The default is a validated preview. --apply merges missing capture IDs only;
it never restores GraphMine sessions or replaces current review journals.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import argparse
import json
from pathlib import Path
import re

from studio_capture_review import display_names
from studio_captures import ADAPTERS, _conversion_context, _digest, capture_lock, dataset_key


def _inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Archive paths must remain inside their dataset")
    return path


def _index(folder):
    path = folder / 'sft-index.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def _load_archive(archive):
    rows, files, schemas, seen = [], {}, {}, set()
    for item in _index(archive):
        if item['id'] in seen:
            raise ValueError(f"Duplicate capture ID in archive: {item['id']}")
        seen.add(item['id'])
        if item['file'] not in files:
            files[item['file']] = _inside(archive, item['file']).read_text().splitlines()
        if not isinstance(item['row'], int) or item['row'] < 0:
            raise ValueError('Invalid archive row offset')
        raw = json.loads(files[item['file']][item['row']])
        if _digest(raw) != item['row_sha256']:
            raise ValueError(f"Archive row hash mismatch: {item['id']}")
        capture = item.get('capture') or {}
        if capture.get('stage') not in ADAPTERS or not capture.get('session_id') or not item.get('group'):
            raise ValueError(f"Missing capture identity: {item['id']}")
        for sha in (capture.get('schemas') or {}).values():
            if not re.fullmatch('[0-9a-f]{64}', sha):
                raise ValueError('Invalid archived schema hash')
            schema = json.loads(_inside(archive, f'schemas/{sha}.json').read_text())
            if _digest(schema) != sha:
                raise ValueError(f"Archive schema hash mismatch: {sha}")
            schemas[sha] = schema
        rows.append((deepcopy(item), raw))
    return rows, schemas


def _prepare(rows, schemas, archive_hash):
    """Project old plans locally; preserve the exact SFT messages and hashes."""
    from graphmine_agent.analytics_planning import plan_schema
    from graphmine_agent.workflow_plan import public_workflow_plan, recorded_context, to_workflow_plan, workflow_output_schema

    evidence, groups = defaultdict(list), defaultdict(list)
    for item, raw in rows:
        cap = item['capture']
        evidence[cap['session_id']].extend([cap, raw])
        if item['group'] not in groups[cap['session_id']]:
            groups[cap['session_id']].append(item['group'])
    names = {key: display_names(value) for key, value in evidence.items()}
    for item, raw in rows:
        cap = item['capture']
        output = json.loads(raw['messages'][-1]['content'])
        cap.update(legacy_capture=True, recovered_from_archive=archive_hash,
                   turn_recovery=['archived_group'], recovered_events=0,
                   turn_index=groups[cap['session_id']].index(item['group']) + 1,
                   display_names=names[cap['session_id']])
        cap.setdefault('model_output', deepcopy(output))
        cap.setdefault('turn_id', item['group'])
        cap.setdefault('feedback', [])
        # The archive has model calls and review metadata, but no event log.
        # Keep its known grouping without inventing runs, revisions or timing.
        if cap['stage'] != 'plan':
            continue
        context = _conversion_context({'request': raw, 'conversion_context': cap.get('conversion_context')})
        context = recorded_context(output.get('plan'), cap.get('decoded_output'), context)
        original = output.get('plan')
        if original:
            original = to_workflow_plan(original, context) if any('arguments' in s for s in original['steps']) else public_workflow_plan(original)
        cap['review_output'] = {**output, 'plan': original}
        cap['plan'] = original
        aliases = context.get('aliases') or list(dict.fromkeys(
            step['input']['input'] for step in (original or {}).get('steps', []) if 'input' in step['input'])) or ['main']
        cards = context.get('cards') or []
        # The recorded decoded contract may include parameter selectors that
        # cannot be rebuilt from the older, abbreviated cards alone.
        contract = workflow_output_schema(schemas.get((cap.get('schemas') or {}).get('output_schema')))
        if not contract and cards:
            contract = plan_schema(cards, aliases, (original or {}).get('device', 'auto'))
        if not contract:
            raise ValueError(f"Plan contract not recorded: {item['id']}")
        sha = _digest(contract)
        schemas[sha] = contract
        cap['schemas'] = {'target_schema': sha, 'output_schema': sha}
        cap['conversion_context'] = {**context, 'aliases': aliases, 'public_plan': True}
        item['schema'] = 'AnalyticsPlanNormalized'


def recover(archive: Path, destination: Path, account_id: str, *, apply=False):
    archive, destination = archive.resolve(), destination.resolve()
    if archive == destination or archive.name != dataset_key(account_id) or destination.name != dataset_key(account_id):
        raise ValueError('Archive and destination must be separate capture datasets for the same account')
    rows, schemas = _load_archive(archive)
    archive_hash = _digest([(item['id'], item['row_sha256']) for item, _ in rows])
    _prepare(rows, schemas, archive_hash)
    # Preview is read-only; apply also coordinates with Studio's importer.
    if apply:
        with capture_lock(destination):
            return _merge(rows, schemas, archive_hash, destination, apply=True)
    return _merge(rows, schemas, archive_hash, destination, apply=False)


def _merge(rows, schemas, archive_hash, destination, *, apply):
    existing = _index(destination)
    known = {item['id']: item for item in existing}
    for item, _ in rows:
        if item['id'] in known and known[item['id']]['row_sha256'] != item['row_sha256']:
            raise ValueError(f"Current capture conflicts with archive: {item['id']}")
    missing = [(item, raw) for item, raw in rows if item['id'] not in known]
    merged = existing + [item for item, _ in missing]
    report = {'archive_sha256': archive_hash, 'applied': apply, 'existing_rows': len(existing),
              'recovered_rows': len(missing), 'already_present': len(rows) - len(missing),
              'rows': len(merged), 'questions': len({item['group'] for item in merged}),
              'conversations': len({item['capture']['session_id'] for item in merged}),
              'recovered_conversations': len({item['capture']['session_id'] for item, _ in missing}),
              'legacy_rows': sum(bool(item['capture'].get('legacy_capture')) for item in merged)}
    if not apply or not missing:
        return report
    # New immutable adapter files make retries safe after an interrupted write.
    # Their paths retain adapter and train split without touching live offsets.
    files = defaultdict(list)
    import_hash = _digest([item['id'] for item, _ in missing])
    for item, raw in missing:
        file = f"sft/{ADAPTERS[item['capture']['stage']]}/recovered-{import_hash}/train.jsonl"
        item.update(file=file, row=len(files[file]))
        files[file].append(raw)
    for sha, schema in schemas.items():
        path = destination / 'schemas' / f'{sha}.json'
        if path.exists() and _digest(json.loads(path.read_text())) != sha:
            raise ValueError(f"Current schema hash mismatch: {sha}")
    for sha, schema in schemas.items():
        path = destination / 'schemas' / f'{sha}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(json.dumps(schema, ensure_ascii=False))
    for file, values in files.items():
        path = destination / file
        path.parent.mkdir(parents=True, exist_ok=True)
        content = ''.join(json.dumps(raw, ensure_ascii=False) + '\n' for raw in values)
        if path.exists() and path.read_text() != content:
            raise ValueError('Conflicting prior recovery artifact')
        path.write_text(content)
    merged.sort(key=lambda item: (item['capture'].get('asked_at') or '', item['group'], item['capture'].get('stage_index', 0), item['row']))
    temporary = destination / 'sft-index.recovery.tmp'
    temporary.write_text(''.join(json.dumps(item, ensure_ascii=False) + '\n' for item in merged))
    temporary.replace(destination / 'sft-index.jsonl')
    with (destination / 'recovery-log.jsonl').open('a') as stream:
        stream.write(json.dumps({**report, 'at': datetime.now(timezone.utc).isoformat()}) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--account-id', required=True)
    parser.add_argument('--apply', action='store_true', help='Merge missing rows after validating the full archive')
    args = parser.parse_args()
    print(json.dumps(recover(args.archive, args.destination, args.account_id, apply=args.apply), indent=2))
