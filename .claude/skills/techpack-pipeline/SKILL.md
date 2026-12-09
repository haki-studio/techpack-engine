---
name: techpack-pipeline
description: End-to-end garment tech pack from mockups + a fit chart — embroidery art, DST/PES stitch files, hoop splits, graded pattern (DXF), garment pages — using the techpack-engine repo. Use for any new Haki garment with embroidery.
---

# Tech pack pipeline (techpack-engine)

Read `LESSONS.md` first. Work in `projects/<style>/` with `source scripts/env.sh projects/<style>`.

**Fidelity first (founder rule, 2026-10-16).** Rev A/B of every design matches the mockup detail for detail, as close as
embroidery can physically sew — push the limit, don't optimise early. Stitch count, density, trims, stops and run time are
REPORTED, not limits, until a strike-off says what to clean up. Hard limits only: keep-outs, max stitch < 7.5 mm, ≤ 12
threads per file (manufacturer, factory.json — basting included), licensed areas empty, every number read from the files, an honest spec. Cleanup (density, trims, stop
merges, simplification) is a separate, later pass — never trade away a visible mockup detail to save stitches.

## 0. Intake (first reply)
Inventory: garment, fit chart (POM, half-measures!), fabric + hardware, every embroidery/print/trim element with
its pattern piece, process and keep-outs. List what's PROPOSED. Ask only what blocks (usually: fit chart, frame size
at the factory, number of needles).
**Ask for the founder's vector art first** (true-size SVG in mm, one layer per thread, layers in stitch order): with it
the parts engine digitises straight from the file (`digitize.run <run.yaml with source: svg>`, ENGINE_PLAN M5,
`projects/konpeito-jeans/bench/run_*_svg.yaml`) and the mockups are placement / colour reference only. Konpeito: the
lettering gates went from "pass after a lot of fitting" to a mean centreline distance of 0.05-0.14 mm on every string.

## 0b. Low-resolution sources (the normal case)
There are usually no originals: the mockup is an AI render ~1–1.5k px for the whole garment (≈1 px per mm of art).
A bigger frame does NOT help — frame size decides hoopings, not detail. What does:
1. **Close-ups from the same image tool** — one prompt per decorated panel, saved as `inputs/closeup_request.md`:
   > "Same jacket and embroidery as the attached image. A straight-on, flat, evenly lit close-up of ONLY the
   > <element> embroidery on the <piece>, filling the whole frame edge to edge, no perspective, no folds, no model,
   > highest resolution available (≥ 3000 px wide). Keep every motif, colour and position exactly as in the original;
   > do not add or remove anything."
   Close-ups are the tracing reference when they exist; the full mockup stays the reference for placement and scale
   (the generator may drift — compare motif positions and reject a close-up that moved things).
2. **Count, don't trace** (A2): count motifs per area (leaves, blossoms, stars, cloud lobes) on the mockup and match
   the count in the art; detail comes from the motif library at stitch resolution, not from mockup pixels.
3. **Upscaling** (Lanczos ×4 + light sharpening) only for reading shapes and colour boundaries — it adds no detail; never
   claim traced accuracy from an upscale.
4. Say on the spec page which reference the art came from (mockup / close-up) so the factory knows what was redrawn.

## 0d. Research mode (a product we already sell, no founder input)
Use it when the product is live on the storefront but has no pack. The inputs are only what we already hold: the
public storefront JSON (photos, title, description, size option, tags), PLM (product, product_files, samples,
sample notes) and any staff notes. There is no new key and nothing is written to Shopify or PLM.
- One command: `python scripts/intake.py research <handle or product URL> [--source notes.md ...] [--no-plm] [--build]`.
  - It exports PLM read-only to `inbox/<slug>/plm_sources.json` (`engine/research.py plm_export`, through `plm-read.sh`).
  - It measures the first flat-lay (`measure_flatlay`) and writes `inbox/<slug>/research.json` + `open_questions.md`.
  - It renders the research sheet RS1–RS3 (facts + sources / photo evidence / open questions).
- **Family garment (tee, thermal):** it writes `families/<fam>/variants/<slug>.yaml` + `art/<slug>_d<k>.jpg`.
  With `--build` it runs `family_build.py` and the result is the full pack.
- **No family yet (hoodie, …):** it writes a plan with `mode: research` and `intake.py apply` makes `projects/<slug>/`.
  That project holds a brief, the photos, research.json, the questions and the sheet. Build the pack from it as normal.
- A plan row can also be written by hand: `{"slug": …, "mode": "research", "sources": ["<handle>", "plm.json", …]}`.
  - `sources[0]` is the storefront handle; the rest are files.
  - `mode` other than `new`/`research` is refused, and so is a research row without sources.
- **Rules the code keeps, which you keep too:**
  - Every number measured from a photo is `[proposed — confirm]` (amber).
    - The scale is the family chest at M, or an ASSUMED 60 cm flat body when there is no family. It says so.
    - On a hoodie the garment top is the hood peak, not the HPS.
  - A fact is firm only when a source states it (storefront text/tag, PLM). Sizes are STATED (the storefront size
    variants) and go into brief.md as sold, never the XS–3XL default. Body colour and Pantones are proposed.
  - Public repo: PLM / staff free text is redacted line by line (money, PO, quantity: `$ ¥ USD RMB price cost quote PO /pc
    per unit pcs`…) before any output, and every PLM-derived file (research.json, brief.md, open_questions.md, the sheet
    PDF/PNGs) is git-ignored. Only the storefront photos + README of a research project are committed.
  - Photos are fetched only from cdn.shopify.com or the store host; `HAKI_STORE` must be a bare hostname.
  - Sources that disagree become a question, never a silent pick.
  - Sample comments on PLM files ("a comment on …") become questions ("was it carried into bulk?").
  - A stated stitch count far bigger than the front decoration means the main art is elsewhere. That becomes a question.
- The open-questions list is the input to PLM `/techpack-review`. A research pack is not final until it is answered.
- Cost: no Anthropic API call (photo reading is pixel maths), so $0 a pack and no `--no-api` flag is needed.
  - Time: about 5–10 s a pack.
  - If a model call is ever added, it must take `--no-api` and `USE_ANTHROPIC_API`, default off.

## 0c. Factory profile
Read `factory.json` (repo root) via `factory.load()`: frames (`factory.largest_frame()` → `split_clip(frame=...)`),
needles (thread limit), speed (machine hours). Never hard-code 360 x 360. Unconfirmed values are PROPOSED.

## 1. Block + pattern
Fill the POM chart into the block; draft all pieces; run `pattern_out.py qa` — every POM within tolerance, seam walks
equal, cap ease 10–15 mm, rib ratios sane. Render the pieces and look at them (neck curves scoop inward, cuff widths).

## 2. Art
Reuse library motifs; author new ones with a render-compare loop against the mockup crop (ROADMAP §2). Compose on
the size-M block with keep-outs (LESSONS A3). Wrap-around art: split per piece with match marks (A4).
Check against the mockup side by side; density matched (A2); nothing floating (A1).
**Compare sheets:** `out/compare_<element>.png` = mockup crop and stitch preview at the same scale + 3–4 zoomed regions.
Iterate until no mockup detail is missing or simplified (every lobe, crater, leaf, star, texture line, tone step).

## 3. Stitch files
`clean_vis` → `merge_colours` (≤ `factory.max_threads()` = 12 threads) → stops → `merge_stops` → `make_pattern` → write DST + PES → verify.
Fronts: one file per art grade. Wrap pieces: one file per size (A5). Back > frame: `split_clip` + basting crosses.
Gates: max stitch ≤ 7.5, trims from DST read-back, stitch count + run time recorded, every preview looked at.
Orphan fragments (LESSONS B?? orphan gate): `python3 scripts/orphan_fragments.py --products <slug>` on the written PES must
exit 0 (a product at 0 in `engine/digitize/orphan_baseline.json` fails on any orphan; the rest may not rise above their
baseline; lower the baseline in the PR that lowers the count, `--update-baseline`).
Cost: report trims per piece, trims per 10k stitches and machine hours — reported, not a gate (fidelity first). Sew-order
work that cuts trims without losing detail (LESSONS B1, B2, B14, B15) is always welcome.

## 4. Placement per size
`emb_place.clearances()` for all sizes — all keep-outs pass, wrap marks aligned.

## 5. Documents
Element specs → embroidery pack (G1–G5) → garment pack (T1–T16) → merge → `shrink.py` → zip with README.
Every number comes from files — per-file and per-stop counts via `readback.dst()` (LESSONS B20). Render every page and look at it.
Every pack includes **F1 Factory requests** (`factory.requests_page`, after the G pages): size-M strike-off files with
their stitches/trims, pieces that need > 1 hooping on the current frame, threads with ΔE > 3 for a lab dip, quote basis.
G pages state machine hours per piece (`factory.machine_hours`, incl. trims + colour changes) and trims per piece.

## 5b. Independent review
The coordinator has a separate reviewer check every delivered pack; fix every blocker + should-fix it returns, then the
pack is `reviewed`. Don't send a pack to the factory before that.

## 6. Strike-off feedback + cleanup pass (after the factory sews size M)
Photos + notes go in `inputs/strikeoff/`. For each issue: measured design size vs spec → pull comp / shrink per stitch
type; puckering → density / underlay; fabric show-through → density; colour off → thread swap (update the palette);
digitiser comments → rule change. This is also when the cleanup pass happens: cut density / trims / stops only where
the sew-out shows it's needed, keeping every detail that read well. Rebuild, bump the revision, add a LESSONS row with the measured numbers (this is the
only real calibration the engine gets — keep the numbers).

## Parallelism
Independent: art per element, stitch files per element/grade/size, pattern outputs, page builds. Run them as
parallel background jobs / subagents; keep one coordinator that runs the gates and assembles the pack.

## Report back
One line per deliverable; the before/after numbers that matter (stitches, trims, threads, stops, keep-out table);
what's PROPOSED; what needs a sew-out.
