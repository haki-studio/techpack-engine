"""engine/factory_brief.py — the one-page factory brief (LESSONS E17): fits one page, leak gate red-then-green,
measurement pick rule, factory_spec.json, the `brief` kind in factory_copy.KINDS."""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "engine"))
import factory_brief as FB
import factory_copy as FC
from factory_copy import Page, FACTORY, INTERNAL

INTERNAL_TEXT = ["Q1 decisions: founder 19 Oct kept the soot sprites; LESSONS A14 motif_match IoU 0.74 PASS; Rev B7 -> B8"]


def box(label):
    def draw(x, y, w, h):
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#DDD"/>'
    return (label, draw)


POMS = [dict(code=c, name=n, value=v, tol=tl) for c, n, v, tl in [
    ("A", "Relaxed waist", '33.1"', "±0.5"), ("B", "Hip", '43"', "±0.5"), ("C", "Front rise", '11.8"', "±0.25"),
    ("D", "Inseam", '30"', "±0.5"), ("E", "Leg opening", '20.9"', "±0.25"), ("F", "Back rise", '15.5"', "±0.25"),
    ("G", "Thigh", '25"', "±0.5"), ("H", "Knee", '18"', "±0.25"), ("I", "Outseam", '41.5"', "±0.5")]]

SPEC = dict(
    name="Test jeans", style="HK-TEST-01", rev="Rev B8", date="22 Oct 2026", garment="bottoms",
    colourways=[dict(name="washed black", tcx="19-0303 TCX")],
    sizes=["28", "30", "32", "34"], base_size="32", qty="300 pcs on the purchase order", sample_due="15 Dec 2026",
    flats=[box("FRONT"), box("BACK")],
    measurements=FB.pick_measurements("bottoms", POMS),
    materials=[("Shell", "RHT 3x1 denim, 12 oz, washed black"), ("Thread", "DTM black topstitch, Tex 70"),
               ("Hardware", "matte black shank button 28 L, 15 rivets, YKK #4.5 zip")],
    must_dos=["Embroider the cut coin pocket before attaching it.", "Wash before the embroidery on the back pockets.",
              "No back yoke: the back panel runs up to the waistband.", "Bartack both back-pocket top corners.",
              "Topstitch in DTM black only."],
    decoration=[dict(element="01 Coin-pocket patch", method="embroidery, satin edge", size="38 x 30 mm",
                     placement="centred on the coin pocket")],
    changed=["Back-pocket stars moved 3 mm in from the outer edge."],
    questions=["Confirm the TCX colour you will dye to.", "Confirm the sample date."],
    full_pack=dict(file="Test jeans - Rev B8 - FACTORY SUMMARY.pdf", rev="Rev B8", pages=17),
)


def test_brief_is_the_first_factory_kind_and_optional():
    assert FC.KINDS[0].key == "brief" and FC.KINDS[0].required == "optional"
    pages = [Page("T1", "cover", "c", FACTORY), Page("B1", "brief", "b", FACTORY)]
    assert [p.kind for p in FC.factory_pages(pages)] == ["brief", "cover"]
    assert any("out of order" in s for s in FC.summary_gate(pages))      # brief must come first
    # a project without a brief is unchanged (no new "missing" problem)
    assert not any("brief" in s for s in FC.summary_gate([Page("T1", "cover", "c", FACTORY)]))


def test_pick_measurements_rule():
    got = FB.pick_measurements("bottoms", POMS)
    assert [p["code"] for p in got] == ["A", "B", "C", "D", "E", "G", "F", "H"]     # KEY_POMS order, capped at 8
    with pytest.raises(ValueError):
        FB.pick_measurements("bottoms", POMS[:4])                                    # fewer than 6: never invent one
    # rows the factory supplies only fill up to 6: 5 numbered rows + 1 factory row, not 5 + 4 blanks
    part = [dict(p, supplied_by_factory=p["code"] in "FGHI") for p in POMS]
    assert [p["code"] for p in FB.pick_measurements("bottoms", part)] == ["A", "B", "C", "D", "E", "G"]
    tops = [dict(name=n) for n in ("Chest 1in below armhole", "Body length from HPS", "Shoulder width", "Sleeve length",
                                   "Sweep", "Bicep", "Cuff opening", "Hood height", "Pocket")]
    assert len(FB.pick_measurements("tops", tops)) == 8


def test_one_page_and_overflow(tmp_path):
    r = FB.build_brief(SPEC, str(tmp_path), INTERNAL_TEXT)
    assert FB.one_page_gate(r["pdf"]) == []
    assert os.path.exists(r["png"]) and r["page"].kind == "brief"
    # red: content that cannot fit one page is refused, never shrunk onto a second page
    big = copy.deepcopy(SPEC)
    big["questions"] = [f"Question {i}: please confirm the full set of measurements for every size in writing." for i in range(30)]
    with pytest.raises(FB.BriefOverflow):
        FB.render_svg(big)
    big = copy.deepcopy(SPEC); big["must_dos"] = SPEC["must_dos"] + ["sixth"]
    with pytest.raises(FB.BriefOverflow):
        FB.render_svg(big)


def test_one_page_gate_red_on_two_pages(tmp_path):
    import cairosvg
    from pypdf import PdfWriter, PdfReader
    r = FB.build_brief(SPEC, str(tmp_path), INTERNAL_TEXT)
    w = PdfWriter(); w.append(PdfReader(r["pdf"])); w.append(PdfReader(r["pdf"]))
    two = str(tmp_path / "two.pdf"); w.write(two)
    assert FB.one_page_gate(two)


def test_leak_gate_red_then_green_on_the_rendered_brief(tmp_path):
    planted = copy.deepcopy(SPEC)
    planted["must_dos"][0] = "Embroider the cut coin pocket first (founder note 19 Oct, see LESSONS A14)."
    with pytest.raises(AssertionError, match="brief leak gate"):
        FB.build_brief(planted, str(tmp_path / "red"), INTERNAL_TEXT)
    assert not os.path.exists(tmp_path / "red" / "factory_spec.json")          # nothing shipped from a red build
    r = FB.build_brief(SPEC, str(tmp_path / "green"), INTERNAL_TEXT)
    assert r["leak_gate"]["ok"] and r["leak_gate"]["factory_hits"] == 0 and r["leak_gate"]["internal_hits"] > 0


def test_send_lint_wording_is_red(tmp_path):
    bad = copy.deepcopy(SPEC); bad["changed"] = ["See the reference layer for the stitch files."]
    with pytest.raises(AssertionError):
        FB.build_brief(bad, str(tmp_path), INTERNAL_TEXT)
    bad["changed"] = ["Full reference attached."]
    with pytest.raises(AssertionError):
        FB.build_brief(bad, str(tmp_path), INTERNAL_TEXT)


def test_blind_gate_is_red(tmp_path):
    with pytest.raises(AssertionError, match="blind"):
        FB.build_brief(SPEC, str(tmp_path), ["nothing internal here at all, just plain text"])


def test_footer_line_and_spec_json(tmp_path):
    r = FB.build_brief(SPEC, str(tmp_path), INTERNAL_TEXT)
    text = FC.pdf_texts(r["pdf"])[0]
    assert "Full tech pack attached: Test jeans - Rev B8 - FACTORY SUMMARY.pdf, Rev B8, 17 pages." in text
    for s in ("33.1", "19-0303 TCX", "15 Dec 2026", "300 pcs"):
        assert s in text
    j = json.load(open(r["json"]))
    assert j["schema"] == FB.SCHEMA and len(j["measurements"]) == 8 and j["base_size"] == "32"
    assert "measurements.A" in j["readback_keys"] and "questions.1" in j["readback_keys"]


def test_short_date_refused():
    bad = copy.deepcopy(SPEC); bad["sample_due"] = "15 Dec"
    with pytest.raises(ValueError, match="year"):
        FB.render_svg(bad)


def test_missing_values_print_missing(tmp_path):
    m = copy.deepcopy(SPEC); m["sample_due"] = None; m["colourways"] = [dict(name="washed black", tcx=None)]
    r = FB.build_brief(m, str(tmp_path), INTERNAL_TEXT)
    assert FC.pdf_texts(r["pdf"])[0].count("[MISSING]") >= 2


def test_question_labels_never_look_like_page_ids(tmp_path):
    # Q1 / R1 are page ids in real projects (Konpeito's Q1 decisions page tripped its own leak gate): number plainly
    text = FC.pdf_texts(FB.build_brief(SPEC, str(tmp_path), INTERNAL_TEXT)["pdf"])[0]
    assert "1. Confirm the TCX colour" in text.replace("\n", " ")
    import re
    assert not re.search(r"\b[QR]\d\b", text)


def test_cjk_text_is_set_in_an_installed_cjk_font(tmp_path):
    # cairo has no per-glyph fallback: Japanese patch names printed as empty boxes when the named font was missing
    m = copy.deepcopy(SPEC); m["decoration"][0]["element"] = "01 Coin-pocket patch — こんぺいとう"
    assert f'<tspan font-family="{FB.CJK_FONT}">こんぺいとう</tspan>' in FB.render_svg(m)
    from pypdf import PdfReader
    pdf = FB.build_brief(m, str(tmp_path), INTERNAL_TEXT)["pdf"]
    fonts = {str(f.get_object()["/BaseFont"]) for f in PdfReader(pdf).pages[0]["/Resources"]["/Font"].values()}
    # cairo embeds the CJK subset under its own name (CairoFont-n-n); before the fix only the DejaVu pair was there
    assert any("DejaVu" not in f for f in fonts), fonts


@pytest.mark.parametrize("field", ["garment", "full_pack"])
def test_spec_json_leak_gate_red_then_green(tmp_path, field):
    # review #69: the json carries fields the page never prints; a note planted there must turn the build red
    planted = copy.deepcopy(SPEC)
    if field == "garment":
        planted["garment"] = "bottoms founder note 19 Oct LESSONS A14"
    else:
        planted["full_pack"] = dict(SPEC["full_pack"], note="founder note 19 Oct, see LESSONS A14")
    assert "founder" not in FB.render_svg(planted)                        # the PDF gate alone cannot see it
    with pytest.raises(AssertionError, match="factory_spec.json leak gate"):
        FB.build_brief(planted, str(tmp_path / "red"), INTERNAL_TEXT)
    assert not os.path.exists(tmp_path / "red" / "factory_spec.json")
    r = FB.build_brief(SPEC, str(tmp_path / "green"), INTERNAL_TEXT)
    assert os.path.exists(r["json"]) and "founder" not in open(r["json"]).read()


def test_pick_is_independent_of_list_order_and_specific():
    import random
    base = [p["code"] for p in FB.pick_measurements("bottoms", POMS)]
    for seed in range(5):
        sh = POMS[:]; random.Random(seed).shuffle(sh)
        assert [p["code"] for p in FB.pick_measurements("bottoms", sh)] == base
    # a generic word must not steal a row from its own key
    b = [dict(name=n) for n in ("Fly opening", "Waist", "Hip", "Front rise", "Inseam", "Leg opening", "Thigh")]
    assert "Leg opening" in [p["name"] for p in FB.pick_measurements("bottoms", b)]
    assert "Fly opening" not in [p["name"] for p in FB.pick_measurements("bottoms", b)]
    tops = [dict(name=n) for n in ("Sleeve opening", "Chest", "Body length", "Shoulder", "Sleeve length", "Sweep", "Bicep")]
    for order in (tops, tops[::-1]):
        got = {p["name"] for p in FB.pick_measurements("tops", order)}
        assert {"Sleeve length", "Sleeve opening"} <= got
    # with only "Sleeve opening", it is the cuff, never the sleeve length
    t2 = [dict(name=n) for n in ("Sleeve opening", "Chest", "Body length", "Shoulder", "Sweep", "Bicep")]
    names = [p["name"] for p in FB.pick_measurements("tops", t2)]
    assert names.index("Sleeve opening") == len(names) - 1                  # sits in the cuff slot, after bicep
    # the neck slot takes the neck WIDTH (a control measurement), not a drop that sorts first by name (Pixel Sky)
    t3 = t2 + [dict(name="Back neck drop"), dict(name="Neck opening")]
    assert FB.pick_measurements("tops", t3)[-1]["name"] == "Neck opening"


def test_first_pack_has_no_changed_since_heading(tmp_path):
    first = copy.deepcopy(SPEC); first["changed"] = []
    text = FC.pdf_texts(FB.build_brief(first, str(tmp_path), INTERNAL_TEXT)["pdf"])[0]
    assert "CHANGED SINCE" not in text and "FIRST PACK FOR THIS STYLE" in text
