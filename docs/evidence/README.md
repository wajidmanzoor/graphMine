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

## Move the archive to private storage

The owner can copy the existing archive to a **private** GitHub repository or a
release in that private repository. The commands below are instructions only;
GraphMine does not create a repository or publish evidence. Keep the repository
name and any access credentials in private operator configuration. Do not put
infrastructure-bearing originals in a public release.

1. Authenticate with `gh auth login` using an account allowed to access the private
   repository. Check its visibility before uploading:
   `gh repo view OWNER/PRIVATE-REPO --json visibility` must report `PRIVATE`.
2. Verify the local file against `archive-20261129.json` using `sha256sum` and its
   byte count. Preserve its filename and bytes; the committed manifest is the
   independent integrity reference.
3. Prefer a release asset, which avoids putting a 73 MB binary in Git history:

   ```bash
   gh release create evidence-20261129 --repo OWNER/PRIVATE-REPO \
     ../graphmine-data/evidence-archive/graphmine-evidence-20261129.tar.gz \
     --title 'GraphMine historical evidence, 2026-11-29' \
     --notes 'Archive identity is pinned in GraphMine docs/evidence/archive-20261129.json.'
   ```

   Alternatively, copy the archive into a clone of that private repository,
   commit it, and push normally. Record the resulting commit in private operator
   documentation. Never rewrite GraphMine history to remove the old evidence.
4. Verify a restore into an empty temporary directory before deleting local copies:

   ```bash
   python3 tools/restore_evidence.py --github-repo OWNER/PRIVATE-REPO \
     --release evidence-20261129 --destination /tmp/graphmine-evidence-check
   # For an archive committed to the private repository:
   python3 tools/restore_evidence.py --github-repo OWNER/PRIVATE-REPO \
     --ref COMMIT --asset-path archives/graphmine-evidence-20261129.tar.gz \
     --destination /tmp/graphmine-evidence-check
   ```

The restore tool uses `gh` authentication without accepting or printing tokens.
It fetches to a temporary directory, checks the exact archive size and SHA-256,
then applies the same per-file hashes, path restrictions and no-overwrite checks
as local restoration. Fetch failures cannot write into the destination. Release
assets may be replaced by their owner, so matching a tag alone is insufficient;
the committed hash remains mandatory. Keep at least one verified backup.
