"""Print files + previews for the mill (out/print/):
  <STYLE>_AOP_repeat_<R>mm_<DPI>dpi.png     the repeat tile at print size: R/25.4*DPI px square, DPI tag set
  <STYLE>_AOP_repeat_3x3_preview.png        3 x 3 repeats: the join must not show
  <STYLE>_PREVIEW_<piece>_<size>.png        panel PREVIEWS (every size, every mode): cut line (black) + 12 mm bleed
                                            (grey) drawn on, PREVIEW_PPM px/mm. Not for printing.
  <STYLE>_PRINT_<piece>_<size>_<DPI>dpi.png ENGINEERED mode only: real panel print files — print artwork only (no cut /
                                            bleed lines), outside the bleed transparent, DPI px per inch, DPI tag set.
                                            Default size M (strike-off + prototype); the size set with --all-sizes.
                                            Plain / diagonal repeat = roll print from the repeat file: no panel files.
  print_stats.json                          repeat size, seam score, files + physical sizes (the pack reads it)
usage: python3 print_files.py [--all-sizes] [sizes...]"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image, ImageDraw
import pattern as PT
import fleece_aop as FA, aop as AP

OUT = "out/print"
DPI = 150                       # what F2 promises the mill ("PNG at 150 dpi")
PREVIEW_PPM = 2.0               # preview px/mm
BLEED = 12.0
def ppm_print(): return DPI / 25.4

def _fill(P, mt, code, b, ppm):
    """print artwork (uint8 RGB) over the bbox b at ppm px/mm"""
    W, H = int(round((b[2] - b[0]) * ppm)), int(round((b[3] - b[1]) * ppm))
    X, Y = np.meshgrid(b[0] + (np.arange(W) + 0.5) / ppm, b[1] + (np.arange(H) + 0.5) / ppm)
    if code in ("S01", "S02"):
        t = AP.t_body(AP.sleeve_height("R" if code == "S01" else "L", mt)(X, Y), mt, "front")   # worn height, arm hanging
    else:
        t = AP.t_body(Y, mt, "front" if code in ("F01", "F02") else "back")
    return P.paint(X, Y, t), W, H

def panel_geom(g, code):
    cut = PT.cut_poly(g[code]); bl = cut.buffer(BLEED); return cut, bl, bl.bounds

def preview(P, g, mt, code):
    cut, bl, b = panel_geom(g, code); rgb, W, H = _fill(P, mt, code, b, PREVIEW_PPM)
    T = lambda pts: [((x - b[0]) * PREVIEW_PPM, (y - b[1]) * PREVIEW_PPM) for x, y in pts]
    im = Image.new("RGB", (W, H), (255, 255, 255)); m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon(T(bl.exterior.coords), fill=255)
    im.paste(Image.fromarray(rgb), (0, 0), m); d = ImageDraw.Draw(im)
    d.line(T(cut.exterior.coords), fill=(0, 0, 0), width=2); d.line(T(bl.exterior.coords), fill=(150, 150, 150), width=1)
    return im, b

def print_panel(args):
    """one engineered panel print file (runs in a worker): artwork only, transparent outside cut + bleed, DPI tagged"""
    code, size, path = args
    P = AP.Print(); g, mt = FA.draft(size); cut, bl, b = panel_geom(g, code); ppm = ppm_print()
    rgb, W, H = _fill(P, mt, code, b, ppm)
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon([((x - b[0]) * ppm, (y - b[1]) * ppm) for x, y in bl.exterior.coords], fill=255)
    im = Image.fromarray(rgb).convert("RGBA"); im.putalpha(m)
    im.save(path, dpi=(DPI, DPI), compress_level=3)
    return code, size, path, W, H

ZIP_GLOB = "{style}_*.png"      # what finish.py copies from out/print into the supplier zip's print/

def listed_files(stats, style=FA.STYLE):
    """the print/ files the RFQ page P1 lists, as (name pattern, note). Patterns use <piece> / <size>; the ONE source
    for P1, so a test can check every listed name against the files the zip really carries, in both modes."""
    out = [(stats["repeat_file"], "repeat at print size"), (f"{style}_AOP_repeat_3x3_preview.png", "repeat join check")]
    if stats["print_panels"]:
        out.append((f"{style}_PRINT_<piece>_<size>_{stats['dpi']}dpi.png", f"panel PRINT files, size {', '.join(stats['print_sizes'])}"))
    out.append((f"{style}_PREVIEW_<piece>_<size>.png", "placement previews, not for print"))
    return out

def matches(pattern, names):
    import re
    rx = re.compile("^" + re.escape(pattern).replace(re.escape("<piece>"), "[A-Z0-9]+").replace(re.escape("<size>"), "[A-Z0-9]+") + "$")
    return [n for n in names if rx.match(n)]

def main(sizes, print_sizes):
    os.makedirs(OUT, exist_ok=True)
    P = AP.Print(); S = P.S; st = FA.STYLE; eng = bool(S.get("gradient"))
    n_print = int(round(P.R / 25.4 * DPI))
    big = Image.fromarray(P.T.astype(np.uint8)).resize((n_print, n_print), Image.LANCZOS)
    rep = f"{OUT}/{st}_AOP_repeat_{int(P.R)}mm_{DPI}dpi.png"; big.save(rep, dpi=(DPI, DPI))
    Image.fromarray(np.tile(P.T.astype(np.uint8), (3, 3, 1))).save(f"{OUT}/{st}_AOP_repeat_3x3_preview.png")
    previews, prints, jobs = {}, {}, []
    for sz in sizes:
        g, mt = FA.draft(sz)
        for code in FA.PRINTED:
            im, b = preview(P, g, mt, code); f = f"{OUT}/{st}_PREVIEW_{code}_{sz}.png"; im.save(f)
            previews[f"{code}_{sz}"] = dict(piece=code, size=sz, file=os.path.basename(f), width_mm=round(b[2] - b[0], 1), height_mm=round(b[3] - b[1], 1))
            if eng and sz in print_sizes:
                jobs.append((code, sz, f"{OUT}/{st}_PRINT_{code}_{sz}_{DPI}dpi.png"))
    if jobs:
        with ProcessPoolExecutor(max_workers=min(len(jobs), 10)) as ex:
            for code, sz, path, W, H in ex.map(print_panel, jobs):
                prints[f"{code}_{sz}"] = dict(piece=code, size=sz, file=os.path.basename(path), px=[W, H], dpi=DPI,
                                             width_mm=round(W / DPI * 25.4, 1), height_mm=round(H / DPI * 25.4, 1))
    stats = dict(repeat_mm=P.R, tile_px=P.n, print_px=n_print, dpi=DPI, source_mm_per_px=S["mm_per_px"],
                 seam_score=round(AP.seam_score(P.T), 3), seam_max=AP.SEAM_MAX, mode=S["mode"], gradient=S.get("gradient"),
                 mean_rgb=S["mean_rgb"], repeat_file=os.path.basename(rep), previews=previews,
                 print_panels=prints, print_sizes=sorted(print_sizes) if eng else [], bleed_mm=BLEED, preview_ppm=PREVIEW_PPM)
    json.dump(stats, open(f"{OUT}/print_stats.json", "w"), indent=1)
    assert stats["seam_score"] <= AP.SEAM_MAX, f"repeat join visible: seam score {stats['seam_score']} > {AP.SEAM_MAX}"
    print(f"print files ok: repeat {P.R:g} mm = {n_print} px @ {DPI} dpi, {len(previews)} previews, {len(prints)} panel print files, seam score {stats['seam_score']}")
    return stats

if __name__ == "__main__":
    a = sys.argv[1:]; allsz = "--all-sizes" in a; a = [x for x in a if x != "--all-sizes"]
    sizes = a or FA.SIZES
    main(sizes, set(sizes) if allsz else ({"M"} & set(sizes) or {sizes[0]}))
