# Product families — a new tee is a 20-line file, not new code

Every product used to carry its own 3–6k lines of page builders. A **family** is built once (the block from the
size chart, construction, fabric, labels, packing, the page set). A **variant** is one small file per product: body
colour + the print(s) + anything that differs. No Python per product.

```
families/tee/family.yaml              <- the tee family (Mandy's tee: chart, fabric, stitching, labels, packing)
families/tee/variants/alabasta.yaml   <- one tee
families/tee/variants/<new>.yaml      <- the next tee
engine/family/                        <- the code (loader, tee block, pages, print methods) — shared by every variant
```

## Add a new tee (founder steps)

1. **Copy** `families/tee/variants/alabasta.yaml` and rename the copy, e.g. `families/tee/variants/sky-island.yaml`.
2. **Change these lines** in the copy:
   - `slug:` the file name without `.yaml` (`sky-island`), and `name:` (`Sky Island Tee`).
   - `body:` → `colour:` (e.g. `Black`), `hex:` (a screen colour for the drawings, e.g. `"#1C1C1C"`), `pantone:`.
   - Under `decorations:` one block per print:
     - `name:` what it is (`Front chest print`)
     - `method:` one of `screen`, `dtg`, `dtf`, `puff_print`, `embroidery`
     - `view:` `front` or `back`
     - where it sits: `top_below_neck_cm:` (from the neck seam) **or** `top_below_hps_cm:` (from the top of the shoulder),
       and `centre_from_cf_cm:` (0 = centred; 10 = 10 cm towards the wearer's left)
     - size: `width_cm:` and `height_cm:` (one number for every size, or one per size: `{S: 26, M: 28, L: 28}`)
     - `artwork: {file: art/sky-island.png, label: "..."}` — put the image in `families/tee/variants/art/`
   - `revisions:` one line saying what changed.
3. Anything you are **not sure of**, write as `{proposed: <your guess>}` instead of the plain value. It prints amber with
   "[proposed — confirm]" and goes on the factory question page (F1) automatically.
4. **Run one command** from the repo folder:
   ```
   python3 scripts/family_build.py families/tee/variants/sky-island.yaml
   ```
   The pack is `families/tee/out/sky-island/sky-island_techpack_RevA.pdf`; every page is also a picture in
   `families/tee/out/sky-island/pages/` — open them and look before sending (LESSONS D1).
5. If a print does not fit (too wide, too close to the collar or a seam), page D1 says so in red with the size that fails.
   Make it smaller or move it and run again.

A variant kept anywhere else (e.g. a test file) needs its family named:
`python3 scripts/family_build.py --family families/tee tests/fixtures/tee_example_back_dtf_embroidery.yaml`
(`--out <folder>` changes where the pack is written).

Numbers inside a factory question are written as `{pom:F:M:cm}` (POM F, size M, in cm; `in` for inches; `:x2` doubles a
half measure) so they always match the chart.

Mistakes are caught with a plain message, e.g. `unknown method 'foil'. Known methods: screen, dtg, dtf, puff_print,
embroidery` or `missing 'width_cm:'`.

## When Mandy answers

Edit `families/tee/family.yaml` once and every tee's pack changes on the next build:
- an answer to an amber value: replace `{proposed: x}` with the real value (and a `source:` if you like);
- **the full new-shape size chart**: paste it under `pom_chart: base:` and delete `deltas:` — the block, every flat
  sketch, every POM table and every print placement follow it (tested: `tests/test_family_tee.py`).

## Rules a family (or variant) declares

- `waist: elastic` (top-level key in `family.yaml`, or in a variant's `overrides:`) — the POM chart must have
  `waist_relaxed` AND `waist_stretched` (a POM code or name, e.g. `name: Waist relaxed`); the build stops otherwise
  (LESSONS T3, `engine/pom_rules.py`).
- `pom_required: [inseam, ...]` — any other POMs this family must chart.
- Every rise POM (front / back rise, crotch depth / length, CF / CB length) carries `incl_waistband: true` or `false`,
  and one chart uses one method (LESSONS T1).

## What is family vs variant

| Family (`family.yaml`, built once) | Variant (`variants/<slug>.yaml`, per product) |
|---|---|
| POM chart (base chart + recorded changes), half measures flagged (LESSONS C2), tolerances | slug, name, style, rev |
| block constants (shoulder slope, hems), fit | body colour, hex, Pantone, wash |
| blank fabric, rib, care | decorations: method, view, placement, size per size, art, ink colours, notes |
| construction + stitching | `spec:` overrides of a method's default spec lines |
| labels (Haki standard main label, size label, care label by fibre), hang tag | `overrides:` anything in the family for this one product (e.g. `labels: {size: {enabled: false}}`) |
| packing, placement keep-outs, top factory questions | revisions |

Print methods (`engine/family/methods.yaml`) are shared by every family; each has its own spec lines (screen: inks,
mesh, underbase, flash/cure…; DTG: pretreat, underbase, resolution; DTF: film, press temp/time/pressure, hand feel;
puff: ink, cure, min line width). `embroidery` is a stub page today: placement + size here, the stitch files come from
the stitch path (`engine/digitize`, techpack-pipeline) as G pages.

## Pages

T1 cover · T2 flat sketch + POMs · T3 POM chart + grading + tolerances · T4 construction · T5 BOM · T6 labels + trims ·
D1..Dn one per decoration (placement on the flat at true proportion for every size, clearances to every seam, method
spec, artwork) · P<n> screen-print file right after its D-page, only when a screen decoration names `print_page:` (see
docs/print-page-input.md) · T7 colourway · T8 packing · F1 factory requests (every amber value) · R1 revisions + approvals.
No prices, quantities or our numbers appear on any page (tested).

## Thermal: crew-neck waffle long sleeve (`families/thermal/`)

A knit-top family built on the tee block. `families/thermal/family.yaml` is the block (set-in long sleeve, rib neck /
cuffs / hem, chart XS-3XL in cm with tolerances); a product is one variant yaml (pilot:
`variants/cursed-flame-sample.yaml`). Build like a tee: `python3 scripts/family_build.py families/thermal/variants/<slug>.yaml`
(the PLM button / dispatch path); `families/thermal/build_pack.py` does the same and also clears last build's PNGs.

- **Pages:** T1-T4 as the tee (T3 prints the family's own `pom_chart.tolerance_note`) · **K1** fabric + rib (waffle
  blank, one row per rib with its height read from the chart: neck N, cuff Q, hem R; fabric tests) · **K2** seams with
  an ISO 4915 stitch class per seam (`stitch_schedule`, classes declared in `iso_4915`: 301/401/504/514/602/605) ·
  T5 knit BOM (rib rows, tape, thread) · T6 the Haki standard labels (same files as the tee) · D1..Dn (each followed by its P page when the decoration has `print_page:`) · T7 · T8 ·
  **Q1** final inspection (`quality`: AQL 0 / 2.5 / 4.0, ISO 2859-1 sampling plans, critical / major / minor defects) ·
  F1 · R1.
- **One number, one place:** the cuff + hem rib heights are chart Q + R; `block.sleeve_hem_cm` / `body_hem_cm` must
  equal them or the build stops. Construction text says "chart Q (T3)", never a typed cm.
- **Amber:** the chart, tolerances, fabric (100 % cotton, 260 gsm; retail range 240-285 gsm), ribs, stitch classes,
  AQL level and defect lists are Haki proposals until the factory confirms. Only the AQL numbers come from the brief.
- **Engine dispatch:** `engine/family/build.py` sends `family: thermal` to `families/thermal/thermal_family.py`
  (`page_set` -> `pages()`, `build` -> `ThermalSpec`, `Spec.flat` -> `ThermalFlat`); imported lazily, so a tee build
  never loads it (tee page SVGs byte-identical, tests/test_thermal_dispatch.py). Thermal-only T4 anchors (the cuff) live
  in `thermal_family.AREA_POS`, not in the tee's.
- **Print file (P1):** the cursed-flame variant's `print_page:` points at `variants/print/cursed-flame/`, which holds
  PLACEHOLDER art (the synthetic print-page fixture art, stamped PLACEHOLDER) until the real human-edited flame file and
  its separations land. Swap the files (or the JSON paths) and delete `make_placeholder_art.py` then.

## Hats: pick a style from the catalogue

Every hat is made on one of a small set of factory blocks (crown die + brim die, or a knit spec), so a hat is not a
family per product: it is a **style key** from `families/cap/styles.yaml` (9 today: asce-dad, hi-structured,
trucker-snap, sweet, someday, ripstop-6p, bucket, beanie-cuff, haki-cord-5p). `families/cap/family.yaml` holds what
every cap shares (POM tolerance, cap-frame limits, strap rule, sketch constants).

- **Submitting a hat:** pick its style from `python3 engine/capstyle.py list` (`show <key>` for the full sheet,
  `product "<name>"` for a product we already sell) and put `"style": "<key>"` in the intake plan. Intake and
  `dispatch.sh build` refuse a hat with no style or an unknown one and print the valid keys (LESSONS H1).
- **A new shape** (a new crown die, a new beanie) is a new entry in `styles.yaml`, never a free-text style on the brief.
  `python3 engine/capstyle.py check` validates it: every value is `{value, source}` or `{proposed, note}`, every POM of
  its kind present, no unknown fields. Proposed values print amber and are listed on F1.
- **Pages** (`python3 engine/cap_pages.py <key> [--product NAME] --out DIR`): H1 style sheet · H2 POM chart · H3 flats
  (front / side / back / top / under-brim, cap + bucket) or K1 knit spec (beanie) · H4 embroidery positions vs the
  cap-frame limits · H5 construction + BOM · F1 factory requests (every amber value). The POM chart governs; the flats
  are a sketch drawn from it.

## Next: the Drum Island jacket family

The same pattern, with the jacket's existing engine pieces:
1. `families/jacket/family.yaml` — `pom_chart` from `engine/drum.py` `POM_CM` (cm, half flags), the jacket fabric /
   lining / zip / rib BOM and construction from the Drum Island garment pages, labels, packing.
2. A jacket block adaptor: `Spec.flat()` returns a jacket flat built from `drum.Block` / `pattern.draft` (front pieces,
   back, sleeve, collar) with the same interface the pages use (`body`, `sleeve`, `band_poly`, `lines`, `clearances`,
   `neck_seam`, `bounds`). Clearances should read keep-out lines from the drafted pattern (LESSONS C8), as `emb_place` does.
3. A jacket page set (reusing T3/T5/T6/D/T7/T8/F1/R1 from the tee set; jacket-only pages: pattern pieces + cut list, DXF).
4. Decorations with `method: embroidery` connect to `engine/digitize` (`run.yaml` per element) so the D page shows the
   real stitch counts read from the DST (LESSONS B9/B20) instead of the stub. Variants: Grand Line, Forestball, Moon, Castle
   Falls… become one yaml each plus their stitch-file runs.
