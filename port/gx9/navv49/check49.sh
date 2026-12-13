#!/bin/sh
# check49.sh -- navv49's gate, in the order reports/fuse-2026-12-13.md quotes it.
#
#   1  test_navv49_fuse.py (270)   THE NEW MECHANISM: placement, record, gate, the 3-crash loop,
#                                  the fused-state audits (empty store audit / zero tasks / zero
#                                  hooks / no paint), proof windows, recovery, torn records,
#                                  rollback, the DRAM canaries, edge cases, source audit
#   2  test_navv43_equiv.py (182)  AWAY=0 == navv46, byte for byte, 14 scenarios -- UNCHANGED and
#                                  with ZERO expected reds: navv49's normal flight does no card I/O
#                                  and prints no new token, which is what the RAM-counter design buys
#   3  test_navv44_install.py (115) install + final on every card shape (run from navv44/)
#   4  test_navv43_live.py (131)    the delivery card is read whole and the LUT engine is live
#   4b test_navv43_grid.py (315)    the film picker
#   4c test_navv43_fix.py (111)     press/hold/OSD
#   4d test_navv43_cfg.py (83)      the CFG buffer
#   4e test_navv43_kp.py (126)      the fast key sampler
#   5  test_navv43_io.py (50)       ONE EXPECTED RED, named below (inherited from navv46)
#   6  test_navv43_merge.py (225)   ONE EXPECTED RED, named below (inherited from navv46)
#   7  test_navv45_order.py (43)    ONE EXPECTED RED, named below (inherited from navv46)
#   8  bisect_navv44.py (57)        navv44's historical diagnosis, unchanged
#
# EXACTLY THREE EXPECTED REDS, all inherited from navv46:
#   R2 io     "the only card I/O in the whole path happened OUTSIDE the exchanges"  -- navv46
#      removed the AWAY watchdog's card probe on purpose; the assertion that some I/O exists is
#      false by design (navv46's check46 names the same red).
#   R1 merge  "nova_wd_task does its work BEFORE dly_tsk" -- navv45 inverted that order on purpose.
#   R3 order  "the added lines are the comment + the wdboot= diagnostic" -- navv45's own
#      single-line audit; navv49 adds the fuse integration, so the audit cannot hold.  The
#      equivalent claim for navv49 is test_navv49_fuse.py F15 (the single-variable tree audit).
# Any OTHER failure fails the gate.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$HERE/out/navv49.sealed.bin
NM=$HERE/out/navanav.nm.txt
V44DIR=$NOVA/port/gx9/navv44
P46=$NOVA/out/GX9LDR_NAVV46.BIN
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
# out/luts is a LIVE workstream output (another agent regenerates the LUT cards while this gate
# runs: mtimes changed under the 2026-12-13 12:51 run and 16 grid checks failed on a moving
# fixture, then 2 different ones on the retry, then 0 on a snapshot).  A gate must not race it:
# snapshot exactly the files these three suites read -- <look>/NOVALUT.BIN -- and point every
# --luts at the snapshot.
LUTS=$NOVA/out/luts
LUTSNAP=$HERE/out/lutsnap
[ -d "$LUTS" ] || { echo "check49: missing $LUTS" >&2; exit 1; }
rm -rf "$LUTSNAP"; mkdir -p "$LUTSNAP"
(cd "$LUTS" && find . -name NOVALUT.BIN -print | while IFS= read -r f; do
   mkdir -p "$LUTSNAP/$(dirname "$f")"; cp "$f" "$LUTSNAP/$f"; done)
N=$(find "$LUTSNAP" -name NOVALUT.BIN | wc -l)
echo "check49: LUT snapshot at $LUTSNAP ($N NOVALUT.BIN files, taken from the live tree)"
note_red() {                       # $1 = suite label, $2 = the one expected red, $3 = output
  if echo "$3" | grep -q "^FAILED: $2\|^  FAILED: $2"; then
    echo "  -> EXPECTED RED ($1): $2"
  else
    echo "*** FAILED: $1's single failure is NOT the expected red ($2)"; fail=1
  fi
}

run "1 navv49 fuse suite (270) -- the new mechanism, measured" "$PY" -B "$HERE/test_navv49_fuse.py" \
    --bin "$BIN" --parent "$P46"

run "2 AWAY=0 == navv46, 14 scenarios (182) -- zero expected reds" "$PY" -B "$HERE/test_navv43_equiv.py" \
    --bin "$BIN" --parent "$P46" --parent-nm ../navv46/out/navanav.nm.txt

run "3 navv44 install + final (115)" sh -c "cd '$V44DIR' && '$PY' -B test_navv44_install.py \
    --bin '$BIN' --nm '$NM'"

run "4a navv43 liveness (131)" "$PY" -B "$HERE/test_navv43_live.py" --bin "$BIN" --nm "$NM" \
    --cardconf "$HERE/cardconf" --luts "$LUTSNAP" --parent "$P40" --parent-nm ../navv40/out/navanav.nm.txt
run "4b navv43 film grid (315)" "$PY" -B "$HERE/test_navv43_grid.py" --bin "$BIN" --nm "$NM" \
    --chart "$HERE/swatch_chart.h" --pack "$NOVA/out/NOVALANG_NAVV43.BIN" --luts "$LUTSNAP"
run "4c navv43 press/hold/OSD (111)" "$PY" -B "$HERE/test_navv43_fix.py" --bin "$BIN" --nm "$NM"
run "4d navv43 CFG buffer (83)" "$PY" -B "$HERE/test_navv43_cfg.py" --bin "$BIN" --parent "$P40"
run "4e navv43 key sampler (126)" "$PY" -B "$HERE/test_navv43_kp.py" --bin "$BIN" --nm "$NM"

# ---- the three inherited expected reds ---------------------------------------------------------
echo ""
echo "== 5 navv43 film I/O moved out (50) -- R2 is navv46's"
IO_OUT=$("$PY" -B "$HERE/test_navv43_io.py" --bin "$BIN" --nm "$NM" --luts "$LUTSNAP" 2>&1) || true
echo "$IO_OUT" | grep -E "^FAIL|^\s*\[FAIL\]|^\s*-\s" | head -3 || true
if echo "$IO_OUT" | grep -q "^FAIL -- 1/50 checks failed:"; then
  if echo "$IO_OUT" | grep -q "the only card I/O in the whole path happened OUTSIDE the exchanges"; then
    echo "  -> EXPECTED RED (io): the only card I/O outside the exchanges is gone BY DESIGN (navv46)"
  else
    echo "*** FAILED: the io suite's single failure is NOT the expected probe pin"; fail=1
  fi
else
  echo "*** FAILED: io suite did not report exactly 1/50 failures"; fail=1
fi

echo ""
echo "== 6 navv43 merge (225) -- R1 is navv45's own ordering pin"
MERGE_OUT=$("$PY" -B "$HERE/test_navv43_merge.py" --bin "$BIN" --nm "$NM" \
            --disasm "$HERE/out/navanav.disasm.txt" 2>&1) || true
echo "$MERGE_OUT" | grep -E "^SUMMARY|^\s*\[FAIL\]" || true
if echo "$MERGE_OUT" | grep -q "^SUMMARY checks=225 fails=1"; then
  note_red merge "W: nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk -- one scheduling is enough" "$MERGE_OUT"
else
  echo "*** FAILED: merge suite did not report checks=225 fails=1"; fail=1
fi

echo ""
echo "== 7 navv45 order probe (43) -- R3 is navv45's 'one line' audit"
ORD_OUT=$("$PY" -B "$HERE/test_navv45_order.py" --bin "$BIN" --nm "$NM" \
          --v44 "$NOVA/out/GX9LDR_NAVV44.BIN" --v44-nm "$V44DIR/out/navanav.nm.txt" 2>&1) || true
echo "$ORD_OUT" | grep -E "^SUMMARY|^\s*\[FAIL\]" || true
if echo "$ORD_OUT" | grep -q "^SUMMARY checks=43 fails=1"; then
  note_red order "the added lines are the comment + the wdboot= diagnostic, the removed ones are the old line" "$ORD_OUT"
else
  echo "*** FAILED: order probe did not report checks=43 fails=1"; fail=1
fi

run "8 navv44's own diagnosis, unchanged (57)" sh -c "cd '$V44DIR' && '$PY' -B bisect_navv44.py"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check49: FAIL"
  exit 1
fi
echo "check49: PASS -- 1708 assertions, 1705 green, 3 expected reds named above."
echo "          THE NEW MECHANISM: three unproven boots make the fourth install NOTHING -- empty"
echo "          store audit, zero acre_tsk, zero hooks, zero dly_tsk, not one framebuffer byte --"
echo "          and the RAM record at 0x00B2F000 is outside the loader's 1 MiB window, so it"
echo "          survives the reload the reset performs.  A proved flight (30 s/120 exchanges, or"
echo "          the normal release) clears it; a:\\NOVAFUSE.OK or Fn2+SET recovers it."
echo "          AWAY=0 is still navv46's byte for byte in all 14 scenarios, I/O counters included,"
echo "          because a normal boot does no fuse card I/O at all."
