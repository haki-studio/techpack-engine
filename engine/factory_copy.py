"""Factory copy of a tech pack: FACTORY SUMMARY (what the factory needs to make it right the first time) + the full
pack kept as the INTERNAL copy. Generalised from Pixel Sky Rev G (rfq_text_gate, LESSONS E14) — see LESSONS E15.

A project opts in by tagging every page it builds:

    pages = [Page("T1", "cover", "Cover", FACTORY, svg), ..., Page("C1", "compare", "Compare — coin", INTERNAL, svg)]
    probs = summary_gate(pages)                       # [] = every page kind a factory needs is there, in order
    fac = factory_pages(pages)                        # the factory pages in KINDS order
    svg = scrub_svg(svg, BASE_SCRUB + project_rules)  # rewrite / drop internal wording on a factory page
    g = leak_gate(pdf_texts(factory_pdf), pdf_texts(internal_pdf), extra_patterns=[...], current_rev="Rev B8")
    assert g["ok"], g                                 # red-then-green built in: the internal copy MUST have hits

The gate reads the TEXT LAYER of the rendered PDF. Text drawn inside an embedded image (a compare PNG with a gate
table, a screenshot) is invisible to it: pages built from such images are INTERNAL by kind (compare / check / qa),
and summary_gate refuses them in the factory copy.
"""
import html
import re
from dataclasses import dataclass

FACTORY, INTERNAL = "factory", "internal"
# Tiers (docs/QUOTE_PACK_SPEC.md §1): a page is tagged with the LOWEST tier allowed to see it, quote ⊂ award ⊂ internal.
# A legacy FACTORY tag reads as AWARD (no behaviour change until a project opts into the quote tier). QUOTE_ONLY = a
# page drawn only for the quote copy (the placeholder flats, the quote sheet): the award copy carries the full version.
QUOTE, AWARD, QUOTE_ONLY = "quote", "award", "quote_only"
AUDIENCES = (FACTORY, INTERNAL, QUOTE, AWARD, QUOTE_ONLY)
TIER_RANK = {QUOTE: 0, AWARD: 1, INTERNAL: 2}


@dataclass(frozen=True)
class Kind:
    key: str
    need: str          # what the factory gets from this page
    required: str      # "always" | "decorated" (only when the garment carries embroidery / print) | "optional"
                       # | "quote" (required in the quote tier only; see tier_gate)


# Order = order in the factory summary. A page kind that is not here is internal-only.
KINDS = [
    # page 1 when a project builds one (engine/factory_brief.py, LESSONS E17). Optional: projects without one build as before.
    # Not in QUOTE_ALLOWED: the brief carries the award-stage key specs (decoration placement, sample date).
    Kind("brief", "one page: key specs, top must-dos, what changed, questions to confirm; the full tech pack behind it", "optional"),
    Kind("cover", "style, colourway, size range, order quantity, contents", "always"),
    Kind("quote_sheet", "ladder, qty per colourway + size ratio, blanks for every price the factory names", "quote"),
    Kind("flats", "front + back flats with callouts", "always"),
    Kind("measurements", "measurement chart per size + how to measure", "always"),
    Kind("pattern", "pattern / cut list (or which existing pattern to use)", "optional"),
    Kind("bom", "fabric, trims, hardware, thread colours", "always"),
    Kind("construction", "seams, stitching, assembly order, wash", "always"),
    Kind("labels_packing", "labels, trims placement, packing", "always"),
    Kind("decoration_spec", "per element: method, box size, placement, stitch count (nearest 500), colours", "quote"),
    Kind("artwork_placement", "where every embroidery / print element sits on the garment", "decorated"),
    Kind("artwork_summary", "stitch / print files + thread chart", "decorated"),
    Kind("artwork_element", "each element at a stated scale with size, stops and threads", "decorated"),
    Kind("factory_questions", "strike-off requests + open questions for the factory", "always"),
]
KIND_ORDER = {k.key: i for i, k in enumerate(KINDS)}
# Kinds that may only ever be internal: QA tables, compare sheets (often images of gate tables), decisions / Rev logs.
INTERNAL_KINDS = {"compare", "check", "qa", "decisions", "internal"}


@dataclass
class Page:
    id: str
    kind: str
    title: str
    audience: str      # FACTORY | INTERNAL | QUOTE | AWARD | QUOTE_ONLY
    svg: object = ""   # SVG text, or a callable(ctx) -> SVG text for pages that carry a per-copy variation


def page_tier(audience):
    """the lowest tier a page is visible to (FACTORY = AWARD, legacy)"""
    return AWARD if audience == FACTORY else audience


def tier_pages(pages, tier):
    """the pages a tier's copy carries, in KINDS order. QUOTE_ONLY pages are in the quote copy only; INTERNAL = every
    page except QUOTE_ONLY ones (the internal copy is the full pack, unchanged)."""
    out = []
    for p in pages:
        t = page_tier(p.audience)
        if t == QUOTE_ONLY:
            keep = tier == QUOTE
        else:
            keep = t in TIER_RANK and TIER_RANK[t] <= TIER_RANK[tier]
        if keep:
            out.append(p)
    return out if tier == INTERNAL else sorted(out, key=lambda p: KIND_ORDER.get(p.kind, 99))


# Quote tier (spec §1a): the only kinds a quote copy may carry, and the ones it must carry.
QUOTE_ALLOWED = {"cover", "quote_sheet", "flats", "measurements", "bom", "construction", "labels_packing",
                 "decoration_spec", "factory_questions"}
QUOTE_REQUIRED = {"cover", "quote_sheet", "flats", "measurements", "bom", "construction", "labels_packing",
                  "factory_questions"}


def tier_gate(pages, tier, decorated=True):
    """G8 page-kind half, tier-aware ([] = pass). quote: only QUOTE_ALLOWED kinds, every QUOTE_REQUIRED kind (+
    decoration_spec when decorated); never pattern / artwork_* / internal kinds. award: the legacy summary_gate rule
    (FACTORY-tagged projects build as award unchanged), and no quote_sheet."""
    probs = [s for s in _tag_problems(pages)]
    sel = [p for p in tier_pages(pages, tier)]
    have = {p.kind for p in sel}
    if tier == QUOTE:
        for p in sel:
            if p.kind not in QUOTE_ALLOWED:
                probs.append(f"{p.id}: kind {p.kind!r} is not allowed in a quote copy")
        need = set(QUOTE_REQUIRED) | ({"decoration_spec"} if decorated else set())
    elif tier == AWARD:
        for p in sel:
            if p.kind in INTERNAL_KINDS:
                probs.append(f"{p.id}: kind {p.kind!r} is internal-only but tagged {p.audience}")
            if p.kind == "quote_sheet":
                probs.append(f"{p.id}: quote_sheet belongs to the quote copy only")
        need = {k.key for k in KINDS if k.required == "always" or (k.required == "decorated" and decorated)}
    else:
        raise ValueError(f"tier_gate: tier {tier!r} (quote | award)")
    for k in KINDS:
        if k.key in need and k.key not in have:
            probs.append(f"missing {tier} page kind {k.key!r} ({k.need})")
    idx = [KIND_ORDER.get(p.kind, -1) for p in sel]
    if idx != sorted(idx):
        probs.append(f"{tier} pages out of order: " + " ".join(f"{p.id}:{p.kind}" for p in sel))
    return probs


def _tag_problems(pages):
    probs = []
    for p in pages:
        if p.audience not in AUDIENCES:
            probs.append(f"{p.id}: audience {p.audience!r} ({' | '.join(AUDIENCES)})")
        if p.kind not in KIND_ORDER and p.kind not in INTERNAL_KINDS:
            probs.append(f"{p.id}: unknown kind {p.kind!r}")
        if p.audience not in (INTERNAL,) and p.audience in AUDIENCES and p.kind in INTERNAL_KINDS:
            probs.append(f"{p.id}: kind {p.kind!r} is internal-only but tagged {p.audience}")
    return probs


def summary_gate(pages, decorated=True):
    """Problems with the factory page set ([] = pass): a required kind missing, an internal-only kind or an unknown
    kind tagged factory, a bad audience tag, factory pages out of KINDS order."""
    probs = []
    for p in pages:
        if p.audience not in AUDIENCES:
            probs.append(f"{p.id}: audience {p.audience!r} (factory | internal)")
        if p.kind not in KIND_ORDER and p.kind not in INTERNAL_KINDS:
            probs.append(f"{p.id}: unknown kind {p.kind!r}")
        if p.audience in (FACTORY, QUOTE, AWARD, QUOTE_ONLY) and p.kind in INTERNAL_KINDS:
            probs.append(f"{p.id}: kind {p.kind!r} is internal-only but tagged factory")
    fac = [p for p in pages if p.audience == FACTORY]
    have = {p.kind for p in fac}
    for k in KINDS:
        if (k.required == "always" or (k.required == "decorated" and decorated)) and k.key not in have:
            probs.append(f"missing factory page kind {k.key!r} ({k.need})")
    idx = [KIND_ORDER.get(p.kind, -1) for p in fac]
    if idx != sorted(idx):
        probs.append("factory pages out of order: " + " ".join(f"{p.id}:{p.kind}" for p in fac))
    return probs


def price_patterns():
    """G4 (spec §3): a price in any currency or per-unit form, or the words that state our own number (the word patterns are
    case-insensitive; currency codes and RRP / MSRP are matched as written).
    Built so a quote sheet's blanks ("Unit price (USD): ______", "300 pcs", "retail-ready polybag") never hit."""
    cur = r"(?:USD|EUR|RMB|CNY|HKD)"
    num = r"\d+(?:[.,]\d+)?"
    return [
        r"\$ ?\d", r"US\$", cur + r" ?\d", r"[¥€£] ?\d",
        num + r" ?(?:USD|EUR|RMB|CNY|元|€|¥|dollars?\b|euros?\b)",
        num + r" ?/ ?(?:pcs|pc|piece|unit)\b", r"\bper (?:piece|pc|unit) \$?\d",
        r"\bFOB ?\$?\d", r"\bEXW ?\$?\d",
        r"(?i:\btarget price\b)", r"(?i:\bunit cost\b)", r"(?i:\blanded cost\b)", r"(?i:\bour margin\b)",
        r"(?i:\bretail price\b)", r"\bRRP\b", r"\bMSRP\b",
    ]


def factory_pages(pages):
    """the factory pages, in KINDS order (stable within a kind)"""
    fac = [p for p in pages if p.audience == FACTORY]
    return sorted(fac, key=lambda p: KIND_ORDER.get(p.kind, 99))


# ---------------------------------------------------------------- leak patterns
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
# Internal wording that must never reach a factory: who decided, when, how we checked it, where our files live.
BASE_PATTERNS = [
    r"[Ff]ounder", r"\bCEO\b", r"Claude", r"\bagent\b", r"\bsession\b", r"\bPR ?#\d", r"\breviewer\b",
    r"LESSONS", r"\b[A-Z]\d{1,2} rule\b", r"\bA1\d\b", r"ENGINE_NOTES", r"\b[Ee]ngine\b",
    r"\bgates?\b", r"\bIoU\b", r"motif_match", r"centreline gate", r"read[- ]back", r"\bQA\b", r"PASS\b", r"FAIL\b",
    r"\.py\b", r"\.json\b", r"\.pkl\b", r"\binputs/", r"\bout/", r"\bprojects/",
    r"licen[cs]e risk", r"licensed character", r"\bPLM\b", r"\bpipeline\.", r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-",
    r"Generated, not traced", r"\bas before\b",
    r"\b[a-z]+_[a-z]+ [\d.]+ ?(?:->|-›|→)", r"\b\d+(?:\.\d+)?(?: mm)? ?(?:->|-›|→) ?\d",   # "name_chihiro 0.9 -> 0.85": layer ids, before -> after
    r"\b\d{1,2} " + _MON + r"\b(?! \d{4})",     # a decision date ("founder 19 Oct"); a full build date "22 Oct 2026" is fine
]


def rev_pattern(current_rev):
    """any revision name other than the current one ("Rev A", "Rev B6" when current is "Rev B8") = Rev history"""
    cur = re.escape(current_rev.split()[-1])
    return rf"\bRev (?!{cur}\b)[A-Z]\d*\b|\bfrom Rev\b|\bwas \d+\)"


def _norm(tx):
    return re.sub(r"\s+", " ", tx)


def pdf_texts(pdf):
    """text layer of each page of a rendered PDF (whitespace collapsed)"""
    from pypdf import PdfReader
    return [_norm(pg.extract_text() or "") for pg in PdfReader(pdf).pages]


def file_text(path):
    """everything a recipient can read in a file we ship: the text of .txt/.svg/.md; for .pdf/.ai the text layer PLUS the
    document info, the XMP author/title/tool fields and the PostScript '%%' header lines (Illustrator writes
    '%%For: (<user name>)' there)"""
    if not path.lower().endswith((".pdf", ".ai")):
        return open(path, encoding="utf-8", errors="replace").read()
    from pypdf import PdfReader
    r = PdfReader(path)
    meta = " ".join(f"{k} {v}" for k, v in (r.metadata or {}).items())
    raw = open(path, "rb").read().decode("latin-1")
    # XMP: the fields a person can read (author, title, tool) — not the instance uuids or the base64 thumbnail
    xmp = " ".join(re.sub(r"<[^>]+>", " ", v) for _, v in
                   re.findall(r"<((?:dc|pdf|photoshop):\w+|xmp:CreatorTool)\b[^>]*>(.*?)</\1>", raw, re.S))
    dsc = " ".join(re.findall(r"^%%\w+:.*$", raw, re.M))
    return _norm(" ".join(pdf_texts(path)) + " " + meta + " " + xmp + " " + dsc)


def strip_creator(path, who=b"Haki"):
    """overwrite the user name Illustrator / Acrobat leave in a shipped .ai / .pdf ('%%For: (Jane Doe)', /Author (...),
    XMP dc:creator) in place, padded with spaces to the same byte length so the PDF xref offsets stay valid.
    Returns how many fields changed."""
    raw = open(path, "rb").read()

    def same(m):
        n = len(m.group(2))
        return m.group(1) + (who[:n] + b" " * max(0, n - len(who))) + m.group(3)
    n = 0
    for pat in (rb"(%%For: \()([^)]*)(\))", rb"(/Author ?\()([^)]*)(\))", rb"(<dc:creator>\s*<rdf:Seq>\s*<rdf:li>)([^<]*)(</rdf:li>)"):
        raw, k = re.subn(pat, same, raw)
        n += k
    if n:
        open(path, "wb").write(raw)
    return n


def scan(texts, patterns):
    """[(page_no, pattern, snippet)] for every pattern hit; texts = one string per page (or one string)"""
    if isinstance(texts, str):
        texts = [texts]
    hits = []
    for i, tx in enumerate(texts, 1):
        tx = _norm(tx)
        for pat in patterns:
            for m in re.finditer(pat, tx):
                hits.append((i, pat, tx[max(0, m.start() - 40): m.end() + 40]))
    return hits


def leak_gate(factory_text, internal_text, extra_patterns=(), current_rev=None, patterns=None, min_chars=40, image_only=()):
    """Red-then-green text gate. The same pattern list must find hits in the INTERNAL copy (else the gate is blind —
    a typo'd pattern or an empty text layer) and none in the FACTORY copy.
    The factory side can be blind too: a page whose text layer is empty (outlined text, a page that is one image) passes
    any pattern list. Every factory page / file needs >= min_chars of text unless it is listed in image_only (1-based
    page numbers, or names when factory_text is a {name: text} dict) — list a page there only after a human read it.
    factory_text / internal_text: a string, a list of page strings (pdf_texts()) or a {name: text} dict.
    Returns dict(ok, blind, empty, factory_hits, internal_hits, factory=[...], internal_sample=[...], patterns=[...])."""
    pats = list(BASE_PATTERNS if patterns is None else patterns) + list(extra_patterns)
    if current_rev:
        pats.append(rev_pattern(current_rev))
    if isinstance(factory_text, str):
        factory_text = [factory_text]
    named = dict(factory_text) if isinstance(factory_text, dict) else {i: tx for i, tx in enumerate(factory_text, 1)}
    if isinstance(internal_text, dict):
        internal_text = list(internal_text.values())
    empty = [k for k, tx in named.items() if len(_norm(tx or "").strip()) < min_chars and k not in set(image_only)]
    if not named:
        empty = ["<no factory text at all>"]
    fh = [(k, pat, snip) for k, tx in named.items() for _, pat, snip in scan(tx or "", pats)]
    ih = scan(internal_text, pats)
    blind = not ih
    return dict(ok=not fh and not blind and not empty, blind=blind, empty=empty, factory_hits=len(fh), internal_hits=len(ih),
                factory=[list(h) for h in fh][:80], internal_sample=[list(h) for h in ih][:10], patterns=pats)


# ---------------------------------------------------------------- scrub a factory page
# (regex, replacement); replacement None = drop the whole <text> element. Applied in order to each <text>'s content.
BASE_SCRUB = [
    (r"\bfounder spec(?: \d{1,2} " + _MON + r")?", "Haki spec"),
    (r"(?i)\bconfirmed by the founder(?: \d{1,2} " + _MON + r")?", "confirmed"),
    (r"[,;]?\s*\bfounder(?: change)? \d{1,2} " + _MON + r"\b", ""),             # "shape = the 02 konpeito, founder 20 Oct"
    (r"\b(confirmed|CONFIRMED) \d{1,2} " + _MON + r"\b", r"\1"),                # "placement confirmed 19 Oct"
    (r"\s*\((?:confirmed )?(?:by the )?founder(?:'s)?[^()]*\)", ""),          # "(founder 20 Oct)", "(confirmed by the founder 21 Oct)"
    (r"\bfounder confirmed(?: \d{1,2} " + _MON + r")?", "confirmed"),
    (r"\s*\((?:confirmed )?\d{1,2} " + _MON + r"\)", ""),                      # "(19 Oct)", "(confirmed 19 Oct)"
    (r"\bread[- ]back numbers\b", "file numbers"),
    (r"\bread back from\b", "counted from"),
    (r"\(read back from the DST\)", "(from the DST)"),
    (r"\s*\(factory\.json\)", ""),
    (r"^Generated, not traced: .*", None),
    (r"^\(?(?:placement |move )?(?:confirmed|CONFIRMED)\)?\.?$", None),     # a status word alone: decision history, or the
]                                                                              # tail of a wrapped line whose head was dropped


def _tidy(s):
    s = re.sub(r"\(\s*[;:,]?\s*\)", "", s)                  # "labels ()" left by a removed "(founder 22 Oct)"
    s = re.sub(r"\(\s*[;:,]\s*", "(", s)                       # "(; care label ..." / "(: soot sprites ..."
    s = re.sub(r"\s+([,;])", r"\1", re.sub(r"  +", " ", s))
    s = re.sub(r"\s+\.(\s|$)", r".\1", s)
    s = re.sub(r"\s*[—–]\s*$", "", s)                           # "... (garment factory) — founder 19 Oct" -> no dangling dash
    return s.strip()


def scrub_text(s, rules):
    """apply the rewrite rules in order, tidying the leftovers after each one; a drop rule (replacement None) is
    tested on the raw text AND on the result, so "move CONFIRMED (founder 21 Oct)" -> "move CONFIRMED" still meets an
    anchored drop rule. None = drop the line."""
    drops = [pat for pat, rep in rules if rep is None]
    if any(re.search(p, s) for p in drops):
        return None
    for pat, rep in rules:
        if rep is not None:
            s = _tidy(re.sub(pat, rep, s))
    if any(re.search(p, s) for p in drops):
        return None
    return s if s and s not in ".,;:" else None


def scrub_svg(svg, rules):
    """rewrite the text of every <text> element with rules; a rule with replacement None drops the element.
    Only <text> content changes: geometry, images and layout stay as built."""
    def one(m):
        inner = m.group(2)
        if "<" in inner:                       # tspans etc.: leave to the gate
            return m.group(0)
        out = scrub_text(html.unescape(inner), rules)
        return "" if out is None else m.group(1) + html.escape(out, quote=False) + m.group(3)
    return re.sub(r"(<text\b[^>]*>)(.*?)(</text>)", one, svg, flags=re.S)
