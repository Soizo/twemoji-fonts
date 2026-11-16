"""Build real TTF/OTF/WOFF/WOFF2 from immutable community SVG sources."""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
import tarfile
from urllib.request import Request, urlopen
from fontTools.ttLib import TTFont
import toml
from picosvg.svg import SVG
from nanoemoji.glyphmap import GlyphMapping
from nanoemoji.features import generate_fea
from nanoemoji.glyph import glyph_name
from fonts import asset_map, emoji_sequences, patch, properties, validate, variation_bases

ROOT = Path(__file__).resolve().parents[1]

def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    req = Request(url, headers={'User-Agent': 'twemoji-fonts'})
    temporary = destination.with_suffix(destination.suffix + '.part')
    for attempt in range(3):
        try:
            with urlopen(req, timeout=180) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
            temporary.replace(destination)
            return
        except (HTTPError, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code < 500 and error.code != 429:
                raise
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def preprocess_svg(pair):
    source, output = pair
    svg = SVG.parse(source).topicosvg(allow_text=False, drop_unsupported=False)
    svg.clip_to_viewbox(inplace=True)
    output.write_text(svg.tostring(pretty_print=True))
    return output

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', type=Path, default=ROOT/'plan.json')
    parser.add_argument('--source', type=Path, help='Optional existing checkout at the planned SHA')
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    assert plan['upstream'] == 'jdecked/twemoji'
    assert re.fullmatch('[0-9a-f]{40}', plan['sha'])
    work = ROOT/'work'; work.mkdir(exist_ok=True)
    source = work/'source'
    if source.exists():
        shutil.rmtree(source)
    source.mkdir()
    if args.source:
        checkout = args.source.resolve()
        sha = subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip()
        assert sha == plan['sha']
        shutil.copytree(checkout/'assets/svg', source/'assets/svg')
        for name in ('LICENSE', 'LICENSE-GRAPHICS'):
            shutil.copy2(checkout/name, source/name)
    else:
        archive = work/'upstream.tar.gz'
        download(f"https://codeload.github.com/{plan['upstream']}/tar.gz/{plan['sha']}", archive)
        with tarfile.open(archive) as tf:
            # Only copy selected regular files; do not extract archive paths or links.
            for member in tf:
                parts = Path(member.name).parts[1:]
                if not member.isfile() or '..' in parts:
                    continue
                relative = Path(*parts)
                if (len(parts) == 3 and parts[:2] == ('assets', 'svg') and relative.suffix == '.svg') or str(relative) in ('LICENSE', 'LICENSE-GRAPHICS'):
                    target = source/relative; target.parent.mkdir(parents=True, exist_ok=True)
                    with tf.extractfile(member) as inp, target.open('wb') as out:
                        shutil.copyfileobj(inp, out)
    major = re.fullmatch(r'v?(\d+)\.\d+\.\d+', plan['tag']).group(1)
    data = work/'unicode'; data.mkdir(exist_ok=True)
    urls = {
        'emoji-data.txt': f'https://www.unicode.org/Public/{major}.0.0/ucd/emoji/emoji-data.txt',
        'emoji-test.txt': f'https://www.unicode.org/Public/{major}.0.0/emoji/emoji-test.txt',
        'emoji-variation-sequences.txt': f'https://www.unicode.org/Public/{major}.0.0/ucd/emoji/emoji-variation-sequences.txt',
    }
    for name, url in urls.items():
        download(url, data/name)
    assets = sorted((source/'assets/svg').glob('*.svg'))
    assert len(assets) > 3000, 'Incomplete upstream source'
    mapping = asset_map(assets)
    allowed, text_presentation = properties((data/'emoji-data.txt').read_text())
    uvs_bases = variation_bases((data/'emoji-variation-sequences.txt').read_text())
    assert text_presentation <= uvs_bases, 'Text emoji lacks an official variation sequence'
    sequences = emoji_sequences((data/'emoji-test.txt').read_text())
    # Build both outline formats natively. COLRv0 maximizes existing color font support.
    raw = work/'nano'; raw.mkdir(exist_ok=True)
    pico = raw/'batch-picosvg'; pico.mkdir(exist_ok=True)
    pairs = [(p, pico/p.name) for p in assets]
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        for index, result in enumerate(pool.map(preprocess_svg, pairs, chunksize=16), 1):
            if index % 500 == 0:
                print(f'Preprocessed {index}/{len(assets)} SVGs', flush=True)
    glyphmap = raw/'batch.glyphmap'
    with glyphmap.open('w') as output:
        for path in assets:
            seq = tuple(int(c, 16) for c in path.stem.split('-'))
            output.write(GlyphMapping(pico/path.name, None, seq, glyph_name(seq)).csv_line()+'\n')
    fea = raw/'batch.fea'
    fea.write_text(generate_fea([seq for seq, target in mapping.values()]))
    configs = []
    version = [int(x) for x in plan['tag'].lstrip('v').split('.')]
    for extension, color in [('ttf', 'glyf_colr_0'), ('otf', 'cff_colr_0')]:
        config = {
            'family': 'Twemoji Clean', 'output_file': str(raw/f'TwemojiClean-{extension}.{extension}'),
            'fea_file': str(fea),
            'color_format': color, 'keep_glyph_names': True,
            'version_major': version[0], 'version_minor': version[1]*100+version[2],
            # Match the original Twemoji: preserve size, advance and baseline.
            'upem': 1024, 'width': 1275, 'ascender': 950, 'descender': -250,
            'axis': {'wght': {'name': 'Weight', 'default': 400}},
            'master': {'regular': {'style_name': 'Regular', 'srcs': [str(source/'assets/svg/*.svg')],
                                   'position': {'wght': 400}}},
        }
        path = work/f'{extension}.toml'; path.write_text(toml.dumps(config)); configs.append(str(path))
    env = os.environ.copy(); env['SOURCE_DATE_EPOCH'] = str(plan.get('source_date_epoch', 0))
    # Bound parallelism on runners and laptops.
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env['PATH']
    def compile_font(config):
        subprocess.run([sys.executable, '-m', 'nanoemoji.write_font',
                        '--config_file', config, '--glyphmap_file', str(glyphmap)],
                       env=env, check=True, cwd=ROOT)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(compile_font, configs))
    dist = ROOT/'dist'
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir()
    removed = {}
    for extension in ('ttf', 'otf'):
        font = TTFont(work/f'nano/TwemojiClean-{extension}.{extension}')
        removed[extension] = patch(font, allowed, text_presentation, uvs_bases, mapping, sequences)
        font.save(dist/f'TwemojiClean.{extension}')
    for flavor in ('woff', 'woff2'):
        font = TTFont(dist/'TwemojiClean.ttf'); font.flavor = flavor
        font.save(dist/f'TwemojiClean.{flavor}')
    reports = [validate(dist/f'TwemojiClean.{ext}', allowed, text_presentation, uvs_bases, mapping, sequences)
               for ext in ('ttf', 'otf', 'woff', 'woff2')]
    for src, dest in [('LICENSE', 'UPSTREAM-LICENSE-MIT'), ('LICENSE-GRAPHICS', 'LICENSE-GRAPHICS')]:
        shutil.copy2(source/src, dist/dest)
    shutil.copytree(data, dist/'unicode')
    download('https://www.unicode.org/license.txt', dist/'LICENSE-UNICODE')
    shutil.copy2(ROOT/'NOTICE.md', dist/'NOTICE.md')
    shutil.copy2(ROOT/'README.md', dist/'README.md')
    manifest = {**plan, 'unicode_version': major+'.0', 'svg_assets': len(assets),
                'text_presentation_characters': len(text_presentation),
                'variation_sequences': len(uvs_bases),
                'removed_mappings': {k: [f'U+{cp:04X}' for cp in v] for k, v in removed.items()},
                'verification': reports,
                'unicode_sources': {n: {'url': u, 'sha256': hashlib.sha256((data/n).read_bytes()).hexdigest()} for n, u in urls.items()},
                'dependencies': subprocess.check_output([sys.executable, '-m', 'pip', 'freeze'], text=True).splitlines()}
    (dist/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    sums = []
    for p in sorted(dist.rglob('*')):
        if p.is_file():
            sums.append(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dist)}')
    (dist/'SHA256SUMS').write_text('\n'.join(sums)+'\n')
    shutil.make_archive(str(ROOT/'TwemojiClean'), 'zip', dist)
    print(json.dumps(reports, indent=2))

if __name__ == '__main__':
    main()
