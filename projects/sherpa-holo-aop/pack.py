"""Holo all-over-print sherpa jacket — the merged tech pack PDFs, two from one build (Rev A), the Pixel Sky fleece
pack shape (projects/pixel-sky-fleece/pack.py) with the jacquard + embroidery sections replaced by the print (P pages):
  HAKI_<STYLE>_RFQ_RevA.pdf       SUPPLIER copy for the RFQ: B1 brief first, no internal provenance
                                  (rfq_text_gate on the rendered text, red-then-green against the internal copy)
  HAKI_<STYLE>_TECHPACK_RevA.pdf  internal full pack = the same pages + P3 print derivation, Q3 decisions, R1 checks
Every number is read from a generated file (the pattern, out/print/print_stats.json, inputs/aop_print.json).
usage: python3 pack.py"""
import os, re, json
import cairosvg
from pypdf import PdfWriter, PdfReader
import sheet as SHT
from sheet import t, doc, INK, MUTED, RED, GREEN, ORANGE, SW, SH, embed
import pattern as PT, pattern_draw as PD
import factory_brief as FBR, factory_copy as FC
import labelsheet as LS
import fleece_aop as FL                      # the Pixel Sky block, print shell (alias FL keeps the page code readable)
TR = FL.TRIMS; TW = FL.TW                    # trim colours (inputs/trims.json): founder pick 11 Dec 2026 = all black
CO, CI = TR["collar_outer"]["name"], TR["collar_inner"]["name"]

STYLE = FL.STYLE; REV = FL.REV; DATE = FL.pack_date(); NAME = FL.NAME
SHT.FOOT = f"HAKI STUDIOS · {NAME} · {STYLE} · {REV} · {DATE}"
PROP = "#8A5A00"; ALT = "#F5F2EC"
OUT = "out"; PG = f"{OUT}/pages"; os.makedirs(PG, exist_ok=True)
SIZES = FL.SIZES
PS = json.load(open(f"{OUT}/print/print_stats.json")); AOP = json.load(open("inputs/aop_print.json"))
GRAD = PS.get("gradient"); ENG = bool(GRAD)
REP = int(PS["repeat_mm"])
TXTGATE = f"{OUT}/rfq_text_gate.json"
G = {sz: FL.draft(sz) for sz in SIZES}; gM, mM = G["M"]
CH = FL.chart(); MEAS = {sz: FL.measure(sz) for sz in SIZES}
CHECK = {sz: all(abs(MEAS[sz][0][k] / 10 - CH[k][2][SIZES.index(sz)]) <= CH[k][3] for k in CH) for sz in SIZES}
WALKS = {sz: all(tol is None or abs(a - b) <= tol for _, a, b, tol in MEAS[sz][1]) for sz in SIZES}
SHAPE = {sz: all(c[1] for c in FL.shape_checks(sz)) for sz in SIZES}
hexs = lambda c: "#%02X%02X%02X" % tuple(int(v) for v in c)
SHELL_RECORDED = "printed polyester sherpa, fibre content: mill to state"   # fibre % not recorded -> care label MISSING (LESSONS D7)
DIAG = AOP.get("diagonal")
PRINT_COLS = ([(f"Print stop {int(s['t'] * 100)} %", hexs(s["rgb"])) for s in GRAD] if ENG else
              [(f"Band colour {i + 1}", hexs(s["rgb"])) for i, s in enumerate(DIAG["stops"])] if DIAG else [("Print — average colour", hexs(PS["mean_rgb"]))])
COLOURS = [(f"Collar outer — {CO}", hexs(TR["collar_outer"]["rgb"])), (f"Collar inner — {CI}", hexs(TR["collar_inner"]["rgb"])),
           (f"Binding, tapes, facing, pocket zip tape — {TW}", hexs(TR["binding"]["rgb"])), (f"CF + pocket zip tape + teeth — {TR['zip']['name']}", hexs(TR["zip"]["rgb"])),
           (f"Zip pulls — {TR['pull']['name']}", hexs(TR["pull"]["rgb"]))]
TCX = "Pantone TCX to follow — until then match the hex shown and propose your nearest TCX / stock card"
CARE = "No garment wash. Care: cold machine wash inside out, no tumble dry (or low), do not iron the pile; final care text after the mill's fibre content and the wash test"
FITS = "Fit sample in M in a stock (plain) sherpa of the same pile height and weight as the quoted print quality — mandatory before the size set."
PILE = "sherpa pile ~8-10 mm"
PRINT_METHOD = "sublimation (or your print-on-pile method) on white / light polyester sherpa"
CLARITY = ("Print clarity on high pile is limited: fine speckle softens and the pile tips can show the base colour when "
           "brushed. A printed strike-off on the real sherpa is required before bulk; tell us the shortest pile that "
           "holds this detail.")
LADDER = [100, 200, 300, 500]
MODE = "internal"
def RFQ(): return MODE == "rfq"

def H(title, sub, page): return SHT.header(title, sub, page)
def wrap(s, n):
    out, line = [], ""
    for w in s.split():
        if len(line) + len(w) + 1 > n: out.append(line); line = w
        else: line = (line + " " + w).strip()
    return out + [line]
def para(o, x, y, s, n=110, size=1.75, col=INK, lh=3.1, w=400):
    for l in wrap(s, n): o.append(t(x, y, l, size, w, col)); y += lh
    return y
def img(o, path, x, y, w, crop=None):
    s, h = embed(path, crop=crop, w_mm=w, x=x, y=y); o.append(s); return h
def img_fit(o, path, x, y, w, hmax):
    from PIL import Image
    im = Image.open(path); r = im.height / im.width; ww = min(w, hmax / r); return img(o, path, x + (w - ww) / 2, y, ww)
def blank(o, x, y, w): o.append(f'<line x1="{x}" y1="{y + 0.6}" x2="{x + w}" y2="{y + 0.6}" stroke="{MUTED}" stroke-width="0.15"/>')
def zebra(o, i, y, h, x0=11, x1=None):
    if i % 2 == 0: o.append(f'<rect x="{x0}" y="{y - 2.6}" width="{(x1 or SW - 11) - x0}" height="{h}" fill="{ALT}"/>')
def print_desc():
    if DIAG: return f"all-over diagonal rainbow holographic print, bands at {DIAG['band_angle_deg']:.0f}°, {REP} mm repeat, continuous"
    return (f"all-over print, {REP} mm repeat" + (", colour gradient engineered per panel (shoulder to hem)" if ENG else ", continuous"))

# ---------------------------------------------------------------- T pages
def p_cover(index):
    o = [f'<rect width="{SW}" height="{SH}" fill="#FFFFFF"/>', t(14, 22, "HAKI STUDIOS", 3.0, 700, MUTED), t(14, 34, NAME, 7.0, 700),
         t(14, 41.5, f"Style {STYLE} · {REV} · {DATE} · sizes XS–3XL · base M · mm unless marked · first sample: fit sample in M (T3)", 2.4, 400, MUTED),
         f'<line x1="14" y1="45" x2="{SW-14}" y2="45" stroke="{INK}" stroke-width="0.4"/>']
    o.append(t(SW - 14, 22, ("REQUEST FOR QUOTATION" if RFQ() else "INTERNAL TECH PACK"), 3.0, 700, RED if not RFQ() else INK, "end"))
    o.append(t(SW - 14, 30, "Prepared for:", 2.2, 600, MUTED, "end")); blank(o, SW - 74, 36, 60)
    img_fit(o, "inputs/mockup.png", 14, 50, 60, 62); o.append(t(14, 116, "DESIGN MOCKUP (front)", 1.9, 700))
    img_fit(o, f"{OUT}/flat_front.png", 78, 52, 118, 52); o.append(t(78, 108, "FRONT — drawn from the pattern (M), print painted on", 1.9, 700))
    img_fit(o, f"{OUT}/flat_back.png", 78, 116, 118, 52); o.append(t(78, 172, "BACK — print continued, no back motif", 1.9, 700))
    ix = 204; o.append(t(ix, 54, "CONTENTS", 2.8, 700)); y = 60
    for name, pg in index: o.append(t(ix, y, name, 1.75)); o.append(t(SW - 14, y, str(pg), 1.75, 600, MUTED, "end")); y += 3.3
    y += 2.5; o.append(t(ix, y, "KEY SPECS", 2.4, 700)); y += 4.2
    for a, b_, c_ in [("Shell", f"polyester sherpa, {PILE.replace('sherpa ', '')}", PROP), ("Print", print_desc(), PROP),
                      ("Method", "sublimation / print on pile — strike-off first", PROP),
                      ("Collar", f"9 cm stand, {TW} taslan outer / {CI.split(' plain')[0]} sherpa inner", PROP), ("Edges", f"{TW} binding; elastic cuffs", PROP),
                      ("Closures", "CF zip + 2 vertical zip pockets", PROP), ("Fit", "block + pile ease, confirmed", INK)]:
        o.append(t(ix, y, a, 1.75, 400, MUTED)); o.append(t(ix + 15, y, b_, 1.55, 600, c_)); y += 3.4
    o.append(t(ix, y + 1.2, "Amber = proposed — confirm; black = confirmed (Haki Studios).", 1.5, 400, MUTED))
    o.append(t(SW - 14, SH - 8, SHT.FOOT, 1.8, 400, MUTED, "end"))
    return o

def notes():
    bag = gM["P02"].note.replace(" [proposed]", "")
    return [("1", f"Stand collar 9 cm: outer {CO} (C01), inner {CI} (C02), seamed at the top edge, turned; {TW} piping (BD3) in the neck seam, visible 8 mm. The collar is NOT printed."),
            ("2", f"CF zip: {TR['zip']['name']} #5 coil, separating, {TR['pull']['name']} pull, hem binding edge to collar top − 5 mm; zip tape covered inside by a {TW} taslan facing strip (Z01)."),
            ("3", f"Shell: {print_desc()} on body + sleeves (B01, F01, F02, S01, S02) — P pages. Bindings, tapes, facings and the collar are plain."),
            ("4", f"Vertical zip pockets {FL.PKT_L/10:.1f} cm, {TW} tape, {TR['pull']['name']} pulls; bound slit with a taslan facing (factory to recommend). Tricot bags (P02): {bag}."),
            ("5", f"Hem: {TW} binding {FL.BIND_W/10:.1f} cm finished, encloses the cut edge (no rib); ends turned in at the zip."),
            ("6", f"Cuffs: {TW} binding channel with {FL.CUFF_EL_W/10:.0f} cm elastic, gathers the sleeve opening to chart H."),
            ("7", "No embroidery and no appliqué: the print is the only decoration."),
            ("8", f"Unlined: sherpa reverse inside (reverse photo asked, F2–F3); seams per T7. Neck seam covered inside by the {TW} taslan neck tape NT1 ({FL.NECKT_W/10:.1f} cm), carrying the main + size label and the hanger loop P04 (T6).")]

def p_flats():
    o = H("FLATS + CONSTRUCTION", "Size M, drawn from the pattern pieces with the print painted on. Amber = proposed — confirm.", "T2")
    img_fit(o, f"{OUT}/flat_front.png", 12, 30, 190, 82); img_fit(o, f"{OUT}/flat_back.png", 12, 116, 190, 82)
    o.append(t(12, 30, "FRONT", 2.2, 700)); o.append(t(12, 116, "BACK — print continued, no motif", 2.2, 700))
    y = 32; tx = 208
    for n, s_ in notes():
        o.append(f'<circle cx="{tx}" cy="{y - 0.8}" r="2.0" fill="#FFFFFF" stroke="{INK}" stroke-width="0.25"/>' + t(tx, y, n, 1.8, 700, INK, "middle"))
        y = para(o, tx + 4, y, s_, 54, 1.55, PROP, 2.85) + 1.8
    if ENG: para(o, tx, y + 1, "Flats show the sleeves spread; the gradient on the sleeves is set for the arm hanging at the side (P2), so bands line up with the body when worn.", 54, 1.45, MUTED, 2.7)
    return o

def p_pom():
    o = H("SIZE CHART + HOW TO MEASURE", "cm, garment flat. ½ = half measurement. Amber rows = proposed — confirm. Points of measure: key on the right.", "T3")
    hd = ["", "Point of measure", "How measured"] + SIZES + ["Tol"]; cx = [12, 17, 50, 100, 109, 118, 127, 136, 145, 154, 164]
    for x_, h_ in zip(cx, hd): o.append(t(x_, 31, h_, 1.6, 700, MUTED))
    order = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "P", "M", "Q", "R"]
    for i, k in enumerate(order):
        nm, how, vals, tol, src = CH[k]; y = 36 + i * 4.1; pr = "PROPOSED" in src
        zebra(o, i, y, 4.1, 11, 172); col = PROP if pr else INK
        o.append(t(cx[0], y, k, 1.75, 700, col)); o.append(t(cx[1], y, nm[:24], 1.55, 600, col)); o.append(t(cx[2], y, how[:40], 1.3, 400, MUTED))
        for j, v in enumerate(vals): o.append(t(cx[3 + j], y, f"{v:g}", 1.6, 700 if SIZES[j] == "M" else 400, col))
        o.append(t(cx[10], y, f"±{tol:g}", 1.45, 400, MUTED))
    y = 36 + len(order) * 4.1; zebra(o, len(order), y, 4.1, 11, 172)
    o.append(t(cx[0], y, "H2", 1.75, 700, PROP)); o.append(t(cx[1], y, "Sleeve opening, stretched", 1.55, 600, PROP)); o.append(t(cx[2], y, "½, cuff edge, elastic fully stretched", 1.3, 400, MUTED))
    o.append(t(cx[3], y, "TBD — factory to measure at the fit sample  [proposed]", 1.55, 600, PROP))
    yk = y + 5
    tx = 176; y = 33; o.append(t(tx, y, "HOW TO MEASURE", 2.1, 700)); y += 4
    for l, c_ in [("Garment flat, zip closed, no tension. Measure at the BASE OF THE PILE (the knitted ground), not at the pile surface.", INK),
                  ("Half measurements (½) straight across the flat garment. Sleeve G includes the cuff binding. Length A cropped at the hip as the mockup.", INK),
                  (f"Rows M, Q, R and H2 are proposed — confirm. Binding width tolerance set to ±{CH['Q'][3]:g} cm: a pile edge cannot be measured closer.", PROP),
                  (FITS, RED)]:
        y = para(o, tx, y, l, 66, 1.6, c_, 3.0, 700 if c_ == RED else 400) + 1.0
    if not RFQ():
        y += 1.5; y = para(o, tx, y, "PATTERN CHECK (internal) — every size measured off the drafted pieces vs this chart (chart · seam walks · shape)", 66, 1.6, INK, 3.0, 700)
        for j, sz in enumerate(SIZES):
            ok = CHECK[sz] and WALKS[sz] and SHAPE[sz]; o.append(t(tx + j * 15, y, f"{sz} " + ("pass" if ok else "FAIL"), 1.4, 700, GREEN if ok else RED))
        y += 3.6; para(o, tx, y, f"Block = Pixel Sky fleece (Drum Island + pile ease {', '.join(f'{k} +{v:g}' for k, v in FL.EASE_CM.items())} cm), unchanged.", 70, 1.4, MUTED, 2.7)
    o.append(t(12, yk, "POINTS OF MEASURE — key on the size-M front flat (letters = chart rows; not for scaling)", 1.7, 700))
    img_fit(o, f"{OUT}/measure_key.png", 12, yk + 2, 200, SH - yk - 12)
    return o

def _draw(o, g, codes, x0, y0, wmax, s, lw=0.3, tm=1.2, gap=4):
    x, y, rowh = x0, y0, 0.0
    for code in codes:
        pc = g[code]; b = PT.cut_poly(pc).bounds; w, h = (b[2] - b[0]) * s, (b[3] - b[1]) * s
        if x + w > x0 + wmax: x = x0; y += rowh + gap; rowh = 0
        X = (lambda xx0, b0: (lambda q: xx0 + (q - b0) * s))(x, b[0]); Y = (lambda yy0, b1: (lambda q: yy0 + (q - b1) * s))(y, b[1])
        o += PD.piece_svg(pc, X, Y, s, label=True, size="M", lw=lw, text_mm=tm)
        x += w + gap; rowh = max(rowh, h)
    return y + rowh

def p_pieces():
    o = H("PATTERN — pieces + cut list (size M)", "Seam allowance included; dashed = sew line; slits = notches; red box = pocket zip opening; ⊕ = drill holes.", "T4")
    y1 = _draw(o, gM, ["B01", "F01", "F02", "S01", "S02"], 12, 30, 190, 0.062, 0.3, 1.1)
    _draw(o, gM, ["C01", "C02", "Z01", "P02", "P04", "BD1", "BD2", "BD3", "NT1"], 12, y1 + 6, 190, 0.062, 0.26, 0.9, 5)
    tx = 206; o.append(t(tx, 31, "CUT LIST — per jacket", 2.3, 700))
    hd = ["Code", "Piece", "Cut", "Material"]; cx = [tx, tx + 9, tx + 39, tx + 50]
    for x_, h_ in zip(cx, hd): o.append(t(x_, 35.5, h_, 1.55, 700, MUTED))
    for i, code in enumerate(FL.ORDER):
        pc = gM[code]; y = 39.5 + i * 3.5; zebra(o, i, y + 0.2, 3.5, tx - 1)
        o.append(t(cx[0], y, code, 1.45, 700)); o.append(t(cx[1], y, pc.name.replace(" (wearer's)", "")[:22], 1.4))
        o.append(t(cx[2], y, pc.qty.replace(" (2 pairs)", ""), 1.4)); o.append(t(cx[3], y, (pc.material.split(" — ")[0] + " " + pc.material.split(" — ")[-1][:24]).split(" (")[0].rstrip(" ,"), 1.35, 400, PROP))
    y = 39.5 + len(FL.ORDER) * 3.5 + 3
    for l in (["Printed panels B01 F01 F02 S01 S02: engineered print — print each panel", f"to its print file ({PS['dpi']} dpi, P1), then cut on the cut line."] if ENG else
              ["Printed panels B01 F01 F02 S01 S02: cut from the printed roll", f"(continuous {REP} mm repeat), grain + print upright."]) + [
              f"SA {PT.SA_STD/10:.1f} cm; binding joins 0; collar top edge {PT.SA_EDGE/10:.1f}.",
              f"NT1 neck tape: {gM['NT1'].edges[0].length/10:.1f} cm (= neck seam, M)  [proposed — confirm].",
              "Files: DXF per size + all sizes (AAMA layers),", "1:1 plot PDF size M."]:
        o.append(t(tx, y, l, 1.4, 400, PROP if "proposed" in l else MUTED)); y += 3.1
    return o

def p_bom():
    o = H("BILL OF MATERIALS + TRIMS + COLOUR STANDARD", "Per jacket, size M. Lengths read from the pattern. Fabric = piece area ÷ (150 cm width × 80 % marker) — replace with your marker.", "T5")
    qty = lambda pc: int(pc.qty.split()[0]) * (2 if "pair" in pc.qty and "(" not in pc.qty else 1)
    area = lambda codes: sum(PT.cut_poly(gM[c]).area * qty(gM[c]) for c in codes) / 1e6 / (1.5 * 0.8)
    zip_l = gM["F01"].edges[0].length + FL.COLLAR_H - 5
    rows = [("Shell — printed sherpa", f"Polyester sherpa, white / light ground for print, {PILE}, ~ 300 g/m²; {print_desc()}; fibre content: mill to state (F2–F3)", f"{area(['B01','F01','F02','S01','S02']):.2f} m" + (" (printed per panel)" if ENG else "")),
            ("Collar inner", f"Plain sherpa, {CI.split(' plain')[0]} (same pile), not printed", f"{area(['C02']):.2f} m"),
            ("Collar outer + zip facing + loop", f"Nylon taslan, {TW}: collar outer, zip facing, hanger loop", f"{area(['C01']):.2f} + {area(['Z01','P04']):.2f} m"),
            ("Binding", f"{TW.capitalize()} taslan, cross-cut, {FL.BIND_CUT:.0f} mm cut, {FL.BIND_W:.0f} mm finished: hem {mM['hem_len']/10:.0f} cm, cuffs 2 × {mM['sleeve_open']/10:.0f} cm, collar piping {mM['Ln']/10:.0f} cm", "1 set"),
            ("Neck tape NT1", f"{TW.capitalize()} taslan, {FL.NECKT_CUT:.0f} mm cut, {FL.NECKT_W:.0f} mm finished, over the neck seam inside; carries main + size label + hanger loop", f"{gM['NT1'].edges[0].length/10:.1f} cm"),
            ("Cuff elastic", f"{FL.CUFF_EL_W:.0f} mm woven elastic, {mM['el_cuff']/10:.1f} cm + 1.5 overlap (M)", "2"),
            ("CF zip", f"#5 coil, separating, {TR['zip']['name']} tape + teeth, {TR['pull']['name']} pull, {zip_l/10:.0f} cm (M)", "1"),
            ("Pocket zips", f"#3 coil, {TW} tape, {TR['pull']['name']} pull, {FL.PKT_L/10:.1f} cm opening", "2"),
            ("Pocketing", "Tricot fleece 160 g/m², black; fibre content: supplier to state", f"{area(['P02']):.2f} m"),
            ("Seam tape", f"{TW.capitalize()} taslan 15 mm, over the body seams (unlined) — or flatlock, factory to recommend (T7)", "~ 6 m"),
            ("Thread — seams", "Polyester core-spun Tex 27, tonal to the print + overlock", "~ 400 m"),
            ("Labels + packing", "Main + size label, care / content / COO label, hangtag, polybag — T6", "1 set")]
    for x_, h_ in zip([12, 60, 228], ["Item", "Description", "Qty / consumption"]): o.append(t(x_, 32, h_, 1.75, 700, MUTED))
    y = 36.5
    for i, (a, b_, q) in enumerate(rows):
        lines = wrap(b_ + "  [proposed — confirm]", 150)
        zebra(o, i, y - 0.4, 3.3 * len(lines) + 0.9)
        o.append(t(12, y, a, 1.65, 700))
        for j, l in enumerate(lines): o.append(t(60, y + j * 3.3, l, 1.55, 400, PROP))
        o.append(t(228, y, q, 1.6, 600)); y += 3.3 * len(lines) + 1.1
    y += 3; o.append(t(12, y, "COLOUR STANDARD", 2.0, 700)); o.append(t(48, y, TCX + "  [proposed — confirm]", 1.5, 600, PROP)); y += 4
    for i, (nm, hx) in enumerate(COLOURS):
        x = 12 + (i % 4) * 70; yy = y + (i // 4) * 4.4
        o.append(f'<rect x="{x}" y="{yy - 2.6}" width="6" height="3.2" fill="{hx}" stroke="#999" stroke-width="0.15"/>')
        o.append(t(x + 8, yy, f"{hx}  {nm}", 1.45)); o.append(t(x + 8, yy + 2.1, "TCX: ____________", 1.3, 400, MUTED))
    y += 10.5; y = para(o, 12, y, "Print colours: P1 (match the printed strike-off to the colour stops, not the hex alone). Trims: lab dips / stock cards, daylight photos next to the TCX card, ruler in shot.  [proposed — confirm]", 170, 1.5, PROP, 2.8)
    y += 1.5; o.append(t(12, y, "PER SIZE (cm) — read from the pattern", 1.8, 700)); y += 3.6
    hd = ["Size", "CF zip", "Hem binding", "Cuff binding", "Cuff elastic", "Collar / neck", "Neck tape", "Pocket opening"]
    for j, h_ in enumerate(hd): o.append(t(12 + j * 28, y, h_, 1.5, 700, MUTED))
    for i, sz in enumerate(SIZES):
        g, mt = G[sz]; y += 3.2
        vals = [sz, (g["F01"].edges[0].length + FL.COLLAR_H - 5) / 10, mt["hem_len"] / 10, mt["sleeve_open"] / 10, (mt["el_cuff"] + 15) / 10, mt["Ln"] / 10, g["NT1"].edges[0].length / 10, FL.PKT_L / 10]
        for j, v in enumerate(vals): o.append(t(12 + j * 28, y, v if isinstance(v, str) else f"{v:.1f}", 1.5, 700 if sz == "M" or j == 0 else 400))
    return o

def _label_cache():
    """the Haki main label rendered once (pdftoppm). Boxes without poppler: use the committed render in inputs/."""
    import shutil
    c = os.path.join("out", "labels_cache"); os.makedirs(c, exist_ok=True)
    src = "inputs/main-label-6.5x2cm-white_p1_300.png"; dst = os.path.join(c, os.path.basename(src))
    if not os.path.exists(dst) and shutil.which("pdftoppm") is None and os.path.exists(src): shutil.copy(src, dst)

def p_labels():
    _label_cache()
    o = H("T6 · LABELS + PACKAGING", "Main label = Haki Studios standard label (art right, 1 : 1, file in the zip labels/). Care label: fibre not confirmed yet. RN / manufacturer ID follow from Haki Studios. Positions on the finished garment.", "T6")
    img_fit(o, f"{OUT}/labels_key.png", 12, 30, 125, 60); o.append(t(12, 30, "BACK VIEW (inside positions shown through)", 1.7, 700))
    rows = [("1  Main label", "Haki standard, 6.5 × 2 cm, white, woven, flat (art right)", f"inside back neck: centred at CB on the neck tape NT1 ({FL.NECKT_W/10:.1f} cm {TW} taslan), sewn down on all 4 sides; the 2 cm label is taller than the tape — centre it on the tape", False),
            ("1  Size label", "woven, size only", "folded, centred under the main label, caught in the main label's lower seam", True),
            ("1  Hanger loop", f"P04, {TW} taslan, {gM['P04'].note.split(':')[0]}", "CB, caught under the neck tape above the main label", True),
            ("2  Care / content / COO", "Haki standard care label " + LS.MISSING, "inside the wearer's LEFT side seam, ~10 cm above the hem binding, text reading down", True),
            ("Hangtag", "Haki hangtag, supplied or sourced (F2–F3)", "through the hanger loop with string / pin; never through the printed face", True)]
    y = 96
    for x_, h_ in zip([12, 52, 120], ["Item", "What", "Placement"]): o.append(t(x_, y, h_, 1.65, 700, MUTED))
    for i, (a, b_, c_, pp) in enumerate(rows):
        ls_ = wrap(c_ + "  [proposed — confirm]", 92); y += 4.6; zebra(o, i, y, 3.0 * len(ls_) + 1.6, 11, 196)
        o.append(t(12, y, a, 1.6, 700)); o.append(t(52, y, b_[:70], 1.5, 400, (PROP if pp else INK) if "MISSING" not in b_ else LS.AMBER))
        for j, l in enumerate(ls_): o.append(t(120, y + j * 3.0, l, 1.5, 400, PROP))
        y += 3.0 * (len(ls_) - 1)
    y += 8; o.append(t(12, y, "CARE / CONTENT / COO LABEL — Haki standard care label " + LS.MISSING, 2.0, 700, LS.AMBER)); y += 4
    y = para(o, 14, y, "The shell fibre % is not known yet (mill to state, F2–F3). Sublimation needs polyester; Haki standard care labels exist for cotton blends only, so a new care label follows once the fibre is stated. Do not print a care label until then.", 170, 1.55, INK, 2.9) + 0.6
    for l in [f"Other components: collar outer nylon taslan · collar inner [mill to state] · binding + tapes nylon taslan · pocketing [supplier to state] · RN / manufacturer ID [to follow] · Style {STYLE}", CARE + "."]:
        y = para(o, 14, y, l + "  [proposed — confirm]", 170, 1.55, PROP, 2.9) + 0.6
    y += 3; o.append(t(12, y, "PACKAGING", 2.0, 700)); y += 4
    for l in ["Hangtag + one clear polybag per piece, printed suffocation warning; size sticker on the bag.",
              "Fold: zip closed; fold advised by the factory so the pile is not crushed (F2–F3).",
              "Carton: export carton; pieces per carton and size packing — please propose; carton marks to follow (style, colour, size breakdown, qty, carton n / N)."]:
        y = para(o, 14, y, "•  " + l + "  [proposed — confirm]", 170, 1.55, PROP, 2.9) + 0.6
    tx = 145; ty = 34; o.append(t(tx, ty, "ON THE BACK VIEW", 1.8, 700)); ty += 4
    for l in ["1 = main + size label + hanger loop, CB inside the neck,", "     on the neck tape NT1 (T7: neck seam).",
              "2 = care / content / COO label, wearer's left side seam,", "     inside, ~10 cm above the hem binding.", "Back view: wearer's left = viewer's left."]:
        o.append(t(tx, ty, l, 1.6)); ty += 3.2
    o += LS.panel(200, 58, 86, SHELL_RECORDED, f"Position: CB inside the neck, centred on the neck tape NT1 ({FL.NECKT_W/10:.1f} cm) — the label is taller than the tape [proposed — confirm].",
                  "Position: wearer's left side seam, inside, ~10 cm above the hem binding.")[0]
    return o

def p_seams():
    o = H("T7 · SEAMS, STITCHES + ASSEMBLY", "Per seam: stitch type, finish, stitches per inch. All proposed — confirm or recommend your method for this pile. SPI: factory to state.", "T7")
    rows = [("Shoulder, side + underarm, armhole", "4-thread overlock", f"{TW} taslan tape 15 mm over the seam, edge-stitched both sides — or flatlock: which do you recommend on this pile?"),
            ("Collar top edge (C01 + C02)", "lockstitch, seamed + turned", f"top edge SA {PT.SA_EDGE/10:.1f} cm; topstitch close to the edge"),
            ("Neck seam (collar + piping BD3 + body)", "lockstitch", f"inside: neck tape NT1 {FL.NECKT_W/10:.1f} cm over the seam, edge-stitched both sides, zip to zip; main + size label + hanger loop caught at CB"),
            ("Hem binding BD1", "lockstitch with binder / folder (or coverstitch)", f"{FL.BIND_W/10:.1f} cm finished, encloses the cut edge; ends turned in at the zip"),
            ("Cuff binding BD2", "lockstitch with binder / folder", f"channel with {FL.CUFF_EL_W/10:.0f} cm elastic; elastic ends overlapped 1.5 cm"),
            ("CF zip", "lockstitch, zip edge-stitched", "facing strip Z01 over the zip tape inside, edge-stitched; zip runs hem binding edge to collar top − 5 mm"),
            ("Pocket zip slits", "lockstitch, zip edge-stitched", "bound slit with a taslan facing (factory to recommend); bag P02 sewn round the opening"),
            ("Bar-tacks", "bar-tack", "pocket zip ends (top + bottom), CF zip bottom, hanger loop, cuff elastic join"),
            ("Pile shaving", "—", "seam, binding and zip allowances: factory to advise")]
    for x_, h_ in zip([12, 72, 122, 262], ["Seam", "Stitch type", "Finish", "SPI"]): o.append(t(x_, 33, h_, 1.75, 700, MUTED))
    y = 38
    for i, (a, b_, c_) in enumerate(rows):
        lines = wrap(c_ + "  [proposed]", 92); zebra(o, i, y - 0.3, 3.3 * len(lines) + 1.4)
        o.append(t(12, y, a, 1.6, 700)); o.append(t(72, y, b_, 1.5, 400, PROP))
        for j, l in enumerate(lines): o.append(t(122, y + j * 3.3, l, 1.5, 400, PROP))
        o.append(t(262, y, "factory to state", 1.45, 400, MUTED)); y += 3.3 * len(lines) + 1.6
    y += 4; o.append(t(12, y, "ASSEMBLY ORDER", 2.0, 700)); y += 4
    for i, s_ in enumerate([(f"Print each panel to its {PS['dpi']} dpi print file (P1), set the print, brush the pile; cut on the cut line." if ENG else "Print the roll, set the print, brush the pile; cut the panels with the print upright."),
                            "Pocket slits + zips + bags on F01 / F02.", "Shoulders; collar C01 + C02 seamed at the top edge and turned; collar + piping BD3 to the neckline.",
                            "Neck tape NT1 over the neck seam inside, with the main + size label and the hanger loop P04 at CB.", "Sleeves set in; side + underarm seams in one; seams finished per the table.",
                            "CF zip + facing strips Z01; hem binding BD1; cuff bindings BD2 with elastic.", "Care label in the wearer's left side seam; bar-tacks; pile brushed up; QC (T3 tolerances); hangtag; pack (T6)."]):
        o.append(t(14, y, f"{i + 1:02d}  {s_}", 1.6, 400, PROP)); y += 3.4
    o.append(t(14, y + 1.5, "Assembly order and stitch types are proposals — please confirm or send yours.", 1.5, 600, PROP))
    return o

# ---------------------------------------------------------------- P pages (all-over print)
def p_p1():
    o = H("P1 · ALL-OVER PRINT — method, repeat, colours", f"Body + sleeves printed ({print_desc()}); collar, bindings, tapes and facings plain. [proposed — confirm feasibility, F2–F3]", "P1")
    y = 33; o.append(t(12, y, "METHOD", 2.4, 700)); y += 5
    for s_, col in [(f"Print: {PRINT_METHOD}. Print on the knitted sherpa before cutting, then brush the pile so it stands up again.  [proposed — confirm]", PROP),
                    (CLARITY, RED),
                    (f"Repeat: one tile = {REP} × {REP} mm finished, joins invisibly on all four sides (checked on a 3 × 3 repeat, P2). "
                     f"Print file {PS['repeat_file']} = {PS['print_px']} × {PS['print_px']} px at {PS['dpi']} dpi.  [proposed — confirm the repeat size at the strike-off]", PROP),
                    ((f"Colour gradient: the repeat is coloured by height on the worn jacket, from the shoulder (0 %) to the hem (100 %), using the stops below. "
                      f"Each panel is printed to its own print file ({PS['dpi']} dpi, artwork only, transparent outside the 12 mm bleed; size M in this pack for the strike-off and prototype, the size set follows approval); sleeves follow the arm hanging at the side, so the bands meet the body when worn. "
                      f"If you can only print a continuous roll, tell us (F2–F3): we then choose one stop colour or a roll-width gradient.") if ENG else
                     ((f"One colourway, continuous repeat: rainbow bands rising to the right at about {DIAG['band_angle_deg']:.0f}°, running on across every seam of the repeat. "
                       "Print the roll, cut the panels with the print upright (bands rising to the wearer's left on the front view). No engineered placement needed.") if DIAG else
                      "One colourway, continuous repeat: print the roll, cut anywhere with the print upright. No engineered placement needed."), PROP),
                    ("Detail resolution: the repeat comes from our design render at about "
                     f"{PS['source_mm_per_px']:.1f} mm per pixel and is upsampled to {PS['dpi']} dpi. The strike-off decides whether this detail reads on the pile "
                     "or a designer redraws it finer; send photos before any change.", INK)]:
        y = para(o, 12, y, s_, 120, 1.7, col, 3.05) + 1.6
    y += 1; o.append(t(12, y, "PRINT COLOURS" + (" — gradient stops (shoulder → hem)" if ENG else " — band colours across one repeat" if DIAG else ""), 2.2, 700)); o.append(t(110, y, "match on the printed sherpa, daylight, ruler in shot  [proposed — confirm]", 1.5, 600, PROP)); y += 4.6
    for i, (nm, hx) in enumerate(PRINT_COLS):
        x = 12 + (i % 3) * 62; yy = y + (i // 3) * 4.4
        o.append(f'<rect x="{x}" y="{yy - 2.6}" width="6" height="3.2" fill="{hx}" stroke="#999" stroke-width="0.15"/>'); o.append(t(x + 8, yy, f"{nm}  {hx}   TCX: ________", 1.55))
    y += 4.4 * ((len(PRINT_COLS) + 2) // 3) + 2
    if ENG:
        bar_w, bar_h = 120, 6
        for i in range(60):
            tt = i / 59; c = _stop(tt); o.append(f'<rect x="{12 + i * bar_w / 60:.2f}" y="{y}" width="{bar_w / 60 + 0.05:.2f}" height="{bar_h}" fill="{hexs(c)}"/>')
        o.append(t(12, y + bar_h + 3, "shoulder 0 %", 1.4, 400, MUTED)); o.append(t(12 + bar_w, y + bar_h + 3, "hem 100 %", 1.4, 400, MUTED, "end"))
        y += bar_h + 6
    tx = 206; ty = 33; o.append(t(tx, ty, "REPEAT TILE (1 : 1 not to scale)", 2.0, 700))
    img_fit(o, f"{OUT}/print/{PS['repeat_file']}", tx, ty + 3, 78, 78)
    ty += 86; o.append(t(tx, ty, "FILES IN THE ZIP (print/)", 1.8, 700)); ty += 3.6
    for l in [PS["repeat_file"], f"{STYLE}_AOP_repeat_3x3_preview.png"] + ([f"{STYLE}_PRINT_<piece>_M_{PS['dpi']}dpi.png (panel PRINT files)", f"{STYLE}_PREVIEW_<piece>_<size>.png (previews, not for print)"] if ENG else [f"{STYLE}_PRINT_<piece>_<size>.png (placement previews)"]):
        o.append(t(tx, ty, l, 1.3)); ty += 3.0
    return o

def _stop(tt):
    ts = [s["t"] for s in GRAD]; cs = [s["rgb"] for s in GRAD]
    for i in range(len(ts) - 1):
        if ts[i] <= tt <= ts[i + 1]:
            f = (tt - ts[i]) / (ts[i + 1] - ts[i]); return [cs[i][k] + f * (cs[i + 1][k] - cs[i][k]) for k in range(3)]
    return cs[-1]

def p_p2():
    o = H("P2 · PRINT LAYOUT — panels, size M", "Each panel: cut line (black) + 12 mm print bleed (grey). " + ("Engineered: print each panel to its file; every size has its own file." if ENG else "Plain repeat: placement preview only, cut from the printed roll."), "P2")
    xs = [(12, "F02", "F02 front right"), (64, "F01", "F01 front left"), (116, "B01", "B01 back"), (186, "S01", "S01 sleeve right"), (240, "S02", "S02 sleeve left")]
    for x, code, lab in xs:
        w = 66 if code == "B01" else 50
        img_fit(o, f"{OUT}/print/{STYLE}_PREVIEW_{code}_M.png", x, 34, w, 120); o.append(t(x, 32, lab, 1.6, 700))
    o.append(t(12, 162, "REPEAT CHECK — 3 × 3 tiles: no join line may show", 1.8, 700))
    img_fit(o, f"{OUT}/print/{STYLE}_AOP_repeat_3x3_preview.png", 12, 164, 36, 36)
    para(o, 56, 168, f"Panel sizes incl. bleed (M): " + ", ".join(f"{k.split('_')[0]} {v['width_mm']} × {v['height_mm']} mm" for k, v in PS["previews"].items() if v["size"] == "M") + ".", 140, 1.5, INK, 2.8)
    return o

def p_p3():
    o = H("P3 · PRINT DERIVATION (internal)", f"How the repeat was made from the picked mockup ({AOP['source']}): local image maths only, no API calls.", "P3")
    img_fit(o, f"{OUT}/derive/mockup_crop_box.png", 12, 30, 90, 90); o.append(t(12, 124, f"crop box {AOP['crop_box']} (red) · zip column x {AOP['zip_x']}", 1.5, 400, MUTED))
    img_fit(o, f"{OUT}/derive/crop.png", 108, 30, 50, 50); o.append(t(108, 84, "raw crop (not seamless)", 1.5, 400, MUTED))
    img_fit(o, f"{OUT}/derive/tile_3x3.png", 164, 30, 90, 90); o.append(t(164, 124, "tile 3 × 3 (seamless)", 1.5, 400, MUTED))
    y = 132
    for s_ in [f"Window: the {AOP['crop_box'][2] - AOP['crop_box'][0]} px square on the body with the fewest hard edges (edge density {AOP['edge_density']}) and no seam line (line score {AOP['line_score']}).",
               f"Shading out (heavy blur divided out), mean colour back in; overlap cross-fade, variance-preserving. Repeat seam score {PS['seam_score']} (≤ {PS['seam_max']}; raw crop ~1.8).",
               f"Scale: chest flat (M) = {CHEST_FRAC_TXT()} of the frame width → {AOP['mm_per_px']} mm/px → {REP} mm repeat [proposed].",
               (f"Gradient: body colour per height, range ΔE {AOP['gradient_info']['range_de']} > {18} → engineered gradient, {len(GRAD)} stops." if ENG else
                f"Gradient: range ΔE {AOP['gradient_info']['range_de'] if AOP.get('gradient_info') else '—'}, height R² {AOP['gradient_info'].get('height_r2') if AOP.get('gradient_info') else '—'} → not engineered."
                + (f" Diagonal bands: chroma coherence {DIAG['coherence']}, normal {DIAG['normal']} → field g(({DIAG['a']}x + {DIAG['b']}y) mod {DIAG['N']}), colours from the most colourful strip across the bands, pile detail {128} px tiled." if DIAG else "")),
               f"Trims from trims.json: collar outer {CO}, collar inner {CI} (read off the pick), bindings / zips / pulls {TW}. Dragon, Pixel Sky clouds + two-tone, bird and sparkles not used."]:
        y = para(o, 12, y, "•  " + s_, 170, 1.6, INK, 3.0) + 0.6
    return o
def CHEST_FRAC_TXT():
    import derive_tile as DT
    return f"{DT.CHEST_FRAC:.2f}"

# ---------------------------------------------------------------- F pages: strike-off + factory questions
def p_f1():
    o = H("F1 · STRIKE-OFF + WASH TEST — please answer before bulk", f"{NAME} ({STYLE}) · what we need from the factory", "F1")
    y = 34
    def h2(s):
        nonlocal y; o.append(t(12, y, s, 3.0, 700)); y += 5
    def line(s, col=INK, x=16, size=2.1):
        nonlocal y
        for l in wrap(s, 150): o.append(t(x, y, l, size, 400, col)); y += 3.6
    h2("1  Print strike-off on the real sherpa — first, before any bulk")
    line(f"Print the repeat ({PS['repeat_file']})" + (" and the size-M front-right panel layout" if ENG else "") + " on the quoted sherpa, set and brushed as in bulk.")
    line(CLARITY, RED)
    line("Send back: (a) photos straight-on in daylight + one raking-light close-up, ruler in shot; (b) the same after brushing;")
    line("(c) how far the print reaches into the pile (cut a tuft, photo of the side); (d) colour vs the stops on P1;")
    line("(e) your price per metre (roll) or per panel set (engineered), and the strike-off cost + lead time.")
    y += 2; h2("2  Wash test of the printed strike-off")
    line("Wash per your care recommendation x 5: shrinkage % (warp / weft), colour fastness (trim colour onto the print and the print onto the collar inner), pile matting, print loss at the pile tips. Photos before / after.")
    line(CARE + "  [proposed — confirm]", PROP, size=1.9)
    y += 2; h2("3  Trims")
    line(f"Stock cards or lab dips for the {TW} taslan (collar, binding, tape, facing), the {CI} for the collar inner, {TR['zip']['name']} coil zips and pulls (T5).")
    return o

FQ = [("Printed sherpa", [
        "Can you print an all-over design on polyester sherpa with this pile (sublimation or another print-on-pile method)? Which method do you recommend?",
        "Engineered print: can you print each pattern panel to its own layout (one file per panel and size)? If not, can you print a continuous roll?" if ENG else
        "Continuous roll print: what is your MOQ in metres for one design? Do you print in-house or subcontract?",
        "What is the longest pile that still holds a fine speckle print? Do you shear the pile before printing?",
        "Fabric: fibre content in %, pile type (curly or straight), pile height in mm, weight in g/m², usable width in cm, shrinkage in % warp and weft, colourfastness rating after printing.",
        "Does the pile show the ground colour at the tips after brushing (grin-through)? How do you limit it?",
        "Which file format and resolution do you want for print (we supply PNG at 150 dpi; higher on request)?",
        f"Can you dye or source the plain {CI} for the collar inner, same pile?",
        "Please send a daylight photo of the reverse of a similar printed sherpa with a ruler in shot. Is the reverse acceptable as the inside face of an unlined jacket?",
        "What are the price and lead time in days for a print strike-off on this sherpa?"]),
      ("Collar, bindings, zips, pockets, seams", [
        f"Can you source a smooth {CO} for the collar outer? MOQ and lead time?",
        "Can you make a stand collar with a taslan outer and a sherpa inner and the zip running to the top? What construction do you suggest?",
        "Can you bind the hem and cuffs (with an elastic channel) and pipe the neck seam with {TW} taslan bias binding on this pile? Do you shave the pile in the binding allowance?",
        f"{TW.capitalize()} taslan for binding, tape and facing: in stock? MOQ?",
        f"{TR['zip']['name'].capitalize()} separating coil CF zip and coil pocket zips, {TR['pull']['name']} pulls: stock or custom? Please send stock colour cards. MOQ and lead time?",
        "Can you set the CF zip on this pile without pile catching in the coil (for example by shaving the zip allowance)? Do you recommend a zip garage at the collar top?",
        "Can you make a vertical zip pocket with a slit opening in this pile? Which slit finish do you recommend?",
        "Seams: do you recommend overlock plus taslan tape, or flatlock, on this pile? What stitches per inch do you use for each seam?"]),
      ("Labels and packing", [
        "Can you make the woven main and size labels and the printed care/content/COO label? MOQ?",
        "Can you supply the hangtag and polybag? Which fold do you recommend so the pile is not crushed?"]),
      ("Samples, price, timing", [
        "Fit sample in M in a plain stock sherpa of the same pile height and weight as the quoted quality: cost and lead time in days?",
        "Printed prototype in M: cost and lead time in days?",
        "Price per piece at each quantity on the quote sheet, with sampling, print set-up and screen / file charges listed separately from bulk.",
        "Bulk lead time from approval, your factory closure dates for Chinese New Year, and your latest approval date for goods to land in Ohio in early April.",
        "Please also tell us the seam allowance and shrinkage % you used on the samples."])]

def p_fq(groups, start, page, cont=False):
    o = H(f"{page} · FACTORY QUESTIONS" + (" (continued)" if cont else ""), "Please answer each with YES / NO, or a value plus a unit. Write in the right-hand column or reply by email quoting the number.", page)
    y = 33; n = start
    for gname, qs in groups:
        o.append(t(12, y, gname.upper(), 2.1, 700)); y += 4.4
        for q in qs:
            lines = wrap(q, 128); h = max(len(lines) * 3.1, 6.2) + 1.6; zebra(o, n, y, h)
            o.append(t(13, y, f"{n}.", 1.7, 700))
            for j, l in enumerate(lines): o.append(t(19, y + j * 3.1, l, 1.65))
            o.append(t(214, y, "YES / NO", 1.5, 600, MUTED)); blank(o, 230, y + 3.0, 55)
            y += h + 0.6; n += 1
        y += 2
    return o

def f_pages():
    return [p_fq(FQ[:2], 1, "F2"), p_fq(FQ[2:], 1 + sum(len(q) for _, q in FQ[:2]), "F3", True)]

# ---------------------------------------------------------------- Q pages
def p_q1():
    o = H("Q1 · REQUEST FOR QUOTATION — please quote and fill in", "We ask you to name the prices. Detailed questions: F2–F3. Amber = proposed — confirm.", "Q1")
    y = 33; o.append(t(12, y, "PLEASE QUOTE", 2.4, 700)); y += 4.6
    for x_, h_ in zip([12, 120, 150], ["Item", "Price (state currency)", "Lead time (days)"]): o.append(t(x_, y, h_, 1.6, 700, MUTED))
    items = [("1  Print strike-off", "repeat" + (" + front-right panel F02, size M" if ENG else ", 1 m") + " on the quoted sherpa, photographed flat with a ruler; then the wash test (F1 §2)"),
             ("2  Fit sample, size M", FITS.replace(" — mandatory before the size set.", "")),
             ("3  Printed prototype, size M", "full jacket in the printed sherpa, from our files")]
    for i, (a, b_) in enumerate(items):
        y += 5.6; zebra(o, i, y, 7.6, 11, 186)
        o.append(t(12, y, a, 1.65, 700)); para(o, 14, y + 2.6, b_, 140, 1.35, MUTED, 2.3)
        blank(o, 120, y, 26); blank(o, 150, y, 30); y += 2.4
    y += 9; o.append(t(12, y, "BULK — price per piece, FOB origin port  [proposed — confirm]", 2.0, 700)); y += 4.4
    o.append(t(12, y, "Quantity (pcs)  [proposed — confirm]", 1.55, 700, MUTED))
    for j, q in enumerate(LADDER): o.append(t(70 + j * 29, y, f"{q}", 1.7, 700, PROP))
    y += 5; o.append(t(12, y, "Printed sherpa jacket" + (" (engineered print)" if ENG else ""), 1.55))
    for j in range(len(LADDER)): blank(o, 70 + j * 29, y, 24)
    y += 5
    for l in ["Sampling, print set-up and file charges listed separately from bulk. " + ("Engineered print: please price per panel set and per size, not only per piece." if ENG else ""),
              "Size ratio: quote per size run across XS–3XL; ratio to follow  [proposed — confirm]."]:
        y = para(o, 12, y, l, 105, 1.55, PROP, 2.9)
    tx = 192; ty = 33; o.append(t(tx, ty, "PLEASE TELL US", 2.4, 700)); ty += 4.6
    for q in ["MOQ per colourway (pcs)", "MOQ per order (pcs)", "MOQ, printed sherpa (m / pcs)", "Print method you propose",
              "Sample lead time incl. the strike-off (days)", "Bulk lead time incl. printing (days)",
              "Chinese New Year: last working day before", "Chinese New Year: first working day after",
              "Pile height you propose (mm)", "Fabric weight you propose (g/m²)", "Print in-house or subcontracted?", "Payment terms"]:
        o.append(t(tx, ty, q, 1.5)); blank(o, tx + 62, ty, 31); ty += 4.25
    y = max(y, ty) + 3
    o.append(t(12, y, "TERMS + RETURN", 2.0, 700)); y += 4
    for l in ["Incoterm: FOB origin port. Payment terms: per your standard — please state. Samples to: Haki Studios, Ohio (address with the order).  [proposed — confirm]",
              "Reply by: ________________          Colour standard: T5 + P1 (" + TCX + ").  [proposed — confirm]"]:
        y = para(o, 12, y, l, 175, 1.55, PROP, 2.9)
    y += 1.5; o.append(t(12, y, "ATTACHED", 2.0, 700)); y += 3.8
    for l in ["This PDF · pattern/: DXF per size + all sizes (AAMA, mm), 1:1 plot PDF size M",
              "print/: repeat tile at print size, 3 × 3 repeat preview, panel layouts per piece + size · labels/: main label 1:1"]:
        o.append(t(12, y, l, 1.5)); y += 3.2
    return o

def qopen():
    return [("Decide with the factory", [
                "Print method on this pile (sublimation or other) and the pile height that holds the detail — F2–F3 q1, q3.",
                ("Engineered per-panel print, or a continuous roll (then: one stop colour or a roll-width gradient) — F2–F3 q2." if ENG else "Roll MOQ and in-house vs subcontracted print — F2–F3 q2."),
                "Shell fabric: fibre content, pile, weight, width, shrinkage; is the reverse acceptable inside an unlined jacket — F2–F3 q4, q8.",
                "Seams: overlock + taslan tape or flatlock; pile shaving in seam / binding / zip allowances.",
                "Collar construction: taslan outer, sherpa inner, zip to the top. Trim colours: your stock cards.",
                "Labels, hangtag, polybag, fold and carton packing (T6)."]),
            ("Haki Studios will send", [
                "Pantone TCX for each trim colour (T5); print colour approval on the strike-off against P1.",
                "Label artwork, care label once the fibre is known, RN / manufacturer ID, carton marks; size ratio; reply-by date; sample address."]),
            ("Decided at sampling", [
                FITS, "Print strike-off: detail on the pile, colour vs P1, grin-through after brushing; wash test (F1).",
                f"Repeat size ({REP} mm proposed) judged on the strike-off.", "Stretched sleeve opening (T3 H2) measured on the fit sample."])]

def p_q2():
    o = H("Q2 · OPEN POINTS", "What is still open in this pack and where it gets decided. Everything amber in the pack is proposed — confirm.", "Q2")
    y = 34
    for gname, items in qopen():
        o.append(t(12, y, gname.upper(), 2.3, 700)); y += 4.8
        for s_ in items: y = para(o, 14, y, "•  " + s_, 165, 1.7, PROP if gname != "Decided at sampling" else INK, 3.1) + 1.0
        y += 3
    return o

def p_q3():
    o = H("Q3 · DECISIONS LOG (internal)", "Brief and founder answers that shaped this pack; what is still proposed.", "Q3")
    y = 34
    for s_, col in [("Founder brief 11 Dec 2026: sherpa jacket in the Pixel Sky fleece style; shell = all-over print that looks like the holographic card (seed.png); the dragon removed.", GREEN),
                    ("Block, pile ease, collar, zips, bindings, pockets = Pixel Sky fleece (fit confirmed 21 Oct 2026). Jacquard clouds + bird NOT used. Embroidered sparkles OFF (the print is the motif).", GREEN),
                    (f"Picked mockup: {AOP['source']} → repeat + {'engineered gradient' if ENG else 'plain repeat'} (P3).", INK),
                    (f"Founder pick (Run 3, 11 Dec 2026): all trims {TW} (collar outer, collar binding, hem + cuff binding, CF zip + puller, pocket zips + pullers); collar lining {CI} read off the reference {hexs(TR['collar_inner']['rgb'])}.", GREEN),
                    (f"Repeat size {REP} mm read from the mockup's proportion — proposed, judged at the strike-off.", PROP),
                    ("Print method (sublimation on polyester pile) and the pile height: mill decision after the strike-off.", PROP),
                    ("Care label: fibre unknown → MISSING until the mill states it (LESSONS D7).", PROP),
                    ("PS-22..26 holds from the Pixel Sky pack (pile ease fit, collar grading, grade steps) carry over unchanged.", PROP)]:
        y = para(o, 14, y, "•  " + s_, 170, 1.6, col, 2.9) + 0.8
    return o

def p_r1():
    o = H("R1 · LESSONS CHECKS — before delivery", "Every check that applies to this product, with its result. Numbers from the generated files.", "R1")
    tg = json.load(open(TXTGATE)) if os.path.exists(TXTGATE) else None
    rows = [("C1–C3", "Pattern shape checks (neck scoop, SA) + seam walks", "all sizes, incl. neck tape NT1 vs neck seam", all(SHAPE.values()) and all(WALKS.values())),
            ("C2", "Half measures converted", "chart vs pattern all sizes", all(CHECK.values())),
            ("AOP-1", "Repeat joins invisibly (seam score)", f"seam score {PS['seam_score']} ≤ {PS['seam_max']} (print_stats.json; raw crop ~1.8)", PS["seam_score"] <= PS["seam_max"]),
            ("AOP-2", "Previews: every printed panel, every size" + ("; M print files at the print dpi" if ENG else ""), f"{len(PS['previews'])} previews = {len(FL.PRINTED)} × {len(SIZES)}" + (f"; {len(PS['print_panels'])} print files @ {PS['dpi']} dpi" if ENG else ""), (len(PS['print_panels']) == len(FL.PRINTED) if ENG else True) and len(PS["previews"]) == len(FL.PRINTED) * len(SIZES)),
            ("AOP-3", "No paid API in the build", "derive_tile / flats / print / pack: local maths only (test_sherpa_aop)", "DONE"),
            ("A7", "IP: copyrighted character?", "dragon removed; abstract holographic speckle only", "DONE"),
            ("A10", "Low-res source stated", f"P1 states {PS['source_mm_per_px']:.1f} mm/px source, upsampled to {PS['dpi']} dpi", "DONE"),
            ("C6/C7", "Proposed values marked; drafted not fitted", "amber everywhere; fit sample required", "DONE"),
            ("D1", "Every page rendered", "prev_*.png both copies", "DONE"), ("D2", "PDF recompressed", "finish.py writes the _small PDFs", "DONE"),
            ("D7", "Care label never guessed", "fibre unknown → MISSING", "DONE"),
            ("RFQ", "Supplier copy: no internal text (rfq_text_gate)", (f"{tg['rfq_hits']} hits in the RFQ copy; same gate finds {tg['internal_hits']} in the internal copy (red-then-green)") if tg else "not run yet (first pass)", bool(tg and tg["ok"]) if tg else None)]
    y = 34
    for x_, h_ in zip([12, 34, 112, 250], ["Lesson", "Check", "Evidence", "Result"]): o.append(t(x_, y, h_, 1.8, 700, MUTED))
    for i, (a, b_, c, ok) in enumerate(rows):
        y += 5.0
        if i % 2 == 0: o.append(f'<rect x="11" y="{y - 3.4}" width="{SW - 22}" height="5.0" fill="{ALT}"/>')
        o.append(t(12, y, a, 1.65, 700)); o.append(t(34, y, b_, 1.55)); o.append(t(112, y, c[:100], 1.45, 400, MUTED))
        lab_, col_ = ("DONE", MUTED) if ok == "DONE" else (("PASS", GREEN) if ok else (("OPEN", ORANGE) if ok is None else ("FAIL", RED)))
        o.append(t(250, y, lab_, 1.7, 700, col_))
    y += 6; o.append(t(12, y, "PASS / FAIL = measured from the generated files. DONE = a process step (no file to measure).", 1.5, 400, MUTED))
    return o

# ---------------------------------------------------------------- supplier-copy text gate
BANNED_PDF = [r"factory\.json", r"gates?_", r"\bgates?\b", r"LESSONS", r"[Ff]ounder", r"\bIP\b", r"Claude", r"\.py\b", r"\.json\b",
              r"inputs/", r"Drum Island", r"Pixel Sky", r"Mandy", r"[Jj]acquard", r"\bbird\b", r"[Dd]ragon", r"Gemini", r"\bAI\b",
              r"\bTD\b", r"\bPS-\d", r"seam score", r"internal\)", r"\bAPI\b", r"seed\.png"]
def text_hits(pdf):
    hits = []
    for i, pg in enumerate(PdfReader(pdf).pages, 1):
        tx = pg.extract_text() or ""
        for pat in BANNED_PDF:
            for m in re.finditer(pat, tx): hits.append((i, pat, tx[max(0, m.start() - 30): m.end() + 30].replace("\n", " ")))
    return hits

# ---------------------------------------------------------------- B1 factory brief
RFQ_FILE = f"HAKI_{STYLE}_RFQ_{REV.replace(' ', '')}.pdf"
def _flat(path):
    def draw(x, y, w, h):
        o = []; img_fit(o, path, x, y, w, h); return "".join(o)
    return draw
def brief_spec(n_pages):
    poms = []
    for k, (nm, how, vals, tol, src) in CH.items():
        poms.append(dict(code=k, name=nm + (" ½" if how.startswith("1/2") else ""), value=f"{vals[SIZES.index('M')]:g} cm", tol=f"±{tol:g}", proposed="PROPOSED" in src))
    deco = [dict(element="All-over print", method="sublimation / print on pile", size=f"{REP} mm repeat" + (", gradient" if ENG else ""),
                 placement="body + sleeves (B01 F01 F02 S01 S02); P1-P2", proposed=True)]
    return dict(
        name=NAME, style=STYLE, rev=REV, date=DATE, garment="tops",
        colourways=[dict(name=("holographic gradient print" if ENG else "diagonal rainbow holographic print" if DIAG else "holographic speckle print") + f", {TW} collar + binding + zips", tcx=None, proposed=True)],
        sizes=list(SIZES), base_size="M", qty="please quote at " + " / ".join(str(q) for q in LADDER) + " pcs, all sizes", sample_due=None,
        flats_layout="stack", flats=[("FRONT (M)", _flat(f"{OUT}/flat_front.png")), ("BACK (M)", _flat(f"{OUT}/flat_back.png"))],
        measurements=FBR.pick_measurements("tops", poms), chart_ref="T3",
        materials=[("Shell", f"polyester sherpa, {PILE}, ~ 300 g/m², {print_desc()}"),
                   ("Collar", f"{FL.COLLAR_H/10:.0f} cm stand: {CO} outer, {CI} inner (not printed)"),
                   ("Binding", f"{TW} taslan, cross-cut, {FL.BIND_W/10:.1f} cm finished (hem, cuffs)"),
                   ("Zips", f"CF #5 coil separating, {TR['zip']['name']}, {TR['pull']['name']} pull; 2 pocket zips #3 coil {TW}, {FL.PKT_L/10:.1f} cm"),
                   ("Labels", f"main + size label on the {TW} neck tape, care / content / origin label, hangtag (T6)")],
        must_dos=["Print strike-off on the real sherpa first: print clarity on high pile is limited; photos with a ruler before bulk.",
                  "Fit sample in M first, in a plain sherpa of the same pile and weight, before the size set.",
                  "Measure at the base of the pile (the knitted ground), never at the pile surface.",
                  (f"Print each panel to its own {PS['dpi']} dpi print file (size M here); bands must meet across the side seams." if ENG else "Cut the panels from the printed roll with the print upright."),
                  f"Hem and cuffs: {TW} binding {FL.BIND_W/10:.1f} cm finished, enclosing the cut edge (no rib); {FL.CUFF_EL_W/10:.0f} cm elastic in the cuff channel."],
        decoration=deco, changed_since="your last pack", changed=[],
        questions=["Which print method do you propose on this pile, and what pile height holds the detail?",
                   ("Can you print engineered panels (one file per panel and size)?" if ENG else "What is your roll MOQ in metres?"),
                   "Please state the shell fibre content and the weight you will use.",
                   f"Please propose your nearest TCX for the {TW} trims and the {CI}.",
                   "Confirm the price and the date for the print strike-off and the fit sample in M (quote sheet)."],
        full_pack=dict(file=RFQ_FILE, rev=REV, pages=n_pages))

def render(pages, out):
    w = PdfWriter(); tag = os.path.basename(out).split("_")[2].lower()
    for i, pg in enumerate(pages, 1):
        svg = pg if isinstance(pg, str) else doc(pg); pdf = f"{PG}/{tag}_p{i:02d}.pdf"; cairosvg.svg2pdf(bytestring=svg.encode(), write_to=pdf)
        if os.environ.get("PACK_PREVIEWS", "1") == "1":
            cairosvg.svg2png(bytestring=svg.encode(), write_to=f"{PG}/prev_{tag}_p{i:02d}.png", output_width=2000)
        w.append(PdfReader(pdf))
    w.write(out); print("pages", len(pages), out, round(os.path.getsize(out) / 1e6, 1), "MB")

def build_mode(mode):
    global MODE
    MODE = mode
    names = ["T1 Cover", "Q1 Request for quotation", "T2 Flats + construction", "T3 Size chart + how to measure", "T4 Pattern pieces + cut list",
             "T5 BOM + trims + colour standard", "T6 Labels + packaging", "T7 Seams, stitches + assembly", "P1 Print method, repeat, colours",
             "P2 Print layout (M)", "F1 Strike-off + wash test", "F2–F3 Factory questions", "Q2 Open points"]
    if RFQ(): names = ["B1 Factory brief (one page)"] + names
    if not RFQ(): names += ["P3 Print derivation (internal)", "Q3 Decisions log (internal)", "R1 Checks (internal)"]
    index, k = [], 1
    for n in names: index.append((n, k)); k += 2 if n.startswith("F2") else 1
    pages = [p_cover(index), p_q1(), p_flats(), p_pom(), p_pieces(), p_bom(), p_labels(), p_seams(), p_p1(), p_p2(), p_f1()] + f_pages() + [p_q2()]
    if not RFQ(): pages += [p_p3(), p_q3(), p_r1()]
    if RFQ(): pages = [FBR.render_svg(brief_spec(len(pages) + 1))] + pages
    out = f"{OUT}/HAKI_{STYLE}_{'RFQ' if RFQ() else 'TECHPACK'}_{REV.replace(' ', '')}.pdf"
    render(pages, out); return out, len(pages)

def build():
    for sz in SIZES: assert CHECK[sz] and WALKS[sz] and SHAPE[sz], f"pattern QA failed {sz}"
    assert PS["seam_score"] <= PS["seam_max"], "repeat join visible"
    rfq, n_r = build_mode("rfq"); inn, n_i = build_mode("internal")
    hr, hi = text_hits(rfq), text_hits(inn)
    json.dump(dict(ok=not hr and len(hi) > 0, rfq_hits=len(hr), internal_hits=len(hi), rfq=[list(h) for h in hr][:50], internal_sample=[list(h) for h in hi][:10]),
              open(TXTGATE, "w"), indent=1, ensure_ascii=False)
    for h in hr: print("RFQ TEXT GATE:", h)
    assert hi, "rfq_text_gate found nothing in the INTERNAL copy — the gate is blind (red-then-green failed)"
    assert not hr, f"rfq_text_gate: {len(hr)} internal strings in the supplier copy"
    _, n_i = build_mode("internal")                    # rebuild so R1 shows this run's gate result
    print("rfq_text_gate ok:", len(hi), "hits in internal, 0 in RFQ")
    br = FBR.build_brief(brief_spec(n_r), OUT, FC.pdf_texts(inn), BANNED_PDF)
    print("FACTORY BRIEF 1 page:", br["pdf"], "leak", br["leak_gate"]["factory_hits"], "/", br["leak_gate"]["internal_hits"])
    return rfq, inn

if __name__ == "__main__":
    build()
