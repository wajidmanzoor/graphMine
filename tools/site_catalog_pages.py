"""Reader-facing pages combining formal references with unified runtime entries."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/wajidmanzoor/graphMine/blob/main/"


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def devices(op, device):
    names = [f"`{b['id']}`" + (f" ({b['runtime']}; optional)" if b.get("runtime", "native") != "native"
             else "" if b.get("compiled", False) else " (optional build)")
             for b in op["backends"] if b["device"] == device]
    return ", ".join(names) or "—"


def quality(op):
    return op["quality"].replace("_", " ").capitalize()


def generated_pages(document):
    reading = json.loads((ROOT / "catalog/problem_reading_guide.json").read_text())
    assert set(reading) == {p["id"] for p in document["topics"]}, "Reading guide must cover every topic"
    problems = {op["id"]: op for op in document["problems"]}
    pages = {}
    for family in document["families"]:
        members = [p for p in document["topics"] if p["family"] == family["id"]]
        lines = [f"# {family['title']}", "", "Find the right topic in this family, understand its contract, and choose a registered backend to run.", "",
                 family["description"], "", f"**Start with this question:** {family['deciding_question']}", "",
                 "[Explore these problems](../explorer.md#family/" + family["id"] + ") · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)", "",
                 "The definitions below describe the formal topics. Each problem implements a particular parameter profile; check its inputs before running it. Research references are reading material, not a list of installed implementations.", "",
                 "Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.", "",
                 "## Topics in this family", ""]
        if not members:
            lines += ["This family is reserved for the extension. No runnable problems are registered in it yet.", ""]
        for p in members:
            lines.append(f"- [{p['name']}](#{p['id']})")
        for p in members:
            spec = p["spec"]
            guide = reading[p["id"]]
            lines += ["", f"## {p['name']} {{#{p['id']}}}", "", spec["problem_statement"], "",
                      "$$", guide["formula"], "$$", "", guide["notation"], "",
                      f"**Example question:** “{guide['question']}”", ""]
            req = spec.get("graph_input", {}).get("requirements", {})
            if req:
                lines += ["**Input assumptions.** " + "; ".join(f"{k.replace('_', ' ')}: {str(v).replace('_', ' ')}" for k,v in req.items()) + ".", ""]
            semantics = spec.get("solution_semantics", {})
            if semantics.get("exactness"):
                lines += ["**Guarantee.** " + semantics["exactness"], ""]
            if spec.get("required_outputs"):
                lines += ["**Required outputs:** " + ", ".join(f"`{x['name']}`" for x in spec["required_outputs"]) + ".", ""]
            lines += ["### Available problems", "", "| Problem | CPU | GPU | Quality |", "| --- | --- | --- | --- |"]
            for oid in p["problem_ids"]:
                op=problems[oid]
                lines.append(f"| [`{oid}`](../explorer.md#problem/{p['id']}) | {devices(op, 'cpu')} | {devices(op, 'gpu')} | {quality(op)} |")
            for oid in p["problem_ids"]:
                op=problems[oid]
                lines += ["", f"**`{oid}`** — {op['description']}"]
            example_id = p["problem_ids"][0]
            backends = problems[example_id]["backends"]
            if backends and all(b.get("runtime") == "python" for b in backends):
                candidate = next((b for b in backends if b["device"] == "cpu"), backends[0])
                lines += ["", "### Run it", "",
                          "Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.", "",
                          "```sh", f"graphmine-python run {example_id} INPUT.json \\",
                          f"  --parameters PARAMETERS.json --device {candidate['device']} --backend {candidate['id']}", "```", "",
                          f"The [problem details](../explorer.md#problem/{p['id']}) list required parameters, defaults and output ports.", ""]
                if p.get("contract"):
                    lines += [f"[Full formal contract]({REPO}{p['contract']})", ""]
            else:
                native = [b for b in backends if b.get("runtime", "native") == "native"]
                if not native:
                    raise ValueError(f"No native example backend for {example_id}")
                # Commands go to the native CLI even when the same problem
                # has optional Python providers. A sole native worker
                # may require explicit selection, including CPU workers.
                device = "cpu" if any(b["device"] == "cpu" for b in native) else "gpu"
                candidates = [b for b in native if b["device"] == device]
                flags = f"--device {device}"
                # Multiple optional providers can all require explicit selection.
                if (len(candidates) == 1 and candidates[0]["id"] != "cpp") or all(
                        b.get("explicit_backend_required") for b in candidates):
                    flags += f" --backend {candidates[0]['id']}"
                lines += ["", "### Run it", "", "After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.", "",
                          "```sh", f"graphmine-native run {p['problem_ids'][0]} INPUT.json \\", f"  --parameters PARAMETERS.json {flags}", "```", "",
                          f"The [problem details](../explorer.md#problem/{p['id']}) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.", ""]
                if p.get("contract"):
                    lines += [f"[Full formal contract]({REPO}{p['contract']}) · [Native API and implementation](../../library/code-reference.md)", ""]
            lines += ["### Research references", "", "These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.", ""]
            for a in p["research_algorithms"]:
                title=cell(a["title"])
                link=f"[{title}]({a['publication_url']})" if a.get("publication_url") else title
                code=f" · [Author code]({a['code_url']})" if a.get("code_url") else ""
                lines.append(f"- {link}. {a.get('venue') or 'Research reference'}, {a.get('year') or 'date not recorded'}{code}.{(' ' + a['note']) if a.get('note') else ''}")
            if not p["research_algorithms"]:
                lines.append("This utility group has no separate research-paper entry in the catalog.")
        pages[f"problem/families/{family['id']}.md"] = "\n".join(lines) + "\n"
    lines=["# CPU and GPU backends", "", "Check which implementations are recorded for each problem, and which guarantee the problem advertises.", "",
           "This table describes the source-bound catalog snapshot used to build these docs. Your local build may include different backends. Run `graphmine-native catalog` for native availability and `python -m graphmine catalog` for Python declarations. Optional entries require their dependencies and current validation evidence. Compilation, compatible inputs, and validation evidence are separate requirements. A GPU implementation can include CPU verification or bounded materialization.", "",
           "Quality can depend on parameters or the chosen backend. Read the actual result's guarantee and completeness fields. A CPU implementation is not automatically exact; a GPU implementation is not automatically approximate.", "",
           "| Problem | Topic | CPU | GPU | Quality | Supported profile / limitations |", "| --- | --- | --- | --- | --- | --- |"]
    for op in document["problems"]:
        p=next(p for p in document["topics"] if p["id"]==op["topic_id"])
        lines.append(f"| `{op['id']}` | [{p['name']}](../problem/families/{p['family']}.md#{p['id']}) | {devices(op,'cpu')} | {devices(op,'gpu')} | {quality(op)} | {cell(op['description'])} |")
    pages["library/backends.md"]="\n".join(lines)+"\n"
    anchors = [f'<span id="family/{f["id"]}"></span>' for f in document["families"]]
    anchors += [f'<span id="problem/{p["id"]}"></span>' for p in document["topics"]]
    explorer = (ROOT / "docs-src/problem/explorer.md").read_text().split("<!-- Generated catalog anchors -->")[0].rstrip()
    pages["problem/explorer.md"] = explorer + "\n\n<!-- Generated catalog anchors -->\n<div hidden>\n" + "\n".join(anchors) + "\n</div>\n"
    return pages
