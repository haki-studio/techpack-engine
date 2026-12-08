"""Writes the SAMPLE art for the print-page fixture (synthetic shapes, no real Haki design — public repo).
    python3 tests/fixtures/print_page/make_sample_art.py
final = 3100 x 2620 px (26 x 22 cm at ~303 dpi); separations are 1-bit, black = ink; the final is rebuilt from them, so
the stacked preview on page P1 must match it. The 'AI original' is a smaller, rougher take of the same idea."""
import math, os, random
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 3100, 2620
INKS = {"bone": (237, 230, 214), "rust": (181, 83, 47), "sage": (142, 155, 122)}


def masks(w, h):
    k = w / W
    m = {n: Image.new("L", (w, h), 0) for n in ("bone", "rust", "sage")}
    cx, cy, R = w / 2, h * 0.46, 1050 * k
    # rust sun: halftone dots, solid at the bottom, fading to nothing at the top (no hard edge)
    d = ImageDraw.Draw(m["rust"]); step = 46 * k                     # ~ 40 LPI at 26 cm wide
    for gy in range(int((cy - R) / step), int((cy + R) / step) + 1):
        for gx in range(int((cx - R) / step), int((cx + R) / step) + 1):
            x, y = gx * step + (step / 2 if gy % 2 else 0), gy * step
            if (x - cx) ** 2 + (y - cy) ** 2 > (R * 0.82) ** 2: continue
            cover = min(1.0, max(0.0, (y - (cy - R * 0.8)) / (R * 1.3)))
            r = step * 0.62 * math.sqrt(cover)
            if r > 1: d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    # bone ring + mountains
    d = ImageDraw.Draw(m["bone"])
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=255, width=int(70 * k))
    d.polygon([(cx - R * 0.95, cy + R * 0.32), (cx - R * 0.35, cy - R * 0.38), (cx + R * 0.05, cy + R * 0.1),
               (cx + R * 0.4, cy - R * 0.2), (cx + R * 0.95, cy + R * 0.32)], fill=255)
    # sage band (knocked out of the bone)
    d = ImageDraw.Draw(m["sage"])
    d.rectangle([cx - R * 1.25, cy + R * 0.42, cx + R * 1.25, cy + R * 0.62], fill=255)
    d.rectangle([cx - R * 0.9, cy + R * 0.72, cx + R * 0.9, cy + R * 0.8], fill=255)
    m["bone"].paste(0, (0, 0), m["sage"])
    m["rust"].paste(0, (0, 0), m["bone"]); m["rust"].paste(0, (0, 0), m["sage"])
    return m


def compose(m, size):
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    for n in ("bone", "rust", "sage"):
        out.paste(INKS[n] + (255,), (0, 0), m[n])
    return out


def main():
    os.makedirs(os.path.join(HERE, "art"), exist_ok=True); os.makedirs(os.path.join(HERE, "sep"), exist_ok=True)
    m = masks(W, H)
    compose(m, (W, H)).save(os.path.join(HERE, "art", "sample_final.png"), optimize=True)
    for i, n in enumerate(("bone", "rust", "sage"), 1):
        Image.eval(m[n], lambda v: 255 - v).convert("1").save(os.path.join(HERE, "sep", f"{i}_{n}.png"), optimize=True)
    ub = Image.new("L", (W, H), 0)
    for n in m: ub.paste(255, (0, 0), m[n])
    ub = ub.filter(ImageFilter.MinFilter(5))                           # choked under the colours
    Image.eval(ub, lambda v: 255 - v).convert("1").save(os.path.join(HERE, "sep", "0_underbase.png"), optimize=True)
    # 'AI original': 1024 px, soft gradient instead of dots, a stray extra shape the human edit removed
    w, h = 1024, int(1024 * H / W); mo = masks(w, h)
    ai = compose(mo, (w, h)).filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(ai); random.seed(7)
    for _ in range(40):
        x, y = random.uniform(0, w), random.uniform(0, h * 0.3); d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=INKS["bone"] + (255,))
    ai.save(os.path.join(HERE, "art", "sample_ai_original.png"), optimize=True)


if __name__ == "__main__":
    main()
