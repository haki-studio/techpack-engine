"""Seed the G5 supplier names (legal name EN + 中文, contacts + nicknames) into the PRIVATE store's suppliers.json.

Input = a JSON export of PLM manufacturers / supplier_profiles produced through the EXISTING read-only route (the
supplier desk's read; no new key). This script holds no key and calls nothing: it only merges a file you already have
into $HAKI_PRIVATE_DIR/suppliers.json (default ~/.haki-private/techpack-engine/), which lives outside git because this
repo is public. Existing entries keep any field the export does not carry.

    python scripts/seed_supplier_names.py export.json [--private DIR] [--dry-run]

Export shape (either list key works): {"manufacturers": [...]} or {"supplier_profiles": [...]}, each row
{slug|key|id, name|legal_name, name_zh|legal_name_zh, contacts: [{name, nicknames}]}.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
import quote_pack as QP                      # noqa: E402


def rows_of(export):
    if isinstance(export, list):
        return export
    out = []
    for k in ("manufacturers", "supplier_profiles", "suppliers"):
        v = export.get(k)
        if isinstance(v, list):
            out += v
    return out


def merge(current, rows):
    out = dict(current)
    for r in rows:
        key = str(r.get("slug") or r.get("key") or r.get("id") or "").strip().lower()
        legal = (r.get("legal_name") or r.get("name") or "").strip()
        if not key or not legal:
            continue
        e = dict(out.get(key, {}))
        e["legal_name"] = legal
        zh = (r.get("legal_name_zh") or r.get("name_zh") or "").strip()
        if zh:
            e["legal_name_zh"] = zh
        cs = [dict(name=c.get("name", ""), nicknames=list(c.get("nicknames") or [])) for c in (r.get("contacts") or [])
              if c.get("name")]
        if cs:
            e["contacts"] = cs
        out[key] = e
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("export")
    ap.add_argument("--private", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        store = QP.PrivateStore(a.private)
    except QP.BuildRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    rows = rows_of(json.load(open(a.export, encoding="utf-8")))
    new = merge(store.suppliers(), rows)
    print(f"{len(rows)} export rows -> {len(new)} suppliers in {store.root}/suppliers.json")
    if not a.dry_run:
        p = os.path.join(store.root, "suppliers.json")
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(new, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, p)
        os.chmod(p, 0o600)
    return 0


if __name__ == "__main__":
    sys.exit(main())
