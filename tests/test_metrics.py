"""A small real color font reproduces both metadata and outline-size regressions."""
import sys
from pathlib import Path
import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.colorLib.builder import buildCOLR, buildCPAL
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fonts import validate_metrics

def font_fixture(box=(38,-250,1238,950)):
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder(['.notdef','face','color'])
    fb.setupCharacterMap({0x1F600:'face'})
    empty = TTGlyphPen(None).glyph()
    pen = TTGlyphPen(None)
    x0,y0,x1,y1=box
    pen.moveTo((x0,y0)); pen.lineTo((x1,y0)); pen.lineTo((x1,y1)); pen.lineTo((x0,y1)); pen.closePath()
    fb.setupGlyf({'.notdef':empty, 'face':empty, 'color':pen.glyph()})
    fb.setupHorizontalMetrics({n:(1275,0) for n in fb.font.getGlyphOrder()})
    fb.font['hmtx']['color']=(1275,box[0])
    fb.setupHorizontalHeader(ascent=950, descent=-250, lineGap=0)
    fb.setupNameTable({'familyName':'Geometry test','styleName':'Regular'})
    fb.setupOS2(sTypoAscender=950,sTypoDescender=-250,sTypoLineGap=0,usWinAscent=950,usWinDescent=250)
    fb.setupPost()
    fb.font['COLR']=buildCOLR({'face':[('color',0)]}, version=0)
    fb.font['CPAL']=buildCPAL([[(1,0,0,1)]])
    return fb.font

def test_original_geometry():
    validate_metrics(font_fixture())

def test_reject_shrunken_outline_even_with_correct_metadata():
    with pytest.raises(AssertionError, match='visible emoji size'):
        validate_metrics(font_fixture((0,-74,1024,950)))

def test_reject_changed_advance():
    f=font_fixture();f['hmtx']['face']=(1024,0)
    with pytest.raises(AssertionError, match='advance'):
        validate_metrics(f)

def test_reject_changed_baseline_metrics():
    f=font_fixture();f['hhea'].descent=-74
    with pytest.raises(AssertionError, match='line metrics'):
        validate_metrics(f)
