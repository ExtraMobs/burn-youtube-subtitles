# Noto Sans — glyph-coverage fallback

`NotoSans-Regular.ttf` and `NotoSans-Italic.ttf` are the unmodified variable
fonts from the official `google/fonts` repository:

https://github.com/google/fonts/tree/main/ofl/notosans

They are only used as a per-character fallback when the primary caption font
(Roboto, or a JSON3 category font from `../youtube_fonts/`) lacks a glyph —
see `PygameCaptionRenderer._split_by_glyph_coverage` in
`src/pygame_renderer.py`. This mirrors what a real browser does when its
declared `font-family` stack runs out of fonts that have the glyph: it falls
through to whatever the operating system can supply. Noto Sans was chosen
because it targets exactly that role ("no tofu"), and because it can be
redistributed under the OFL, unlike the proprietary system fonts (Arial,
Helvetica) a browser actually falls back to.

`NotoSansSymbols-Regular.ttf` and `NotoSansSymbols2-Regular.ttf` extend that
fallback into a chain (Noto Sans → Symbols → Symbols 2) for characters the
text face does not cover — music notes (♪ ♫), hearts (♥), stars (★), arrows
(→) and similar symbols common in captions. They are the unmodified hinted
fonts from the official `notofonts` repository:

https://github.com/notofonts/notofonts.github.io/tree/main/fonts/NotoSansSymbols
https://github.com/notofonts/notofonts.github.io/tree/main/fonts/NotoSansSymbols2

`NotoSansCanadianAboriginal-Regular.ttf` is the last link of the chain and
covers UCAS syllabics (e.g. ᗡ U+15E1) used decoratively in stylized captions:

https://github.com/notofonts/notofonts.github.io/tree/main/fonts/NotoSansCanadianAboriginal

All are redistributed under the same OFL (`OFL.txt`). Characters no font in
the chain covers (emoji, CJK) still render `.notdef` with a logged warning.

Bold is synthesized with FreeType (`STYLE_STRONG`), the same approach this
project already uses for the JSON3 category fonts that ship a single weight —
no separate bold instance is bundled. Both files are variable fonts (`wght`,
`wdth` axes); FreeType renders them at their default named instance (Regular
weight, 100% width) since this project does not set explicit variation
coordinates.

SHA-256:

- `NotoSans-Regular.ttf`: `bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d`
- `NotoSans-Italic.ttf`: `58e6e0ebd1931b29a365aa2d3e2ee9a9e831a3af7cf3ad1462d4e72154f0b291`
- `NotoSansSymbols-Regular.ttf`: `d0e98e9a2c046594c5021437273943be7e79e0fd980fde125279e22302212595`
- `NotoSansSymbols2-Regular.ttf`: `c4a0a80f0041ce4be81e2478faad22776d23edb98ae3f0d19bd37044820ecf9d`
- `NotoSansCanadianAboriginal-Regular.ttf`: `6f489ba696faff1d96f8ace395c0d22fe3b82621f69bf50b337112fb47ff1f17`
