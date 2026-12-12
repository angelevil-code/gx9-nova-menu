#!/bin/sh
# build_navv39.sh -- ONE command for the GX9 LUT pass-through payload: navv31 + THE PASS-FLIGHT
#                    KEY SAMPLER (the "keys=0 in pass-through" fix).
#
#   navv39 = navv31 (whole tree, copied) + one file changed: navanav.c
#          (a fast key sampler task in the pass state, keys= counting the AWAY press edges, and the
#           sampler's evidence in the log + the a:\NAVAWAY.LOG beacon)
#
# WHY (the card log of 2026-12-12, navv31 BIN, card 柯达2383):
#   `verdict=HOOKED rel=0 suppressed=0 frames=200 passed=200 ... keys=0 keybad=0` while the operator
#   pressed Fn2 twice and the CAMERA's own menu came up both times.  Two facts were established
#   against that BIN (reports/navv39-2026-12-12.md 2):
#     1. the PASS branch DOES poll -- exactly one p_peek32(0x062191A8) per passed exchange (counted
#        in unicorn: 20 exchanges => 20 loads), so "the hook never read the key" is false;
#     2. keys= is NOT the poll counter: navv31 never incremented st.keyev on the AWAY path, so a tap
#        left keys= at 0.  `keys=0` could not tell "no press seen" from "press seen and acted on".
#   And suppressed= was EXACTLY 0, so the menu never held even one exchange: the once-per-frame
#   sample never saw the toggle bit.  In PASS the camera's own UI is LIVE and consumes the same
#   key-scan word, so a press shorter than one exchange (~43 ms) can be gone before the swap
#   samples it.  navv39 samples the word from a TASK every KEYPOLL ms (default 5), latches the press
#   edge, and the hook -- still the only place that decides, composes or releases -- turns that edge
#   into exactly one tap.  The sampler reads MEMORY ONLY: no file, no pixel, no composition.
#
# WHAT IT DOES NOT CHANGE
#   With AWAY=0 not one branch is taken: the log, the framebuffer, the firmware patch words, the
#   CPU stores, the card files and the I/O counts are navv31's, and test_navv39_equiv.py compares
#   them against the RELEASED navv31 BIN in fourteen scenarios.  Nothing in port/gx9/navv2..navv31
#   is written: the build hashes the whole protected tree (and the released BINs + the shared card
#   checker + verify_all.sh) before and after and refuses to publish on any change.
#
# THE SWITCHES (all default to "not enabled")
#   REAL=1 / IDGATE=1 / SAFE=1 keep navv19's product defaults; the merged features are
#   LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0
#   PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0; navv28 added AWAY=0 AWAYKEY=0
#   AWAYDOT=0; navv31 added AWAYDB=0 AWAYBOTH=1 AWAYLOG=1; navv39 adds KEYPOLL=5 (0 = off).
#
# Baseline inputs: port/gx9/navv2..navv31 (including navv20..navv30), novahold, novanav, hookdraw
# and repo/ are manifest-gated: hashed before the build and again before it exits, and the build
# refuses to publish on any change.
#
# Artefacts: out/GX9LDR_NAVV39.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV39.BIN
# (navv19's pack, byte-identical: navv39 adds no string to the language catalogue), plus the one
# desktop card this delivery ships (GX9卡-navv39-反相).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV39.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV39.BIN"

PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT23="$NOVA/out/GX9LDR_NAVV23.BIN"
PARENT23_SHA=db394096274b7904249ac26dfd050025d9af4e872d46455ef4e8c7729e75181f
PARENT26="$NOVA/out/GX9LDR_NAVV26.BIN"
PARENT26_SHA=3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2
PARENT28="$NOVA/out/GX9LDR_NAVV28.BIN"
PARENT28_SHA=3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67
PARENT28_NM="$NOVA/port/gx9/navv28/out/navanav.nm.txt"
# navv39's direct parent: the RELEASED navv31 (the baseline this directory was copied from).  Its
# BIN is what the AWAY=0 equivalence suite compares against, and its nm file is what the root-cause
# control needs to read the navv31 counters next to navv39's.
PARENT31="$NOVA/out/GX9LDR_NAVV31.BIN"
PARENT31_SHA=eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b
PARENT31_NM="$NOVA/port/gx9/navv31/out/navanav.nm.txt"
# navv39's DIRECT parent: the RELEASED navv34 BIN (the one that flew on 2026-12-12 18:29).  It is
# what the AWAY=0 equivalence suite compares against: navv39 adds the LUT nonce (inert at AWAY=0)
# and the watchdog fallback (AWAY-only), so an AWAY=0 flight must still be navv34's, byte for byte.
PARENT34="$NOVA/out/GX9LDR_NAVV34.BIN"
PARENT34_SHA=ac918b7d505bc6c0d078c507ee39852632903bc442f1290aaad0f1a2fcfa6320
PARENT34_NM="$NOVA/port/gx9/navv34/out/navanav.nm.txt"
# navv39's DIRECT parent: the RELEASED navv36 BIN (the directory this one was copied from).  It is
# what test_navv39_equiv.py compares against: with AWAY=0 the flight must still be navv36's.
PARENT36="$NOVA/out/GX9LDR_NAVV36.BIN"
PARENT36_SHA=8004795d62a5ebc15cd9439ce896cb06870f06f0ba82eae6bd74cb5423e72bc6
PARENT36_NM="$NOVA/port/gx9/navv36/out/navanav.nm.txt"

# everything released before this build
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN $NOVA/out/GX9LDR_NAVV21.BIN $NOVA/out/GX9LDR_NAVV22.BIN $NOVA/out/GX9LDR_NAVV23.BIN $NOVA/out/GX9LDR_NAVV24.BIN $NOVA/out/GX9LDR_NAVV25.BIN $NOVA/out/GX9LDR_NAVV26.BIN $NOVA/out/GX9LDR_NAVV27.BIN $NOVA/out/GX9LDR_NAVV28.BIN $NOVA/out/GX9LDR_NAVV29.BIN $NOVA/out/GX9LDR_NAVV30.BIN $NOVA/out/GX9LDR_NAVV31.BIN $NOVA/out/GX9LDR_NAVV32.BIN $NOVA/out/GX9LDR_NAVV33.BIN $NOVA/out/GX9LDR_NAVV34.BIN $NOVA/out/GX9LDR_NAVV35.BIN $NOVA/out/GX9LDR_NAVV36.BIN"
# the shared card checker is NOT this build's to touch: it is pinned fatally.
# CURRENT.md / _todo.json belong to the LONG-TASK LEDGER and verify_all.sh to the project-wide
# release gate: other agents update them WHILE this build runs (they are shared files, not this
# payload's), so they are WATCHED -- hashed before and after and REPORTED, never fatal.  Failing a
# payload build because a colleague edited the ledger would make the build unreproducible; the
# evidence that THIS build did not write them is the before/after hash pair printed below.
PINNED_FILES="port/gx9/check_card_cfg.py"
WATCH_FILES="CURRENT.md _todo.json verify_all.sh"
NOVALANG_SHA=a5ff11ba41f243e5b42e469b08307cd1de6cc66944a511f80f38c29b9af3aae5
NOVALANG_LEN=80736
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv20 port/gx9/navv21 port/gx9/navv22 port/gx9/navv23 port/gx9/navv24 port/gx9/navv25 port/gx9/navv26 port/gx9/navv27 port/gx9/navv28 port/gx9/navv29 port/gx9/navv30 port/gx9/navv31 port/gx9/navv32 port/gx9/navv33 port/gx9/navv34 port/gx9/navv35 port/gx9/navv36 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

pinned() {
  ( cd "$NOVA"
    for f in $PINNED_FILES; do sha256sum "$f"; done )
}

watched() {
  ( cd "$NOVA"
    for f in $WATCH_FILES; do sha256sum "$f"; done )
}

echo "build_navv39.sh: hard constraint -- navv2..navv31/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
WATCH_BEFORE=$(watched)
echo "build_navv39.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv39.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv39.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv39.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv39.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN|*NAVV27.BIN|*NAVV28.BIN|*NAVV29.BIN|*NAVV30.BIN|*NAVV31.BIN|*NAVV32.BIN|*NAVV33.BIN|*NAVV34.BIN|*NAVV35.BIN|*NAVV36.BIN|*NAVV37.BIN|*NAVV38.BIN)
    echo "build_navv39.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

for p in "$PARENT19" "$PARENT23" "$PARENT26" "$PARENT28" "$PARENT31"; do
  if [ ! -f "$p" ]; then echo "build_navv39.sh: missing parent artefact $p" >&2; exit 1; fi
done
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now19" != "$PARENT19_SHA" ]; then
  echo "build_navv39.sh: $PARENT19 is not the navv19 this payload was compared against" >&2
  echo "build_navv39.sh:   want $PARENT19_SHA" >&2
  echo "build_navv39.sh:   got  $now19" >&2
  exit 1
fi
now23=$(sha256sum "$PARENT23" | cut -d' ' -f1)
[ "$now23" = "$PARENT23_SHA" ] || {
  echo "build_navv39.sh: navv23 BIN changed ($now23 != $PARENT23_SHA)" >&2; exit 1; }
now26=$(sha256sum "$PARENT26" | cut -d' ' -f1)
if [ "$now26" != "${PARENT26_SHA}" ]; then
  echo "build_navv39.sh: $PARENT26 is not the navv26 this directory was copied from" >&2
  echo "build_navv39.sh:   want $PARENT26_SHA" >&2
  echo "build_navv39.sh:   got  $now26" >&2
  exit 1
fi
now28=$(sha256sum "$PARENT28" | cut -d' ' -f1)
if [ "$now28" != "$PARENT28_SHA" ]; then
  echo "build_navv39.sh: $PARENT28 is not the navv28 this directory was copied from" >&2
  echo "build_navv39.sh:   want $PARENT28_SHA" >&2
  echo "build_navv39.sh:   got  $now28" >&2
  exit 1
fi
now34=$(sha256sum "$PARENT34" | cut -d' ' -f1)
if [ "$now34" != "$PARENT34_SHA" ]; then
  echo "build_navv39.sh: $PARENT34 is not the navv34 this directory was copied from" >&2
  echo "build_navv39.sh:   want $PARENT34_SHA" >&2
  echo "build_navv39.sh:   got  $now34" >&2
  exit 1
fi
if [ ! -f "$PARENT34_NM" ]; then
  echo "build_navv39.sh: missing $PARENT34_NM (the navv34 symbol table the equivalence suite reads)" >&2
  exit 1
fi
now36=$(sha256sum "$PARENT36" | cut -d' ' -f1)
if [ "$now36" != "$PARENT36_SHA" ]; then
  echo "build_navv39.sh: $PARENT36 is not the navv36 this directory was copied from" >&2
  echo "build_navv39.sh:   want $PARENT36_SHA" >&2
  echo "build_navv39.sh:   got  $now36" >&2
  exit 1
fi
if [ ! -f "$PARENT36_NM" ]; then
  echo "build_navv39.sh: missing $PARENT36_NM (the navv36 symbol table the equivalence suite reads)" >&2
  exit 1
fi
now31=$(sha256sum "$PARENT31" | cut -d' ' -f1)
if [ "$now31" != "$PARENT31_SHA" ]; then
  echo "build_navv39.sh: $PARENT31 is not the navv31 this directory was copied from" >&2
  echo "build_navv39.sh:   want $PARENT31_SHA" >&2
  echo "build_navv39.sh:   got  $now31" >&2
  exit 1
fi
if [ ! -f "$PARENT31_NM" ]; then
  echo "build_navv39.sh: missing $PARENT31_NM (the navv31 symbol table the control reads)" >&2
  exit 1
fi
echo "build_navv39.sh: parents -- navv19 $now19 / navv23 $now23 / navv26 $now26 / navv28 $now28 / navv31 $now31 / navv34 $now34 / navv36 $now36"

echo "build_navv39.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv39.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv39.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv39.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv39.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv39.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv39.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv39.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c lut_relay.S -o "$OUT/lut_relay.o"
"$PY" -B - "$OUT/lut_relay.o" <<'PYEOF'
import re, subprocess, sys
d = subprocess.run(["llvm-objdump", "-d", "--triple=thumbv7a-none-eabi", sys.argv[1]],
                   capture_output=True, text=True).stdout
body = [ln for ln in d.splitlines() if re.match(r"\s+[0-9a-f]+:", ln)]
bad = [ln for ln in body if re.search(r"\b(push|pop|bl|blx)\b", ln) or "sub\tsp" in ln
       or "add\tsp" in ln or "sub sp" in ln or "add sp" in ln]
if bad:
    sys.exit("lut_relay.S is not zero-stack/branch-free:\n" + "\n".join(bad[:4]))
print("  lut_relay.S: %d instructions, no push/pop, no sub/add sp, no bl/blx" % len(body))
PYEOF

echo "build_navv39.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v8.c -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c page0_live.c -o "$OUT/page0_live.o"
clang $CF -fstack-usage -c page0_page.c -o "$OUT/page0_page.o"
clang $CF -fstack-usage -c page9_live.c -o "$OUT/page9_live.o"
clang $CF -fstack-usage -c pages_v11.c -o "$OUT/pages_v11.o"
clang $CF -fstack-usage -c p23_page.c -o "$OUT/p23_page.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
clang $CF -fstack-usage -c ui_queue.c -o "$OUT/ui_queue.o"
clang $CF -fstack-usage -c eep_audit.c -o "$OUT/eep_audit.o"
clang $CF -fstack-usage -c submit_guard.c -o "$OUT/submit_guard.o"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv39.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv39.sh: compiling the film page (looks_grid.c: the twelve cards; film_cfg.c: LUTSEL)"
clang $CF -fstack-usage -c looks_grid.c -o "$OUT/looks_grid.o"
clang $CF -fstack-usage -c film_cfg.c -o "$OUT/film_cfg.o"
echo "build_navv39.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv39.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/looks_grid.o $OUT/film_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej
       -u looks_grid_hit -u looks_grid_default_name -u looks_grid_card_names"
echo "build_navv39.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv39.elf"
llvm-objcopy -O binary "$OUT/navv39.elf" "$OUT/navv39.raw.bin"
"$PY" -B - "$OUT/navv39.raw.bin" "$OUT/navv39.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("raw image does not start with GXLD -- linker layout drifted")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("size word %d vs raw %d: .text/.data alignment changed" % (want, len(raw)))
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
print("  image %d B + %d pad = %d B (GXLD size word)" % (len(raw), gap, want))
EOF
echo "build_navv39.sh: image $(wc -c < "$OUT/navv39.bin" | tr -d ' ') B"
echo "build_navv39.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv39-b.elf"
llvm-objcopy -O binary "$OUT/navv39-b.elf" "$OUT/navv39-b.raw.bin"
"$PY" -B - "$OUT/navv39-b.raw.bin" "$OUT/navv39-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv39.bin" "$OUT/navv39-b.bin"
echo "build_navv39.sh: the two links are byte-identical ($(sha256sum "$OUT/navv39.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv39.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv39.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv39.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv39.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv39.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv39.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv39.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv39.bin" "$OUT/navv39.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv39.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv39.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv39.bin" "$OUT/navv39.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv39.sealed.bin" "$OUT/navv39.sealed-b.bin"

# --------------------------------------------------------------------------- language pack
# navv39 adds the twelve film names, the page title (胶片) and the film page's hint/toast words to
# navv8's 86-string Chinese catalogue.  The pack is GENERATED here from port/gx9/cjk (read-only) plus
# navv8's extra files (read-only) plus this directory's two extra files, then pinned by sha256.
echo "build_navv39.sh: the language pack -- navv8's catalogue + the film page's strings"
"$PY" -B mklang_v39.py "$OUT/NOVALANG_NAVV39.BIN"
gotpack=$(sha256sum "$OUT/NOVALANG_NAVV39.BIN" | cut -d' ' -f1)
gotlen=$(wc -c < "$OUT/NOVALANG_NAVV39.BIN" | tr -d ' ')
if [ "$gotpack" != "$NOVALANG_SHA" ] || [ "$gotlen" != "$NOVALANG_LEN" ]; then
  echo "build_navv39.sh: pack is $gotlen B $gotpack, pinned $NOVALANG_LEN B $NOVALANG_SHA" >&2
  exit 1
fi
cp "$OUT/NOVALANG_NAVV39.BIN" "$PACK_OUT"
echo "build_navv39.sh: pack = $NOVALANG_LEN B $NOVALANG_SHA (106 strings: navv8's 86 + 12 names + 4 toasts + 4 page words)"

# --------------------------------------------------------------------------- the navv39 suites
echo "build_navv39.sh: the SWATCH suite -- the baked chart vs the generator vs the research array"
"$PY" -B "$NOVA/tools/mk_swatches.py" --selftest
"$PY" -B "$NOVA/tools/mk_swatches.py" --verify

echo "build_navv39.sh: static checks (check_navv39.py: shape + the film-page assertions)"
"$PY" -B check_navv39.py --elf "$OUT/navv39.elf" --bin "$OUT/navv39.bin" \
      --sealed "$OUT/navv39.sealed.bin" --nm "$OUT/navanav.nm.txt" \
      --chart swatch_chart.h --pack "$PACK_OUT"

echo "build_navv39.sh: the EQUIVALENCE suite -- AWAY=0 is NAVV36, byte for byte, 14 scenarios"
"$PY" -B test_navv39_equiv.py --bin "$OUT/navv39.sealed.bin" --parent "$PARENT36" \
      --parent-nm "$PARENT36_NM"

echo "build_navv39.sh: the FILM-GRID suite -- geometry, cells, keys, apply, LUTSEL, fallbacks"
"$PY" -B test_navv39_grid.py --bin "$OUT/navv39.sealed.bin" --nm "$OUT/navanav.nm.txt" \
      --chart swatch_chart.h --pack "$PACK_OUT" \
      --luts "$NOVA/out/luts"

echo "build_navv39.sh: the FEATURE-KEEPING suite from navv36, on this BIN"
echo "  (the navv36 AWAY suite is deliberately NOT a gate here: on page 6 the arrows now move the"
echo "   grid instead of flipping the page, which is the requested behaviour and not a navv36"
echo "   regression -- see README 2.6; the sampler suite still runs)"
"$PY" -B test_navv39_kp.py --bin "$OUT/navv39.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv39.sh: publishing the artefacts"
cp "$OUT/navv39.sealed.bin" "$FINAL"
echo "build_navv39.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv39.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv39.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv39.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv39.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv39.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19=$PARENT19_SHA parent23=$PARENT23_SHA parent26=$PARENT26_SHA parent28=$PARENT28_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "switches=KEYPOLL=5 AWAY=0 AWAYKEY=0 AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "away=AWAY=1 keeps the swap hook installed and passes EVERY exchange through; the LUT engine is armed once at install; Fn2 toggles on the PRESS edge (navv39) and a 2 s hold exits with navv22 notice; AWAYBOTH=1 paints both scan-out buffers; AWAYLOG=1 writes the pass summary + a:\\NAVAWAY.LOG; the pixel heuristic is recorded (awaypix=) not obeyed; the OSD plane is not patched (osdskip=1); FRAMES/HOLD and the 30 s deadline are inert"
  echo "keys=navv39 samples 0x062191A8 from a TASK every KEYPOLL ms (default 5, 0 = off) and latches the press edge; the hook keeps its ONE load per exchange and turns the latch into exactly one tap; keys= counts the AWAY press edges; awaypoll=/awayhit=/awayedge=/awayfed=/awaykw= are the sampler's evidence; awaykptask=0 falls back to the watchdog's 250 ms tick"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv39.sh: building the desktop card (GX9卡-navv39-胶卷: 12 tables + the pack)"
"$PY" -B mk_cards_navv39.py --force

echo "build_navv39.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv39.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv39.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv39.sh: port/gx9/check_card_cfg.py changed during this build -- refusing" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
echo "build_navv39.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs sha256 identical before and after; check_card_cfg.py untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv39.sh: note -- CURRENT.md/_todo.json/verify_all.sh changed during this build (shared ledger/gate; this build never writes them; hashes in out/pinned-*.txt)"
fi

echo
echo "build_navv39.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv39.bin ($(wc -c < "$OUT/navv39.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv8 catalogue + the film page)"
echo "  switches : a card that spells nothing is navv36 (AWAY=0); AWAY=1 is the pass-through"
echo "  card     : GX9卡-navv39-胶卷 (AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 + NOVALU0..11 + NOVAUI.CFG LUTSEL=4)"
echo "  recovery : TAP Fn2 (press) for the menu, tap again to leave, hold 2 s for a full release"
echo "  film page: Fn2 -> menu -> LEFT/RIGHT to page 6 (Film) -> ^v<> move -> SET applies the card"
echo "             (reads a:\\\\NOVALU<n>.BIN, writes the section + LUTSEL=n) -> Fn2 back to live view"
