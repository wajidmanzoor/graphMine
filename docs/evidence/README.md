# Historical evidence archive

Generated evidence that is not required by the runtime catalog or release tests
is stored in the separate local `graphmine-data/evidence-archive` repository.
The November archive contains 12,191 files (388,675,764 bytes before compression).
The main repository retains summaries, scripts, active evidence dependencies and
three frozen release fixtures. Old accuracy scores remain historical; archiving
does not make them evidence for the current catalog or model.

The [manifest](archive-20261129.json) pins the complete archive. Each archived file
also has a size and SHA256 in `_INDEX.json` inside the archive. From a GraphMine
checkout with access to that separate repository:

```bash
python3 tools/restore_evidence.py ../graphmine-data/evidence-archive/graphmine-evidence-20261129.tar.gz
```

Use `--destination /path/to/disposable-copy` to inspect a separate restoration.
Restoration checks the committed archive fingerprint, restricts file paths,
checks each file hash and refuses to overwrite changed existing files. Restored
raw evidence is ignored by Git. Markdown summaries may still be committed.
A remote data-repository or release-asset location can be added when published;
no upload is implied by the local archive. Preserve this archive when moving the
workspace. Existing Git history remains an additional recovery source.

Infrastructure-bearing originals are kept in private operator storage; public
historical copies were redacted and are not pristine validation artifacts.
