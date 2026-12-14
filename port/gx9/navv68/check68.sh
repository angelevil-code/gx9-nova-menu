#!/bin/sh
# check68.sh -- navv68's gate, one command.
#
#   1  build68.sh's artifacts exist and were built together (every .o is rebuilt by build68.sh)
#   2  out/GX9LDR_NAVV68.BIN is byte-identical to out/navv68.sealed.bin
#   3  test_navv68_pure.py -- the 594-assertion suite (the number is printed by the suite)
#   4  the card's CFG is the template mk_cfg68.py derives, and slot 0 is the shipped look
#   5  the tree: eleven C + two assembly; navv65's untouched modules are byte for byte
#
# Any failure fails the gate.  There are no expected reds.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
NOVA=../../..
BIN=$HERE/out/navv68.sealed.bin
FLAT=$NOVA/out/GX9LDR_NAVV68.BIN
PY=${PY:-python}
fail=0

run() {
  name=$1; shift
  echo ""
  echo "=================================================================="
  echo "== $name"
  echo "=================================================================="
  if "$@"; then :; else echo "*** FAILED: $name"; fail=1; fi
}

echo "check68: $(date)"
[ -f "$BIN" ] || { echo "check68: no $BIN -- run build68.sh" >&2; exit 1; }
echo "check68: image $BIN  $(wc -c < "$BIN") B  sha256 $(sha256sum "$BIN" | cut -d' ' -f1)"

run "1 the published flat artifact is this build" \
    cmp "$FLAT" "$BIN"

run "2 the 594-assertion suite" \
    "$PY" -B "$HERE/test_navv68_pure.py" --bin "$BIN"

# ---- 3: the card ----------------------------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 3 the desktop card"
echo "=================================================================="
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
CARD="$DESK/GX9卡-navv68-长按"
if [ -d "$CARD" ]; then
  cmp -s "$CARD/GX9LDR.BIN" "$BIN" || { echo "*** card BIN is stale"; fail=1; }
  LOOKSN=$(grep -E '^LOOKS=' "$CARD/NOVAHOLD.CFG" | tail -1 | cut -d= -f2 | tr -d ' \r')
  case "$LOOKSN" in ''|*[!0-9]*) echo "*** card has no numeric LOOKS"; fail=1; LOOKSN=6;; esac
  FACT=$((LOOKSN - 1))
  i=0
  while [ "$i" -lt "$LOOKSN" ]; do
    f="$CARD/NOVALU$i.BIN"
    if [ -f "$f" ]; then
      [ "$(wc -c < "$f")" -eq 2948 ] || { echo "*** NOVALU$i.BIN size"; fail=1; }
      [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "*** NOVALU$i.BIN magic"; fail=1; }
    else
      [ "$i" -eq "$FACT" ] || { echo "*** NOVALU$i.BIN missing (only the last slot may be factory)"; fail=1; }
    fi
    i=$((i + 1))
  done
  grep -q '^LUTMODE=0' "$CARD/NOVAHOLD.CFG" || { echo "*** card LUTMODE != 0"; fail=1; }
  grep -q '^HOLDKEY=' "$CARD/NOVAHOLD.CFG" || { echo "*** card has no HOLDKEY"; fail=1; }
  n=$(ls "$CARD" | wc -l)
  echo "  $CARD: $n files, LOOKS=$LOOKSN last_slot=$FACT, BIN $(wc -c < "$CARD/GX9LDR.BIN") B, sha256 $(sha256sum "$CARD/GX9LDR.BIN" | cut -d' ' -f1)"
  echo "  CFG: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
else
  echo "*** the card is missing (run publish68.sh)"; fail=1
fi

run "4 the CFG template" "$PY" -B mk_cfg68.py --check

# ---- 5: the tree ----------------------------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 5 the tree: one hook, one relay, one smp pair, navv65's untouched modules"
echo "=================================================================="
have=$(ls *.c | sort | tr '\n' ' ')
want="hold68.c lut3d_lite.c lut9.c lut_cfg.c lut_hook.c lut_str.c navanav.c plat_gx9.c sel68.c smp_sync.c tel68.c "
[ "$have" = "$want" ] || { echo "*** C files: $have (want $want)"; fail=1; }
haveS=$(ls *.S 2>/dev/null | sort | tr '\n' ' ')
[ "$haveS" = "lut_relay.S smp_sync.S " ] || { echo "*** assembly: $haveS"; fail=1; }
[ ! -f direct_apply.c ] && [ ! -f direct_apply.h ] || {
  echo "*** direct_apply.* must not exist (hardware proved it does not colour the finder)"; fail=1; }
for f in lut3d_lite.c lut3d_lite.h lut9.c lut9.h lut_str.c lut_str.h lut_cfg.c lut_cfg.h \
         plat_gx9.c plat_gx9.h sites.h smp_sync.c smp_sync.h smp_sync.S; do
  cmp -s "$f" "../navv65/$f" || { echo "*** $f is not navv65's"; fail=1; }
done
# the edited/new files must differ from navv65 (or not exist there)
if cmp -s lut_hook.c ../navv65/lut_hook.c; then echo "*** lut_hook.c should differ"; fail=1; fi
if cmp -s lut_relay.S ../navv65/lut_relay.S; then echo "*** lut_relay.S should differ (r0 capture)"; fail=1; fi
grep -q "g_lut3d_live_sec" lut_relay.S || { echo "*** relay does not capture the live section"; fail=1; }
if cmp -s navanav.c ../navv65/navanav.c; then echo "*** navanav.c should differ"; fail=1; fi
[ -f hold68.c ] && [ -f hold68.h ] || { echo "*** hold68.* missing"; fail=1; }

echo ""
if [ "$fail" -ne 0 ]; then
  echo "CHECK68 FAILED"
  exit 1
fi
echo "CHECK68 PASS -- ONE live-view hook (4 B BL + 8 B trampoline) + the relay that paints the"
echo "runtime section; a 600 ms hold swaps the RAM pack so the next relay entry writes the new look"
echo "byte for byte; the selection lives in fixed RAM 0x00B2F100 (soft power keeps it, battery pull"
echo "falls back to CFG); the task makes ZERO fs calls and publishes RAM telemetry; a missing"
echo "NOVALU<LOOKS-1>.BIN is the FACTORY slot (B: hook stays, relay writes flags/mode 0); short"
echo "presses are never consumed; the key word is never written."
