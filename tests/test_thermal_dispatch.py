"""The engine entry point builds a thermal variant: scripts/family_build.py -> engine family.build.build -> page_set +
Spec.flat dispatch `family: thermal` to families/thermal/thermal_family.py (the same call scripts/dispatch.sh builders
and the PLM button path make). The tee path is untouched (byte identity is checked against main in the PR)."""
import os, sys, tempfile
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAR = os.path.join(ROOT, "families", "thermal", "variants", "cursed-flame-sample.yaml")
SCRIPTS = os.path.join(ROOT, "scripts")

from family import build as B          # noqa: E402
from family.spec import Spec           # noqa: E402


def test_engine_build_makes_a_thermal_pack():
    out = tempfile.mkdtemp()
    r = B.build(VAR, out_root=out, png=False)
    codes = {n.split("_")[0] for n, _, _ in r["pages"]}
    for c in ("T1", "T2", "T3", "T4", "K1", "K2", "T5", "T6", "D1", "Q1", "F1", "R1"):
        assert c in codes, f"{c} missing from the engine-built thermal pack: {codes}"
    assert os.path.getsize(r["pdf"]) > 0
    assert type(r["spec"]).__name__ == "ThermalSpec"          # the thermal F1 labels + set-in sleeve block


def test_family_build_cli_builds_thermal(capsys):
    sys.path.insert(0, SCRIPTS)
    try:
        assert B.main(["--out", tempfile.mkdtemp(), VAR]) == 0
    finally:
        sys.path.remove(SCRIPTS)
    assert "Cursed Flame Waffle Long Sleeve:" in capsys.readouterr().out


def test_page_set_dispatches_thermal_and_still_refuses_unknown_families():
    sp = B.thermal_spec(os.path.dirname(os.path.dirname(VAR)), VAR)
    assert [c for c, _, _ in B.page_set(sp)][:7] == ["T1", "T2", "T3", "T4", "K1", "K2", "T5"]
    sp.tree["family"] = "hoodie"
    with pytest.raises(Exception, match="family 'hoodie' has no page set yet"):
        B.page_set(sp)


def test_base_spec_flat_builds_the_thermal_block():
    """Spec.flat on a plain Spec (not ThermalSpec) gives the thermal block, so engine code that only holds a Spec
    (td, supplier gate, print page) never sees the tee block for a thermal variant"""
    sp = Spec(os.path.dirname(os.path.dirname(VAR)), VAR)
    assert type(sp.flat("M")).__name__ == "ThermalFlat"


def test_cursed_flame_p1_is_the_waffle_print_file_with_placeholder_art():
    sp = B.thermal_spec(os.path.dirname(os.path.dirname(VAR)), VAR)
    pages = {c: "".join(s) for c, _, s in B.page_set(sp)}
    assert "P1" in pages and list(pages).index("P1") == list(pages).index("D1") + 1
    p1 = pages["P1"]
    assert "strike-off on real waffle" in p1 and "35-45 LPI on waffle" in p1       # waffle wording (methods.yaml by_knit)
    assert "PLACEHOLDER_flame_final.png" in p1 and "(PLACEHOLDER)" in p1           # placeholder art, named as such
    assert "on page P1 (print page)" in pages["D1"]                              # D1 points to P1, never disagrees
