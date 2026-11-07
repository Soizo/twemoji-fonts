"""Character policy, sequence shaping, and format-independent validation."""
from io import BytesIO
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from nanoemoji.glyph import glyph_name
import uharfbuzz as hb

ASCII = set(range(128))
KEYCAP_BASES = [ord(c) for c in '#*0123456789']
PRIVATE = {0xE50A}

def properties(text):
    allowed = set()
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if not line:
            continue
        span, prop = map(str.strip, line.split(';'))
        if prop not in ('Emoji', 'Emoji_Component'):
            continue
        a, _, b = span.partition('..')
        allowed.update(range(int(a, 16), int(b or a, 16)+1))
    return (allowed | PRIVATE) - ASCII

def emoji_sequences(text):
    result = []
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if line:
            seq, status = map(str.strip, line.split(';'))
            if status != 'component':
                result.append(tuple(int(c, 16) for c in seq.split()))
    return result

def normalized(seq):
    return tuple(cp for cp in seq if cp != 0xFE0F)

def asset_map(paths):
    mapping = {}
    for path in paths:
        seq = tuple(int(c, 16) for c in path.stem.split('-'))
        key = normalized(seq)
        if key in mapping:
            raise ValueError(f'Ambiguous normalized asset: {path}')
        mapping[key] = (seq, glyph_name(seq))
    return mapping

def patch(font, allowed, assets, sequences):
    before = font.getBestCmap().copy()
    glyphs = set(font.getGlyphOrder())
    # Build both upstream filename sequences and Unicode-qualified variants.
    rules = {}
    for raw, target in assets.values():
        if len(raw) > 1:
            rules[raw] = target
    for seq in sequences:
        record = assets.get(normalized(seq))
        if record and len(seq) > 1:
            rules[seq] = record[1]
    lines = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'feature ccmp {']
    for seq, target in sorted(rules.items(), key=lambda x: (-len(x[0]), x[0])):
        names = [before.get(cp, glyph_name(cp)) for cp in seq]
        if target not in glyphs or any(n not in glyphs for n in names):
            raise ValueError(f'Missing sequence glyphs: {seq}')
        lines.append('sub ' + ' '.join(names) + ' by ' + target + ';')
    lines.append('} ccmp;')
    addOpenTypeFeaturesFromString(font, '\n'.join(lines))
    # Non-default UVS entries retain sequence access without plain ASCII coverage.
    variation = CmapSubtable.newSubtable(14)
    variation.platformID = 0; variation.platEncID = 5; variation.language = 0
    variation.cmap = {}
    variation.uvsDict = {0xFE0F: [(cp, before[cp]) for cp in KEYCAP_BASES]}
    font['cmap'].tables = [t for t in font['cmap'].tables if t.format != 14]
    for table in font['cmap'].tables:
        if table.isUnicode():
            table.cmap = {cp: name for cp, name in table.cmap.items() if cp in allowed}
    font['cmap'].tables.append(variation)
    font['OS/2'].recalcUnicodeRanges(font)
    font['OS/2'].recalcCodePageRanges(font)
    font['OS/2'].usFirstCharIndex = min(font.getBestCmap())
    font['OS/2'].usLastCharIndex = min(max(font.getBestCmap()), 0xFFFF)
    for nameid, value in {
        0: 'Twemoji graphics: Twitter, Inc. and contributors; CC BY 4.0.',
        13: 'Graphics derived from jdecked/twemoji, CC BY 4.0. Modified character maps and shaping rules.',
        14: 'https://creativecommons.org/licenses/by/4.0/'
    }.items():
        font['name'].setName(value, nameid, 3, 1, 0x409)
    font.recalcTimestamp = False
    return sorted(set(before) - set(font.getBestCmap()))

def validate_metrics(font):
    """Guard original Twemoji geometry, including actual colored outlines."""
    assert font['head'].unitsPerEm == 1024, 'Original UPEM changed'
    assert (font['hhea'].ascent, font['hhea'].descent, font['hhea'].lineGap) == (950, -250, 0), 'Original line metrics changed'
    os2 = font['OS/2']
    assert (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap,
            os2.usWinAscent, os2.usWinDescent) == (950, -250, 0, 950, 250), 'Original OS/2 metrics changed'
    name = font.getBestCmap()[0x1F600]
    assert font['hmtx'][name][0] == 1275, 'Original emoji advance changed'
    glyphs = font.getGlyphSet()
    bounds = []
    for layer in font['COLR'].ColorLayers[name]:
        pen = BoundsPen(glyphs)
        glyphs[layer.name].draw(pen)
        if pen.bounds:
            bounds.append(pen.bounds)
    box = (min(b[0] for b in bounds), min(b[1] for b in bounds),
           max(b[2] for b in bounds), max(b[3] for b in bounds))
    expected = (37.5, -250, 1237.5, 950)
    assert all(abs(a-b) <= 1 for a,b in zip(box, expected)), f'Original visible emoji size changed: {box}'
    return {'units_per_em': 1024, 'advance': 1275, 'ascent': 950,
            'descent': -250, 'grinning_face_bounds': list(box)}

def validate(path, allowed, assets, sequences):
    f = TTFont(path)
    metrics = validate_metrics(f)
    cmap = f.getBestCmap()
    assert set(cmap) <= allowed
    assert not (set(cmap) & ASCII)
    assert 0xE50A in cmap, 'Shibuya 109 missing'
    for t in f['cmap'].tables:
        if t.format != 14 and t.isUnicode():
            assert not (set(t.cmap) & ASCII)
    uvs = next(t for t in f['cmap'].tables if t.format == 14)
    assert {cp for cp, name in uvs.uvsDict[0xFE0F]} == set(KEYCAP_BASES)
    assert f['COLR'].version == 0 and 'CPAL' in f
    assert all(f['COLR'].ColorLayers.get(target) for _, target in assets.values()), 'Missing color artwork'
    if path.suffix == '.otf':
        assert f.sfntVersion == 'OTTO' and 'CFF ' in f and 'glyf' not in f
    elif path.suffix == '.ttf':
        assert 'glyf' in f and 'CFF ' not in f
    else:
        assert f.flavor == path.suffix[1:]
    # HarfBuzz takes an unwrapped sfnt, including when verifying WOFF/WOFF2.
    f.flavor = None
    buf = BytesIO(); f.save(buf)
    hbfont = hb.Font(hb.Face(buf.getvalue()))
    def shape(seq):
        b = hb.Buffer(); b.add_codepoints(list(seq)); b.guess_segment_properties()
        hb.shape(hbfont, b)
        return [g.codepoint for g in b.glyph_infos]
    for cp in [0x20, *KEYCAP_BASES]:
        assert shape((cp,)) == [0], f'Plain character still covered: {cp:X}'
    checks = set(sequences) | {seq for seq, _ in assets.values()}
    tested = 0
    legacy_keycaps_skipped = 0
    for seq in sorted(checks):
        if seq[0] in KEYCAP_BASES and 0xFE0F not in seq:
            legacy_keycaps_skipped += 1
            continue
        record = assets.get(normalized(seq))
        if record is None:
            raise AssertionError(f'Upstream lacks Unicode emoji: {seq}')
        expected = f.getGlyphID(record[1])
        actual = shape(seq)
        assert actual == [expected], f'{path.name}: {seq}: {actual} != {[expected]}'
        tested += 1
    return {'file': path.name, 'character_mappings': len(cmap), 'sequences_verified': tested, 'legacy_keycaps_unsupported': legacy_keycaps_skipped, 'metrics': metrics}
