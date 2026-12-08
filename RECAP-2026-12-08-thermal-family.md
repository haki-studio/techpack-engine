# RECAP 2026-12-08 — thermal family (M1, mission techpack-knit-print)

## What was built
- `families/thermal/family.yaml`: crew-neck waffle long-sleeve block. Chart XS-3XL in cm (A-K, L, N, P, Q cuff rib,
  R hem rib) with tolerances, all proposed per cell. Also blank, ribs, fabric tests, construction, `iso_4915`,
  `stitch_schedule`, `quality` (AQL), Haki standard labels, hang tag and packing.
- `families/thermal/variants/cursed-flame-sample.yaml`: pilot variant (black body, one front screen print with 3 inks,
  halftone; method-spec overrides for waffle).
- `families/thermal/thermal_family.py` + `build_pack.py`: `ThermalSpec`/`ThermalFlat` subclasses, new pages
  K1 (fabric + rib), K2 (ISO 4915 per seam), Q1 (AQL), and a knit T5 BOM. Every other page is the tee page function,
  with tee wording swapped out (`TEXT_SUBS`).
- `tests/test_family_thermal.py` (12 tests), plus a thermal section in `docs/FAMILIES.md`.

## Decisions and why
- **No edits to engine/.** Another builder owns it today. `build.page_set` and `Spec.flat` only know the tee, so the
  thermal module subclasses instead and builds through its own script. **Engine follow-up:** dispatch
  `family: thermal` and add a cuff anchor to `AREA_POS` (T4 has no badge on the cuff row).
- **Rib heights are stored once.** They are chart Q/R. The block's hem constants must equal them or the build stops,
  and construction text says "chart Q (T3)".
- **POM cells are proposed one by one** (a proposed whole list breaks the chart parser). In F1, `proposed()` drops the
  raw per-cell entries because the engine's `derived_cells()` already lists each POM once. It also renames the
  thermal-only rows so they read e.g. "Cuff ring join — stitch class".
- **Size label moved to the wearer's right side seam**, opposite the care label, so the two labels are not stacked on
  the waffle.
- **The only confirmed values are the AQL 0/2.5/4.0 numbers and the ISO 2859-1 standard (BRIEF §3).** Everything
  else is amber.

## State
- Sample pack: 18 pages, with every PNG viewed. 174 values are amber on F1. Rev gate and supplier gate pass (the max
  screen colours of a factory that has not been chosen are "not recorded").

## Could do later
- In tee code (not changed here): the cover's key specs print the body colour without amber, and T6 has an empty
  middle.
- Once a factory is chosen, swap the proposed chart, tolerances, ribs and SPI for its answers.
