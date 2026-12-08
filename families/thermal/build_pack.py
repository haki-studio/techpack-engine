#!/usr/bin/env python3
"""Thermal variant yaml -> full tech pack PDF + page PNGs (until engine/family/build.py dispatches family: thermal).

  python3 families/thermal/build_pack.py families/thermal/variants/cursed-flame-sample.yaml

Output: families/thermal/out/<slug>/<slug>_techpack_<rev>.pdf and pages/*.png. Uses ~/.venvs/techpack if needed."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
try:
    import shapely, cairosvg, yaml, pypdf  # noqa: F401
except ImportError:
    for v in (os.path.join(ROOT, ".venv"), os.path.expanduser("~/.venvs/techpack")):
        py = os.path.join(v, "bin", "python3")
        if os.path.exists(py) and os.path.realpath(sys.prefix) != os.path.realpath(v):
            os.execv(py, [py] + sys.argv)
    sys.exit("engine deps missing: run scripts/setup_wsl.sh (LESSONS E5)")
sys.path.insert(0, HERE)
from thermal_family import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
