"""Quote pack vs award pack (docs/QUOTE_PACK_SPEC.md, LESSONS E16): every gate G1-G10 red-then-green, the 5 build
conditions from #67, and the DoD (a quote pack has no art / stitch / chart / pattern file and carries a mark naming
its factory, found by trace_mark). Fixtures only: two fake factories in a tmp private store, no real names."""
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "engine"))
import factory_copy as FC                        # noqa: E402
import quote_pack as QP                          # noqa: E402
import trace_mark as TM                          # noqa: E402
from factory_copy import Page, QUOTE, AWARD, INTERNAL, FACTORY  # noqa: E402

STYLE, REV = "HK-TEST-01", "Rev C"
QC = {"wordings": [
    "Measure flat, garment buttoned, no tension; tolerances apply to the finished piece.",
    "Lay the piece flat, fastened, without stretching; the tolerance applies after finishing.",
    "Measure with the garment laid flat and closed, relaxed; tolerances are for the finished garment.",
    "All measurements taken flat, closed, unstretched; each tolerance is on the finished garment."],
    "checked_equivalent_by": "fixture person"}
OPTIONAL_QS = ["Can you supply the ribbing in a matching dye lot?",
               "Which embroidery machines (heads, max colours) do you run?",
               "Do you knit the body fabric in house or buy it in?",
               "What is your carton size for 50 pieces folded?",
               "Can you pre-shrink the fabric before cutting?"]
REQUIRED_QS = ["Please confirm the sample lead time in days."]
DENY = ["Starfall", "Moon Bunny", STYLE, "HK TEST 01"]
SUPPLIERS = {
    "fixture-a": {"legal_name": "Alpha Garment Co Ltd", "legal_name_zh": "阿尔法服装有限公司",
                  "contacts": [{"name": "Ada Fixture", "nicknames": ["Ada"]}]},
    "fixture-b": {"legal_name": "Bravo Knitting Factory", "legal_name_zh": "布拉沃针织厂",
                  "contacts": [{"name": "Bo Fixture", "nicknames": ["Bobo"]}]},
}
# a design (not a simple shape): an asymmetric star with a notch - the art a quote copy must never carry
STAR = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M50 4 L61 38 L97 38 L68 59 L79 94 '
        'L50 72 L21 94 L32 59 L3 38 L39 38 L44 20 L48 30 Z"/></svg>')
OUTLINE = ('<path d="M90 40 L120 32 L150 40 L170 70 L160 78 L150 66 L150 170 L90 170 L90 66 L80 78 L70 70 Z" '
           'fill="none" stroke="black" stroke-width="0.5"/>')


def _deco():
    return [QP.Decoration(n=1, method="embroidery", w_mm=120, h_mm=80, placement="centre front, 80 mm below HPS",
                          colours=6, stitches=13780, box=(100, 80, 40, 28))]


def quote_spec():
    return QP.QuoteSpec(category="fleece pullover, unisex", size_range="XS-3XL",
                        colourways=["Pantone 19-4052 TCX (body)"], port_of_loading="Ningbo")


def pages(extra=()):
    """a quote-ready page set: quote-only pages + award/internal ones (the award flats carry the art)"""
    q = quote_spec()
    deco = _deco()
    txt = lambda title, lines: QP.svg_page(title, lines)       # noqa: E731
    ps = [
        QP.cover_page(q), QP.quote_sheet_page(q),
        Page("A0", "cover", "Cover", FACTORY, txt("Cover", ["Starfall Moon Bunny hoodie HK-TEST-01 Rev C"])),
        QP.flats_placeholder_page(OUTLINE, deco, ["Front"]),
        Page("A2", "flats", "Flats", FACTORY, QP.svg_page("Flats", ["Front, art at centre front"],
                                                          extra=f'<g transform="translate(100 60) scale(0.5)">{STAR[STAR.index("<path"):-6]}</g>')),
        QP.measurements_page("M", "XS-3XL", [("A", "Body length HPS", 700, 10), ("B", "1/2 chest", 600, 10)]),
        Page("A3", "measurements", "Measurements", FACTORY, txt("Measurements", ["Graded chart XS-3XL"])),
        Page("A4", "bom", "BOM", QUOTE, txt("BOM", ["Body: 400 gsm cotton fleece, brushed back", "Rib: 1x1 cotton rib"])),
        Page("A5", "construction", "Construction", QUOTE, txt("Construction", ["Overlock 4-thread, coverstitch hems"])),
        Page("A6", "labels_packing", "Labels", QUOTE, txt("Labels and packing", ["Woven neck label, care label left seam"])),
        QP.decoration_spec_page(deco),
        Page("A7", "artwork_placement", "Placement", FACTORY, txt("Artwork placement", ["E1 centre front, 80 mm below HPS"])),
        Page("A8", "artwork_summary", "Embroidery", FACTORY, txt("Embroidery artwork", ["E1 stitch file 13,780 stitches"])),
        Page("A8b", "artwork_element", "E1", FACTORY, txt("E1 at 1:1", ["E1 Starfall star, 6 threads"])),
        QP.factory_questions_page(REQUIRED_QS, OPTIONAL_QS),
        Page("I1", "decisions", "Decisions", INTERNAL, txt("Decisions", ["founder 19 Oct: Starfall body colour, gate PASS"])),
    ]
    return ps + list(extra)


@pytest.fixture
def store(tmp_path):
    d = tmp_path / "private"
    d.mkdir()
    (d / "suppliers.json").write_text(json.dumps(SUPPLIERS, ensure_ascii=False), encoding="utf-8")
    (d / "agreements.json").write_text("[]", encoding="utf-8")
    return QP.PrivateStore(str(d))


def qbuild(store, tmp_path, fid="fixture-a", pg=None, **kw):
    args = dict(style=STYLE, rev=REV, out_dir=str(tmp_path / "out"), store=store, qc_wordings=QC,
                optional_questions=OPTIONAL_QS, decorations=_deco(), art_svgs=[STAR], denylist=DENY,
                current_rev=REV)
    args.update(kw)
    return QP.build_quote_pack(pg if pg is not None else pages(), fid, **args)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """one passing quote copy each for fixture-a and fixture-b (shared: rendering costs ~1 s)"""
    tp = tmp_path_factory.mktemp("qp")
    d = tp / "private"
    d.mkdir()
    (d / "suppliers.json").write_text(json.dumps(SUPPLIERS, ensure_ascii=False), encoding="utf-8")
    st = QP.PrivateStore(str(d))
    a = qbuild(st, tp)
    b = qbuild(st, tp, fid="fixture-b")
    return dict(store=st, a=a, b=b, tmp=tp)


def _unzip(res, tmp):
    d = tmp / ("x-" + res["copy_code"])
    if not d.exists():
        d.mkdir()
        zipfile.ZipFile(res["zip"]).extractall(d)
    return d


# ================================================================ green build + DoD
def test_quote_build_green_all_gates(built):
    for k in ("a", "b"):
        r = built[k]
        assert r["ok"], r["gates"]
        assert all(v == [] for v in r["gates"].values()), r["gates"]
        assert r["art_fingerprinted"] >= 1                     # G2 is not blind on this fixture
    assert built["a"]["copy_code"] != built["b"]["copy_code"]
    assert built["a"]["variation"] != built["b"]["variation"]


def test_dod_quote_pack_has_no_art_stitch_chart_or_pattern_file_and_trace_mark_names_factory(built):
    """DoD 1: a test quote pack has no art, stitch, chart or pattern file, and carries a mark naming its factory"""
    r = built["a"]
    z = zipfile.ZipFile(r["zip"])
    names = z.namelist()
    assert sorted(names) == sorted([f"{r['ref']}.pdf", "README.txt"])
    bad_ext = (".dst", ".pes", ".jef", ".exp", ".svg", ".dxf", ".ai", ".png", ".jpg", ".bmp", ".plt", ".hpgl", ".xlsx", ".csv")
    assert not [n for n in names if n.lower().endswith(bad_ext)]
    d = _unzip(r, built["tmp"])
    pdf = str(d / f"{r['ref']}.pdf")
    assert QP.g2_art(pdf, QP.art_signatures([STAR])[0]) == []          # no art path
    assert QP.g3_rasters(pdf, []) == []                                 # only the hatch raster
    txt = " ".join(FC.pdf_texts(pdf))
    assert "graded chart supplied at award" in txt and "Graded chart XS-3XL" not in txt   # no graded chart page
    assert "stitch file" not in txt
    # the mark names the factory: on every page, in metadata, and trace_mark finds it
    for t in FC.pdf_texts(pdf):
        assert "Alpha Garment Co Ltd" in t and r["copy_code"] in t
    tr = TM.trace(pdf, built["store"])
    assert tr["factory_id"] == "fixture-a" and tr["legal_name"] == "Alpha Garment Co Ltd" and tr["tier"] == QUOTE
    assert TM.trace(r["zip"], built["store"])["factory_id"] == "fixture-a"
    assert TM.trace(built["b"]["zip"], built["store"])["factory_id"] == "fixture-b"


def test_trace_mark_retyped_text_and_fingerprint_only(built):
    st = built["store"]
    r = built["a"]
    row = st.register(STYLE).find(r["copy_code"])
    # re-typed: case + whitespace changed
    t = f"QUOTE   ref hk-q-{r['copy_code'].lower()}  please price"
    assert TM.trace(t, st)["factory_id"] == "fixture-a"
    # no code at all: QC wording + question order + label style identify the copy
    fp = row["fingerprint"]
    lab = QP.LABEL_STYLES[fp["label_style"]].format(n=1)
    text = ("Copied listing. " + fp["qc_note"].upper().replace(" ", "  ") + " " + " ".join(fp["questions"])
            + f" {lab} · embroidery 120 x 80")
    tr = TM.trace(text, st)
    assert tr["how"] == "fingerprint" and tr["factory_id"] == "fixture-a", tr
    # red: unrelated text names nobody
    assert TM.trace("a hoodie with a star on it", st)["code"] is None


def test_trace_mark_cli(built, tmp_path):
    out = subprocess.run([sys.executable, os.path.join(ROOT, "engine", "trace_mark.py"), built["b"]["zip"],
                          "--private", built["store"].root], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout)["factory_id"] == "fixture-b"


def test_variation_space_and_unique_triples(store, tmp_path):
    assert QP.variation_space(5) == (4, 24, 3)                       # 288 combinations
    used = {(0, 0, 0)}
    for _ in range(50):
        v = QP.pick_variation(used, 5)
        t = (v["a"], v["b"], v["c"])
        assert t not in used
        used.add(t)
    with pytest.raises(QP.BuildRefused):
        QP.check_wordings(dict(QC, checked_equivalent_by=""))      # red: nobody checked the wordings equivalent
    with pytest.raises(QP.BuildRefused):
        QP.check_wordings(dict(QC, wordings=QC["wordings"][:3]))


# ================================================================ build condition 1: register reserve -> finalise
def test_register_reserved_before_render_and_finalised_after(store, tmp_path):
    seen = {}

    def tamper(stage, path):
        row = store.register(STYLE).rows()[-1]
        seen["status"] = row["status"]
        seen["has_sha"] = bool(row["files"])
        seen["gate"] = row["gate_sha256"]
    r = qbuild(store, tmp_path, tamper=tamper)
    assert seen == {"status": "built", "has_sha": True, "gate": None}
    row = store.register(STYLE).find(r["copy_code"])
    assert row["status"] == "passed" and row["gate_sha256"] == QP.sha256_file(r["gate_json"])
    assert row["factory_id"] == "fixture-a" and row["quote_ref"] == r["ref"]
    assert {f["name"] for f in row["files"]} == {f"{r['ref']}.pdf", "README.txt", f"{r['ref']}.zip"}
    assert row["sent_at"] is None


def test_register_refuses_duplicate_triple(store, tmp_path):
    qbuild(store, tmp_path, force_variation=(1, 2, 0))
    with pytest.raises(QP.BuildRefused, match="triple"):
        qbuild(store, tmp_path, fid="fixture-b", force_variation=(1, 2, 0))


def test_private_store_refuses_a_path_inside_git(tmp_path):
    with pytest.raises(QP.BuildRefused, match="inside the git work tree"):
        QP.PrivateStore(os.path.join(ROOT, "projects", "x", "inputs", "private"))
    g = tmp_path / "repo"
    (g / ".git").mkdir(parents=True)
    with pytest.raises(QP.BuildRefused):
        QP.PrivateStore(str(g / "deep" / "store"))
    assert QP.PrivateStore(str(tmp_path / "ok")).root                 # green outside git


def test_private_store_env_default(tmp_path, monkeypatch):
    monkeypatch.setenv("HAKI_PRIVATE_DIR", str(tmp_path / "envstore"))
    assert QP.PrivateStore().root == str(tmp_path / "envstore")


# ================================================================ G1 zip allowlist + content
def _zip(tmp, members):
    p = str(tmp / "t.zip")
    with zipfile.ZipFile(p, "w") as z:
        for n, b in members.items():
            z.writestr(n, b)
    return p


@pytest.fixture(scope="module")
def good_pdf(built):
    d = _unzip(built["a"], built["tmp"])
    return open(d / f"{built['a']['ref']}.pdf", "rb").read()


README_OK = "Haki Studios · request for quotation\nPlease price the PU leather patch and the rib.\nPU 2 colours.\n".encode()


@pytest.mark.parametrize("members,why", [
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": README_OK, "art.dst": b"LA:x"}, "extra member"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"PK\x03\x04hidden zip"}, "zip renamed"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"\x89PNG\r\n\x1a\nxx"}, "png renamed"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"0\nSECTION\n2\nENTITIES\n"}, "dxf renamed"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b" 0 \r\n SECTION\r\n"}, "dxf whitespace variant"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"LA:STAR      \nST:13780"}, "dst renamed"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"#PES0001xxxx"}, "pes renamed"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"notes\n<svg xmlns='x'><path d='M0 0'/></svg>"}, "svg inside"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"IN;SP1;PU0,0;PD100,0;"}, "hpgl IN;"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"plot\nPU100,200;PD300,200;\n"}, "hpgl PU coord"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"a\x00b"}, "binary NUL"),
    ({"HK-Q-AAAAAA.pdf": None, "README.txt": b"x" * 9000}, "oversized"),
    ({"HK-Q-AAAAAA.pdf": b"%PDF-1.4 not really a pdf", "README.txt": README_OK}, "pdf does not parse"),
    ({"HK-Q-AAAAAA.pdf": b"LA:STAR", "README.txt": README_OK}, "pdf name, dst bytes"),
])
def test_g1_red(tmp_path, good_pdf, members, why):
    members = {k: (good_pdf if v is None else v) for k, v in members.items()}
    assert QP.g1_zip(_zip(tmp_path, members), "HK-Q-AAAAAA"), why


def test_g1_green_and_hpgl_anchoring(tmp_path, good_pdf):
    """build condition 3: 'PU leather' / 'PU 2 colours' / 'PA6 nylon' in text are not HPGL"""
    readme = README_OK + b"Trims: PA6 nylon zip, PD pocket.\n"
    assert QP.g1_zip(_zip(tmp_path, {"HK-Q-AAAAAA.pdf": good_pdf, "README.txt": readme}), "HK-Q-AAAAAA") == []
    assert QP.readme_problems(b"see PU 100, 200 units") == []      # not at line start
    assert QP.readme_problems(b"x\n  PD 12.5,-3\n")                 # at line start (indent allowed) + coordinate


# ================================================================ G2 vector art
def _pdf_with(tmp, extra_svg, name="g2.pdf"):
    svg = QP.svg_page("Flats", ["Front"], extra=extra_svg)
    return QP.write_pdf([svg], str(tmp / name), "AAAAAA", "t")


STAR_PATH = STAR[STAR.index("<path"):-6]


@pytest.mark.parametrize("transform,why", [
    ("translate(60 40) scale(0.6)", "art as drawn, scaled"),
    ("translate(160 40) scale(-0.6 0.6)", "mirrored (build condition 2)"),
    ("translate(60 140) scale(0.6 -0.6)", "flipped vertically"),
    ("translate(120 90) rotate(37) scale(0.4)", "rotated + scaled"),
])
def test_g2_red_art_on_page(tmp_path, transform, why):
    sigs, _ = QP.art_signatures([STAR])
    pdf = _pdf_with(tmp_path, f'<g transform="{transform}">{STAR_PATH}</g>')
    assert QP.g2_art(pdf, sigs), why


def test_g2_green_placeholder_and_outline(built, tmp_path):
    sigs, _ = QP.art_signatures([STAR])
    d = _unzip(built["a"], built["tmp"])
    assert QP.g2_art(str(d / f"{built['a']['ref']}.pdf"), sigs) == []


def test_g2_complexity_floor_plain_shapes_never_fingerprinted(tmp_path):
    """build condition 2: plain rect / circle / ellipse / rounded-rect art is below the floor, so it cannot match a
    placeholder box; G2 refuses to build blind unless a person said so"""
    plain = ['<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="40" height="28"/></svg>',
             '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="5" cy="5" r="5"/></svg>',
             '<svg xmlns="http://www.w3.org/2000/svg"><ellipse cx="5" cy="5" rx="9" ry="4"/></svg>',
             '<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="40" height="28" rx="4"/></svg>',
             '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 H40 V28 H0 Z"/></svg>']
    for s in plain:
        sigs, n = QP.art_signatures([s])
        assert sigs == [] and n == 1, s
    sigs, n = QP.art_signatures([STAR])
    assert len(sigs) == 1 and n == 0


def test_g2_blind_build_refused_then_ack(store, tmp_path):
    plain = '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="5" cy="5" r="5"/></svg>'
    with pytest.raises(QP.BuildRefused, match="G2 is blind"):
        qbuild(store, tmp_path, art_svgs=[plain])
    assert qbuild(store, tmp_path, art_svgs=[plain], art_simple_ok=True)["ok"]


def test_g2_red_in_full_build(store, tmp_path):
    """the art pasted onto a quote-tier page fails the build, the zip is not written, the row is failed"""
    leak = Page("A9", "construction", "Construction 2", QUOTE,
                QP.svg_page("Construction detail", ["Seam at centre front"], extra=f'<g transform="translate(150 60) scale(-0.5 0.5)">{STAR_PATH}</g>'))
    with pytest.raises(QP.BuildRefused, match="G2") as e:
        qbuild(store, tmp_path, pg=pages([leak]))
    code = e.value.result["copy_code"]
    assert not os.path.exists(os.path.join(str(tmp_path / "out"), f"HK-Q-{code}.zip"))
    assert store.register(STYLE).find(code)["status"] == "failed"


def test_svg_path_parser_commands():
    d = "M10 10 h20 v20 H10 Z m40 0 c5 0 10 5 10 10 s-5 10 -10 10 q-5 0 -5 -5 t5 -5 a5 5 0 0 1 5 5 l-5 5 z"
    subs = QP.path_d_points(d)
    assert len(subs) == 2
    allp = np.vstack(subs)
    assert allp[:, 0].min() == pytest.approx(10) and allp[:, 0].max() <= 61


# ================================================================ G3 rasters
def _png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _hatch_with_art():
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(QP.hatch_png())).convert("L")
    d = ImageDraw.Draw(im)
    d.polygon([(48, 6), (58, 36), (90, 36), (64, 56), (74, 88), (48, 68), (22, 88), (32, 56), (6, 36), (38, 36)], fill=0)
    return im


def _art_png():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((10, 20, 110, 90), fill=(200, 30, 30, 255))
    ImageDraw.Draw(im).rectangle((40, 40, 80, 70), fill=(20, 20, 200, 255))
    return im


def _img_pdf(tmp, png, name):
    import base64
    svg = QP.svg_page("Flats", ["Front"], extra=f'<image x="100" y="60" width="40" height="40" href="data:image/png;base64,{base64.b64encode(png).decode()}"/>')
    return QP.write_pdf([svg], str(tmp / name), "AAAAAA", "t")


def test_g3_red_art_raster_and_hatch_with_art(tmp_path):
    assert QP.g3_rasters(_img_pdf(tmp_path, _png(_art_png()), "a.pdf"), [])                  # art raster (alpha)
    assert QP.g3_rasters(_img_pdf(tmp_path, _png(_hatch_with_art()), "b.pdf"), [])           # build condition 4
    from PIL import Image, ImageDraw
    dot = Image.open(io.BytesIO(QP.hatch_png())).convert("L")
    ImageDraw.Draw(dot).ellipse((40, 40, 56, 56), fill=0)                                     # even a small mark
    assert QP.g3_rasters(_img_pdf(tmp_path, _png(dot), "c.pdf"), [])


@pytest.mark.parametrize("q", [10, 25, 40, 75])
def test_g3_hatch_stable_under_jpeg(q):
    from PIL import Image
    h = Image.open(io.BytesIO(QP.hatch_png()))
    b = io.BytesIO()
    h.convert("RGB").save(b, "JPEG", quality=q)
    ok, dist, mad, blk = QP.raster_match(Image.open(b), h)
    assert ok and dist <= 1, (dist, mad, blk)


def test_g3_red_in_full_build(store, tmp_path):
    import base64
    art = base64.b64encode(_png(_art_png())).decode()
    bad = Page("A9", "construction", "Construction 2", QUOTE, QP.svg_page(
        "Construction 2", ["Seam detail"], extra=f'<image x="150" y="60" width="30" height="30" href="data:image/png;base64,{art}"/>'))
    with pytest.raises(QP.BuildRefused, match="G3"):
        qbuild(store, tmp_path, pg=pages([bad]))


def test_g3_green_hatch_and_allowlisted_after_shrink(tmp_path, built):
    """green for the hatch and an allowlisted image, also after a shrink-style JPEG recompression"""
    def shrink(path):
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=path)
        for pg in w.pages:
            for img in pg.images:
                img.replace(img.image.convert("RGB"), quality=40)
        w.write(path)
    from PIL import Image
    wm = Image.new("L", (200, 60), 255)
    from PIL import ImageDraw
    ImageDraw.Draw(wm).rectangle((10, 10, 190, 50), outline=0, width=6)
    ImageDraw.Draw(wm).line((10, 10, 190, 50), fill=0, width=6)
    pdf = _img_pdf(tmp_path, QP.hatch_png(), "h.pdf")
    assert QP.g3_rasters(pdf, []) == []
    pdf2 = _img_pdf(tmp_path, _png(wm), "w.pdf")
    assert QP.g3_rasters(pdf2, [])                                  # red: not allowlisted
    assert QP.g3_rasters(pdf2, [wm]) == []                          # green: allowlisted
    import base64
    svg = QP.svg_page("Flats", ["Front"], extra=f'<image x="100" y="60" width="40" height="40" href="data:image/png;base64,{base64.b64encode(QP.hatch_png()).decode()}"/>')
    pdf3 = QP.write_pdf([svg], str(tmp_path / "s.pdf"), "AAAAAA", "t", shrink=shrink)
    assert QP.g3_rasters(pdf3, []) == []
    d = _unzip(built["a"], built["tmp"])
    assert QP.g3_rasters(str(d / f"{built['a']['ref']}.pdf"), []) == []


# ================================================================ G4 prices
@pytest.mark.parametrize("t", ["Target price $4.20", "USD 5", "RMB 32", "¥30", "28元", "3.5/pcs", "FOB $6",
                               "our margin is thin", "retail price 89", "MSRP", "€12", "12 dollars"])
def test_g4_red(t):
    assert QP.g4_prices({"p": t})


def test_g4_green_quote_sheet_blanks(built):
    d = _unzip(built["a"], built["tmp"])
    assert QP.g4_prices(QP._texts_for(str(d / f"{built['a']['ref']}.pdf"))) == []
    assert QP.g4_prices({"p": "300 pcs · Unit price: ______ · Currency: ______ · FOB Ningbo"}) == []


def test_g4_red_in_full_build(store, tmp_path):
    bad = Page("A9", "construction", "Construction 2", QUOTE, QP.svg_page("Construction 2", ["Target price $4.20 FOB"]))
    with pytest.raises(QP.BuildRefused, match="G4"):
        qbuild(store, tmp_path, pg=pages([bad]))


# ================================================================ G5 other suppliers
@pytest.mark.parametrize("t", ["Bravo Knitting Factory", "bravo  knitting-factory", "布拉沃针织厂", "ask Bobo",
                               "Bo Fixture said", "fixture-b", "like mandy"])
def test_g5_red(t):
    assert QP.g5_others({"p": t}, SUPPLIERS, "fixture-a")


def test_g5_red_factory_json_answer_and_green_own_names():
    recs = QP.factory_records()
    ans = QP._answer_strings(recs["mandy"])
    assert ans, "factory.json carries factory_answers strings (the seed of this check)"
    clause = next(c.strip(" ;.") for a in ans for c in __import__("re").split(r"[;.]\s+", a) if len(c.strip(" ;.")) >= 20)
    assert QP.g5_others({"p": "note: " + clause.upper()}, SUPPLIERS, "fixture-a")
    assert QP.g5_others({"p": "Alpha Garment Co Ltd · 阿尔法服装有限公司 · Ada"}, SUPPLIERS, "fixture-a") == []
    assert QP.g5_others({"p": "Bobo"}, SUPPLIERS, "fixture-b") == []


def test_g5_red_in_full_build(store, tmp_path):
    bad = Page("A9", "construction", "Construction 2", QUOTE, QP.svg_page("Construction 2", ["Same as Bravo Knitting Factory"]))
    with pytest.raises(QP.BuildRefused, match="G5"):
        qbuild(store, tmp_path, pg=pages([bad]))


# ================================================================ G6 marks
def test_g6_green(built):
    r = built["a"]
    d = _unzip(r, built["tmp"])
    assert QP.g6_marks(str(d / f"{r['ref']}.pdf"), built["store"].register(STYLE), r["copy_code"], "fixture-a",
                       "Alpha Garment Co Ltd", STYLE, QUOTE) == []


def test_g6_red_cases(built, tmp_path):
    r = built["a"]
    reg = built["store"].register(STYLE)
    d = _unzip(r, built["tmp"])
    pdf = str(d / f"{r['ref']}.pdf")
    assert QP.g6_marks(pdf, reg, r["copy_code"], "fixture-b", "Alpha Garment Co Ltd", STYLE, QUOTE)   # wrong factory
    assert QP.g6_marks(pdf, reg, "ZZZZZZ", "fixture-a", "Alpha Garment Co Ltd", STYLE, QUOTE)          # code not there
    assert QP.g6_marks(pdf, reg, r["copy_code"], "fixture-a", "Bravo Knitting Factory", STYLE, QUOTE)  # name not on pages
    cp = str(tmp_path / f"{r['ref']}.pdf")
    shutil.copy(pdf, cp)
    open(cp, "ab").write(b"\n% changed\n")
    assert any("sha256" in p for p in QP.g6_marks(cp, reg, r["copy_code"], "fixture-a", "Alpha Garment Co Ltd", STYLE, QUOTE))
    nometa = str(tmp_path / "nm" / f"{r['ref']}.pdf")
    os.makedirs(os.path.dirname(nometa))
    from pypdf import PdfWriter
    w = PdfWriter(clone_from=pdf)
    w.metadata = None
    w.add_metadata({"/Title": "x"})
    w.write(nometa)
    assert any("metadata" in p for p in QP.g6_marks(nometa, reg, r["copy_code"], "fixture-a", "Alpha Garment Co Ltd", STYLE, QUOTE))


def test_g6_red_tampered_after_register(store, tmp_path):
    def tamper(stage, path):
        open(path, "ab").write(b"\n% late edit\n")
    with pytest.raises(QP.BuildRefused, match="G6"):
        qbuild(store, tmp_path, tamper=tamper)


def test_g6_red_page_without_footer(built, tmp_path):
    svg = QP.svg_page("x", ["no footer on this page at all, just text long enough"])
    pdf = QP.write_pdf([svg], str(tmp_path / f"{built['a']['ref']}.pdf"), built["a"]["copy_code"], "t")
    assert any("legal name missing" in p for p in QP.g6_marks(pdf, built["store"].register(STYLE), built["a"]["copy_code"],
                                                               "fixture-a", "Alpha Garment Co Ltd", STYLE, QUOTE))


# ================================================================ G7 agreement (award)
GOOD_AGR = dict(factory_id="fixture-a", legal_name="Alpha Garment Co Ltd", signed_on="2026-11-01", version="v1",
                doc_ref="agreements/fixture-a-v1.pdf", recorded_by="scribe-supplier-desk")


@pytest.mark.parametrize("agrs,why", [
    ([], "no record"),
    ([dict(GOOD_AGR, factory_id="fixture-b", legal_name="Bravo Knitting Factory")], "another factory's record"),
    ([dict(GOOD_AGR, signed_on="")], "empty signed_on"),
    ([dict(GOOD_AGR, signed_on="2099-01-01")], "future signed_on"),
    ([dict(GOOD_AGR, legal_name="Alpha Garments")], "legal name differs"),
    ([dict(GOOD_AGR, doc_ref=" ")], "empty doc_ref"),
    ([dict(GOOD_AGR, recorded_by="builder-fq-quote-pack")], "recorded by a builder"),
])
def test_g7_red(agrs, why):
    import datetime as dt
    assert QP.g7_agreement(agrs, "fixture-a", "Alpha Garment Co Ltd", dt.date(2026, 11, 28)), why


def test_g7_green():
    import datetime as dt
    assert QP.g7_agreement([GOOD_AGR], "fixture-a", "Alpha Garment Co Ltd", dt.date(2026, 11, 28)) == []
    assert QP.g7_agreement([dict(GOOD_AGR, recorded_by="lifetime-coo")], "fixture-a", "Alpha Garment Co Ltd",
                           dt.date(2026, 11, 28)) == []


def _refzip(tmp):
    import pyembroidery
    d = tmp / "ref"
    (d / "emb").mkdir(parents=True)
    p = pyembroidery.EmbPattern()
    for i in range(40):
        p.add_stitch_absolute(pyembroidery.STITCH, (i % 7) * 10, i * 5)
    p.end()
    pyembroidery.write_dst(p, str(d / "emb" / "E1.dst"))
    pyembroidery.write_pes(p, str(d / "emb" / "E1.pes"))
    pyembroidery.write_jef(p, str(d / "emb" / "E1.jef"))
    (d / "E1_art.svg").write_text(STAR, encoding="utf-8")
    (d / "pattern.dxf").write_text("0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n", encoding="ascii")
    from PIL import Image
    Image.new("RGB", (8, 8), "white").save(d / "preview.png")
    return str(d)


def test_award_red_without_agreement(store, tmp_path):
    with pytest.raises(QP.BuildRefused, match="G7"):
        QP.build_award_pack(pages(), "fixture-a", style=STYLE, rev=REV, out_dir=str(tmp_path / "out"), store=store,
                            refzip_tree=_refzip(tmp_path), current_rev=REV)
    assert not [r for r in store.register(STYLE).rows() if r["tier"] == AWARD]      # nothing reserved before G7


def test_award_green_marks_every_reference_file(store, tmp_path):
    import datetime as dt
    open(os.path.join(store.root, "agreements.json"), "w").write(json.dumps([GOOD_AGR]))
    r = QP.build_award_pack(pages(), "fixture-a", style=STYLE, rev=REV, out_dir=str(tmp_path / "out"), store=store,
                            refzip_tree=_refzip(tmp_path), current_rev=REV, today=dt.date(2026, 11, 28))
    assert r["ok"], r["gates"]
    assert r["ref"].startswith("HK-A-")
    assert sorted(os.path.basename(m) for m in r["marked"]) == ["E1.dst", "E1.pes", "E1_art.svg", "pattern.dxf", "preview.png"]
    assert [os.path.basename(m) for m in r["unmarked"]] == ["E1.jef"]
    x = tmp_path / "ax"
    zipfile.ZipFile(r["zip"]).extractall(x)
    for m in r["marked"]:
        assert QP.readback_mark(str(x / m)) == r["copy_code"], m
    readme = (x / "README.txt").read_text(encoding="utf-8")
    assert "E1.jef" in readme and "not marked" in readme
    assert store.register(STYLE).find(r["copy_code"])["agreement_ref"] == GOOD_AGR["doc_ref"]
    tr = TM.trace(str(x / "reference" / "emb" / "E1.dst"), store)
    assert tr["factory_id"] == "fixture-a" and tr["tier"] == AWARD
    pdf_text = " ".join(FC.pdf_texts(str(x / f"{r['ref']}.pdf")))
    assert "Graded chart XS-3XL" in pdf_text and "Unit price" not in pdf_text    # award = full pages, no quote sheet


# ================================================================ G8 tier / leak
def test_g8_red_award_page_in_quote_and_internal_leak(store, tmp_path):
    pg = pages()
    assert FC.tier_gate(pg, QUOTE) == []
    bad = pg + [Page("A10", "artwork_print", "Print", QUOTE, QP.svg_page("Print", ["print"]))]
    assert any("not allowed in a quote copy" in p for p in FC.tier_gate(bad, QUOTE))
    missing = [p for p in pg if p.kind != "quote_sheet"]
    assert any("quote_sheet" in p for p in FC.tier_gate(missing, QUOTE))
    leak = Page("A9", "construction", "Construction 2", QUOTE, QP.svg_page("Construction 2", ["founder 19 Oct said so"]))
    with pytest.raises(QP.BuildRefused, match="G8"):
        qbuild(store, tmp_path, pg=pages([leak]))


def test_g8_award_tier_rules():
    pg = pages()
    assert FC.tier_gate(pg, AWARD) == []
    assert any("quote_sheet" in p for p in FC.tier_gate(pg + [Page("Z", "quote_sheet", "q", FACTORY, "")], AWARD))


# ================================================================ G9 denylist
@pytest.mark.parametrize("t", ["STARFALL", "moon-bunny", "Moon_Bunny", "hk test 01", "HK-TEST-01"])
def test_g9_red(t):
    assert QP.g9_denylist({"p": t}, DENY)


def test_g9_green_and_blind(built, store, tmp_path):
    d = _unzip(built["a"], built["tmp"])
    assert QP.g9_denylist(QP._texts_for(str(d / f"{built['a']['ref']}.pdf")), DENY) == []
    with pytest.raises(QP.BuildRefused, match="denylist is empty"):
        qbuild(store, tmp_path, denylist=[])
    with pytest.raises(QP.BuildRefused, match="blind"):
        qbuild(store, tmp_path, denylist=["Nowhere Name"])            # finds nothing in the internal copy


def test_g9_red_in_metadata_and_filename(tmp_path):
    from pypdf import PdfWriter
    svg = QP.svg_page("x", ["plain text page with nothing to hide in the body"])
    p = QP.write_pdf([svg], str(tmp_path / "m.pdf"), "AAAAAA", "Starfall hoodie")
    assert QP.g9_denylist(QP._texts_for(p), DENY)                    # title metadata / XMP
    assert QP.g9_denylist({"member names": "HK-Q-AAAAAA.pdf moon_bunny.pdf"}, DENY)


# ================================================================ G10 PDF structure
def _canary(tmp, kind):
    from pypdf import PdfWriter
    base = QP.write_pdf([QP.svg_page("x", ["canary page text long enough to read"])], str(tmp / f"b-{kind}.pdf"), "AAAAAA", "t")
    out = str(tmp / f"c-{kind}.pdf")
    w = PdfWriter(clone_from=base)
    if kind == "js":
        from pypdf.generic import DictionaryObject, NameObject, ArrayObject, TextStringObject
        js = w._add_object(DictionaryObject({NameObject("/S"): NameObject("/JavaScript"),
                                             NameObject("/JS"): TextStringObject("app.alert(1);")}))
        w._root_object[NameObject("/Names")] = DictionaryObject({NameObject("/JavaScript"): DictionaryObject(
            {NameObject("/Names"): ArrayObject([TextStringObject("a"), js])})})
    elif kind == "attach":
        w.add_attachment("art.dst", b"LA:STAR")
    elif kind == "openaction":
        from pypdf.generic import DictionaryObject, NameObject, TextStringObject
        w._root_object[NameObject("/OpenAction")] = DictionaryObject(
            {NameObject("/S"): NameObject("/URI"), NameObject("/URI"): TextStringObject("https://example.invalid")})
    elif kind == "ocg":
        from pypdf.generic import DictionaryObject, NameObject, ArrayObject
        w._root_object[NameObject("/OCProperties")] = DictionaryObject({NameObject("/OCGs"): ArrayObject()})
    elif kind == "annot":
        from pypdf.generic import DictionaryObject, NameObject, ArrayObject, FloatObject
        a = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/FileAttachment"),
                              NameObject("/Rect"): ArrayObject([FloatObject(0)] * 4)})
        w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(a)])
    if kind == "incremental":
        w = PdfWriter(base, incremental=True)
        w.add_metadata({"/Keywords": "changed"})
        with open(out, "wb") as f:
            w.write(f)
        return out
    w.write(out)
    return out


@pytest.mark.parametrize("kind", ["js", "attach", "openaction", "ocg", "annot", "incremental"])
def test_g10_red(tmp_path, kind):
    assert QP.g10_structure(_canary(tmp_path, kind)), kind


def test_g10_green(built):
    d = _unzip(built["a"], built["tmp"])
    assert QP.g10_structure(str(d / f"{built['a']['ref']}.pdf")) == []


def test_g10_raw_delimiter_does_not_hit_lookalikes():
    assert not __import__("re").search(QP._BAD_RAW[3], b"/JSON")
    assert __import__("re").search(QP._BAD_RAW[3], b"/JS (x)")


# ================================================================ misc
def test_round_stitches():
    assert QP.round_stitches(13780) == 14000 and QP.round_stitches(13740) == 13500 and QP.round_stitches(0) == 0


def test_readme_has_no_internal_words(built):
    d = _unzip(built["a"], built["tmp"])
    txt = (d / "README.txt").read_text(encoding="utf-8")
    assert not FC.scan(txt, FC.BASE_PATTERNS)
    assert "Alpha Garment Co Ltd" in txt and built["a"]["copy_code"] in txt


def test_seed_supplier_names_merges_export(tmp_path):
    exp = tmp_path / "export.json"
    exp.write_text(json.dumps({"manufacturers": [{"id": "m1", "name": "Charlie Mills Ltd", "name_zh": "查理纺织",
                                                  "slug": "charlie", "contacts": [{"name": "Cee", "nicknames": ["C"]}]}]}))
    priv = tmp_path / "priv"
    out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "seed_supplier_names.py"), str(exp),
                          "--private", str(priv)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    s = json.loads((priv / "suppliers.json").read_text())
    assert s["charlie"]["legal_name"] == "Charlie Mills Ltd" and s["charlie"]["legal_name_zh"] == "查理纺织"
    bad = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "seed_supplier_names.py"), str(exp),
                          "--private", os.path.join(ROOT, "projects", "x")], capture_output=True, text=True)
    assert bad.returncode != 0                                      # refuses a path inside the repo
