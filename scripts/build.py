"""Build real TTF/OTF/WOFF/WOFF2 from immutable community SVG sources."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from pathlib import Path

import toml
from common import ROOT, UPSTREAM, download
from fonts import (
    Policy,
    asset_records,
    emoji_sequences,
    patch,
    properties,
    sequence_map,
    validate,
    validate_container,
    variation_bases,
)
from sbix import add_sbix
from fontTools.ttLib import TTFont
from nanoemoji.glyphmap import GlyphMapping
from picosvg.svg import SVG

LICENSES = {
    'LICENSE': 'UPSTREAM-LICENSE-MIT',
    'LICENSE-GRAPHICS': 'LICENSE-GRAPHICS',
}


def extract_source(archive, source):
    with tarfile.open(archive) as tf:
        for member in tf:
            parts = Path(member.name).parts[1:]
            relative = Path(*parts)
            if not member.isfile() or '..' in parts:
                continue
            is_license = str(relative) in LICENSES
            is_svg = (
                len(parts) == 3
                and parts[:2] == ('assets', 'svg')
                and relative.suffix == '.svg'
            )
            if not (is_license or is_svg):
                continue
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(member) as source_file, target.open('wb') as destination:
                shutil.copyfileobj(source_file, destination)


def preprocess_svg(pair):
    source, output = pair
    svg = SVG.parse(source).topicosvg(allow_text=False, drop_unsupported=False)
    svg.clip_to_viewbox(inplace=True)
    output.write_text(svg.tostring(pretty_print=True))


def write_glyphmap(records, directory, path):
    with path.open('w') as output:
        for asset, sequence, name in records:
            mapping = GlyphMapping(directory / asset.name, None, sequence, name)
            output.write(mapping.csv_line() + '\n')


def compile_font(config, glyphmap, env):
    subprocess.run(
        [sys.executable, '-m', 'nanoemoji.write_font',
         '--config_file', config, '--glyphmap_file', str(glyphmap)],
        env=env, check=True, cwd=ROOT,
    )


def summarize_removed(removed):
    values = list(removed.values())
    assert all(value == values[0] for value in values), 'Removed mappings differ by format'
    return [f'U+{cp:04X}' for cp in values[0]]


def summarize_verification(reports):
    # The visible artwork bounds are measured per format: vector reports read
    # the outlines and bitmap reports read pixels, so they may differ by the
    # quantization validate_metrics allows. Everything else must agree.
    def invariants(report):
        return {
            **{
                key: value
                for key, value in report.items()
                if key not in ('file', 'metrics')
            },
            'metrics': {
                key: value
                for key, value in report['metrics'].items()
                if key != 'grinning_face_bounds'
            },
        }

    shared = [invariants(report) for report in reports]
    assert all(value == shared[0] for value in shared), (
        'Verification differs by format'
    )
    return {
        'files': [report['file'] for report in reports],
        **shared[0],
        'metrics': {
            **shared[0]['metrics'],
            'grinning_face_bounds': reports[0]['metrics']['grinning_face_bounds'],
        },
        'visible_bounds': {
            report['file']: report['metrics']['grinning_face_bounds']
            for report in reports
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', type=Path, default=ROOT / 'plan.json')
    parser.add_argument('--source', type=Path, help='Optional existing checkout at the planned SHA')
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text())
    assert plan['upstream'] == UPSTREAM
    assert re.fullmatch('[0-9a-f]{40}', plan['sha'])
    tag_match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', plan['tag'])
    assert tag_match, 'Unsupported upstream tag'
    major, minor, patch_version = (int(part) for part in tag_match.groups())

    work = ROOT / 'work'
    work.mkdir(exist_ok=True)
    source = work / 'source'
    if source.exists():
        shutil.rmtree(source)
    source.mkdir()

    if args.source:
        checkout = args.source.resolve()
        sha = subprocess.check_output(
            ['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True
        ).strip()
        assert sha == plan['sha']
        shutil.copytree(checkout / 'assets/svg', source / 'assets/svg')
        for name in LICENSES:
            shutil.copy2(checkout / name, source / name)
    else:
        archive = work / 'upstream.tar.gz'
        download(
            f"https://codeload.github.com/{plan['upstream']}/tar.gz/{plan['sha']}",
            archive,
        )
        extract_source(archive, source)

    data = work / 'unicode'
    data.mkdir(exist_ok=True)
    unicode_base = f'https://www.unicode.org/Public/{major}.0.0'
    urls = {
        'emoji-data.txt': f'{unicode_base}/ucd/emoji/emoji-data.txt',
        'emoji-test.txt': f'{unicode_base}/emoji/emoji-test.txt',
        'emoji-variation-sequences.txt': (
            f'{unicode_base}/ucd/emoji/emoji-variation-sequences.txt'
        ),
    }
    for name, url in urls.items():
        download(url, data / name)

    assets = sorted((source / 'assets/svg').glob('*.svg'))
    assert len(assets) > 3000, 'Incomplete upstream source'
    records = list(asset_records(assets))
    mapping = sequence_map(records)
    allowed, text_presentation = properties((data / 'emoji-data.txt').read_text())
    uvs_bases = variation_bases((data / 'emoji-variation-sequences.txt').read_text())
    assert text_presentation <= uvs_bases, 'Text emoji lacks an official variation sequence'
    sequences = emoji_sequences((data / 'emoji-test.txt').read_text())
    policy = Policy(
        allowed=allowed,
        text_presentation=text_presentation,
        uvs_bases=uvs_bases,
        assets=mapping,
        sequences=sequences,
    )

    raw = work / 'nano'
    raw.mkdir(exist_ok=True)
    pico = raw / 'batch-picosvg'
    pico.mkdir(exist_ok=True)
    pairs = [(asset, pico / asset.name) for asset in assets]
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        for index, _ in enumerate(pool.map(preprocess_svg, pairs, chunksize=16), 1):
            if index % 500 == 0:
                print(f'Preprocessed {index}/{len(assets)} SVGs', flush=True)

    glyphmap = raw / 'batch.glyphmap'
    write_glyphmap(records, pico, glyphmap)

    configs = []
    for extension, color in [('ttf', 'glyf_colr_0'), ('otf', 'cff_colr_0')]:
        config = {
            'family': 'Twemoji Clean',
            'output_file': str(raw / f'TwemojiClean-{extension}.{extension}'),
            'fea_file': '',
            'color_format': color,
            'keep_glyph_names': True,
            'version_major': major,
            'version_minor': minor * 100 + patch_version,
            'upem': 1024,
            'width': 1275,
            'ascender': 950,
            'descender': -250,
            'axis': {},
            'master': {'regular': {'style_name': 'Regular', 'position': {}}},
        }
        path = work / f'{extension}.toml'
        path.write_text(toml.dumps(config))
        configs.append(str(path))

    env = os.environ.copy()
    env['SOURCE_DATE_EPOCH'] = str(plan.get('source_date_epoch', 0))
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env['PATH']
    compile = partial(compile_font, glyphmap=glyphmap, env=env)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(compile, configs))

    dist = ROOT / 'dist'
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir()
    removed = {}
    for extension in ('ttf', 'otf'):
        font = TTFont(work / f'nano/TwemojiClean-{extension}.{extension}')
        removed[extension] = patch(font, policy)
        font.save(dist / f'TwemojiClean.{extension}')
    for flavor in ('woff', 'woff2'):
        font = TTFont(dist / 'TwemojiClean.ttf', recalcTimestamp=False)
        font.flavor = flavor
        font.save(dist / f'TwemojiClean.{flavor}')

    sbix_font = TTFont(dist / 'TwemojiClean.ttf', recalcTimestamp=False)
    add_sbix(sbix_font, work / 'nano')
    sbix_font.save(dist / 'TwemojiCleanSbix.ttf')
    sbix_font.flavor = 'woff2'
    sbix_font.save(dist / 'TwemojiCleanSbix.woff2')

    ttf_report = validate(dist / 'TwemojiClean.ttf', policy)
    otf_report = validate(dist / 'TwemojiClean.otf', policy)
    sbix_report = validate(dist / 'TwemojiCleanSbix.ttf', policy, color=False)
    reports = [
        ttf_report,
        otf_report,
        sbix_report,
        validate_container(dist / 'TwemojiClean.woff', dist / 'TwemojiClean.ttf', ttf_report),
        validate_container(dist / 'TwemojiClean.woff2', dist / 'TwemojiClean.ttf', ttf_report),
        validate_container(
            dist / 'TwemojiCleanSbix.woff2',
            dist / 'TwemojiCleanSbix.ttf',
            sbix_report,
        ),
    ]
    for src, dest in LICENSES.items():
        shutil.copy2(source / src, dist / dest)
    shutil.copytree(data, dist / 'unicode')
    download('https://www.unicode.org/license.txt', dist / 'LICENSE-UNICODE')
    shutil.copy2(ROOT / 'NOTICE.md', dist / 'NOTICE.md')
    shutil.copy2(ROOT / 'README.md', dist / 'README.md')

    manifest = {
        **plan,
        'unicode_version': f'{major}.0',
        'svg_assets': len(assets),
        'text_presentation_characters': len(text_presentation),
        'variation_sequences': len(uvs_bases),
        'removed_mappings': summarize_removed(removed),
        'verification': summarize_verification(reports),
        'unicode_sources': {
            name: {
                'url': url,
                'sha256': hashlib.sha256((data / name).read_bytes()).hexdigest(),
            }
            for name, url in urls.items()
        },
        'dependencies': subprocess.check_output(
            [sys.executable, '-m', 'pip', 'freeze'], text=True
        ).splitlines(),
    }
    manifest.pop('published')
    (dist / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')

    sums = []
    for path in sorted(dist.rglob('*')):
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sums.append(f'{digest}  {path.relative_to(dist)}')
    (dist / 'SHA256SUMS').write_text('\n'.join(sums) + '\n')
    shutil.make_archive(str(ROOT / 'TwemojiClean'), 'zip', dist)
    print(json.dumps(reports, indent=2))


if __name__ == '__main__':
    main()
