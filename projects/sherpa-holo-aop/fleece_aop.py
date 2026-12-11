"""Holo sherpa jacket (HK-FL-HOLO) block = the Pixel Sky fleece block, unchanged (projects/pixel-sky-fleece/fleece.py:
Drum Island + pile ease, stand collar, CF zip, 2 vertical zip pockets, navy bindings, boxy cropped). Imported, not
copied, so a fix to the Pixel Sky block reaches this style too.

What changes here: the SHELL is an all-over print on sherpa (aop_tile.png repeat, optional engineered colour gradient)
on the body + sleeves (B01 F01 F02 S01 S02), and the trim COLOURS come from inputs/trims.json (founder pick 11 Dec 2026:
all black; collar lining charcoal sherpa). The Pixel Sky trim CONSTRUCTION (taslan collar outer, sherpa collar inner,
bound hem, elastic bound cuffs, piping, neck tape, zip facing, zips) is kept. No jacquard, no bird, no embroidery."""
import os, sys
_PS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pixel-sky-fleece"))
if _PS not in sys.path: sys.path.append(_PS)          # after this project + engine: our own modules win on a name clash
import json
import fleece as FL
from fleece import (SIZES, ORDER, EASE_CM, COLLAR_H, BIND_W, BIND_CUT, CUFF_EL_W, PIPE_W, NECKT_W, NECKT_CUT, ZIPF_W,
                    PKT_L, PBAG_W, PBAG_D, chart_vals, chart, measure, shape_checks, pocket_line)

BLOCK = "pixel-sky-fleece"; NAME = "Holo all-over-print sherpa jacket"; STYLE = "HK-FL-HOLO"
REV = "Rev A"                                       # the ONE place the revision is set: bump it when the pack changes for the factory
def rev_tag(): return REV.replace(" ", "")
def pack_date():
    """the pack date = the day of the pick (inputs/aop_print.json picked_at), else today: never a hardcoded date"""
    import time
    try: d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "inputs", "aop_print.json"))).get("picked_at")
    except (OSError, ValueError): d = None
    t_ = time.strptime(d, "%Y-%m-%d") if d else time.localtime()
    return time.strftime("%d %b %Y", t_).lstrip("0")
SHERPA = "Sherpa — all-over print (sublimation on polyester pile)"
PRINTED = ("B01", "F01", "F02", "S01", "S02")       # printed panels; collar, bindings, tapes, facings are NOT printed
SPARKLES = False                                    # Pixel Sky embroidered sparkles: OFF (the print is the motif)

TRIMS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "inputs", "trims.json")))
TW = TRIMS["word"]                                  # one word for the trim colour in the documents ("black")

def draft(size):
    g, mt = FL.draft(size)
    g["C01"].material = f"Taslan — nylon, {TRIMS['collar_outer']['name'].replace(' nylon taslan', '')}"
    g["C02"].material = f"Sherpa — {TRIMS['collar_inner']['name'].replace(' plain sherpa', '')}, plain"
    for code in ("Z01", "P04"): g[code].material = f"Taslan — nylon, {TW}"
    for code in ("BD1", "BD2", "BD3"): g[code].material = f"Binding — {TW} taslan, cross-cut"
    g["NT1"].material = f"Binding — {TW} taslan, straight grain"
    g["P02"].material = "Pocketing — tricot fleece 160 g, black"
    for code in PRINTED:
        g[code].material = SHERPA
    for code in ("F01", "F02"):
        g[code].note = "all-over print (P pages); pocket zip opening marked"
    g["B01"].note = "all-over print (P pages)"
    for code in ("S01", "S02"):
        g[code].note = "all-over print (P pages)"
    return g, mt
