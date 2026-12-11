"""Print files for the mill (out/print/):
  <STYLE>_AOP_repeat_<R>mm_150dpi.png   the repeat tile at print size (150 dpi, upsampled from the mockup tile)
  <STYLE>_AOP_repeat_3x3_preview.png    3 x 3 repeats: the join must not show
  <STYLE>_PRINT_<piece>_<size>.png      panel layouts: the cut piece + 12 mm bleed, print painted on (preview
                                        resolution 2 px/mm). Engineered gradient: the mill prints these panels; plain
                                        repeat: they show the placement only (roll print, cut anywhere).
  print_stats.json                      repeat size, seam score, gradient stops, panel sizes (the pack reads it)
usage: python3 print_files.py [sizes...]"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw
import pattern as PT
import fleece_aop as FA, aop as AP

OUT = "out/print"; os.makedirs(OUT, exist_ok=True)
PPM = 2.0; BLEED = 12.0; DPI = 150

def panel(P, g, mt, code, size):
    pc = g[code]; cut = PT.cut_poly(pc).buffer(BLEED); b = cut.bounds
    W, H = int((b[2] - b[0]) * PPM) + 1, int((b[3] - b[1]) * PPM) + 1
    X, Y = np.meshgrid(b[0] + (np.arange(W) + 0.5) / PPM, b[1] + (np.arange(H) + 0.5) / PPM)
    if code in ("S01", "S02"):
        t = AP.t_body(AP.sleeve_height("R" if code == "S01" else "L", mt)(X, Y), mt, "front")   # worn height
    else:
        t = AP.t_body(Y, mt, "front" if code in ("F01", "F02") else "back")
    rgb = P.paint(X, Y, t)
    im = Image.new("RGB", (W, H), (255, 255, 255)); m = Image.new("L", (W, H), 0)
    T = lambda pts: [((x - b[0]) * PPM, (y - b[1]) * PPM) for x, y in pts]
    ImageDraw.Draw(m).polygon(T(cut.exterior.coords), fill=255)
    im.paste(Image.fromarray(rgb), (0, 0), m); d = ImageDraw.Draw(im)
    d.line(T(PT.cut_poly(pc).exterior.coords), fill=(0, 0, 0), width=2)
    d.line(T(cut.exterior.coords), fill=(150, 150, 150), width=1)
    return im, dict(width_mm=round(b[2] - b[0]), height_mm=round(b[3] - b[1]))

def main(sizes):
    P = AP.Print(); S = P.S; st = FA.STYLE
    n_print = int(round(P.R / 25.4 * DPI))
    big = Image.fromarray(P.T.astype(np.uint8)).resize((n_print, n_print), Image.LANCZOS)
    rep = f"{OUT}/{st}_AOP_repeat_{int(P.R)}mm_{DPI}dpi.png"; big.save(rep, dpi=(DPI, DPI))
    Image.fromarray(np.tile(P.T.astype(np.uint8), (3, 3, 1))).save(f"{OUT}/{st}_AOP_repeat_3x3_preview.png")
    panels = {}
    for sz in sizes:
        g, mt = FA.draft(sz)
        for code in FA.PRINTED:
            im, info = panel(P, g, mt, code, sz); f = f"{OUT}/{st}_PRINT_{code}_{sz}.png"; im.save(f)
            panels[f"{code}_{sz}"] = dict(info, piece=code, size=sz, file=os.path.basename(f))
    stats = dict(repeat_mm=P.R, tile_px=P.n, print_px=n_print, dpi=DPI, source_mm_per_px=S["mm_per_px"],
                 seam_score=round(AP.seam_score(P.T), 3), seam_max=AP.SEAM_MAX, mode=S["mode"], gradient=S.get("gradient"),
                 mean_rgb=S["mean_rgb"], repeat_file=os.path.basename(rep), panels=panels, bleed_mm=BLEED, ppm=PPM)
    json.dump(stats, open(f"{OUT}/print_stats.json", "w"), indent=1)
    assert stats["seam_score"] <= AP.SEAM_MAX, f"repeat join visible: seam score {stats['seam_score']} > {AP.SEAM_MAX}"
    print("print files ok:", len(panels), "panels, repeat", P.R, "mm, seam score", stats["seam_score"])

if __name__ == "__main__":
    main(sys.argv[1:] or FA.SIZES)
