# RECAP 2026-11-28 — one-page factory brief (techpack-signal, builder B)

Branch `factory-brief`, stacked on PR #68 (`fq-quote-pack-build`, 3f3b7fd). Brief:
`~/.claude/company/missions/techpack-signal/BUILDER-B-factory-brief.md`.

## What was built and why
- `engine/factory_brief.py`: ONE A4-landscape page, page 1 of the factory copy + standalone
  `<name> - Rev X - FACTORY BRIEF.pdf/.png` + `factory_spec.json` (schema `haki.factory_spec/1`, same specs + `readback_keys`
  so a factory reply can be matched field by field). Why: long packs raise readback errors; the cutter needs a handful of facts.
- New kind `brief` first in `factory_copy.KINDS`, **optional** (projects without a brief build exactly as before; not in
  QUOTE_ALLOWED because it carries award-stage specs).
- Gates on the RENDERED brief PDF: exactly 1 page (overflow raises `BriefOverflow`, never shrinks or spills), `leak_gate`
  against the project's internal copy + project bans + `reference layer` / `full reference` (PLM send lint), blind gate red,
  text layer required, dates must carry the year. json is written only after the gates pass.
- LESSONS E17.

## Decisions (my call per brief)
- **Measurement rule**: base-size control girths + proportion lengths in `KEY_POMS` order
  (bottoms: waist, hip, front rise, inseam, leg opening, thigh, back rise, knee, outseam; tops: chest, body length, shoulder,
  sleeve, sweep, bicep, cuff/sleeve opening, neck/collar). Numbered rows first (max 8); factory-supplied rows only fill up to 6;
  < 6 = error. Full graded chart stays in the full tech pack.
- **Layout**: header + facts strip (colourway TCX, sizes/base, qty, sample due); left = flats + decoration; middle = key
  measurements + fabric/trims; right = 5 must-dos, changed since, numbered questions; footer "Full tech pack attached: …".
- "Changed since" never names an older Rev (leak_gate rev_pattern bans other Rev names) — Konpeito says "the previous pack".
- Missing facts print `[MISSING]` (Konpeito TCX, both sample dates) — honest, and each is a question for the factory.

## Projects migrated
- Konpeito (`kjfactory.py`): brief = page 1 of the FACTORY SUMMARY, standalone in `out/`. T5 BOM rows refactored into
  `kjpages.bom_rows()` so the brief reads the same rows.
- Pixel Sky (`pack.py`): brief = page 1 of the RFQ copy only (internal copy unchanged); standalone in `out/`; gated with the
  project's `BANNED` list against the internal PDF text. Changed since = none (Rev G is the first pack for this factory).

## Gotchas
- This box has no `pdftoppm` (poppler) and no sudo: `engine/labels.render` fails. Workaround for this run only: rendered the
  label PDFs into `out/labels_cache/` with pypdfium2 installed in the job temp dir. Not a repo change. Real fix (optional):
  install poppler-utils on the box, or give `labels.render` a pypdfium2 fallback.
- pypdf 7.2 removed the `remove_identicals` / `remove_orphans` kwargs of `compress_identical_objects`. Fixed (try new
  names, fall back to old) in `pixel-sky-fleece/finish.py` and `konpeito-jeans/shrink.py` only. **10 other projects'
  `shrink.py` carry the same call** (castle-falls, koi-blossom, grand-line, forestball, wave, red-beast, comet-city,
  keep-clean, moon, drum-island) and will fail on their next build: a one-line follow-up PR.
- Konpeito needs `out/fonts/NeueMetana-ExtraBold.otf` (gitignored); without it kjpages dies with StopIteration. Copied from
  `~/plm-account-alert-kind/lib/creative/render/fonts/` for this run.
- Facts strip wraps with a 15 % bold-width margin (bold text overran the cell). Pixel Sky flats stack (front over back,
  `flats_layout="stack"`) because a jacket with sleeves out is wide, not tall.
- Readback questions are numbered `1.`–`n.` (heading "answer by number"), NOT `Q1`: Q1 / R1 are page ids in real
  projects (Konpeito's internal Q1 decisions page made its own leak gate red on the brief; Pixel Sky has Q1 quote + R1
  LESSONS). Test `test_question_labels_never_look_like_page_ids`.
- CJK: the named font `Noto Sans CJK JP` is not on this box and cairo has no per-glyph fallback, so Konpeito's patch
  names printed as empty boxes. CJK runs now go in a `<tspan>` set in the first installed CJK font (`fc-list :lang=ja`;
  here IPAPGothic). Test proven red with the missing font, green with the fix.
- Full suite: 12 failures in `test_labelsheet.py` / `test_koi_care_label.py` are PRE-EXISTING (12 fail identically on
  base 3f3b7fd); not touched here.
- A stray broken symlink `*` -> `inputs/*` appeared in the worktree root at 23:09 during the build (a build step run with
  the wrong cwd). Not committed; the safety check refused my removal.

## Pending
- PR to open (base `fq-quote-pack-build`), DONE to lead-product-techpack-signal.

## Review round 1 (reviewer on #69, via the lead)
- MUST FIX done: `factory_spec.json` is now leak-gated (same patterns as the page) BEFORE it is written; red build =
  no json. Test plants a note in `garment` and in `full_pack` (fields the page never prints): red on the old engine
  (DID NOT RAISE), green now.
- KEY_POMS is now specificity tiers + exclusions, candidates sorted by (tier, key, name): POM list order no longer
  changes the pick (shuffle test), "Fly opening" never takes leg opening, "Sleeve opening" is the cuff, not the sleeve.
  Neck slot prefers neck opening/width over "Back neck drop" (caught on the Pixel Sky rebuild: J -> L until fixed).
- First pack: heading "FIRST PACK FOR THIS STYLE" instead of "CHANGED SINCE ..." when `changed` is empty.
- Pixel Sky: `BANNED_PDF = BANNED[:-1]` named + commented (last pattern is end-of-line anchored; meaningless on
  extracted PDF text); Q5 says "on the quote sheet", not "(Q1)".
- Tests run with the venv: `~/.venvs/techpack/bin/python -m pytest` (system python3 lacks cairosvg/pypdf).
