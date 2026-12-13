#!/bin/sh
# check45.sh -- navv45's gate, in the order the report quotes it.
#
#   1. test_navv45_order.py    the ONE-LINE experiment (43): the disassembly proof, the scheduling
#                              probe (the new assertion: scheduled -> dly_tsk() BEFORE the tick),
#                              the delivery card reaching when=install AND when=final, and the
#                              "only navanav.c/navanav.o moved" evidence
#   2. navv43 AWAY=0 equivalence, run UNCHANGED from port/gx9/navv44/ against navv45 -- but with
#                              --parent = the navv44 BIN, i.e. "AWAY=0 is navv44, byte for byte"
#                              in all fourteen scenarios
#   3. navv44's own install/final suite (115), run UNCHANGED with --bin = navv45
#   4. navv43's eight suites, run UNCHANGED with --bin = navv45, from port/gx9/navv44/
#      (they are navv44's files; nothing in navv44 was edited)
#   5. bisect_navv44.py (57), unchanged: navv44's own diagnosis still holds (navv44 is untouched)
#
# ONE EXPECTED RED, named here instead of hidden: test_navv43_merge.py's group W asserts that
# nova_wd_task() does its work BEFORE dly_tsk().  That assertion IS navv37's defect-1 ordering --
# the exact line navv45 moves -- so it must go red, and only it.  This script requires SUMMARY
# fails=1 with exactly that FAILED line; any other failure fails the gate.
#
# test_navv43_p1.py stays out (it certifies navv43's 4 s park; navv44 removed it for the same
# reason).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$HERE/out/navv45.sealed.bin
NM=$HERE/out/navanav.nm.txt
V44DIR=$NOVA/port/gx9/navv44
PARENT44=$NOVA/out/GX9LDR_NAVV44.BIN
PARENT40=$NOVA/out/GX9LDR_NAVV40.BIN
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

run "1 navv45 order probe (43)" "$PY" -B "$HERE/test_navv45_order.py" \
    --bin "$BIN" --nm "$NM" --v44 "$PARENT44" --v44-nm "$V44DIR/out/navanav.nm.txt"

run "2 AWAY=0 == navv44, 14 scenarios (182)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_equiv.py \
    --bin '$BIN' --parent '$PARENT44' --parent-nm out/navanav.nm.txt"

run "3 navv44 install + final (115)" sh -c "cd '$V44DIR' && '$PY' -B test_navv44_install.py \
    --bin '$BIN' --nm '$NM'"

run "4a navv43 liveness (131)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_live.py \
    --bin '$BIN' --nm '$NM' --cardconf ./cardconf --luts '$NOVA/out/luts' \
    --parent '$PARENT40' --parent-nm '$PARENT40_NM'"

run "4b navv43 film grid (315)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_grid.py \
    --bin '$BIN' --nm '$NM' --chart swatch_chart.h --pack '$NOVA/out/NOVALANG_NAVV43.BIN' \
    --luts '$NOVA/out/luts'"

run "4c navv43 press/hold/OSD (111)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_fix.py \
    --bin '$BIN' --nm '$NM'"

run "4d navv43 CFG buffer (83)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_cfg.py \
    --bin '$BIN' --parent '$PARENT40'"

run "4g navv43 key sampler (126)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_kp.py \
    --bin '$BIN' --nm '$NM'"

run "4h navv43 film I/O moved out (50)" sh -c "cd '$V44DIR' && '$PY' -B test_navv43_io.py \
    --bin '$BIN' --nm '$NM' --luts '$NOVA/out/luts'"

# 4f -- the ONE expected red, checked by name.
echo ""
echo "=================================================================="
echo "== 4f navv43 merge: 3 features (225) -- navv37's ordering pin is the ONE expected red"
echo "=================================================================="
MERGE_OUT=$(cd "$V44DIR" && "$PY" -B test_navv43_merge.py --bin "$BIN" --nm "$NM" \
            --disasm "$HERE/out/navanav.disasm.txt" 2>&1) || true
echo "$MERGE_OUT" | grep -E "^SUMMARY|^  \[FAIL\]|^  FAILED:" || true
WANT="W: nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk"
if echo "$MERGE_OUT" | grep -q "^SUMMARY checks=225 fails=1"; then
  if echo "$MERGE_OUT" | grep -q "FAILED: $WANT"; then
    echo "  -> EXPECTED: 224/225, and the only red is navv37's 'work before the sleep' pin,"
    echo "     which is exactly the line navv45 moves.  No other assertion failed."
  else
    echo "*** FAILED: the merge suite's single failure is NOT the expected ordering pin"; fail=1
  fi
else
  echo "*** FAILED: the merge suite did not report checks=225 fails=1"; fail=1
fi

run "5 navv44's own diagnosis, unchanged (57)" sh -c "cd '$V44DIR' && '$PY' -B bisect_navv44.py"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check45: FAIL"
  exit 1
fi
echo "check45: PASS -- navv45 is navv44 with ONE line moved (dly_tsk before the first tick);"
echo "          AWAY=0 is navv44 byte for byte in fourteen scenarios, the delivery card reaches"
echo "          when=install and when=final, and 1394 of navv44's own 1395 assertions still pass"
echo "          (the 1395th is navv37's 'work before the sleep' pin, which this experiment"
echo "          inverts on purpose: that is the line navv45 moves)."
