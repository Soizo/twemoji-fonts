"""Derive a bitmap sbix color build from the Twemoji Clean TTF.

COLRv0 paints color through layered outlines, and WebKit keeps the old text
color of runs that share a COLR glyph when the foreground changes (theme
switches and selection repaints, worse inside `contain: paint` subtrees).
An sbix PNG strike has no such cached color: the bitmap carries the artwork
and text color changes always repaint cleanly. The two builds are drop-in
alternatives with identical character coverage, metrics and artwork placement.
"""
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import ROOT
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.sbixGlyph import Glyph as SbixGlyph
from fontTools.ttLib.tables.sbixStrike import Strike
from fontTools.pens.boundsPen import BoundsPen
from PIL import Image

PPEM = 128
# Twemoji's visible 36x36 canvas is 1200x1200 design units, centred in the
# 1275 advance and resting on the descent line (the bounds validate_metrics
# pins for U+1F600). Every clipped SVG keeps that whole canvas.
CANVAS_UNITS = 1200


def tool(name):
    path = shutil.which(name)
    if path is None:
        raise SystemExit(f'Missing {name}; pip install -r requirements.txt')
    return path


def glyph_sources(nano):
    """Glyph name to preprocessed SVG, as written by build.py for nanoemoji."""
    mapping = {}
    for line in (nano / 'batch.glyphmap').read_text().splitlines():
        parts = line.split(',')
        if len(parts) < 4:
            continue
        mapping[parts[2]] = nano / parts[0]
    return mapping


def rasterize(arguments):
    """Render one SVG into a PNG covering the glyph's full advance box."""
    svg, box, canvas, inset, out = arguments
    raw = out.with_suffix('.raw.png')
    subprocess.run(
        [
            tool('resvg'),
            str(svg),
            str(raw),
            '-w',
            str(canvas),
            '-h',
            str(canvas),
        ],
        check=True,
        capture_output=True,
    )
    image = Image.new('RGBA', box, (0, 0, 0, 0))
    image.paste(Image.open(raw), (inset, 0))
    image.save(out)
    subprocess.run(
        [tool('pngquant'), '--force', '--output', str(out), str(out)],
        check=True,
        capture_output=True,
    )
    return out


def add_sbix(font, nano):
    """Replace COLR/CPAL with one sbix strike of PNGs.

    Each PNG spans the advance box, from the origin to the advance width and
    from the descent line to the ascent line. CoreText anchors an sbix image
    on the bottom-left of the glyph's own outline box (the base glyph keeps a
    box outline in glyf), so every glyph carries the offset that moves its
    image from that anchor back onto the advance box. The artwork then lands
    exactly where the COLR layers sit.
    """
    for tag in ('COLR', 'CPAL'):
        if tag in font:
            del font[tag]
    upem = font['head'].unitsPerEm
    unit = upem / PPEM
    descent = font['hhea'].descent
    scale = PPEM / upem
    canvas = round(CANVAS_UNITS * scale)
    glyphs = font.getGlyphSet()
    order = set(font.getGlyphOrder())
    jobs = []
    for name, svg in glyph_sources(nano).items():
        if name not in order:
            continue
        advance = font['hmtx'][name][0]
        pen = BoundsPen(glyphs)
        glyphs[name].draw(pen)
        x_min, y_min = pen.bounds[:2]
        jobs.append(
            (
                svg,
                (round(advance * scale), canvas),
                canvas,
                round((advance - CANVAS_UNITS) / 2 * scale),
                round(-x_min / unit),
                round((descent - y_min) / unit),
                name,
            )
        )
    with tempfile.TemporaryDirectory() as workspace:
        def run(job):
            svg, box, canvas, inset, offset_x, offset_y, name = job
            out = Path(workspace) / f'{name}.png'
            rasterize((svg, box, canvas, inset, out))
            return name, offset_x, offset_y, out.read_bytes()

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(run, jobs))
        strike = newTable('sbix')
        strike.version = 1
        bitmap = Strike(ppem=PPEM, resolution=72)
        for name, offset_x, offset_y, data in results:
            bitmap.glyphs[name] = SbixGlyph(
                glyphName=name,
                gid=font.getGlyphID(name),
                originOffsetX=offset_x,
                originOffsetY=offset_y,
                graphicType='png',
                imageData=data,
            )
        strike.strikes[PPEM] = bitmap
    font['sbix'] = strike
    return len(results)


def main():
    dist = ROOT / 'dist'
    font = TTFont(dist / 'TwemojiClean.ttf', recalcTimestamp=False)
    count = add_sbix(font, ROOT / 'work/nano')
    font.save(dist / 'TwemojiCleanSbix.ttf')
    font.flavor = 'woff2'
    font.save(dist / 'TwemojiCleanSbix.woff2')
    print(f'TwemojiCleanSbix: {count} bitmap glyphs at {PPEM}ppem')


if __name__ == '__main__':
    main()
