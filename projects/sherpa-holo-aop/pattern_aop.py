"""Pattern outputs (the Pixel Sky fleece block, fleece_aop.draft): QA print, DXF per size + all sizes, 1:1 plot PDF (M),
overview PNG. No embroidery marks (no embroidery on this style).  usage: python3 pattern_aop.py [qa] [dxf] [pdf] [png]"""
import sys, os
import cairosvg
import pattern as PT, pattern_out as PO, pattern_draw as PD
import fleece_aop as FA
from sheet import t, doc, SW, SH
STYLE = FA.STYLE; OUTD = "out/pattern"; os.makedirs(OUTD, exist_ok=True)

def overview(size="M", path=f"{OUTD}/overview_M.png"):
    g, mt = FA.draft(size); o = [f'<rect width="{SW}" height="{SH}" fill="#fff"/>', t(10, 10, f"{STYLE} pattern size {size} (overview, not to scale)", 3, 700)]
    x, y, rowh, s = 10, 16, 0, 0.085
    for code in FA.ORDER:
        pc = g[code]; b = PT.cut_poly(pc).bounds; w, h = (b[2]-b[0])*s, (b[3]-b[1])*s
        if x + w > SW - 8: x = 10; y += rowh + 6; rowh = 0
        X = (lambda x0, b0: lambda q: x0 + (q - b0) * s)(x, b[0]); Y = (lambda y0, b1: lambda q: y0 + (q - b1) * s)(y, b[1])
        o += PD.piece_svg(pc, X, Y, s, label=True, size=size, lw=0.3, text_mm=1.2)
        x += w + 6; rowh = max(rowh, h)
    cairosvg.svg2png(bytestring=doc(o).encode(), write_to=path, output_width=2400)

if __name__ == "__main__":
    a = sys.argv[1:] or ["qa"]
    if "qa" in a:
        bad_any = False
        for sz in FA.SIZES:
            bad = [c for c in FA.shape_checks(sz) if not c[1]]; meas, walks, _ = FA.measure(sz); ch = FA.chart()
            dev = {k: round(meas[k]/10 - ch[k][2][FA.SIZES.index(sz)], 2) for k in ch}
            ok_c = all(abs(dev[k]) <= ch[k][3] for k in ch); ok_w = all(tl is None or abs(p - q) <= tl for _, p, q, tl in walks)
            bad_any |= not (ok_c and ok_w and not bad)
            print(sz, "chart", "pass" if ok_c else dev, "shape", "pass" if not bad else bad, "walks", "pass" if ok_w else "CHECK")
        if bad_any: sys.exit("pattern QA failed")
    if "dxf" in a:
        for sz in FA.SIZES: PO.write_dxf([sz], f"{OUTD}/{STYLE}_pattern_{sz}.dxf", blk=FA, style=STYLE, emb=False)
        PO.write_dxf(FA.SIZES, f"{OUTD}/{STYLE}_pattern_ALL-SIZES.dxf", blk=FA, style=STYLE, emb=False); print("dxf ok")
    if "pdf" in a:
        PO.plot_pdf("M", f"{OUTD}/{STYLE}_pattern_M_1to1_PLOT.pdf", blk=FA, style=STYLE, emb=False); print("pdf ok")
    if "png" in a: overview(); print("png ok")
