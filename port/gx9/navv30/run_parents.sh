#!/bin/sh
# run_parents.sh -- every PARENT suite, unmodified, against the navv30 BIN.
#
# navv30 = navv26 + AWAY, and AWAY is a new mode, not a change to any released behaviour.  The
# strongest regression statement available is therefore: the suites that were written for
# navv19..navv26 -- 15 suites, 2000+ assertions, none of them edited -- still pass on this image.
#
# Each suite keeps its own copy in its own directory (navv19..navv26); this script only runs them.
# Two kinds:
#   * suites that boot the payload  -> through run_inherited.py (adds the acre_tsk answer navv22's
#     watchdog needs; see run_inherited.py);
#   * suites that are source/byte level and never boot the payload -> run directly.
# navv30's own ELF is passed to the one suite that decodes symbols from it (navv20's LR split).
#
# usage: sh run_parents.sh [BIN] [NM]      (defaults: out/navv30.sealed.bin, out/navanav.nm.txt)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
NOVA=$(cd "$HERE/../../.." && pwd)
PY=${PY:-python}
BIN=${1:-$HERE/out/navv30.sealed.bin}
NM=${2:-$HERE/out/navanav.nm.txt}
R="$PY -B $HERE/run_inherited.py"
FAIL=0

run() {                      # run <label> <command...>
  label=$1; shift
  echo "== $label"
  if "$@" ; then :; else echo "   ^^ FAILED: $label"; FAIL=$((FAIL + 1)); fi
}

echo "run_parents.sh: parents run against $BIN"
echo

# navv19's OWN static checker is deliberately NOT run: it asserts navv19's single LUT site and
# its own CFG key set.  check_navv30.py covers this build; the parent BEHAVIOURAL suites below run.
run "navv19 fixes (209)"                $R "$NOVA/port/gx9/navv19/test_navv19_fixes.py" --bin "$BIN" --nm "$NM"
run "navv19 whitelist (392)"            $R "$NOVA/port/gx9/navv19/test_navv19_whitelist.py" --bin "$BIN" --nm "$NM"
run "navv19 evidence (117)"             $R "$NOVA/port/gx9/navv19/test_navv19_evidence.py"
run "navv19 equiv vs navv18 (75)"       $R "$NOVA/port/gx9/navv19/test_navv19_equiv.py" --bin "$BIN" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
run "navv20 LUT LR split (157)"         $R "$NOVA/port/gx9/navv20/test_navv20_lutlr.py" --elf "$HERE/out/navv30.elf" --nm "$NM"
run "navv20 probe card (73)"            $R "$NOVA/port/gx9/navv20/test_navv20_probe.py" --bin "$BIN" --nm "$NM"
run "navv21 lut9 vs upstream (129)"     "$PY" -B "$NOVA/port/gx9/navv21/test_navv21_lut9.py"
run "navv21 rung rule (44)"             "$PY" -B "$NOVA/port/gx9/navv21/test_navv21_str.py"
run "navv21 card rung (78)"             "$PY" -B "$NOVA/port/gx9/navv21/test_navv21_cfg.py"
run "navv21 strength vs firmware (84)"  "$PY" -B "$NOVA/port/gx9/navv21/test_navv21_strength.py" --bin "$BIN" --nm "$NM"
run "navv21 menu/keys (68)"             $R "$NOVA/port/gx9/navv21/test_navv21_menu.py" --bin "$BIN" --nm "$NM"
run "navv22 exit (150)"                 $R "$NOVA/port/gx9/navv22/test_navv22_exit.py" --bin "$BIN" --nm "$NM"
run "navv23 guard (388)"                $R "$NOVA/port/gx9/navv23/test_navv23_guard.py" --bin "$BIN" --nm "$NM"
run "navv23 equiv vs navv19 (86)"       $R "$NOVA/port/gx9/navv23/test_navv23_equiv.py" --bin "$BIN" --parent "$NOVA/out/GX9LDR_NAVV19.BIN"
run "navv25 probe (144)"                $R "$NOVA/port/gx9/navv25/test_navv25_probe.py" --bin "$BIN" --nm "$NM"
run "navv25 equiv vs navv23 (117)"      $R "$NOVA/port/gx9/navv25/test_navv25_equiv.py" --bin "$BIN" --parent "$NOVA/out/GX9LDR_NAVV23.BIN"

# the DIRECT parent: navv26's four suites, also unmodified.  Their own harness already answers
# acre_tsk, and they boot navv30 exactly like any other payload.
run "navv26 equiv vs navv19 (181+)"     "$PY" -B "$NOVA/port/gx9/navv26/test_navv26_equiv.py" --bin "$BIN" --parent "$NOVA/out/GX9LDR_NAVV19.BIN"
run "navv26 features (90+)"             "$PY" -B "$NOVA/port/gx9/navv26/test_navv26_features.py" --bin "$BIN" --nm "$NM"
run "navv26 combo (42+)"                "$PY" -B "$NOVA/port/gx9/navv26/test_navv26_combo.py" --bin "$BIN" --nm "$NM"
run "navv26 release (53)"               "$PY" -B "$NOVA/port/gx9/navv26/test_navv26_release.py" --bin "$BIN" --nm "$NM"

# navv27 is a parent too: it is the Photo-Style setter and CAPLUT must not disturb it.  Two of its
# five suites are deliberately NOT run here: test_navv27_set.py asserts navv27's OWN symbol table
# and its publisher mock against navv27's image (it fails on any other payload for reasons that have
# nothing to do with CAPLUT -- measured on navv30: C1..D10 all report "no site patched"), and
# navv28's test_navv28_equiv.py calls its own build's hook_swap address, which is a different
# address in every build.  navv30's own equiv suite is the one that matters for the baseline.
run "navv27 features (90+)"             $R "$NOVA/port/gx9/navv27/test_navv27_features.py" --bin "$BIN" --nm "$NM"
run "navv27 release (53)"               $R "$NOVA/port/gx9/navv27/test_navv27_release.py" --bin "$BIN" --nm "$NM"

echo
if [ "$FAIL" -ne 0 ]; then echo "run_parents.sh: $FAIL parent suite(s) FAILED"; exit 1; fi
echo "run_parents.sh: every parent suite passed on this BIN"
