"""Body-colour helpers shared by every family (tee, thermal, ...): the body's hex and the dark / light rule that picks
the underbase wording and the flat's ink colours. Family-neutral: reads only spec.var['body']."""
from .spec import val

COLOUR_HEX = {"white": "#FCFCFA", "black": "#1C1C1C", "charcoal": "#3A3A3C", "navy": "#1F2A44", "green": "#3B4A35",
              "maroon": "#5A1F28", "sand": "#CDBB9A", "grey": "#9A9A9A"}


def body_hex(spec):
    """the variant's body.hex, else the named colour's hex, else white"""
    b = spec.var["body"]
    return val(b.get("hex")) or COLOUR_HEX.get(str(val(b.get("colour"))).lower(), "#FFFFFF")


def dark(hexc):
    """True for a dark body (luma < 110): white underbase, light line work"""
    h = hexc.lstrip("#"); r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b < 110
