"""Quote pack vs award pack (docs/QUOTE_PACK_SPEC.md, mission fq-quote-pack). LESSONS E16.

A factory needs garment spec + decoration METHOD and SIZE to price a style; it never needs our construction files to
quote. So one build emits three copies:

    quote     3-5 bench factories, each its own marked copy: <ref>.pdf + README.txt, nothing else. Every decoration is a
              grey placeholder box (method, box size, stitches to the nearest 500, colours). No art, stitch, chart or
              pattern file, no product name.
    award     the awarded factory, after an agreement record exists: the full factory pack + reference files, every
              file marked with the copy code where its format has a field.
    internal  us: the full pack, unchanged.

    res = build_quote_pack(pages, "fixture-a", style=..., rev=..., out_dir=..., store=PrivateStore(),
                           decorations=[Decoration(...)], art_svgs=[...], qc_wordings=FAMILY["qc_wordings"],
                           optional_questions=[...], denylist=[...])
    res = build_award_pack(pages, "fixture-a", style=..., refzip_tree="out/pkg", ...)     # G7 first

Both raise BuildRefused (no zip written) when any gate G1-G10 fails on the SHIPPED bytes.

Public repo rule (build condition, 2026-11-20): the copy register, the agreement records and every supplier legal name /
contact live in a PRIVATE directory outside any git work tree (PrivateStore refuses a path inside one): never under
projects/*/inputs/ (committed) and never in factory.json.
"""
import base64
import datetime as _dt
import fcntl
import hashlib
import html
import io
import itertools
import json
import math
import os
import re
import secrets
import shutil
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np

import factory_copy as FC
from factory_copy import Page, QUOTE, AWARD, INTERNAL, QUOTE_ONLY

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACTORY_JSON = os.path.join(ROOT, "factory.json")
DEFAULT_PRIVATE = os.path.join(os.path.expanduser("~"), ".haki-private", "techpack-engine")
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# Agreement records are written by these desks from the signed document, never by a builder session.
# SELF-ATTESTED until the PLM move (fq-rfq-in-plm) makes it a real permission: anyone with file access can type it.
AGREEMENT_RECORDERS = {"scribe-supplier-desk", "lifetime-coo"}
LABEL_STYLES = ("E{n}", "E{n:02d}", "E-{n}")          # variation (c)
METHODS = ("embroidery", "chenille", "puff", "jacquard", "print", "applique", "patch")
CJK_FONT = "WenQuanYi Zen Hei, Noto Sans CJK SC, Noto Sans SC, sans-serif"


class BuildRefused(Exception):
    """a gate failed (or a precondition): no zip was written"""

    def __init__(self, msg, result=None):
        super().__init__(msg)
        self.result = result


# ================================================================ private store (outside git)
def _inside_git(path):
    p = os.path.realpath(path)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        up = os.path.dirname(p)
        if up == p:
            return None
        p = up


class PrivateStore:
    """suppliers.json ({id: {legal_name, legal_name_zh, contacts: [{name, nicknames}]}}), agreements.json
    ([{factory_id, legal_name, signed_on, version, doc_ref, recorded_by}]) and marks/<style>/register.jsonl.
    Root: argument, else $HAKI_PRIVATE_DIR, else ~/.haki-private/techpack-engine. Refuses any root inside a git
    work tree (the repo is public)."""

    def __init__(self, root=None):
        root = root or os.environ.get("HAKI_PRIVATE_DIR") or DEFAULT_PRIVATE
        g = _inside_git(root)
        if g:
            raise BuildRefused(f"private store {root} is inside the git work tree {g}: register, agreements and "
                               "supplier names must live outside git (public repo)")
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _load(self, name, default):
        p = os.path.join(self.root, name)
        if not os.path.exists(p):
            return default
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def suppliers(self):
        return self._load("suppliers.json", {})

    def supplier(self, fid):
        s = self.suppliers().get(fid)
        if not s or not s.get("legal_name"):
            raise BuildRefused(f"no private supplier record with a legal_name for {fid!r} in {self.root}/suppliers.json")
        return s

    def agreements(self):
        return self._load("agreements.json", [])

    def register(self, style):
        return Register(os.path.join(self.root, "marks", style, "register.jsonl"))

    def all_registers(self):
        base = os.path.join(self.root, "marks")
        if not os.path.isdir(base):
            return []
        return [Register(os.path.join(base, d, "register.jsonl")) for d in sorted(os.listdir(base))
                if os.path.exists(os.path.join(base, d, "register.jsonl"))]


# ================================================================ register
class Register:
    """one row per copy. Lifecycle (build condition 1): reserve (code, factory_id, triple) BEFORE the build ->
    files sha256 of the final bytes -> gates -> gate_sha256 + status passed | failed. G6 checks the row."""

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def rows(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f if ln.strip()]

    def _write(self, rows):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(tmp, self.path)

    def _locked(self):
        lk = open(self.path + ".lock", "w")
        fcntl.flock(lk, fcntl.LOCK_EX)
        return lk

    def find(self, code):
        return next((r for r in self.rows() if r["copy_code"] == code), None)

    def used_triples(self, style, tier):
        return {tuple(r["variation"][k] for k in "abc") for r in self.rows()
                if r["style"] == style and r["tier"] == tier and r.get("status") != "failed"}

    def reserve(self, *, style, rev, tier, factory_id, legal_name, variation, fingerprint, ref_prefix):
        lk = self._locked()
        try:
            rows = self.rows()
            trip = tuple(variation[k] for k in "abc")
            if trip in {tuple(r["variation"][k] for k in "abc") for r in rows
                        if r["style"] == style and r["tier"] == tier and r.get("status") != "failed"}:
                raise BuildRefused(f"variation triple {trip} already in the register for {style} ({tier})")
            codes = {r["copy_code"] for r in rows}
            while True:
                code = "".join(secrets.choice(CROCKFORD) for _ in range(6))
                if code not in codes and not code.isdigit():
                    break
            row = dict(style=style, rev=rev, tier=tier, copy_code=code, quote_ref=f"{ref_prefix}-{code}",
                       factory_id=factory_id, factory_legal_name=legal_name, variation=dict(variation),
                       fingerprint=fingerprint, files=[], built_at=None, agreement_ref=None, gate_sha256=None,
                       sent_at=None, status="reserved", reserved_at=_now())
            rows.append(row)
            self._write(rows)
            return row
        finally:
            lk.close()

    def update(self, code, **kw):
        lk = self._locked()
        try:
            rows = self.rows()
            for r in rows:
                if r["copy_code"] == code:
                    r.update(kw)
                    self._write(rows)
                    return r
            raise KeyError(code)
        finally:
            lk.close()


def _now():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


# ================================================================ variation (spec §2)
def check_wordings(qc_wordings):
    """the 4 QC / how-to-measure wordings: written once per family and checked equivalent by a PERSON (recorded)"""
    if not isinstance(qc_wordings, dict) or len(qc_wordings.get("wordings", [])) != 4:
        raise BuildRefused("qc_wordings must be {'wordings': [4 texts], 'checked_equivalent_by': <person>, ...}")
    if not str(qc_wordings.get("checked_equivalent_by", "")).strip():
        raise BuildRefused("qc_wordings not checked equivalent by a person (checked_equivalent_by is empty)")
    return list(qc_wordings["wordings"])


def variation_space(n_optional):
    k = min(4, n_optional)
    return 4, math.factorial(k), len(LABEL_STYLES)


def question_order(optional, b):
    k = min(4, len(optional))
    perm = list(itertools.permutations(range(k)))[b]
    return [optional[i] for i in perm] + list(optional[k:])


def pick_variation(used, n_optional, force=None):
    na, nb, nc = variation_space(n_optional)
    if force is not None:
        a, b, c = force
        if not (0 <= a < na and 0 <= b < nb and 0 <= c < nc):
            raise BuildRefused(f"forced variation {force} outside the space {na}x{nb}x{nc}")
        return dict(a=a, b=b, c=c)
    free = [t for t in itertools.product(range(na), range(nb), range(nc)) if t not in used]
    if not free:
        raise BuildRefused(f"all {na * nb * nc} variation triples for this style are used")
    a, b, c = free[secrets.randbelow(len(free))]
    return dict(a=a, b=b, c=c)


@dataclass
class Ctx:
    """what a per-copy page needs: the copy code, the ref and the three variation picks"""
    tier: str
    code: str
    ref: str
    legal_name: str
    legal_name_zh: str
    qc_note: str
    label_style: int
    questions: list

    def label(self, n):
        return LABEL_STYLES[self.label_style].format(n=n)


# ================================================================ pages (generic quote-tier pages)
W, H = 297, 210          # A4 landscape, mm; every engine page uses this viewBox


def _esc(s):
    return html.escape(str(s), quote=False)


def svg_page(title, lines, extra="", size=4.0):
    """an A4 landscape text page: title + lines (a line may be (text, indent_mm))"""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           f'<text x="12" y="18" font-family="sans-serif" font-size="7" font-weight="bold">{_esc(title)}</text>']
    y = 28
    for ln in lines:
        txt, ind = (ln, 0) if isinstance(ln, str) else ln
        out.append(f'<text x="{12 + ind}" y="{y:.1f}" font-family="sans-serif" font-size="{size}">{_esc(txt)}</text>')
        y += size * 1.45
    out.append(extra)
    out.append("</svg>")
    return "\n".join(out)


@dataclass
class QuoteSpec:
    category: str                       # "fleece pullover, unisex"
    size_range: str                     # "XS-3XL"
    colourways: list                    # ["Pantone 19-4052 TCX (body)", ...]
    ship_to: str = "USA, Ohio warehouse"
    port_of_loading: str = "<port of loading>"
    ladder: list = field(default_factory=lambda: [300, 500, 1000])
    qty_note: str = "qty per colourway + size ratio: to be agreed"
    ex_factory_window: str = "to be agreed"
    sample_deadline: str = "to be agreed"
    sample_request: str = "1 sample, base size, first colourway, fit sample"
    packing: str = "single polybag, folded, hangtag, carton count and carton marks to be agreed"
    compliance: str = "fibre-content labelling; no other testing required"
    piece_count: int = 0


def cover_page(q: QuoteSpec):
    def svg(ctx):
        return svg_page("Request for quotation", [
            f"Quote ref: {ctx.ref}",
            f"Category: {q.category}", f"Size range: {q.size_range}",
            "Colourway: " + "; ".join(q.colourways),
            "Quantity ladder: " + " / ".join(f"{n:,}" for n in q.ladder) + " pcs",
            f"Ship to: {q.ship_to}",
            f"Incoterm place to quote: FOB {q.port_of_loading}; second column DDP {q.ship_to}",
            f"Required ex-factory window: {q.ex_factory_window}", f"Sample deadline: {q.sample_deadline}",
        ])
    return Page("Q0", "cover", "Cover", QUOTE_ONLY, svg)


def quote_sheet_page(q: QuoteSpec):
    """every price field is a blank: we never print a number in a price field (request-a-supplier-quote rule 1)"""
    def svg(ctx):
        lines = ["Please fill every blank. Prices are yours to name.", ""]
        for n in q.ladder:
            lines.append(f"{n:,} pcs  ·  Unit price: ______  ·  Currency: ______  ·  Incoterm: ______")
        lines += [q.qty_note, "",
                  "Surcharge for sizes above base (yes/no + per size): ______",
                  "Sample price: ______   Sample days: ______   Production days: ______",
                  "MOQ per colour: ______   Testing cost: ______",
                  "Fabric / yarn consumption per piece: ______",
                  "Quote validity (days): ______", "",
                  f"Sample request: {q.sample_request}",
                  "Payment terms we accept: deposit to start, balance on completion + shipping",
                  f"Packing: {q.packing}", f"Compliance: {q.compliance}"]
        return svg_page("Quote sheet", lines)
    return Page("Q1", "quote_sheet", "Quote sheet", QUOTE_ONLY, svg)


@dataclass
class Decoration:
    n: int                      # element number (label drawn per the copy's label style)
    method: str
    w_mm: float
    h_mm: float
    placement: str              # "left chest, 70 mm below HPS"
    colours: int
    stitches: int = 0           # from the DST read-back (0 for print / jacquard)
    hoopings: int = 1
    box: tuple = None           # (x, y, w, h) on the flats page, page mm
    jacquard: dict = None       # {panel, cell_mm, coverage_pct}


def round_stitches(n):
    """stitch count to the nearest 500 (spec §6: enough to price, less to check a re-digitised copy against)"""
    return max(500, int(round(n / 500.0)) * 500) if n else 0


_HATCH = None


def hatch_png():
    """the placeholder hatch (grey diagonal lines): the only image of a decoration a quote copy contains"""
    global _HATCH
    if _HATCH is None:
        from PIL import Image, ImageDraw
        im = Image.new("L", (96, 96), 255)
        d = ImageDraw.Draw(im)
        # period 24 px / width 6: the line frequency sits inside pHash's 8x8 DCT band, so the hash is stable under
        # JPEG q10-q75 and resampling (a 12 px hatch hashed as noise: distance 6 after q40, a false red)
        for i in range(-96, 192, 24):
            d.line([(i, 0), (i + 96, 96)], fill=170, width=6)
        b = io.BytesIO()
        im.save(b, "PNG")
        _HATCH = b.getvalue()
    return _HATCH


def _data_uri(png):
    return "data:image/png;base64," + base64.b64encode(png).decode()


def placeholder_box(el: Decoration, ctx):
    """dashed box + grey hatch + method / size / stitches / colours / placement. No art."""
    x, y, w, h = el.box
    m = el.method.upper()
    l1 = f"{ctx.label(el.n)} · {m} · {el.w_mm:g} × {el.h_mm:g} mm"
    l2 = (f"~{round_stitches(el.stitches):,} stitches · " if el.stitches else "") + f"{el.colours} colours"
    fs = max(1.6, min(3.0, w / 22))
    return "\n".join([
        f'<image x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none" href="{_data_uri(hatch_png())}"/>',
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#666" stroke-width="0.4" stroke-dasharray="2 1.2"/>',
        f'<text x="{x + 1.5}" y="{y + fs * 1.4:.2f}" font-family="sans-serif" font-size="{fs:.2f}">{_esc(l1)}</text>',
        f'<text x="{x + 1.5}" y="{y + fs * 2.8:.2f}" font-family="sans-serif" font-size="{fs:.2f}">{_esc(l2)}</text>',
        f'<text x="{x + 1.5}" y="{y + fs * 4.2:.2f}" font-family="sans-serif" font-size="{fs:.2f}">{_esc(el.placement)}</text>',
    ])


def flats_placeholder_page(outline_svg, decorations, callouts=()):
    """flats for the quote copy: the garment outline (paths only) with every decoration area replaced by a box"""
    def svg(ctx):
        boxes = "\n".join(placeholder_box(el, ctx) for el in decorations)
        return svg_page("Flats (front / back)", list(callouts), extra=outline_svg + "\n" + boxes, size=3.2)
    return Page("Q2", "flats", "Flats", QUOTE_ONLY, svg)


def decoration_spec_page(decorations):
    def svg(ctx):
        lines = []
        for el in decorations:
            s = (f"{ctx.label(el.n)} · {el.method} · box {el.w_mm:g} × {el.h_mm:g} mm · {el.placement} · "
                 f"{el.colours} colours · {el.hoopings} hooping(s)")
            if el.stitches:
                s += f" · ~{round_stitches(el.stitches):,} stitches"
            lines.append(s)
            if el.jacquard:
                j = el.jacquard
                lines.append((f"panel {j.get('panel')}, cell {j.get('cell_mm')} mm, "
                              f"coverage about {j.get('coverage_pct')} %", 6))
        return svg_page("Decoration spec", lines)
    return Page("Q7", "decoration_spec", "Decoration spec", QUOTE, svg)


def measurements_page(base_size, size_range, poms):
    """base size only (grade rules are pattern work: award). poms = [(code, name, value_mm, tol_mm)].
    The QC / how-to-measure note is variation (a)."""
    def svg(ctx):
        lines = [f"Base size {base_size} (size range {size_range}; graded chart supplied at award)", ""]
        lines += [f"{c}  {n}: {v:g} mm  (tolerance ± {t:g} mm)" for c, n, v, t in poms]
        lines += ["", ctx.qc_note]
        return svg_page("Measurements", lines)
    return Page("Q3", "measurements", "Measurements", QUOTE_ONLY, svg)


def factory_questions_page(required_qs, optional_qs):
    """required questions first, then the optional ones in the copy's order (variation b)"""
    def svg(ctx):
        lines = [f"{i}. {q}" for i, q in enumerate(list(required_qs) + list(ctx.questions), 1)]
        return svg_page("Questions for your factory", lines)
    return Page("Q9", "factory_questions", "Questions", QUOTE, svg)


# ================================================================ marks
def footer_texts(legal, legal_zh, code, tier):
    use = "for quotation only" if tier == QUOTE else "for this order only"
    use_zh = "报价使用" if tier == QUOTE else "本订单使用"
    return (f"Prepared for {legal} · copy {code} · confidential, {use}",
            f"仅供 {legal_zh} {use_zh}，不得转发、展示或用于其他客户" if legal_zh else "")


def add_footer(svg, en, zh):
    m = re.search(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', svg)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (W, H)
    fs = max(2.0, h / 90)
    foot = (f'<text x="{w * 0.04:.2f}" y="{h - fs * 2.2:.2f}" font-family="sans-serif" font-size="{fs:.2f}">{_esc(en)}</text>'
            + (f'<text x="{w * 0.04:.2f}" y="{h - fs * 0.8:.2f}" font-family="{CJK_FONT}" font-size="{fs:.2f}">{_esc(zh)}</text>'
               if zh else ""))
    i = svg.rfind("</svg>")
    return svg[:i] + foot + "\n" + svg[i:]


def _xmp(code, title):
    return (f'<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            f'<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier>{code}</dc:identifier>'
            f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{_esc(title)}</rdf:li></rdf:Alt></dc:title>'
            f'<dc:creator><rdf:Seq><rdf:li>Haki Studios</rdf:li></rdf:Seq></dc:creator>'
            f'</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')


def write_pdf(svgs, path, code, title, shrink=None):
    """render SVG pages -> one PDF; optional shrink(path) (recompression); then the FINAL pass: a fresh single-revision
    file with the copy code in /Title /Subject /Keywords + XMP dc:identifier, /Author Haki Studios. Nothing rewrites
    the file after this (the sha256 and the gates read these exact bytes)."""
    import cairosvg
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    w = PdfWriter()
    for s in svgs:
        for pg in PdfReader(io.BytesIO(cairosvg.svg2pdf(bytestring=s.encode("utf-8")))).pages:
            w.add_page(pg)
    w.write(path)
    if shrink:
        shrink(path)
    w = PdfWriter(clone_from=path)
    w.metadata = None
    w.add_metadata({"/Title": title, "/Subject": f"copy {code}", "/Keywords": code, "/Author": "Haki Studios",
                    "/Creator": "Haki Studios", "/Producer": "Haki Studios"})
    st = DecodedStreamObject()
    st.set_data(_xmp(code, title).encode("utf-8"))
    st.update({NameObject("/Type"): NameObject("/Metadata"), NameObject("/Subtype"): NameObject("/XML")})
    w._root_object[NameObject("/Metadata")] = w._add_object(st)
    tmp = path + ".final"
    with open(tmp, "wb") as f:
        w.write(f)
    os.replace(tmp, path)
    FC.strip_creator(path, who=b"Haki Studios")
    return path


# ================================================================ G1 zip allowlist + content
_MAGIC_START = [(b"PK\x03\x04", "zip"), (b"%PDF", "pdf"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"),
                (b"BM", "bmp"), (b"GIF8", "gif"), (b"II*\x00", "tiff"), (b"MM\x00*", "tiff"), (b"LA:", "dst"),
                (b"#PES", "pes"), (b"#PEC", "pec")]
_MAGIC_ANY = [(rb"PK\x03\x04", "zip"), (rb"%PDF-", "pdf"), (rb"\x89PNG\r\n", "png"), (rb"\xff\xd8\xff[\xdb\xe0\xe1\xee]", "jpeg"),
              (rb"GIF8[79]a", "gif"), (rb"(?m)^\s*0\s*\r?\n\s*SECTION\b", "dxf"), (rb"(?i)<svg\b", "svg"),
              (rb"<\?xml", "xml"), (rb"#PES\d{4}", "pes"),
              # HPGL: anchored at a line start, followed by a coordinate pair (build condition 3): "PU leather" is text
              (rb"(?m)^\s*IN;", "hpgl"), (rb"(?m)^\s*P[UDA]\s*-?\d+(?:\.\d+)?\s*[ ,]\s*-?\d+", "hpgl")]
README_MAX = 8 * 1024


def readme_problems(data):
    probs = []
    if len(data) > README_MAX:
        probs.append(f"README.txt is {len(data)} bytes (> {README_MAX})")
    if b"\x00" in data:
        probs.append("README.txt has NUL bytes (binary)")
    for sig, name in _MAGIC_START:
        if data.startswith(sig):
            probs.append(f"README.txt starts with a {name} signature")
    for pat, name in _MAGIC_ANY:
        if re.search(pat, data):
            probs.append(f"README.txt carries a {name} signature")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        probs.append("README.txt is not UTF-8")
    return probs


def g1_zip(zip_path, ref, pdf_check=None):
    """quote zip members are exactly <ref>.pdf + README.txt, and each is what its name says. pdf_check(path) -> probs
    runs G3/G10 on the member's bytes."""
    probs = []
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        return [f"not a zip: {e}"]
    with z:
        names = z.namelist()
        want = {f"{ref}.pdf", "README.txt"}
        if sorted(names) != sorted(want):
            probs.append(f"zip members {names} != {sorted(want)}")
        if len(names) != len(set(names)):
            probs.append("duplicate member names")
        for n in names:
            if n not in want:
                continue
            data = z.read(n)
            if n == "README.txt":
                probs += readme_problems(data)
            else:
                if not data.startswith(b"%PDF"):
                    probs.append(f"{n} does not start %PDF")
                    continue
                with tempfile.TemporaryDirectory() as td:
                    p = os.path.join(td, n)
                    open(p, "wb").write(data)
                    try:
                        from pypdf import PdfReader
                        if not PdfReader(p).pages:
                            probs.append(f"{n}: no pages")
                    except Exception as e:      # noqa: BLE001 - any parse failure = not a PDF
                        probs.append(f"{n} does not parse as a PDF: {type(e).__name__}")
                        continue
                    if pdf_check:
                        probs += [f"{n}: {s}" for s in pdf_check(p)]
    return probs


# ================================================================ G2 vector art fingerprint
G = 24                     # signature grid
MATCH = 0.88               # min two-way coverage for a match
_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def _mat_mul(a, b):
    return a @ b


def _parse_transform(t):
    m = np.eye(3)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", t or ""):
        v = [float(x) for x in _NUM.findall(args)]
        if name == "matrix" and len(v) == 6:
            n = np.array([[v[0], v[2], v[4]], [v[1], v[3], v[5]], [0, 0, 1]])
        elif name == "translate":
            n = np.array([[1, 0, v[0]], [0, 1, v[1] if len(v) > 1 else 0], [0, 0, 1]])
        elif name == "scale":
            sx = v[0]
            sy = v[1] if len(v) > 1 else sx
            n = np.diag([sx, sy, 1.0])
        elif name == "rotate":
            a = math.radians(v[0])
            r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            if len(v) == 3:
                tr = np.array([[1, 0, v[1]], [0, 1, v[2]], [0, 0, 1]])
                tb = np.array([[1, 0, -v[1]], [0, 1, -v[2]], [0, 0, 1]])
                r = tr @ r @ tb
            n = r
        elif name == "skewX":
            n = np.array([[1, math.tan(math.radians(v[0])), 0], [0, 1, 0], [0, 0, 1]])
        elif name == "skewY":
            n = np.array([[1, 0, 0], [math.tan(math.radians(v[0])), 1, 0], [0, 0, 1]])
        else:
            continue
        m = m @ n
    return m


def _cubic(p0, p1, p2, p3, n=16):
    t = np.linspace(0, 1, n)[1:, None]
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def _quad(p0, p1, p2, n=12):
    t = np.linspace(0, 1, n)[1:, None]
    return ((1 - t) ** 2) * p0 + 2 * (1 - t) * t * p1 + t * t * p2


def _arc(p0, rx, ry, phi, fa, fs, p1, n=24):
    """SVG endpoint arc -> points (W3C SVG implementation notes F.6.5)"""
    if rx == 0 or ry == 0 or np.allclose(p0, p1):
        return np.array([p1])
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0 - p1) / 2
    x1 = c * dx + s * dy
    y1 = -s * dx + c * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if fa == fs:
        co = -co
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = c * cx1 - s * cy1 + (p0[0] + p1[0]) / 2
    cy = s * cx1 + c * cy1 + (p0[1] + p1[1]) / 2

    def ang(u, v):
        a = math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
        return a
    t1 = ang((1, 0), ((x1 - cx1) / rx, (y1 - cy1) / ry))
    dt = ang(((x1 - cx1) / rx, (y1 - cy1) / ry), ((-x1 - cx1) / rx, (-y1 - cy1) / ry))
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    ts = t1 + dt * np.linspace(0, 1, n)[1:]
    xs = cx + rx * np.cos(ts) * c - ry * np.sin(ts) * s
    ys = cy + rx * np.cos(ts) * s + ry * np.sin(ts) * c
    return np.stack([xs, ys], 1)


def path_d_points(d):
    """SVG path data -> list of subpaths (each an Nx2 array of flattened points)"""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|" + _NUM.pattern, d or "")
    subs, cur, pts = [], np.zeros(2), []
    start = np.zeros(2)
    i, cmd, last_ctrl, last_cmd = 0, None, None, None

    def nums(k):
        nonlocal i
        v = [float(x) for x in toks[i:i + k]]
        i += k
        return v
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if pts:
                    pts.append(start.copy())
                    subs.append(np.array(pts))
                pts = []
                cur = start.copy()
                last_cmd = cmd
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        base = cur if rel else np.zeros(2)
        try:
            if C == "M":
                x, y = nums(2)
                if pts:
                    subs.append(np.array(pts))
                cur = base + (x, y)
                start = cur.copy()
                pts = [cur.copy()]
                cmd = "l" if rel else "L"
            elif C == "L":
                x, y = nums(2)
                cur = base + (x, y)
                pts.append(cur.copy())
            elif C == "H":
                (x,) = nums(1)
                cur = np.array([(cur[0] if rel else 0) + x, cur[1]])
                pts.append(cur.copy())
            elif C == "V":
                (y,) = nums(1)
                cur = np.array([cur[0], (cur[1] if rel else 0) + y])
                pts.append(cur.copy())
            elif C == "C":
                v = nums(6)
                p1, p2, p3 = base + v[0:2], base + v[2:4], base + v[4:6]
                pts.extend(_cubic(cur, p1, p2, p3))
                last_ctrl, cur = p2, p3
            elif C == "S":
                v = nums(4)
                p1 = 2 * cur - last_ctrl if last_cmd in ("C", "S") and last_ctrl is not None else cur
                p2, p3 = base + v[0:2], base + v[2:4]
                pts.extend(_cubic(cur, p1, p2, p3))
                last_ctrl, cur = p2, p3
            elif C == "Q":
                v = nums(4)
                p1, p2 = base + v[0:2], base + v[2:4]
                pts.extend(_quad(cur, p1, p2))
                last_ctrl, cur = p1, p2
            elif C == "T":
                v = nums(2)
                p1 = 2 * cur - last_ctrl if last_cmd in ("Q", "T") and last_ctrl is not None else cur
                p2 = base + v[0:2]
                pts.extend(_quad(cur, p1, p2))
                last_ctrl, cur = p1, p2
            elif C == "A":
                v = nums(7)
                p1 = base + v[5:7]
                pts.extend(_arc(cur, v[0], v[1], v[2], int(v[3]), int(v[4]), p1))
                cur = p1
            else:
                i += 1
        except ValueError:
            break
        last_cmd = C
        if not pts:
            pts = [cur.copy()]
    if len(pts) > 1:
        subs.append(np.array(pts))
    return [s for s in subs if len(s) > 1]


def _ellipse_pts(cx, cy, rx, ry, n=64):
    t = np.linspace(0, 2 * math.pi, n)
    return np.stack([cx + rx * np.cos(t), cy + ry * np.sin(t)], 1)


_SKIP_TAGS = {"defs", "clipPath", "mask", "pattern", "symbol", "metadata", "title", "desc", "style", "marker"}


def svg_shapes(svg_text):
    """every drawn shape in an SVG (path / rect / circle / ellipse / line / polyline / polygon) as a list of subpaths
    in user units with the element's full transform applied"""
    root = ET.fromstring(svg_text.encode("utf-8") if isinstance(svg_text, str) else svg_text)
    out = []

    def tag(e):
        return e.tag.rsplit("}", 1)[-1]

    def walk(e, m):
        t = tag(e)
        if t in _SKIP_TAGS:
            return
        m = m @ _parse_transform(e.get("transform"))
        f = lambda k: float(_NUM.findall(e.get(k, "0") or "0")[0]) if _NUM.findall(e.get(k, "0") or "0") else 0.0
        subs = []
        if t == "path":
            subs = path_d_points(e.get("d"))
        elif t == "rect":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            subs = [np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]])]
        elif t == "circle":
            subs = [_ellipse_pts(f("cx"), f("cy"), f("r"), f("r"))]
        elif t == "ellipse":
            subs = [_ellipse_pts(f("cx"), f("cy"), f("rx"), f("ry"))]
        elif t == "line":
            subs = [np.array([[f("x1"), f("y1")], [f("x2"), f("y2")]])]
        elif t in ("polyline", "polygon"):
            v = [float(x) for x in _NUM.findall(e.get("points", ""))]
            p = np.array(v[: len(v) // 2 * 2]).reshape(-1, 2)
            if t == "polygon" and len(p):
                p = np.vstack([p, p[:1]])
            subs = [p] if len(p) > 1 else []
        if subs:
            out.append([(np.c_[s, np.ones(len(s))] @ m.T)[:, :2] for s in subs])
        for c in e:
            walk(c, m)
    walk(root, np.eye(3))
    return out


def pdf_shapes(pdf_path):
    """every painted path on every page of a PDF, CTM applied, as lists of subpaths (points). Form XObjects recursed."""
    from pypdf import PdfReader
    from pypdf.generic import ContentStream
    r = PdfReader(pdf_path)
    shapes = []

    def run(content, resources, ctm, depth=0):
        if depth > 8:
            return
        stack, subs, pts = [], [], []
        cur = np.zeros(2)
        start = np.zeros(2)

        def T(x, y):
            return (ctm @ np.array([x, y, 1.0]))[:2]
        try:
            ops = ContentStream(content, r).operations
        except Exception:      # noqa: BLE001 - an unreadable stream draws nothing we can compare
            return
        for operands, op in ops:
            op = op.decode("latin-1") if isinstance(op, bytes) else op
            v = [float(x) for x in operands] if op in ("m", "l", "c", "v", "y", "re", "cm") else None
            if op == "q":
                stack.append(ctm.copy())
            elif op == "Q":
                ctm = stack.pop() if stack else ctm
            elif op == "cm":
                ctm = ctm @ np.array([[v[0], v[2], v[4]], [v[1], v[3], v[5]], [0, 0, 1]])
            elif op == "m":
                if len(pts) > 1:
                    subs.append(np.array(pts))
                cur = np.array(v)
                start = cur.copy()
                pts = [T(*cur)]
            elif op == "l":
                cur = np.array(v)
                pts.append(T(*cur))
            elif op in ("c", "v", "y"):
                if op == "c":
                    p1, p2, p3 = np.array(v[0:2]), np.array(v[2:4]), np.array(v[4:6])
                elif op == "v":
                    p1, p2, p3 = cur, np.array(v[0:2]), np.array(v[2:4])
                else:
                    p1, p2, p3 = np.array(v[0:2]), np.array(v[2:4]), np.array(v[2:4])
                for q in _cubic(cur, p1, p2, p3):
                    pts.append(T(*q))
                cur = p3
            elif op == "h":
                if pts:
                    pts.append(T(*start))
            elif op == "re":
                if len(pts) > 1:
                    subs.append(np.array(pts))
                x, y, w, h = v
                subs.append(np.array([T(x, y), T(x + w, y), T(x + w, y + h), T(x, y + h), T(x, y)]))
                pts = []
            elif op in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n"):
                if len(pts) > 1:
                    subs.append(np.array(pts))
                if op != "n" and subs:
                    shapes.append(subs)
                subs, pts = [], []
            elif op == "Do" and resources is not None:
                xo = resources.get("/XObject")
                xo = xo.get_object() if xo is not None else None
                if xo is None or operands[0] not in xo:
                    continue
                o = xo[operands[0]].get_object()
                if o.get("/Subtype") == "/Form":
                    fm = o.get("/Matrix", [1, 0, 0, 1, 0, 0])
                    fm = [float(x) for x in fm]
                    m2 = ctm @ np.array([[fm[0], fm[2], fm[4]], [fm[1], fm[3], fm[5]], [0, 0, 1]])
                    res = o.get("/Resources")
                    run(o.get_data(), res.get_object() if res is not None else resources, m2, depth + 1)
    for pg in r.pages:
        res = pg.get("/Resources")
        c = pg.get_contents()
        if c is not None:
            run(c, res.get_object() if res is not None else None, np.eye(3))
    return shapes


def _resample(subs, n_total=480):
    lens = [float(np.sum(np.linalg.norm(np.diff(s, axis=0), axis=1))) for s in subs]
    L = sum(lens)
    if L <= 0:
        return np.vstack(subs)
    out = []
    for s, l in zip(subs, lens):
        k = max(2, int(n_total * l / L))
        seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(s, axis=0), axis=1))]
        if seg[-1] <= 0:
            out.append(s[:1])
            continue
        t = np.linspace(0, seg[-1], k)
        out.append(np.stack([np.interp(t, seg, s[:, 0]), np.interp(t, seg, s[:, 1])], 1))
    return np.vstack(out)


def _canon(subs):
    """translate to centroid, rotate to the principal axis, scale the bbox's long side to 1. Returns (points split per
    subpath, aspect, isotropy) or None for a degenerate shape."""
    allp = _resample(subs)
    if len(allp) < 3:
        return None
    c = allp.mean(0)
    X = allp - c
    cov = X.T @ X / len(X)
    ev, evec = np.linalg.eigh(cov)
    if ev[-1] <= 1e-12:
        return None
    ax = evec[:, -1]
    a = math.atan2(ax[1], ax[0])
    R = np.array([[math.cos(-a), -math.sin(-a)], [math.sin(-a), math.cos(-a)]])
    Y = X @ R.T
    lo, hi = Y.min(0), Y.max(0)
    span = float(max(hi - lo))
    if span <= 0:
        return None
    Y = (Y - (lo + hi) / 2) / span
    ext = (hi - lo) / span
    return Y, float(min(ext) / max(ext)), float(ev[0] / ev[-1])


def _grid(Y):
    g = np.zeros((G, G), bool)
    ij = np.clip(((Y + 0.5) * (G - 1e-9)).astype(int), 0, G - 1)
    g[ij[:, 1], ij[:, 0]] = True
    return g


def _rot(Y, deg):
    a = math.radians(deg)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    Z = Y @ R.T
    lo, hi = Z.min(0), Z.max(0)
    return (Z - (lo + hi) / 2) / float(max(hi - lo))


def signature(subs, variants=True):
    """shape signature: canonical occupancy grid(s). variants=True also returns the 180° turn and both mirrors
    (build condition 2: mirrored art must match), plus 45° steps for a near-isotropic shape whose principal axis is
    unstable."""
    cn = _canon(subs)
    if cn is None:
        return None
    Y, aspect, iso = cn
    vs = [Y]
    if variants:
        vs = [Y * f for f in (np.array([1, 1]), np.array([-1, 1]), np.array([1, -1]), np.array([-1, -1]))]
        if iso > 0.7:
            vs += [_rot(v, d) for v in list(vs) for d in (45, 90, 135)]
    return dict(aspect=aspect, grids=[_grid(v) for v in vs])


def _dil(g):
    from scipy.ndimage import binary_dilation
    return binary_dilation(g, iterations=1)


def sig_match(a, b):
    """two-way coverage of a's best variant vs b's canonical grid (each dilated by one cell)"""
    if abs(a["aspect"] - b["aspect"]) > 0.15 * max(a["aspect"], b["aspect"], 0.05):
        return 0.0
    gb = b["grids"][0]
    db = _dil(gb)
    best = 0.0
    for ga in a["grids"]:
        if not ga.any() or not gb.any():
            continue
        cov_a = (ga & db).sum() / ga.sum()
        cov_b = (gb & _dil(ga)).sum() / gb.sum()
        best = max(best, min(cov_a, cov_b))
    return float(best)


def _dp(points, tol):
    """Douglas-Peucker vertex count"""
    if len(points) < 3:
        return len(points)
    a, b = points[0], points[-1]
    d = b - a
    nrm = np.hypot(*d)
    if nrm == 0:
        dist = np.linalg.norm(points - a, axis=1)
    else:
        q = points - a
        dist = np.abs(d[0] * q[:, 1] - d[1] * q[:, 0]) / nrm
    k = int(np.argmax(dist))
    if dist[k] <= tol:
        return 2
    return _dp(points[: k + 1], tol) + _dp(points[k:], tol) - 1


_SIMPLE_REFS = None


def _simple_refs():
    global _SIMPLE_REFS
    if _SIMPLE_REFS is None:
        refs = []
        for asp in (1.0, 0.85, 0.7, 0.55, 0.4, 0.25, 0.12):
            refs.append(signature([_ellipse_pts(0, 0, 1, asp)], variants=False))
            refs.append(signature([np.array([[-1, -asp], [1, -asp], [1, asp], [-1, asp], [-1, -asp]])], variants=False))
            for rr in (0.15, 0.3):
                r = rr * asp
                t = np.linspace(0, math.pi / 2, 8)
                pts = []
                for cx, cy, a0 in ((1 - r, asp - r, 0), (-1 + r, asp - r, 90), (-1 + r, -asp + r, 180), (1 - r, -asp + r, 270)):
                    pts.extend(np.stack([cx + r * np.cos(t + math.radians(a0)), cy + r * np.sin(t + math.radians(a0))], 1))
                pts.append(pts[0])
                refs.append(signature([np.array(pts)], variants=False))
        _SIMPLE_REFS = [s for s in refs if s]
    return _SIMPLE_REFS


def is_simple(subs):
    """complexity floor (build condition 2): plain rect / rounded rect / circle / ellipse / line / few-corner polygon
    art carries no design and would match a placeholder box or an outline, so it is not fingerprinted"""
    allp = np.vstack(subs)
    span = float(max(allp.max(0) - allp.min(0)))
    if span <= 0:
        return True
    verts = sum(_dp(s, 0.02 * span) for s in subs)
    if verts <= 8:
        return True
    sig = signature(subs, variants=True)
    if sig is None:
        return True
    return any(sig_match(sig, ref) >= MATCH for ref in _simple_refs())


def art_signatures(art_svgs):
    """[(source, index, signature)] for every fingerprintable art shape, and how many were below the floor"""
    sigs, simple = [], 0
    for src in art_svgs:
        txt = open(src, encoding="utf-8").read() if os.path.exists(str(src)) else src
        name = os.path.basename(src) if os.path.exists(str(src)) else "<svg text>"
        for i, subs in enumerate(svg_shapes(txt)):
            if is_simple(subs):
                simple += 1
                continue
            s = signature(subs, variants=True)
            if s:
                sigs.append((name, i, s))
    return sigs, simple


def g2_art(pdf_path, art_sigs):
    """hits [(page shape index, art source, art index, score)]: any PDF path whose signature matches an art shape"""
    hits = []
    for j, subs in enumerate(pdf_shapes(pdf_path)):
        allp = np.vstack(subs)
        if len(allp) < 3:
            continue
        ps = signature(subs, variants=False)
        if ps is None:
            continue
        for name, i, s in art_sigs:
            sc = sig_match(s, ps)
            if sc >= MATCH:
                hits.append((j, name, i, round(sc, 3)))
                break
    return hits


# ================================================================ G3 embedded rasters
PHASH_MAX = 4              # build condition 4: tight
MAD_MAX = 0.05             # mean abs pixel difference on 64x64 grey, 0..1
BLOCK_MAX = 0.12           # worst 8x8 block of that difference: a small mark on the hatch (a 16 px dot = 0.37) is red


def _flat(im):
    from PIL import Image
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    return im.convert("L")


def phash(im):
    from PIL import Image
    from scipy.fft import dctn
    a = np.asarray(_flat(im).resize((32, 32), Image.LANCZOS), float)
    d = dctn(a, norm="ortho")[:8, :8].flatten()
    return d[1:] > np.median(d[1:])


def _small(im):
    from PIL import Image
    return np.asarray(_flat(im).resize((64, 64), Image.LANCZOS), float) / 255.0


def raster_match(im, ref):
    """decoded-pixel match (survives recompression): pHash distance <= PHASH_MAX AND pixel MAD <= MAD_MAX AND no 8x8
    block over BLOCK_MAX (build condition 4: art overlaid on the hatch must not pass as the hatch)"""
    dist = int(np.sum(phash(im) != phash(ref)))
    diff = np.abs(_small(im) - _small(ref))
    mad = float(np.mean(diff))
    blk = float(diff.reshape(8, 8, 8, 8).mean(axis=(1, 3)).max())
    return dist <= PHASH_MAX and mad <= MAD_MAX and blk <= BLOCK_MAX, dist, round(mad, 4), round(blk, 4)


def pdf_images(pdf_path):
    """[(page_no, name, PIL image)] for every image on every page (pypdf decodes masks into the image)"""
    from pypdf import PdfReader
    out = []
    for i, pg in enumerate(PdfReader(pdf_path).pages, 1):
        for img in pg.images:
            out.append((i, img.name, img.image))
    return out


def g3_rasters(pdf_path, allow_images):
    """every embedded image must match one allowlisted image (the hatch always is)"""
    from PIL import Image
    refs = [Image.open(io.BytesIO(hatch_png()))]
    for a in allow_images:
        refs.append(Image.open(a) if isinstance(a, (str, os.PathLike)) else a)
    probs = []
    for pno, name, im in pdf_images(pdf_path):
        ms = [raster_match(im, r) for r in refs]
        if not any(m[0] for m in ms):
            best = min(ms, key=lambda m: (m[1], m[2]))
            probs.append(f"page {pno} image {name} is not on the allowlist (closest pHash {best[1]}, MAD {best[2]}, "
                         f"worst block {best[3]})")
    return probs


# ================================================================ G4 / G5 / G9 text scans
def g4_prices(texts):
    """texts: {source: text}"""
    pats = FC.price_patterns()
    return [(src, pat, snip) for src, tx in texts.items() for _, pat, snip in FC.scan(tx, pats)]


def _answer_strings(rec):
    out = []
    if isinstance(rec, dict):
        for k, v in rec.items():
            if k.startswith("factory_answers") and isinstance(v, str):
                out.append(v)
            elif isinstance(v, (dict, list)):
                out += _answer_strings(v)
    elif isinstance(rec, list):
        for v in rec:
            out += _answer_strings(v)
    return out


def factory_records(factory_json=FACTORY_JSON):
    """{factory id: its factory.json record} — the top-level record is 'mandy' (factory.json suppliers._doc)"""
    if not factory_json or not os.path.exists(factory_json):
        return {}
    d = json.load(open(factory_json, encoding="utf-8"))
    recs = {"mandy": {k: v for k, v in d.items() if k != "suppliers"}}
    for k, v in (d.get("suppliers") or {}).items():
        if not k.startswith("_"):
            recs[k] = v
    return recs


def _phrase(s):
    toks = [re.escape(t) for t in re.split(r"[\s\-_.]+", s.strip()) if t]
    return r"(?i)(?<![0-9A-Za-z])" + r"[\s\-_.]*".join(toks) + r"(?![0-9A-Za-z])" if toks else None


def others_patterns(suppliers, recipient, factory_json=FACTORY_JSON):
    """G5 patterns for every supplier except the recipient: legal name EN + 中文, registry key, contact names +
    nicknames (private store), and every factory.json answer string (split into clauses of >= 20 chars)"""
    pats = []
    recs = factory_records(factory_json)
    for key in sorted(set(suppliers) | set(recs)):
        if key == recipient or key.startswith("_"):
            continue
        s = suppliers.get(key, {})
        names = [key, s.get("legal_name"), s.get("legal_name_zh")]
        for c in s.get("contacts", []):
            names += [c.get("name")] + list(c.get("nicknames", []))
        for n in names:
            if n and str(n).strip():
                n = str(n).strip()
                pats.append((key, re.escape(n) if re.search(r"[　-鿿]", n) else _phrase(n)))
        for ans in _answer_strings(recs.get(key, {})):
            for cl in re.split(r"[;.]\s+", ans):
                cl = cl.strip(" ;.")
                if len(cl) >= 20:
                    pats.append((key, r"(?i)" + r"\s+".join(re.escape(w) for w in cl.split())))
    return [(k, p) for k, p in pats if p]


def g5_others(texts, suppliers, recipient, factory_json=FACTORY_JSON):
    hits = []
    for key, pat in others_patterns(suppliers, recipient, factory_json):
        for src, tx in texts.items():
            for m in re.finditer(pat, FC._norm(tx)):
                hits.append((src, key, m.group(0)))
    return hits


def denylist_patterns(names):
    return [p for p in (_phrase(n) for n in names if n and n.strip() and not n.startswith("#")) if p]


def load_denylist(path):
    if not path or not os.path.exists(path):
        return []
    return [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip() and not ln.startswith("#")]


def g9_denylist(texts, names):
    pats = denylist_patterns(names)
    return [(src, m.group(0)) for src, tx in texts.items() for p in pats for m in re.finditer(p, FC._norm(tx))]


# ================================================================ G6 marks
def pdf_meta(pdf_path):
    from pypdf import PdfReader
    r = PdfReader(pdf_path)
    meta = {k: str(v) for k, v in (r.metadata or {}).items()}
    raw = open(pdf_path, "rb").read().decode("latin-1")
    m = re.search(r"<dc:identifier>([^<]*)</dc:identifier>", raw)
    meta["xmp:identifier"] = m.group(1).strip() if m else ""
    return meta


def g6_marks(pdf_path, register, code, factory_id, legal_name, style, tier):
    probs = []
    pages = FC.pdf_texts(pdf_path)
    for i, tx in enumerate(pages, 1):
        t = FC._norm(tx)
        if legal_name not in t:
            probs.append(f"page {i}: recipient legal name missing")
        if code not in t:
            probs.append(f"page {i}: copy code missing")
    meta = pdf_meta(pdf_path)
    for k in ("/Keywords", "/Subject", "xmp:identifier"):
        if code not in meta.get(k, ""):
            probs.append(f"PDF metadata {k} lacks the copy code")
    row = register.find(code)
    if row is None:
        return probs + [f"copy code {code} not in the register"]
    if row["factory_id"] != factory_id:
        probs.append(f"register row for {code} names factory {row['factory_id']!r}, not {factory_id!r}")
    if row.get("factory_legal_name") != legal_name:
        probs.append(f"register row for {code}: legal name differs")
    if row["style"] != style or row["tier"] != tier:
        probs.append(f"register row for {code} is {row['style']}/{row['tier']}, not {style}/{tier}")
    name = os.path.basename(pdf_path)
    sh = {f["name"]: f["sha256"] for f in row.get("files", [])}
    if name not in sh:
        probs.append(f"register row for {code} has no sha256 for {name}")
    elif sh[name] != sha256_file(pdf_path):
        probs.append(f"{name} sha256 differs from the register (changed after registering)")
    trip = tuple(row["variation"][k] for k in "abc")
    dup = [r["copy_code"] for r in register.rows() if r["copy_code"] != code and r["style"] == style
           and r["tier"] == tier and r.get("status") != "failed" and tuple(r["variation"][k] for k in "abc") == trip]
    if dup:
        probs.append(f"variation triple {trip} also used by {dup}")
    return probs


# ================================================================ G7 agreement
def g7_agreement(agreements, factory_id, legal_name, today=None):
    today = today or _dt.date.today()
    recs = [a for a in agreements if a.get("factory_id") == factory_id]
    if not recs:
        return [f"no agreement record for {factory_id!r}"]
    best = []
    for a in recs:
        p = []
        try:
            d = _dt.date.fromisoformat(str(a.get("signed_on", "")))
            if d > today:
                p.append(f"signed_on {d} is in the future")
        except ValueError:
            p.append("signed_on is empty or not a date")
        if a.get("legal_name") != legal_name:
            p.append("agreement legal_name differs from the register")
        if not str(a.get("doc_ref", "")).strip():
            p.append("doc_ref is empty")
        if not str(a.get("version", "")).strip():
            p.append("version is empty")
        if a.get("recorded_by") not in AGREEMENT_RECORDERS:
            p.append(f"recorded_by {a.get('recorded_by')!r} is not one of {sorted(AGREEMENT_RECORDERS)}")
        if not p:
            return []
        best = best or p
    return best


# ================================================================ G10 PDF structure
_BAD_KEYS = {"/EmbeddedFile", "/EmbeddedFiles", "/JavaScript", "/JS", "/OCProperties", "/AA", "/OpenAction"}
_BAD_RAW = [rb"/EmbeddedFiles?(?![A-Za-z0-9])", rb"/FileAttachment(?![A-Za-z0-9])", rb"/JavaScript(?![A-Za-z0-9])",
            rb"/JS(?![A-Za-z0-9+#])", rb"/OCProperties(?![A-Za-z0-9])", rb"/AA(?![A-Za-z0-9+#])",
            rb"/OpenAction(?![A-Za-z0-9])"]


def g10_structure(pdf_path):
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject, ArrayObject, IndirectObject
    raw = open(pdf_path, "rb").read()
    probs = []
    if raw.count(b"%%EOF") != 1 or raw.count(b"startxref") != 1:
        probs.append(f"{raw.count(b'%%EOF')} %%EOF / {raw.count(b'startxref')} startxref (incremental update)")
    for pat in _BAD_RAW:
        if re.search(pat, raw):
            probs.append(f"raw bytes carry {pat.decode()}")
    r = PdfReader(pdf_path)
    if "/Prev" in r.trailer:
        probs.append("trailer has /Prev (incremental update)")
    seen = set()

    def walk(o, depth=0):
        if depth > 60:
            return
        if isinstance(o, IndirectObject):
            k = (o.idnum, o.generation)
            if k in seen:
                return
            seen.add(k)
            try:
                o = o.get_object()
            except Exception:      # noqa: BLE001
                return
        if isinstance(o, DictionaryObject):
            for k, v in o.items():
                if k in _BAD_KEYS:
                    probs.append(f"object has {k}")
                if k == "/Subtype" and v in ("/FileAttachment", "/EmbeddedFile"):
                    probs.append(f"object /Subtype {v}")
                if k == "/S" and v == "/JavaScript":
                    probs.append("action /S /JavaScript")
                walk(v, depth + 1)
        elif isinstance(o, ArrayObject):
            for v in o:
                walk(v, depth + 1)
    walk(r.trailer)
    return sorted(set(probs))


# ================================================================ README
def quote_readme(ref, legal, legal_zh, code):
    en, zh = footer_texts(legal, legal_zh, code, QUOTE)
    return "\n".join([
        f"Haki Studios · request for quotation {ref}", "",
        en, zh, "",
        f"This package holds one document: {ref}.pdf.",
        "Please fill every blank on the quote sheet and answer the questions page.",
        "Decoration artwork, stitch and pattern data are supplied to the factory we award, after an agreement.",
        "Please do not forward, show or reuse this document.", ""])


def award_readme(ref, legal, legal_zh, code, marked, unmarked):
    en, zh = footer_texts(legal, legal_zh, code, AWARD)
    lines = [f"Haki Studios · production reference {ref}", "", en, zh, "", "Contents:"]
    lines += [f"  {n}  (copy {code} in its header)" for n in marked]
    lines += [f"  {n}  (this format has no header field: not marked)" for n in unmarked]
    lines += ["", "Please do not forward, show or reuse these documents.", ""]
    return "\n".join(lines)


# ================================================================ award reference-file marks
def mark_ref_file(path, code):
    """write the copy code into the file's own header field; return True if marked (and read back), False if the
    format has no field (JEF / HUS / XXX / EXP / BMP / other)"""
    ext = os.path.splitext(path)[1].lower()
    raw = bytearray(open(path, "rb").read())
    lab = code.encode("ascii").ljust(16)
    if ext == ".dst" and raw[:3] == b"LA:":
        raw[3:19] = lab
    elif ext == ".pes" and raw[:4] == b"#PES":
        off = int.from_bytes(raw[8:12], "little")
        if raw[off:off + 3] != b"LA:":
            return False
        raw[off + 3:off + 19] = lab
    elif ext == ".svg":
        s = raw.decode("utf-8")
        s = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + f"<metadata>HAKI-COPY {code}</metadata>", s, count=1)
        raw = bytearray(s.encode("utf-8"))
    elif ext == ".dxf":
        raw = bytearray(f"999\nHAKI-COPY {code}\n".encode("ascii")) + raw
    elif ext == ".png":
        from PIL import Image
        from PIL.PngImagePlugin import PngInfo
        im = Image.open(path)
        info = PngInfo()
        info.add_text("HakiCopy", code)
        b = io.BytesIO()
        im.save(b, "PNG", pnginfo=info)
        raw = bytearray(b.getvalue())
    elif ext == ".pdf":
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=path)
        w.add_metadata({"/Keywords": code, "/Subject": f"copy {code}", "/Author": "Haki Studios"})
        b = io.BytesIO()
        w.write(b)
        raw = bytearray(b.getvalue())
    else:
        return False
    open(path, "wb").write(bytes(raw))
    if readback_mark(path) != code:
        raise BuildRefused(f"{os.path.basename(path)}: copy code did not read back after marking")
    return True


def readback_mark(path):
    """the copy code a file's header carries (None = none)"""
    ext = os.path.splitext(path)[1].lower()
    raw = open(path, "rb").read()
    m = None
    if ext == ".dst" and raw[:3] == b"LA:":
        m = raw[3:19].decode("ascii", "replace").strip()
    elif ext == ".pes" and raw[:4] == b"#PES":
        off = int.from_bytes(raw[8:12], "little")
        if raw[off:off + 3] == b"LA:":
            m = raw[off + 3:off + 19].decode("ascii", "replace").strip()
    elif ext in (".svg", ".dxf"):
        mm = re.search(rb"HAKI-COPY ([0-9A-Z]{6})", raw[:4096] if ext == ".dxf" else raw)
        m = mm.group(1).decode() if mm else None
    elif ext == ".png":
        from PIL import Image
        m = Image.open(path).text.get("HakiCopy")
    elif ext == ".pdf":
        from pypdf import PdfReader
        m = str((PdfReader(path).metadata or {}).get("/Keywords", "")).strip() or None
    return m if m and re.fullmatch(r"[0-9A-Z]{6}", m) else None


# ================================================================ builds
def _texts_for(pdf_path, readme_text=None, member_names=()):
    t = {f"page {i}": tx for i, tx in enumerate(FC.pdf_texts(pdf_path), 1)}
    t["pdf file text + metadata"] = FC.file_text(pdf_path)
    if readme_text is not None:
        t["README.txt"] = readme_text
    if member_names:
        t["member names"] = " ".join(member_names)
    return t


def _render_internal_texts(pages, style, rev):
    """text of the internal copy (every page except QUOTE_ONLY ones), used by the blind checks"""
    import cairosvg
    from pypdf import PdfReader
    ctx = Ctx(INTERNAL, "XXXXXX", "internal", "", "", "", 0, [])
    out = []
    for p in FC.tier_pages(pages, INTERNAL):
        svg = p.svg(ctx) if callable(p.svg) else p.svg
        if not svg:
            continue
        for pg in PdfReader(io.BytesIO(cairosvg.svg2pdf(bytestring=svg.encode("utf-8")))).pages:
            out.append(FC._norm(pg.extract_text() or ""))
    return out


def _fid(factory):
    return factory["id"] if isinstance(factory, dict) else factory


def _finish(result, out_dir, code, zip_tmp, zip_final, reg):
    os.makedirs(os.path.join(out_dir, "marks"), exist_ok=True)
    gpath = os.path.join(out_dir, "marks", f"{code}_gate.json")
    with open(gpath, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False, sort_keys=True, default=str)
    gsha = sha256_file(gpath)
    if result["ok"]:
        os.replace(zip_tmp, zip_final)
        files = reg.find(code)["files"] + [dict(name=os.path.basename(zip_final), sha256=sha256_file(zip_final))]
        reg.update(code, status="passed", gate_sha256=gsha, files=files, built_at=_now())
    else:
        if os.path.exists(zip_tmp):
            os.remove(zip_tmp)
        reg.update(code, status="failed", gate_sha256=gsha, built_at=_now())
        bad = {k: v for k, v in result["gates"].items() if v}
        raise BuildRefused(f"copy {code}: gates failed: " + "; ".join(f"{k}: {v[:3]}" for k, v in bad.items()), result)
    result["gate_json"] = gpath
    result["gate_sha256"] = gsha
    return result


def build_quote_pack(pages, factory, *, style, rev, out_dir, store, qc_wordings, optional_questions,
                     decorations=(), art_svgs=(), allow_images=(), denylist=(), denylist_file=None,
                     current_rev=None, internal_texts=None, factory_json=FACTORY_JSON, shrink=None,
                     force_variation=None, tamper=None, art_simple_ok=False):
    """one marked quote copy for one factory -> out_dir/<ref>.zip (<ref>.pdf + README.txt). Raises BuildRefused.
    tamper(stage, path) is a TEST hook: it may change the bytes after registering (the G6 sha red)."""
    fid = _fid(factory)
    sup = store.supplier(fid)
    legal, legal_zh = sup["legal_name"], sup.get("legal_name_zh", "")
    wordings = check_wordings(qc_wordings)
    names = list(denylist) + load_denylist(denylist_file)
    if not names:
        raise BuildRefused("G9 denylist is empty: seed it with the product, collection, character and style names")
    art_sigs, n_simple = art_signatures(art_svgs)
    if decorations and art_svgs and not art_sigs and not art_simple_ok:
        raise BuildRefused(f"G2 is blind: all {n_simple} art shapes are below the complexity floor "
                           "(pass art_simple_ok=True only after a person looked at the art)")
    reg = store.register(style)
    var = pick_variation(reg.used_triples(style, QUOTE), len(optional_questions), force_variation)
    qs = question_order(list(optional_questions), var["b"])
    fp = dict(qc_note=wordings[var["a"]], questions=qs[: min(4, len(qs))], label_style=var["c"])
    row = reg.reserve(style=style, rev=rev, tier=QUOTE, factory_id=fid, legal_name=legal, variation=var,
                      fingerprint=fp, ref_prefix="HK-Q")                       # build condition 1: reserve first
    code, ref = row["copy_code"], row["quote_ref"]
    ctx = Ctx(QUOTE, code, ref, legal, legal_zh, wordings[var["a"]], var["c"], qs)
    sel = FC.tier_pages(pages, QUOTE)
    en, zh = footer_texts(legal, legal_zh, code, QUOTE)
    svgs = [add_footer(p.svg(ctx) if callable(p.svg) else p.svg, en, zh) for p in sel]
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix=f"qp-{code}-", dir=out_dir)
    try:
        pdf = write_pdf(svgs, os.path.join(work, f"{ref}.pdf"), code, ref, shrink=shrink)
        readme = quote_readme(ref, legal, legal_zh, code)
        rpath = os.path.join(work, "README.txt")
        open(rpath, "w", encoding="utf-8").write(readme)
        reg.update(code, files=[dict(name=f"{ref}.pdf", sha256=sha256_file(pdf)),
                                dict(name="README.txt", sha256=sha256_file(rpath))], status="built")
        if tamper:
            tamper("after_register", pdf)
        zip_tmp = os.path.join(work, f"{ref}.zip")
        with zipfile.ZipFile(zip_tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(pdf, f"{ref}.pdf")
            z.write(rpath, "README.txt")
        internal = internal_texts if internal_texts is not None else _render_internal_texts(pages, style, rev)
        texts = _texts_for(pdf, readme, [f"{ref}.pdf", "README.txt", f"{ref}.zip"])
        g8 = FC.tier_gate(pages, QUOTE, decorated=bool(decorations))
        lg = FC.leak_gate({k: v for k, v in texts.items() if k != "member names"}, internal, current_rev=current_rev)
        if not lg["ok"]:
            g8 += [f"leak_gate: blind={lg['blind']} empty={lg['empty']} hits={lg['factory'][:5]}"]
        g9 = [f"{s}: {m!r}" for s, m in g9_denylist(texts, names)]
        if not g9_denylist({"internal": " ".join(internal)}, names):
            g9.append("blind: the denylist finds nothing in the internal copy")
        pdf_check = lambda p: g3_rasters(p, allow_images) + g10_structure(p)    # noqa: E731
        gates = dict(
            G1=g1_zip(zip_tmp, ref, pdf_check=pdf_check),
            G2=[f"page path {j} matches art {n}#{i} ({s})" for j, n, i, s in g2_art(pdf, art_sigs)],
            G3=g3_rasters(pdf, allow_images),
            G4=[f"{s}: {sn!r}" for s, _, sn in g4_prices(texts)],
            G5=[f"{s}: {k}: {m!r}" for s, k, m in g5_others(texts, store.suppliers(), fid, factory_json)],
            G6=g6_marks(pdf, reg, code, fid, legal, style, QUOTE),
            G7=[],                                                        # award only
            G8=g8, G9=g9, G10=g10_structure(pdf))
        result = dict(ok=not any(gates.values()), tier=QUOTE, style=style, rev=rev, copy_code=code, ref=ref,
                      factory_id=fid, variation=var, gates=gates, art_fingerprinted=len(art_sigs),
                      art_below_floor=n_simple, pdf_sha256=sha256_file(pdf))
        zip_final = os.path.join(out_dir, f"{ref}.zip")
        res = _finish(result, out_dir, code, zip_tmp, zip_final, reg)
        res["zip"] = zip_final
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build_award_pack(pages, factory, *, style, rev, out_dir, store, refzip_tree, current_rev=None,
                     internal_texts=None, factory_json=FACTORY_JSON, today=None, shrink=None):
    """the award copy for the awarded factory: G7 (agreement record) FIRST, then pages (award tier) + every reference
    file under refzip_tree, each marked with the copy code where its format has a header field."""
    fid = _fid(factory)
    sup = store.supplier(fid)
    legal, legal_zh = sup["legal_name"], sup.get("legal_name_zh", "")
    g7 = g7_agreement(store.agreements(), fid, legal, today)
    if g7:
        raise BuildRefused(f"G7 agreement: {g7}", dict(ok=False, gates=dict(G7=g7)))
    agr = next(a for a in store.agreements() if a.get("factory_id") == fid and not g7_agreement([a], fid, legal, today))
    reg = store.register(style)
    var = pick_variation(reg.used_triples(style, AWARD), 4)
    row = reg.reserve(style=style, rev=rev, tier=AWARD, factory_id=fid, legal_name=legal, variation=var,
                      fingerprint=dict(label_style=var["c"]), ref_prefix="HK-A")
    code, ref = row["copy_code"], row["quote_ref"]
    reg.update(code, agreement_ref=agr.get("doc_ref"))
    ctx = Ctx(AWARD, code, ref, legal, legal_zh, "", var["c"], [])
    sel = FC.tier_pages(pages, AWARD)
    en, zh = footer_texts(legal, legal_zh, code, AWARD)
    svgs = [add_footer(p.svg(ctx) if callable(p.svg) else p.svg, en, zh) for p in sel]
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix=f"ap-{code}-", dir=out_dir)
    try:
        pdf = write_pdf(svgs, os.path.join(work, f"{ref}.pdf"), code, ref, shrink=shrink)
        refdir = os.path.join(work, "reference")
        shutil.copytree(refzip_tree, refdir)
        marked, unmarked, files = [], [], []
        for dp, _, fs in os.walk(refdir):
            for fn in sorted(fs):
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, work)
                (marked if mark_ref_file(p, code) else unmarked).append(rel)
                files.append(dict(name=rel, sha256=sha256_file(p)))
        readme = award_readme(ref, legal, legal_zh, code, marked, unmarked)
        rpath = os.path.join(work, "README.txt")
        open(rpath, "w", encoding="utf-8").write(readme)
        reg.update(code, files=[dict(name=f"{ref}.pdf", sha256=sha256_file(pdf)),
                                dict(name="README.txt", sha256=sha256_file(rpath))] + files, status="built")
        zip_tmp = os.path.join(work, f"{ref}.zip")
        with zipfile.ZipFile(zip_tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(pdf, f"{ref}.pdf")
            z.write(rpath, "README.txt")
            for f in files:
                z.write(os.path.join(work, f["name"]), f["name"])
        internal = internal_texts if internal_texts is not None else _render_internal_texts(pages, style, rev)
        texts = _texts_for(pdf, readme)
        g8 = FC.tier_gate(pages, AWARD)
        lg = FC.leak_gate(texts, internal, current_rev=current_rev)
        if not lg["ok"]:
            g8 += [f"leak_gate: blind={lg['blind']} empty={lg['empty']} hits={lg['factory'][:5]}"]
        gates = dict(
            G1=[], G2=[], G3=[], G9=[],                                    # quote only
            G4=[f"{s}: {sn!r}" for s, _, sn in g4_prices(texts)],
            G5=[f"{s}: {k}: {m!r}" for s, k, m in g5_others(texts, store.suppliers(), fid, factory_json)],
            G6=g6_marks(pdf, reg, code, fid, legal, style, AWARD),
            G7=g7_agreement(store.agreements(), fid, legal, today),
            G8=g8, G10=g10_structure(pdf))
        result = dict(ok=not any(gates.values()), tier=AWARD, style=style, rev=rev, copy_code=code, ref=ref,
                      factory_id=fid, variation=var, gates=gates, marked=marked, unmarked=unmarked,
                      pdf_sha256=sha256_file(pdf))
        zip_final = os.path.join(out_dir, f"{ref}.zip")
        res = _finish(result, out_dir, code, zip_tmp, zip_final, reg)
        res["zip"] = zip_final
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)
