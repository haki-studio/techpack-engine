"""ONE-PAGE FACTORY BRIEF — page 1 of the factory summary + a standalone PDF + factory_spec.json (LESSONS E17).

Why: a 26-page pack overloads a factory, and readback errors rise with message length. The brief puts what a cutter /
sewer / embroiderer must get right on ONE page; the full tech pack sits behind it and governs every detail.

A project builds a spec dict from data it already has (never typed numbers: read them from the files the pages read):

    spec = dict(
        name="Konpeito jeans", style="HK-KJ-01", rev="Rev B8", date="22 Oct 2026", garment="bottoms",
        colourways=[dict(name="washed black", tcx="19-0303 TCX", proposed=False)],
        sizes=["26", ..., "40"], base_size="32", qty="on the purchase order", sample_due=None,   # None = [MISSING]
        flats=[("FRONT", draw_front), ("BACK", draw_back)],     # draw(x, y, w, h) -> SVG fragment fitted in the box
        measurements=[dict(code="A", name="Waist", value='33.1"', tol="±0.5", proposed=False), ...],  # any number; pick_measurements chooses
        materials=[("Shell", "RHT 3x1 denim, 12 oz, washed black"), ...],
        must_dos=["...", ...],                                  # top 5 construction must-dos, most costly-if-wrong first
        decoration=[dict(element="01 coin-pocket patch", method="embroidery", size="38 x 30 mm", placement="..."), ...],
        changed=["..."],                                        # since the last sample round; [] = first round
        questions=["...", ...],                                 # the factory restates these in its reply
        full_pack=dict(file="Konpeito jeans - Rev B8 - FACTORY SUMMARY.pdf", rev="Rev B8", pages=17),
    )
    res = build_brief(spec, "out/factory", internal_texts=FC.pdf_texts(INTERNAL_PDF), extra_patterns=EXTRA)
    # res = dict(page=Page(kind="brief"), pdf=..., png=..., json=..., leak_gate=...); raises BriefOverflow if it
    # does not fit one page, AssertionError if the leak gate is red.

Wording: say "full tech pack", never "reference layer" / "full reference" (the PLM send lint flags both).
"""
import json
import os
import re

from factory_copy import Page, FACTORY, leak_gate, pdf_texts

SW, SH = 297.0, 210.0
FONT = "Noto Sans CJK JP"
INK, MUTED, RULE, AMBER, FILL = "#1A1A1A", "#6B6B6B", "#BDBDBD", "#B26A00", "#F4F4F4"
PROPOSED = "[proposed — confirm]"
MISSING = "[MISSING]"
SCHEMA = "haki.factory_spec/1"

# Brief-only wording the PLM send lint (plm lib/scribe/desk/send/lint.ts) flags, plus a decision date with no year.
BRIEF_PATTERNS = [r"(?i)\breference layer\b", r"(?i)\bfull reference\b"]

# ---------------------------------------------------------------- which 6-8 measurements
# Rule: the base-size girths at the garment's control lines + the lengths that set its proportion — the numbers that
# decide whether the sample fits at a glance. Listed most-important first; the brief takes the first 6-8 the project has.
# The graded chart (every size, every POM) stays in the full tech pack.
# key -> patterns from most to least specific. A row goes to the key whose MOST SPECIFIC pattern it matches, and
# rows are sorted by name before assignment, so the order of a project's POM list never changes the pick
# (review #69: "opening" took "Fly opening", "sleeve" took "Sleeve opening").
KEY_POMS = {
    "bottoms": [("waist", [r"relaxed waist|waist (width|circ)", r"waist(?!band (height|width))"]),
                ("hip", [r"\bhip\b", r"\bseat\b"]),
                ("front rise", [r"front rise", r"^rise\b"]),
                ("inseam", [r"inseam|inside leg"]),
                ("leg opening", [r"leg opening|hem opening|bottom opening", r"^(?!.*(fly|pocket|zip|placket)).*\bopening\b"]),
                ("thigh", [r"thigh"]),
                ("back rise", [r"back rise"]),
                ("knee", [r"knee"]),
                ("outseam", [r"outseam|outside leg"])],
    "tops": [("chest", [r"chest|bust"]),
             ("body length", [r"body length", r"length.*hps|\bhps\b|centre back length|\bcb length", r"^length\b"]),
             ("shoulder", [r"shoulder"]),
             ("sleeve length", [r"sleeve length", r"\bsleeve\b(?!.*(opening|width|cuff|bicep))"]),
             ("sweep / hem", [r"sweep|hem width|bottom width", r"^(?!.*sleeve).*(\bhem\b|\bbottom\b)"]),
             ("bicep", [r"bicep|upper arm"]),
             ("cuff opening", [r"cuff|wrist|sleeve opening"]),
             ("neck / hood", [r"neck (opening|width|circ)|collar (opening|length)", r"hood (height|width)", r"neck|hood|collar"])],
}
MIN_POMS, MAX_POMS = 6, 8


def pick_measurements(garment, poms, n=MAX_POMS):
    """the brief's 6-8 key measurements from a project's POM list (dicts with 'name', optional 'supplied_by_factory'),
    in KEY_POMS order. Rows with a number come first (up to 8); a row the factory supplies itself only fills up to 6,
    so the brief is not padded with blanks. Raises ValueError when fewer than 6 match: the brief never invents one."""
    if garment not in KEY_POMS:
        raise ValueError(f"garment {garment!r}: one of {sorted(KEY_POMS)}")
    keys = KEY_POMS[garment]
    cands = sorted((tier, k, p["name"].strip().lower(), i)
                   for i, p in enumerate(poms) for k, (_, pats) in enumerate(keys)
                   for tier, pat in enumerate(pats) if re.search(pat, p["name"], re.I))
    got, used = {}, set()
    for tier, k, _, i in cands:                       # most specific match first; ties by key order, then by name
        if k not in got and i not in used:
            got[k] = poms[i]; used.add(i)
    matched = [got[k] for k in sorted(got)]
    have = [p for p in matched if not p.get("supplied_by_factory")][:n]
    fill = [p for p in matched if p.get("supplied_by_factory")][:max(0, MIN_POMS - len(have))]
    out = [p for p in matched if any(p is q for q in have + fill)]
    if len(out) < MIN_POMS:
        raise ValueError(f"only {len(out)} key measurements matched for {garment} (need {MIN_POMS}): "
                         f"{[p['name'] for p in poms]}")
    return out


# ---------------------------------------------------------------- drawing
class BriefOverflow(Exception):
    """the brief does not fit its page: shorten the content (the point of the brief is one page), do not shrink type"""


def _esc(s):
    return str(s).replace("&", "+").replace("<", "‹").replace(">", "›")


def _f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _cjk_font():
    """first installed font with Japanese glyphs; cairo picks ONE font per text run (no per-glyph fallback), so a
    box without the named CJK font printed the coin-pocket / waistband patch names as empty boxes"""
    try:
        import subprocess
        have = subprocess.run(["fc-list", ":lang=ja", "family"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return FONT
    for fam in (FONT, "Noto Sans JP", "Source Han Sans JP", "IPAPGothic", "IPAGothic", "WenQuanYi Zen Hei"):
        if fam in have:
            return fam
    return FONT


CJK_FONT = _cjk_font()
_CJK = re.compile(r"([\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]+)")


def _runs(s):
    """escaped text with every CJK run in a tspan set in an installed CJK font"""
    return "".join(f'<tspan font-family="{CJK_FONT}">{_esc(p)}</tspan>' if i % 2 else _esc(p)
                   for i, p in enumerate(_CJK.split(str(s))))


def t(x, y, s, size=2.2, w=400, fill=INK, anchor="start"):
    return (f'<text x="{_f(x)}" y="{_f(y)}" font-family="{FONT}" font-size="{size}" font-weight="{w}" '
            f'fill="{fill}" text-anchor="{anchor}">{_runs(s)}</text>')


def wrap(s, width_mm, size):
    """greedy word wrap to a column width (average Latin glyph ~0.52 em in Noto Sans; CJK glyphs count double)"""
    cap = max(8, int(width_mm / (size * 0.52)))
    lines, cur = [], ""
    for w_ in str(s).split():
        cand = (cur + " " + w_).strip()
        if _units(cand) > cap and cur:
            lines.append(cur); cur = w_
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines or [""]


def _units(s):
    return sum(2 if ord(c) > 0x2E80 else 1 for c in s)


class Col:
    """a column box that tracks its own y and refuses to overflow"""

    def __init__(self, o, x, y, w, ybot, name):
        self.o, self.x, self.y, self.w, self.ybot, self.name = o, x, y, w, ybot, name

    def need(self, h, what):
        if self.y + h > self.ybot + 1e-6:
            raise BriefOverflow(f"{self.name}: {what} runs past the box ({self.y + h:.1f} > {self.ybot:.1f} mm)")

    def head(self, s):
        self.need(6, s)
        self.o.append(t(self.x, self.y + 3, s, 2.5, 700))
        self.o.append(f'<line x1="{_f(self.x)}" y1="{_f(self.y + 4.4)}" x2="{_f(self.x + self.w)}" y2="{_f(self.y + 4.4)}" '
                      f'stroke="{INK}" stroke-width="0.25"/>')
        self.y += 8

    def para(self, s, size=1.95, w=400, fill=None, indent=0, bullet=None, lh=None):
        lh = lh or size * 1.5
        fill = fill or (AMBER if (PROPOSED in s or MISSING in s) else INK)
        lines = wrap(s, self.w - indent, size)
        self.need(lh * len(lines), s[:40])
        for i, ln in enumerate(lines):
            if bullet and i == 0:
                self.o.append(t(self.x, self.y + size, bullet, size, 700, fill))
            self.o.append(t(self.x + indent, self.y + size, ln, size, w, fill))
            self.y += lh
        self.y += 0.6

    def gap(self, h):
        self.y += h


def _amber(s, proposed):
    return f"{s}  {PROPOSED}" if proposed else s


def render_svg(spec):
    """the brief as one A4-landscape SVG page; raises BriefOverflow if any box overflows"""
    _check(spec)
    o = [f'<rect width="{SW}" height="{SH}" fill="#FFFFFF"/>']
    # header
    o.append(t(12, 13, "HAKI STUDIOS · FACTORY BRIEF", 2.6, 700, MUTED))
    o.append(t(12, 22, spec["name"], 6.0, 700))
    o.append(t(SW - 12, 13, f"{spec['style']} · {spec['rev']} · {spec['date']}", 2.6, 600, MUTED, "end"))
    o.append(t(SW - 12, 22, "One page: what must be right. The full tech pack has every detail.", 2.2, 400, MUTED, "end"))
    o.append(f'<line x1="12" y1="25.5" x2="{SW - 12}" y2="25.5" stroke="{INK}" stroke-width="0.4"/>')
    # facts strip
    cw = "; ".join(_amber(f"{c['name']} — {c['tcx'] or MISSING + ' TCX'}", c.get("proposed")) for c in spec["colourways"])
    facts = [("COLOURWAY (TCX)", cw), ("SIZES", f"{' '.join(spec['sizes'])} · base size {spec['base_size']}"),
             ("QUANTITY", spec["qty"] or MISSING), ("SAMPLE DUE", spec["sample_due"] or MISSING)]
    widths = [100, 76, 48, 49]
    x, y0 = 12, 28
    o.append(f'<rect x="12" y="{y0}" width="{SW - 24}" height="15" fill="{FILL}"/>')
    for (lab, val), w in zip(facts, widths):
        o.append(t(x + 2, y0 + 4.2, lab, 1.8, 700, MUTED))
        lines = wrap(val, w - 4, 2.2 * 1.15)                 # bold glyphs run ~15 % wider than the wrap average
        if len(lines) > 2:
            raise BriefOverflow(f"facts strip: {lab} needs {len(lines)} lines (max 2)")
        for i, ln in enumerate(lines):
            o.append(t(x + 2, y0 + 8.6 + i * 3.3, ln, 2.2, 700, AMBER if (PROPOSED in val or MISSING in val) else INK))
        x += w
    top, bot = 47, SH - 17
    # left: flats + decoration
    left = Col(o, 12, top, 88, bot, "left column")
    left.head("FLATS")
    fh = 62
    n = max(1, len(spec["flats"]))
    # side by side suits tall flats (trousers); "stack" suits wide ones (a jacket with sleeves out)
    stack = spec.get("flats_layout") == "stack"
    fw = left.w if stack else (left.w - 4 * (n - 1)) / n
    bh = (fh - 3 * (n - 1)) / n if stack else fh
    for i, (lab, draw) in enumerate(spec["flats"]):
        fx = left.x if stack else left.x + i * (fw + 4)
        fy = left.y + i * (bh + 3) if stack else left.y
        o.append(f'<rect x="{_f(fx)}" y="{_f(fy)}" width="{_f(fw)}" height="{_f(bh)}" fill="none" stroke="{RULE}" stroke-width="0.2"/>')
        o.append(draw(fx + 1.5, fy + 1.5, fw - 3, bh - 7))
        o.append(t(fx + fw / 2, fy + bh - 1.8, lab, 1.9, 700, INK, "middle"))
    left.gap(fh + 3)
    left.head("DECORATION — method · size · placement")
    if not spec["decoration"]:
        left.para("No embroidery or print on this garment.")
    for d in spec["decoration"]:
        left.para(d["element"], 1.95, 700, lh=2.9)
        left.para(_amber(f"{d['method']} · {d['size']} · {d['placement']}", d.get("proposed")), 1.8, indent=2.5, lh=2.7)
    # middle: measurements + materials
    mid = Col(o, 106, top, 88, bot, "middle column")
    mid.head(f"KEY MEASUREMENTS — base size {spec['base_size']}, finished")
    rows = spec["measurements"]
    if not (MIN_POMS <= len(rows) <= MAX_POMS):
        raise BriefOverflow(f"measurements: {len(rows)} rows (the brief carries {MIN_POMS}-{MAX_POMS}; see pick_measurements)")
    o.append(t(mid.x, mid.y + 2, "POM", 1.8, 700, MUTED)); o.append(t(mid.x + 58, mid.y + 2, spec["base_size"], 1.8, 700, MUTED, "end"))
    o.append(t(mid.x + mid.w, mid.y + 2, "tolerance", 1.8, 700, MUTED, "end")); mid.gap(4.2)
    for i, r in enumerate(rows):
        mid.need(4.4, r["name"])
        if i % 2 == 0:
            o.append(f'<rect x="{_f(mid.x - 1)}" y="{_f(mid.y - 0.6)}" width="{_f(mid.w + 2)}" height="4.4" fill="{FILL}"/>')
        col = AMBER if r.get("proposed") else INK
        o.append(t(mid.x, mid.y + 2.6, f"{r.get('code', '')}  {r['name']}".strip(), 2.05, 600, col))
        o.append(t(mid.x + 58, mid.y + 2.6, r["value"] + (" *" if r.get("proposed") else ""), 2.05, 700, col, "end"))
        o.append(t(mid.x + mid.w, mid.y + 2.6, r["tol"], 2.05, 400, col, "end"))
        mid.gap(4.4)
    if any(r.get("proposed") for r in rows):
        mid.para(f"* {PROPOSED}", 1.7)
    mid.para(f"Every size and every point of measure: the size chart in the full tech pack ({spec.get('chart_ref', 'measurements page')}).", 1.7, fill=MUTED)
    mid.gap(2)
    mid.head("FABRIC · TRIMS")
    for item, val in spec["materials"]:
        mid.para(f"{item}: {val}", 1.9, lh=2.85)
    # right: must-dos, changes, questions
    right = Col(o, 200, top, SW - 12 - 200, bot, "right column")
    right.head("MUST DO — top 5")
    if len(spec["must_dos"]) > 5:
        raise BriefOverflow(f"must-dos: {len(spec['must_dos'])} (top 5 only; the rest are in the full tech pack)")
    for i, s in enumerate(spec["must_dos"], 1):
        right.para(s, 1.95, indent=3.5, bullet=f"{i}", lh=2.9)
    right.gap(1.5)
    if spec["changed"]:
        right.head("CHANGED SINCE " + spec.get("changed_since", "the last sample").upper())
        for s in spec["changed"]:
            right.para(s, 1.9, indent=2.5, bullet="•", lh=2.85)
    else:                                             # a first pack has nothing to compare with: say so, no "changed" heading
        right.head("FIRST PACK FOR THIS STYLE")
        right.para("This is the first pack we send you for this style: everything is new.", 1.9, lh=2.85)
    right.gap(1.5)
    right.head("PLEASE CONFIRM IN YOUR REPLY (answer by number)")
    for i, s in enumerate(spec["questions"], 1):
        right.para(s, 1.9, indent=3.5, bullet=f"{i}.", lh=2.85)
    # footer: the full tech pack line
    fp = spec["full_pack"]
    o.append(f'<line x1="12" y1="{SH - 14}" x2="{SW - 12}" y2="{SH - 14}" stroke="{INK}" stroke-width="0.3"/>')
    o.append(t(12, SH - 9.5, f"Full tech pack attached: {fp['file']}, {fp['rev']}, {fp['pages']} pages.", 2.3, 700))
    o.append(t(12, SH - 5.8, "This page is a summary. Where it and the full tech pack differ, ask us before you cut. "
               "Amber = proposed, please confirm or correct.", 1.8, 400, MUTED))
    o.append(t(SW - 12, SH - 5.8, f"{spec['name']} · {spec['rev']} · {spec['date']}", 1.8, 400, MUTED, "end"))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{SW}mm" height="{SH}mm" viewBox="0 0 {SW} {SH}">' + "\n".join(o) + "</svg>"


REQUIRED = ("name", "style", "rev", "date", "colourways", "sizes", "base_size", "qty", "sample_due", "flats",
            "measurements", "materials", "must_dos", "decoration", "changed", "questions", "full_pack")
_SHORT_DATE = re.compile(r"\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b(?! \d{4})")


def _check(spec):
    miss = [k for k in REQUIRED if k not in spec]
    if miss:
        raise ValueError(f"brief spec missing {miss}")
    if spec["base_size"] not in spec["sizes"]:
        raise ValueError(f"base size {spec['base_size']!r} not in the size range {spec['sizes']}")
    if not spec["questions"]:
        raise ValueError("a brief needs at least one question the factory answers in its reply")
    for k in ("date", "sample_due"):
        if spec[k] and _SHORT_DATE.search(spec[k]):
            raise ValueError(f"{k} {spec[k]!r}: write the year ('15 Dec 2026'); a day + month alone reads as a decision date")
    if spec["base_size"] and not spec["flats"]:
        raise ValueError("a brief needs the front + back flats")


# ---------------------------------------------------------------- factory_spec.json
def spec_json(spec):
    """the same key specs, structured: what the factory readback asks the factory to restate"""
    return dict(
        schema=SCHEMA, name=spec["name"], style=spec["style"], rev=spec["rev"], date=spec["date"],
        garment=spec.get("garment"),
        colourways=[dict(name=c["name"], tcx=c["tcx"], proposed=bool(c.get("proposed"))) for c in spec["colourways"]],
        sizes=list(spec["sizes"]), base_size=spec["base_size"], qty=spec["qty"], sample_due=spec["sample_due"],
        measurements=[dict(code=r.get("code"), name=r["name"], value=r["value"], tol=r["tol"],
                           proposed=bool(r.get("proposed"))) for r in spec["measurements"]],
        materials=[dict(item=i, spec=v) for i, v in spec["materials"]],
        must_dos=list(spec["must_dos"]),
        decoration=[{k: d.get(k) for k in ("element", "method", "size", "placement")} | {"proposed": bool(d.get("proposed"))}
                    for d in spec["decoration"]],
        changed=list(spec["changed"]), questions=list(spec["questions"]), full_pack=dict(spec["full_pack"]),
        # the keys the factory must restate in its reply, in this order (readback PR reads this list)
        readback_keys=(["colourways", "base_size", "qty", "sample_due"]
                       + [f"measurements.{r.get('code') or r['name']}" for r in spec["measurements"]]
                       + [f"decoration.{i}" for i in range(len(spec["decoration"]))]
                       + [f"questions.{i}" for i in range(len(spec["questions"]))]),
    )


# ---------------------------------------------------------------- build
def brief_paths(out_dir, title, rev):
    return dict(pdf=os.path.join(out_dir, f"{title} - {rev} - FACTORY BRIEF.pdf"),
                png=os.path.join(out_dir, f"{title} - {rev} - FACTORY BRIEF.png"),
                json=os.path.join(out_dir, "factory_spec.json"))


def one_page_gate(pdf):
    """[] = the brief PDF is exactly one A4-landscape page"""
    from pypdf import PdfReader
    r = PdfReader(pdf)
    probs = []
    if len(r.pages) != 1:
        probs.append(f"{pdf}: {len(r.pages)} pages (a brief is ONE page)")
    for pg in r.pages:
        w, h = float(pg.mediabox.width) * 25.4 / 72, float(pg.mediabox.height) * 25.4 / 72
        if abs(w - SW) > 1 or abs(h - SH) > 1:
            probs.append(f"{pdf}: page {w:.0f} x {h:.0f} mm (A4 landscape {SW:.0f} x {SH:.0f})")
    return probs


def build_brief(spec, out_dir, internal_texts, extra_patterns=(), page_id="B1", png_width=2400):
    """render the brief (SVG -> PDF + PNG), write factory_spec.json, run the one-page and leak gates on the RENDERED
    PDF and on the factory_spec.json text. Returns dict(page, pdf, png, json, leak_gate). Raises BriefOverflow / AssertionError when a gate is red."""
    import cairosvg
    os.makedirs(out_dir, exist_ok=True)
    svg = render_svg(spec)
    p = brief_paths(out_dir, spec["name"], spec["rev"])
    cairosvg.svg2pdf(bytestring=svg.encode(), write_to=p["pdf"])
    cairosvg.svg2png(bytestring=svg.encode(), write_to=p["png"], output_width=png_width)
    probs = one_page_gate(p["pdf"])
    assert not probs, probs
    g = leak_gate(pdf_texts(p["pdf"]), internal_texts, list(extra_patterns) + BRIEF_PATTERNS, current_rev=spec["rev"])
    for h in g["factory"]:
        print("BRIEF LEAK:", h)
    assert not g["blind"], "brief leak gate found nothing in the INTERNAL copy: the gate is blind"
    assert not g["empty"], f"brief has no text layer the gate can read: {g['empty']}"
    assert g["ok"], f"brief leak gate: {g['factory_hits']} internal strings on the factory brief"
    # factory_spec.json goes to the factory too and carries fields the page never prints (garment, every full_pack key,
    # raw values): the same gate runs on its text, and nothing is written when it is red (review #69)
    js = json.dumps(spec_json(spec), indent=1, ensure_ascii=False)
    gj = leak_gate({os.path.basename(p["json"]): js}, internal_texts, list(extra_patterns) + BRIEF_PATTERNS,
                   current_rev=spec["rev"])
    for h in gj["factory"]:
        print("BRIEF JSON LEAK:", h)
    assert gj["ok"], f"factory_spec.json leak gate: {gj['factory_hits']} internal strings in the json"
    open(p["json"], "w").write(js)
    page = Page(page_id, "brief", "Factory brief — one page", FACTORY, svg)
    return dict(page=page, svg=svg, leak_gate={k: v for k, v in g.items() if k != "patterns"}, **p)
