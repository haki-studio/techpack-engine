# RECAP 2026-12-08 — thermal dispatch (engine builds family: thermal)

Branch `thermal-dispatch` = `thermal-family` (PR #74, now merged to main as 74dd8e6) + merges of `origin/main` and
`origin/print-page` (PR #72, re-merged at 8f4b51e after its review fix). PR base main, stacked on #72.
The origin/main merge conflicted add/add on 3 thermal files only because #74 was squash-merged; main's copies equal
056ff9e exactly, so this branch's versions were kept.

## What and why
- **Engine dispatch** so the PLM button path (`scripts/family_build.py` -> `family.build.build`) builds a thermal pack:
  `page_set` and `Spec.flat` route `family: thermal` to `families/thermal/thermal_family.py` (lazy import: it imports
  family.build); `build()` swaps in `ThermalSpec` for thermal only. Tee path: one string compare, no output change.
- `thermal_family.build` now wraps the engine build (keeps its stale-PNG cleanup); its own copy of the build loop is gone.
- **P1 print file** for cursed-flame-sample: `print_page: print/cursed-flame/cursed-flame.json`, PLACEHOLDER art made
  from the print-page fixture generator at 28x32 cm / 305 dpi, stamped PLACEHOLDER. Founder: 2C print approved, only
  the flame shape changes, factory needs a PRINT FILE.
- Dropped the variant's `spec:` overrides (halftone / underbase / separations): with a P page, D1 must point to P1;
  the overrides made D1 and P1 print different text
  (#72's 8f4b51e now feeds such a spec: value to P; the waffle defaults are kept anyway, they are the fuller text). P1's waffle defaults (methods.yaml by_knit) carry the same intent.
- **Cuff anchor** on T4: thermal-scoped `thermal_family.AREA_POS` + a T4 wrapper; tee `AREA_POS` untouched.

## Evidence
- Red: tests/test_thermal_dispatch.py before the change -> 4 failed ("family 'thermal' has no page set yet", "no block yet").
- Green after; tee page SVG sha256 (alabasta, from-the-shadows, tee_example fixture; 37 pages) identical to origin/main c335fb8 and again to 74dd8e6 after the merges.
- Full suite via heavy: see PR body.

## Next
- Replace the placeholder art with the real flame file + separations (same names or edit the JSON), delete make_placeholder_art.py.

## Update: #72 merged (a2d1f16)
- Merged origin/main again (clean, no conflicts); every print-page file now equals main's copy. PR #75 is no longer stacked.
- Colour helpers: thermal_family never had its own body_hex / dark / COLOUR_HEX (it reaches them only through the tee
  page functions and print_page, which already use engine/family/colour.py). Nothing to switch; the K1 swatch greys are
  fabric-illustration colours, not body colours.
- Re-checked: dispatch + thermal + print-page tests 46 passed; tee page SVG sha256 (37) identical to main a2d1f16.
