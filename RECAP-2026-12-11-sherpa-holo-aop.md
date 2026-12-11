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
