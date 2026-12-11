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

API = re.compile(r"^\s*(import|from)\s+(anthropic|openai|google\.genai|google\.generativeai|requests|httpx|urllib\.request|http\.client)\b", re.M)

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
    assert len(api_hits(str(tmp_path))) == 2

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
