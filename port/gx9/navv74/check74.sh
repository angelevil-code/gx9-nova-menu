#!/bin/sh
# check74.sh -- navv74's gate, one command.
#
#   0  build74.sh (a fresh link, so nothing below can be a previous build's)
#   1  out/GX9LDR_NAVV74.BIN is byte-identical to out/navv74.sealed.bin
#   2  test_navv74_pure.py -- the 590-assertion suite (the number is printed by the suite)
#   3  THE HARD ASSERTION: no acre_tsk / dly_tsk anywhere -- symbol table, disassembly, literals
#   4  the relay: zero stack, zero bl, zero r4-r11, and the FSM is really in there
#   5  the card: BIN, CFG, looks, factory slot
#   6  the CFG template
#   7  the tree: eleven C + two asm; navv68's untouched modules are byte for byte
#
# Any failure fails the gate.  There are no expected reds.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
NOVA=../../..
BIN=$HERE/out/navv74.sealed.bin
FLAT=$NOVA/out/GX9LDR_NAVV74.BIN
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

echo "check74: $(date)"
run "0 build74.sh" sh "$HERE/build74.sh"
[ -f "$BIN" ] || { echo "check74: no $BIN -- the build failed" >&2; exit 1; }
echo "check74: image $BIN  $(wc -c < "$BIN") B  sha256 $(sha256sum "$BIN" | cut -d' ' -f1)"

run "1 the published flat artifact is this build" cmp "$FLAT" "$BIN"

run "2 the 590-assertion suite" "$PY" -B "$HERE/test_navv74_pure.py" --bin "$BIN"

# ---- 3: THE HARD ASSERTION ------------------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 3 NO acre_tsk / dly_tsk: symbol table + disassembly + literals"
echo "=================================================================="
if grep -qi "acre_tsk\|dly_tsk" "$HERE/out/navanav.nm.txt"; then
  echo "*** a task-create/delay symbol is in the linked image"; fail=1
else
  echo "  ok: no acre_tsk/dly_tsk symbol in out/navanav.nm.txt"
fi
if grep -iE "\b(bl|blx)\b.*(3fc2820|41b2f34)" "$HERE/out/navanav.disasm.txt"; then
  echo "*** a call to acre_tsk/dly_tsk exists in the linked disassembly"; fail=1
else
  echo "  ok: no bl/blx to 0x03FC2820 (acre_tsk) or 0x041B2F34 (dly_tsk)"
fi
"$PY" -B - "$BIN" <<'EOF'
import struct, sys
d = open(sys.argv[1], "rb").read()
bad = 0
for name, addr in (("acre_tsk", 0x03FC2820), ("dly_tsk", 0x041B2F34)):
    n = d.count(struct.pack("<I", addr)) + d.count(struct.pack("<I", addr | 1))
    print("  %s literal count: %d" % (name, n))
    bad |= n
sys.exit(1 if bad else 0)
EOF
[ $? -eq 0 ] || { echo "*** a task-create/delay address appears as data"; fail=1; }

# ---- 4: the relay's hard constraints --------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 4 the relay: zero stack, zero bl, zero r4-r11, FSM present"
echo "=================================================================="
awk '/<lut3d_relay>:/{f=1} f&&/^[0-9a-f]+ <[^>]+>:$/&&!/<lut3d_relay>:/{exit} f' \
    "$HERE/out/navanav.disasm.txt" > "$HERE/out/relay74.body.txt"
for pat in '\bpush\b' '\bpop\b' '\bbl\b' '\bblx\b' '\br4\b' '\br5\b' '\br6\b' '\br7\b' \
           '\br8\b' '\br9\b' '\br10\b' '\br11\b' '\bsp\b'; do
  if grep -qE "$pat" "$HERE/out/relay74.body.txt"; then
    echo "*** the relay contains $pat"; fail=1
  fi
done
echo "  ok: no push/pop/bl/blx/r4-r11/sp in the relay's disassembly"
for what in ldrexb strexb mcr "c7, c10"; do
  grep -q "$what" "$HERE/out/relay74.body.txt" || { echo "*** the relay lacks $what"; fail=1; }
done
grep -q "0x05ed1bf4" "$HERE/out/relay74.body.txt" || { echo "*** the relay does not read the tick cell"; fail=1; }
grep -q "0x062191a8" "$HERE/out/relay74.body.txt" || { echo "*** the relay does not read the key word"; fail=1; }
grep -q "0x00b2f100" "$HERE/out/relay74.body.txt" || { echo "*** the relay does not write the selection cell"; fail=1; }
grep -q "0x00b2f200" "$HERE/out/relay74.body.txt" || { echo "*** the relay does not write the telemetry block"; fail=1; }
n=$(grep -cE "mcr.*c7, c10" "$HERE/out/relay74.body.txt" || true)
[ "$n" -eq 3 ] || { echo "*** expected 3 DCCMVAC sites, found $n"; fail=1; }
echo "  ok: LDREX/STREX claim, tick cell, key word, selection cell, telemetry, 3 DCCMVAC"
# an idle frame's executed-instruction count is small and bounded (no loop over the 12 slots)
"$PY" -B - "$HERE" <<'EOF'
import sys
sys.path.insert(0, sys.argv[1])
import test_navv74_pure as T
from unicorn import UC_HOOK_CODE
class C:
    def __init__(self, m):
        self.n = 0
        m.uc.hook_add(UC_HOOK_CODE, self.cb)
    def cb(self, uc, a, s, u):
        self.n += 1
m = T.boot_hook(looks=3)
T.frame(m, 0)
c = C(m); base = c.n
T.frame(m, 0)
idle = c.n - base
c2 = C(m); base = c2.n
T.press(m)
press = c2.n - base
print("  executed instructions: idle frame %d, press frame %d" % (idle, press))
sys.exit(0 if idle < 300 and press < 400 else 1)
EOF
[ $? -eq 0 ] || { echo "*** an idle frame executes an unbounded number of instructions"; fail=1; }

# ---- 5: the card ----------------------------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 5 the desktop card"
echo "=================================================================="
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
CARD="$DESK/GX9卡-navv74-无任务"
if [ -d "$CARD" ]; then
  cmp -s "$CARD/GX9LDR.BIN" "$BIN" || { echo "*** card BIN is stale (run publish74.sh)"; fail=1; }
  grep -q '^LUTMODE=0' "$CARD/NOVAHOLD.CFG" || { echo "*** card LUTMODE != 0"; fail=1; }
  grep -q '^HOLDKEY=' "$CARD/NOVAHOLD.CFG" || { echo "*** card has no HOLDKEY"; fail=1; }
  grep -q '^LOOKS=' "$CARD/NOVAHOLD.CFG" || { echo "*** card has no LOOKS"; fail=1; }
  LOOKSN=$(grep -E '^LOOKS=' "$CARD/NOVAHOLD.CFG" | tail -1 | cut -d= -f2 | tr -d ' \r')
  case "$LOOKSN" in ''|*[!0-9]*) echo "*** card has no numeric LOOKS"; fail=1; LOOKSN=6;; esac
  FACT=$((LOOKSN - 1))
  [ ! -f "$CARD/NOVALU$FACT.BIN" ] || { echo "*** the factory slot $FACT carries a file"; fail=1; }
  i=0
  while [ "$i" -lt "$FACT" ]; do
    f="$CARD/NOVALU$i.BIN"
    [ -f "$f" ] || { echo "*** NOVALU$i.BIN missing"; fail=1; }
    [ "$(wc -c < "$f")" -eq 2948 ] || { echo "*** NOVALU$i.BIN size"; fail=1; }
    [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "*** NOVALU$i.BIN magic"; fail=1; }
    i=$((i + 1))
  done
  n=$(ls "$CARD" | wc -l)
  echo "  $CARD: $n files, LOOKS=$LOOKSN factory=$FACT, BIN $(wc -c < "$CARD/GX9LDR.BIN") B"
  echo "  CFG: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
else
  echo "*** the card is missing (run publish74.sh)"; fail=1
fi

run "6 the CFG template" "$PY" -B mk_cfg74.py --check

# ---- 7: the tree ----------------------------------------------------------------------------
echo ""
echo "=================================================================="
echo "== 7 the tree: eleven C + two asm; navv68's untouched modules byte for byte"
echo "=================================================================="
have=$(ls *.c | sort | tr '\n' ' ')
want="hold74.c lut3d_lite.c lut9.c lut_cfg.c lut_hook.c lut_str.c navanav.c plat_gx9.c sel68.c smp_sync.c tel68.c "
[ "$have" = "$want" ] || { echo "*** C files: $have (want $want)"; fail=1; }
haveS=$(ls *.S 2>/dev/null | sort | tr '\n' ' ')
[ "$haveS" = "lut_relay.S smp_sync.S " ] || { echo "*** assembly: $haveS"; fail=1; }
[ ! -f hold68.c ] && [ ! -f hold68.h ] || { echo "*** hold68.* must not exist (the task module is gone)"; fail=1; }
[ ! -f direct_apply.c ] || { echo "*** direct_apply.* must not exist"; fail=1; }
for f in lut3d_lite.c lut3d_lite.h lut9.c lut9.h lut_str.c lut_str.h lut_cfg.c lut_cfg.h \
         plat_gx9.c plat_gx9.h sites.h smp_sync.c smp_sync.h smp_sync.S; do
  cmp -s "$f" "../navv68/$f" || { echo "*** $f is not navv68's"; fail=1; }
done
for o in lut3d_lite.o lut9.o lut_str.o lut_cfg.o plat_gx9.o smp_sync.o smp_sync_asm.o payload_verify.o; do
  cmp -s "out/$o" "../navv68/out/$o" || { echo "*** $o is not byte-identical to navv68's"; fail=1; }
done
echo "  ok: 8 untouched objects byte-identical to navv68; 13 source files as expected"
for f in lut_hook.c lut_hook.h lut_relay.S navanav.c sel68.c hold74.c hold74.h; do
  if cmp -s "$f" "../navv68/$f"; then echo "*** $f should differ from navv68"; fail=1; fi
done
grep -q "g_lut3d_live_pack" lut_relay.S || { echo "*** the relay does not read the live pack pointer"; fail=1; }
grep -q "g_hold_keybits" lut_relay.S || { echo "*** the relay does not read the HOLDKEY mask"; fail=1; }
"$PY" -B check_taskfree.py || { echo "*** a payload source calls (or names in code) a task primitive"; fail=1; }

echo ""
if [ "$fail" -ne 0 ]; then
  echo "CHECK74 FAILED"
  exit 1
fi
echo "CHECK74 PASS -- ONE live-view hook (4 B BL + 8 B trampoline), NO kernel task anywhere"
echo "(no acre_tsk / dly_tsk by symbol, by call target or by literal), the whole long-press FSM"
echo "inside the apply relay: 100 frames switch once at 600 ms, 2 s never repeats, a short press"
echo "does nothing, a 5 s gap only delays a sample; the selection record is 3 stores + 1 line"
echo "clean; the factory slot is the relay's flags/mode-0 path; the eight untouched modules are"
echo "byte-identical to navv68."
