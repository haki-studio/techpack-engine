# Holo all-over-print sherpa jacket (HK-FL-HOLO)
The Pixel Sky fleece cut (Drum Island block + pile ease, 9 cm stand collar, CF #5 zip, 2 vertical zip pockets, bound hem,
elastic bound cuffs, boxy cropped; `../pixel-sky-fleece/fleece.py`, imported not copied) with the shell as an
ALL-OVER PRINT on sherpa, body + sleeves. Trim colours from `inputs/trims.json` (founder pick 11 Dec 2026: all black,
collar lining charcoal sherpa). No jacquard, no bird, no dragon, no embroidery.

## SUPPLIER HOLD — engineered-gradient mode
Until further notice, NO engineered-gradient pack (mode "engineered gradient x repeat", e.g. D.png) goes to a supplier:
its tile shows faint vertical streaks from folds in the source crop (finding techpack-engine:sherpa-holo-aop:
engineered-tile-streaks). Roll-print packs (plain / diagonal, incl. the founder's pick of 11 Dec 2026) are not held.

## On the pick: one command
```bash
bash projects/sherpa-holo-aop/run_pick.sh <path-to-picked-mockup.png> --no-api
```
prints `PACK ZIP: …/out/HAKI_HK-FL-HOLO_RevA_files.zip` and `ELAPSED: … s`. No API call of any kind (Anthropic, image
models) anywhere; `tests/test_sherpa_aop.py` fails the build if one is imported. `PACK_PREVIEWS=1` also renders a PNG
per page (adds ~40 s).

| Step | Script | Output |
|---|---|---|
| repeat tile from the mockup | `derive_tile.py <png>` | inputs/mockup.png, inputs/aop_tile.png, inputs/aop_print.json, out/derive/ |
| pattern | `pattern_aop.py qa dxf pdf png` | out/pattern (DXF per size + all, 1:1 plot M) |
| flats + POM / label keys | `flats.py` | out/flat_*.png, measure_key, labels_key |
| print files | `print_files.py` | out/print: repeat at 150 dpi, 3×3 check, placement PREVIEWS per piece + size (not for print), engineered mode: panel PRINT files at 150 dpi (size M; `--all-sizes` for the set), print_stats.json |
| pack | `pack.py`, `finish.py` | RFQ + internal PDFs (rfq_text_gate red-then-green), B1 brief, supplier zip |

## Print modes (derive_tile.py picks one from the mockup)
- **continuous diagonal repeat** (founder pick): colour bands at an angle (chroma structure tensor). Tile = colour
  field g((a·x + b·y) mod N) — periodic on both axes for integer (a, b) — × the pile detail; colours read from the most
  colourful strip across the bands.
- **engineered gradient × repeat**: colour changes with height (R² of height > 0.55, ΔE > 18): panels printed to their
  own layout, shoulder → hem, sleeves set for the arm hanging.
- **continuous repeat**: plain speckle; crop → shading out → variance-preserving overlap cross-fade.
