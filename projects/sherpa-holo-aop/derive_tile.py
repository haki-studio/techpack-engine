"""Picked mockup -> all-over-print repeat tile (+ colour gradient, if the mockup has one). Local only: numpy / PIL /
scipy, no API of any kind (no Anthropic, no image API).

usage: python3 derive_tile.py <picked-mockup.png>
writes inputs/mockup.png (copy of the pick), inputs/aop_tile.png (seamless repeat, source resolution),
inputs/aop_print.json (repeat size mm, gradient stops, crop box, scale), out/derive/ (crop + 3x3 repeat check previews).

How:
 1. garment mask = pixels away from the light studio background, largest component, holes filled.
 2. clean fabric window: a WIN x WIN square fully on the garment, inside the body (not the sleeves), off the zip,
    pockets and bindings: the window with the fewest strong edges (zip tape, binding, pulls make long hard edges;
    the pile texture alone does not) and the colour closest to the body median.
 3. shading off: divide by a heavy blur (low frequencies = studio light + folds, or the AI's gradient); what is left is
    the pile / glitter detail with mean 1. The window's mean colour is put back (the tile = the fabric at that colour).
 4. seamless: overlap cross-fade (the classic offset blend): the crop is OV px larger than the tile; the last OV
    columns are faded into the first OV, then the same for rows. Wrapping the tile is then continuous on both axes.
 5. gradient: the body's colour per height (both fronts, zip and pockets out), smoothed. If its colour range is
    large (DE > GRAD_DE) the print is the tile detail x this gradient, ENGINEERED per panel by height on the worn
    garment (neck -> hem); else a plain continuous repeat (gradient = null).
"""
import json, os, shutil, sys
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

WINS = (448, 384, 320, 256, 208)   # crop windows tried, largest first: a big window keeps large-scale colour (diagonal holo bands)
OVF = 0.22                         # overlap = 22 % of the window -> tile = WIN - OV
WIN, OV = 208, 48                  # set per run by pick_window
GRAD_DE = 18.0              # colour range along the body height (approx CIE76) above which the gradient is kept ...
GRAD_R2 = 0.55              # ... AND only if height explains most of the colour (a diagonal print varies across rows too)
NSTOPS = 9
CHEST_FRAC = 0.50           # mockup framing: body chest flat ~ half the 1024-px frame width [proposed — confirm at strike-off]

def lab(rgb):
    """sRGB (0-255, ... x 3) -> CIELAB (D65)"""
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)

def garment_mask(im):
    g = im.mean(2); h, w = g.shape
    border = np.concatenate([im[:12].reshape(-1, 3), im[-12:].reshape(-1, 3), im[:, :12].reshape(-1, 3), im[:, -12:].reshape(-1, 3)])
    bg = np.median(border, 0)
    d = np.linalg.norm(ndi.uniform_filter(im, (5, 5, 1)) - bg, axis=2)
    sd = np.sqrt(np.maximum(ndi.uniform_filter(g * g, 9) - ndi.uniform_filter(g, 9) ** 2, 0))
    m = (d > 22) | (sd > 9)
    m = ndi.binary_opening(m, iterations=2); m = ndi.binary_closing(m, iterations=3); m = ndi.binary_fill_holes(m)
    lb, n = ndi.label(m)
    if n == 0: raise SystemExit("no garment found in the mockup")
    m = lb == (1 + int(np.argmax(ndi.sum(m, lb, range(1, n + 1)))))
    return m, bg

def edge_map(im):
    """strong, long edges (zip, binding, pulls, pocket tape): gradient of a blurred image, so pile speckle drops out"""
    g = ndi.gaussian_filter(im.mean(2), 2.5)
    e = np.hypot(ndi.sobel(g, 1), ndi.sobel(g, 0))
    return e > np.percentile(e, 93)

def zip_column(im, m):
    """CF zip = the darkest near-vertical column in the middle third of the garment"""
    ys, xs = np.nonzero(m); x0, x1 = xs.min(), xs.max(); y0, y1 = ys.min(), ys.max()
    a, b = int(x0 + (x1 - x0) / 3), int(x1 - (x1 - x0) / 3)
    band = im[int(y0 + 0.3 * (y1 - y0)): int(y0 + 0.8 * (y1 - y0)), a:b].mean(2)
    return a + int(np.argmin(ndi.uniform_filter1d(band.mean(0), 7)))

def pick_window(im, m, cx):
    """largest clean window first (WINS); sets the module WIN / OV"""
    global WIN, OV
    for w in WINS:
        WIN, OV = w, int(round(w * OVF))
        try: return _pick_window(im, m, cx)
        except LookupError: continue
    raise SystemExit("no clean fabric window on the body — crop the mockup tighter")

def _pick_window(im, m, cx):
    ys, xs = np.nonzero(m); y0, y1 = ys.min(), ys.max(); H = y1 - y0
    E = edge_map(im).astype(float); L = lab(ndi.uniform_filter(im, (25, 25, 1)))
    body = np.zeros_like(m)                                     # body = between the sleeves: |x - zip| < 30 % width
    W = xs.max() - xs.min(); body[:, max(0, int(cx - 0.30 * W)): int(cx + 0.30 * W)] = True
    ok = ndi.binary_erosion(m & body, iterations=6)
    ok[:, max(0, cx - 40): cx + 40] = False                     # off the zip + its pull
    ok[: int(y0 + 0.22 * H)] = False; ok[int(y0 + 0.92 * H):] = False      # off the collar / hem binding
    med = np.median(L[ok], 0)
    Ei = E.cumsum(0).cumsum(1); Oi = (~ok).astype(float).cumsum(0).cumsum(1)
    def box(I, r, c):
        return I[r + WIN - 1, c + WIN - 1] - (I[r - 1, c + WIN - 1] if r else 0) - (I[r + WIN - 1, c - 1] if c else 0) + (I[r - 1, c - 1] if r and c else 0)
    cand = []
    for r in range(0, im.shape[0] - WIN, 8):
        for c in range(0, im.shape[1] - WIN, 8):
            if box(Oi, r, c) > 0: continue
            e = box(Ei, r, c) / WIN ** 2
            dc = np.linalg.norm(L[r + WIN // 2, c + WIN // 2] - med) / 100
            cand.append((e + 0.5 * dc, r, c, e))
    if not cand:
        raise LookupError(WIN)
    cand.sort(); G = ndi.gaussian_filter(im.mean(2), 1.2)
    best = None
    for s0, r, c, e in cand[:60]:                               # re-rank the best 60 by seam lines (yoke / panel seams)
        ln = line_score(G[r:r + WIN, c:c + WIN])
        s = s0 + ln
        if best is None or s < best[0]: best = (s, r, c, e, ln)
    return best

def line_score(g):
    """a straight seam / panel line across the window: a row (or column) mean that steps away from its neighbours.
    Residual of the row / column means after a smooth trend, in units of the pile noise of a row mean."""
    out = 0.0
    for ax in (1, 0):
        p = g.mean(ax); res = p - ndi.gaussian_filter1d(p, 12, mode="nearest")
        noise = g.std() / np.sqrt(g.shape[ax]) + 1e-6
        out = max(out, float(np.abs(res[4:-4]).max() / noise))
    return 0.02 * max(0.0, out - 3.0)                           # ~0 on plain pile, > 0.1 on a visible seam

def deshade(crop, sigma=None, colour=False):
    """studio light / folds out: divide by a heavy blur. colour=False (plain or diagonal print): luminance only, so the
    print's own large-scale colour stays; colour=True (engineered gradient): per channel, the gradient is added back later"""
    sigma = sigma or WIN / 6
    if colour:
        low = ndi.gaussian_filter(crop, (sigma, sigma, 0)) + 1.0
        return crop / low, crop.reshape(-1, 3).mean(0)
    lum = crop.mean(2); low = ndi.gaussian_filter(lum, WIN / 2.5) + 1.0
    det = crop * (lum.mean() / low)[..., None]
    return det / det.reshape(-1, 3).mean(0), crop.reshape(-1, 3).mean(0)

def seamless(t):
    """overlap cross-fade: (n+OV) -> n, columns then rows; result wraps continuously. Variance-preserving: a plain
    linear fade of two unrelated pile patches halves their contrast mid-fade and the repeat shows as a soft grid."""
    n = t.shape[0] - OV; mu = t.reshape(-1, 3).mean(0)
    def fade(p, q, a):
        return (a * (p - mu) + (1 - a) * (q - mu)) / np.sqrt(a * a + (1 - a) ** 2) + mu
    a = np.linspace(0, 1, OV)[None, :, None]
    t = t.copy(); t[:, :OV] = fade(t[:, :OV], t[:, n:n + OV], a); t = t[:, :n]
    a = np.linspace(0, 1, OV)[:, None, None]
    t[:OV] = fade(t[:OV], t[n:n + OV], a); return t[:n]

def gradient(im, m, cx, E, bg):
    """body colour per height: rows from the collar binding to the hem binding, both fronts, zip / pockets / edges out"""
    ys, xs = np.nonzero(m); W = xs.max() - xs.min()
    band = np.zeros_like(m); band[:, max(0, int(cx - 0.26 * W)): int(cx + 0.26 * W)] = True; band[:, max(0, cx - 40): cx + 40] = False
    ok = ndi.binary_erosion(m & band, iterations=6) & ~ndi.binary_dilation(E, iterations=4)
    ok &= np.linalg.norm(ndi.uniform_filter(im, (9, 9, 1)) - bg, axis=2) > 35      # never the studio background
    rows = [r for r in range(im.shape[0]) if ok[r].sum() > 0.15 * W]
    if len(rows) < 40: return None, None
    pad = int(0.03 * (rows[-1] - rows[0]))
    r0, r1 = rows[0] + pad, rows[-1] - pad                      # collar binding .. hem binding (body only)
    prof = np.array([np.median(im[r][ok[r]], 0) if ok[r].sum() > 10 else [np.nan] * 3 for r in range(r0, r1)])
    for k in range(3):
        v = prof[:, k]; bad = np.isnan(v); v[bad] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), v[~bad]); prof[:, k] = v
    prof = ndi.gaussian_filter1d(prof, (r1 - r0) / 30, axis=0, mode="nearest")
    t = np.linspace(0, 1, NSTOPS); idx = (t * (len(prof) - 1)).round().astype(int)
    stops = [dict(t=round(float(tt), 3), rgb=[int(round(c)) for c in prof[i]]) for tt, i in zip(t, idx)]
    sm = ndi.uniform_filter(im, (31, 31, 1))                    # how much of the body's low-frequency colour does height explain?
    rr = np.arange(r0, r1); okr = ok[r0:r1]; px = sm[r0:r1][okr]; pr = np.repeat(prof, okr.sum(1), axis=0)
    r2 = float(1 - ((px - pr) ** 2).sum() / max(((px - px.mean(0)) ** 2).sum(), 1e-6))
    L = lab(prof[int(0.05 * len(prof)): int(0.95 * len(prof)) + 1])       # range judged inside, away from the edges' shading
    de = float(max(np.linalg.norm(L[i] - L[j]) for i in range(0, len(L), 5) for j in range(0, len(L), 5)))
    return stops, dict(rows=[int(r0), int(r1)], range_de=round(de, 1), height_r2=round(r2, 3))

DIAG_COH = 0.25            # structure-tensor coherence of the body's low-frequency colour above which the print is diagonal bands
DIAG_CHROMA = 8.0          # min spread of the body's low-pass chroma (a*, b*) for colour bands to exist
DET = 128                  # pile-detail tile px (diagonal mode): the colour tile is a whole multiple of it
STRIP = 45                 # half-width px of the strip the band colours are read from
BAND_SIGMA = 10.0          # px smoothing of the band profile
SEG = 320                  # wanted band-profile length along the band normal, source px

def body_ok(im, m, cx, E, bg):
    ys, xs = np.nonzero(m); W = xs.max() - xs.min()
    band = np.zeros_like(m); band[:, max(0, int(cx - 0.30 * W)): int(cx + 0.30 * W)] = True; band[:, max(0, cx - 40): cx + 40] = False
    ok = ndi.binary_erosion(m & band, iterations=6) & ~ndi.binary_dilation(E, iterations=4)
    return ok & (np.linalg.norm(ndi.uniform_filter(im, (9, 9, 1)) - bg, axis=2) > 35)

def diagonal(im, ok):
    """large-scale colour bands at an angle (the holographic-card look): dominant orientation from the structure tensor
    of the low-pass colour (all 3 channels), measured on the body only. -> (coherence, unit normal (nx, ny)) """
    lo = lab(ndi.gaussian_filter(im, (20, 20, 0))); J = np.zeros((2, 2))      # chroma only: studio shading is lightness
    for k in (1, 2):
        gx, gy = ndi.sobel(lo[..., k], 1), ndi.sobel(lo[..., k], 0)
        J += np.array([[(gx * gx)[ok].sum(), (gx * gy)[ok].sum()], [(gx * gy)[ok].sum(), (gy * gy)[ok].sum()]])
    w, v = np.linalg.eigh(J); coh = float((w[1] - w[0]) / max(w[1] + w[0], 1e-9))
    chroma = float(np.sqrt(lo[..., 1][ok].var() + lo[..., 2][ok].var()))
    if chroma < DIAG_CHROMA: coh = 0.0                           # a near-grey print has no colour bands to orient
    n = v[:, 1]; n = n if n[0] >= 0 else -n
    return coh, n

def diagonal_tile(im, ok, crop, nrm):
    """seamless DIAGONAL tile: colour field g((a x + b y) mod N / N) — periodic on both axes for integer (a, b) —
    x the pile detail of the crop (per-channel high-pass, seamless, DET px, repeated N / DET times).
    (a, b) = the small-integer direction closest to the measured band normal; g = the body's real colour profile
    along that normal (median per 1 px of normal distance), one segment made cyclic by the overlap cross-fade."""
    best = None
    for a in range(-3, 4):
        for b in range(0, 4):
            if (a, b) == (0, 0) or np.gcd(abs(a), b) != 1: continue
            u = np.array([a, b], float) / np.hypot(a, b); err = 1 - abs(float(u @ nrm))
            if best is None or err < best[0]: best = (err, a, b)
    _, a, b = best; L = np.hypot(a, b)
    N = int(max(DET, round(SEG * L / DET) * DET)); seg = N / L          # normal distance of one full field period, px
    lo = ndi.gaussian_filter(im, (6, 6, 0)); yy, xx = np.nonzero(ok)
    along = (-b * xx + a * yy) / L                              # one strip ACROSS the bands (a whole-body median along each
    Cpx = np.hypot(*lab(lo[yy, xx])[:, 1:].T); bestc = None      # band greys the colours out): the most colourful strip
    for c0 in np.percentile(along, [20, 30, 40, 50, 60, 70, 80]):
        k_ = np.abs(along - c0) < STRIP
        if k_.sum() > 2000 and (bestc is None or Cpx[k_].mean() > bestc[0]): bestc = (Cpx[k_].mean(), k_)
    keep = bestc[1] if bestc else np.ones_like(along, bool)
    yy, xx = yy[keep], xx[keep]
    d = (a * xx + b * yy) / L; d0 = d.min(); bins = (d - d0).astype(int)
    prof = np.full((bins.max() + 1, 3), np.nan)
    order = np.argsort(bins); bs = bins[order]; cols = lo[yy, xx][order]; cuts = np.flatnonzero(np.diff(bs)) + 1
    for grp_b, grp in zip(np.split(bs, cuts), np.split(cols, cuts)):
        if len(grp) >= 5: prof[grp_b[0]] = np.median(grp, 0)
    good = ~np.isnan(prof[:, 0]); idx = np.arange(len(prof))
    for k in range(3): prof[:, k] = np.interp(idx, idx[good], prof[good, k])
    prof = ndi.gaussian_filter1d(prof, BAND_SIGMA, axis=0, mode="nearest")      # soft bands, as the render, not pin stripes
    ov = int(0.25 * seg); need = int(np.ceil(seg)) + ov
    C = np.hypot(*lab(prof)[:, 1:].T)                              # the most colourful segment of the strip (holo = saturated)
    if len(prof) > need:
        cs = np.concatenate([[0], np.cumsum(C)]); s0 = int(np.argmax(cs[need:] - cs[:-need]))
    else: s0 = 0
    P = prof[s0:s0 + need].copy()
    if len(P) < need: P = np.concatenate([P, P[::-1]])[:need]
    n0 = need - ov; f = np.linspace(0, 1, ov)[:, None]; P[:ov] = f * P[:ov] + (1 - f) * P[n0:n0 + ov]; P = P[:n0]   # cyclic
    det = crop / (ndi.gaussian_filter(crop, (5, 5, 0)) + 1.0); det = det[:DET + int(0.22 * DET), :DET + int(0.22 * DET)]
    global OV
    ov_s, OV = OV, int(0.22 * DET); det = seamless(det); OV = ov_s
    det = np.tile(det, (N // DET, N // DET, 1))
    Y, X = np.mgrid[0:N, 0:N]; ph = np.mod(a * X + b * Y, N) / N * len(P)
    i0 = np.floor(ph).astype(int) % len(P); i1 = (i0 + 1) % len(P); fr = (ph - np.floor(ph))[..., None]
    field = P[i0] * (1 - fr) + P[i1] * fr
    stops = [dict(t=round(i / 8, 3), rgb=[int(round(c)) for c in P[int(i / 8 * (len(P) - 1))]]) for i in range(8)]
    ang = float(np.degrees(np.arctan2(a, b)))                    # band lines a x + b y = c: rise of the band, deg above horizontal
    return np.clip(field * det, 0, 255), dict(a=int(a), b=int(b), N=N, period_px=round(seg, 1), profile_px=len(P), stops=stops, band_angle_deg=round(ang, 1))

def mm_per_px(frame_w):
    """mockup scale: the size-M chest flat (block chart B, a HALF chest in cm -> mm) spans CHEST_FRAC of the frame width"""
    import fleece_aop as FA
    chest_mm = FA.chart_vals()["B"][2][FA.SIZES.index("M")] * 10
    return chest_mm / (CHEST_FRAC * frame_w)

def repeat_mm(tile_px, mm_px):
    """finished repeat, mm, rounded to 5 mm"""
    return int(round(tile_px * mm_px / 5.0) * 5)

def main(path):
    os.makedirs("inputs", exist_ok=True); os.makedirs("out/derive", exist_ok=True)
    src = Image.open(path).convert("RGB")
    if max(src.size) > 1400: src.thumbnail((1400, 1400))
    im = np.asarray(src).astype(float)
    m, bg = garment_mask(im); cx = zip_column(im, m); E = edge_map(im)
    s, r, c, e, ln = pick_window(im, m, cx)
    crop = im[r:r + WIN, c:c + WIN]
    stops, ginfo = gradient(im, m, cx, E, bg)
    grad = stops if ginfo and ginfo["range_de"] > GRAD_DE and ginfo["height_r2"] > GRAD_R2 else None
    ok = body_ok(im, m, cx, E, bg); coh, nrm = diagonal(im, ok); dinfo = None
    if not grad and coh > DIAG_COH:
        tile, dinfo = diagonal_tile(im, ok, crop, nrm); tile = tile.astype(np.uint8); mean = tile.reshape(-1, 3).mean(0)
        dinfo.update(coherence=round(coh, 3), normal=[round(float(v), 3) for v in nrm])
    else:
        det, mean = deshade(crop, 18.0, colour=bool(grad))       # gradient mode: take the colour bands out of the tile too
        tile = np.clip(seamless(det) * mean, 0, 255).astype(np.uint8)
    mm_px = mm_per_px(im.shape[1]); rep = repeat_mm(tile.shape[0], mm_px)
    if os.path.abspath(path) != os.path.abspath("inputs/mockup.png"): shutil.copy(path, "inputs/mockup.png")
    Image.fromarray(tile).save("inputs/aop_tile.png")
    Image.fromarray(crop.astype(np.uint8)).save("out/derive/crop.png")
    Image.fromarray(np.tile(tile, (3, 3, 1))).save("out/derive/tile_3x3.png")
    ov = np.asarray(src).copy(); ov[r:r + WIN, c:c + 3] = ov[r:r + WIN, c + WIN - 3:c + WIN] = (255, 0, 0); ov[r:r + 3, c:c + WIN] = ov[r + WIN - 3:r + WIN, c:c + WIN] = (255, 0, 0)
    Image.fromarray(ov).save("out/derive/mockup_crop_box.png")
    spec = dict(source=os.path.basename(path), crop_box=[int(c), int(r), int(c + WIN), int(r + WIN)], edge_density=round(float(e), 4), line_score=round(float(ln), 4),
                zip_x=int(cx), tile_px=int(tile.shape[0]), mm_per_px=round(mm_px, 3), repeat_mm=rep,
                mean_rgb=[int(round(v)) for v in mean], gradient=grad, gradient_info=ginfo,
                diagonal=dinfo, diag_coherence=round(coh, 3),
                picked_at=__import__("time").strftime("%Y-%m-%d"),
                mode="engineered gradient x repeat" if grad else ("continuous diagonal repeat" if dinfo else "continuous repeat"))
    json.dump(spec, open("inputs/aop_print.json", "w"), indent=1)
    print(f"tile {tile.shape[0]} px = {rep} mm repeat, crop {spec['crop_box']}, edges {e:.3f}, mode {spec['mode']}"
          + (f", gradient range DE {ginfo['range_de']}" if ginfo else ""))

if __name__ == "__main__":
    if len(sys.argv) < 2: raise SystemExit(__doc__)
    main(sys.argv[1])
