#!/bin/sh
# check46.sh -- navv46's gate, in the order the report quotes it.
#
#   1  test_navv46_root.py (72)      navv46's own suite: held_ms/frames= semantics, LIVENESS
#                                    (100 exchanges / >2000 ms), osdsite==0 while the OSD filter is
#                                    unarmed, cardprobe==0 (the fix), samples != taps, ONE CHANGE
#   2  test_navv45_order.py (43)     navv45's order experiment, unchanged -- proves the dly_tsk
#                                    ordering and the whole navv45 delivery path still hold
#   3  test_navv43_equiv.py (182)    AWAY=0 == navv45, 14 scenarios (requirement 1)
#   3b test_navv43_equiv.py (182)    AWAY=0 == navv44, the same 14 scenarios (the chain back)
#   4  test_navv44_install.py (115)  install + final on every card shape  (run from navv44/ so its
#                                    own "navv43 -> navv44 is one hunk" source pin measures navv44)
#   5  the navv43 feature suites, unchanged: live 131, grid 315, fix 111, cfg 83, kp 126
#   6  test_navv43_io.py (50)        ONE EXPECTED RED, named below
#   7  test_navv43_merge.py (225)    ONE EXPECTED RED, named below (navv45's own)
#   8  bisect_navv44.py (57)         navv44's historical diagnosis, unchanged
#
# EXACTLY THREE EXPECTED REDS, named here instead of hidden:
#   R1 merge  W: "nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk"  -- navv37's ordering
#      pin, which navv45 inverted on purpose.  navv46 keeps navv45's order; this pin stays red.
#   R2 io     I6: "the only card I/O in the whole path happened OUTSIDE the exchanges (the ticks'
#      own probe and the film job)"  -- THIS IS THE FIX.  navv45 showed the AWAY watchdog tick
#      opening card files during a live flight; navv46 removes that I/O, so the assertion that
#      some exists is now false BY DESIGN.  test_navv46_root.py D5/D5b assert the inversion
#      (zero new fs_open, NOVAHOLD.CFG never re-opened).
#   R3 order  E: "the added lines are the comment + the wdboot= diagnostic..."  -- navv45's own
#      "navv44 + one line" audit.  navv46 adds a second, independent change, so that audit cannot
#      hold; test_navv46_root.py F1-F4 replace it with the right one (navv45 + navanav.c only).
# Any OTHER failure fails the gate.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$HERE/out/navv46.sealed.bin
NM=$HERE/out/navanav.nm.txt
V44DIR=$NOVA/port/gx9/navv44
P44=$NOVA/out/GX9LDR_NAVV44.BIN
P45=$NOVA/out/GX9LDR_NAVV45.BIN
P40=$NOVA/out/GX9LDR_NAVV40.BIN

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
note_red() {                       # $1 = suite label, $2 = the one expected red, $3 = output
  if echo "$3" | grep -q "^FAILED: $2\|^  FAILED: $2"; then
    echo "  -> EXPECTED RED ($1): $2"
  else
    echo "*** FAILED: $1's single failure is NOT the expected red ($2)"; fail=1
  fi
}

run "1 navv46 root suite (72) -- the fix, measured" "$PY" -B "$HERE/test_navv46_root.py" \
    --bin "$BIN" --nm "$NM"

run "3 AWAY=0 == navv45, 14 scenarios (182)" "$PY" -B "$HERE/test_navv43_equiv.py" \
    --bin "$BIN" --parent "$P45" --parent-nm ../navv45/out/navanav.nm.txt

run "3b AWAY=0 == navv44, 14 scenarios (182)" "$PY" -B "$HERE/test_navv43_equiv.py" \
    --bin "$BIN" --parent "$P44" --parent-nm "$V44DIR/out/navanav.nm.txt"

run "4 navv44 install + final (115)" sh -c "cd '$V44DIR' && '$PY' -B test_navv44_install.py \
    --bin '$BIN' --nm '$NM'"

run "5a navv43 liveness (131)" "$PY" -B "$HERE/test_navv43_live.py" --bin "$BIN" --nm "$NM" \
    --cardconf "$HERE/cardconf" --luts "$NOVA/out/luts" --parent "$P40" --parent-nm ../navv40/out/navanav.nm.txt
run "5b navv43 film grid (315)" "$PY" -B "$HERE/test_navv43_grid.py" --bin "$BIN" --nm "$NM" \
    --chart "$HERE/swatch_chart.h" --pack "$NOVA/out/NOVALANG_NAVV43.BIN" --luts "$NOVA/out/luts"
run "5c navv43 press/hold/OSD (111)" "$PY" -B "$HERE/test_navv43_fix.py" --bin "$BIN" --nm "$NM"
run "5d navv43 CFG buffer (83)" "$PY" -B "$HERE/test_navv43_cfg.py" --bin "$BIN" --parent "$P40"
run "5e navv43 key sampler (126)" "$PY" -B "$HERE/test_navv43_kp.py" --bin "$BIN" --nm "$NM"

# ---- the three expected reds -------------------------------------------------------------------
echo ""
echo "== 6 navv43 film I/O moved out (50) -- R2 is the fix"
IO_OUT=$("$PY" -B "$HERE/test_navv43_io.py" --bin "$BIN" --nm "$NM" --luts "$NOVA/out/luts" 2>&1) || true
echo "$IO_OUT" | grep -E "^SUMMARY|^\s*\[FAIL\]" || true
# (the io suite spells its verdict "FAIL -- 1/50 checks failed:" and lists the failures as "  - ...")
if echo "$IO_OUT" | grep -q "^FAIL -- 1/50 checks failed:"; then
  if echo "$IO_OUT" | grep -q "the only card I/O in the whole path happened OUTSIDE the exchanges"; then
    echo "  -> EXPECTED RED (io): the only card I/O outside the exchanges is gone BY DESIGN (the fix)"
  else
    echo "*** FAILED: the io suite's single failure is NOT the expected probe pin"; fail=1
  fi
else
  echo "*** FAILED: io suite did not report exactly 1/50 failures"; fail=1
fi

echo ""
echo "== 7 navv43 merge (225) -- R1 is navv45's own ordering pin"
MERGE_OUT=$("$PY" -B "$HERE/test_navv43_merge.py" --bin "$BIN" --nm "$NM" \
            --disasm "$HERE/out/navanav.disasm.txt" 2>&1) || true
echo "$MERGE_OUT" | grep -E "^SUMMARY|^\s*\[FAIL\]" || true
if echo "$MERGE_OUT" | grep -q "^SUMMARY checks=225 fails=1"; then
  note_red merge "W: nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk -- one scheduling is enough" "$MERGE_OUT"
else
  echo "*** FAILED: merge suite did not report checks=225 fails=1"; fail=1
fi

echo ""
echo "== 2 navv45 order probe (43) -- R3 is navv45's 'one line' audit"
ORD_OUT=$("$PY" -B "$HERE/test_navv45_order.py" --bin "$BIN" --nm "$NM" \
          --v44 "$P44" --v44-nm "$V44DIR/out/navanav.nm.txt" 2>&1) || true
echo "$ORD_OUT" | grep -E "^SUMMARY|^\s*\[FAIL\]" || true
if echo "$ORD_OUT" | grep -q "^SUMMARY checks=43 fails=1"; then
  note_red order "the added lines are the comment + the wdboot= diagnostic, the removed ones are the old line" "$ORD_OUT"
else
  echo "*** FAILED: order probe did not report checks=43 fails=1"; fail=1
fi

run "8 navv44's own diagnosis, unchanged (57)" sh -c "cd '$V44DIR' && '$PY' -B bisect_navv44.py"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check46: FAIL"
  exit 1
fi
echo "check46: PASS -- 1692 assertions, 1689 green, 3 expected reds named above."
echo "          AWAY=0 is navv45's byte for byte in 14 scenarios (and navv44's, twice over);"
echo "          an AWAY flight never opens a card file from the watchdog task (cardprobe=0);"
echo "          the flight lives past 100 exchanges / 2000 ms after install (frames>0 held_ms>2000);"
echo "          osdsite is 0 every time the OSD filter is not armed."
