# RECAP 2026-12-11 — sherpa holo AOP: pick -> tech pack in under 5 min

## What and why
Founder acceptance test (missions/design-studio-line/tests/sherpa-pixel-sky/TEST.md): a tech pack within 5 min of his
mockup pick. Built `projects/sherpa-holo-aop` + `run_pick.sh <mockup>`: one command, local maths only, no API.

## Decisions
- Block reused by IMPORT from pixel-sky-fleece (fleece.py, fflat.py helpers + POM / label keys), so Pixel Sky block
  fixes reach this style. Shell = all-over print on body + sleeves; collar, bindings, tapes plain.
- Run 3 (05:10Z): founder rejected A/B/D; his pick = founder-chatgpt-reference.png -> diagonal rainbow holo, ALL trims
  black, collar lining charcoal sherpa (read off the reference: median #1D1C1E). Trims moved to inputs/trims.json.
- Three print modes chosen automatically: diagonal repeat (chroma structure tensor + chroma spread gate), engineered
  height gradient (D: ΔE 46, height R² 0.9), plain repeat (A/B).
- Diagonal tile = g((a x + b y) mod N) x pile detail: periodic on both axes by construction. Colours from the most
  colourful strip across the bands (whole-body medians greyed them out).
- Embroidered sparkles dropped (not an easy flag: needs the digitize pipeline; founder said no sparkles anyway).
- Box has no pdftoppm: the Haki main label render is committed in inputs/ and used only when pdftoppm is missing.
- 96-core box: BLAS thread pools made one flats render take 90 s of system time; run_pick pins 2 threads.

## Timings (this box, pick -> pack zip, previews off)
| pick | mode | seconds |
|---|---|---|
| founder-chatgpt-reference.png | continuous diagonal, 495 mm repeat | 109 |
| D.png | engineered gradient, 240 mm | 79 |
| A.png | plain repeat, 195 mm | 81 |

## Open / next
- Repeat size (read from mockup proportion), print method, pile height, fibre % (care label MISSING): mill + strike-off.
- Diagonal bands are cleaner / more regular than the reference's blotchy bands; a designer may redraw the repeat.
- Founder screen to trigger run_pick on his click: design-line mission, not built here.

## Follow-up (CTO independent review of #81: CHANGES, medium) — branch sherpa-aop-print-files
- Must-fix 1: engineered panel "print files" were 2 px/mm previews with no DPI tag and with cut/bleed lines drawn
  into the artwork. Previews are now `_PREVIEW_` (every size). Engineered picks also get real `_PRINT_<piece>_M_150dpi.png`
  files: 150 dpi, tagged, artwork only, transparent outside the 12 mm bleed. Size M covers the strike-off and the
  prototype; the size set comes from `print_files.py --all-sizes`. Roll-print modes (incl. the founder's diagonal pick)
  get no panel files.
- Must-fix 2: tests for the repeat px (R/25.4*150 + dpi tag), panel mm (piece + 2 x 12 mm), and a repeat/scale
  plausibility range anchored on the founder pick (1277 px, 512 px tile -> 495 mm). Mutants proven red: cm->mm *10
  removed, DPI 72, cut line drawn into the print, no dpi tag.
- Nits: Rev set once in fleece_aop.REV; the date = the pick day (aop_print.json picked_at); run_pick surfaces env.sh
  warnings; the API guard also catches bare `import urllib` and curl/wget in a python argv.
- Gotcha: `git checkout <file>` to undo a mutant also wiped my uncommitted edits; restore mutants from a cp backup.

## Second review round (#82 @f6ee60e: CHANGES)
- **SUPPLIER HOLD:** no engineered-gradient pack goes to a supplier until the tile streaks are fixed (finding
  techpack-engine:sherpa-holo-aop:engineered-tile-streaks). Roll-print packs, including the founder's diagonal pick,
  are not held. The project README carries the same notice.
- Must-fix: P1 on the roll-mode (founder) pack listed `_PRINT_<piece>_<size>.png`, but the zip carries `_PREVIEW_`.
  P1's file list now comes from `print_files.listed_files()`, which finish.py's zip glob (`ZIP_GLOB`) is also checked
  against. A test covers both modes and was proven red on the old name.
- Nit: the artwork-only test now compares every opaque pixel with a re-render of the print (red on a grey bleed line,
  which the old min > 15 check missed).

## Third follow-up (after #82 merged, ac2a35b) — branch sherpa-aop-p1-test-pdftoppm-skip
- New test: pack.p_p1()'s printed print/ lines must equal print_files.listed_files() exactly, in both modes. It fails
  when the list is hard-coded again; the zip check alone missed that mutant (11 passed with it).
- Main's 12 red label tests (finding techpack-engine:main:labelsheet-tests-red) fail ONLY because pdftoppm is
  missing on hakibox: with a stub pdftoppm on PATH all 33 pass. They now skip with a reason when pdftoppm is absent,
  except when CI=true (CI installs poppler-utils), where they still fail. No system package was installed.
