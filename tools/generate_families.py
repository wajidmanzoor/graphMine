#!/usr/bin/env python3
"""Generate runnable-problem membership and non-executable topic hints."""
import argparse
import hashlib
import json
from pathlib import Path
import pprint
import subprocess
from copy import deepcopy
from family_catalog import problem_metadata, read_catalog, read_topics, taxonomy
from validate_families import registry_cards, registry_problems, validate_taxonomy
ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = (ROOT / "python/graphmine/graphmine/_families.py", ROOT / "agent/graphmine_agent/_families.py")


def read_taxonomy():
    raw = b"\n".join((ROOT / "catalog" / name).read_bytes() for name in ("family.json", "problems.json", "topics.json"))
    document = taxonomy(ROOT)
    failures = validate_taxonomy(document, [p for f in document["families"] for p in f["problems"]])
    _, problems = read_catalog(ROOT)
    declared = {(identifier, metadata["topic"]) for group in problems.values() for identifier, metadata in group.items()}
    if not set(registry_cards(ROOT)) <= declared:
        failures.append("Runnable problem and topic identities must include the native registry")
    if failures:
        raise ValueError("\n".join(failures))
    return raw, document


def problem_family_ids(document=None):
    return {p: f["id"] for f in (document or taxonomy(ROOT))["families"] for p in f["problems"]}


def generated_source():
    raw, document = read_taxonomy()
    _, problems = read_catalog(ROOT)
    return ('"""Generated runnable problems and documentation topics; do not edit."""\n\n'
            + f'SOURCE_SHA256 = "{hashlib.sha256(raw).hexdigest()}"\n'
            + "FAMILIES = " + pprint.pformat(document["families"], sort_dicts=False, width=110)
            + '\n\nPROBLEM_FAMILY = {p: f["id"] for f in FAMILIES for p in f["problems"]}\n'
            + "\nPROBLEMS = " + pprint.pformat(problems, sort_dicts=False, width=110)
            + "\n\nTOPICS = " + pprint.pformat(read_topics(ROOT), sort_dicts=False, width=110) + "\n")


def merged_catalog(binary=None):
    from unified_catalog import build, native_sources
    from graphmine.catalog import packaged_catalog
    if binary:
        native = json.loads(subprocess.check_output([str(binary.resolve()), "catalog"], text=True))
    else:
        previous = packaged_catalog()
        if previous["native_source_sha256"] != native_sources():
            raise ValueError("Native sources changed; rebuild and regenerate with --binary PATH")
        native = deepcopy(previous)
        native["implementation_sha256"] = previous["native_implementation_sha256"]
        for card in native["problems"]:
            card["backends"] = [b for b in card["backends"] if b["runtime"] == "native"]
        native["problems"] = [c for c in native["problems"] if c["backends"]]
    return build(native, taxonomy(ROOT), problem_metadata(ROOT)["topics"])


def algorithm_catalog(binary):
    from unified_catalog import build  # also imports the local package
    from graphmine.catalog import flattened
    return json.dumps(flattened(merged_catalog(binary)), ensure_ascii=False, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--native-json", type=Path)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    _, document = read_taxonomy()
    if args.native_json:
        # A native build embeds only native runnable membership. Python-only
        # problems remain in the unified catalog and its generated modules.
        native = set(registry_problems(ROOT))
        document = deepcopy(document)
        for family in document["families"]:
            family["problems"] = [p for p in family["problems"] if p in native]
        args.native_json.write_text(json.dumps({**problem_metadata(ROOT), **document}, ensure_ascii=False))
        return
    content = generated_source()
    outputs = {path: content for path in OUTPUTS}
    outputs[ROOT / "library/manifests/problems.json"] = json.dumps(problem_metadata(ROOT), indent=2) + "\n"
    from unified_catalog import build
    from graphmine.catalog import flattened, parameter_schemas, SNAPSHOT
    if args.binary or SNAPSHOT.is_file() or args.check:
        merged = merged_catalog(args.binary)
        # Compiled availability belongs to a live build, not the installed index.
        for card in merged["problems"]:
            for backend in card["backends"]:
                backend.pop("compiled", None)
        outputs[ROOT / "catalog/algo.json"] = json.dumps(flattened(merged), ensure_ascii=False, indent=2) + "\n"
        outputs[SNAPSHOT] = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
        outputs[ROOT / "catalog/parameter_schemas.json"] = json.dumps(parameter_schemas(merged), ensure_ascii=False, indent=2) + "\n"
    stale = []
    for path, content in outputs.items():
        if args.check:
            if not path.is_file() or path.read_text() != content:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.write_text(content)
    if stale:
        raise SystemExit("Regenerate family metadata: " + ", ".join(stale))
    print("Unified catalog is current" if args.check else "Generated unified catalog, families and topics")


if __name__ == "__main__":
    main()
