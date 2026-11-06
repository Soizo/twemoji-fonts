import sys
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from nanoemoji.glyph import glyph_name
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fonts import ASCII, KEYCAP_BASES, patch, properties, emoji_sequences

def fixture_font():
    cps = [0x20, *KEYCAP_BASES, 0x200D, 0x20E3, 0xFE0F, 0xE50A, 0x1F600, 0x41]
    order = ['.notdef', *[glyph_name(cp) for cp in cps], 'keycap']
    fb = FontBuilder(1024, isTTF=True); fb.setupGlyphOrder(order)
    fb.setupCharacterMap({cp:glyph_name(cp) for cp in cps})
    fb.setupGlyf({n:TTGlyphPen(None).glyph() for n in order})
    fb.setupHorizontalMetrics({n:(1024,0) for n in order})
    fb.setupHorizontalHeader(ascent=950,descent=-74)
    fb.setupNameTable({'familyName':'Test','styleName':'Regular'})
    fb.setupOS2(); fb.setupPost()
    return fb.font

def test_filter_and_variants():
    f = fixture_font()
    allowed = {0x200D,0x20E3,0xFE0F,0xE50A,0x1F600}
    assets = {(0x31,0x20E3): ((0x31,0x20E3), 'keycap')}
    patch(f, allowed, assets, [(0x31,0xFE0F,0x20E3)])
    assert set(f.getBestCmap()) == allowed
    assert not (set(f.getBestCmap()) & ASCII)
    variations = next(t for t in f['cmap'].tables if t.format == 14)
    assert {c for c,_ in variations.uvsDict[0xFE0F]} == set(KEYCAP_BASES)

def test_unicode_allowlist():
    allowed = properties('0030..0039 ; Emoji # digits\n200D ; Emoji_Component\n1F600 ; Emoji\n0041 ; Other')
    assert allowed == {0x200D,0x1F600,0xE50A}

def test_sequence_parser():
    assert emoji_sequences('0031 FE0F 20E3 ; fully-qualified # keycap\n1F3FB ; component # skin') == [(0x31,0xFE0F,0x20E3)]

def test_serialized_keycap_shaping(tmp_path):
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont
    f = fixture_font()
    patch(f, {0x200D,0x20E3,0xFE0F,0xE50A,0x1F600},
          {(0x31,0x20E3): ((0x31,0x20E3), 'keycap')}, [(0x31,0xFE0F,0x20E3)])
    path = tmp_path/'test.ttf'; f.save(path)
    saved = TTFont(path)
    assert not (set(saved.getBestCmap()) & ASCII)
    font = hb.Font(hb.Face(path.read_bytes()))
    def shape(s):
        b = hb.Buffer(); b.add_str(s); b.guess_segment_properties(); hb.shape(font,b)
        return [g.codepoint for g in b.glyph_infos]
    assert shape('1') == [0]
    assert shape('1\ufe0f\u20e3') == [saved.getGlyphID('keycap')]
