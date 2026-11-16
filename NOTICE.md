# Attribution and modifications

Twemoji graphics are by Twitter, Inc. and other contributors, distributed under
Creative Commons Attribution 4.0 International (CC-BY-4.0).
Community source: https://github.com/jdecked/twemoji
License: https://creativecommons.org/licenses/by/4.0/

This project builds community-maintained SVG artwork into COLR/CPAL fonts.
Modifications: removed ordinary ASCII character mappings (including space,
0–9, #, *); removed direct mappings for characters whose default presentation
is text (such as U+2764), which are instead mapped only with U+FE0F according
to Unicode's emoji-variation-sequences.txt; retained emoji sequence components
and Shibuya 109 (U+E50A); added non-default emoji variation mappings for keycaps
and qualified Unicode sequence substitutions. The artwork itself is unchanged.

Release bundles contain the original upstream LICENSE-GRAPHICS and MIT license,
a build manifest identifying the exact source commit, and SHA-256 checksums.
Build scripts are original project code and are currently UNLICENSED.
