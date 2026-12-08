"""PLACEHOLDER art for the cursed-flame print page (P1) until the real, human-edited flame file is uploaded.

It is the synthetic sample art of the print-page fixtures (tests/fixtures/print_page/make_sample_art.py: sun, ring,
mountains, band; no Haki design), redrawn at this decoration's size (28 x 32 cm at 305 dpi) with PLACEHOLDER stamped
across it, so nobody can take it for the flame. Replace art/ + sep/ with the real files (same names, or edit
cursed-flame.json) when the flame lands; then delete this script.

    python3 families/thermal/variants/print/cursed-flame/make_placeholder_art.py
"""
import importlib.util, os, random
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE)))))
_s = importlib.util.spec_from_file_location("make_sample_art", os.path.join(ROOT, "tests", "fixtures", "print_page", "make_sample_art.py"))
SA = importlib.util.module_from_spec(_s); _s.loader.exec_module(SA)

DPI = 305
W, H = round(28 / 2.54 * DPI), round(32 / 2.54 * DPI)          # the variant's width_cm x height_cm


def stamp(m, w, h):
    """PLACEHOLDER in the first ink (knocked out of the others), twice, so it shows in every preview"""
    font = ImageFont.load_default(size=int(w * 0.11))
    for y in (h * 0.06, h * 0.86):
        for n, mask in m.items():
            ImageDraw.Draw(mask).text((w / 2, y), "PLACEHOLDER", font=font, anchor="mt", fill=255 if n == "bone" else 0)


def main():
    os.makedirs(os.path.join(HERE, "art"), exist_ok=True); os.makedirs(os.path.join(HERE, "sep"), exist_ok=True)
    m = SA.masks(W, H); stamp(m, W, H)
    SA.compose(m, (W, H)).save(os.path.join(HERE, "art", "PLACEHOLDER_flame_final.png"), optimize=True)
    for i, n in enumerate(("bone", "rust", "sage"), 1):
        Image.eval(m[n], lambda v: 255 - v).convert("1").save(os.path.join(HERE, "sep", f"{i}_ink{i}_PLACEHOLDER.png"), optimize=True)
    ub = Image.new("L", (W, H), 0)
    for n in m: ub.paste(255, (0, 0), m[n])
    ub = ub.filter(ImageFilter.MinFilter(5))
    Image.eval(ub, lambda v: 255 - v).convert("1").save(os.path.join(HERE, "sep", "0_underbase_PLACEHOLDER.png"), optimize=True)
    w, h = 1024, int(1024 * H / W); mo = SA.masks(w, h); stamp(mo, w, h)
    ai = SA.compose(mo, (w, h)).filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(ai); random.seed(7)
    for _ in range(40):
        x, y = random.uniform(0, w), random.uniform(h * 0.15, h * 0.3); d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=SA.INKS["bone"] + (255,))
    ai.save(os.path.join(HERE, "art", "PLACEHOLDER_flame_ai_original.png"), optimize=True)


if __name__ == "__main__":
    main()
