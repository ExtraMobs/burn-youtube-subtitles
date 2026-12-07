# YouTube caption font categories

These unmodified TTF files implement the semantic caption families declared by
Cobalt's tagged `fonts.xml`:

https://cobalt.googlesource.com/cobalt/+/refs/tags/24.lts.20/cobalt/content/fonts/config/common/fonts.xml

| JSON3 `fsFontStyle` | Family | File |
| --- | --- | --- |
| 1 | serif monospace | `CutiveMono-Regular.ttf` |
| 2 | proportional serif | `NotoSerif.ttf` / `NotoSerif-Italic.ttf` |
| 3 | sans-serif monospace | `DroidSansMono.ttf` |
| 4 or absent | proportional sans-serif | Roboto in `../roboto/` |
| 5 | casual | `ComingSoon-Regular.ttf` |
| 6 | cursive | `DancingScript.ttf` |
| 7 | small capitals | `CarroisGothicSC-Regular.ttf` |

Carrois Gothic SC, Cutive Mono, Dancing Script, Noto Serif, and Coming Soon
come from the official `google/fonts` repository. Droid Sans Mono comes from
the official Android `platform_frameworks_base` repository. The matching OFL
or Apache license texts and Cobalt's attribution list are stored beside the
fonts. Faces without a separate bold or italic file use FreeType synthesis,
as Cobalt also permits when a matching face is unavailable.

SHA-256:

- `CarroisGothicSC-Regular.ttf`: `3dfc5fe797ab3e04327287d9dbae313847623670417e850d39e24662071f1c98`
- `ComingSoon-Regular.ttf`: `cf81388f587ff6122de1a705d1070b8f00abccdba66108509908b5d10715068c`
- `CutiveMono-Regular.ttf`: `96a36a00079058684982f61ee334323f8b501d7b68dcecd6049a4f9177e3a62c`
- `DancingScript.ttf`: `21808625578fe8d8cd10cb684be546dca077b27cd03a53a2f1ec11dc743c924c`
- `DroidSansMono.ttf`: `db19a1fdaba41cc4a2fec0330e5c15e71c6dd68a3ef074f4f28268828b45c862`
- `NotoSerif-Italic.ttf`: `e87acbc6c0efd0d9a20d6a8cbbda2b266c14be3a3a6f5af8ec9d7b2460570ad1`
- `NotoSerif.ttf`: `4d8e6761424656867019081a1a01336f3cb086982682698714054fc33f782713`

These category faces are distinct from `../noto_sans/`, which is not a JSON3
category — it is the per-glyph fallback the renderer reaches for when the
selected category font (or Roboto) is missing a character.
