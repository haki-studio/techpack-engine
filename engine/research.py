"""Research mode: a tech pack for a product we ALREADY sell, from what we already hold — no founder input.

Sources (all read-only, no key): the public storefront product JSON (https://<store>/products/<handle>.json: title,
description, tags, options/sizes, photos), plus any local source files the caller passes (a PLM export of the
product's files / sample rounds / notes as JSON, staff notes as .md / .txt).

What it produces (scripts/intake.py research ...):
  inbox/<slug>/research.json     every fact with its source; status "stated" (a source says it) or "proposed"
  inbox/<slug>/open_questions.md the list for PLM /techpack-review
  inbox/<slug>/photo_*.jpg       the storefront photos (photo_00 = the flat-lay the numbers are measured on)
  inbox/<slug>/research_sheet.pdf + research_pages/RS*.png   sources, facts, photo measurements, open questions
  families/<family>/variants/<slug>.yaml  when the garment has a family (tee, thermal): a variant the family
                                 engine builds at once (scripts/family_build.py) — every photo-derived number amber
A garment with no family yet (hoodie, jacket, pants ...) gets the brief + sheet only; the builder session builds it.

Rule (CLAUDE.md, LESSONS): anything not given by a source is PROPOSED and printed amber "[proposed — confirm]".
Every number measured from a photo is PROPOSED, always — a photo is not a measurement.
No Anthropic API is called anywhere in this module.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import urllib.request
from urllib.parse import urlparse

STORE = os.environ.get("HAKI_STORE", "haki-studios.com")
UA = {"User-Agent": "Mozilla/5.0 (techpack-engine research)"}
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "[proposed — confirm]"

# product-type / title word -> engine garment; family = families/<family>/ exists for it
GARMENTS = [(r"\b(t-?shirt|tee)s?\b", "tee"), (r"\bthermal|waffle\b", "thermal"), (r"\bhood(ie|ed)\b", "hoodie"),
            (r"\b(crewneck|sweatshirt|fleece)\b", "sweatshirt"), (r"\b(jacket|coat|bomber)\b", "jacket"),
            (r"\b(jeans?|pants|trousers|trackpants|jorts|shorts)\b", "pants"), (r"\b(shirt|workshirt)\b", "shirt"),
            (r"\b(cap|hat|beanie|snapback|trucker|bucket|visor)\b", "cap")]
FAMILY_OF = {"tee": "tee", "thermal": "thermal"}       # garments the family engine builds without a model
SUPPLIER_TAGS = {"mandy": "Mandy Luo (Jiangxi Shengnan Garment Co., Ltd)", "linsunny": "Lin Sunny"}


class ResearchError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ sources
def handle_of(ref: str) -> str:
    """a handle, or a storefront URL (https://<store>/products/<handle>[...]) -> the handle"""
    ref = ref.strip()
    if "/" in ref:
        path = urlparse(ref).path if "://" in ref else ref
        m = re.search(r"/products/([a-z0-9][a-z0-9-]*)", path)
        if not m: raise ResearchError(f"not a product link: {ref}")
        return m.group(1)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,120}", ref): raise ResearchError(f"bad product handle: {ref!r}")
    return ref


HOST_RX = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
IMAGE_HOSTS = ("cdn.shopify.com",)                     # + the store host itself (download())


def check_store(store: str) -> str:
    """HAKI_STORE / store= must be a bare hostname (no scheme, path, port, user or IP): it goes into every URL we fetch"""
    if not isinstance(store, str) or not HOST_RX.fullmatch(store.lower()):
        raise ResearchError(f"HAKI_STORE is not a hostname: {store!r}")
    return store.lower()


def fetch_product(handle: str, store: str = STORE, opener=urllib.request.urlopen) -> dict:
    """the public storefront JSON of one product (no key; the same data every shopper's browser gets)"""
    url = f"https://{check_store(store)}/products/{handle}.json"
    with opener(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.load(r)["product"]


def download(url: str, dest: str, width: int = 1500, opener=urllib.request.urlopen, store: str = STORE) -> str:
    """a storefront photo -> dest. https only, and only from cdn.shopify.com or the store host (the product JSON is
    outside data: a src pointing anywhere else is refused, never fetched)."""
    u = url.split("?")[0] + f"?width={width}"
    p = urlparse(u)
    if p.scheme != "https": raise ResearchError(f"refusing a non-https image link: {url}")
    if p.netloc.lower() != (p.hostname or "") or p.hostname not in (*IMAGE_HOSTS, check_store(store)):
        raise ResearchError(f"refusing an image link off cdn.shopify.com / {store}: {url}")
    with opener(urllib.request.Request(u, headers=UA), timeout=60) as r, open(dest, "wb") as fh:
        fh.write(r.read())
    return dest


def text_lines(body_html: str) -> list[str]:
    t = re.sub(r"<\s*(br|/li|/p|/div|/h\d)[^>]*>", "\n", body_html or "", flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return [re.sub(r"\s+", " ", x).strip(" -••") for x in t.split("\n") if x.strip(" -••\xa0")]


# ------------------------------------------------------------------------------------------------ facts
def fact(key, label, value, source, status="stated", note=None):
    return {"key": key, "label": label, "value": value, "source": source, "status": status, **({"note": note} if note else {})}


def garment_of(product: dict) -> str | None:
    hay = f"{product.get('product_type', '')} {product.get('title', '')}".lower()
    for rx, g in GARMENTS:
        if re.search(rx, hay): return g
    return None


def colour_of(product: dict, lines: list[str]) -> str | None:
    m = re.search(r"\(([^)]+)\)\s*$", product.get("title", ""))
    if m: return m.group(1).strip()
    for ln in lines:                       # "Powder Blue w/ White Stitching"
        m = re.match(r"^([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?)\s+(?:w/|with)\s", ln)
        if m: return m.group(1)
    return None


def parse_facts(product: dict) -> list[dict]:
    """facts the storefront STATES (title, description bullets, sizes, tags). Customer copy, not a factory spec:
    stated = 'a source says it', still to be confirmed against the factory where the pack says so."""
    src = f"storefront /products/{product.get('handle')} (description)"
    lines = text_lines(product.get("body_html", ""))
    out = [fact("title", "Product", re.sub(r"^\[[^\]]+\]\s*", "", product.get("title", "")).strip(), "storefront title")]
    g = garment_of(product)
    out.append(fact("garment", "Garment", g or "unknown", "storefront product type + title", "stated" if g else "proposed"))
    c = colour_of(product, lines)
    if c: out.append(fact("colour", "Body colour", c, "storefront title / description"))
    for ln in lines:
        low = ln.lower()
        if m := re.search(r"(\d{3})\s*gsm", low): out.append(fact("gsm", "Fabric weight", f"{m.group(1)} gsm", src))
        if m := re.search(r"(\d{2,3})\s*%\s*([a-z ]+?)(?:\s+fabric|\s*\(|,|$)", low):
            comp = f"{m.group(1)}% {m.group(2).strip()}"
            out.append(fact("composition", "Fabric", comp, src))
        if "french terry" in low: out.append(fact("knit", "Knit", "French terry", src))
        elif "jersey" in low: out.append(fact("knit", "Knit", "single jersey", src))
        if any(w in low for w in ("fit", "true to size", "oversized", "cropped")):
            out.append(fact("fit", "Fit", ln, src))
        if "garment-dyed" in low or "garment dyed" in low: out.append(fact("dye", "Dye", "garment-dyed", src))
        if "preshrunk" in low or "pre-shrunk" in low: out.append(fact("shrink", "Shrinkage", "preshrunk", src))
        if m := re.search(r"\b(dtg|dtf|screen|puff|water-based)\b[^.]*print", low):
            meth = {"dtg": "dtg", "dtf": "dtf", "screen": "screen", "puff": "puff_print", "water-based": None}[m.group(1)]
            if meth: out.append(fact("method", "Decoration method", meth, src))
            if "water-based" in low: out.append(fact("ink", "Ink", "water-based", src))
        elif re.search(r"\bprint\b", low) and "water-based" in low:
            out.append(fact("ink", "Ink", "water-based", src))
        if m := re.search(r"([\d,]{4,})\s*stitch(?:es)?\s*embroidery", low):
            out.append(fact("method", "Decoration method", "embroidery", src))
            out.append(fact("stitches", "Stitch count (all embroidery)", int(m.group(1).replace(",", "")), src))
        elif "embroider" in low:
            out.append(fact("method", "Decoration method", "embroidery", src))
        if m := re.search(r"w(?:/|ith)\s+([a-z ]+?)\s+stitching", low):
            out.append(fact("thread", "Thread colour", m.group(1).strip(), src))
    sizes = [v for o in product.get("options", []) if o.get("name", "").lower() in ("size", "sizes") for v in o.get("values", [])]
    if sizes: out.append(fact("sizes", "Sizes sold", sizes, "storefront variants"))
    tags = product.get("tags") or []
    if isinstance(tags, str): tags = tags.split(",")          # products/<handle>.json gives "a, b"; products.json a list
    tags = [t.strip().lower() for t in tags]
    for t, who in SUPPLIER_TAGS.items():
        if t in tags: out.append(fact("factory", "Factory", who, f"storefront tag '{t}'"))
    seen, uniq = set(), []
    for f_ in out:                         # first statement of a key wins; a later different one is kept as a conflict
        k = (f_["key"], json.dumps(f_["value"]))
        if k not in seen: seen.add(k); uniq.append(f_)
    return uniq


# PLM / staff free text can hold supplier money, PO numbers and order quantities. This repo is PUBLIC, so any line that
# looks like one is dropped before it reaches research.json, the brief, the sheet or a question (review of PR #76).
MONEY_RX = re.compile(r"[$¥€£]|\b(?:usd|rmb|cny|hkd|eur|gbp|prices?|priced|pricing|costs?|costing|quotes?|quoted|quotation|"
                      r"po|p\.o\.|invoices?|deposit|moq|pcs)\b|/\s*(?:pc|pcs|piece|unit)\b|\bper\s+(?:unit|piece|pc)\b|"
                      r"\b\d[\d,]*\s*(?:units|pieces)\b", re.I)
REDACTED = "[line withheld: money / PO / quantity — see PLM]"


def redact(text) -> str:
    """drop every line of PLM / staff free text that names money, a PO or an order quantity (see MONEY_RX)"""
    return "\n".join(REDACTED if MONEY_RX.search(ln) else ln for ln in str(text or "").splitlines())


def load_sources(paths: list[str]) -> tuple[list[dict], list[dict]]:
    """caller-given local sources -> (facts, listing). JSON = a PLM export: {"product": {...}, "files": [...],
    "samples": [...], "sample_notes": [...]} (any key may be missing); .md/.txt = staff notes (quoted, not parsed).
    Every free-text field goes through redact() first: nothing money / PO / quantity shaped leaves this function."""
    facts, listing = [], []
    for p in paths:
        name = os.path.basename(p)
        if p.lower().endswith(".json"):
            d = json.load(open(p))
            pr = d.get("product") or {}
            if pr.get("maker"): facts.append(fact("factory", "Factory", redact(pr["maker"]), f"PLM product ({name})"))
            for f_ in d.get("files") or []:
                f_ = {**f_, "description": redact(f_.get("description")), "display_name": redact(f_.get("display_name"))}
                desc = f_.get("description") or ""
                m = re.search(r'a comment on "([^"]+)"', desc)
                listing.append({"kind": "PLM file", "name": f_.get("display_name"),
                                "what": (f"attached to the comment \"{m.group(1)}\"" if m else desc)[:160], "source": name,
                                **({"feedback": m.group(1)} if m and "Subitems" in desc else {})})
            for s in d.get("samples") or []:
                s = {**s, **{k: redact(s.get(k)) or None for k in ("name", "materials", "construction_notes", "outcome_notes")}}
                listing.append({"kind": "PLM sample", "name": f"Sample {s.get('sample_number')}: {s.get('name') or ''}".strip(),
                                "what": "; ".join(x for x in (s.get("materials"), s.get("construction_notes"), s.get("outcome_notes")) if x)[:200],
                                "source": name})
                if s.get("materials") and s["materials"] != REDACTED: facts.append(fact("sample_materials", "Sample materials", s["materials"], f"PLM sample {s.get('sample_number')}"))
            for n in d.get("sample_notes") or []:
                listing.append({"kind": "PLM sample note", "name": n.get("category") or "note", "what": redact(n.get("note"))[:200], "source": name})
            for ln in redact(pr.get("notes")).splitlines():
                if ln.strip() and "over-broad UPDATE" not in ln:
                    listing.append({"kind": "PLM product note", "name": "note", "what": ln.strip()[:200], "source": name})
        else:
            txt = redact(open(p, encoding="utf-8", errors="replace").read().strip())
            listing.append({"kind": "staff notes", "name": name, "what": txt[:400], "source": name})
    return facts, listing


# ------------------------------------------------------------------------------------------------ photo
def _np():
    import numpy as np
    from scipy import ndimage
    return np, ndimage


def measure_flatlay(path: str) -> dict:
    """Measure a FRONT flat-lay on a plain light background (the storefront's first photo).
    Returns pixel geometry + every decoration box as fractions of the body width; numbers are photo-derived, so the
    caller marks every cm value PROPOSED. Raises ResearchError when the photo is not a usable flat-lay."""
    np, ndimage = _np()
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if max(im.size) > 1200: im.thumbnail((1200, 1200))
    a = np.asarray(im).astype(np.int16); H, W, _ = a.shape
    corners = np.concatenate([a[:8, :8].reshape(-1, 3), a[:8, -8:].reshape(-1, 3), a[-8:, :8].reshape(-1, 3), a[-8:, -8:].reshape(-1, 3)])
    bg = np.median(corners, 0)
    if bg.mean() < 200 or corners.std(0).max() > 8:
        raise ResearchError(f"{os.path.basename(path)}: not a flat-lay on a plain light background (corners {bg.astype(int).tolist()})")
    dist_bg = np.abs(a - bg).sum(2)
    mask = ndimage.binary_opening(dist_bg > 9, iterations=2)
    mask = ndimage.binary_fill_holes(ndimage.binary_closing(mask, iterations=3))
    lab, n = ndimage.label(mask)
    if not n: raise ResearchError(f"{os.path.basename(path)}: no garment found")
    sizes = ndimage.sum(mask, lab, range(1, n + 1)); g = lab == (1 + int(np.argmax(sizes)))
    ys, xs = np.where(g); top, bot, left, right = ys.min(), ys.max(), xs.min(), xs.max()
    gh = bot - top
    if gh < H * 0.3: raise ResearchError(f"{os.path.basename(path)}: garment too small in frame")
    cx = int(np.median(xs))
    # torso width per row = the run of garment pixels that contains the centre column
    def run(y):
        row = g[y]
        if not row[cx]: return 0, cx, cx
        l = cx
        while l > 0 and row[l - 1]: l -= 1
        r = cx
        while r < W - 1 and row[r + 1]: r += 1
        return r - l + 1, l, r
    widths = np.array([run(y)[0] for y in range(top, bot + 1)])
    full = widths.max()
    # underarm = first row (below the widest one) where the run falls under 80 % of the widest; sleeves end there
    ymax = int(np.argmax(widths)); arm = None
    for k in range(ymax, len(widths)):
        if widths[k] < 0.8 * full: arm = k; break
    if arm is not None and arm < 0.75 * gh:
        band = widths[arm + int(0.05 * gh): int(0.92 * gh)]
        body_w = float(np.median(band)); torso = "separate"          # sleeves stand out (tee on a flat-lay)
    else:
        body_w = float(np.median(widths[int(0.55 * gh): int(0.85 * gh)])); torso = "with-sleeves"   # arms down beside
        arm = None
    body_px = a[g & (dist_bg > 9)]
    body = np.median(body_px, 0)
    # decorations: pixels that stand out from their NEIGHBOURHOOD (a blurred copy), not just from the body colour —
    # fabric folds and shadows change slowly and follow the blur; print / embroidery edges do not. Grouped by a dilation.
    sig = max(4.0, 0.02 * body_w)
    blur = np.stack([ndimage.gaussian_filter(a[..., c].astype(float), sig) for c in range(3)], 2)
    local = np.abs(a - blur).sum(2)
    dist_body = np.abs(a - body).sum(2)
    inner = ndimage.binary_erosion(g, iterations=max(3, int(0.012 * W)))
    # a fold or shadow only DARKENS the fabric a little and keeps its hue; print / embroidery / thread does neither
    lum, blum = a.mean(2), float(body.mean())
    chroma = np.abs(a / (a.sum(2, keepdims=True) + 1) - body / (body.sum() + 1)).sum(2) * 1000
    shadow = (lum - blum > -70) & (lum - blum < 8) & (chroma < 60) & (local < 110)
    deco = inner & (local > 45) & (dist_body > 40) & ~shadow
    sl_, ns_ = ndimage.label(deco)                                  # drop specks; no opening: it erases thin embroidery strokes
    if ns_:
        keep = np.asarray(ndimage.sum(deco, sl_, range(1, ns_ + 1))) >= 6
        deco = keep[np.maximum(sl_ - 1, 0)] & deco
    grp = ndimage.binary_dilation(deco, iterations=max(4, int(0.03 * body_w)))
    dl, dn = ndimage.label(grp); boxes = []; labels = []
    for i, sl in enumerate(ndimage.find_objects(dl), 1):
        sub = deco[sl] & (dl[sl] == i); px = int(sub.sum())
        if px < 0.0004 * g.sum() or px < 0.04 * (sl[0].stop - sl[0].start) * (sl[1].stop - sl[1].start):
            continue                                                # specks; sparse = fold texture, not a design
        yy, xx = np.where(sub); y0, y1 = sl[0].start + yy.min(), sl[0].start + yy.max()
        x0, x1 = sl[1].start + xx.min(), sl[1].start + xx.max()
        cols = a[sl][sub]
        dl_, ch_, lo_ = (lum[sl] - blum)[sub], chroma[sl][sub], local[sl][sub]
        shade = float(((dl_ < 0) & (dl_ > -150) & (ch_ < 45)).mean())
        if shade > 0.6 and float(np.median(lo_)) < 90:
            continue                                                # a soft, same-hue darkening: a hood / fold shadow
        b = {"px": [int(x0), int(y0), int(x1), int(y1)], "ink_px": px,
             "w_frac": (x1 - x0 + 1) / body_w, "h_frac": (y1 - y0 + 1) / body_w,
             "cx_frac": ((x0 + x1) / 2 - cx) / body_w, "top_frac": (y0 - top) / body_w,
             "colours": dominant_colours(cols)}
        # inside the neck opening (top of the garment, centred): the brand neck label, not a decoration
        if (y0 - top) < 0.12 * gh and abs((x0 + x1) / 2 - cx) < 0.12 * body_w:
            # starts at the neck opening, centred: the brand neck label (tee) or the hood's inside + label (hoodie).
            # Kept as a grey "check" box, never as a decoration (a real front print starts well below the neck).
            b["kind"] = "neck label" if (x1 - x0) < 0.3 * body_w else "neck / hood area (shading + label)"
            labels.append(b); continue
        if (bot - y1) < 0.06 * gh and (x1 - x0) < 0.06 * body_w and (y1 - y0) < 0.06 * body_w:
            b["kind"] = "hem tag"; labels.append(b); continue           # small woven flag at the hem: a trim
        boxes.append(b)
    boxes.sort(key=lambda b: -b["ink_px"])
    return {"file": os.path.basename(path), "size_px": [W, H], "bg": [int(v) for v in bg], "garment_px": [int(left), int(top), int(right), int(bot)],
            "centre_x": cx, "body_width_px": body_w, "underarm_px": None if arm is None else int(top + arm), "torso": torso,
            "body_rgb": [int(v) for v in body], "body_hex": "#%02X%02X%02X" % tuple(int(v) for v in body), "decorations": boxes,
            "neck_labels": labels}


def dominant_colours(px, k: int = 4) -> list[str]:
    """up to k dominant colours (coarse 32-level bins, most common first) as hex"""
    np, _ = _np()
    q = (np.asarray(px) // 32) * 32 + 16
    keys, counts = np.unique(q.reshape(-1, 3), axis=0, return_counts=True)
    order = np.argsort(-counts)[:k]
    tot = counts.sum()
    return ["#%02X%02X%02X" % tuple(int(v) for v in keys[i]) for i in order if counts[i] > 0.05 * tot]


def placement_cm(m: dict, box: dict, body_width_cm: float) -> dict:
    """a photo box -> variant placement (cm), scaled by the body width at chest. view = front; + = wearer's left =
    viewer's right on a front view (engine coords). Top is from the HPS line (garment top in the photo)."""
    r = lambda x: round(x * body_width_cm * 2) / 2                  # nearest 0.5 cm: the photo is no finer than that
    return {"width_cm": r(box["w_frac"]), "height_cm": r(box["h_frac"]), "centre_from_cf_cm": r(box["cx_frac"]),
            "top_below_hps_cm": r(box["top_frac"])}


# ------------------------------------------------------------------------------------------------ assemble
def family_chest_cm(family: str, size: str = "M") -> float | None:
    """flat chest width (cm) of a family block at a size, read from its chart (never typed)"""
    import sys
    sys.path.insert(0, os.path.join(REPO, "engine"))
    import yaml
    from family.spec import Fraction as _F  # noqa: F401  (import check: the engine is on the path)
    fy = yaml.safe_load(open(os.path.join(REPO, "families", family, "family.yaml")))
    ch = fy["pom_chart"]["base"]; poms = ch["poms"]
    b = poms.get("B")
    if not b: return None
    sizes = ch["sizes"]; v = b["values"][sizes.index(size)] if size in sizes else b["values"][len(sizes) // 2]
    from fractions import Fraction
    inch = float(sum(Fraction(p) for p in str(v).split()))
    deltas = ch.get("deltas") or fy["pom_chart"].get("deltas") or []
    for d in deltas if isinstance(deltas, list) else []:
        if d.get("pom") == "B" and d.get("unit") == "cm" and "by" in d: inch += d["by"] / 2.54
    half = b.get("half"); half = half.get("proposed", True) if isinstance(half, dict) else half
    cm = inch * 2.54
    return cm if half else cm / 2


def slugify(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")[:60]


def research(ref: str, root: str, sources: list[str] | None = None, store: str = STORE, slug: str | None = None,
             product: dict | None = None, opener=urllib.request.urlopen, now=None) -> dict:
    """the whole research pass for one product -> the research record (also written to inbox/<slug>/research.json)"""
    t0 = dt.datetime.now(dt.timezone.utc)
    handle = handle_of(ref) if product is None else product.get("handle")
    product = product or fetch_product(handle, store, opener)
    facts = parse_facts(product)
    title = next(f["value"] for f in facts if f["key"] == "title")
    slug = slug or slugify(title)
    inbox = os.path.join(root, "inbox", slug); os.makedirs(inbox, exist_ok=True)
    src_facts, listing = load_sources(sources or [])
    facts += src_facts
    photos = []
    for i, im in enumerate(product.get("images", [])[:12]):
        dest = os.path.join(inbox, f"photo_{i:02d}.jpg")
        if not os.path.exists(dest): download(im["src"], dest, opener=opener, store=store)
        photos.append({"file": os.path.basename(dest), "src": im["src"].split("?")[0], "w": im.get("width"), "h": im.get("height")})
    g = next((f["value"] for f in facts if f["key"] == "garment"), None)
    family = FAMILY_OF.get(g)
    questions, flat = [], None
    if photos:
        try:
            flat = measure_flatlay(os.path.join(inbox, photos[0]["file"]))
        except ResearchError as e:
            questions.append(f"No usable front flat-lay photo ({e}); placements could not be measured — send a flat-lay or the art file with sizes.")
    chest = family_chest_cm(family) if family else None
    scale_note = None
    if flat:
        if chest:
            scale_note = f"photo scaled by the {family} family chest at size M ({chest:.1f} cm flat), assuming the photo shows a size M"
        else:
            chest = 60.0
            scale_note = "no family chart for this garment: photo scaled by an ASSUMED 60 cm flat body width (boxy size M); every cm value is a rough guide until the fit chart is in"
        for k, b in enumerate(flat["decorations"]):
            b["cm"] = placement_cm(flat, b, chest)
        facts.append(fact("body_hex", "Body colour (photo)", flat["body_hex"], f"photo {flat['file']} (median of the body)", "proposed",
                          "screen colour from a product photo: confirm against the physical standard / Pantone"))
    # conflicts: two different stated values for one key
    by = {}
    for f_ in facts: by.setdefault(f_["key"], []).append(f_)
    for k, fs in by.items():
        vals = sorted({json.dumps(f_["value"]).lower().strip('"') for f_ in fs if f_["status"] == "stated"}, key=len)
        clash = any(not any(v in w for w in vals[i + 1:]) for i, v in enumerate(vals[:-1]))   # "mandy luo" ⊂ "mandy luo (…)" agrees
        if clash and k not in ("fit",):
            questions.append(f"Sources disagree on {fs[0]['label'].lower()}: " + "; ".join(f"{f_['value']} ({f_['source']})" for f_ in fs) + " — which is right?")
    for fb in dict.fromkeys(x["feedback"] for x in listing if x.get("feedback")):
        questions.append(f"Earlier sample feedback on record: \"{fb}\" — was it carried into bulk? Put the corrected value in this pack.")
    if family:
        questions += family_checks(family, by)
    questions += standard_questions(g, by, flat, photos)
    rec = {"slug": slug, "mode": "research", "handle": handle, "store": store, "product_url": f"https://{store}/products/{handle}",
           "garment": g, "family": family, "facts": facts, "sources": listing, "photos": photos, "flatlay": flat,
           "scale_note": scale_note, "open_questions": questions,
           "created": (now or t0).isoformat(timespec="seconds"), "api_cost_usd": 0.0}
    rec["elapsed_s"] = round((dt.datetime.now(dt.timezone.utc) - t0).total_seconds(), 1)
    json.dump(rec, open(os.path.join(inbox, "research.json"), "w"), indent=1, default=str)
    open(os.path.join(inbox, "open_questions.md"), "w").write(
        f"# Open questions — {title} (research mode)\n\nFor PLM /techpack-review. Every photo-derived number in the pack is amber {TAG}.\n\n"
        + "\n".join(f"- [ ] {q}" for q in questions) + "\n")
    return rec


def family_checks(family: str, by: dict) -> list[str]:
    """storefront facts vs the family block: a disagreement is a question, never a silent override"""
    import yaml
    fy = yaml.safe_load(open(os.path.join(REPO, "families", family, "family.yaml")))
    fab = json.dumps(fy.get("fabric") or fy.get("blank") or {}).lower()
    out = []
    for f_ in by.get("gsm", []):
        n = re.match(r"\d+", f_["value"]).group(0)
        if n not in fab: out.append(f"The storefront says {f_['value']}; the {family} family blank does not: which weight is this product made in?")
    for f_ in by.get("composition", []):
        if f_["value"].split("%")[0] not in fab: out.append(f"The storefront says {f_['value']}; check the {family} family fabric matches.")
    return out


def standard_questions(g, by, flat, photos) -> list[str]:
    q = []
    if "method" not in by: q.append("Decoration method is not stated anywhere (screen / DTG / DTF / embroidery?) — confirm.")
    if "factory" not in by: q.append("No factory recorded for this product — who makes it?")
    q.append("Placement and size of every decoration were measured from a product photo (assumed size M): confirm against the production art file or a sample.")
    if flat and len(flat["decorations"]) == 0:
        q.append("No decoration found on the front flat-lay: is the design on the back / sleeve only? Send a back flat-lay.")
    if photos and len(photos) > 1:
        q.append(f"{len(photos) - 1} more storefront photos show the garment worn / in detail: check them for decorations not on the front flat-lay (back, sleeve, hem).")
    st = next((f_["value"] for f_ in by.get("stitches", [])), None)
    if st and flat:
        area = sum(b["cm"]["width_cm"] * b["cm"]["height_cm"] for b in flat["decorations"])
        if st > 20000 and area < 150:
            q.append(f"The storefront states {st:,} stitches of embroidery, but the front flat-lay shows only {area:.0f} cm² of it: "
                     f"the main embroidery is elsewhere (back / hem / sleeve — see the other photos). Send its art file, position and size.")
    if g == "hoodie":
        q.append("On a hoodie flat-lay the garment top is the hood peak, not the HPS: every 'below HPS' value on this sheet is measured from the hood peak — re-measure from the HPS.")
    q.append("Send the production art file (vector or 300 dpi at print size) — the pack carries a photo crop only.")
    return q


# ------------------------------------------------------------------------------------------------ variant
def colour_name(rgb) -> str:
    """a coarse name for a photographed body colour (white / black / grey / heather); anything else stays 'as photo'.
    Always written PROPOSED by the caller: a product photo is not a colour standard."""
    if not rgb: return "as photo"
    r, g, b = rgb; lum = (r + g + b) / 3; spread = max(rgb) - min(rgb)
    if spread > 25: return "as photo"
    if lum > 205: return "White"
    if lum < 55: return "Black"
    return "Grey"
def write_variant(rec: dict, root: str, out_dir: str | None = None) -> str | None:
    """a family variant yaml from the research record (family garments only). Photo crops of each decoration go next
    to it (art/<slug>_d<n>.jpg) so the D pages show the real art. Returns the yaml path, or None (no family)."""
    import yaml
    from PIL import Image
    fam = rec.get("family")
    if not fam: return None
    vdir = out_dir or os.path.join(root, "families", fam, "variants")
    os.makedirs(os.path.join(vdir, "art"), exist_ok=True)
    F = {f_["key"]: f_ for f_ in rec["facts"]}
    flat = rec.get("flatlay") or {}
    title = F["title"]["value"]
    method_f = F.get("method")
    decos = []
    for k, b in enumerate(flat.get("decorations") or [], 1):
        cm = b["cm"]
        art = f"art/{rec['slug']}_d{k}.jpg"
        x0, y0, x1, y1 = b["px"]; pad = 6
        src = os.path.join(root, "inbox", rec["slug"], flat["file"])
        im = Image.open(src).convert("RGB"); sx = im.size[0] / flat["size_px"][0]
        im.crop((max(0, (x0 - pad) * sx), max(0, (y0 - pad) * sx), (x1 + pad) * sx, (y1 + pad) * sx)).save(os.path.join(vdir, art), quality=88)
        P = lambda v, note=None: {"proposed": v, **({"note": note} if note else {})}
        meth = method_f["value"] if method_f else None
        decos.append({
            "name": f"Front design {k}" if len(flat["decorations"]) > 1 else "Front design",
            "method": ({"value": meth, "source": method_f["source"]} if meth else P("screen", "method not stated by any source")),
            "view": "front",
            "centre_from_cf_cm": P(cm["centre_from_cf_cm"], "measured from the storefront flat-lay photo"),
            "top_below_hps_cm": P(cm["top_below_hps_cm"], "measured from the storefront flat-lay photo (garment top = HPS line)"),
            "width_cm": P(cm["width_cm"], f"measured from the storefront flat-lay photo; {rec['scale_note']}"),
            "height_cm": P(cm["height_cm"], "measured from the storefront flat-lay photo"),
            "artwork": {"file": art, "label": f"PHOTO CROP from the storefront flat-lay ({flat['file']}), not the production art file — send the art file with this pack"},
            "colours": [{"name": f"Colour {i + 1} (photo {hx})", "pantone": P("match to the production art file")} for i, hx in enumerate(b["colours"])],
            "notes": [f"Research mode: placement + size read from a product photo at an assumed size M ({rec['product_url']})."]
                     + ([f"Ink: {F['ink']['value']} ({F['ink']['source']})."] if "ink" in F else []),
        })
    body_name = F.get("colour", {}).get("value") or colour_name(flat.get("body_rgb"))
    hexv = "#FFFFFF" if body_name == "White" else flat.get("body_hex", "#FFFFFF")   # a white tee photographs grey-ish
    v = {"slug": rec["slug"], "name": title, "style": {"proposed": "HAKI-" + fam.upper() + "-" + rec["slug"].upper()[:24]},
         "rev": "Rev A", "date": dt.date.today().strftime("%-d %b %Y"),
         "body": {"colour": ({"value": body_name, "source": F["colour"]["source"]} if "colour" in F else {"proposed": body_name}),
                  "hex": hexv,
                  "pantone": {"proposed": "match to the current bulk", "note": f"photo colour {flat.get('body_hex')} is a screen guide only"},
                  "wash": ({"value": "garment-dyed", "source": F["dye"]["source"]} if "dye" in F else {"proposed": "as the family blank"})},
         "decorations": decos,
         "revisions": [{"rev": "Rev A", "date": dt.date.today().strftime("%-d %b %Y"),
                        "change": f"Research-mode pack for a product we already sell (storefront {rec['handle']}); every photo-derived number is proposed."}]}
    path = os.path.join(vdir, f"{rec['slug']}.yaml")
    with open(path, "w") as fh:
        fh.write(f"# {title.upper()} — RESEARCH-MODE variant of the {fam} family (engine/research.py). Built from the storefront\n"
                 f"# ({rec['product_url']}) and the sources in inbox/{rec['slug']}/research.json, with no founder input.\n"
                 f"# Every number measured from a photo is {{proposed: ...}} -> amber {TAG} until a person confirms it.\n")
        yaml.safe_dump(v, fh, sort_keys=False, allow_unicode=True, width=140)
    return path


# ------------------------------------------------------------------------------------------------ research sheet
AMBER, INKC, MUTE, GRN, LINE = (196, 120, 0), (20, 20, 20), (110, 110, 110), (20, 120, 60), (210, 210, 210)
PW, PH, M = 2339, 1654, 90                                      # A4 landscape at 200 dpi


def _font(sz, bold=False):
    from PIL import ImageFont
    for p in (f"/usr/share/fonts/truetype/liberation/LiberationSans-{'Bold' if bold else 'Regular'}.ttf",
              f"{os.path.expanduser('~')}/.local/share/fonts/LiberationSans-{'Bold' if bold else 'Regular'}.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p): return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def _wrap(d, text, font, width):
    out, line = [], ""
    for w in str(text).split():
        t = (line + " " + w).strip()
        if d.textlength(t, font=font) <= width: line = t
        else:
            if line: out.append(line)
            line = w
    return out + ([line] if line else [])


def _page(rec, n, total, title):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (PW, PH), "white"); d = ImageDraw.Draw(im)
    name = next(f["value"] for f in rec["facts"] if f["key"] == "title")
    d.text((M, 50), f"{name.upper()} — RESEARCH SHEET", font=_font(46, True), fill=INKC)
    d.text((M, 108), title, font=_font(30), fill=MUTE)
    d.text((PW - M, 58), f"RS{n} / {total}", font=_font(34, True), fill=INKC, anchor="ra")
    d.text((PW - M, 108), f"research mode · {rec['created'][:10]} · no founder input · API cost $0",
           font=_font(24), fill=MUTE, anchor="ra")
    d.line([(M, 160), (PW - M, 160)], fill=INKC, width=3)
    foot = (f"Source: {rec['product_url']} (public storefront) + {len(rec['sources'])} local source item(s). "
            f"Amber = {TAG}: not given by a source, or measured from a photo.")
    d.text((M, PH - 60), foot, font=_font(22), fill=MUTE)
    return im, d


def render_sheet(rec: dict, root: str) -> tuple[str, list[str]]:
    """RS1 facts + sources, RS2 photo evidence (measured boxes), RS3 open questions -> PDF + PNG pages in inbox/<slug>/"""
    from PIL import Image, ImageDraw
    inbox = os.path.join(root, "inbox", rec["slug"]); pdir = os.path.join(inbox, "research_pages"); os.makedirs(pdir, exist_ok=True)
    pages = []
    # RS1 ---------------------------------------------------------------- facts + sources
    im, d = _page(rec, 1, 3, "What our own sources say about this product (each fact with where it came from)")
    y = 200; f_h, f_b = _font(26, True), _font(26)
    cols = [M, M + 420, M + 1180]
    for c, h in zip(cols, ("FACT", "VALUE", "SOURCE")): d.text((c, y), h, font=f_h, fill=MUTE)
    y += 44
    for f_ in rec["facts"]:
        prop = f_["status"] != "stated"
        v = ", ".join(map(str, f_["value"])) if isinstance(f_["value"], list) else str(f_["value"])
        if prop: v += f"  {TAG}"
        vl = _wrap(d, v, f_b, 740); sl = _wrap(d, f_["source"] + (f" — {f_['note']}" if f_.get("note") else ""), f_b, PW - M - cols[2])
        d.text((cols[0], y), f_["label"], font=f_h, fill=INKC)
        for k, ln in enumerate(vl): d.text((cols[1], y + 32 * k), ln, font=f_b, fill=AMBER if prop else INKC)
        for k, ln in enumerate(sl): d.text((cols[2], y + 32 * k), ln, font=_font(24), fill=MUTE)
        y += 32 * max(len(vl), len(sl)) + 12
        d.line([(M, y - 6), (PW - M, y - 6)], fill=LINE)
    y += 20
    d.text((M, y), "OTHER SOURCES READ (PLM files, sample rounds, staff notes)", font=f_h, fill=MUTE); y += 42
    if not rec["sources"]:
        d.text((M, y), "none passed — storefront only", font=f_b, fill=AMBER); y += 40
    for s in rec["sources"]:
        if y > PH - 140: d.text((M, y), "… more in research.json", font=f_b, fill=MUTE); break
        ln = _wrap(d, f"{s['kind']}: {s['name']} — {s['what']}", _font(24), PW - 2 * M)[:2]
        for k, l in enumerate(ln): d.text((M, y + 30 * k), l, font=_font(24), fill=INKC)
        y += 30 * len(ln) + 8
    pages.append(im)
    # RS2 ---------------------------------------------------------------- photo evidence
    im, d = _page(rec, 2, 3, "Photo evidence: the storefront flat-lay, with every decoration the engine measured")
    fl = rec.get("flatlay")
    if fl:
        ph = Image.open(os.path.join(inbox, fl["file"])).convert("RGB"); s0 = ph.size[0] / fl["size_px"][0]
        box_h = PH - 200 - 120; sc = min(1150 / ph.size[0], box_h / ph.size[1])
        ph = ph.resize((int(ph.size[0] * sc), int(ph.size[1] * sc))); dp = ImageDraw.Draw(ph); k = s0 * sc
        gx0, gy0, gx1, gy1 = fl["garment_px"]
        dp.line([(gx0 * k, gy0 * k), (gx1 * k, gy0 * k)], fill=(0, 140, 220), width=3)
        dp.text((gx0 * k + 4, gy0 * k - 30), "HPS line (garment top)", font=_font(22), fill=(0, 140, 220))
        if fl.get("underarm_px"):
            uy = fl["underarm_px"] * k; cx = fl["centre_x"] * k; hw = fl["body_width_px"] * k / 2
            dp.line([(cx - hw, uy + 30), (cx + hw, uy + 30)], fill=(0, 140, 220), width=3)
            dp.text((cx - hw, uy + 36), "body width (scale)", font=_font(22), fill=(0, 140, 220))
        for i, b in enumerate(fl["decorations"], 1):
            x0, y0, x1, y1 = [v * k for v in b["px"]]
            dp.rectangle([x0, y0, x1, y1], outline=AMBER, width=4)
            dp.rectangle([x0, y0 - 34, x0 + 44, y0], fill=AMBER); dp.text((x0 + 12, y0 - 32), str(i), font=_font(26, True), fill="white")
        for b in fl.get("neck_labels") or []:
            x0, y0, x1, y1 = [v * k for v in b["px"]]
            dp.rectangle([x0, y0, x1, y1], outline=MUTE, width=2)
        im.paste(ph, (M, 200)); d.rectangle([M, 200, M + ph.size[0], 200 + ph.size[1]], outline=LINE, width=2)
        x = M + ph.size[0] + 60; y = 210; w = PW - M - x
        d.text((x, y), f"Measured on {fl['file']} ({fl['size_px'][0]}×{fl['size_px'][1]} px)", font=_font(28, True), fill=INKC); y += 48
        for ln in _wrap(d, f"Scale: {rec['scale_note']}.", _font(24), w): d.text((x, y), ln, font=_font(24), fill=AMBER); y += 32
        tor = ("sleeves stand clear of the body, so the body width is read below the underarm" if fl["torso"] == "separate"
               else "sleeves lie against the body, so the body width is a rough read of the lower body")
        for ln in _wrap(d, f"Body: {tor}. Body colour on screen {fl['body_hex']}.", _font(24), w): d.text((x, y), ln, font=_font(24), fill=INKC); y += 32
        y += 20
        if not fl["decorations"]: d.text((x, y), "No decoration found on this photo.", font=_font(26, True), fill=AMBER); y += 40
        for i, b in enumerate(fl["decorations"], 1):
            cm = b["cm"]
            d.text((x, y), f"{i}.  {cm['width_cm']} × {cm['height_cm']} cm", font=_font(30, True), fill=AMBER); y += 42
            for ln in _wrap(d, f"top {cm['top_below_hps_cm']} cm below HPS · centre {cm['centre_from_cf_cm']:+} cm from CF "
                               f"(+ = wearer's left) · colours on screen {', '.join(b['colours'])}  {TAG}", _font(24), w):
                d.text((x, y), ln, font=_font(24), fill=AMBER); y += 32
            y += 14
            if y > PH - 380: break
        if fl.get("neck_labels"):
            for ln in _wrap(d, "Grey boxes: " + "; ".join(sorted({b['kind'] for b in fl['neck_labels']})) + " — read as labels / shading, not decorations.", _font(24), w):
                d.text((x, y), ln, font=_font(24), fill=MUTE); y += 32
        # thumbnails of the other photos
        others = rec["photos"][1:9]
        if others:
            ty = PH - 330; d.text((x, ty - 36), "Other storefront photos (check for back / sleeve / hem decorations):", font=_font(22), fill=MUTE)
            tw = min(150, (w - 10 * (len(others) - 1)) // len(others))
            for j, p in enumerate(others):
                t = Image.open(os.path.join(inbox, p["file"])).convert("RGB"); t.thumbnail((tw, 240))
                im.paste(t, (x + j * (tw + 10), ty))
    else:
        d.text((M, 240), "No usable flat-lay photo: nothing was measured. See the open questions.", font=_font(32, True), fill=AMBER)
    pages.append(im)
    # RS3 ---------------------------------------------------------------- open questions
    im, d = _page(rec, 3, 3, "Open questions for PLM /techpack-review (the pack is not final until these are answered)")
    y = 210
    for i, q in enumerate(rec["open_questions"], 1):
        ln = _wrap(d, q, _font(28), PW - 2 * M - 70)
        d.text((M, y), f"{i}.", font=_font(28, True), fill=AMBER)
        for k, l in enumerate(ln): d.text((M + 60, y + 38 * k), l, font=_font(28), fill=INKC)
        y += 38 * len(ln) + 18
    y += 30
    nxt = (f"Next: this product has a {rec['family']} family block, so the engine built a full factory pack from it "
           f"(families/{rec['family']}/variants/{rec['slug']}.yaml); its proposed values are amber on every page and listed on F1."
           if rec.get("family") else
           f"Next: there is no {rec['garment']} family block yet, so this is a research sheet, not a factory pack. "
           f"The builder session takes projects/{rec['slug']}/ (brief + photos + these facts) and builds the pack; "
           f"a {rec['garment']} family block would make the next one automatic.")
    for k, l in enumerate(_wrap(d, nxt, _font(28, True), PW - 2 * M)): d.text((M, y + 38 * k), l, font=_font(28, True), fill=GRN)
    pages.append(im)
    pngs = []
    for i, p in enumerate(pages, 1):
        out = os.path.join(pdir, f"RS{i}.png"); p.save(out, optimize=True); pngs.append(out)
    pdf = os.path.join(inbox, f"{rec['slug']}_research_sheet.pdf")
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=200)
    return pdf, pngs


# ------------------------------------------------------------------------------------------------ PLM (read-only)
PLM_READ = os.path.expanduser(os.environ.get("PLM_READ", "~/.claude/company/bin/plm-read.sh"))


def plm_export(product_gid: str, dest: str, runner=None) -> str | None:
    """the product's PLM record, files, sample rounds and sample notes -> dest (JSON), through the read-only PLM role
    (plm-read.sh = haki_agent_reader: SELECT only, no new key). None when that path is not on this machine."""
    import subprocess
    if not re.fullmatch(r"gid://shopify/Product/\d+", product_gid): raise ResearchError(f"bad product gid {product_gid!r}")
    if runner is None and not os.path.exists(PLM_READ): return None
    pid = f"(select id from pipeline.products where shopify_product_id = '{product_gid}' limit 1)"
    q = (f"select json_build_object("
         f"'product',(select json_build_object('name',p.name,'notes',p.notes,'maker',m.name) from pipeline.products p "
         f"left join pipeline.manufacturers m on m.id=p.manufacturer_id where p.id={pid}),"
         f"'files',(select coalesce(json_agg(json_build_object('file_type',f.file_type,'display_name',f.display_name,"
         f"'description',f.description) order by f.uploaded_at),'[]') from pipeline.product_files f where f.product_id={pid} and f.deleted_at is null),"
         f"'samples',(select coalesce(json_agg(json_build_object('sample_number',s.sample_number,'name',s.name,'materials',s.materials,"
         f"'construction_notes',s.construction_notes,'outcome_notes',s.outcome_notes,'status',s.status) order by s.sample_number),'[]') "
         f"from pipeline.product_samples s where s.product_id={pid} and s.deleted_at is null),"
         f"'sample_notes',(select coalesce(json_agg(json_build_object('category',n.category,'note',n.note,'severity',n.severity)),'[]') "
         f"from pipeline.product_sample_notes n join pipeline.product_samples s on s.id=n.sample_id where s.product_id={pid})) as x")
    run = runner or (lambda sql: subprocess.run([PLM_READ, sql], capture_output=True, text=True, timeout=60, check=True).stdout)
    out = run(q).strip().splitlines()
    if not out: return None
    row = json.loads(out[-1]); data = row.get("x", row)
    if not data.get("product"): return None
    json.dump(data, open(dest, "w"), indent=1)
    return dest
