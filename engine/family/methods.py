"""Decoration methods (methods.yaml) + one Decoration per entry in a variant's `decorations:` list."""
import os
import yaml
from .spec import V, SpecError, val, is_prop, resolve

HERE = os.path.dirname(os.path.abspath(__file__))
VIEWS = ("front", "back")


def load(path=None):
    return yaml.safe_load(open(path or os.path.join(HERE, "methods.yaml")))


class Decoration:
    """placement in cm on the flat: view front/back; centre_from_cf_cm (+ = wearer's LEFT on a front, wearer's RIGHT on
    a back view = viewer's right, as the engine's garment coords); top_below_hps_cm = top edge of the art below the HPS
    line; width_cm / height_cm = one value or a per-size {S: .., M: ..} map."""

    def __init__(self, d, i, spec):
        p = f"decorations[{i}]"
        self.i, self.d, self.spec = i, d, spec
        self.name = val(d.get("name"), f"Decoration {i + 1}")
        self.code = f"D{i + 1}"
        if "method" not in d: raise SpecError(f"{p} ({self.name}): missing 'method:' — one of {', '.join(spec.methods)}")
        self.method_v = d["method"] if isinstance(d["method"], V) else V(d["method"], path=f"{p}.method")
        m = str(val(self.method_v))
        if m not in spec.methods:
            raise SpecError(f"{p} ({self.name}): unknown method '{m}'. Known methods: {', '.join(spec.methods)} "
                            f"(add a new one to engine/family/methods.yaml)")
        self.method = m
        self.mdef = spec.methods[m]
        self.view = val(d.get("view"), "front")
        if self.view not in VIEWS: raise SpecError(f"{p} ({self.name}): view '{self.view}' — use front or back")
        for k in ("width_cm", "height_cm"):
            if k not in d: raise SpecError(f"{p} ({self.name}): missing '{k}:'")
        tops = [k for k in ("top_below_hps_cm", "top_below_neck_cm") if k in d]
        if len(tops) != 1:
            raise SpecError(f"{p} ({self.name}): give exactly one of top_below_hps_cm (from the HPS line) or "
                            f"top_below_neck_cm (from the CF / CB neck seam, under the rib)")
        self.top_ref = "hps" if tops[0] == "top_below_hps_cm" else "neck"
        self.cx = d.get("centre_from_cf_cm", V(0.0, path=f"{p}.centre_from_cf_cm"))
        self.top, self.w, self.h = d[tops[0]], d["width_cm"], d["height_cm"]
        self.art = d.get("artwork") or {}
        self.colours = d.get("colours") or []
        self.notes = d.get("notes") or []
        self.spec_over = d.get("spec") or {}
        unknown = set(self.spec_over) - set(self.mdef["fields"])
        if unknown:
            raise SpecError(f"{p} ({self.name}): spec field(s) {sorted(unknown)} not defined for method '{m}' "
                            f"(fields: {', '.join(self.mdef['fields'])})")
        self._fields = {}
        pp = d.get("print_page")                       # print-page input json (docs/print-page-input.md); None = no P page
        self.print_input = val(pp) if pp is not None else None
        if self.print_input is not None and not any(fd.get("page") == "print" for fd in self.mdef["fields"].values()):
            raise SpecError(f"{p} ({self.name}): print_page: is only for a method with a print page "
                            f"(screen); method '{m}' has none")
        self._print = None

    @property
    def stub(self): return bool(self.mdef.get("stub"))
    @property
    def label(self): return self.mdef["label"]

    def per_size(self, x, size):
        if isinstance(x, dict):
            if size not in x: raise SpecError(f"{self.code} {self.name}: no value for size {size} in {list(x)}")
            x = x[size]
        return x

    def box_mm(self, size):
        """(x0, y0, x1, y1) of the art box in flat coords (mm; x from CF/CB, y down from the HPS line)"""
        w = float(val(self.per_size(self.w, size))) * 10; h = float(val(self.per_size(self.h, size))) * 10
        cx = float(val(self.per_size(self.cx, size))) * 10; top = float(val(self.per_size(self.top, size))) * 10
        if self.top_ref == "neck": top += self.neck_seam_mm(size)
        return (cx - w / 2, top, cx + w / 2, top + h)

    def neck_seam_mm(self, size):
        """HPS line -> neck seam (under the rib) at CF / CB: neck drop + band height, from the chart"""
        return self.spec.flat(size).neck_seam(self.view == "back")

    def placement_proposed(self):
        return any(is_prop(self.per_size(x, s)) for x in (self.cx, self.top, self.w, self.h) for s in self.spec.sizes
                   if not (isinstance(x, dict) and s not in x))

    @property
    def print_code(self):
        """page code of this decoration's print page (D1 -> P1); None when the variant does not ask for one"""
        return f"P{self.code[1:]}" if self.print_input is not None else None

    def _default(self, fd):
        """a field's default text: by_knit (family blank.knit) / by_body (dark / light body) pick it when they match"""
        txt = fd["default"]
        if fd.get("by_knit"):
            knit = str(val((self.spec.tree.get("blank") or {}).get("knit"), "")).lower()
            txt = next((v for k, v in fd["by_knit"].items() if k.lower() in knit), txt)
        if fd.get("by_body"):
            from .colour import body_hex, dark             # body colour -> dark / light (same rule as the flats)
            txt = fd["by_body"].get("dark" if dark(body_hex(self.spec)) else "light", txt)
        return str(txt)

    def fields(self, page="decoration"):
        """[(label, V)] — the method's spec block for one page ("decoration" = the D page, "print" = the P page).
        Defaults are proposed; variant `spec:` entries override. Print-page lines appear only when the variant asks for
        the print page; then every D-page line they replace points to it, and a value the variant gave for that D key
        (spec: {halftone: ..}) is printed on the P page instead, so the two pages can never show two values."""
        if page not in self._fields:
            from . import factory_profile
            feeds = {}                                  # print_* key -> the D keys it replaces
            if self.print_input is not None:
                for k, fd in self.mdef["fields"].items():
                    if fd.get("page") == "print": feeds[k] = list(fd.get("replaces") or [])
            replaced = {r for rs in feeds.values() for r in rs}
            out = []
            for k, fd in self.mdef["fields"].items():
                if (fd.get("page") or "decoration") != page: continue
                if page == "print" and self.print_input is None: continue
                if page == "decoration" and k in replaced:
                    out.append((fd["label"], V(f"on page {self.print_code} (print page)", path=f"decorations[{self.i}].spec.{k}")))
                    continue
                given = [k] if k in self.spec_over else [r for r in feeds.get(k, []) if r in self.spec_over]
                if given:
                    vs = [x if isinstance(x, V) else V(x) for x in (self.spec_over[g] for g in given)]
                    v = vs[0] if len(vs) == 1 else V("; ".join(str(x.v) for x in vs), any(x.proposed for x in vs),
                                                     None, None, vs[0].path)
                else:
                    txt = self._default(fd).replace("{needles}", str(factory_profile().get("needles", "?")))
                    v = V(txt, True, None, "method default (engine/family/methods.yaml)", f"decorations[{self.i}].spec.{k}")
                out.append((fd["label"], v))
            self._fields[page] = out
        return self._fields[page]

    def method_fields_proposed(self):
        return [v for pg in ("decoration", "print") for _, v in self.fields(pg) if v.proposed]

    def print_data(self):
        """the loaded print-page input (engine/family/print_page.PrintInput), or None"""
        if self.print_input is None: return None
        if self._print is None:
            from .print_page import PrintInput
            self._print = PrintInput(self.print_input, self.spec.var_dir, self)
        return self._print

    def print_proposed(self):
        pi = self.print_data()
        return pi.proposed() if pi else []

    def art_path(self):
        return resolve(val(self.art.get("file")), self.spec.var_dir) if self.art else None
