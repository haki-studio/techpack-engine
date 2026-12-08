# RECAP 2026-12-08 — thermal dispatch (engine builds family: thermal)

Branch `thermal-dispatch` = `thermal-family` (PR #74) + merge of `origin/print-page` (PR #72, 0117303). Stacked PR, base thermal-family.

## What and why
- **Engine dispatch** so the PLM button path (`scripts/family_build.py` -> `family.build.build`) builds a thermal pack:
  `page_set` and `Spec.flat` route `family: thermal` to `families/thermal/thermal_family.py` (lazy import: it imports
  family.build); `build()` swaps in `ThermalSpec` for thermal only. Tee path: one string compare, no output change.
- `thermal_family.build` now wraps the engine build (keeps its stale-PNG cleanup); its own copy of the build loop is gone.
- **P1 print file** for cursed-flame-sample: `print_page: print/cursed-flame/cursed-flame.json`, PLACEHOLDER art made
  from the print-page fixture generator at 28x32 cm / 305 dpi, stamped PLACEHOLDER. Founder: 2C print approved, only
  the flame shape changes, factory needs a PRINT FILE.
- Dropped the variant's `spec:` overrides (halftone / underbase / separations): with a P page, D1 must point to P1;
  the overrides made D1 and P1 print different text. P1's waffle defaults (methods.yaml by_knit) carry the same intent.
- **Cuff anchor** on T4: thermal-scoped `thermal_family.AREA_POS` + a T4 wrapper; tee `AREA_POS` untouched.

## Evidence
- Red: tests/test_thermal_dispatch.py before the change -> 4 failed ("family 'thermal' has no page set yet", "no block yet").
- Green after; tee page SVG sha256 (alabasta, from-the-shadows, tee_example fixture; 37 pages) identical to origin/main c335fb8.
- Full suite via heavy: see PR body.

## Next
- Replace the placeholder art with the real flame file + separations (same names or edit the JSON), delete make_placeholder_art.py.
