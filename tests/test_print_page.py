"""Screen-print page P<n> (docs/print-page-input.md, techpack-knit-print M2). It appears ONLY when a screen decoration
names a print_page json; every other pack stays byte-identical; every value Haki did not give is amber + on F1."""
import copy, json, os, re, shutil, tempfile
import pytest
import yaml
from PIL import Image
from family.spec import Spec, SpecError
from family import tee_pages as TP
from family import print_page as PP
from family.build import build
from family.draw import PROP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAM = os.path.join(ROOT, "families", "tee")
ALA = os.path.join(FAM, "variants", "alabasta.yaml")
SHD = os.path.join(FAM, "variants", "from-the-shadows.yaml")
EXA = os.path.join(ROOT, "tests", "fixtures", "tee_example_back_dtf_embroidery.yaml")
FIX = os.path.join(ROOT, "tests", "fixtures", "print_page")
SAMPLE = os.path.join(FIX, "sample-tee-print.yaml")
WAFFLE = os.path.join(FIX, "sample-tee-print-waffle.yaml")
TEXT = re.compile(r'<text[^>]*fill="([^"]+)"[^>]*>([^<]*)</text>')
WAFFLE_LINE = "Placement test print, then screen strike-off on real waffle before full sample"


def svgs(sp): return {code: "".join(pages) for code, _, pages in TP.pages(sp)}
def words(sv): return re.sub(r"\s+", " ", " ".join(s for _, s in TEXT.findall(sv)))


def _copy_fixture(mut_json=None, mut_var=None, var=SAMPLE):
    """the sample fixture copied to a temp folder (art included) so a test can break one thing"""
    d = tempfile.mkdtemp(); shutil.copytree(FIX, d, dirs_exist_ok=True)
    jp = os.path.join(d, "sample-print.json")
    if mut_json:
        js = json.load(open(jp)); mut_json(js); json.dump(js, open(jp, "w"))
    vp = os.path.join(d, os.path.basename(var))
    if mut_var:
        v = yaml.safe_load(open(vp)); mut_var(v); yaml.safe_dump(v, open(vp, "w"), allow_unicode=True)
    return vp


# ----------------------------------------------------------------------------- existing packs unchanged
@pytest.mark.parametrize("var", [ALA, SHD, EXA])
def test_packs_without_a_print_page_have_no_p_page_and_no_print_fields(var):
    sp = Spec(FAM, var); allsvg = svgs(sp)
    assert not any(c.startswith("P") for c in allsvg)
    text = " ".join(words(s) for s in allsvg.values())
    assert "print page" not in text and "strike-off on real" not in text
    for d in sp.decorations:
        assert d.print_input is None
        assert all(not k.startswith("print_") for k, _ in d.fields())
        assert d.fields("print") == []


def test_print_page_changes_only_d_page_and_adds_p_page():
    """alabasta with print_page: every page but T1 (page index) / D1 / F1 is byte-identical; P1 is new"""
    def add(v): v["decorations"][0]["print_page"] = os.path.join(FIX, "sample-print.json")
    var = yaml.safe_load(open(ALA)); add(var)
    p = os.path.join(tempfile.mkdtemp(), "alabasta.yaml"); yaml.safe_dump(var, open(p, "w"), allow_unicode=True)
    before, after = svgs(Spec(FAM, ALA)), svgs(Spec(FAM, p))
    assert set(after) - set(before) == {"P1"}
    changed = {c for c in before if before[c] != after[c]}
    assert changed <= {"T1", "D1"} | {c for c in before if c.startswith("F1")} and "D1" in changed
    assert "screen print file" in words(after["T1"])                     # listed in the page index
    assert "on page P1 (print page)" in words(after["D1"])


# ----------------------------------------------------------------------------- what the page carries
def test_p_page_carries_placement_inks_process_and_both_art_files():
    sp = Spec(FAM, SAMPLE); allsvg = svgs(sp); p1 = words(allsvg["P1"])
    assert "SCREEN PRINT FILE" in p1 and "CF neck seam" in p1 and "PLACEMENT PER SIZE" in p1
    assert "26.0" in p1 and "7.0" in p1                                   # art width + top from the neck seam
    for ink in ("White underbase", "Bone", "Rust", "Sage"): assert ink in p1
    assert "4 screens" in p1 and "halftone" in p1
    assert "sample_final.png" in p1 and "sample_ai_original.png" in p1
    assert "HUMAN-EDITED FINAL — PRODUCTION ART" in p1 and "AI ORIGINAL — design history only" in p1
    assert "only the human-edited final is production art" in p1
    assert "Placement test print, then screen strike-off" in p1
    assert "45-55 LPI" in p1                                               # jersey tee: not the waffle wording
    assert "OK all files present" in p1 or "all files present" in p1


def test_waffle_blank_prints_35_45_lpi_and_the_exact_sampling_line():
    p1 = words(svgs(Spec(FAM, WAFFLE))["P1"])
    assert "35-45 LPI on waffle" in p1 and "test on fabric" in p1
    assert WAFFLE_LINE in p1
    assert "45-55 LPI" not in p1


def test_empty_inks_give_three_proposed_spot_colours_on_f1():
    sp = Spec(FAM, _copy_fixture(lambda js: js.update(inks=[], underbase=None)))
    p1 = words(svgs(sp)["P1"])
    for n in (1, 2, 3): assert f"Spot colour {n}" in p1
    labels = {lab for _, lab, _ in TP.open_items(sp)}
    for n in (1, 2, 3):
        assert f"P1 Chest emblem — ink {n} — spot colour (not separated yet)" in labels
        assert f"P1 Chest emblem — ink {n} Pantone" in labels


@pytest.mark.parametrize("var", [SAMPLE, WAFFLE])
def test_every_proposed_tag_is_amber_and_on_f1(var):
    sp = Spec(FAM, var); allsvg = svgs(sp)
    tagged = [(fill, s) for sv in allsvg.values() for fill, s in TEXT.findall(sv) if "[proposed" in s]
    assert tagged and all(fill == PROP for fill, _ in tagged)
    f1 = " ".join(words(sv) for c, sv in allsvg.items() if c.startswith("F1"))
    items = TP.open_items(sp)
    for grp, label, v in items:
        assert TP.wrap(label, 92, 1.55)[0] in f1, label
    labels = {lab for _, lab, _ in items}
    assert any(l == "P1 Chest emblem — ink 2 (Rust) Pantone" for l in labels)
    assert any("print process (page P1)" in l for l in labels)


# ----------------------------------------------------------------------------- contract errors
@pytest.mark.parametrize("mut,msg", [
    (lambda js: js.update(colour="red"), r"unknown key\(s\) \['colour'\]"),
    (lambda js: js.update(contract="haki-print-page/0"), r"'contract' must be"),
    (lambda js: js["art"].pop("final"), r"needs both 'final'"),
    (lambda js: js["art"].update(final=""), r"art.final' is empty"),
    (lambda js: js.update(inks="Bone"), r"'inks' must be a list"),
    (lambda js: js["inks"][0].pop("separation"), r"inks\[0\]: missing 'separation'"),
    (lambda js: js["inks"][0].update(cmyk="0 0 0 0"), r"inks\[0\]: unknown key"),
])
def test_contract_errors_are_clear(mut, msg):
    with pytest.raises(SpecError, match=msg):
        Spec(FAM, _copy_fixture(mut))


def test_print_page_on_a_method_without_a_print_page_fails():
    def dtg(v): v["decorations"][0]["method"] = "dtg"; v["decorations"][0].pop("colours", None)
    with pytest.raises(SpecError, match="only for a method with a print page"):
        Spec(FAM, _copy_fixture(mut_var=dtg))


# ----------------------------------------------------------------------------- file checks
def _checks(vp): return Spec(FAM, vp).decorations[0].print_data().checks()


def test_checks_pass_on_the_sample():
    assert all(ok for ok, _ in _checks(SAMPLE))


def test_checks_flag_missing_file_size_mismatch_and_low_dpi():
    vp = _copy_fixture(lambda js: js["inks"][1].update(separation="sep/nope.png"))
    bad = [t for ok, t in _checks(vp) if not ok]
    assert any("MISSING FILE" in t and "sep/nope.png" in t for t in bad)
    vp = _copy_fixture(); d = os.path.dirname(vp)
    Image.open(os.path.join(d, "sep", "3_sage.png")).resize((100, 80)).save(os.path.join(d, "sep", "3_sage.png"))
    assert any("SIZE MISMATCH" in t and "Sage" in t for ok, t in _checks(vp) if not ok)
    vp = _copy_fixture(mut_var=lambda v: v["decorations"][0].update(width_cm=40))     # 3100 px over 40 cm = 197 dpi
    bad = [t for ok, t in _checks(vp) if not ok]
    assert any("UNDER 300" in t for t in bad)
    assert "UNDER 300" in words(svgs(Spec(FAM, vp))["P1"])               # and it is printed on the page


def test_sample_builds_a_full_pack_with_the_p_page_after_d():
    r = build(SAMPLE, out_root=tempfile.mkdtemp(), png=False, family_dir=FAM)
    codes = [c for c, _, _ in r["pages"]]
    assert codes.index("P1") == codes.index("D1") + 1
    from pypdf import PdfReader
    assert len(PdfReader(r["pdf"]).pages) == len(codes)


# ----------------------------------------------------------------------------- D and P never disagree (review #72)
def _with_spec(spec_block):
    return _copy_fixture(mut_var=lambda v: v["decorations"][0].update(spec=spec_block))


def _rows(sv, label):
    """value text of every row with this label on a page (the label cell and its value are the next <text>s)"""
    texts = [s for _, s in TEXT.findall(sv)]
    return [texts[i + 1] for i, s in enumerate(texts[:-1]) if s == label]


def test_confirmed_halftone_moves_to_the_p_page_and_no_lpi_number_appears_twice():
    sp = Spec(FAM, _with_spec({"halftone": "65 LPI confirmed"})); allsvg = svgs(sp)
    p1, d1 = words(allsvg["P1"]), words(allsvg["D1"])
    assert "65 LPI confirmed" in p1 and "45-55 LPI" not in p1
    assert "65 LPI confirmed" not in d1 and "on page P1 (print page)" in " ".join(_rows(allsvg["D1"], "Halftone"))
    pack = " ".join(words(s) for s in allsvg.values())
    assert sorted(set(re.findall(r"\d+(?:-\d+)? LPI", pack))) == ["65 LPI"]
    v = dict(sp.decorations[0].fields("print"))["Halftone"]
    assert not v.proposed                                                  # given by Haki: not amber, not on F1
    assert "print process" not in " ".join(l for _, l, _ in TP.open_items(sp) if "Halftone" in l)


@pytest.mark.parametrize("key,label", [("halftone", "Halftone"), ("mesh", "Mesh"), ("underbase", "Underbase"),
                                       ("separations", "Screens"), ("pantones", "Screens"), ("art_file", "Films")])
def test_every_replaced_d_key_feeds_its_print_field(key, label):
    given = f"CONFIRMED-{key}-value"
    sp = Spec(FAM, _with_spec({key: given})); allsvg = svgs(sp)
    assert given in words(allsvg["P1"]) and given not in words(allsvg["D1"]), key
    d = sp.decorations[0]
    dlabel = next(fd["label"] for k, fd in d.mdef["fields"].items() if k == key)
    assert dict(d.fields())[dlabel].text(tag=False) == "on page P1 (print page)"
    pv = dict(d.fields("print"))[label]
    assert given in pv.text(tag=False) and not pv.proposed


def test_a_proposed_spec_value_stays_amber_on_the_p_page():
    sp = Spec(FAM, _with_spec({"mesh": {"proposed": "Mandy's printer: 120 mesh"}}))
    pv = dict(sp.decorations[0].fields("print"))["Mesh"]
    assert pv.proposed and "120 mesh" in pv.text(tag=False)


def test_without_print_page_a_confirmed_halftone_stays_on_the_d_page():
    var = yaml.safe_load(open(ALA)); var["decorations"][0]["spec"] = {"halftone": "65 LPI confirmed"}
    p = os.path.join(tempfile.mkdtemp(), "a.yaml"); yaml.safe_dump(var, open(p, "w"), allow_unicode=True)
    sp = Spec(FAM, p)
    assert dict(sp.decorations[0].fields())["Halftone"].text(tag=False) == "65 LPI confirmed"
    assert "P1" not in svgs(sp)
