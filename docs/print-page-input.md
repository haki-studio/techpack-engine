# Print-page input — the JSON contract (`haki-print-page/1`)

One small JSON file per screen-printed decoration. PLM (studio-print-art) writes it; the tech-pack engine reads it and
draws the print page (P1, P2, …) that tells the factory how to print our art. Code: `engine/family/print_page.py`.
Tests: `tests/test_print_page.py`.

## How a variant asks for the print page

Add one line to the decoration in the variant yaml (method must be `screen`):

```yaml
decorations:
  - name: Chest emblem
    method: screen
    view: front
    centre_from_cf_cm: 0
    top_below_neck_cm: 7          # placement + size stay in the variant (the P page reads them from here)
    width_cm: 26
    height_cm: 22
    print_page: print/chest-emblem.json     # <- this line; path relative to the variant yaml (or the repo root)
```

No `print_page:` line = no P page, and the pack is byte-for-byte what it was before (tested).

## The JSON

```json
{
  "contract": "haki-print-page/1",
  "art": {
    "original": "art/chest-emblem_ai_original.png",
    "final": "art/chest-emblem_final.png"
  },
  "inks": [
    {"name": "Bone",  "pantone": "11-0105 TCX", "hex": "#EDE6D6", "separation": "sep/1_bone.png", "halftone": false},
    {"name": "Rust",  "pantone": "18-1248 TCX", "hex": "#B5532F", "separation": "sep/2_rust.png", "halftone": true},
    {"name": "Sage",  "hex": "#8E9B7A", "separation": "sep/3_sage.png"}
  ],
  "underbase": "sep/0_underbase.png"
}
```

Every path is relative to the JSON file's own folder (an absolute path also works). PNG or JPG.

| Key | Required | Meaning |
|---|---|---|
| `contract` | yes | exactly `"haki-print-page/1"` |
| `art.final` | yes | the **human-edited final** (edited in Photoshop / Illustrator, uploaded to PLM). The ONLY production art: films are made from its separations. |
| `art.original` | yes (may be `null`) | the **AI original** as generated, kept as design history (copyright: human authorship is in the edit). `null` = no AI original exists. Printed on the page as "design history, NOT production art". |
| `inks` | yes (may be `[]`) | the ink screens in **print order**, first printed first. `[]` = not separated yet: the page shows 3 spot colours, amber `[proposed — confirm]`. |
| `inks[].name` | yes | ink name a person reads ("Bone", "Rust") |
| `inks[].separation` | yes | the separation for this screen: same pixel size as `art.final`, **black = ink, white or transparent = no ink**, 1:1 at print size |
| `inks[].pantone` | no | Pantone / TCX. Missing = amber "match to the final art; send drawdown" |
| `inks[].hex` | no | screen colour for the swatch + stacked preview only (never sent as a print spec) |
| `inks[].halftone` | no | `true` = this screen carries halftone dots (default `false`, solid) |
| `underbase` | no | separation for the white underbase screen (dark bodies). Missing on a dark body = the page proposes one in amber. |

Any other key is refused (`SpecError`), so a PLM-side typo is caught at build time, not at the factory.

## What the page prints (P<n>)

- **Placement on the body**, base size drawn on the flat: top of the art measured from the CF (front) or CB (back) neck
  seam, centre offset from CF / CB, art width and height — per size in a table (read from the variant, as the D page).
- **Ink screens**: one row per screen (underbase first if any), swatch, Pantone, solid / halftone, separation thumbnail.
- **Process**: halftone, mesh, underbase, print order, films, sampling — defaults from `engine/family/methods.yaml`
  (`screen` method, `page: print` fields), picked by the family's knit (waffle: 35-45 LPI, "test on fabric") and the
  body colour. All amber until a variant confirms them in its `spec:` block, under either key: the D-page key
  (`halftone`, `mesh`, `underbase`, `separations`, `pantones`, `art_file`) or the print key it feeds (`print_halftone`,
  `print_mesh`, `print_underbase`, `print_screens` ← separations + pantones, `print_films` ← art_file; also
  `print_order`, `print_sampling`). A value given under the D-page key is printed on the P page as given (not amber);
  the D page's line always says "on page P<n> (print page)", so the two pages can never show two values.
- The sampling line: "Placement test print, then screen strike-off on real waffle before full sample" (waffle families;
  other knits say "on the real body fabric").
- **Art files**: BOTH files by name — the AI original (design history only) and the human-edited final (production art)
  — plus a preview of the separations stacked on the body colour, the final's pixel size and its dpi at print size.
- **Checks** (red on the page, never silent): a missing file, a separation whose pixel size differs from the final, a
  final under 300 dpi at the largest print width.

Every value Haki did not give is amber `[proposed — confirm]` and listed on F1.
