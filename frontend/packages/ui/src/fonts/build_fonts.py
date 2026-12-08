"""Rebuild the self-hosted font subsets of the front (not run by the build).

Usage: python build_fonts.py <directory holding NotoSerif.ttf and SourceSans3.ttf>
Needs fonttools and brotli. Sources: github.com/google/fonts, ofl/notoserif and ofl/sourcesans3.

The OFL reserves the name "Source" for unmodified versions, so the subsets are renamed.
Combining marks are in both subsets: a Lingala tone must come from the same file as its base letter.
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

MARKS = "U+0300-036F"
RANGES = {
    "latin": f"U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,{MARKS},"
    "U+2000-206F,U+20AC,U+2122,U+2190-2193,U+2212",
    "ext": f"U+0100-02BA,{MARKS},U+1E00-1EFF",
}
FACES = {
    "titre": ("NotoSerif.ttf", "Registre Titre", {"wdth": 100}),
    "texte": ("SourceSans3.ttf", "Registre Texte", {}),
}
WEIGHTS = {400: "Regular", 600: "SemiBold"}


def rename(font: TTFont, family: str, style: str) -> None:
    names = {1: family, 2: style, 4: f"{family} {style}", 6: f"{family}-{style}".replace(" ", "")}
    table = font["name"]
    table.names = [r for r in table.names if r.nameID not in (*names, 3, 16, 17, 21, 22, 25)]
    for name_id, value in names.items():
        table.setName(value, name_id, 3, 1, 0x409)


def main(sources: Path) -> None:
    target = Path(__file__).parent
    for slug, (source, family, axes) in FACES.items():
        for weight, style in WEIGHTS.items():
            for range_name, unicodes in RANGES.items():
                font = TTFont(sources / source)
                font = instancer.instantiateVariableFont(font, {**axes, "wght": weight})
                options = subset.Options(layout_features="*", flavor="woff2")
                subsetter = subset.Subsetter(options)
                subsetter.populate(unicodes=subset.parse_unicodes(unicodes))
                subsetter.subset(font)
                rename(font, family, style)
                font.flavor = "woff2"
                font.save(target / f"{slug}-{weight}-{range_name}.woff2")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
