"""Research mode (engine/research.py + intake.py research / mode=research): a pack for a product we already sell, from
the storefront + PLM + notes, no founder input. Offline: the storefront, its photos and PLM are faked here; the
flat-lays are drawn in the test so every expected number is known."""
import io, json, os, subprocess, sys
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

import research as R
from family.spec import Spec, TAG, is_prop, val
from family import tee_pages as TP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAM = os.path.join(ROOT, "families", "tee")

TEE_JSON = {"id": 111, "handle": "test-sea-tee", "title": "Test Sea Tee", "product_type": "T-Shirt",
            "body_html": "<ul><li>Boxy, slightly cropped fit</li><li>Detailed DTG print</li><li>250 GSM, 100% cotton fabric</li></ul>",
            "tags": "bestseller, mandy, onepiece",
            "options": [{"name": "Size", "values": ["S", "M", "L", "XL"]}],
            "images": [{"src": "https://cdn.example/tee0.jpg?v=1", "width": 1200, "height": 1200},
                       {"src": "https://cdn.example/tee1.jpg", "width": 1200, "height": 1200}]}
HOOD_JSON = {"id": 222, "handle": "test-king-hoodie", "title": "Test King Hoodie", "product_type": "Hoodie",
             "body_html": "<p>Powder Blue w/ White Stitching<br>True to size<br>Boxy, slightly cropped fit<br>"
                          "305 GSM, 100% Cotton French Terry<br>82,000 stitch embroidery</p>",
             "tags": ["onepiece"], "options": [{"name": "Size", "values": ["S", "M", "L"]}],
             "images": [{"src": "https://cdn.example/hood0.jpg", "width": 1200, "height": 1200}]}


def tee_flatlay():
    """white background, light-grey tee with sleeves out, a blue/grey chest print, a black neck label"""
    im = Image.new("RGB", (1200, 1200), (255, 255, 255)); d = ImageDraw.Draw(im)
    d.polygon([(300, 200), (520, 200), (600, 240), (680, 200), (900, 200), (1150, 420), (1060, 560), (920, 480),
               (920, 1050), (280, 1050), (280, 480), (140, 560), (50, 420)], fill=(228, 228, 228))
    d.ellipse([520, 200, 680, 280], fill=(216, 216, 216))              # neck opening: the inside back neck shows
    d.rectangle([575, 245, 625, 268], fill=(15, 15, 15))              # neck label
    d.rectangle([460, 420, 740, 620], fill=(110, 150, 190))           # print: 280 x 200 px
    d.rectangle([500, 470, 700, 560], fill=(70, 70, 80))
    return im


def hoodie_flatlay():
    """powder-blue body with a soft fold shadow (must NOT read as a decoration) and small white chest text"""
    im = Image.new("RGB", (1200, 1200), (253, 253, 253)); d = ImageDraw.Draw(im)
    d.rectangle([200, 150, 1000, 1100], fill=(173, 191, 221))
    sh = Image.new("L", (1200, 1200), 0); ImageDraw.Draw(sh).rectangle([300, 700, 420, 1000], fill=255)
    sh = sh.filter(ImageFilter.GaussianBlur(25))
    dark = Image.new("RGB", (1200, 1200), (140, 155, 180)); im = Image.composite(dark, im, sh)
    d = ImageDraw.Draw(im)
    for k in range(6):                                                 # thin white "letters" (2 px strokes)
        x = 690 + k * 11; d.rectangle([x, 560, x + 2, 590], fill=(250, 254, 255)); d.rectangle([x, 560, x + 8, 562], fill=(250, 254, 255))
    return im


def jpg(im):
    b = io.BytesIO(); im.save(b, "JPEG", quality=95); return b.getvalue()


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def opener_for(product, photo):
    seen = []
    def op(req, timeout=None):
        url = req.full_url; seen.append(url)
        if url.endswith(".json"): return Resp(json.dumps({"product": product}).encode())
        return Resp(jpg(photo))
    op.seen = seen
    return op


# ---------------------------------------------------------------------------------------------- sources + facts
def test_handle_of_accepts_handles_and_product_links_and_refuses_junk():
    assert R.handle_of("first-son-of-the-sea-tee") == "first-son-of-the-sea-tee"
    assert R.handle_of("https://haki-studios.com/products/soul-king-hoodie?variant=1") == "soul-king-hoodie"
    assert R.handle_of("https://haki-studios.com/collections/x/products/a-b") == "a-b"
    for bad in ("../etc/passwd", "Bad Handle", "https://haki-studios.com/pages/about", ""):
        with pytest.raises(R.ResearchError): R.handle_of(bad)


def test_download_refuses_a_non_https_link(tmp_path):
    with pytest.raises(R.ResearchError): R.download("http://cdn.example/x.jpg", str(tmp_path / "x.jpg"), opener=lambda *a, **k: None)


def test_facts_from_the_storefront_carry_their_source():
    F = {f["key"]: f for f in R.parse_facts(HOOD_JSON)}
    assert F["garment"]["value"] == "hoodie" and F["colour"]["value"] == "Powder Blue"
    assert F["gsm"]["value"] == "305 gsm" and F["knit"]["value"] == "French terry"
    assert F["composition"]["value"].startswith("100% cotton")
    assert F["method"]["value"] == "embroidery" and F["stitches"]["value"] == 82000 and F["thread"]["value"] == "white"
    assert F["sizes"]["value"] == ["S", "M", "L"]
    assert all(f["source"] for f in F.values())
    T = {f["key"]: f for f in R.parse_facts(TEE_JSON)}
    assert T["garment"]["value"] == "tee" and T["method"]["value"] == "dtg"
    assert T["factory"]["value"].startswith("Mandy Luo")                    # supplier tag, comma-string form
    assert "colour" not in T                                                # never invented


def test_plm_sources_list_files_and_turn_sample_comments_into_questions(tmp_path):
    exp = {"product": {"name": "X", "maker": "Mandy Luo", "notes": "Sample 1: 9/5-9/10\n[2026-08-10] An over-broad UPDATE cleared ..."},
           "files": [{"file_type": "png", "display_name": "image.png",
                      "description": 'Rescued from monday.com (board "Subitems of Product Pipeline", a comment on "Use darker embroidery color") ...'}],
           "samples": [], "sample_notes": [{"category": "fit", "note": "body 1 cm too short"}]}
    p = tmp_path / "plm.json"; p.write_text(json.dumps(exp)); n = tmp_path / "notes.md"; n.write_text("staff: hem tag is woven")
    facts, listing = R.load_sources([str(p), str(n)])
    assert [f["value"] for f in facts if f["key"] == "factory"] == ["Mandy Luo"]
    kinds = [x["kind"] for x in listing]
    assert "PLM file" in kinds and "PLM sample note" in kinds and "staff notes" in kinds and "PLM product note" in kinds
    assert not any("over-broad UPDATE" in x["what"] for x in listing)       # PLM housekeeping is not product knowledge
    assert any(x.get("feedback") == "Use darker embroidery color" for x in listing)


def test_plm_export_is_read_only_select_and_keyed_by_the_product_gid(tmp_path):
    sent = []
    def runner(sql):
        sent.append(sql); return json.dumps({"x": {"product": {"name": "X", "maker": "M"}, "files": [], "samples": [], "sample_notes": []}})
    out = R.plm_export("gid://shopify/Product/123", str(tmp_path / "e.json"), runner=runner)
    assert out and json.load(open(out))["product"]["maker"] == "M"
    sql = sent[0].lower()
    assert sql.startswith("select") and not any(w in sql for w in (" insert ", " update ", " delete ", ";"))
    assert "gid://shopify/product/123" in sql
    with pytest.raises(R.ResearchError): R.plm_export("123'; drop table x;--", str(tmp_path / "f.json"), runner=runner)
    assert R.plm_export("gid://shopify/Product/9", str(tmp_path / "g.json"),
                        runner=lambda s: json.dumps({"x": {"product": None}})) is None     # not in PLM -> no source


# ---------------------------------------------------------------------------------------------- photo measurement
def test_tee_flatlay_finds_the_print_and_sets_the_neck_label_aside(tmp_path):
    p = tmp_path / "f.jpg"; tee_flatlay().save(p, quality=95)
    m = R.measure_flatlay(str(p))
    assert m["torso"] == "separate" and abs(m["body_width_px"] - 640) < 15
    assert len(m["decorations"]) == 1
    b = m["decorations"][0]; x0, y0, x1, y1 = b["px"]
    assert abs(x0 - 460) <= 6 and abs(x1 - 740) <= 6 and abs(y0 - 420) <= 6 and abs(y1 - 620) <= 6
    assert [l["kind"] for l in m["neck_labels"]] == ["neck label"]
    cm = R.placement_cm(m, b, 64.0)                                         # 640 px body = 64 cm -> 10 px per cm
    assert cm == {"width_cm": 28.0, "height_cm": 20.0, "centre_from_cf_cm": 0.0, "top_below_hps_cm": 22.0}


def test_a_soft_fold_shadow_is_not_a_decoration_but_thin_white_embroidery_is(tmp_path):
    p = tmp_path / "h.jpg"; hoodie_flatlay().save(p, quality=95)
    m = R.measure_flatlay(str(p))
    assert len(m["decorations"]) == 1, [d["px"] for d in m["decorations"]]
    x0, y0, x1, y1 = m["decorations"][0]["px"]
    assert 680 <= x0 <= 700 and 740 <= x1 <= 760 and 550 <= y0 <= 565


def test_a_lifestyle_photo_is_refused_not_measured(tmp_path):
    im = Image.new("RGB", (800, 800), (120, 120, 120)); p = tmp_path / "x.jpg"; im.save(p)
    with pytest.raises(R.ResearchError, match="not a flat-lay"): R.measure_flatlay(str(p))


# ---------------------------------------------------------------------------------------------- research pass
def test_research_tee_end_to_end_gives_a_valid_family_variant_with_every_photo_number_proposed(tmp_path):
    op = opener_for(TEE_JSON, tee_flatlay())
    rec = R.research("test-sea-tee", str(tmp_path), opener=op)
    assert rec["mode"] == "research" and rec["family"] == "tee" and rec["api_cost_usd"] == 0.0
    assert all(u.startswith("https://") for u in op.seen) and "https://haki-studios.com/products/test-sea-tee.json" in op.seen
    assert os.path.exists(tmp_path / "inbox" / "test-sea-tee" / "research.json")
    qs = (tmp_path / "inbox" / "test-sea-tee" / "open_questions.md").read_text()
    assert "measured from a product photo" in qs and "production art file" in qs
    # the variant validates through the real tee family and every photo number is amber
    vdir = tmp_path / "variants"
    var = R.write_variant(rec, str(tmp_path), out_dir=str(vdir))
    sp = Spec(FAM, var)
    d = sp.var["decorations"][0]
    for k in ("width_cm", "height_cm", "centre_from_cf_cm", "top_below_hps_cm"): assert is_prop(d[k]), k
    assert not is_prop(d["method"]) and val(d["method"]) == "dtg"                         # stated by the storefront
    assert os.path.exists(vdir / val(d["artwork"]["file"]))
    pages = {code: "".join(pg) for code, _, pg in TP.pages(sp)}
    assert "D1" in pages and TAG in pages["D1"] and "PHOTO CROP" in pages["D1"]
    pdf, pngs = R.render_sheet(rec, str(tmp_path))
    assert os.path.exists(pdf) and len(pngs) == 3


def test_research_no_family_garment_gives_a_sheet_and_no_variant(tmp_path):
    rec = R.research("test-king-hoodie", str(tmp_path), opener=opener_for(HOOD_JSON, hoodie_flatlay()))
    assert rec["family"] is None and R.write_variant(rec, str(tmp_path)) is None
    q = " ".join(rec["open_questions"])
    assert "82,000 stitches" in q and "hood peak" in q
    assert "no family chart" in rec["scale_note"]
    pdf, pngs = R.render_sheet(rec, str(tmp_path))
    assert len(pngs) == 3 and Image.open(pngs[1]).size == (R.PW, R.PH)


def test_sources_that_disagree_become_a_question_not_a_silent_pick(tmp_path):
    exp = tmp_path / "plm.json"; exp.write_text(json.dumps({"product": {"maker": "Lin Sunny"}}))
    rec = R.research("test-sea-tee", str(tmp_path), sources=[str(exp)], opener=opener_for(TEE_JSON, tee_flatlay()))
    assert any(q.startswith("Sources disagree on factory") for q in rec["open_questions"])


# ---------------------------------------------------------------------------------------------- intake plan gate
def _intake(tmp_path, *args):
    env = dict(os.environ, TECHPACK_ROOT=str(tmp_path))
    return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "intake.py"), *args], capture_output=True, text=True, env=env)


@pytest.mark.parametrize("pr, why", [
    ({"slug": "a", "garment": "tee", "mode": "research"}, "needs a sources list"),
    ({"slug": "a", "garment": "tee", "mode": "research", "sources": []}, "needs a sources list"),
    ({"slug": "a", "garment": "tee", "mode": "research", "sources": ["Not A Handle!"]}, "bad product handle"),
    ({"slug": "a", "garment": "tee", "mode": "research", "sources": ["test-sea-tee", "missing.json"]}, "not found"),
    ({"slug": "a", "garment": "tee", "mode": "remix"}, "unknown mode"),
])
def test_intake_refuses_a_bad_research_plan_and_writes_nothing(tmp_path, pr, why):
    p = tmp_path / "plan.json"; p.write_text(json.dumps({"products": [pr]}))
    r = _intake(tmp_path, "apply", str(p))
    assert r.returncode == 1 and why in r.stdout, r.stdout + r.stderr
    assert not (tmp_path / "projects").exists()


def test_intake_apply_research_mode_builds_the_project_from_the_research_record(tmp_path):
    rec = R.research("test-king-hoodie", str(tmp_path), opener=opener_for(HOOD_JSON, hoodie_flatlay()))
    R.render_sheet(rec, str(tmp_path))
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"products": [{"slug": "test-king-hoodie", "mode": "research", "sources": ["test-king-hoodie"]}]}))
    r = _intake(tmp_path, "apply", str(p))
    assert r.returncode == 0, r.stdout + r.stderr
    I = tmp_path / "projects" / "test-king-hoodie" / "inputs"
    brief = (I / "brief.md").read_text()
    assert "RESEARCH MODE" in brief and "Garment: hoodie" in brief and "OPEN:" in brief and "305 gsm" in brief
    assert (I / "front_flatlay.jpg").exists() and (I / "research.json").exists() and (I / "research_pages" / "RS1.png").exists()
