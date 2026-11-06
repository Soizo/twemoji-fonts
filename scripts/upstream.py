"""Resolve a stable community release and an immutable build identity."""
import hashlib
from datetime import datetime
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

UPSTREAM = 'jdecked/twemoji'

def api(path, optional=False):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'twemoji-fonts'}
    if os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    for attempt in range(3):
        try:
            with urlopen(Request('https://api.github.com/' + path, headers=headers), timeout=90) as r:
                return json.load(r)
        except HTTPError as e:
            if optional and e.code == 404:
                return None
            if (e.code < 500 and e.code != 429) or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)

def main():
    root = Path(__file__).resolve().parents[1]
    release = api(f'repos/{UPSTREAM}/releases/latest')
    tag = release['tag_name']
    commit = api(f'repos/{UPSTREAM}/commits/{tag}')
    sha = commit['sha']
    epoch = int(datetime.fromisoformat(commit['commit']['committer']['date'].replace('Z', '+00:00')).timestamp())
    digest = hashlib.sha256()
    for p in sorted([*root.joinpath('scripts').glob('*.py'), root/'requirements.txt', root/'.github/workflows/build.yml', root/'NOTICE.md', root/'README.md']):
        digest.update(p.relative_to(root).as_posix().encode()); digest.update(p.read_bytes())
    build_id = f'{tag}-{sha[:12]}-font-{digest.hexdigest()[:12]}'
    repo = os.environ.get('GITHUB_REPOSITORY')
    existing = api(f'repos/{repo}/releases/tags/{build_id}', optional=True) if repo else None
    plan = {'upstream': UPSTREAM, 'tag': tag, 'sha': sha, 'build_id': build_id,
            'source_date_epoch': epoch, 'upstream_url': release['html_url'], 'published': bool(existing and not existing['draft'])}
    (root/'plan.json').write_text(json.dumps(plan, indent=2)+'\n')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write(f"build_id={build_id}\npublished={str(plan['published']).lower()}\n")
    print(json.dumps(plan, indent=2))

if __name__ == '__main__':
    main()
