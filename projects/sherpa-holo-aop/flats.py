"""Coloured flats drawn FROM THE PATTERN (size M) with the all-over print: body + sleeves painted with the repeat tile
(and the engineered gradient when the pick has one), collar + bindings + zips in the trim colours of inputs/trims.json, CF zip, pocket zips.
Geometry, sleeve hang and the POM / label keys are the Pixel Sky fleece flats (projects/pixel-sky-fleece/fflat.py),
reused: only the fill changes (cell maps -> print).  usage: python3 flats.py"""
import os
import numpy as np
from PIL import Image, ImageDraw
import fleece_aop as FA                       # puts projects/pixel-sky-fleece on sys.path
import fflat as FF                            # Pixel Sky flats: Canvas, sleeve_tf, visible_half, keys, trim colours
import aop as AP
_T = FA.TRIMS; COLLAR, BIND, ZIP, PULL = (tuple(_T[k]["rgb"]) for k in ("collar_outer", "binding", "zip", "pull"))

def _grid(C):
    xs = C.b[0] + (np.arange(C.W) + 0.5) / C.ppm; ys = C.b[1] + (np.arange(C.H) + 0.5) / C.ppm
    return np.meshgrid(xs, ys)

def _paste(C, rgb, poly):
    m = Image.new("L", (C.W, C.H), 0); dm = ImageDraw.Draw(m)
    for q in (poly.geoms if hasattr(poly, "geoms") else [poly]): dm.polygon(C.T(q.exterior.coords), fill=255)
    C.im.paste(Image.fromarray(rgb), (0, 0), m); C.d = ImageDraw.Draw(C.im)

def _trims(C, g, mt, size, view):
    """collar, piping, hem + cuff bindings, zip + pockets (front): as the Pixel Sky flats"""
    if view == "front":
        nl = sorted(set(list(reversed(g["F02"].edges[1].pts)) + list(g["F01"].edges[1].pts)), key=lambda p: p[0])
    else:
        nl = list(g["B01"].edges[0].pts)
    top = [(x, y - FA.COLLAR_H) for x, y in nl]
    from shapely.geometry import Polygon
    C.poly(Polygon(list(nl) + top[::-1]).buffer(0), COLLAR); C.line(nl, BIND, FA.PIPE_W)
    hem = mt["hem_f"] if view == "front" else mt["hem_b"]; ch = mt["block"].chest2
    C.line([(-ch, hem - 6), (ch, hem - 6)], BIND, FA.BIND_W)
    if view == "front":
        C.line([(0, -FA.COLLAR_H + 4), (0, hem)], ZIP, 9)
        C.d.rectangle([(-6 - C.b[0]) * C.ppm, (40 - C.b[1]) * C.ppm, (6 - C.b[0]) * C.ppm, (75 - C.b[1]) * C.ppm], fill=PULL)
        for side in (1, -1):
            t_, b_ = FA.pocket_line(size, side); C.line([t_, b_], BIND, 7)
            C.d.rectangle([(t_[0] - 5 - C.b[0]) * C.ppm, (t_[1] - C.b[1]) * C.ppm, (t_[0] + 5 - C.b[0]) * C.ppm, (t_[1] + 40 - C.b[1]) * C.ppm], fill=PULL)

def view(size="M", which="front", P=None):
    P = P or AP.Print(); g, mt = FA.draft(size)
    body = g["F01"].sew_poly().union(g["F02"].sew_poly()) if which == "front" else g["B01"].sew_poly()
    sleeves = {}
    for code, side in (("S01", "R"), ("S02", "L")):
        tf = FF.sleeve_tf(side, mt, view=which)
        half = (1 if side == "R" else -1) * (1 if which == "front" else -1)
        sleeves[code] = (side, FF.visible_half(g[code], tf, half), tf, half)
    U = body
    for _, poly, _, _ in sleeves.values(): U = U.union(poly)
    b = U.bounds; C = FF.Canvas((b[0] - 30, b[1] - FA.COLLAR_H - 40, b[2] + 30, b[3] + 40))
    X, Y = _grid(C)
    for code, (side, poly, tf, half) in sleeves.items():
        u, v = AP.sleeve_inverse(side, mt, which)(X, Y)
        _paste(C, P.paint(u, v, AP.t_body(AP.sleeve_height(side, mt)(u, v), mt, "front")), poly); C.poly(poly, None)
        C.line([tuple(tf(x, mt["Lu"] - 6)) for x in (0, half * mt["Ww"])], BIND, 12)
    _paste(C, P.paint(X, Y, AP.t_body(Y, mt, which)), body)
    if which == "front":
        C.poly(g["F01"].sew_poly(), None); C.poly(g["F02"].sew_poly(), None)
    else:
        C.poly(body, None)
    _trims(C, g, mt, size, which)
    return C

def front(opt="A", size="M", emb=False): return view(size, "front")
def back(size="M"): return view(size, "back")

if __name__ == "__main__":
    os.makedirs("out", exist_ok=True)
    front().im.save("out/flat_front.png"); back().im.save("out/flat_back.png")
    FF.front, FF.back = front, back               # the Pixel Sky POM + label keys, drawn on this jacket's flats
    FF.measure_key().im.save("out/measure_key.png"); FF.labels_key().im.save("out/labels_key.png")
    print("flats ok")
