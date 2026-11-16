"""Resolve a stable community release and an immutable build identity."""
import hashlib
import json
import os
from datetime import datetime

from common import ROOT, UPSTREAM, api

BUILD_INPUTS = ('requirements.txt', '.github/workflows/build.yml', 'NOTICE.md', 'README.md')


def build_digest():
    paths = [*ROOT.joinpath('scripts').glob('*.py'), *(ROOT / name for name in BUILD_INPUTS)]
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def main():
    release = api(f'repos/{UPSTREAM}/releases/latest')
    tag = release['tag_name']
    commit = api(f'repos/{UPSTREAM}/commits/{tag}')
    sha = commit['sha']
    epoch = int(datetime.fromisoformat(commit['commit']['committer']['date']).timestamp())
    build_id = f'{tag}-{sha[:12]}-font-{build_digest()[:12]}'

    repo = os.environ.get('GITHUB_REPOSITORY')
    existing = api(f'repos/{repo}/releases/tags/{build_id}', optional=True) if repo else None
    plan = {
        'upstream': UPSTREAM,
        'tag': tag,
        'sha': sha,
        'build_id': build_id,
        'source_date_epoch': epoch,
        'upstream_url': release['html_url'],
        'published': bool(existing and not existing['draft']),
    }
    (ROOT / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')

    if output := os.environ.get('GITHUB_OUTPUT'):
        with open(output, 'a') as file:
            file.write(f"build_id={build_id}\npublished={str(plan['published']).lower()}\n")
    print(json.dumps(plan, indent=2))


if __name__ == '__main__':
    main()
