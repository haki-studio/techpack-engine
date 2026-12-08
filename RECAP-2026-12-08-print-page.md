# RECAP 2026-12-08 — screen-print page (techpack-knit-print M2)

Brief: HakiCode/missions/techpack-knit-print/BRIEF-M2-print-page.md. Branch `print-page`, worktree ~/techpack-engine-print-page.

## What was built and why
- **Page P<n>** (`engine/family/print_page.py`), placed right after its D-page, only when a screen decoration has
  `print_page: <json>`. One page the print shop can work from: placement from the CF/CB neck seam (x, y, art width,
  per-size table), ink screens (underbase first, swatch, Pantone, solid/halftone, separation thumbnail), process, and
  ART FILES naming both the AI original (design history only) and the human-edited final (the only production art).
- **Input contract** `haki-print-page/1`, doc `docs/print-page-input.md`. Strict: unknown keys, wrong contract, missing
  final, bad inks fail at Spec load (SpecError), not mid-render. `inks: []` gives 3 amber "Spot colour n" placeholders.
- **methods.yaml extended, not forked**: screen got `page: print` fields (screens, halftone, mesh, underbase, order,
  films, sampling) with `by_knit` (waffle → 35-45 LPI, coarser mesh, "strike-off on real waffle") and `by_body`
  (dark/light underbase). Fields with `replaces:` make the D-page line say "on page P1 (print page)" so the D and P
  pages never give two halftone numbers. The waffle wording is picked from `blank.knit`, so the thermal family gets it
  without code.
- **File checks** printed on the page (green/red): all files present, separations same px size as the final, final
  >= 300 dpi at the largest print width.

## Proof
- Existing tee packs byte-identical: sha256 of every page SVG for alabasta, from-the-shadows, the example fixture
  (34 pages) equal to origin/main c335fb8.
- tests/test_print_page.py: 20 tests; prove-the-guard run (waffle wording, opt-in, eager load, pantone proposed x2,
  dpi check, F1 walk) — each mutation went red, restored green. One hole found and closed: the placeholder Pantone
  was not asserted on F1.
- Sample packs: tests/fixtures/print_page/sample-tee-print.yaml (jersey) and -waffle.yaml (blank.knit override),
  synthetic art from make_sample_art.py (public repo: no real Haki design).

## Decisions / gotchas
- Sample variants live in tests/fixtures, not families/tee/variants (test_revgate globs variants/*.yaml).
- Sample JSON paths are relative to the JSON's folder; `print_page:` is relative to the variant yaml (or repo root).
- The T1 page index lists the new P page, so T1 changes too when a variant opts in (expected).

## Pending / later
- Wire the thermal family's screen decorations to `print_page:` once that PR lands (no code needed).
- Real Pantone / mesh / LPI values from the printer replace the amber ones when Mandy's printer answers.

## Review round 1 (REVIEW: CHANGES on 0117303)
- BLOCKING fixed (option b): with `print_page:` set, a D key the P page replaces (halftone, mesh, underbase,
  separations, pantones, art_file) given in `spec:` now feeds the matching print_* field. P shows it as given (amber only
  if the variant marked it proposed); the D line always says "on page P1". Before, D printed "65 LPI confirmed" while P
  printed the amber 45-55 LPI default. Tests: 65 LPI case (only one LPI number in the whole pack) + one per replaced key
  + proposed stays amber + no-print-page case unchanged. Prove-the-guard: old D rule back = 7 red; P feed removed = 8
  red; proposed flag dropped = 1 red; restored = green.
- body_hex / dark / COLOUR_HEX moved to family-neutral `engine/family/colour.py` (tee_pages re-exports them) for the
  thermal family. json.load now in a with block. Tee packs still byte-identical (34 page hashes vs c335fb8).
