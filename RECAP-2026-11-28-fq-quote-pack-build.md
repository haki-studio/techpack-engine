# RECAP 2026-11-28 — fq-quote-pack build (builder-fq-quote-pack, session 1f8fba33)

Mission fq-quote-pack: stop sending production artwork at quote stage. Spec `docs/QUOTE_PACK_SPEC.md` (#67, main a6e5331).
Branch `fq-quote-pack-build`, worktree `~/techpack-engine-fq-build`.

## What was built
| File | What |
|---|---|
| `engine/factory_copy.py` | tiers QUOTE ⊂ AWARD ⊂ INTERNAL + QUOTE_ONLY pages, `tier_pages`, `tier_gate` (G8 page half), kinds `quote_sheet` + `decoration_spec`, `price_patterns` (G4), `Page.svg` may be a callable(ctx) |
| `engine/quote_pack.py` | private store (refuses a path inside git), register (reserve → built → passed/failed, fcntl lock, atomic rewrite), variation triple (4 × 24 × 3), quote-tier page helpers + placeholder box + hatch, footer / metadata / XMP marks, gates G1-G10, `build_quote_pack`, `build_award_pack` (G7 first; reference files marked in their headers + read back) |
| `engine/trace_mark.py` | code → register lookup (file header, text, re-typed text); no code → fingerprint (QC wording, question order, label style); CLI |
| `scripts/seed_supplier_names.py` | merges a read-only PLM export JSON into the private suppliers.json (no key, no PLM call) |
| `tests/test_quote_pack.py` | 97 tests: each gate red-then-green, the 5 #67 build conditions, DoD |
| README, LESSONS E16, .gitignore backstop for private file names |

## Decisions + why
- **Hatch redesigned** (period 24 px, width 6): the first 12 px hatch hashed as noise. pHash distance was 6 after a JPEG q40 recompress, so a clean copy went red. Now distance 0 from q10 to q75. G3 also has a worst-8×8-block check (≤ 0.12), because MAD alone let a 16 px dot on the hatch pass (0.022).
- G2 compares art against the PDF's drawn paths (CTM applied, Form XObjects recursed). Each signature covers 4 flips (mirror and 180°) and 45° steps when the shape is near-isotropic. Plain shapes (≤ 8 Douglas-Peucker vertices, or a match to an ellipse / rect / rounded rect) are below the floor. If nothing can be fingerprinted, the build refuses unless `art_simple_ok=True`.
- G6 checks the English legal name and the code on every page. Chinese text from cairosvg does not extract reliably with pypdf, so the 中文 footer line is best-effort and not gated.
- The agreement check (G7) runs before anything is reserved, so a refused award leaves no register row.

## Verification
- Mutation check: stubbing each gate function to `[]` turns 2–14 tests red per gate.
- Full suite: **848 passed** locally (`heavy`, with poppler extracted to the job tmp dir, no root). Without poppler, 12 pre-existing label tests fail on `pdftoppm` missing. CI installs poppler.
- Every changed file compiles under Python 3.10 (CI's version).

## Pending / next
- Pixel Sky / Konpeito adoption: a project builds its quote pages with these helpers. This PR did not do it.
- G7 `recorded_by` is self-attested until the PLM move (fq-rfq-in-plm).
- Seeding real supplier names needs the read-only export file from the supplier desk. Nothing real was seeded.
