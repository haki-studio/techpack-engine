"""Thermal family (families/thermal/): crew-neck waffle long sleeve. Every number on a page comes from family.yaml / the
variant; unknowns print amber "[proposed — confirm]"; tee wording never leaks onto a thermal page; the block refuses
rib heights that disagree with the chart; an unknown ISO 4915 class fails clearly."""
import os, shutil, sys, tempfile
import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAM = os.path.join(ROOT, "families", "thermal")
VAR = os.path.join(FAM, "variants", "cursed-flame-sample.yaml")
if FAM not in sys.path: sys.path.insert(0, FAM)

import thermal_family as TF                       # noqa: E402
from family.spec import SpecError, TAG            # noqa: E402
from family.draw import PROP                      # noqa: E402

SIZES = ["XS", "S", "M", "L", "XL", "2XL", "3XL"]


def spec(edit=None):
    """ThermalSpec; edit(fam_dict) changes a temp copy of family.yaml, as an operator would edit it"""
    if edit is None: return TF.ThermalSpec(FAM, VAR)
    fam = yaml.safe_load(open(os.path.join(FAM, "family.yaml")))
    edit(fam)
    d = tempfile.mkdtemp()
    yaml.safe_dump(fam, open(os.path.join(d, "family.yaml"), "w"), allow_unicode=True, sort_keys=False)
    return TF.ThermalSpec(d, VAR)


def svgs(sp): return {code: "".join(pages) for code, _, pages in TF.pages(sp)}


@pytest.fixture(scope="module")
def built():
    out = tempfile.mkdtemp()
    try:
        yield TF.build(VAR, out_root=out)
    finally:
        shutil.rmtree(out, ignore_errors=True)


@pytest.fixture(scope="module")
def pages():
    return svgs(spec())


# ----------------------------------------------------------------------------- full pack
def test_sample_variant_builds_a_full_pack_with_every_page_png(built):
    assert os.path.exists(built["pdf"]) and os.path.getsize(built["pdf"]) > 50_000
    names = sorted(os.listdir(os.path.join(built["out"], "pages")))
    for code in ["T1", "T2", "T3", "T4", "K1", "K2", "T5", "T6", "D1", "T7", "T8", "Q1", "R1"]:
        assert f"{code}.png" in names, code
    assert any(n.startswith("F1") for n in names)
    assert built["rev_gate"] and built["supplier"]


def test_chart_is_graded_xs_to_3xl_and_proposed():
    sp = spec()
    assert sp.chart.sizes == SIZES and sp.chart.base == "M"
    assert all(sp.chart.cell_proposed(c, s) for c in sp.chart.poms for s in SIZES)


def test_every_proposed_tag_is_amber(pages):
    for code, s in pages.items():
        for chunk in s.split("<text")[1:]:
            if TAG in chunk.split("</text>")[0]:
                assert PROP in chunk.split(">")[0], f"{code}: a [proposed] tag not drawn amber"
    assert TAG in pages["T3"] and TAG in pages["K1"] and TAG in pages["K2"]


# ----------------------------------------------------------------------------- numbers come from the yaml
def test_q1_aql_boxes_read_the_yaml(pages):
    for v in ("AQL 0", "AQL 2.5", "AQL 4"):
        assert v in pages["Q1"]
    def edit(f): f["quality"]["aql"]["major"] = 1.5
    q1 = svgs(spec(edit))["Q1"]
    assert "AQL 1.5" in q1 and "AQL 2.5" not in q1


def test_k2_lists_the_iso_class_of_every_seam(pages):
    sp = spec()
    for s in sp.tree["stitch_schedule"]:
        assert f"ISO {s['iso'].v}" in pages["K2"], s["seam"]
    for c in sp.tree["iso_4915"]:                  # the legend lists all six classes (301/401/504/514/602/605)
        assert f">{c}<" in pages["K2"]


def test_unknown_iso_class_fails_clearly():
    def edit(f): f["stitch_schedule"][0]["iso"] = {"proposed": "999"}
    with pytest.raises(SpecError, match="ISO class 999"):
        svgs(spec(edit))


def test_k1_rib_heights_are_the_chart_values(pages):
    assert "6 cm finished (chart Q)" in pages["K1"] and "5 cm finished (chart R)" in pages["K1"]
    def edit(f):
        f["pom_chart"]["base"]["poms"]["Q"]["values"] = {"proposed": 7}
        f["block"]["sleeve_hem_cm"] = {"proposed": 7}
    assert "7 cm finished (chart Q)" in svgs(spec(edit))["K1"]


def test_block_refuses_a_rib_height_that_disagrees_with_the_chart():
    def edit(f): f["pom_chart"]["base"]["poms"]["R"]["values"] = {"proposed": 6}   # block body_hem_cm stays 5
    with pytest.raises(SpecError, match=r"block.body_hem_cm \(5 cm\) must equal chart R"):
        spec(edit).flat("M")


# ----------------------------------------------------------------------------- no tee words on thermal pages
LEAKS = ("tee family", "Mandy", "sizes derived from the recorded change")


def test_no_tee_wording_on_any_thermal_page(pages):
    for code, s in pages.items():
        for w in LEAKS:
            assert w not in s, f"{code}: '{w}'"


def test_the_leak_check_catches_tee_wording_when_the_swap_is_off(monkeypatch):
    """red side of the check above: with the text swaps off, tee words reach the pages"""
    monkeypatch.setattr(TF, "TEXT_SUBS", [])
    joined = "".join(svgs(spec()).values())
    assert "tee family" in joined and "Mandy" in joined


# ----------------------------------------------------------------------------- F1 reads like a list for a person
def test_f1_asks_once_per_pom_and_names_thermal_rows(pages):
    f1 = pages["F1"]
    assert "values[" not in f1 and "poms · A · values" not in f1
    assert "POM A Body length" in f1 and "POM R Hem rib height" in f1
    assert "Cuff ring join — stitch class (ISO 4915)" in f1
    assert "Cuff rib — rib type" in f1 and "major defect 1" in f1


def test_a_tee_variant_is_refused_by_the_thermal_module():
    with pytest.raises(SpecError, match="family: thermal"):
        TF.ThermalSpec(os.path.join(ROOT, "families", "tee"), os.path.join(ROOT, "families", "tee", "variants", "alabasta.yaml"))
