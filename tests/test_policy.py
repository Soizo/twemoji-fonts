import uharfbuzz as hb
from fonts import (
    ASCII,
    KEYCAP_BASES,
    Policy,
    emoji_sequences,
    glyph_stream,
    patch,
    properties,
    qualified,
    shape,
    variation_bases,
    variation_table,
)
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from nanoemoji.glyph import glyph_name


def fixture_font():
    codepoints = [
        0x20,
        *KEYCAP_BASES,
        0x200D,
        0x20E3,
        0xFE0F,
        0xE50A,
        0x1F600,
        0x2764,
        0x1F525,
        0x41,
    ]
    order = ['.notdef', *[glyph_name(cp) for cp in codepoints], 'keycap', 'heart_on_fire']
    builder = FontBuilder(1024, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({cp: glyph_name(cp) for cp in codepoints})
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in order})
    builder.setupHorizontalMetrics({name: (1024, 0) for name in order})
    builder.setupHorizontalHeader(ascent=950, descent=-74)
    builder.setupNameTable({'familyName': 'Test', 'styleName': 'Regular'})
    builder.setupOS2()
    builder.setupPost()
    return builder.font


def saved_font(font, path):
    font.save(path)
    return TTFont(path), hb.Font(hb.Face(path.read_bytes()))


def test_filter_and_variants():
    font = fixture_font()
    policy = Policy(
        allowed={0x200D, 0x20E3, 0xFE0F, 0xE50A, 0x1F600},
        text_presentation=set(),
        uvs_bases=set(KEYCAP_BASES),
        assets={(0x31, 0x20E3): ((0x31, 0x20E3), 'keycap')},
        sequences=[(0x31, 0xFE0F, 0x20E3)],
    )
    patch(font, policy)
    assert set(font.getBestCmap()) == policy.allowed
    assert not (set(font.getBestCmap()) & ASCII)
    variations = variation_table(font)
    assert {cp for cp, _ in variations.uvsDict[0xFE0F]} == set(KEYCAP_BASES)


def test_unicode_allowlist():
    text = (
        '0030..0039 ; Emoji # digits\n'
        '200D ; Emoji_Component\n'
        '2764 ; Emoji\n'
        '1F3FB ; Emoji_Component\n'
        '1F600 ; Emoji\n'
        '1F600 ; Emoji_Presentation\n'
        '0041 ; Other'
    )
    allowed, text_presentation = properties(text)
    assert allowed == {0x200D, 0x2764, 0x1F3FB, 0x1F600, 0xE50A}
    assert text_presentation == {0x2764}
    assert 0x1F600 not in text_presentation
    assert 0x1F3FB not in text_presentation


def test_sequence_parser():
    assert emoji_sequences(
        '0031 FE0F 20E3 ; fully-qualified # keycap\n1F3FB ; component # skin'
    ) == [(0x31, 0xFE0F, 0x20E3)]


def test_variation_parser():
    text = (
        '0023 FE0E  ; text style;  # NUMBER SIGN\n'
        '0023 FE0F  ; emoji style; # NUMBER SIGN\n'
        '2764 FE0F  ; emoji style; # HEAVY BLACK HEART\n'
    )
    assert variation_bases(text) == {0x23, 0x2764}


def test_qualified_sequences():
    assert qualified((0x2764, 0xFE0F), {0x2764})
    assert qualified((0x1F468, 0x200D, 0x2764, 0xFE0F), {0x2764})
    assert not qualified((0x2764,), {0x2764})
    assert not qualified((0x2764, 0x200D, 0x1F525), {0x2764})


def test_glyph_stream_consumes_selector():
    cmap = {0x2764: 'g_2764', 0x200D: 'g_200d', 0x1F525: 'g_1f525', 0xFE0F: 'fe0f'}
    expected = ('g_2764', 'g_200d', 'g_1f525')
    assert glyph_stream((0x2764, 0xFE0F, 0x200D, 0x1F525), cmap, {0x2764}) == expected
    assert glyph_stream((0x2764, 0x200D, 0x1F525), cmap, {0x2764}) == expected


def test_serialized_keycap_shaping(tmp_path):
    font = fixture_font()
    policy = Policy(
        allowed={0x200D, 0x20E3, 0xFE0F, 0xE50A, 0x1F600},
        text_presentation=set(),
        uvs_bases=set(KEYCAP_BASES),
        assets={(0x31, 0x20E3): ((0x31, 0x20E3), 'keycap')},
        sequences=[(0x31, 0xFE0F, 0x20E3)],
    )
    patch(font, policy)
    saved, hb_font = saved_font(font, tmp_path / 'test.ttf')
    assert not (set(saved.getBestCmap()) & ASCII)
    assert shape(hb_font, '1') == [0]
    assert shape(hb_font, '1\ufe0f\u20e3') == [saved.getGlyphID('keycap')]


def test_text_presentation_requires_selector(tmp_path):
    font = fixture_font()
    heart = glyph_name(0x2764)
    policy = Policy(
        allowed={0x200D, 0x20E3, 0xFE0F, 0xE50A, 0x1F525, 0x2764},
        text_presentation={0x2764},
        uvs_bases={0x2764},
        assets={
            (0x2764,): ((0x2764,), heart),
            (0x2764, 0x200D, 0x1F525): (
                (0x2764, 0xFE0F, 0x200D, 0x1F525),
                'heart_on_fire',
            ),
        },
        sequences=[
            (0x2764,),
            (0x2764, 0xFE0F),
            (0x2764, 0xFE0F, 0x200D, 0x1F525),
            (0x2764, 0x200D, 0x1F525),
        ],
    )
    patch(font, policy)
    assert 0x2764 not in font.getBestCmap()
    assert (0x2764, heart) in variation_table(font).uvsDict[0xFE0F]
    saved, hb_font = saved_font(font, tmp_path / 'heart.ttf')
    assert shape(hb_font, '\u2764') == [0]
    assert shape(hb_font, '\u2764\ufe0f') == [saved.getGlyphID(heart)]
    assert shape(hb_font, '\u2764\ufe0f\u200d\U0001F525') == [
        saved.getGlyphID('heart_on_fire')
    ]
