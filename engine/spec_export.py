"""spec_export: the real, generated facts of a garment's tech pack as ONE json (out/spec_export.json) for downstream checks.

Two consumers read it: a logo-area check (every logo / print / embroidery element: width, height, placement, area, the panel
area it sits on, share = element area / panel area) and a label check (every label + the hang tag: type, logo asset, fonts,
wording, size, position).  Numbers come from the SAME objects the pack pages are drawn from (family Decoration.box_mm,
TeeFlat body / sleeve polygons, the label PDFs in assets/labels), never typed (CLAUDE.md "every number is read from a file").

    family variant :  python3 engine/spec_export.py families/tee/variants/alabasta.yaml [--out DIR]
    bespoke project:  python3 engine/spec_export.py --project projects/<style>   (labels only, see project_export)

Schema (schema_version 1):
  {schema_version, style, name, kind, generated_at, base_size, sizes, area_basis,
   elements[{code,name,method,view,panel,placement{...},art_file,proposed,width_mm,height_mm,area_mm2,panel_area_mm2,share,by_size{S:{...}}}],
   panels[{id,view,kind,area_mm2,by_size{S:area_mm2}}],
   labels[{key,type,item,logo_asset,fonts,text_lines,text,size_mm,position,material,source,proposed,...}]}
Area basis: an element's area_mm2 = its art box width x height (the same box the placement page draws and the clearance
check measures); share = that box / the garment panel polygon (front body, back body) it sits on. Offline, no API.
"""
import datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path: sys.path.insert(0, HERE)
SCHEMA_VERSION = 1
AREA_BASIS = "element area = art box width x height (mm2); panel area = flat garment panel polygon (mm2); share = element / panel"

# label key -> type. Keys the family yaml uses; anything else is typed "other" (never guessed).
LABEL_TYPES = {"main": "main", "care": "care", "size": "size", "hang_tag": "hangtag", "hangtag": "hangtag"}


def _val(x):
    from family.spec import val
    return val(x)


def _prop(x):
    from family.spec import is_prop
    return bool(is_prop(x))


def _plain(x):
    """V / dict / list tree -> plain json-able data (values only)."""
    from family.spec import V
    if isinstance(x, V): return _plain(x.v)
    if isinstance(x, dict): return {k: _plain(v) for k, v in x.items() if k != "note"}
    if isinstance(x, (list, tuple)): return [_plain(v) for v in x]
    return x


def _any_prop(x):
    from family.spec import V
    if isinstance(x, V): return x.proposed or _any_prop(x.v)
    if isinstance(x, dict): return any(_any_prop(v) for v in x.values())
    if isinstance(x, (list, tuple)): return any(_any_prop(v) for v in x)
    return False


def _r(x, n=2): return None if x is None else round(float(x), n)


# ------------------------------------------------------------------------------------------------ label PDFs
def pdf_facts(path):
    """fonts + text lines + page sizes read from a label PDF. Outlined art (the main label) has no fonts / text:
    text_extractable false says so instead of guessing."""
    from pypdf import PdfReader
    r = PdfReader(path)
    fonts, lines, pages = [], [], []
    for p in r.pages:
        fo = (p.get("/Resources") or {}).get("/Font") or {}
        for k in fo:
            name = str(fo[k].get_object().get("/BaseFont", "")).lstrip("/")
            name = name.split("+", 1)[-1]                     # drop the subset tag
            if name and name not in fonts: fonts.append(name)
        txt = (p.extract_text() or "")
        page_lines = [re.sub(r"\s+", " ", l).strip() for l in txt.splitlines()]
        lines.append([l for l in page_lines if l])
        pages.append([_r(float(p.mediabox.width) * 25.4 / 72), _r(float(p.mediabox.height) * 25.4 / 72)])
    flat = [l for pg in lines for l in pg]
    return {"fonts": fonts, "text_lines": flat, "text_lines_by_page": lines, "text_extractable": bool(flat), "page_mm": pages}


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _asset(path_str, base=ROOT):
    if not path_str: return None
    p = path_str if os.path.isabs(path_str) else os.path.join(base, path_str)
    return p if os.path.exists(p) else None


# ------------------------------------------------------------------------------------------------ family variant
def _placement_text(spec, lab):
    from family import tee_pages as TP
    return str(TP.label_place_text(lab.get("placement")).v) if lab.get("placement") is not None else None


def family_labels(spec):
    from family import tee_pages as TP
    out = []
    for k, lab in TP.labels(spec):
        art = _val(lab.get("artwork"))
        ap = _asset(art)
        rec = {"key": k, "type": LABEL_TYPES.get(k, "other"), "item": _val(lab.get("item")), "logo_asset": art,
               "logo_asset_exists": bool(ap), "text": _val(lab.get("text")), "material": _plain(lab.get("material")),
               "source": _val(lab.get("source")), "proposed": _any_prop(lab)}
        sz = _val(lab.get("size_cm"))
        rec["size_mm"] = [_r(float(_val(v)) * 10) for v in sz] if sz else None
        rec["size_mm_proposed"] = _any_prop(lab.get("size_cm"))
        pl = lab.get("placement")
        rec["position"] = _placement_text(spec, lab) if pl is not None else None
        rec["position_raw"] = _plain(_val(pl)) if pl is not None else None
        rec["position_proposed"] = _any_prop(pl)
        if ap and ap.lower().endswith(".pdf"):
            f = pdf_facts(ap)
            rec.update(fonts=f["fonts"], text_lines=f["text_lines"], text_extractable=f["text_extractable"], artwork_page_mm=f["page_mm"])
        else:
            rec.update(fonts=[], text_lines=[], text_extractable=False, artwork_page_mm=[])
        out.append(rec)
    ht = spec.tree.get("hang_tag")
    if ht is not None and isinstance(ht, dict) and _val(ht.get("item")) and not any(r["type"] == "hangtag" for r in out):   # once
        rec = {"key": "hang_tag", "type": "hangtag", "item": _val(ht.get("item")), "logo_asset": None, "logo_asset_exists": False,
               "text": _val(ht.get("supplied_by")), "material": None, "source": None, "proposed": _any_prop(ht),
               "size_mm": None, "size_mm_proposed": False, "position": _val(ht.get("attach")),
               "position_raw": _plain(ht.get("attach")), "position_proposed": _any_prop(ht.get("attach")),
               "fonts": [], "text_lines": [], "text_extractable": False, "artwork_page_mm": [],
               "note": "Haki supplies its own hang tags; the spec records who supplies it and how it attaches, no artwork in the pack"}
        out.append(rec)
    return out


def family_panels(spec):
    """front / back body + one sleeve per size, polygon areas from the same TeeFlat the pack draws."""
    ids = {"front_body": ("front", "body", lambda fl: fl.body(False)),
           "back_body": ("back", "body", lambda fl: fl.body(True)),
           "sleeve": ("sleeve", "sleeve", lambda fl: fl.sleeve(1))}
    out = []
    for pid, (view, kind, fn) in ids.items():
        by = {s: _r(fn(spec.flat(s)).area) for s in spec.sizes}
        out.append({"id": pid, "view": view, "kind": kind, "area_mm2": by[spec.base], "by_size": by})
    return out


def family_elements(spec, panels):
    pa = {p["id"]: p for p in panels}
    out = []
    for d in spec.decorations:
        panel_id = "back_body" if d.view == "back" else "front_body"
        by = {}
        for s in spec.sizes:
            x0, y0, x1, y1 = d.box_mm(s)
            w, h = x1 - x0, y1 - y0
            pm = pa[panel_id]["by_size"][s]
            by[s] = {"width_mm": _r(w), "height_mm": _r(h), "area_mm2": _r(w * h), "panel_area_mm2": pm,
                     "share": round(w * h / pm, 5), "box_mm": [_r(x0), _r(y0), _r(x1), _r(y1)]}
        b = by[spec.base]
        out.append({"code": d.code, "name": d.name, "method": d.method, "view": d.view, "panel": panel_id,
                    "placement": {"centre_from_cf_mm": _r(float(_val(d.per_size(d.cx, spec.base))) * 10),
                                  "top_mm": _r(float(_val(d.per_size(d.top, spec.base))) * 10),
                                  "top_reference": "HPS line" if d.top_ref == "hps" else "neck seam (under the rib)",
                                  "box_mm_at_base_size": b["box_mm"], "coords": "flat mm, x from CF/CB, y down from the HPS line"},
                    "art_file": _val(d.art.get("file")) if d.art else None, "proposed": d.placement_proposed(),
                    "width_mm": b["width_mm"], "height_mm": b["height_mm"], "area_mm2": b["area_mm2"],
                    "panel_area_mm2": b["panel_area_mm2"], "share": b["share"], "by_size": by})
    return out


def export_spec(spec, now=None):
    """pure function: a family Spec -> the spec_export dict (no file written)."""
    panels = family_panels(spec)
    return {"schema_version": SCHEMA_VERSION, "style": spec.slug, "name": spec.name, "kind": "family-variant",
            "family": _val(spec.tree.get("family")), "generated_at": now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "base_size": spec.base, "sizes": list(spec.sizes), "area_basis": AREA_BASIS,
            "elements": family_elements(spec, panels), "panels": panels, "labels": family_labels(spec)}


def write(data, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "spec_export.json"); tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh: json.dump(data, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, p)                                   # atomic: an error inside json.dump never leaves a truncated file
    return p


def export_variant(variant_path, out_dir=None, family_dir=None, now=None):
    from family.spec import Spec
    from family import build as B
    fdir = family_dir or B.family_dir_of(variant_path)
    spec = Spec(fdir, variant_path)
    if _val(spec.tree.get("family")) == "thermal": spec = B.thermal_spec(fdir, variant_path)
    data = export_spec(spec, now)
    return write(data, out_dir or os.path.join(fdir, "out", spec.slug)), data


# ------------------------------------------------------------------------------------------------ bespoke project
def project_export(project_dir, now=None):
    """bespoke projects/<style>/: the engine standard labels (labels.py: main + care picked from the shell SHELL_MAT read by
    labelsheet.garment_shell). Elements / panels are drawn by each project's own builder and are not exported here:
    elements_status says so (never silently empty)."""
    import labels as LB, labelsheet as LS
    pd = os.path.abspath(project_dir)
    shell = LS.garment_shell(pd)
    labs = []
    main = {"key": "main", "type": "main", "item": "Main label", "logo_asset": _rel(LB.MAIN), "logo_asset_exists": os.path.exists(LB.MAIN),
            "text": LS.main_desc(), "material": LB.MAIN_WEAVE, "source": "engine/labels.py (Haki standard main label)",
            "proposed": LS.main_proposed(), "size_mm": list(LB.MAIN_MM), "size_mm_proposed": False, "position": None, "position_raw": None,
            "position_proposed": None, "note": "position is drawn by the project's garment builder, not exported"}
    main.update({k: v for k, v in (lambda f: {"fonts": f["fonts"], "text_lines": f["text_lines"], "text_extractable": f["text_extractable"], "artwork_page_mm": f["page_mm"]})(pdf_facts(LB.MAIN)).items()})
    labs.append(main)
    cl = LB.care_label(shell or "")
    care = {"key": "care", "type": "care", "item": "Care label", "logo_asset": _rel(cl) if cl else None, "logo_asset_exists": bool(cl),
            "text": LS.care_desc(shell or ""), "material": "printed satin, printed front + back", "source": "engine/labels.care_label(shell)",
            "proposed": True, "size_mm": list(LB.CARE_MM), "size_mm_proposed": False, "position": None, "position_raw": None,
            "position_proposed": None, "shell_composition": shell,
            "note": "care label picked from the shell fibre; fibre confirmation lives in the project's own pages"}
    if cl:
        f = pdf_facts(cl); care.update(fonts=f["fonts"], text_lines=f["text_lines"], text_extractable=f["text_extractable"], artwork_page_mm=f["page_mm"])
    else:
        care.update(fonts=[], text_lines=[], text_extractable=False, artwork_page_mm=[], flag=LS.MISSING)
    labs.append(care)
    return {"schema_version": SCHEMA_VERSION, "style": os.path.basename(pd), "name": os.path.basename(pd), "kind": "bespoke-project",
            "generated_at": now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "base_size": None, "sizes": [], "area_basis": AREA_BASIS, "elements": [], "panels": [],
            "elements_status": "not exported: this project draws its elements and panels in its own builder (projects/<style>/*.py); use the family variant route for geometry",
            "labels": labs}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="spec_export.py", description="write <out>/spec_export.json (elements, panels, labels) for a variant or project")
    ap.add_argument("target", help="families/<family>/variants/<slug>.yaml, or with --project a projects/<style> folder")
    ap.add_argument("--project", action="store_true", help="target is a bespoke projects/<style> folder (labels only)")
    ap.add_argument("--out", help="output folder (default: families/<family>/out/<slug> or projects/<style>/out)")
    a = ap.parse_args(argv)
    if a.project:
        data = project_export(a.target); path = write(data, a.out or os.path.join(os.path.abspath(a.target), "out"))
    else:
        path, data = export_variant(os.path.abspath(a.target), a.out)
    print(f"{path}: {len(data['elements'])} elements, {len(data['panels'])} panels, {len(data['labels'])} labels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
