"""Character policy, sequence shaping, and format-independent validation."""
from dataclasses import dataclass
from io import BytesIO

import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from nanoemoji.glyph import glyph_name
from PIL import Image

ASCII = set(range(128))
KEYCAP_BASES = [ord(c) for c in '#*0123456789']
PRIVATE = {0xE50A}
VARIATION_SELECTOR_16 = 0xFE0F


@dataclass(frozen=True)
class Policy:
    allowed: set
    text_presentation: set
    uvs_bases: set
    assets: dict
    sequences: list


def records(text):
    """Yield (field, value) from semicolon-delimited Unicode data files."""
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            field, value = map(str.strip, line.split(';', 1))
            yield field, value.rstrip(';').strip()


def parse_properties(text, wanted):
    """Map each property in `wanted` to the code points that carry it."""
    result = {prop: set() for prop in wanted}
    for span, prop in records(text):
        if prop in result:
            first, _, last = span.partition('..')
            result[prop].update(range(int(first, 16), int(last or first, 16) + 1))
    return result


def properties(text):
    """Return allowed mappings and emoji that default to text presentation.

    Characters with the Emoji property but neither Emoji_Presentation nor
    Emoji_Component are text by default. They need U+FE0F to select the emoji
    presentation, so a bare character must not claim a mapping.
    """
    data = parse_properties(text, {'Emoji', 'Emoji_Component', 'Emoji_Presentation'})
    emoji, components = data['Emoji'], data['Emoji_Component']
    allowed = (emoji | components | PRIVATE) - ASCII
    text_presentation = (emoji - components - data['Emoji_Presentation'] - PRIVATE) - ASCII
    return allowed, text_presentation


def sequence_records(text):
    """Yield (code point tuple, status or style) from sequence data files."""
    for span, status in records(text):
        yield tuple(int(cp, 16) for cp in span.split()), status


def emoji_sequences(text):
    return [seq for seq, status in sequence_records(text) if status != 'component']


def variation_bases(text):
    """Base characters with an official emoji-style variation sequence."""
    return {
        seq[0]
        for seq, style in sequence_records(text)
        if style == 'emoji style' and seq[1:] == (VARIATION_SELECTOR_16,)
    }


def normalized(seq):
    return tuple(cp for cp in seq if cp != VARIATION_SELECTOR_16)


def qualified(seq, text_presentation):
    """True when every text-presentation character carries U+FE0F."""
    return all(
        cp not in text_presentation
        or (index + 1 < len(seq) and seq[index + 1] == VARIATION_SELECTOR_16)
        for index, cp in enumerate(seq)
    )


def glyph_stream(seq, cmap, uvs_bases):
    """Map characters to glyph names, consuming U+FE0F where cmap format 14 does."""
    glyphs = []
    index = 0
    while index < len(seq):
        cp = seq[index]
        glyphs.append(cmap.get(cp, glyph_name(cp)))
        if cp in uvs_bases and index + 1 < len(seq) and seq[index + 1] == VARIATION_SELECTOR_16:
            index += 2
        else:
            index += 1
    return tuple(glyphs)


def asset_records(paths):
    for path in paths:
        sequence = tuple(int(part, 16) for part in path.stem.split('-'))
        yield path, sequence, glyph_name(sequence)


def sequence_map(entries):
    mapping = {}
    for path, sequence, name in entries:
        key = normalized(sequence)
        if key in mapping:
            raise ValueError(f'Ambiguous normalized asset: {path}')
        mapping[key] = (sequence, name)
    return mapping


def shape(font, text):
    buffer = hb.Buffer()
    if isinstance(text, str):
        buffer.add_str(text)
    else:
        buffer.add_codepoints(list(text))
    buffer.guess_segment_properties()
    hb.shape(font, buffer)
    return [glyph.codepoint for glyph in buffer.glyph_infos]


def variation_table(font):
    table = next((table for table in font['cmap'].tables if table.format == 14), None)
    assert table is not None, 'Missing cmap format 14'
    return table


def sfnt_bytes(font):
    font.flavor = None
    buffer = BytesIO()
    font.save(buffer)
    return buffer.getvalue()


def patch(font, policy):
    allowed = policy.allowed
    text_presentation = policy.text_presentation
    uvs_bases = policy.uvs_bases
    assets = policy.assets
    sequences = policy.sequences
    before = font.getBestCmap().copy()
    glyphs = set(font.getGlyphOrder())
    assert set(uvs_bases) <= set(before), 'Missing base glyph for a variation sequence'
    rules = {}

    def add_rule(seq, target):
        stream = glyph_stream(seq, before, uvs_bases)
        if len(stream) < 2:
            return
        if target not in glyphs or any(name not in glyphs for name in stream):
            raise ValueError(f'Missing sequence glyphs: {seq}')
        if rules.setdefault(stream, target) != target:
            raise ValueError(f'Conflicting sequence targets: {seq}')

    for sequence, target in assets.values():
        add_rule(sequence, target)
    for sequence in sequences:
        record = assets.get(normalized(sequence))
        if record:
            add_rule(sequence, record[1])

    lines = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'feature ccmp {']
    for stream, target in sorted(rules.items(), key=lambda item: (-len(item[0]), item[0])):
        lines.append('sub ' + ' '.join(stream) + ' by ' + target + ';')
    lines.append('} ccmp;')
    addOpenTypeFeaturesFromString(font, '\n'.join(lines))

    variation = CmapSubtable.newSubtable(14)
    variation.platformID = 0
    variation.platEncID = 5
    variation.language = 0
    variation.cmap = {}
    variation.uvsDict = {
        VARIATION_SELECTOR_16: sorted((cp, before[cp]) for cp in uvs_bases)
    }
    font['cmap'].tables = [table for table in font['cmap'].tables if table.format != 14]
    for table in font['cmap'].tables:
        if table.isUnicode():
            table.cmap = {
                cp: name
                for cp, name in table.cmap.items()
                if cp in allowed and cp not in text_presentation
            }
    font['cmap'].tables.append(variation)

    font['OS/2'].recalcUnicodeRanges(font)
    font['OS/2'].recalcCodePageRanges(font)
    mapped = font.getBestCmap()
    font['OS/2'].usFirstCharIndex = min(mapped)
    font['OS/2'].usLastCharIndex = min(max(mapped), 0xFFFF)
    for name_id, value in {
        0: 'Twemoji graphics: Twitter, Inc. and contributors; CC BY 4.0.',
        13: (
            'Graphics derived from jdecked/twemoji, CC BY 4.0. '
            'Modified character maps and shaping rules.'
        ),
        14: 'https://creativecommons.org/licenses/by/4.0/',
    }.items():
        font['name'].setName(value, name_id, 3, 1, 0x409)
    font.recalcTimestamp = False
    return sorted(set(before) - set(font.getBestCmap()))


def visible_bounds(font, name):
    """Visible artwork bounds of a color glyph and the tolerance they allow."""
    glyphs = font.getGlyphSet()
    if 'COLR' in font:
        bounds = []
        for layer in font['COLR'].ColorLayers[name]:
            pen = BoundsPen(glyphs)
            glyphs[layer.name].draw(pen)
            if pen.bounds:
                bounds.append(pen.bounds)
        return (
            min(bound[0] for bound in bounds),
            min(bound[1] for bound in bounds),
            max(bound[2] for bound in bounds),
            max(bound[3] for bound in bounds),
        ), 1
    # A bitmap build recovers the bounds from the PNG's alpha channel.
    # CoreText anchors the image on the glyph's outline box, so the origin
    # offsets must bring it back onto the advance box: from the origin to the
    # advance, from the descent line to the ascent line (see sbix.py).
    strike = next(iter(font['sbix'].strikes.values()))
    glyph = strike.glyphs[name]
    unit = font['head'].unitsPerEm / strike.ppem
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    left = pen.bounds[0] + glyph.originOffsetX * unit
    bottom = pen.bounds[1] + glyph.originOffsetY * unit
    # Offsets are whole strike pixels, so a correct build lands within half
    # a pixel of the box edges.
    assert abs(left) <= unit / 2 and abs(bottom - font['hhea'].descent) <= unit / 2, (
        'Bitmap artwork must fill the advance box'
    )
    image = Image.open(BytesIO(glyph.imageData)).convert('RGBA')
    box = image.getchannel('A').getbbox()
    return (
        left + box[0] * unit,
        bottom + (image.height - box[3]) * unit,
        left + box[2] * unit,
        bottom + (image.height - box[1]) * unit,
    ), unit


def validate_metrics(font):
    """Guard original Twemoji geometry, including actual colored outlines."""
    assert font['head'].unitsPerEm == 1024, 'Original UPEM changed'
    hhea = font['hhea']
    assert (hhea.ascent, hhea.descent, hhea.lineGap) == (
        950,
        -250,
        0,
    ), 'Original line metrics changed'
    os2 = font['OS/2']
    assert (
        os2.sTypoAscender,
        os2.sTypoDescender,
        os2.sTypoLineGap,
        os2.usWinAscent,
        os2.usWinDescent,
    ) == (950, -250, 0, 950, 250), 'Original OS/2 metrics changed'
    name = font.getBestCmap()[0x1F600]
    assert font['hmtx'][name][0] == 1275, 'Original emoji advance changed'
    box, tolerance = visible_bounds(font, name)
    expected = (37.5, -250, 1237.5, 950)
    assert all(
        abs(actual - wanted) <= tolerance for actual, wanted in zip(box, expected)
    ), f'Original visible emoji size changed: {box}'
    return {
        'units_per_em': 1024,
        'advance': 1275,
        'ascent': 950,
        'descent': -250,
        'grinning_face_bounds': list(box),
    }


def validate(path, policy, color=True):
    allowed = policy.allowed
    text_presentation = policy.text_presentation
    uvs_bases = policy.uvs_bases
    assets = policy.assets
    sequences = policy.sequences
    font = TTFont(path)
    metrics = validate_metrics(font)
    cmap = font.getBestCmap()
    assert set(cmap) <= allowed
    assert not (set(cmap) & text_presentation), 'Bare text-presentation emoji still mapped'
    assert 0xE50A in cmap, 'Shibuya 109 missing'
    for table in font['cmap'].tables:
        if table.format != 14 and table.isUnicode():
            assert not (set(table.cmap) & ASCII)
            assert not (set(table.cmap) & text_presentation)
    uvs = variation_table(font)
    assert {cp for cp, _ in uvs.uvsDict[VARIATION_SELECTOR_16]} == set(uvs_bases)
    if color:
        assert font['COLR'].version == 0 and 'CPAL' in font
        assert all(
            font['COLR'].ColorLayers.get(target) for _, target in assets.values()
        ), 'Missing color artwork'
    else:
        assert 'sbix' in font and 'COLR' not in font, 'Expected a bitmap-only build'
        bitmap = next(iter(font['sbix'].strikes.values()))
        assert all(
            bitmap.glyphs[target].imageData for _, target in assets.values()
        ), 'Missing bitmap artwork'
    if path.suffix == '.otf':
        assert font.sfntVersion == 'OTTO' and 'CFF ' in font and 'glyf' not in font
    else:
        assert path.suffix == '.ttf' and 'glyf' in font and 'CFF ' not in font

    hb_font = hb.Font(hb.Face(sfnt_bytes(font)))
    for cp in [0x20, *KEYCAP_BASES, *sorted(text_presentation)]:
        assert shape(hb_font, (cp,)) == [0], f'Plain character still covered: {cp:X}'

    checks = set(sequences) | {sequence for sequence, _ in assets.values()}
    tested = 0
    legacy_keycaps_skipped = 0
    text_presentation_skipped = 0
    for sequence in sorted(checks):
        if sequence[0] in KEYCAP_BASES and VARIATION_SELECTOR_16 not in sequence:
            legacy_keycaps_skipped += 1
            continue
        if not qualified(sequence, text_presentation):
            text_presentation_skipped += 1
            continue
        record = assets.get(normalized(sequence))
        if record is None:
            raise AssertionError(f'Upstream lacks Unicode emoji: {sequence}')
        expected = font.getGlyphID(record[1])
        actual = shape(hb_font, sequence)
        assert actual == [expected], f'{path.name}: {sequence}: {actual} != {[expected]}'
        tested += 1

    return {
        'file': path.name,
        'character_mappings': len(cmap),
        'sequences_verified': tested,
        'legacy_keycaps_unsupported': legacy_keycaps_skipped,
        'text_presentation_sequences_unsupported': text_presentation_skipped,
        'metrics': metrics,
    }


def validate_container(path, reference_path, report):
    font = TTFont(path)
    reference = TTFont(reference_path)
    assert font.flavor == path.suffix[1:]
    tags = set(font.keys())
    assert tags == set(reference.keys()), 'Table set differs from TTF'
    for tag in sorted(tags):
        if tag not in ('GlyphOrder', 'head'):
            assert font.getTableData(tag) == reference.getTableData(tag), (
                f'{path.name}: {tag} differs from TTF'
            )
    return {**report, 'file': path.name, 'metrics': validate_metrics(font)}
