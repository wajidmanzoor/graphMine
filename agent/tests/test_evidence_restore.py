"""Authenticated evidence fetches retain the archive integrity and no-overwrite rules."""

import hashlib
import io
import json
import tarfile

import pytest

from tools import restore_evidence as evidence


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / 'fixture.tar.gz'
    raw = b'verified evidence'
    name = 'validation/example.txt'
    index = {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}}
    with tarfile.open(path, 'w:gz') as bundle:
        for name, value in [(name, raw), ('_INDEX.json', json.dumps(index).encode())]:
            member = tarfile.TarInfo(name); member.size = len(value)
            bundle.addfile(member, io.BytesIO(value))
    return path, {'archive': path.name, 'sha256': evidence.sha(path), 'archive_bytes': path.stat().st_size, 'files': 1}


@pytest.mark.parametrize('source', ['release', 'repo'])
def test_authenticated_fetch_checks_archive_before_restoring(tmp_path, monkeypatch, archive, source):
    path, manifest = archive
    fetch = tmp_path / 'fetch'; fetch.mkdir()
    calls = []
    def api(endpoint, *, output=None, accept=None):
        calls.append((endpoint, accept))
        if output:
            output.write(path.read_bytes())
        elif source == 'release':
            return {'assets': [{'name': path.name, 'id': 123, 'size': manifest['archive_bytes']}]}
        else:
            return {'type': 'file', 'size': manifest['archive_bytes']}
    monkeypatch.setattr(evidence, 'github_api', api)
    downloaded = evidence.fetch_github('owner/private-evidence', fetch, manifest,
                                      **({'release': 'evidence-v1'} if source == 'release' else {'ref': 'commit123', 'asset_path': 'archives/fixture.tar.gz'}))
    target = tmp_path / 'restored'
    assert evidence.restore(downloaded, target, manifest) == 1
    assert (target / 'validation/example.txt').read_text() == 'verified evidence'
    assert len(calls) == 2 and 'repos/owner/private-evidence/' in calls[0][0]
    (target / 'validation/example.txt').write_text('owner changed this')
    with pytest.raises(ValueError, match='Refusing to replace'):
        evidence.restore(downloaded, target, manifest)


def test_corrupt_remote_archive_is_removed_without_restoring(tmp_path, monkeypatch, archive):
    path, manifest = archive
    fetch = tmp_path / 'fetch'; fetch.mkdir()
    def api(endpoint, *, output=None, **kwargs):
        if output:
            output.write(b'corrupt archive')
        else:
            return {'assets': [{'name': path.name, 'id': 1, 'size': manifest['archive_bytes']}]}
    monkeypatch.setattr(evidence, 'github_api', api)
    with pytest.raises(ValueError, match='fingerprint'):
        evidence.fetch_github('owner/private-evidence', fetch, manifest, release='v1')
    assert list(fetch.iterdir()) == []


def test_gh_failure_does_not_expose_credentials(monkeypatch):
    import subprocess
    def failed(*args, **kwargs):
        assert kwargs['stderr'] == subprocess.DEVNULL
        raise subprocess.CalledProcessError(1, args[0], stderr='synthetic-private-key')
    monkeypatch.setattr(subprocess, 'run', failed)
    with pytest.raises(ValueError) as failure:
        evidence.github_api('repos/owner/private-evidence')
    assert 'synthetic-private-key' not in str(failure.value)

