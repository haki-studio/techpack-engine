"""spec_export: the geometry + label facts a downstream check reads (engine/spec_export.py). Numbers must equal the
objects the pack pages are drawn from; a label asset must exist; the build writes the file next to the PDF."""
import json, os, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "engine")]
import spec_export as SE                        # noqa: E402
from family.spec import Spec                    # noqa: E402

TEE = os.path.join(ROOT, "families", "tee")
THERMAL = os.path.join(ROOT, "families", "thermal")
TEES = ["alabasta", "first-son-of-the-sea-tee", "from-the-shadows"]


def tee_spec(slug): return Spec(TEE, os.path.join(TEE, "variants", slug + ".yaml"))


@pytest.mark.parametrize("slug", TEES)
def test_elements_match_the_geometry_the_pack_draws(slug):
    sp = tee_spec(slug); d = SE.export_spec(sp, now="T")
    assert d["schema_version"] == 1 and d["style"] == sp.slug and d["generated_at"] == "T"
    assert len(d["elements"]) == len(sp.decorations) >= 1
    panels = {p["id"]: p for p in d["panels"]}
    for el, deco in zip(d["elements"], sp.decorations):
        x0, y0, x1, y1 = deco.box_mm(sp.base)
        assert el["width_mm"] == pytest.approx(x1 - x0, abs=0.01) and el["height_mm"] == pytest.approx(y1 - y0, abs=0.01)
        assert el["area_mm2"] == pytest.approx((x1 - x0) * (y1 - y0), abs=0.5)
        pid = "back_body" if deco.view == "back" else "front_body"
        poly = sp.flat(sp.base).body(deco.view == "back")
        assert el["panel"] == pid and el["panel_area_mm2"] == pytest.approx(poly.area, abs=0.01)
        assert el["share"] == pytest.approx(el["area_mm2"] / el["panel_area_mm2"], abs=1e-4)
        assert 0 < el["share"] < 1 and panels[pid]["area_mm2"] == el["panel_area_mm2"]
        assert set(el["by_size"]) == set(sp.sizes)


def test_panel_areas_grow_with_size():
    d = SE.export_spec(tee_spec("alabasta"))
    for p in d["panels"]:
        a = [p["by_size"][s] for s in d["sizes"]]
        assert a == sorted(a) and a[0] > 0


def test_labels_carry_type_asset_fonts_position_and_size():
    d = SE.export_spec(tee_spec("alabasta")); L = {l["key"]: l for l in d["labels"]}
    assert {l["type"] for l in d["labels"]} >= {"main", "care", "hangtag"}
    care = L["care"]
    assert care["logo_asset_exists"] and care["size_mm"] == [30.0, 65.0]
    assert "NeueMetana-ExtraBold" in care["fonts"] and any("MADE IN CHINA" in x for x in care["text_lines"])
    assert care["position"] and "side seam" in care["position"]
    main = L["main"]
    assert main["size_mm"] == [65.0, 20.0] and main["logo_asset_exists"]
    assert main["text_extractable"] is False        # outlined art: stated, not invented
    assert L["hang_tag"]["position"]


def test_missing_label_asset_is_reported_not_hidden():
    sp = tee_spec("alabasta"); sp.tree["labels"]["care"]["artwork"] = "assets/labels/nope.pdf"
    care = {l["key"]: l for l in SE.export_spec(sp)["labels"]}["care"]
    assert care["logo_asset_exists"] is False and care["fonts"] == []


def test_thermal_variant_exports():
    sys.path.insert(0, THERMAL)
    import thermal_family as TF                 # noqa: E402
    sp = TF.ThermalSpec(THERMAL, os.path.join(THERMAL, "variants", "cursed-flame-sample.yaml"))
    d = SE.export_spec(sp)
    assert d["family"] == "thermal" and d["elements"] and d["labels"]


def test_write_cli_roundtrip(tmp_path):
    path, data = SE.export_variant(os.path.join(TEE, "variants", "alabasta.yaml"), out_dir=str(tmp_path))
    assert os.path.basename(path) == "spec_export.json"
    assert json.load(open(path))["style"] == "alabasta" == data["style"]


def test_project_export_reads_the_shell_and_picks_the_care_label():
    d = SE.project_export(os.path.join(ROOT, "projects", "moon"))
    L = {l["key"]: l for l in d["labels"]}
    assert d["elements"] == [] and "not exported" in d["elements_status"]
    assert L["care"]["shell_composition"] and L["care"]["logo_asset_exists"]
    assert L["main"]["size_mm"] == [65.0, 20.0]


def test_build_hook_writes_spec_export_next_to_the_pdf(tmp_path):
    from family import build as B
    r = B.build(os.path.join(TEE, "variants", "alabasta.yaml"), out_root=str(tmp_path), png=False)
    assert os.path.exists(r["spec_export"]) and os.path.dirname(r["spec_export"]) == r["out"]


# ---------------------------------------------------------------- follow-up to #78 review: 4 surviving mutants
@pytest.mark.parametrize("slug", TEES)
def test_placement_is_in_mm_from_the_same_numbers_the_pack_draws(slug):
    """placement.top_mm / centre_from_cf_mm = the decoration's cm values x 10 (first-son-of-the-sea has a non-zero
    centre, -0.5 cm -> -5.0 mm, so a lost x10 on the centre fails too, not only on top)."""
    sp = tee_spec(slug); d = SE.export_spec(sp)
    for el, deco in zip(d["elements"], sp.decorations):
        top = float(SE._val(deco.per_size(deco.top, sp.base))) * 10
        cx = float(SE._val(deco.per_size(deco.cx, sp.base))) * 10
        assert el["placement"]["top_mm"] == pytest.approx(top, abs=0.01)
        assert el["placement"]["centre_from_cf_mm"] == pytest.approx(cx, abs=0.01)
        assert 10 <= el["placement"]["top_mm"] <= 400            # mm on a tee: 1-40 cm below the reference line


def test_first_son_placement_literal_mm():
    d = SE.export_spec(tee_spec("first-son-of-the-sea-tee")); p = d["elements"][0]["placement"]
    assert (p["centre_from_cf_mm"], p["top_mm"]) == (-5.0, 200.0)


@pytest.mark.parametrize("slug", TEES)
def test_every_label_type_is_exact(slug):
    L = {l["key"]: l["type"] for l in SE.export_spec(tee_spec(slug))["labels"]}
    assert L == {"main": "main", "size": "size", "care": "care", "hang_tag": "hangtag"}


def _thermal_spec():
    sys.path.insert(0, THERMAL)
    import thermal_family as TF                 # noqa: E402
    return TF.ThermalSpec(THERMAL, os.path.join(THERMAL, "variants", "cursed-flame-sample.yaml"))


@pytest.mark.parametrize("which", ["alabasta", "cursed-flame-sample"])
def test_proposed_numbers_are_exported_as_proposed(which):
    """every alabasta / cursed-flame placement number is proposed: a reader that trusts proposed: false would take a
    guess as a fact. The flag must be True here and must follow the decoration's own placement_proposed()."""
    sp = _thermal_spec() if which == "cursed-flame-sample" else tee_spec(which); d = SE.export_spec(sp)
    assert d["elements"]
    for el, deco in zip(d["elements"], sp.decorations):
        assert el["proposed"] is True and el["proposed"] == bool(deco.placement_proposed())


def test_a_confirmed_placement_exports_proposed_false(monkeypatch):
    """the other direction: the flag is read, not hard-wired True"""
    sp = tee_spec("alabasta")
    for deco in sp.decorations: monkeypatch.setattr(deco, "placement_proposed", lambda: False)
    assert all(el["proposed"] is False for el in SE.export_spec(sp)["elements"])


def test_hang_tag_listed_twice_gives_one_record():
    """hang_tag both under labels: and at the top level -> one hangtag record (the labels: entry wins)"""
    sp = tee_spec("alabasta"); sp.tree["labels"]["hang_tag"] = {"item": "Hang tag", "artwork": None}
    tags = [l for l in SE.export_spec(sp)["labels"] if l["type"] == "hangtag"]
    assert len(tags) == 1 and tags[0]["key"] == "hang_tag"


def _snap(d):
    out = {}
    for root, _, fs in os.walk(d):
        for f in fs:
            p = os.path.join(root, f); out[os.path.relpath(p, d)] = (os.path.getmtime(p), open(p, "rb").read())
    return out


def test_export_error_fails_the_build_before_anything_is_written(tmp_path, monkeypatch):
    """#84 review: build() wrote the final PDF, THEN spec_export; a failing export left a new PDF next to the previous
    run's spec_export.json (looks finished, numbers stale). Now the export is computed before any write: run 2 with a
    failing export_spec must leave run 1's files byte-for-byte (and a fresh out dir gets no PDF and no json)."""
    import time
    from family import build as B
    v = os.path.join(TEE, "variants", "alabasta.yaml")
    r = B.build(v, out_root=str(tmp_path / "a"), png=False)
    before = _snap(r["out"]); assert any(k.endswith(".pdf") for k in before) and "spec_export.json" in before
    def boom(spec, now=None): raise RuntimeError("export failed")
    monkeypatch.setattr(SE, "export_spec", boom)
    time.sleep(0.05)
    with pytest.raises(RuntimeError, match="export failed"):
        B.build(v, out_root=str(tmp_path / "a"), png=False)
    assert _snap(r["out"]) == before                      # no new PDF, no new / truncated json
    with pytest.raises(RuntimeError):
        B.build(v, out_root=str(tmp_path / "b"), png=False)
    fresh = _snap(str(tmp_path / "b")) if os.path.exists(tmp_path / "b") else {}
    assert not any(k.endswith((".pdf", ".json")) for k in fresh)


def test_write_is_atomic(tmp_path, monkeypatch):
    """an error inside json.dump keeps the previous spec_export.json whole (tmp file + os.replace)"""
    p = SE.write({"a": 1}, str(tmp_path))
    class Bad:                                            # not json-serialisable: json.dump raises mid-write
        pass
    with pytest.raises(TypeError):
        SE.write({"a": 2, "b": Bad()}, str(tmp_path))
    assert json.load(open(p)) == {"a": 1}
