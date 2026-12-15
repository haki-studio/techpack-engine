"""Holo all-over-print sherpa jacket (projects/sherpa-holo-aop): the pick -> pack path's own guards.
  - no API client anywhere in the project (the pick must run with --no-api and cost nothing)
  - the repeat join check (aop.seam_score) is red on a cut crop and green on the seamless tile
  - the diagonal tile is periodic on both axes (bands continue across every repeat edge)
  - the block is the Pixel Sky block, printed panels + trims from inputs/trims.json"""
import os, re, sys, subprocess, importlib
import numpy as np
import pytest
from scipy import ndimage as ndi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "projects", "sherpa-holo-aop")
sys.path.insert(0, PROJ)
import aop as AP
import derive_tile as DT

API = re.compile(r"^\s*(import|from)\s+(anthropic|openai|google\.genai|google\.generativeai|requests|httpx|urllib|http\.client)\b"
                 r"|[\[(,]\s*['\"](curl|wget)['\"]", re.M)      # also curl / wget launched from python (subprocess argv)

def api_hits(folder):
    hits = []
    for dp, _, fs in os.walk(folder):
        if "/out" in dp: continue
        for f in fs:
            if f.endswith((".py", ".sh")):
                tx = open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()
                hits += [(f, m.group(0).strip()) for m in API.finditer(tx)]
                if f.endswith(".sh") and re.search(r"\bcurl\b|\bwget\b", tx): hits.append((f, "curl/wget"))
    return hits

def test_no_api_client_in_project():
    assert api_hits(PROJ) == []

def test_api_guard_is_not_blind(tmp_path):
    (tmp_path / "x.py").write_text("import json\nfrom anthropic import Anthropic\n")
    (tmp_path / "y.sh").write_text("curl -s https://example.com\n")
    (tmp_path / "z.py").write_text("import urllib\nimport subprocess\nsubprocess.run(['curl', 'https://x'])\n")
    assert len(api_hits(str(tmp_path))) == 4

def _pile(n, seed=0):
    r = np.random.default_rng(seed).random((n, n, 3)) * 255
    return ndi.gaussian_filter(r, (1.2, 1.2, 0))

def test_seam_score_red_on_cut_crop_green_on_seamless():
    raw = _pile(200)
    DT.WIN, DT.OV = 200, 44
    tile = DT.seamless(raw)
    assert AP.seam_score(raw[:156, :156]) > AP.SEAM_MAX          # a plain crop: the join shows
    assert AP.seam_score(tile) <= AP.SEAM_MAX                    # the cross-faded tile: it does not

def test_diagonal_tile_periodic():
    n = 700; Y, X = np.mgrid[0:n, 0:n]
    ph = (X + Y) / 180.0
    im = np.stack([128 + 100 * np.sin(2 * np.pi * ph + k) for k in (0, 2.1, 4.2)], -1) + _pile(n, 1) * 0.3 - 38
    ok = np.zeros((n, n), bool); ok[50:650, 50:650] = True
    coh, nrm = DT.diagonal(im, ok)
    assert coh > DT.DIAG_COH and abs(nrm[0] - nrm[1]) < 0.15     # 45 deg bands found
    DT.WIN, DT.OV = 256, 56
    tile, info = DT.diagonal_tile(im, ok, im[100:356, 100:356], nrm)
    assert (info["a"], info["b"]) == (1, 1)
    assert AP.seam_score(tile) <= AP.SEAM_MAX
    shifted = np.roll(tile, tile.shape[0] // 3, axis=1)[:, : tile.shape[0] * 2 // 3]   # a non-period cut of it: red
    assert AP.seam_score(shifted) > AP.SEAM_MAX

def test_block_is_pixel_sky_with_print_and_trims():
    FA = importlib.import_module("fleece_aop")
    g, mt = FA.draft("M")
    assert all("print" in g[c].material for c in FA.PRINTED)
    assert FA.TW in g["C01"].material and FA.TW in g["BD1"].material
    assert "Sherpa" in g["C02"].material and "print" not in g["C02"].material
    assert all(c[1] for c in FA.shape_checks("M"))

def test_run_pick_refuses_missing_file():
    r = subprocess.run(["bash", os.path.join(PROJ, "run_pick.sh"), "/nonexistent.png", "--no-api"], capture_output=True, text=True)
    assert r.returncode == 2 and "usage" in r.stderr


# ---------------------------------------------------------------- scale + print files (CTO review of #81, must-fix 1 + 2)
def test_repeat_scale_is_plausible():
    """mockup scale: a 1024-1400 px frame of a jacket is ~0.8-1.5 mm/px; a repeat tile is 100-800 mm. Anchored on the
    founder pick: 1277 px frame, 512 px tile -> 495 mm (PR #81). A cm/mm slip (x10) or a lost factor fails here."""
    for w in (1024, 1277, 1400):
        assert 0.6 <= DT.mm_per_px(w) <= 1.6, (w, DT.mm_per_px(w))
    assert DT.repeat_mm(512, DT.mm_per_px(1277)) == 495
    for tile_px in (160, 256, 512):
        assert 100 <= DT.repeat_mm(tile_px, DT.mm_per_px(1024)) <= 800

def _inputs(d, repeat=200, gradient=True):
    from PIL import Image
    import json
    r = np.random.default_rng(3).random((64, 64, 3)) * 255
    t = np.clip(ndi.gaussian_filter(r, (1.2, 1.2, 0), mode="wrap") * 0.6 + 60, 30, 230).astype(np.uint8)   # periodic; mid colours
    Image.fromarray(t).save(d / "aop_tile.png")
    g = [dict(t=0.0, rgb=[200, 120, 120]), dict(t=1.0, rgb=[120, 120, 200])] if gradient else None
    json.dump(dict(repeat_mm=repeat, mm_per_px=1.0, mean_rgb=[t[..., k].mean() for k in range(3)], gradient=g,
                   mode="engineered gradient x repeat" if gradient else "continuous repeat"), open(d / "aop_print.json", "w"))

def test_print_files_are_real_print_files(tmp_path, monkeypatch):
    from PIL import Image
    import json
    import pattern as PT, fleece_aop as FA, print_files as PF
    (tmp_path / "in").mkdir(); _inputs(tmp_path / "in", repeat=200)
    monkeypatch.setenv("AOP_INPUTS", str(tmp_path / "in")); monkeypatch.chdir(tmp_path)
    st = PF.main(["M"], {"M"})
    # the repeat: R / 25.4 * 150 px, tagged 150 dpi (F2 promises the mill PNG at 150 dpi)
    rep = Image.open(tmp_path / "out" / "print" / st["repeat_file"])
    assert rep.size == (round(200 / 25.4 * 150),) * 2
    assert [round(v) for v in rep.info["dpi"]] == [150, 150]
    # engineered panels: print files at 150 dpi, physical size = the cut piece + 12 mm bleed each side, artwork only
    g, mt = FA.draft("M")
    assert len(st["print_panels"]) == len(FA.PRINTED)
    for code in FA.PRINTED:
        b = PT.cut_poly(g[code]).bounds; want_w, want_h = b[2] - b[0] + 24, b[3] - b[1] + 24
        im = Image.open(tmp_path / "out" / "print" / st["print_panels"][f"{code}_M"]["file"])
        assert [round(v) for v in im.info["dpi"]] == [150, 150], code
        assert abs(im.width / 150 * 25.4 - want_w) <= 1.0 and abs(im.height / 150 * 25.4 - want_h) <= 1.0, (code, im.size, want_w, want_h)
        a = np.asarray(im)
        assert im.mode == "RGBA" and a[0, 0, 3] == 0                     # outside the bleed: transparent
        cut, bl, bb = PF.panel_geom(g, code)                             # artwork only: every opaque pixel = the print itself
        art, W, H = PF._fill(AP.Print(), mt, code, bb, PF.ppm_print())   # (a cut / bleed line of ANY colour differs)
        op = a[..., 3] > 0
        assert (W, H) == im.size and np.array_equal(a[..., :3][op], art[op]), code
        pv = st["previews"][f"{code}_M"]                                 # previews: same physical box, 2 px/mm
        assert abs(pv["width_mm"] - want_w) <= 1.0 and abs(pv["height_mm"] - want_h) <= 1.0
        assert "PREVIEW" in pv["file"] and "PRINT" not in pv["file"]

def test_roll_print_mode_has_no_panel_print_files(tmp_path, monkeypatch):
    import print_files as PF
    (tmp_path / "in").mkdir(); _inputs(tmp_path / "in", gradient=False)
    monkeypatch.setenv("AOP_INPUTS", str(tmp_path / "in")); monkeypatch.chdir(tmp_path)
    st = PF.main(["M"], {"M"})
    assert st["print_panels"] == {} and len(st["previews"]) == 5


@pytest.mark.parametrize("gradient", [True, False])
def test_p1_lists_only_files_the_zip_carries(tmp_path, monkeypatch, gradient):
    """P1 'FILES IN THE ZIP (print/)' (print_files.listed_files) vs what finish.py zips (ZIP_GLOB from out/print), both
    modes: every listed name matches a real file, and every zipped file is listed (#82 review: roll mode listed _PRINT_)."""
    import glob
    import fleece_aop as FA, print_files as PF
    (tmp_path / "in").mkdir(); _inputs(tmp_path / "in", gradient=gradient)
    monkeypatch.setenv("AOP_INPUTS", str(tmp_path / "in")); monkeypatch.chdir(tmp_path)
    st = PF.main(["M", "L"], {"M"})
    zipped = [os.path.basename(p) for p in glob.glob("out/print/" + PF.ZIP_GLOB.format(style=FA.STYLE))]
    listed = PF.listed_files(st)
    for pat, note in listed:
        assert PF.matches(pat, zipped), f"P1 lists {pat} but the zip has no such file"
    assert sorted(n for n in zipped if any(PF.matches(p, [n]) for p, _ in listed)) == sorted(zipped)
    assert any("PREVIEW" in p and "not for print" in n for p, n in listed)
    assert all("PRINT_" not in p for p, _ in listed) or gradient


@pytest.mark.parametrize("gradient", [True, False])
def test_pack_p1_prints_exactly_listed_files(tmp_path, monkeypatch, gradient):
    """the RFQ page P1 itself (pack.p_p1, rendered SVG text after 'FILES IN THE ZIP (print/)') must print exactly
    print_files.listed_files(): a hard-coded list creeping back into pack.py fails here, not only in the zip check."""
    import importlib, re
    import print_files as PF
    from sheet import esc
    inp = tmp_path / "inputs"; inp.mkdir(); _inputs(inp, gradient=gradient)
    monkeypatch.setenv("AOP_INPUTS", str(inp)); monkeypatch.chdir(tmp_path)
    st = PF.main(["M"], {"M"})
    import pack as PK
    PK = importlib.reload(PK)                                    # module-level reads (print_stats, inputs) for THIS mode
    texts = [re.search(r">([^<]*)</text>$", s).group(1) for s in PK.p_p1() if s.startswith("<text")]
    i = texts.index(esc("FILES IN THE ZIP (print/)"))
    assert texts[i + 1:] == [esc(f"{n} ({note})") for n, note in PF.listed_files(st)]
