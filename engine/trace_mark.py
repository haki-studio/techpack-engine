"""trace_mark: which factory's copy is this? (docs/QUOTE_PACK_SPEC.md §2, LESSONS E16)

Give it a leaked file (our PDF, a zip, a DST/PES/SVG/DXF/PNG from an award pack) or text someone re-typed from one
(a Taobao listing, a forwarded WeChat message). It finds a copy code and looks it up in every register of the private
store, then corroborates (or, with no code, identifies) from the copy's harmless variation fingerprint: which QC
wording, the optional questions' order, the element label style.

    python engine/trace_mark.py <file or text file> [--private DIR]
    trace(path_or_text, store) -> dict(code, factory_id, legal_name, style, tier, how, evidence, candidates)
"""
import argparse
import io
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_pack as QP                      # noqa: E402

CODE = r"[0-9A-HJKMNP-TV-Z]{6}"
_CODE_PATS = [rf"(?i)\bhk[\s\-_.]*[qa][\s\-_.]*({CODE})\b", rf"(?i)\bcopy[\s:#]*({CODE})\b",
              rf"(?i)\blot[\s:#]*({CODE})\b", rf"<dc:identifier>\s*({CODE})\s*<", rf"HAKI-COPY[\s:]*({CODE})"]
_LABEL = re.compile(r"(?i)\b(e)(-?)(\d+)\s*[·.\-:]?\s*(?:embroidery|chenille|puff|jacquard|print|applique|patch)")


def _flat(s):
    return re.sub(r"[^0-9a-z]+", " ", s.lower()).strip()


def texts_of(src):
    """(text, header codes) from a path or a literal string"""
    if not (isinstance(src, (str, os.PathLike)) and os.path.isfile(src)):
        return str(src), []
    path = str(src)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".zip":
        out, codes = [], []
        with zipfile.ZipFile(path) as z, __import__("tempfile").TemporaryDirectory() as td:
            for n in z.namelist():
                if n.endswith("/"):
                    continue
                p = os.path.join(td, os.path.basename(n))
                open(p, "wb").write(z.read(n))
                t, c = texts_of(p)
                out.append(t)
                codes += c
        return "\n".join(out), codes
    codes = []
    m = QP.readback_mark(path) if ext in (".dst", ".pes", ".svg", ".dxf", ".png", ".pdf") else None
    if m:
        codes.append(m)
    if ext == ".pdf":
        from factory_copy import file_text
        return file_text(path), codes
    raw = open(path, "rb").read()
    return raw.decode("utf-8", errors="replace"), codes


def find_codes(text):
    out = []
    for p in _CODE_PATS:
        out += [m.group(1).upper() for m in re.finditer(p, text)]
    return list(dict.fromkeys(out))


def fingerprint_score(row, text):
    """(score, evidence): how many of the copy's 3 variation picks the text shows"""
    fp = row.get("fingerprint") or {}
    ft = _flat(text)
    ev, score = [], 0
    qn = fp.get("qc_note")
    if qn and _flat(qn) and _flat(qn) in ft:
        score += 1
        ev.append("QC wording matches")
    qs = fp.get("questions") or []
    if len(qs) >= 2:
        pos = [ft.find(_flat(q)) for q in qs]
        if all(p >= 0 for p in pos) and pos == sorted(pos):
            score += 1
            ev.append("question order matches")
    ls = fp.get("label_style")
    if ls is not None:
        seen = {(m.group(2), len(m.group(3)) == 2 and m.group(3).startswith("0")) for m in _LABEL.finditer(text)}
        style = {0: ("", False), 1: ("", True), 2: ("-", False)}[ls]
        if seen and seen == {style}:
            score += 1
            ev.append(f"label style {QP.LABEL_STYLES[ls]}")
    return score, ev


def trace(src, store):
    text, header = texts_of(src)
    rows = [r for reg in store.all_registers() for r in reg.rows()]
    by_code = {r["copy_code"]: r for r in rows}
    codes = [c for c in header + find_codes(text) if c in by_code]
    if codes:
        r = by_code[codes[0]]
        sc, ev = fingerprint_score(r, text)
        how = "header" if codes[0] in header else "code in text"
        return dict(code=r["copy_code"], factory_id=r["factory_id"], legal_name=r["factory_legal_name"],
                    style=r["style"], tier=r["tier"], how=how, evidence=[f"copy code {codes[0]} ({how})"] + ev,
                    corroboration=sc, candidates=[])
    scored = sorted(((fingerprint_score(r, text), r) for r in rows if r.get("status") in ("passed", "built")),
                    key=lambda t: -t[0][0])
    if not scored or scored[0][0][0] < 2:
        return dict(code=None, factory_id=None, legal_name=None, style=None, tier=None, how="none",
                    evidence=["no copy code and fewer than 2 variation picks match"], corroboration=0,
                    candidates=[(r["copy_code"], s[0]) for s, r in scored[:5]])
    top = scored[0][0][0]
    tied = [r for s, r in scored if s[0] == top]
    if len(tied) > 1 and len({r["factory_id"] for r in tied}) > 1:
        return dict(code=None, factory_id=None, legal_name=None, style=None, tier=None, how="ambiguous",
                    evidence=[f"{len(tied)} copies match {top} picks"], corroboration=top,
                    candidates=[(r["copy_code"], top) for r in tied])
    (sc, ev), r = scored[0]
    return dict(code=r["copy_code"], factory_id=r["factory_id"], legal_name=r["factory_legal_name"],
                style=r["style"], tier=r["tier"], how="fingerprint", evidence=ev, corroboration=sc, candidates=[])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src")
    ap.add_argument("--private", default=None)
    a = ap.parse_args(argv)
    res = trace(a.src, QP.PrivateStore(a.private))
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0 if res["code"] else 1


if __name__ == "__main__":
    sys.exit(main())
