import hashlib
import io
import json
from pathlib import Path
import tarfile
import urllib.request

root = Path(__file__).parent
specs = [
    ('moderngpu', 'moderngpu/moderngpu', '2b3985541c8e88a133769598c406c33ddde9d0a5'),
    ('rapidjson', 'Tencent/rapidjson', '4b3d7c2f42142f10b888e580c515f60ca98e2ee9'),
]
receipts = []
for name, repo, commit in specs:
    url = f'https://codeload.github.com/{repo}/tar.gz/{commit}'
    archive = root / f'{name}-{commit}.tar.gz'
    if not archive.exists():
        request = urllib.request.Request(url, headers={'User-Agent': 'GraphMine-pinned-dependency-preflight'})
        with urllib.request.urlopen(request, timeout=45) as response:
            archive.write_bytes(response.read())
    data = archive.read_bytes()
    destination = root / f'{name}-{commit}'
    if not destination.exists():
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as source:
            source.extractall(root, filter='data')
    assert destination.is_dir(), destination
    receipts.append({'name': name, 'repository': repo, 'commit': commit, 'archive_url': url,
                     'archive_sha256': hashlib.sha256(data).hexdigest(), 'source': str(destination),
                     'role': 'exact dependency revision named by unchanged legacy Gunrock CMakeLists.txt'})
(root / 'dependency_receipts.json').write_text(json.dumps(receipts, indent=2) + '\n')
print(json.dumps(receipts, indent=2))
