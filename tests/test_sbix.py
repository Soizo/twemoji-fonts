"""The sbix build keeps coverage and lands its bitmaps on the advance box."""
import shutil
from io import BytesIO

import pytest
from fontTools.ttLib import TTFont
from PIL import Image
from build import summarize_verification
from fonts import validate_metrics
from sbix import PPEM, add_sbix
from test_metrics import font_fixture

pytestmark = pytest.mark.skipif(
    shutil.which('resvg') is None or shutil.which('pngquant') is None,
    reason='rasterizers from requirements.txt are required',
)


def sources(nano):
    svg = nano / 'face.svg'
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
        '<rect width="36" height="36" fill="red"/></svg>'
    )
    # build.py writes absolute SVG paths into the batch glyphmap.
    (nano / 'batch.glyphmap').write_text(f'{svg},,face,1f600\n')


def bitmap_font(nano):
    sources(nano)
    font = font_fixture()
    # Real base glyphs keep a box outline; CoreText anchors bitmaps on it.
    font['glyf']['face'] = font['glyf']['color']
    add_sbix(font, nano)
    return font


def test_bitmap_replaces_layers_and_fills_the_advance_box(tmp_path):
    font = bitmap_font(tmp_path)
    assert 'COLR' not in font and 'CPAL' not in font
    strike = next(iter(font['sbix'].strikes.values()))
    assert strike.ppem == PPEM
    unit = 1024 / PPEM
    image = Image.open(BytesIO(strike.glyphs['face'].imageData))
    assert image.size == (round(1275 / unit), round(1200 / unit))
    assert validate_metrics(font)['grinning_face_bounds'] == [40, -250, 1240, 950]


def test_reject_bitmap_that_leaves_the_advance_box(tmp_path):
    font = bitmap_font(tmp_path)
    strike = next(iter(font['sbix'].strikes.values()))
    strike.glyphs['face'].originOffsetY += 1
    with pytest.raises(AssertionError, match='advance box'):
        validate_metrics(font)


def test_woff2_keeps_the_bitmap_strike(tmp_path):
    font = bitmap_font(tmp_path)
    original = next(iter(font['sbix'].strikes.values())).glyphs['face'].imageData
    path = tmp_path / 'font.woff2'
    font.flavor = 'woff2'
    font.save(path)
    reloaded = TTFont(path)
    strike = next(iter(reloaded['sbix'].strikes.values()))
    assert strike.glyphs['face'].imageData == original


def report(file, bounds, **changes):
    return {
        'file': file,
        'character_mappings': 1233,
        'sequences_verified': 3909,
        'metrics': {
            'units_per_em': 1024,
            'advance': 1275,
            'grinning_face_bounds': bounds,
        },
        **changes,
    }


def test_summary_keeps_shared_invariants_and_per_format_bounds():
    vector = report('TwemojiClean.ttf', [37, -250, 1237, 950])
    bitmap = report('TwemojiCleanSbix.ttf', [44.0, -252.0, 1244.0, 948.0])
    summary = summarize_verification([vector, bitmap])
    assert summary['files'] == ['TwemojiClean.ttf', 'TwemojiCleanSbix.ttf']
    assert summary['sequences_verified'] == 3909
    assert summary['metrics']['grinning_face_bounds'] == [37, -250, 1237, 950]
    assert summary['visible_bounds'] == {
        'TwemojiClean.ttf': [37, -250, 1237, 950],
        'TwemojiCleanSbix.ttf': [44.0, -252.0, 1244.0, 948.0],
    }


def test_summary_rejects_formats_that_verify_differently():
    vector = report('TwemojiClean.ttf', [37, -250, 1237, 950])
    divergent = report(
        'TwemojiCleanSbix.ttf', [44.0, -252.0, 1244.0, 948.0], sequences_verified=3908
    )
    with pytest.raises(AssertionError, match='differs by format'):
        summarize_verification([vector, divergent])
