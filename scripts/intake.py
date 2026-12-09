#!/usr/bin/env python3
"""Inbox -> projects. Used by the /techpack command.

  intake.py sheet                 contact sheet of every image in inbox/ (with a 100 px grid) -> inbox/_contact.png
  intake.py crop SRC x0 y0 x1 y1 OUT   crop a region (pixel coords of SRC) to OUT
  intake.py plan PLAN.json        check the plan and print what apply would create; exit 1 on a refusal
  intake.py apply PLAN.json       create projects/<slug>/ for every product in the plan, copy/crop its images into
                                  inputs/, write brief.md + STATUS.json, move used inbox files to inbox/_done/
  intake.py research REF [--slug S] [--source FILE ...] [--no-plm] [--build]
                                  RESEARCH MODE (a product we already sell, no founder input): REF = storefront handle or
                                  product link. Reads the public storefront JSON + the product's PLM files/samples/notes
                                  (read-only) + any --source files, measures the flat-lay photo, writes inbox/<slug>/
                                  research.json, open_questions.md and a research sheet (PDF + RS*.png). A garment with a
                                  family (tee, thermal) also gets families/<fam>/variants/<slug>.yaml (--build
                                  renders the full pack); any other garment gets projects/<slug>/ via apply (mode=research).
                                  No Anthropic API call anywhere (cost $0).
Plan format: {"products": [{"slug", "name", "garment", "style", "block", "process", "elements": [...], "ip_flags": [...],
              "assumptions": [...], "images": [{"src", "crop": [x0,y0,x1,y1] | null, "as": "front_back.png"}]}]}
A research product carries "mode": "research" and "sources": [REF, FILE, ...] (REF = storefront handle / link first,
then local PLM-export .json / notes .md files); a research product without sources, or an unknown mode, is refused.
A hat (garment cap / hat / trucker / bucket / beanie / snapback) must name its style, a key from
families/cap/styles.yaml (`python3 engine/capstyle.py list`); a plan with a missing or unknown one is refused whole
(LESSONS H1). TECHPACK_ROOT overrides the data root (inbox/ + projects/), for tests.
"""
import sys, os, json, shutil, glob, datetime, subprocess
from PIL import Image, ImageDraw, ImageFont

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("TECHPACK_ROOT") or REPO
sys.path.insert(0, os.path.join(REPO, "engine"))
import capstyle
import research as RS
INBOX = os.path.join(ROOT, "inbox")
IMG = (".png", ".jpg", ".jpeg", ".webp")
RESEARCH_OUTPUTS = ("research.json", "open_questions.md")   # research-mode files in inbox/<slug>/ (never notes_*)

def inbox_images():
    """images directly in inbox/ and one level down (a subfolder = one product, folder name = slug)"""
    ps = glob.glob(os.path.join(INBOX, "*")) + glob.glob(os.path.join(INBOX, "*", "*"))
    return sorted(p for p in ps if p.lower().endswith(IMG) and not any(part.startswith("_") for part in os.path.relpath(p, INBOX).split(os.sep)))

def sheet():
    ims = inbox_images()
    if not ims: print("inbox is empty"); return
    tiles = []
    for p in ims:
        im = Image.open(p).convert("RGB"); W, H = im.size
        d = ImageDraw.Draw(im)
        for x in range(0, W, 100): d.line([(x, 0), (x, H)], fill=(255, 0, 0), width=1); d.text((x + 2, 2), str(x), fill=(255, 0, 0))
        for y in range(0, H, 100): d.line([(0, y), (W, y)], fill=(255, 0, 0), width=1); d.text((2, y + 2), str(y), fill=(255, 0, 0))
        tiles.append((os.path.basename(p), im))
        rel = os.path.relpath(p, INBOX); folder = os.path.dirname(rel)
        print(f"{rel}  {W}x{H}" + (f"   [folder '{folder}' = product slug]" if folder else ""))
        im.save(os.path.join(INBOX, "_grid_" + rel.replace(os.sep, "__").rsplit(".", 1)[0] + ".png"))
    for d in sorted(x for x in glob.glob(os.path.join(INBOX, "*")) if os.path.isdir(x) and not os.path.basename(x).startswith("_")):
        for notes in glob.glob(os.path.join(d, "*.md")) + glob.glob(os.path.join(d, "*.txt")):
            print(f"notes for {os.path.basename(d)}: {os.path.relpath(notes, INBOX)}")
    print("grid overlays written to inbox/_grid_*.png (view them to read crop coordinates)")

def crop(src, x0, y0, x1, y1, out):
    im = Image.open(src); im.crop((int(x0), int(y0), int(x1), int(y1))).save(out); print("cropped", out)

BRIEF = """# Brief — {name}
_Auto-filled at intake {date}. Edit anything that's wrong; the build reads this file._

- Slug: {slug}
- Garment: {garment}
- Fit block: {block}
- Process: {process}
{style}- Sizes: {sizes}
- Shell fabric: [proposed — confirm]
- Hardware / trims: [proposed — confirm]
- Factory: 360 × 360 frames, 15-needle heads (default — change if different)

## Elements
{elements}

## IP / licensing flags
{ip}

## Assumptions made at intake
{assumptions}
"""

def refusals(plan):
    """one line per product the plan cannot create (a hat without a valid catalogue style); empty = go"""
    cat = capstyle.load(); out = []
    for pr in plan["products"]:
        err = capstyle.check_choice(pr.get("garment"), pr.get("style"), cat)
        if err: out.append(f"REFUSED {pr.get('slug', '?')}: {err}")
        mode = pr.get("mode", "new")
        if mode not in ("new", "research"): out.append(f"REFUSED {pr.get('slug', '?')}: unknown mode {mode!r} (new | research)")
        if mode == "research":
            srcs = pr.get("sources")
            if not isinstance(srcs, list) or not srcs:
                out.append(f"REFUSED {pr.get('slug', '?')}: mode research needs a sources list (storefront handle / link first)")
            else:
                try: RS.handle_of(srcs[0])
                except RS.ResearchError as e: out.append(f"REFUSED {pr.get('slug', '?')}: sources[0] {e}")
                miss = [x for x in srcs[1:] if not os.path.exists(x if os.path.isabs(x) else os.path.join(ROOT, x))]
                if miss: out.append(f"REFUSED {pr.get('slug', '?')}: source file(s) not found: {', '.join(miss)}")
    return out

def sizes_line(pr):
    """the brief's size line: the sizes a source states (research mode: the storefront variants), else the default"""
    s = pr.get("sizes")
    if isinstance(s, list) and s: return ", ".join(map(str, s)) + f" ({pr.get('sizes_source') or 'stated'})"
    return "XS–3XL (default)"

def style_line(pr):
    if not pr.get("style"): return ""
    st = capstyle.load().get(pr["style"])
    return f"- Hat style: {st.key} — {st.name} (crown die {capstyle.val(st.t['crown_die'])}, brim die {capstyle.val(st.t['brim_die'])})\n"

def check(plan_path):
    plan = json.load(open(plan_path)); bad = refusals(plan)
    for pr in plan["products"]:
        print(f"{pr.get('slug', '?')}: {pr.get('garment', '?')}" + (f" on hat style {pr['style']}" if pr.get("style") else "")
              + (f" [research from {len(pr.get('sources') or [])} source(s)]" if pr.get("mode") == "research" else ""))
    for b in bad: print(b)
    if bad: print("pick each hat's style from `python3 engine/capstyle.py list` and add \"style\": \"<key>\" to the plan")
    return 1 if bad else 0

def apply(plan_path):
    plan = json.load(open(plan_path)); used = set()
    if check(plan_path): return 1                # refuse the whole plan before writing anything
    for pr in plan["products"]:
        slug = pr["slug"]; P = os.path.join(ROOT, "projects", slug); I = os.path.join(P, "inputs")
        os.makedirs(I, exist_ok=True)
        if pr.get("mode") == "research": research_inputs(pr, I)
        for k, im in enumerate(pr.get("images", [])):
            src = os.path.join(ROOT, im["src"]) if not os.path.isabs(im["src"]) else im["src"]
            name = im.get("as") or f"mockup_{k+1}.png"
            if os.path.basename(name).startswith("closeup") and os.sep not in name:   # detail views go where builders look (A12)
                name = os.path.join("closeups", name)
            out = os.path.join(I, name); os.makedirs(os.path.dirname(out), exist_ok=True)
            if im.get("crop"): crop(src, *im["crop"], out)
            else: shutil.copy(src, out)
            used.add(src)
        li = lambda xs, empty: "\n".join(f"- {x}" for x in xs) if xs else f"- {empty}"
        open(os.path.join(I, "brief.md"), "w").write(BRIEF.format(
            name=pr.get("name", slug), slug=slug, date=datetime.date.today().isoformat(), garment=pr.get("garment", "?"),
            block=pr.get("block", "unknown — needs a fit chart"), process=pr.get("process", "embroidery"), style=style_line(pr),
            sizes=sizes_line(pr),
            elements=li(pr.get("elements", []), "to be inventoried"), ip=li(pr.get("ip_flags", []), "none seen"),
            assumptions=li(pr.get("assumptions", []), "none")))
        if not os.path.exists(os.path.join(P, "README.md")):
            open(os.path.join(P, "README.md"), "w").write(f"# {pr.get('name', slug)}\nBuilt by the /techpack command. Inputs + brief in inputs/, outputs in out/.\n")
        fields = [x for k in ("garment", "style") if pr.get(k) for x in ("--field", f"{k}={pr[k]}")]   # argv, never a shell
        subprocess.run([sys.executable, os.path.join(REPO, "scripts", "status_set.py"), slug, "intake", "projects created from inbox", *fields], check=True)
        print("project", slug)
    done = os.path.join(INBOX, "_done"); os.makedirs(done, exist_ok=True)
    folders = set()
    for src in used:
        rel = os.path.relpath(src, INBOX)
        if os.sep in rel: folders.add(rel.split(os.sep)[0]); continue
        if src.startswith(INBOX) and os.path.exists(src): shutil.move(src, os.path.join(done, os.path.basename(src)))
    for f in folders:                          # product subfolders: copy any notes into the project, then archive the folder
        src = os.path.join(INBOX, f)
        dst_proj = next((pr["slug"] for pr in plan["products"] if any(os.path.relpath(os.path.join(ROOT, im["src"]), INBOX).startswith(f + os.sep) for im in pr.get("images", []))), None)
        for notes in glob.glob(os.path.join(src, "*.md")) + glob.glob(os.path.join(src, "*.txt")):
            dst_proj = next((pr["slug"] for pr in plan["products"] if any(os.path.relpath(os.path.join(ROOT, im["src"]), INBOX).startswith(f + os.sep) for im in pr.get("images", []))), None)
            if os.path.basename(notes) in RESEARCH_OUTPUTS: continue      # research_inputs() already copied it as itself
            if dst_proj: shutil.copy(notes, os.path.join(ROOT, "projects", dst_proj, "inputs", "notes_" + os.path.basename(notes)))
        cu = os.path.join(src, "closeups")             # per-panel close-ups (techpack-pipeline §0b) -> inputs/closeups/
        if dst_proj and os.path.isdir(cu):
            shutil.copytree(cu, os.path.join(ROOT, "projects", dst_proj, "inputs", "closeups"), dirs_exist_ok=True)
        if os.path.isdir(src): shutil.move(src, os.path.join(done, f))
    for g in glob.glob(os.path.join(INBOX, "_grid_*.png")): os.remove(g)

def research_inputs(pr, I):
    """mode=research: make sure inbox/<slug>/research.json exists (run the research pass from pr["sources"] if not),
    then fill the plan entry from it (images = storefront photos, assumptions = open questions) and copy the
    research files into projects/<slug>/inputs/. Mutates pr."""
    srcs = pr["sources"]; slug = pr["slug"]
    rj = os.path.join(INBOX, slug, "research.json")
    rec = json.load(open(rj)) if os.path.exists(rj) else RS.research(
        srcs[0], ROOT, sources=[x if os.path.isabs(x) else os.path.join(ROOT, x) for x in srcs[1:]], slug=slug)
    if not os.path.exists(os.path.join(INBOX, slug, f"{slug}_research_sheet.pdf")): RS.render_sheet(rec, ROOT)
    F = {f["key"]: f["value"] for f in rec["facts"]}
    pr.setdefault("name", F.get("title", slug)); pr.setdefault("garment", rec.get("garment") or "?")
    if "method" in F: pr.setdefault("process", F["method"])
    if F.get("sizes"):                                   # stated by the storefront variants: never the XS–3XL default
        pr.setdefault("sizes", F["sizes"]); pr.setdefault("sizes_source", "stated: storefront variants")
    pr.setdefault("images", [{"src": os.path.join("inbox", slug, p["file"]), "as": ("front_flatlay.jpg" if k == 0 else f"photo_{k:02d}.jpg")}
                             for k, p in enumerate(rec["photos"])])
    pr.setdefault("elements", [f"{d['kind']}: {d['cm']['width_cm']} × {d['cm']['height_cm']} cm (photo) [proposed — confirm]"
                               for d in [dict(x, kind="front decoration") for x in (rec.get("flatlay") or {}).get("decorations", [])]])
    pr["assumptions"] = list(pr.get("assumptions", [])) + [
        f"RESEARCH MODE: built from {rec['product_url']} + {len(rec['sources'])} PLM / staff source item(s); no founder input.",
        *[f"{f['label']}: {f['value']} ({f['source']})" + (" [proposed — confirm]" if f["status"] != "stated" else "") for f in rec["facts"]],
        *[f"OPEN: {q}" for q in rec["open_questions"]]]
    for n in ("research.json", "open_questions.md", f"{slug}_research_sheet.pdf"):   # the raw PLM export stays in inbox/
        src = os.path.join(INBOX, slug, n)
        if os.path.exists(src): shutil.copy(src, os.path.join(I, n))
    if os.path.isdir(os.path.join(INBOX, slug, "research_pages")):
        shutil.copytree(os.path.join(INBOX, slug, "research_pages"), os.path.join(I, "research_pages"), dirs_exist_ok=True)
    # PUBLIC repo: everything above (and the brief apply() writes next) carries PLM-derived text, so it stays local.
    # The root .gitignore covers the research-only names; brief.md is ignored here, per project, because a new-mode
    # project's brief is committed as normal.
    open(os.path.join(I, ".gitignore"), "w").write(
        "# research mode (scripts/intake.py): PLM-derived files stay local, this repo is public\n"
        + "".join(f"{x}\n" for x in ("brief.md", *RESEARCH_OUTPUTS, "*_research_sheet.pdf", "research_pages/", "plm_sources.json")))
    return rec

def research_cmd(argv):
    """intake.py research REF [--slug S] [--source FILE ...] [--no-plm] [--build]"""
    import argparse, time
    ap = argparse.ArgumentParser(prog="intake.py research")
    ap.add_argument("ref"); ap.add_argument("--slug"); ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--no-plm", action="store_true", help="skip the read-only PLM export")
    ap.add_argument("--build", action="store_true", help="family garment: render the full pack now")
    a = ap.parse_args(argv); t0 = time.time()
    handle = RS.handle_of(a.ref); product = RS.fetch_product(handle)
    slug = a.slug or RS.slugify(RS.parse_facts(product)[0]["value"])
    os.makedirs(os.path.join(INBOX, slug), exist_ok=True)
    sources = list(a.source)
    if not a.no_plm:
        exp = RS.plm_export(f"gid://shopify/Product/{product['id']}", os.path.join(INBOX, slug, "plm_sources.json"))
        if exp: sources.insert(0, exp)
        else: print("PLM: no record for this product (or no read path here) — storefront + --source files only")
    rec = RS.research(handle, ROOT, sources=sources, slug=slug, product=product)
    pdf, pngs = RS.render_sheet(rec, ROOT)
    print(f"research: {slug} ({rec['garment']}) facts={len(rec['facts'])} questions={len(rec['open_questions'])} sheet={pdf}")
    out = {"slug": slug, "research": os.path.join(INBOX, slug, "research.json"), "sheet_pdf": pdf, "sheet_pngs": pngs}
    var = RS.write_variant(rec, ROOT)
    if var:
        out["variant"] = var; print("variant:", var)
        if a.build:
            subprocess.run([sys.executable, os.path.join(REPO, "scripts", "family_build.py"), var], check=True)
            fam_out = os.path.join(os.path.dirname(os.path.dirname(var)), "out", slug)
            out["pack_dir"] = fam_out
    else:                                      # no family: hand the builder a project (mode=research) through apply
        plan = {"products": [{"slug": slug, "mode": "research", "sources": [handle, *[os.path.abspath(x) for x in sources]]}]}
        pp = os.path.join(INBOX, slug, "plan.json"); json.dump(plan, open(pp, "w"), indent=1)
        rc = apply(pp)
        if rc: return rc
        out["project"] = P = os.path.join(ROOT, "projects", slug)        # apply archived inbox/<slug>/: point at the copies
        out["sheet_pdf"] = os.path.join(P, "inputs", os.path.basename(pdf))
        out["sheet_pngs"] = [os.path.join(P, "inputs", "research_pages", os.path.basename(x)) for x in pngs]
    out["elapsed_s"] = round(time.time() - t0, 1); out["api_cost_usd"] = 0.0
    print(json.dumps(out, indent=1))
    return 0

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sheet"
    if cmd == "sheet": sheet()
    elif cmd == "crop": crop(*sys.argv[2:8])
    elif cmd == "plan": sys.exit(check(sys.argv[2]))
    elif cmd == "apply": sys.exit(apply(sys.argv[2]))
    elif cmd == "research": sys.exit(research_cmd(sys.argv[2:]))
    else: print(__doc__)
