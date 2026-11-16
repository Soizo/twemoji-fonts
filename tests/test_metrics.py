"""A small real color font reproduces both metadata and outline-size regressions."""
import pytest
from fonts import validate_container, validate_metrics
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def font_fixture(box=(38, -250, 1238, 950)):
    builder = FontBuilder(1024, isTTF=True)
    builder.setupGlyphOrder(['.notdef', 'face', 'color'])
    builder.setupCharacterMap({0x1F600: 'face'})
    empty = TTGlyphPen(None).glyph()
    pen = TTGlyphPen(None)
    x0, y0, x1, y1 = box
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()
    builder.setupGlyf({'.notdef': empty, 'face': empty, 'color': pen.glyph()})
    builder.setupHorizontalMetrics(
        {name: (1275, 0) for name in builder.font.getGlyphOrder()}
    )
    builder.font['hmtx']['color'] = (1275, box[0])
    builder.setupHorizontalHeader(ascent=950, descent=-250, lineGap=0)
    builder.setupNameTable({'familyName': 'Geometry test', 'styleName': 'Regular'})
    builder.setupOS2(
        sTypoAscender=950,
        sTypoDescender=-250,
        sTypoLineGap=0,
        usWinAscent=950,
        usWinDescent=250,
    )
    builder.setupPost()
    builder.font['COLR'] = buildCOLR({'face': [('color', 0)]}, version=0)
    builder.font['CPAL'] = buildCPAL([[(1, 0, 0, 1)]])
    return builder.font


def test_original_geometry():
    validate_metrics(font_fixture())


def test_reject_shrunken_outline_even_with_correct_metadata():
    with pytest.raises(AssertionError, match='visible emoji size'):
        validate_metrics(font_fixture((0, -74, 1024, 950)))


def test_reject_changed_advance():
    font = font_fixture()
    font['hmtx']['face'] = (1024, 0)
    with pytest.raises(AssertionError, match='advance'):
        validate_metrics(font)


def test_reject_changed_baseline_metrics():
    font = font_fixture()
    font['hhea'].descent = -74
    with pytest.raises(AssertionError, match='line metrics'):
        validate_metrics(font)


def test_woff_container_matches_reference(tmp_path):
    font = font_fixture()
    ttf = tmp_path / 'font.ttf'
    font.save(ttf)
    report = {'file': 'font.ttf', 'metrics': validate_metrics(font)}
    font.flavor = 'woff'
    woff = tmp_path / 'font.woff'
    font.save(woff)
    result = validate_container(woff, ttf, report)
    assert result['file'] == 'font.woff'
    assert result['metrics'] == report['metrics']
