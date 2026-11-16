# twemoji-fonts

Weekly automated TTF, OTF, WOFF and WOFF2 builds of community Twemoji with clean character mappings.

Fonts are built from the latest stable release of [jdecked/twemoji](https://github.com/jdecked/twemoji),
the community-maintained fork, rather than X's repository.
The font family is **Twemoji Clean**, allowing it to coexist with the original font.

## Table of Contents

- [Install](#install)
- [Usage](#usage)
- [Font size and alignment](#font-size-and-alignment)
- [Character policy](#character-policy)
- [Automatic updates](#automatic-updates)
- [Credits](#credits)
- [Contributing](#contributing)
- [License](#license)

## Install

Download individual fonts or the complete ZIP from [Releases](https://github.com/soizo/twemoji-fonts/releases/latest).

```text
System use: Download TwemojiClean.ttf or TwemojiClean.otf, double-click, and install.
Web use: Download TwemojiClean.woff2 and place it in your website's fonts directory.
```

TTF uses TrueType outlines; OTF uses CFF outlines. WOFF and WOFF2 are web containers for the TTF font.
All four formats use COLRv0/CPAL color layers and require an application that supports the corresponding color font format.
Install either TTF or OTF. Applications already running may need to be restarted.

## Usage

```css
@font-face {
  font-family: "Twemoji Clean";
  src: url("fonts/TwemojiClean.woff2") format("woff2"),
       url("fonts/TwemojiClean.woff") format("woff");
}
body {
  font-family: system-ui, "Twemoji Clean", sans-serif;
}
.emoji {
  font-family: "Twemoji Clean", system-ui, sans-serif;
}
```

The system may prefer its own emoji font. Apply `.emoji` to text where you want to use Twemoji explicitly.

### Local builds

Requires Python 3.13, Git, and an internet connection:

```sh
python3.13 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python scripts/upstream.py
python scripts/build.py
python -m pytest
```

Outputs are written to `dist/` and `TwemojiClean.zip`. `plan.json` pins the upstream version and commit;
`dist/manifest.json` records provenance, dependency versions, and verification results.

## Font size and alignment

The original Twemoji metrics are preserved: 1024 units per em, 1275-unit emoji advance,
950-unit ascent, and 250-unit descent. Visible emoji size, spacing, and baseline alignment
are checked during every build.

## Character policy

- Ordinary spaces, digits `0–9`, `#`, and `*` have no direct character mappings.
- Characters that default to text presentation, such as `❤` (U+2764), also have no direct mappings.
  They are mapped only with U+FE0F (`❤️`), so the bare character falls back to the system text font.
- Non-default emoji variation mappings in cmap format 14 follow Unicode's `emoji-variation-sequences.txt`.
  They preserve all 12 standard keycap sequences, such as `1️⃣`, and the qualified emoji form of every
  text-presentation character.
- Sequences that omit a required U+FE0F, such as the legacy keycap `1⃣`, are not guaranteed to work.
- Emoji and their required joiners, tag characters, and variation selectors are retained.
- The legacy SoftBank Shibuya 109 emoji, U+E50A, is retained.
- Other direct mappings are limited to characters with the Unicode Emoji or Emoji_Component property.

Character mappings are removed rather than replaced with blank glyphs. Internal glyphs may remain for use in sequences.
Font selection and fallback depend on the application. This approach has been verified with macOS CoreText;
other engines require application-specific verification.

## Automatic updates

The workflow checks stable upstream releases every Monday at 02:23 UTC (10:23 Asia/Shanghai).
It can also be run manually from Actions.
Builds are skipped when the upstream commit, build scripts, dependencies, and workflow are unchanged.
Changes trigger a new build and release containing all four font formats, a complete ZIP, checksums, and a provenance manifest.
No server or personal access token is required.

Before publishing, the workflow checks glyph shaping for the Unicode emoji test sequences
(excluding sequences that omit a required U+FE0F, as described above) and upstream artwork.
It also checks that ordinary character mappings and bare text-presentation mappings are absent
and verifies all four file formats, including the decompressed web fonts.
Failed builds are not published; errors are available in the Actions logs.

## Credits

Artwork comes from [jdecked/twemoji](https://github.com/jdecked/twemoji).
Fonts are built with [googlefonts/nanoemoji](https://github.com/googlefonts/nanoemoji), FontTools, and HarfBuzz.
See [NOTICE.md](NOTICE.md) for attribution and modification details.

## Contributing

Report problems through this repository's [Issues](https://github.com/soizo/twemoji-fonts/issues).
This is a personal automated build repository; a policy for accepting external pull requests has not been established.

## License

Twemoji artwork is owned by Twitter, Inc. and contributors and is licensed under **CC-BY-4.0**.
Upstream code is licensed under MIT. Release bundles include the original upstream license texts.
Original build code in this repository is owned by the repository owner and is currently **UNLICENSED**.
See [NOTICE.md](NOTICE.md).
