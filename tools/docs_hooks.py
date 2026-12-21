"""Include generated API pages in the site's ordinary navigation and search."""
import json
from pathlib import Path
from mkdocs.structure.files import File


def on_files(files, config):
    """Keep contract links on the same release as the catalog, even when main changes."""
    # The pilot catalog can be newer than the public native API. Keep the
    # source checkout's own generated catalog intact for its ordinary checks.
    release = Path(config.docs_dir).parent / "docs/pilot-catalog"
    catalog = json.loads((release / "catalog.json").read_text())
    pages = ["catalog.json", "library/backends.md", "problem/explorer.md", "problem/taxonomy.md"]
    pages.extend(f"problem/families/{f['id']}.md" for f in catalog["families"])
    for path in pages:
        original = files.get_file_from_path(path)
        if original is not None:
            files.remove(original)
        files.append(File.generated(config, path, content=(release / path).read_bytes()))

    for topic in catalog["problems"]:
        if topic.get("contract"):
            files.append(File.generated(
                config, f"problem/contracts/{topic['id']}.json",
                content=json.dumps(topic["spec"], indent=2, ensure_ascii=False) + "\n",
            ))
    return files


def on_config(config):
    generated=Path(config.docs_dir)/'library/api/navigation.json'
    if not generated.is_file():
        raise RuntimeError('Generate the native reference with node tools/build_code_docs.mjs before building the site.')
    pages=json.loads(generated.read_text())
    for section in config.nav:
        if 'Library' in section:
            for item in section['Library']:
                if item.get('Code reference') == 'library/code-reference.md':
                    item['Code reference'] = [
                        {'Overview':'library/code-reference.md'},
                        {'Find a function':'library/api/index.md'},
                        {'Browse files':'library/api/files.md'},
                        *pages,
                    ]
    return config


def on_page_content(html, page, config, files):
    if page.meta.get('native_reference'):
        # Keep the sidebar focused on functions, without repeating Parameters
        # and Return value beneath every function in a large source file.
        def trim(items):
            for item in items:
                item.children = [child for child in item.children if child.level <= 2]
                trim(item.children)
        trim(page.toc.items)
    return html
