"""Thermal family: crew-neck waffle-knit long sleeve (families/thermal/family.yaml + variants/*.yaml).

Kept inside families/thermal/ so it lands without touching engine/ (engine/family/build.py and Spec.flat only know the
tee today). It reuses the engine's loader, rev gate, supplier gate and the tee page functions, and adds:

  ThermalFlat   the tee block geometry with a SET-IN long sleeve; the cuff + hem rib heights are chart Q + R
  K1            fabric + rib spec (waffle blank, neck / cuff / hem rib, fabric tests)
  K2            seam-by-seam stitch schedule with ISO 4915 stitch classes
  Q1            final inspection: AQL 0 / 2.5 / 4.0, ISO 2859-1 sampling plans, defect lists
  T5            a knit-top bill of materials (one rib row per rib trim)

Every number on a page is read from family.yaml / the variant / the chart; proposed values print amber.
When engine/family/build.py learns `family: thermal` (page_set + Spec.flat dispatch) this module is what it calls.

  build(variant_path) -> dict(spec, pdf, pages, out, rev_gate, supplier)     (same shape as engine family.build.build)
"""
import io, os, re, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ENGINE = os.path.join(ROOT, "engine")
if ENGINE not in sys.path: sys.path.insert(0, ENGINE)

import cairosvg                                                   # noqa: E402
from pypdf import PdfReader, PdfWriter                            # noqa: E402
from family.spec import Spec, SpecError, V, val, is_prop          # noqa: E402
from family.tee_block import TeeFlat                              # noqa: E402
from family import tee_pages as TP                                # noqa: E402
from family.build import rev_gate, shrink                         # noqa: E402
from family.draw import PROP, ALT, GUIDE, para, vpara, wrap, badge  # noqa: E402
from sheet import t, doc, SW, SH, INK, MUTED                      # noqa: E402

FAMILY = "thermal"
RIB_CODES = dict(cuff="Q", hem="R")          # chart codes of the finished cuff + hem rib heights


# ----------------------------------------------------------------------------- block
class ThermalFlat(TeeFlat):
    """TeeFlat with a set-in long sleeve (block drop_shoulder: false) and the rib heights read from the chart:
    sl_hem_h = cuff rib height (chart Q), hem_h = hem rib height (chart R). The block's sleeve_hem_cm / body_hem_cm
    must equal them (one number, one place: a block that disagrees with the chart is refused)."""

    def __init__(self, spec, size):
        ch = spec.chart
        miss = [c for c in RIB_CODES.values() if c not in ch.poms]
        if miss: raise SpecError(f"pom_chart is missing POM code(s) {miss} that the thermal block needs (Q cuff rib, R hem rib height)")
        blk = spec.tree.get("block", {})
        if val(blk.get("drop_shoulder"), True):
            raise SpecError("thermal block: drop_shoulder must be false (set-in long sleeve)")
        super().__init__(spec, size)
        for code, key in ((RIB_CODES["cuff"], "sleeve_hem_cm"), (RIB_CODES["hem"], "body_hem_cm")):
            if abs(float(val(blk.get(key), -1)) * 10 - ch.mm(code, size)) > 0.05:
                raise SpecError(f"thermal block: block.{key} ({val(blk.get(key))} cm) must equal chart {code} "
                                f"{ch[code].name} at {size} ({ch.mm(code, size) / 10:g} cm)")
        self.sl_hem_h = ch.mm(RIB_CODES["cuff"], size)
        self.hem_h = ch.mm(RIB_CODES["hem"], size)


class ThermalSpec(Spec):
    def __init__(self, family_dir, variant_path, **kw):
        super().__init__(family_dir, variant_path, **kw)
        fam = val(self.tree.get("family"))
        if fam != FAMILY: raise SpecError(f"{family_dir}/family.yaml says family: {fam}; the thermal module builds family: {FAMILY}")

    POM_VALUES = re.compile(r"\.poms\.\w+\.values(\[\d+\])?$")

    def proposed(self):
        """the engine list without the raw per-cell POM entries: the chart is proposed cell by cell (so T3 shows each
        cell amber), and the engine already lists it once per POM via chart.derived_cells() ("POM A Body length")"""
        out = []
        for v in super().proposed():
            if self.POM_VALUES.search(v.path or ""): continue
            rp = self._readable_path(v.path or "")
            out.append(v if rp == v.path else V(v.v, v.proposed, v.source, v.note, rp))
        return out

    LIST_ITEM = re.compile(r"^(ribs|fabric_tests|stitch_schedule)\[(\d+)\]\.(\w+)$")
    DEFECT = re.compile(r"^quality\.defects\.(critical|major|minor)\[(\d+)\]$")
    FIELD_NAMES = {"iso": "stitch class (ISO 4915)", "spi": "stitches per inch", "type": "rib type"}

    def _readable_path(self, p):
        """F1 labels come from the yaml path (engine open_items: group = first part, label = the rest). The thermal-only
        lists would read 'type', 'iso', 'defects · major[5]'; give them the row's own name instead. Only the copy that
        F1 lists is renamed; the spec tree keeps its paths."""
        m = self.LIST_ITEM.match(p)
        if m:
            top, i, k = m.group(1), int(m.group(2)), m.group(3)
            row = self.tree[top][i]
            name = val(row.get({"ribs": "area", "fabric_tests": "test", "stitch_schedule": "seam"}[top]))
            name = f"{name} rib" if top == "ribs" else name
            grp = {"ribs": "rib trims", "fabric_tests": "fabric tests", "stitch_schedule": "stitch schedule"}[top]
            return f"{grp}.{name} — {self.FIELD_NAMES.get(k, k)}".replace("_", " ") if "." not in str(name) else p
        m = self.DEFECT.match(p)
        if m: return f"quality.{m.group(1)} defect {int(m.group(2)) + 1}"
        return p

    def flat(self, size):
        cache = self.__dict__.setdefault("_flats", {})
        if size not in cache: cache[size] = ThermalFlat(self, size)
        return cache[size]


# ----------------------------------------------------------------------------- tee-page text that names the tee
# The tee page functions print a few tee-only words. Each pair is replaced on the finished page; fix_text() fails
# loudly if a tee string it expects is gone (the engine changed: update the pair, do not let tee words leak).
TEXT_SUBS = [
    (" · tee family · ", " · thermal family · "),
    ("tee family block", "thermal family block"),
    ("body / sleeve hem", "hem rib / cuff rib"),
    ("Mandy's format (hoodie spec 57cf6d91); tee tolerances never recorded", "Haki proposal for the thermal block; no factory tolerances recorded"),
    (" — sizes derived from the recorded change", " — proposed size run, every size"),   # F1: no recorded change here
]
T3_TEE_NOTE = ("Tolerances follow Mandy's own chart format (hoodie spec 57cf6d91: ½ chest ±1, bottom ±1, front neck drop ±0.5); "
               "the tee tolerances were never recorded — confirm.")


def fix_text(o):
    return [_sub(s) for s in o]


def _sub(s):
    for a, b in TEXT_SUBS: s = s.replace(a, b)
    return s


def p_pom(spec):
    """T3 from the tee page, with the tee tolerance note (the paragraph p_pom draws last) swapped for the family's own"""
    o = TP.p_pom(spec)
    n = len(wrap(T3_TEE_NOTE, 270, 1.5))
    tail = o[-n:]
    if "Mandy" not in tail[0]:
        raise SpecError("thermal T3: the tee POM page no longer ends with its tolerance note — update families/thermal/thermal_family.py")
    y = float(re.search(r' y="([-\d.]+)"', tail[0]).group(1))
    o = o[:-n]
    note = spec.tree["pom_chart"].get("tolerance_note")
    if note is not None: vpara(o, 12, y, note, 270, 1.5, 2.6)
    return o


# ----------------------------------------------------------------------------- new pages
def chart_cm(spec, code):
    """'6 cm (chart Q)' — one size or the range when graded"""
    ch = spec.chart; p = ch[code]; vs = sorted({p.cm(s) for s in ch.sizes})
    num = f"{vs[0]:g}" if len(vs) == 1 else f"{p.cm(ch.base):g} at {ch.base} ({vs[0]:g}-{vs[-1]:g})"
    return V(f"{num} cm finished (chart {code})", any(p.cells[s].proposed for s in ch.sizes))


def _waffle(o, x, y, w, h, cell):
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#F4F1EA" stroke="{INK}" stroke-width="0.25"/>')
    nx, ny = int(w // cell), int(h // cell)
    for i in range(nx):
        for j in range(ny):
            o.append(f'<rect x="{x + i * cell + 0.5:.2f}" y="{y + j * cell + 0.5:.2f}" width="{cell - 1:.2f}" height="{cell - 1:.2f}" '
                     f'fill="#E3DDCF" stroke="#B9B0A0" stroke-width="0.15"/>')


def _rib(o, x, y, w, h, k):
    """k x k rib schematic: k wales knit (raised), k purl (sunk)"""
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#C9C1B1" stroke="{INK}" stroke-width="0.25"/>')
    wale = 1.2; i = 0; xx = x
    while xx + wale <= x + w + 0.01:
        if (i // k) % 2 == 0:
            o.append(f'<rect x="{xx:.2f}" y="{y}" width="{wale - 0.2:.2f}" height="{h}" fill="#EFEADF" stroke="#9E9483" stroke-width="0.1"/>')
        xx += wale; i += 1


def _rib_k(rib):
    m = re.match(r"\s*(\d)x\1", str(val(rib.get("type"), "")))
    return int(m.group(1)) if m else 1


def p_fabric(spec):
    fam = spec.tree; b = fam["blank"]
    o = TP.H(spec, "FABRIC + RIB — waffle knit body, rib neck / cuffs / hem", "The blank and every rib trim. Heights are read from the chart (T3). Drawings are schematic, not to scale.", "K1")
    _waffle(o, 14, 34, 34, 24, 4.0); o.append(t(31, 62, "WAFFLE (body)", 1.6, 700, INK, "middle"))
    ribs = fam.get("ribs") or []
    for i, r in enumerate(ribs[:3]):
        x = 54 + i * 22; k = _rib_k(r)
        _rib(o, x, 34, 18, 24, k); o.append(t(x + 9, 62, f"{val(r['area']).upper()} {k}x{k}", 1.5, 700, PROP if is_prop(r.get("type")) else INK, "middle"))
    o.append(t(14, 66, "Schematic: waffle cells and k x k rib (k wales up, k down).", 1.4, 400, MUTED))
    rows = [[k.replace("_", " ").capitalize(), v, val(getattr(v, "source", None), "") or (val(getattr(v, "note", None), "") or "")]
            for k, v in b.items()]
    y = TP.table(o, 124, 33, [("Blank", 0, 24), ("Spec", 26, 76), ("Note / source", 104, 56)], rows, 1.5, 3.9)
    y = max(y, 72) + 4
    o.append(t(12, y, "RIB TRIMS", 2.2, 700)); y += 4.2
    rrows = [[val(r["area"]), r.get("type", V("—")), r.get("fibre", V("—")), chart_cm(spec, val(r["height_pom"])),
              r.get("length", V("—")), r.get("stretch", V("—"))] for r in ribs]
    y = TP.table(o, 12, y, [("Rib", 0, 14), ("Type", 15, 22), ("Fibre", 38, 36), ("Height", 75, 40), ("Cut length", 116, 66), ("Stretch + recovery", 183, 90)],
                 rrows, 1.5, 3.9)
    tests = fam.get("fabric_tests") or []
    if tests:
        y += 4; o.append(t(12, y, "FABRIC TESTS (send results with the swatch / lab dip)", 2.2, 700)); y += 4.2
        TP.table(o, 12, y, [("Test", 0, 40), ("Method", 42, 110), ("Pass", 154, 118)],
                 [[val(r["test"]), r["method"], r["pass"]] for r in tests], 1.5, 3.9)
    return o


STITCH_POS = {   # stitch_schedule pos -> anchor on the front flat (function of the block); x > 0 = wearer's left
    "neck": lambda fl: (fl.neck2 * 0.45, fl.fnd + fl.band * 0.5),
    "back_neck": lambda fl: (-fl.neck2 * 0.75, fl.fnd * 0.35),
    "shoulder": lambda fl: ((fl.hps[0] + fl.sp[0]) / 2, fl.sp[1] / 2 + 2),
    "armhole": lambda fl: tuple(fl.armhole_curve()[9]),
    "side": lambda fl: (fl.chest2 - 0.03 * (fl.chest2 - fl.bottom2) - 2, (fl.ua[1] + fl.L) / 2),
    "cuff": lambda fl: tuple((np.array(fl.cuff_out) + np.array(fl.cuff_in)) / 2 - fl.u * fl.sl_hem_h),
    "hem": lambda fl: (fl.bottom2 * 0.45, fl.L - fl.hem_h),
    "label": lambda fl: (-fl.bottom2 + 10, fl.L - 120),
}


def p_stitches(spec):
    fam = spec.tree; ch = spec.chart; fl = spec.flat(ch.base)
    iso = {str(val(k)): val(v) for k, v in (fam.get("iso_4915") or {}).items()}
    o = TP.H(spec, "SEAMS + STITCH TYPES — ISO 4915 stitch class per seam", "Every seam, its stitch class and stitches per inch (SPI). Numbers on the sketch = rows of the table.", "K2")
    M = TP.place_flat(o, spec, ch.base, False, 12, 30, 92, 112, decos=False)
    cx, cy = M.P((0, fl.L * 0.5))
    rows = []; seen = {}
    for i, s in enumerate(fam.get("stitch_schedule") or [], 1):
        cls = str(val(s["iso"]))
        if cls not in iso: raise SpecError(f"stitch_schedule[{i - 1}] ({val(s['seam'])}): ISO class {cls} is not in iso_4915 ({', '.join(iso)})")
        pos = STITCH_POS.get(val(s.get("pos"), "") or "")
        if pos:
            X, Y = M.P(pos(fl)); key = (round(X, 1), round(Y, 1)); k = seen.get(key, 0); seen[key] = k + 1
            d = max(((cx - X) ** 2 + (cy - Y) ** 2) ** 0.5, 1e-6)   # repeat badges at one spot step in toward the body centre
            o.append(badge(X + k * 4.2 * (cx - X) / d, Y + k * 4.2 * (cy - Y) / d, i, 1.9, 1.6))
        spi = s.get("spi")
        rows.append([str(i), val(s["seam"]),
                     V(f"ISO {cls} — {iso[cls]}" + (f" · {val(spi)} SPI" if spi is not None else ""), is_prop(s["iso"]) or is_prop(spi)),
                     s.get("note", V(""))])
    TP.table(o, 110, 33, [("#", 0, 4), ("Seam", 5, 30), ("Stitch class (ISO 4915) · stitches per inch", 36, 70), ("Notes", 108, 67)], rows, 1.45, 3.6)
    y = 84
    used = {str(val(s["iso"])) for s in fam.get("stitch_schedule") or []}
    o.append(t(12, y, "ISO 4915 STITCH CLASSES", 1.8, 700)); y += 3.6
    for c in sorted(iso):
        o.append(t(14, y, c, 1.5, 700, INK if c in used else MUTED))
        y = para(o, 22, y, iso[c] + ("" if c in used else "  (alternative only; not in the schedule)"), 72, 1.5, 2.7, 400, INK if c in used else MUTED) + 0.3
    th = next((c["spec"] for c in fam.get("construction", []) if val(c["area"]).lower() == "thread"), None)
    if th is not None: vpara(o, 12, y + 2, th, 85, 1.45, 2.5, prefix="Thread: ")
    return o


def p_quality(spec):
    q = spec.tree.get("quality") or {}; aql = q["aql"]
    o = TP.H(spec, "QUALITY — final inspection (AQL)", "Random final inspection before shipping. Haki (or its inspector) may inspect on these terms; the factory checks the same before.", "Q1")
    big = [("CRITICAL", aql["critical"]), ("MAJOR", aql["major"]), ("MINOR", aql["minor"])]
    for i, (lab, v) in enumerate(big):
        x = 12 + i * 46
        o.append(f'<rect x="{x}" y="32" width="42" height="17" fill="{ALT}" stroke="{INK}" stroke-width="0.25"/>')
        o.append(t(x + 21, 37, lab, 1.8, 700, MUTED, "middle")); o.append(t(x + 21, 45.5, f"AQL {float(val(v)):g}", 3.6, 700, PROP if is_prop(v) else INK, "middle"))
    y = 32
    for lab, v in (("Standard", q.get("standard")), ("Level", q.get("level")), ("AQL source", V(val(q.get("aql_source"), ""))),
                   ("When", q.get("when")), ("Small lots", q.get("small_lots")), ("Measurements", q.get("measure"))):
        if v is None: continue
        o.append(t(154, y, lab, 1.55, 700, MUTED)); y = vpara(o, 176, y, v, 110, 1.5, 2.6) + 0.9
    y = max(y, 53) + 3
    o.append(t(12, y, "SAMPLING PLANS — sample size n and accept / reject numbers (Ac / Re) per lot size", 2.0, 700)); y += 4
    rows = []
    for p in q.get("plans") or []:
        rows.append([val(p["lot"]), val(p["code"]), f"{val(p['n'])}", "0 / 1",
                     f"{val(p['major'][0])} / {val(p['major'][1])}", f"{val(p['minor'][0])} / {val(p['minor'][1])}"])
    crit, maj, mnr = (f"{float(val(aql[k])):g}" for k in ("critical", "major", "minor"))
    y = TP.table(o, 12, y, [("Lot size (pcs)", 0, 30), ("Code", 32, 12), ("Sample n", 46, 18), (f"Critical AQL {crit}", 66, 34),
                            (f"Major AQL {maj}", 102, 30), (f"Minor AQL {mnr}", 134, 30)], rows, 1.5, 3.8)
    o.append(t(12, y + 1.5, "Ac = the lot passes with this many defects or fewer; Re = the lot fails at this many. One critical defect fails the lot.", 1.4, 400, MUTED))
    y += 6
    cols = [("CRITICAL — lot fails", "critical"), ("MAJOR", "major"), ("MINOR", "minor")]
    yy0 = y
    for i, (lab, k) in enumerate(cols):
        x = 12 + i * 92; yy = yy0
        o.append(t(x, yy, lab, 1.9, 700)); yy += 3.8
        for d in (q.get("defects") or {}).get(k) or []:
            yy = vpara(o, x + 2, yy, V(f"• {val(d)}", is_prop(d)), 86, 1.45, 2.5) + 0.5
    return o


def p_bom(spec):
    """T5 for a knit top: the tee BOM rows with one rib row per rib trim (heights from the chart) and no tee wording"""
    fam = spec.tree; b = fam["blank"]; body = spec.var["body"]
    o = TP.H(spec, "BILL OF MATERIALS", "Per garment, every size. Consumption from the factory's marker (not estimated here).", "T5")
    rows = [["Body fabric", V(f"{val(b['fabric'])} {val(b['weight'])}, {val(b['knit'])}", any(is_prop(b[k]) for k in ("fabric", "weight", "knit"))),
             V(f"{val(body['colour'])}", is_prop(body.get("colour"))), "factory marker"],
            ["Body colour", body.get("pantone", V("—")), body.get("wash", V("")), ""]]
    for r in fam.get("ribs") or []:
        rows.append([f"Rib ({val(r['area']).lower()})", V(f"{val(r['type'])}, {val(r['fibre'])}", is_prop(r.get("type")) or is_prop(r.get("fibre"))),
                     chart_cm(spec, val(r["height_pom"])), "1" if val(r["area"]).lower() != "cuff" else "2"])
    tape = next((c["spec"] for c in fam.get("construction", []) if val(c["area"]).lower() == "shoulder tape"), None)
    if tape is not None: rows.append(["Shoulder + neck tape", tape, V(f"to match {val(body['colour'])}"), "as needed"])
    th = next((c["spec"] for c in fam.get("construction", []) if val(c["area"]).lower() == "thread"), V("—"))
    rows.append(["Sewing thread", th, V(f"to match {val(body['colour'])}"), "as needed"])
    for k, lab in TP.labels(spec):
        szc = val(lab.get("size_cm"))
        size_txt = f"{float(val(szc[0])):g} x {float(val(szc[1])):g} cm" if szc else ""
        rows.append([val(lab["item"]), V(f"{val(lab['text'])} · {val(lab.get('material'), '')}", is_prop(lab.get("material"))),
                     V(size_txt, is_prop(lab.get("size_cm"))), "1"])
    ht = fam.get("hang_tag") or {}
    if ht: rows.append([val(ht["item"]), V(val(ht["supplied_by"])), ht.get("attach", V("")), "1"])
    pk = fam.get("packing") or {}
    rows.append(["Poly bag", V(val(pk.get("bag"))), pk.get("bag_note", V("")), "1"])
    rows.append(["Carton", V(val(pk.get("carton"))), pk.get("pcs_per_carton", V("")), "per shipment"])
    for d in spec.decorations:
        rows.append([f"{d.code} decoration", V(f"{d.name} — {d.label}", is_prop(d.method_v)),
                     V(", ".join(val(c.get("name")) for c in d.colours) or "see " + d.code), "1"])
    TP.table(o, 12, 34, [("Item", 0, 32), ("Description", 34, 120), ("Colour / size", 156, 88), ("Qty", 246, 26)], rows, 1.55, 4.3)
    return o


# ----------------------------------------------------------------------------- page set + build
def pages(spec):
    """[(code, title, [svg])] in pack order: the tee pages + K1 fabric/rib, K2 stitches, Q1 AQL"""
    deco = [(d.code, f"{d.name} — {d.label}", lambda d=d: [TP.p_decoration(spec, d)]) for d in spec.decorations]
    plan = [("T1", "Cover + summary", None), ("T2", "Flat sketch + POMs", lambda: [TP.p_flats(spec)]),
            ("T3", "Points of measure + grading", lambda: [p_pom(spec)]), ("T4", "Construction", lambda: [TP.p_construction(spec)]),
            ("K1", "Fabric + rib", lambda: [p_fabric(spec)]), ("K2", "Seams + stitch types (ISO 4915)", lambda: [p_stitches(spec)]),
            ("T5", "Bill of materials", lambda: [p_bom(spec)]), ("T6", "Labels + trims placement", lambda: [TP.p_labels(spec)])] + deco + \
           [("T7", "Colourway", lambda: [TP.p_colourway(spec)]), ("T8", "Packing", lambda: [TP.p_packing(spec)]),
            ("Q1", "Quality — AQL inspection", lambda: [p_quality(spec)]),
            ("F1", "Factory requests + open questions", lambda: TP.p_factory(spec)), ("R1", "Revisions + approvals", lambda: [TP.p_revisions(spec)])]
    index = [(c, ttl) for c, ttl, _ in plan]
    out = []
    for code, ttl, fn in plan:
        bodies = [TP.p_cover(spec, index)] if fn is None else fn()
        out.append((code, ttl, [doc(fix_text(b)) for b in bodies]))
    return out


def build(variant_path, out_root=None, png=True, family_dir=HERE):
    spec = ThermalSpec(family_dir, variant_path)
    revs = rev_gate(spec)                                # rev log must agree with the chart before any page is drawn
    import supplier_gate as SG
    sg_rows, sg_flags = TP.supplier_report(spec)         # a colour count over the supplier's max stops the build
    bad = [r["text"] for r in sg_rows if r["status"] == SG.FAIL]
    if bad: raise SpecError("colour count over the supplier's max:\n  " + "\n  ".join(bad))
    out = os.path.join(out_root or os.path.join(family_dir, "out"), spec.slug)
    os.makedirs(os.path.join(out, "pages"), exist_ok=True)
    if png:                                               # a shorter pack must not leave last build's pages behind
        for old in os.listdir(os.path.join(out, "pages")):
            if old.endswith(".png"): os.remove(os.path.join(out, "pages", old))
    w = PdfWriter(); listing = []
    for code, title, svgs in pages(spec):
        for i, svg in enumerate(svgs):
            name = code if len(svgs) == 1 else f"{code}_{i + 1}"
            buf = io.BytesIO(); cairosvg.svg2pdf(bytestring=svg.encode(), write_to=buf)
            w.append(PdfReader(io.BytesIO(buf.getvalue())))
            p = None
            if png:
                p = os.path.join(out, "pages", f"{name}.png")
                cairosvg.svg2png(bytestring=svg.encode(), write_to=p, output_width=2400)
            listing.append((name, title, p))
    rev = str(val(spec.var.get("rev"), "RevA")).replace(" ", "")
    raw = os.path.join(out, f"{spec.slug}_techpack_{rev}_raw.pdf"); final = os.path.join(out, f"{spec.slug}_techpack_{rev}.pdf")
    with open(raw, "wb") as fh: w.write(fh)
    shrink(raw, final); os.remove(raw)
    return dict(spec=spec, pdf=final, pages=listing, out=out, rev_gate=revs, supplier=(sg_rows, sg_flags))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="build_pack.py", description="thermal variant yaml -> full tech pack PDF + page PNGs")
    ap.add_argument("--out", help="output root (default families/thermal/out)")
    ap.add_argument("variants", nargs="+")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    for v in a.variants:
        try:
            r = build(os.path.abspath(v), out_root=a.out and os.path.abspath(a.out))
        except SpecError as e:
            print(f"ERROR in {v}:\n  {e}"); return 1
        print(f"{r['spec'].name}: {len(r['pages'])} pages -> {r['pdf']} ({os.path.getsize(r['pdf']) / 1e6:.1f} MB)")
        for g in r["rev_gate"]: print(f"  {g.summary()}")
        print("  " + __import__("supplier_gate").summary(*r["supplier"]))
        print(f"  page PNGs: {os.path.join(r['out'], 'pages')}  ·  {len(r['spec'].proposed())} values still [proposed — confirm] (page F1)")
    return 0
