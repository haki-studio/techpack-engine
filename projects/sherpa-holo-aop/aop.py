"""All-over print: the repeat tile + optional engineered gradient, painted onto garment / pattern coordinates.
Used by the flats (flats.py) and the panel print layouts (print_files.py). Reads inputs/aop_tile.png and
inputs/aop_print.json (written by derive_tile.py from the picked mockup).

Gradient (engineered): colour = tile x stop(t) / mean, t = 0 at the HPS height, 1 at the hem binding, measured on the
WORN garment (fronts / back: their own y; sleeves: the height of the arm hanging at the side, sleeve_height). Every size uses its
own HPS -> hem span, so the bands keep their place on the body in every size [proposed — confirm at strike-off]."""
import json, math, os
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
def _p(name): return os.path.join(os.environ.get("AOP_INPUTS") or os.path.join(HERE, "inputs"), name)   # AOP_INPUTS: tests

def spec():
    return json.load(open(_p("aop_print.json")))

def tile():
    return np.asarray(Image.open(_p("aop_tile.png")).convert("RGB")).astype(np.float32)

class Print:
    def __init__(self):
        self.S = spec(); self.T = tile(); self.n = self.T.shape[0]; self.R = float(self.S["repeat_mm"])
        self.mean = np.array(self.S["mean_rgb"], np.float32)
        g = self.S.get("gradient")
        self.stops = (np.array([s["t"] for s in g], np.float32), np.array([s["rgb"] for s in g], np.float32)) if g else None

    def colour_at(self, t):
        """gradient multiplier (..., 3) for t in [0, 1]; ones when there is no gradient"""
        if self.stops is None: return np.ones(np.shape(t) + (3,), np.float32)
        tt, cc = self.stops; t = np.clip(t, 0, 1)
        return np.stack([np.interp(t, tt, cc[:, k]) / max(self.mean[k], 1.0) for k in range(3)], -1).astype(np.float32)

    def paint(self, u, v, t):
        """RGB uint8 for pattern / garment coords u, v (mm; the repeat runs on these axes) and gradient parameter t"""
        iu = (np.floor(np.mod(u, self.R) / self.R * self.n)).astype(int) % self.n
        iv = (np.floor(np.mod(v, self.R) / self.R * self.n)).astype(int) % self.n
        return np.clip(self.T[iv, iu] * self.colour_at(t), 0, 255).astype(np.uint8)

def t_body(y, mt, view="front"):
    """gradient parameter on the body: 0 at the HPS height, 1 at the hem"""
    top = mt["hps_f"][1] if view == "front" else mt["hps_b"][1]
    hem = mt["hem_f"] if view == "front" else mt["hem_b"]
    return (np.asarray(y) - top) / (hem - top)

def sleeve_inverse(side, mt, view="front"):
    """inverse of fflat.sleeve_tf for the visible half: view (X, Y) mm -> sleeve pattern (|x|, y) mm"""
    h, W = mt["cap_h"], mt["W"]
    sp = np.array(mt["sp_f"] if view == "front" else mt["sp_b"], float); ua = np.array(mt["ua_f"] if view == "front" else mt["ua_b"], float)
    sp[0], ua[0] = abs(sp[0]), abs(ua[0])
    sx = -1 if side == "R" else 1
    if view == "back": sx = -sx
    v = ua - sp; th = math.atan2(v[1], v[0]) - math.atan2(W, h)
    axis = np.array([math.cos(th), math.sin(th)]); perp = np.array([-math.sin(th), math.cos(th)]); k = math.hypot(*v) / math.hypot(h, W)
    def f(X, Y):
        dx, dy = sx * np.asarray(X) - sp[0], np.asarray(Y) - sp[1]
        return (dx * perp[0] + dy * perp[1]) / k, dx * axis[0] + dy * axis[1] - h
    return f

HANG_DEG = 15.0          # arms hanging at the sides, ~15 deg off vertical (drop shoulder, boxy) — as the mockup is worn
def sleeve_height(side, mt):
    """sleeve pattern (x, y) -> worn height (front-view Y, mm) with the ARM HANGING (the mockup's pose, not the flat's
    spread sleeve): shoulder point + distance down the sleeve from the cap top x cos(HANG). Across the sleeve = level."""
    h = mt["cap_h"]; sp_y = float(mt["sp_f"][1]); c = math.cos(math.radians(HANG_DEG))
    return lambda x, y: sp_y + (np.asarray(y, float) + h) * c + 0 * np.asarray(x, float)

def seam_score(T):
    """repeat check: mean |step| across the wrap edge / mean |step| between neighbouring interior rows + columns.
    ~1 = the repeat joins like the fabric itself; a cut crop (not made seamless) scores well above."""
    T = np.asarray(T, np.float32)
    inner = (np.abs(np.diff(T, axis=1)).mean() + np.abs(np.diff(T, axis=0)).mean()) / 2
    wrap = (np.abs(T[:, 0] - T[:, -1]).mean() + np.abs(T[0] - T[-1]).mean()) / 2
    return float(wrap / max(inner, 1e-6))
SEAM_MAX = 1.25
