#!/bin/sh
# check50.sh -- navv50's gate, in the order reports/navv50-2026-12-13.md quotes it.
#
# navv50 = navv47 (boot guard) + navv49 (RAM boot-attempt fuse), both cut from navv46 and merged.
# This gate runs BOTH branches' own suites against the MERGED image, the merge suite that pins the
# required ordering, the AWAY=0 equivalence run, and the inherited feature suites.
#
#   1  test_navv50_merge.py (395)  THE MERGE: order, AWAY=0 == navv46 in six card shapes (masked
#                                  gxld=), fused-state audits, the 7-residue + 3-failure
#                                  interaction, guard-refusal-no-claim, proof, recovery, log fields
#   2  test_navv47_guard.py (306)  navv47's own suite, on the merged image -- 0 expected reds
#   3  test_navv49_fuse.py (270)   navv49's own suite, on the merged image -- ONE expected red:
#                                  F15's tree audit sees build50.sh/check50.sh/the merge suite
#   4  test_navv46_root.py (72)    navv46's suite -- ONE expected red: A2 "t0 and the patch are
#                                  adjacent lines"; navv49's RAM-only claim sits between them by
#                                  design (it must be counted here, it pays no card I/O)
#   5  test_navv43_equiv.py (182)  AWAY=0 == navv46, 14 scenarios -- TWO expected reds in E8: a
#                                  foreign funnel word is refused by the guard before the idgate
#                                  gate (navv47's R4; same verdict, same bytes, different log)
#   6  navv44 install + final (115)
#   7  the navv43 feature suites, unchanged from navv49's gate (live/grid/fix/cfg/kp)
#   8  io (50)        ONE expected red (R2, navv46's own: the AWAY watchdog's card probe is gone)
#   9  merge (225)    TWO expected reds (R1 navv45's ordering pin; R5 the guard's second site O7)
#  10  order (43)     ONE expected red (R3 navv45's single-line audit)
#  11  bisect_navv44.py (57)
#
# Any OTHER failure fails the gate.  Navv46/47/49 are never written: every test file here is a
# byte-identical copy of the branch it came from (see README).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$HERE/out/navv50.sealed.bin
NM=$HERE/out/navanav.nm.txt
V44DIR=$NOVA/port/gx9/navv44
P40=$NOVA/out/GX9LDR_NAVV40.BIN
P44=$NOVA/out/GX9LDR_NAVV44.BIN
P46=$NOVA/out/GX9LDR_NAVV46.BIN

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
# runs).  Snapshot exactly the files the LUT suites read -- <look>/NOVALUT.BIN -- and point every
# --luts at the snapshot.
LUTS=$NOVA/out/luts
LUTSNAP=$HERE/out/lutsnap
[ -d "$LUTS" ] || { echo "check50: missing $LUTS" >&2; exit 1; }
rm -rf "$LUTSNAP"; mkdir -p "$LUTSNAP"
(cd "$LUTS" && find . -name NOVALUT.BIN -print | while IFS= read -r f; do
   mkdir -p "$LUTSNAP/$(dirname "$f")"; cp "$f" "$LUTSNAP/$f"; done)
N=$(find "$LUTSNAP" -name NOVALUT.BIN | wc -l)
echo "check50: LUT snapshot at $LUTSNAP ($N NOVALUT.BIN files, taken from the live tree)"

note_red() {                       # $1 = suite label, $2 = the one expected red, $3 = output
  if echo "$3" | grep -q "FAILED: $2"; then
    echo "  -> EXPECTED RED ($1): $2"
  else
    echo "*** FAILED: $1's single failure is NOT the expected red ($2)"; fail=1
  fi
}

run "1 navv50 merge suite (395) -- the merge contract, measured" "$PY" -B "$HERE/test_navv50_merge.py" \
    --bin "$BIN" --parent "$P46"

run "2 navv47 boot-guard suite (306) on the merged image -- zero expected reds" \
    "$PY" -B "$HERE/test_navv47_guard.py" --bin "$BIN" --nm "$NM" \
    --readelf "$HERE/out/navanav.readelf.txt" --parent "$P46" \
    --parent-nm ../navv46/out/navanav.nm.txt

# ---- 3/4: the two branch suites with their single named red each ----------------------------
echo ""
echo "=================================================================="
echo "== 3 navv49 fuse suite (270) on the merged image -- R_F15 is the tree audit"
echo "=================================================================="
FUSE_OUT=$("$PY" -B "$HERE/test_navv49_fuse.py" --bin "$BIN" --parent "$P46" 2>&1) || true
echo "$FUSE_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" | head -5 || true
if echo "$FUSE_OUT" | grep -q "^SUMMARY checks=270 fails=1"; then
  note_red fuse "F15 the only NEW files are the two scripts, the fuse module, the map tool and its suite" "$FUSE_OUT"
else
  echo "*** FAILED: fuse suite did not report checks=270 fails=1"; fail=1
fi

echo ""
echo "=================================================================="
echo "== 4 navv46 root suite (72) -- R_A2 is navv49's claim between t0 and install()"
echo "=================================================================="
ROOT_OUT=$("$PY" -B "$HERE/test_navv46_root.py" --bin "$BIN" --nm "$NM" 2>&1) || true
echo "$ROOT_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" | head -5 || true
if echo "$ROOT_OUT" | grep -q "^SUMMARY checks=72 fails=1"; then
  note_red root "A2 they are adjacent lines (no work between the clock and the patch)" "$ROOT_OUT"
else
  echo "*** FAILED: root suite did not report checks=72 fails=1"; fail=1
fi

# ---- 5: AWAY=0 equivalence, with E8's two assertions named ---------------------------------
echo ""
echo "=================================================================="
echo "== 5 AWAY=0 == navv46, 14 scenarios (180) -- R_E8 is the guard's earlier refusal"
echo "=================================================================="
EQ_OUT=$("$PY" -B "$HERE/test_navv43_equiv.py" --bin "$BIN" --parent "$P46" \
         --parent-nm ../navv46/out/navanav.nm.txt 2>&1) || true
echo "$EQ_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" | head -6 || true
if echo "$EQ_OUT" | grep -q "^SUMMARY checks=180 fails=2"; then
  R=0
  for want in "E8 IDGATE refusal: E5 every OUTPUT card file is byte-identical" \
              "E8 IDGATE refusal: E2 the log is identical"; do
    if echo "$EQ_OUT" | grep -q "FAILED: $want"; then R=$((R+1)); fi
  done
  if [ "$R" -eq 2 ]; then
    echo "  -> EXPECTED RED (equiv): E8 only -- a foreign funnel word is refused by the guard first"
  else
    echo "*** FAILED: equiv has failures OUTSIDE E8"; fail=1
  fi
else
  echo "*** FAILED: equiv suite did not report checks=180 fails=2"; fail=1
fi

run "6 navv44 install + final (115)" sh -c "cd '$V44DIR' && '$PY' -B test_navv44_install.py \
    --bin '$BIN' --nm '$NM'"

run "7a navv43 liveness (131)" "$PY" -B "$HERE/test_navv43_live.py" --bin "$BIN" --nm "$NM" \
    --cardconf "$HERE/cardconf" --luts "$LUTSNAP" --parent "$P40" --parent-nm ../navv40/out/navanav.nm.txt
run "7b navv43 film grid (315)" "$PY" -B "$HERE/test_navv43_grid.py" --bin "$BIN" --nm "$NM" \
    --chart "$HERE/swatch_chart.h" --pack "$NOVA/out/NOVALANG_NAVV43.BIN" --luts "$LUTSNAP"
run "7c navv43 press/hold/OSD (111)" "$PY" -B "$HERE/test_navv43_fix.py" --bin "$BIN" --nm "$NM"
run "7d navv43 CFG buffer (83)" "$PY" -B "$HERE/test_navv43_cfg.py" --bin "$BIN" --parent "$P40"
run "7e navv43 key sampler (126)" "$PY" -B "$HERE/test_navv43_kp.py" --bin "$BIN" --nm "$NM"

# ---- the inherited expected reds ------------------------------------------------------------
echo ""
echo "== 8 navv43 film I/O moved out (50) -- R2 is navv46's own probe removal"
IO_OUT=$("$PY" -B "$HERE/test_navv43_io.py" --bin "$BIN" --nm "$NM" --luts "$LUTSNAP" 2>&1) || true
echo "$IO_OUT" | grep -E "^FAIL|^\\s*\\[FAIL\\]|^  - " | head -3 || true
if echo "$IO_OUT" | grep -q "^FAIL -- 1/50 checks failed:"; then
  if echo "$IO_OUT" | grep -q "the only card I/O in the whole path happened OUTSIDE the exchanges"; then
    echo "  -> EXPECTED RED (io/R2): the card I/O outside the exchanges is gone BY DESIGN (navv46)"
  else
    echo "*** FAILED: the io suite's single failure is NOT the expected probe pin"; fail=1
  fi
else
  echo "*** FAILED: io suite did not report exactly 1/50 failures"; fail=1
fi

echo ""
echo "== 9 navv43 merge (225) -- R1 is navv45's ordering pin, R5 is the guard's second site"
MERGE_OUT=$("$PY" -B "$HERE/test_navv43_merge.py" --bin "$BIN" --nm "$NM" \
            --disasm "$HERE/out/navanav.disasm.txt" 2>&1) || true
echo "$MERGE_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]|^  FAILED" | head -6 || true
if echo "$MERGE_OUT" | grep -q "^SUMMARY checks=225 fails=2"; then
  note_red merge "W: nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk -- one scheduling is enough" "$MERGE_OUT"
  note_red merge/guard "O7: osdms=0x31 (OSD_WHY_SITE)" "$MERGE_OUT"
else
  echo "*** FAILED: merge suite did not report checks=225 fails=2"; fail=1
fi

echo ""
echo "== 10 navv45 order probe (43) -- R3 is navv45's 'one line' audit"
ORD_OUT=$("$PY" -B "$HERE/test_navv45_order.py" --bin "$BIN" --nm "$NM" \
          --v44 "$P44" --v44-nm "$V44DIR/out/navanav.nm.txt" 2>&1) || true
echo "$ORD_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" | head -4 || true
if echo "$ORD_OUT" | grep -q "^SUMMARY checks=43 fails=1"; then
  note_red order "the added lines are the comment + the wdboot= diagnostic, the removed ones are the old line" "$ORD_OUT"
else
  echo "*** FAILED: order probe did not report checks=43 fails=1"; fail=1
fi

run "11 navv44's own diagnosis, unchanged (57)" sh -c "cd '$V44DIR' && '$PY' -B bisect_navv44.py"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check50: FAIL"
  exit 1
fi
echo "check50: PASS -- 2,479 assertions measured, 2,471 green, 8 red ASSERTIONS inside the"
echo "          7 named expected-red CONDITIONS above (R_E8 is 2 assertions; fuse F15, root A2,"
echo "          io R2, merge R1, merge R5 and order R3 are one each)."
echo "          THE MERGE ORDER: fuse gate first -> boot guard -> cfg_load -> guard refusal ->"
echo "          claim -> install.  A fused boot writes NOTHING and never runs the guard; the"
echo "          guard repairs our residue and refuses a foreign word with zero stores; a guard"
echo "          refusal never charges the fuse; and AWAY=0 is still navv46's bytes with the SAME"
echo "          card I/O counters (the claim/prove paths are RAM-only)."
