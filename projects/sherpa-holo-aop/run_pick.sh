#!/bin/bash
# On the founder's pick: ONE command from the picked mockup to the factory pack zip (RFQ + internal PDFs + print files).
#   bash projects/sherpa-holo-aop/run_pick.sh <path-to-picked-mockup.png> [--no-api]
# Local only: numpy / PIL / scipy / cairosvg. No Anthropic, OpenAI, Gemini or other image/API call anywhere in this
# pipeline; --no-api is accepted (and enforced by tests/test_sherpa_aop.py), it changes nothing.
# Trim colours: projects/sherpa-holo-aop/inputs/trims.json (founder pick 11 Dec 2026: all black, charcoal collar lining).
set -eo pipefail
START=$(date +%s.%N)
MOCK=""; NOAPI=0
for a in "$@"; do case "$a" in --no-api) NOAPI=1 ;; -*) echo "unknown flag $a" >&2; exit 2 ;; *) MOCK="$a" ;; esac; done
[ -n "$MOCK" ] && [ -f "$MOCK" ] || { echo "usage: bash projects/sherpa-holo-aop/run_pick.sh <picked-mockup.png> [--no-api]" >&2; exit 2; }
MOCK="$(cd "$(dirname "$MOCK")" && pwd)/$(basename "$MOCK")"
[ "$NOAPI" = 1 ] && echo "[WARNING] Anthropic API disabled — using mock responses (this pipeline makes no API calls at all)"
# a 96-core box: numpy / BLAS thread pools on every core made one flats render take 90 s of system time instead of 9 s
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}" OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-2}" MKL_NUM_THREADS="${MKL_NUM_THREADS:-2}"
export USE_ANTHROPIC_API=false
cd "$(dirname "$0")/../.."; ENVLOG=$(mktemp); source scripts/env.sh projects/sherpa-holo-aop >"$ENVLOG"
grep -i "warning" "$ENVLOG" >&2 || true; rm -f "$ENVLOG"            # e.g. "engine deps missing": say it, never swallow it
rm -rf out/pages out/print out/pkg
step() { local t0; t0=$(date +%s.%N); "$@"; printf '  [%5.1fs] %s\n' "$(echo "$(date +%s.%N) - $t0" | bc)" "$*"; }
step python3 derive_tile.py "$MOCK"
step python3 pattern_aop.py qa dxf pdf png >/dev/null
step python3 flats.py
step python3 print_files.py
PACK_PREVIEWS="${PACK_PREVIEWS:-0}" step python3 pack.py
# engineered picks: the full size set of panel print files = python3 print_files.py --all-sizes (about +1 min)
step python3 finish.py | tee out/finish.log
ZIP=$(grep '^PACK ZIP:' out/finish.log | awk '{print $3}')
EL=$(echo "$(date +%s.%N) - $START" | bc)
echo "PACK ZIP: $ZIP"
printf 'ELAPSED: %.1f s (pick -> pack zip)\n' "$EL"
