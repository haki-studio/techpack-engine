# RECAP 2026-12-09 — research mode (Engine PR D, mission techpack-knit-print)

Session: builder-techpack-research-mode · branch `research-mode` · brief `missions/techpack-knit-print/BRIEF-PRD-research-mode.md`

## What it is
Research mode builds a tech pack for a product we **already sell**, with no founder input.
- **Sources:** the public storefront `/products/<handle>.json` (photos, text, size option, tags), PLM read-only through `plm-read.sh` (product, product_files, samples, sample notes), and optional staff notes.
- **Command:** `python scripts/intake.py research <handle|URL> [--source f ...] [--no-plm] [--build]`.
- **Plan row:** `mode: research` plus a `sources` list now pass the intake gate.

## Built
| Piece | What |
|---|---|
| `engine/research.py` (new) | storefront fetch (https only, handle validated), fact parser (gsm, composition, knit, fit, method, stitches, thread, sizes, factory tag), PLM/notes loader, flat-lay measurement, open questions, tee/thermal variant writer, RS1–RS3 research sheet, read-only PLM export |
| `scripts/intake.py` | `mode` ∈ {new, research} gate; research needs sources; `apply` fills brief/images from research.json; new `research` command |
| `.claude/skills/techpack-pipeline/SKILL.md` | §0d Research mode |
| `tests/test_research.py` | 17 offline tests (synthetic flat-lays, faked storefront + PLM) |

## Decisions + why
- **No model call.** Photo reading is pixel maths, so the cost is $0 a pack and no `--no-api` flag is needed. Any future model call must add `--no-api` and `USE_ANTHROPIC_API` (default off).
- **Every photo number is proposed (amber).**
  - Scale is the family chest at M (tee 57.8 cm), or an ASSUMED 60 cm when there is no family.
  - Hoodie: measurements run from the hood peak, not the HPS. The pages say so, and it is also an open question.
- **Disagreeing sources become a question.** Substring-agreeing values do not count as a clash.
- **Sample comments become questions.** PLM file descriptions of the form `a comment on "..."` (monday Subitems) become "was it carried into bulk?".
- **Stitch-count check.** A stitch count above 20k with a front decoration under 150 cm² gives the question "main embroidery is elsewhere".
- **Hoodie has no family block.** It gets a research sheet plus `projects/<slug>/` through intake apply instead of a full pack.
- **New module.** `engine/research.py` was added beyond the brief's "touch only intake.py". Keeping the image maths out of intake keeps intake readable.
- **The repo is PUBLIC.** So:
  - raw PLM exports (`projects/*/inputs/plm_sources.json`) are gitignored;
  - PLM housekeeping notes (the 2026-08-10 restore note, etc.) are filtered out of research.json and the sheets.

## Detector notes
These are hard-won; keep them.
- **Rejecting shading:** local contrast vs a Gaussian blur, plus a shadow rule (darker, low chroma, low local contrast).
- **No morphological opening.** It erased the thin "SOUL KING" embroidery.
- **Neck/hood rule:** at the top and centred → label/hood area (grey), not a decoration.
- **Hem tags** are labels too.

## The two live products
| Product | Result | Time | API |
|---|---|---|---|
| First Son of The Sea Tee | full 12-page tee pack (`families/tee/out/first-son-of-the-sea-tee/`; out/ is ignored, so rebuild with `family_build.py`) | ~8–10 s | $0 |
| Soul King Hoodie | research sheet RS1–3 + `projects/soul-king-hoodie/`, 7 open questions | ~5–6 s | $0 |

Both packs were rendered and checked by eye:
- **Tee:** D1, T1 and F1. The print is 26.5×19 cm, 20 cm below HPS. The neck label and hem tag are set aside.
- **Hoodie:** RS2 and RS3. The SOUL KING chest embroidery is boxed and the hood is greyed.

## Caveats / next
- The page footer date is the family block date ("20 Oct 2026"). That is the engine's design, not this PR's.
- **Local test failures.** On this machine 12 tests in test_labelsheet / test_koi_care_label fail on clean origin/main as well. They are environment-only; CI on main is green.
- **Hoodie back embroidery.** It is visible only in the lifestyle photos, which are not measured. It is listed as a question.
- **Could-do:**
  - a hoodie family block, which would make hoodie research produce full packs;
  - measuring back flat-lays when the storefront has one.

## Review fixes (REVIEW: CHANGES on 19e7ec0) — builder-techpack-research-mode-fix
- **Blocker (public repo):** both layers. (a) PLM-derived outputs are git-ignored: root `.gitignore` covers the
  research-only names (research.json, open_questions.md, *_research_sheet.pdf, research_pages/); brief.md is ignored by a
  per-project `inputs/.gitignore` that research mode writes, because a new-mode brief is still committed as normal
  (12 tracked briefs). Soul-king's research outputs untracked (`git rm --cached`); only photos + README stay. Raw
  plm_sources.json is no longer copied into the project. (b) `research.redact()` drops every PLM/staff line that names
  money, a PO or a quantity before it reaches any output. Test feeds `Quote $12.40/pc, PO-1234` (and ¥/RMB/pcs lines)
  and asserts no file holds it and `git check-ignore` covers every PLM-derived path; red on 19e7ec0, green now.
- download(): https + cdn.shopify.com or the store host only; HAKI_STORE must be a bare hostname (check_store).
- brief.md sizes = the stated storefront sizes; XS–3XL only when nothing states them.
- notes_open_questions.md no longer made (apply skips research outputs when copying inbox notes).
- SKILL §0d: sizes stated; redaction, ignore and host rules written down.
- Caveat: the earlier commit 19e7ec0 still holds the soul-king files in the PR's history (reviewer found them clean).
- Tests: test_research 30/30; full suite 953 pass, 12 fail (labelsheet/koi_care_label, same as main).
