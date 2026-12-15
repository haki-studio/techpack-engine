"""Package (Rev A): recompressed RFQ + internal pack PDFs, and the SUPPLIER zip (RFQ PDF, print/, pattern/, labels/,
README) — no internal json, no derivation sheets.  usage: python3 finish.py   (prints the zip path last)"""
import os, shutil, subprocess, glob, json
from pypdf import PdfWriter
import fleece_aop as FA

STYLE = FA.STYLE; REV = FA.rev_tag(); OUT = "out"

def shrink(src):
    dst = src.replace(".pdf", "_small.pdf"); w = PdfWriter(clone_from=src)
    for page in w.pages:
        for img in page.images:
            im = img.image
            if max(im.size) > 3000: im.thumbnail((3000, 3000))
            img.replace(im.convert("RGB"), quality=82)
    try: w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    except TypeError: w.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    w.write(dst); return dst

rfq = shrink(f"{OUT}/HAKI_{STYLE}_RFQ_{REV}.pdf"); internal = shrink(f"{OUT}/HAKI_{STYLE}_TECHPACK_{REV}.pdf")
PS = json.load(open(f"{OUT}/print/print_stats.json"))
pkg = f"{OUT}/pkg"; shutil.rmtree(pkg, ignore_errors=True)
for d in ("print", "pattern", "labels"): os.makedirs(f"{pkg}/{d}")
shutil.copy(rfq, f"{pkg}/HAKI_{STYLE}_RFQ_{REV}.pdf")
import labels as LB
shutil.copy(LB.MAIN, f"{pkg}/labels/")
import print_files as PF
for p in glob.glob(f"{OUT}/print/" + PF.ZIP_GLOB.format(style=STYLE)): shutil.copy(p, f"{pkg}/print/")
for p in glob.glob(f"{OUT}/pattern/{STYLE}_*"): shutil.copy(p, f"{pkg}/pattern/")
eng = bool(PS.get("gradient"))
open(f"{pkg}/README.txt", "w").write(f"""HAKI STUDIOS - {FA.NAME} ({STYLE}) - {FA.REV} - {FA.pack_date()} - REQUEST FOR QUOTATION

HAKI_{STYLE}_RFQ_{REV}.pdf   B1 brief, T1 cover, Q1 quote sheet, T2-T7 garment, P1-P2 print, F1-F3 factory requests + questions, Q2 open points

PRINT (all-over, body + sleeves; collar, bindings, tapes, facings plain {FA.TW})
  print/{PS['repeat_file']}   repeat tile {int(PS['repeat_mm'])} x {int(PS['repeat_mm'])} mm at {PS['dpi']} dpi, joins on all 4 sides
  print/{STYLE}_AOP_repeat_3x3_preview.png   3 x 3 repeat check
  print/{STYLE}_PREVIEW_<piece>_<size>.png   panel PREVIEWS, cut line + 12 mm bleed drawn on, 2 px/mm - NOT for printing{(chr(10) + "  print/" + STYLE + "_PRINT_<piece>_M_" + str(PS['dpi']) + "dpi.png   engineered panel PRINT files, " + str(PS['dpi']) + " dpi (tagged), artwork only, transparent outside the 12 mm bleed; size M for the strike-off + prototype, the size set follows approval") if eng else (chr(10) + "  roll print: print the repeat file continuously, cut the panels anywhere with the print upright")}
  Print clarity on high pile is limited: printed strike-off on the real sherpa before bulk (F1).

LABELS   labels/main-label-6.5x2cm-white.pdf = Haki Studios main label, 65 x 20 mm, 1:1 (T6); care label to follow
PATTERN  pattern/{STYLE}_pattern_<size>.dxf (AAMA layers, mm), _ALL-SIZES.dxf, _M_1to1_PLOT.pdf (check the 100 mm box)

Amber = proposed - please confirm. Fit sample in M before the size set - mandatory.
""")
z = f"{OUT}/HAKI_{STYLE}_{REV}_files.zip"
if os.path.exists(z): os.remove(z)
subprocess.run(f"cd {pkg} && zip -qr ../{os.path.basename(z)} .", shell=True, check=True)
for p in (rfq, internal): print(p, round(os.path.getsize(p) / 1e6, 1), "MB")
print("PACK ZIP:", os.path.abspath(z), round(os.path.getsize(z) / 1e6, 1), "MB")
