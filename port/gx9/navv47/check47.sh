#!/bin/sh
# check47.sh -- navv47's gate, in the order the report quotes it.
#
#   1  test_navv47_guard.py (306)   navv47's own suite: THE BOOT GUARD -- the seven sites, the
#                                   three-way verdict, the repair + read-back, the refusal with
#                                   zero stores, ZERO card I/O (measured), liveness after the
#                                   repair, and AWAY=0 == navv46 in twelve scenarios
#   2  test_navv46_root.py (72)     navv46's suite, unchanged: cardprobe / liveness / osdsite /
#                                   held_ms semantics / navv45+navanav.c only
#   3  test_navv43_equiv.py (180)   AWAY=0 == navv45, 14 scenarios (requirement 1)
#   3b test_navv43_equiv.py (180)   AWAY=0 == navv46, the same 14 scenarios (the chain)
#   4  test_navv44_install.py (115) install + final on every card shape (run from navv44/)
#   5  the navv43 feature suites, unchanged: live 131, grid 315, fix 111, cfg 83, kp 126
#   6  test_navv43_io.py (50)       ONE EXPECTED RED, named below
#   7  test_navv43_merge.py (225)   TWO EXPECTED REDS, named below
#   2b test_navv45_order.py (43)    ONE EXPECTED RED, named below
#   8  bisect_navv44.py (57)        navv44's historical diagnosis, unchanged
#
# EXACTLY FIVE EXPECTED REDS, named here instead of hidden:
#   R1 merge  W: "nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk" -- navv37's ordering
#      pin, which navv45 inverted on purpose.  navv47 keeps navv45's order; this pin stays red.
#   R2 io     I6: "the only card I/O in the whole path happened OUTSIDE the exchanges" -- navv46's
#      own fix removed that I/O, so the assertion that some exists is false BY DESIGN.
#   R3 order  E: "the added lines are the comment + the wdboot= diagnostic..." -- navv45's "navv44
#      + one line" audit.  navv46 and navv47 add more, so that audit cannot hold; test_navv47_guard.py
#      I1-I8 replace it with the right one (navv46 + navanav.c only).
#   R4 equiv  E8 (two assertions, in BOTH runs): "E8 IDGATE refusal (a foreign funnel word)".
#      navv47 refuses that flight EARLIER -- the boot guard sees 0x11111111 at the funnel before
#      the CFG is read, logs guard=2 gwhy=0x2A gsite=0x0480A442 gsitew=0x11111111 and writes not
#      one byte, where navv46 let the flight reach the idgate gate (why=0x35).  The VERDICT is the
#      same (REFUSE), the framebuffer / store audit / patch words / I/O counters are still
#      identical; only the refusal's text and the log file differ.  That is the feature, not a
#      regression: test_navv47_guard.py E1-E14 pin the new behaviour on all seven sites.
#   R5 merge  O7: "osdms=0x31 (OSD_WHY_SITE)".  The scenario plants a FOREIGN word at the OSD
#      applier (0xE320F000) and expected the OSD installer alone to refuse.  navv47's guard refuses
#      the whole flight first (guard=2, zero stores) -- same policy as R4, on a second site.
# Any OTHER failure fails the gate.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
NOVA=../../..
BIN=$HERE/out/navv47.sealed.bin
NM=$HERE/out/navanav.nm.txt
V44DIR=$NOVA/port/gx9/navv44
P44=$NOVA/out/GX9LDR_NAVV44.BIN
P45=$NOVA/out/GX9LDR_NAVV45.BIN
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
note_red() {                       # $1 = suite label, $2 = the one expected red, $3 = output
  if echo "$3" | grep -q "^FAILED: $2\\|^  FAILED: $2"; then
    echo "  -> EXPECTED RED ($1): $2"
  else
    echo "*** FAILED: $1's single failure is NOT the expected red ($2)"; fail=1
  fi
}

run "1 navv47 boot-guard suite (306) -- the guard, measured" "$PY" -B "$HERE/test_navv47_guard.py" \
    --bin "$BIN" --nm "$NM" --readelf "$HERE/out/navanav.readelf.txt" \
    --parent "$P46" --parent-nm ../navv46/out/navanav.nm.txt

run "2 navv46 root suite (72), unchanged" "$PY" -B "$HERE/test_navv46_root.py" \
    --bin "$BIN" --nm "$NM"

# ---- 3/3b: the two equivalence runs, each with R4 named --------------------------------------
echo ""
echo "=================================================================="
echo "== 3 AWAY=0 == navv45, 14 scenarios -- R4 is the boot guard's earlier refusal"
echo "=================================================================="
EQ45=$("$PY" -B "$HERE/test_navv43_equiv.py" --bin "$BIN" --parent "$P45" \
       --parent-nm ../navv45/out/navanav.nm.txt 2>&1) || true
echo "$EQ45" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" || true
if echo "$EQ45" | grep -q "^SUMMARY checks=180 fails=2"; then
  R4=0
  for want in "E8 IDGATE refusal: E5 every OUTPUT card file is byte-identical" \
              "E8 IDGATE refusal: E2 the log is identical"; do
    if echo "$EQ45" | grep -q "FAILED: $want"; then R4=$((R4+1)); fi
  done
  if [ "$R4" -eq 2 ]; then
    echo "  -> EXPECTED RED (equiv/navv45): E8 only -- a foreign funnel word is refused by the guard"
  else
    echo "*** FAILED: equiv/navv45 has failures OUTSIDE E8"; fail=1
  fi
else
  echo "*** FAILED: equiv/navv45 did not report checks=180 fails=2"; fail=1
fi

echo ""
echo "=================================================================="
echo "== 3b AWAY=0 == navv46, the same 14 scenarios -- R4 again"
echo "=================================================================="
EQ46=$("$PY" -B "$HERE/test_navv43_equiv.py" --bin "$BIN" --parent "$P46" \
       --parent-nm ../navv46/out/navanav.nm.txt 2>&1) || true
echo "$EQ46" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" || true
if echo "$EQ46" | grep -q "^SUMMARY checks=180 fails=2"; then
  R4=0
  for want in "E8 IDGATE refusal: E5 every OUTPUT card file is byte-identical" \
              "E8 IDGATE refusal: E2 the log is identical"; do
    if echo "$EQ46" | grep -q "FAILED: $want"; then R4=$((R4+1)); fi
  done
  if [ "$R4" -eq 2 ]; then
    echo "  -> EXPECTED RED (equiv/navv46): E8 only -- navv46's own bytes elsewhere"
  else
    echo "*** FAILED: equiv/navv46 has failures OUTSIDE E8"; fail=1
  fi
else
  echo "*** FAILED: equiv/navv46 did not report checks=180 fails=2"; fail=1
fi

run "4 navv44 install + final (115)" sh -c "cd '$V44DIR' && '$PY' -B test_navv44_install.py \
    --bin '$BIN' --nm '$NM'"

run "5a navv43 liveness (131)" "$PY" -B "$HERE/test_navv43_live.py" --bin "$BIN" --nm "$NM" \
    --cardconf "$HERE/cardconf" --luts "$NOVA/out/luts" --parent "$P40" --parent-nm ../navv40/out/navanav.nm.txt
run "5b navv43 film grid (315)" "$PY" -B "$HERE/test_navv43_grid.py" --bin "$BIN" --nm "$NM" \
    --chart "$HERE/swatch_chart.h" --pack "$NOVA/out/NOVALANG_NAVV43.BIN" --luts "$NOVA/out/luts"
run "5c navv43 press/hold/OSD (111)" "$PY" -B "$HERE/test_navv43_fix.py" --bin "$BIN" --nm "$NM"
run "5d navv43 CFG buffer (83)" "$PY" -B "$HERE/test_navv43_cfg.py" --bin "$BIN" --parent "$P40"
run "5e navv43 key sampler (126)" "$PY" -B "$HERE/test_navv43_kp.py" --bin "$BIN" --nm "$NM"

# ---- the named expected reds ----------------------------------------------------------------
echo ""
echo "== 6 navv43 film I/O moved out (50) -- R2 is navv46's own fix"
IO_OUT=$("$PY" -B "$HERE/test_navv43_io.py" --bin "$BIN" --nm "$NM" --luts "$NOVA/out/luts" 2>&1) || true
echo "$IO_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]|^FAIL|^  - " || true
if echo "$IO_OUT" | grep -q "^FAIL -- 1/50 checks failed:"; then
  if echo "$IO_OUT" | grep -q "the only card I/O in the whole path happened OUTSIDE the exchanges"; then
    echo "  -> EXPECTED RED (io/R2): the card I/O outside the exchanges is gone BY DESIGN"
  else
    echo "*** FAILED: the io suite's single failure is NOT the expected probe pin"; fail=1
  fi
else
  echo "*** FAILED: io suite did not report exactly 1/50 failures"; fail=1
fi

echo ""
echo "== 7 navv43 merge (225) -- R1 is navv45's ordering pin, R5 is the guard's second site"
MERGE_OUT=$("$PY" -B "$HERE/test_navv43_merge.py" --bin "$BIN" --nm "$NM" \
            --disasm "$HERE/out/navanav.disasm.txt" 2>&1) || true
echo "$MERGE_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]|^  FAILED" || true
if echo "$MERGE_OUT" | grep -q "^SUMMARY checks=225 fails=2"; then
  note_red merge "W: nova_wd_task does its work (nova_wd_tick) BEFORE dly_tsk -- one scheduling is enough" "$MERGE_OUT"
  note_red merge/guard "O7: osdms=0x31 (OSD_WHY_SITE)" "$MERGE_OUT"
else
  echo "*** FAILED: merge suite did not report checks=225 fails=2"; fail=1
fi

echo ""
echo "== 2b navv45 order probe (43) -- R3 is navv45's 'one line' audit"
ORD_OUT=$("$PY" -B "$HERE/test_navv45_order.py" --bin "$BIN" --nm "$NM" \
          --v44 "$P44" --v44-nm "$V44DIR/out/navanav.nm.txt" 2>&1) || true
echo "$ORD_OUT" | grep -E "^SUMMARY|^\\s*\\[FAIL\\]" || true
if echo "$ORD_OUT" | grep -q "^SUMMARY checks=43 fails=1"; then
  note_red order "the added lines are the comment + the wdboot= diagnostic, the removed ones are the old line" "$ORD_OUT"
else
  echo "*** FAILED: order probe did not report checks=43 fails=1"; fail=1
fi

run "8 navv44's own diagnosis, unchanged (57)" sh -c "cd '$V44DIR' && '$PY' -B bisect_navv44.py"

echo ""
if [ "$fail" -ne 0 ]; then
  echo "check47: FAIL"
  exit 1
fi
echo "check47: PASS -- 1994 assertions measured, 1986 green, 8 red ASSERTIONS inside the"
echo "          5 named expected-red CONDITIONS above (R4 is 2 assertions in EACH of the two"
echo "          equivalence runs; R1/R2/R3/R5 are one each)."
echo "          The boot guard classifies SEVEN sites before the CFG is read (seven reads, zero"
echo "          stores on a clean card), puts our own residue back and reads it back"
echo "          (guard=1 stale=N), refuses a foreign word with ZERO CPU stores (guard=2), performs"
echo "          NO card I/O at all, and leaves AWAY=0 holding navv46's bytes in twelve scenarios."
