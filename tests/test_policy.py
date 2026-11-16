import sys
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from nanoemoji.glyph import glyph_name
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from fonts import ASCII, KEYCAP_BASES, patch, properties, emoji_sequences

def fixture_font():
    cps = [0x20, *KEYCAP_BASES, 0x200D, 0x20E3, 0xFE0F, 0xE50A, 0x1F600,
           0x2764, 0x1F525, 0x41]
    order = ['.notdef', *[glyph_name(cp) for cp in cps], 'keycap', 'heart_on_fire']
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
    patch(f, allowed, set(), set(KEYCAP_BASES), assets, [(0x31,0xFE0F,0x20E3)])
    assert set(f.getBestCmap()) == allowed
    assert not (set(f.getBestCmap()) & ASCII)
    variations = next(t for t in f['cmap'].tables if t.format == 14)
    assert {c for c,_ in variations.uvsDict[0xFE0F]} == set(KEYCAP_BASES)

def test_unicode_allowlist():
    text = ('0030..0039 ; Emoji # digits\n'
            '200D ; Emoji_Component\n'
            '2764 ; Emoji\n'
            '1F3FB ; Emoji_Component\n'
            '1F600 ; Emoji\n'
            '1F600 ; Emoji_Presentation\n'
            '0041 ; Other')
    allowed, text_presentation = properties(text)
    assert allowed == {0x200D, 0x2764, 0x1F3FB, 0x1F600, 0xE50A}
    assert text_presentation == {0x2764}
    # An Emoji character with Emoji_Presentation stays direct.
    assert 0x1F600 not in text_presentation
    # Emoji_Component characters are not standalone text-presentation emoji.
    assert 0x1F3FB not in text_presentation

def test_sequence_parser():
    assert emoji_sequences('0031 FE0F 20E3 ; fully-qualified # keycap\n1F3FB ; component # skin') == [(0x31,0xFE0F,0x20E3)]

def test_variation_parser():
    from fonts import variation_bases
    text = ('0023 FE0E  ; text style;  # NUMBER SIGN\n'
            '0023 FE0F  ; emoji style; # NUMBER SIGN\n'
            '2764 FE0F  ; emoji style; # HEAVY BLACK HEART\n')
    assert variation_bases(text) == {0x23, 0x2764}

def test_qualified_sequences():
    from fonts import qualified
    assert qualified((0x2764,0xFE0F), {0x2764})
    assert qualified((0x1F468,0x200D,0x2764,0xFE0F), {0x2764})
    assert not qualified((0x2764,), {0x2764})
    assert not qualified((0x2764,0x200D,0x1F525), {0x2764})

def test_glyph_stream_consumes_selector():
    from fonts import glyph_stream
    cmap = {0x2764:'g_2764', 0x200D:'g_200d', 0x1F525:'g_1f525', 0xFE0F:'fe0f'}
    expected = ('g_2764','g_200d','g_1f525')
    assert glyph_stream((0x2764,0xFE0F,0x200D,0x1F525), cmap, {0x2764}) == expected
    assert glyph_stream((0x2764,0x200D,0x1F525), cmap, {0x2764}) == expected

def test_serialized_keycap_shaping(tmp_path):
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont
    f = fixture_font()
    patch(f, {0x200D,0x20E3,0xFE0F,0xE50A,0x1F600},
          set(), set(KEYCAP_BASES),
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

def test_text_presentation_requires_selector(tmp_path):
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont
    f = fixture_font()
    heart = glyph_name(0x2764)
    allowed = {0x200D,0x20E3,0xFE0F,0xE50A,0x1F525,0x2764}
    assets = {
        (0x2764,): ((0x2764,), heart),
        (0x2764,0x200D,0x1F525): ((0x2764,0xFE0F,0x200D,0x1F525), 'heart_on_fire'),
    }
    patch(f, allowed, {0x2764}, {0x2764}, assets, [
        (0x2764,), (0x2764,0xFE0F),
        (0x2764,0xFE0F,0x200D,0x1F525), (0x2764,0x200D,0x1F525),
    ])
    assert 0x2764 not in f.getBestCmap()
    variations = next(t for t in f['cmap'].tables if t.format == 14)
    assert (0x2764, heart) in variations.uvsDict[0xFE0F]
    path = tmp_path/'heart.ttf'; f.save(path)
    saved = TTFont(path)
    font = hb.Font(hb.Face(path.read_bytes()))
    def shape(s):
        b = hb.Buffer(); b.add_str(s); b.guess_segment_properties(); hb.shape(font,b)
        return [g.codepoint for g in b.glyph_infos]
    assert shape('\u2764') == [0]
    assert shape('\u2764\ufe0f') == [saved.getGlyphID(heart)]
    assert shape('\u2764\ufe0f\u200d\U0001F525') == [saved.getGlyphID('heart_on_fire')]
