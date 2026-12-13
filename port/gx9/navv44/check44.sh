#!/bin/sh
# check44.sh -- navv44's gate, in the order the report quotes it.
#
#   1. bisect_navv44.py        the diagnosis (57): what navv43 added, which delta moves the clock
#   2. test_navv44_install.py  the deliverable property (115): install is reached on five card
#                              shapes and ALWAYS finishes with a when=final line
#   3. navv43's own suites, run UNCHANGED against navv44 -- the "only one thing changed" evidence
#
# test_navv43_p1.py is deliberately NOT in this list: it asserts cardsettle_ms == "4000",
# i.e. it certifies the very 4 s park that killed the flight.  test_navv44_install.py's group M
# proves that by running the same scenario on both BINs.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$OUT/navv44.sealed.bin
NM=$OUT/navanav.nm.txt
PARENT40=$NOVA/out/GX9LDR_NAVV40.BIN
PARENT42=$NOVA/out/GX9LDR_NAVV42.BIN
PARENT42_NM=$NOVA/port/gx9/navv42/out/navanav.nm.txt
PARENT40_NM=$NOVA/port/gx9/navv40/out/navanav.nm.txt

fail=0
run() {
  name=$1; shift
  echo ""
  echo "=================================================================="
  echo "== $name"
  echo "=================================================================="
  if "$@"; then :; else echo "*** FAILED: $name"; fail=1; fi
}
PY=${PY:-python}

run "1 bisect (diagnosis)"                 "$PY" -B bisect_navv44.py
run "2 navv44 install + final (115)"       "$PY" -B test_navv44_install.py --bin "$BIN" --nm "$NM"
run "3a navv43 liveness (131)"             "$PY" -B test_navv43_live.py --bin "$BIN" --nm "$NM" \
      --cardconf "$HERE/cardconf" --luts "$NOVA/out/luts" \
      --parent "$PARENT40" --parent-nm "$PARENT40_NM"
run "3b navv43 AWAY=0 equivalence (182)"   "$PY" -B test_navv43_equiv.py --bin "$BIN" \
      --parent "$PARENT42" --parent-nm "$PARENT42_NM"
run "3c navv43 film grid (315)"            "$PY" -B test_navv43_grid.py --bin "$BIN" --nm "$NM" \
      --chart swatch_chart.h --pack "$NOVA/out/NOVALANG_NAVV43.BIN" --luts "$NOVA/out/luts"
run "3d navv43 fix: press/hold/OSD (111)"  "$PY" -B test_navv43_fix.py --bin "$BIN" --nm "$NM"
run "3e navv43 CFG buffer (83)"            "$PY" -B test_navv43_cfg.py --bin "$BIN" --parent "$PARENT40"
run "3f navv43 merge: 3 features (225)"    "$PY" -B test_navv43_merge.py --bin "$BIN" --nm "$NM"
run "3g navv43 key sampler (126)"          "$PY" -B test_navv43_kp.py --bin "$BIN" --nm "$NM"
run "3h navv43 film I/O moved out (50)"    "$PY" -B test_navv43_io.py --bin "$BIN" --nm "$NM" \
      --luts "$NOVA/out/luts"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check44: FAIL"
  exit 1
fi
echo "check44: PASS -- navv44 is navv43 with one bounded card gate, and every navv43 property still holds"
