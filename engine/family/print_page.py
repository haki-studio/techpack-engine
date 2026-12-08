"""Screen-print page (P<n>) — any family can include it (tee now, thermal next).

A decoration asks for it with `print_page: <json>` (contract: docs/print-page-input.md, `haki-print-page/1`). The page
carries everything a factory needs to print our art: placement on the body from the CF / CB neck seam, the ink screens,
halftone / mesh / underbase / films / sampling (methods.yaml `screen` fields with `page: print`) and the art-file block
naming BOTH files — the AI original (design history) and the human-edited final (the only production art).

page(spec, d, P) draws it; P = the family's page module (needs H, fit, Map, draw_flat, table; body colour comes from family/colour.py), so a
family that is not the tee passes its own module.
"""
import base64, io, json, os
from PIL import Image
from sheet import t, SW, SH, INK, MUTED, RED, GREEN
from render import f
from .spec import V, TAG, SpecError, val, is_prop
from .draw import PROP, ALT, GUIDE, vt, wrap, para, vpara, dim
from .colour import body_hex

CONTRACT = "haki-print-page/1"
TOP_KEYS = {"contract", "art", "inks", "underbase"}
ART_KEYS = {"original", "final"}
INK_KEYS = {"name", "pantone", "hex", "separation", "halftone"}
DEFAULT_INKS = 3                       # brief: "default 3 spot colours" when the art is not separated yet
MIN_DPI = 300


def _abs(rel, base):
    if rel is None: return None
    p = rel if os.path.isabs(rel) else os.path.join(base, rel)
    return p if os.path.exists(p) else None


class PrintInput:
    """the loaded + checked print-page json for one decoration"""

    def __init__(self, rel, var_dir, deco):
        from .spec import resolve
        self.deco = deco; self.rel = rel
        where = f"{deco.code} {deco.name}: print_page '{rel}'"
        self.path = resolve(rel, var_dir)
        if not self.path: raise SpecError(f"{where}: file not found (path is relative to the variant yaml or the repo root)")
        try:
            with open(self.path) as fh: d = json.load(fh)
        except ValueError as e:
            raise SpecError(f"{where}: not valid JSON ({e})")
        if not isinstance(d, dict): raise SpecError(f"{where}: must be a JSON object (docs/print-page-input.md)")
        extra = set(d) - TOP_KEYS
        if extra: raise SpecError(f"{where}: unknown key(s) {sorted(extra)} — allowed: {sorted(TOP_KEYS)} (docs/print-page-input.md)")
        if d.get("contract") != CONTRACT:
            raise SpecError(f"{where}: 'contract' must be \"{CONTRACT}\" (got {d.get('contract')!r})")
        art = d.get("art")
        if not isinstance(art, dict) or "final" not in art or "original" not in art:
            raise SpecError(f"{where}: 'art' needs both 'final' (the human-edited production art) and 'original' "
                            f"(the AI original, or null)")
        extra = set(art) - ART_KEYS
        if extra: raise SpecError(f"{where}: unknown art key(s) {sorted(extra)} — allowed: {sorted(ART_KEYS)}")
        if not art["final"]: raise SpecError(f"{where}: 'art.final' is empty — the human-edited final is the only production art")
        base = os.path.dirname(self.path)
        self.final = (art["final"], _abs(art["final"], base))
        self.original = (art["original"], _abs(art["original"], base)) if art["original"] else None
        if "inks" not in d or not isinstance(d["inks"], list):
            raise SpecError(f"{where}: 'inks' must be a list (use [] when the art is not separated yet)")
        self.inks = []
        for j, ink in enumerate(d["inks"]):
            p = f"{where}: inks[{j}]"
            if not isinstance(ink, dict): raise SpecError(f"{p}: must be an object")
            extra = set(ink) - INK_KEYS
            if extra: raise SpecError(f"{p}: unknown key(s) {sorted(extra)} — allowed: {sorted(INK_KEYS)}")
            for k in ("name", "separation"):
                if not ink.get(k): raise SpecError(f"{p}: missing '{k}'")
            pan = ink.get("pantone")
            n = j + 1; nm = ink["name"]
            self.inks.append(dict(
                name=V(nm), hex=ink.get("hex"), halftone=bool(ink.get("halftone", False)),
                sep=(ink["separation"], _abs(ink["separation"], base)),
                pantone=V(pan) if pan else V("match to the final art; send a drawdown on the body fabric", True, None, None,
                                             self._path(f"ink {n} ({nm}) Pantone"))))
        self.placeholder = not self.inks
        if self.placeholder:
            for n in range(1, DEFAULT_INKS + 1):
                self.inks.append(dict(
                    name=V(f"Spot colour {n}", True, None, "art not separated yet (inks: [] in the print-page input)",
                           self._path(f"ink {n} — spot colour (not separated yet)")),
                    hex=None, halftone=False, sep=None,
                    pantone=V("match to the final art; send a drawdown on the body fabric", True, None, None,
                              self._path(f"ink {n} Pantone"))))
        ub = d.get("underbase")
        self.underbase = (ub, _abs(ub, base)) if ub else None

    def _path(self, label):
        return f"decorations[{self.deco.i}].print.{label}"

    def proposed(self):
        out = []
        for ink in self.inks:
            for k in ("name", "pantone"):
                if is_prop(ink[k]): out.append(ink[k])
        return out

    # ------------------------------------------------------------------ checks (numbers read from the files)
    def final_px(self):
        return Image.open(self.final[1]).size if self.final[1] else None

    def dpi(self):
        """final art dpi at the LARGEST print width of any size (worst case)"""
        px = self.final_px()
        if not px: return None
        d = self.deco
        wmax = max(float(val(d.per_size(d.w, s))) for s in d.spec.sizes if not (isinstance(d.w, dict) and s not in d.w))
        return px[0] / (wmax / 2.54)

    def checks(self):
        """[(ok, text)] — every problem is printed on the page (red), never silently passed"""
        out = []
        files = [("final art", self.final)] + ([("AI original", self.original)] if self.original else [])
        files += [("underbase separation", self.underbase)] if self.underbase else []
        files += [(f"separation '{val(i['name'])}'", i["sep"]) for i in self.inks if i["sep"]]
        miss = [f"{lab} ({rel})" for lab, (rel, ab) in files if not ab]
        out.append((not miss, "all files present" if not miss else "MISSING FILE: " + "; ".join(miss)))
        px = self.final_px()
        if px:
            seps = [(lab, ab) for lab, (rel, ab) in files if ab and "separation" in lab]
            bad = [lab for lab, ab in seps if Image.open(ab).size != px]
            if seps:
                out.append((not bad, f"separations match the final art ({px[0]} x {px[1]} px)" if not bad
                            else f"SIZE MISMATCH vs the final art {px[0]} x {px[1]} px: " + ", ".join(bad)))
            dpi = self.dpi()
            out.append((dpi >= MIN_DPI, f"final art {dpi:.0f} dpi at the largest print width" +
                        ("" if dpi >= MIN_DPI else f" — UNDER {MIN_DPI}: redraw / vectorise before films")))
        return out


# ---------------------------------------------------------------------------------------------- images
def _rgba(path):
    im = Image.open(path)
    return im.convert("RGBA")


def _href(im, max_px=900):
    im = im.copy(); im.thumbnail((max_px, max_px))
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _flat_rgb(path, bg=(255, 255, 255)):
    """file -> RGB with transparency over bg (white, or the body colour as '#RRGGBB'); a transparent pixel never turns black"""
    if isinstance(bg, str): bg = tuple(int(bg.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    im = _rgba(path); out = Image.new("RGBA", im.size, bg + (255,)); out.alpha_composite(im)
    return out.convert("RGB")


def _ink_mask(path, size):
    """separation -> 'L' mask, 255 = ink. Black = ink; white or transparent = no ink."""
    im = _rgba(path)
    if im.size != size: im = im.resize(size)
    a = im.getchannel("A"); g = im.convert("L")
    from PIL import ImageChops
    return ImageChops.multiply(ImageChops.invert(g), a)


def stacked(pi, body_hex, max_px=700):
    """the separations stacked on the body colour in print order — proof the screens rebuild the final art"""
    px = pi.final_px()
    seps = ([("underbase", pi.underbase[1], "#FFFFFF")] if pi.underbase and pi.underbase[1] else []) + \
           [(val(i["name"]), i["sep"][1], i["hex"] or "#888888") for i in pi.inks if i["sep"] and i["sep"][1]]
    if not px or not seps: return None
    s = min(1.0, max_px / max(px)); size = (max(1, int(px[0] * s)), max(1, int(px[1] * s)))
    canvas = Image.new("RGB", size, body_hex)
    for _, path, hx in seps:
        canvas.paste(Image.new("RGB", size, hx), (0, 0), _ink_mask(path, size))
    return canvas


def _img(o, im, x, y, w, h, border=GUIDE, sw=0.2, dash=True):
    o.append(f'<image x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" preserveAspectRatio="xMidYMid meet" href="{_href(im)}"/>')
    o.append(f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" fill="none" stroke="{border}" stroke-width="{sw}"'
             + (' stroke-dasharray="1 0.6"' if dash else "") + "/>")


def _missing(o, x, y, w, h, label):
    o.append(f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" fill="#FDECEA" stroke="{RED}" stroke-width="0.25" stroke-dasharray="1 0.6"/>')
    o.append(t(x + w / 2, y + h / 2 + 0.5, label, 1.4, 700, RED, "middle"))


# ---------------------------------------------------------------------------------------------- page
def page(spec, d, P):
    pi = d.print_data(); ch = spec.chart; sz = ch.base; back = d.view == "back"; ref = "CB" if back else "CF"
    bhex = body_hex(spec)
    o = P.H(spec, f"{d.print_code} · {d.name.upper()} — SCREEN PRINT FILE",
            f"{d.view.capitalize()} · placement from the {ref} neck seam, ink screens, process and the art files for page {d.code}. "
            f"Print from the human-edited final only.", d.print_code)
    # ---- placement on the flat (base size filled, art = the final)
    s, b = P.fit(spec, ch.sizes[-1], 92, 92)
    M = P.Map(12 + (92 - (b[2] - b[0]) * s) / 2 - b[0] * s, 32, s)
    P.draw_flat(o, spec, sz, back, M, decos=False, guides=True)
    x0, y0, x1, y1 = d.box_mm(sz); (X0, Y0), (X1, Y1) = M.P((x0, y0)), M.P((x1, y1))
    if pi.final[1]: _img(o, _flat_rgb(pi.final[1], bhex), X0, Y0, X1 - X0, Y1 - Y0)
    else: _missing(o, X0, Y0, X1 - X0, Y1 - Y0, "FINAL ART MISSING")
    nk = d.neck_seam_mm(sz)
    NX, NY = M.P((0, nk))
    o.append(f'<circle cx="{f(NX)}" cy="{f(NY)}" r="0.8" fill="{RED}"/>')
    o.append(f'<rect x="{f(NX - 17)}" y="{f(NY - 3.4)}" width="15.6" height="2.8" fill="#FFFFFF" stroke="{RED}" stroke-width="0.15"/>')
    o.append(t(NX - 9.2, NY - 1.4, f"{ref} neck seam", 1.3, 700, RED, "middle"))
    o.append(dim(M.P((x1 + 10, nk)), M.P((x1 + 10, y0)), 0, f"{(y0 - nk) / 10:.1f}", 1.4, GUIDE))
    o.append(dim(M.P((x0, y1)), M.P((x1, y1)), 4, f"{(x1 - x0) / 10:.1f}", 1.4, GUIDE))
    o.append(dim(M.P((x0 - 5, y1)), M.P((x0 - 5, y0)), 0, f"{(y1 - y0) / 10:.1f}", 1.4, GUIDE))
    cxm = (x0 + x1) / 2
    if abs(cxm) > 0.5: o.append(dim(M.P((0, y1 + 8)), M.P((cxm, y1 + 8)), 0, f"{cxm / 10:.1f} from {ref}", 1.4, GUIDE))
    fb = spec.flat(ch.sizes[-1]); yl = max(M.P((0, fb.L))[1], M.P(fb.cuff_in)[1]) + 4
    o.append(t(58, yl, f"size {sz} · cm · scale 1:{1 / s:.0f} · top of the art measured from the {ref} neck seam (red dot)", 1.4, 400, MUTED, "middle"))
    # ---- per-size placement table
    y = yl + 5
    o.append(t(12, y, f"PLACEMENT PER SIZE (cm, from the {ref} neck seam)", 1.75, 700)); y += 3.6
    cols = [12, 26, 42, 58, 80]
    for x_, h_ in zip(cols, ["Size", "Art width", "Art height", "Top↓neck seam", f"{ref}→centre"]): o.append(t(x_, y, h_, 1.3, 700, MUTED))
    y += 3.2
    col = PROP if d.placement_proposed() else INK
    for j, z in enumerate(ch.sizes):
        a0, b0, a1, b1 = d.box_mm(z)
        if j % 2 == 0: o.append(f'<rect x="11" y="{f(y - 2.3)}" width="94" height="3.1" fill="{ALT}"/>')
        for i, v in enumerate([z, f"{(a1 - a0) / 10:.1f}", f"{(b1 - b0) / 10:.1f}", f"{(b0 - d.neck_seam_mm(z)) / 10:.1f}", f"{(a0 + a1) / 20:.1f}"]):
            o.append(t(cols[i], y, v, 1.45, 700 if (i == 0 or z == sz) else 400, INK if i == 0 else col))
        y += 3.1
    if d.placement_proposed(): o.append(t(12, y + 0.6, f"placement + size {TAG}", 1.45, 700, PROP))
    # ---- ink screens
    X = 114; RW = SW - 12 - X
    y = 33
    o.append(t(X, y, "INK SCREENS — in print order", 1.9, 700))
    o.append(t(SW - 12, y, f"{len(pi.inks) + (1 if pi.underbase else 0)} screens", 1.6, 700, MUTED, "end")); y += 3.6
    hc = [X, X + 5, X + 13, X + 44, X + 98, X + 117]
    for x_, h_ in zip(hc, ["#", "Ink", "", "Pantone", "Type", "Separation (black = ink)"]): o.append(t(x_, y, h_, 1.3, 700, MUTED))
    y += 1.4
    rows = []
    if pi.underbase: rows.append(dict(name=V("White underbase"), hex="#FFFFFF", halftone=False, sep=pi.underbase,
                                      pantone=V("white underbase ink (printer's standard, water-based)")))
    rows += pi.inks
    RH = 9.6
    for n, ink in enumerate(rows, 1):
        if n % 2 == 1: o.append(f'<rect x="{X - 1}" y="{f(y)}" width="{f(RW + 2)}" height="{RH}" fill="{ALT}"/>')
        cy = y + RH / 2 + 0.6
        o.append(t(hc[0], cy, str(n), 1.6, 700))
        sw_fill = ink["hex"] or "#FFFFFF"
        o.append(f'<rect x="{f(hc[1])}" y="{f(y + 1.6)}" width="6.4" height="6.4" fill="{sw_fill}" stroke="#999" stroke-width="0.2"'
                 + ("" if ink["hex"] else ' stroke-dasharray="0.6 0.4"') + "/>")
        para(o, hc[2], cy - 1.2 if len(wrap(val(ink["name"]) + (f"  {TAG}" if is_prop(ink["name"]) else ""), 30, 1.5)) > 1 else cy,
             ink["name"].text(), 30, 1.5, 2.4, 700, PROP if is_prop(ink["name"]) else INK)
        pl = wrap(ink["pantone"].text(), 52, 1.4)
        para(o, hc[3], cy - (len(pl) - 1) * 1.15, ink["pantone"].text(), 52, 1.4, 2.3, 700 if is_prop(ink["pantone"]) else 400,
             PROP if is_prop(ink["pantone"]) else INK)
        o.append(t(hc[4], cy, "halftone" if ink["halftone"] else "solid", 1.5, 700 if ink["halftone"] else 400))
        sep = ink["sep"]
        if sep and sep[1]:
            _img(o, _flat_rgb(sep[1]), hc[5], y + 0.8, 11, RH - 1.6, "#999", 0.15, False)
            para(o, hc[5] + 13, cy, os.path.basename(sep[0]), 38, 1.3, 2.1, 400, MUTED)
        elif sep:
            _missing(o, hc[5], y + 0.8, 11, RH - 1.6, "—"); para(o, hc[5] + 13, cy, f"MISSING: {sep[0]}", 38, 1.3, 2.1, 700, RED)
        else:
            o.append(t(hc[5], cy, f"not separated yet  {TAG}", 1.4, 700, PROP))
        y += RH
    y += 3
    # ---- process
    o.append(t(X, y, "PROCESS", 1.9, 700)); o.append(vt(SW - 12, y, V(f"method: {d.method}", is_prop(d.method_v)), 1.5, 600, INK, "end")); y += 3.6
    ink_type = next((v for lab, v in d.fields("decoration") if lab == "Ink type"), None)
    rows = ([["Ink type", ink_type]] if ink_type is not None else []) + [[lab, v] for lab, v in d.fields("print")]
    for lab, v in rows:
        sampling = lab == "Sampling"
        if sampling:
            n = len(wrap(v.text(), 133, 1.5))
            o.append(f'<rect x="{X - 1}" y="{f(y - 2.6)}" width="{f(RW + 2)}" height="{f(n * 2.5 + 1.4)}" fill="#FFF8E6" stroke="{INK}" stroke-width="0.25"/>')
        o.append(t(X, y, lab, 1.5, 700))
        y = vpara(o, X + 24, y, v, 140, 1.5, 2.5, 700 if sampling else 400) + 0.7
    y += 2.2
    # ---- art files: BOTH named; only the edited final is production art
    o.append(t(X, y, "ART FILES", 1.9, 700))
    o.append(t(SW - 12, y, "only the human-edited final is production art", 1.5, 700, RED, "end")); y += 2.4
    bw, bh = 40, min(34.0, SH - 30 - y)
    cells = [("HUMAN-EDITED FINAL — PRODUCTION ART", pi.final, GREEN, "print + separate from this file"),
             ("AI ORIGINAL — design history only", pi.original, MUTED, "NOT production art: never print or separate from it"),
             ("SEPARATIONS STACKED", None, GUIDE, f"the screens above, in print order, on the body colour ({val(spec.var['body']['colour'])})")]
    for k, (ttl, fl, colr, sub) in enumerate(cells):
        cx = X + k * (bw + 16)
        o.append(t(cx, y + 2.2, ttl, 1.35, 700, colr))
        iy = y + 3.6
        if k == 2:
            im = stacked(pi, bhex)
            if im: _img(o, im, cx, iy, bw, bh, colr, 0.25, False)
            else: _missing(o, cx, iy, bw, bh, "no separations yet")
        elif fl is None:
            _missing(o, cx, iy, bw, bh, "none (no AI original)") if k == 1 else None
        elif fl[1]:
            _img(o, _flat_rgb(fl[1], bhex), cx, iy, bw, bh, colr, 0.35 if k == 0 else 0.2, k == 1)
        else:
            _missing(o, cx, iy, bw, bh, "FILE MISSING")
        ty = iy + bh + 2.4
        if fl is not None:
            ty = para(o, cx, ty, f"file: {os.path.basename(fl[0])}", bw + 14, 1.3, 2.1, 700, INK)
            if fl[1]:
                w_, h_ = Image.open(fl[1]).size
                ty = para(o, cx, ty, f"{w_} x {h_} px", bw + 14, 1.3, 2.1, 400, MUTED)
        elif k == 1:
            ty = para(o, cx, ty, "art.original = null", bw + 14, 1.3, 2.1, 400, MUTED)
        para(o, cx, ty, sub, bw + 14, 1.3, 2.1, 400, MUTED)
    # ---- checks (bottom of the left column)
    y = SH - 16 - 2.6 * len(pi.checks())
    o.append(t(12, y, "FILE CHECKS", 1.6, 700)); y += 2.8
    for ok, txt in pi.checks():
        y = para(o, 12, y, ("OK  " if ok else "") + txt, 95, 1.35, 2.2, 700, GREEN if ok else RED) + 0.3
    return o
