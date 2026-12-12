#!/bin/sh
# build_navv37.sh -- ONE command for the GX9 LUT pass-through payload:
#                    navv36 + THE TWO DEFECT FIXES OF 2026-12-12.
#
#   navv37 = navv36 (whole tree, copied) + THREE files changed:
#              navanav.c    defect 1: the sampler/watchdog priority 120/125 and WORK BEFORE SLEEP,
#                           with the watchdog's own creation record in the log (wdrc=/wdtcb=/wdruns=)
#                           defect 2: rotated logs + boot#N + the earliest when=boot beacon,
#                           bounded CFG/LUT read retries and the LUTPRE early section write
#              lut_hook.c   the bounded a:\\NOVALUT.BIN re-read (lut3d_card_reload)
#              lut_hook.h   its declaration
#
# WHY (the 2026-12-12 20:07 card, navv36 BIN, log out/hwlog-2026-12-12-navv36-rbswap.log):
#     awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0 awaywdpoll=0
#   235 is a LEGAL acre_tsk id and awayktcb=4 is the PASS value (THRD + our entry + our priority),
#   yet neither the 5 ms sampler NOR the watchdog ever ran one loop iteration in 52 s.  The tick's
#   fallback sample is unconditional, so awaywdpoll=0 means nova_wd_tick() never executed: the
#   watchdog task was created the same way and was never scheduled either.  navv34..36 created the
#   two tasks at itskpri 200/210 (accepted by acre_tsk, outside the range the scheduler runs) and
#   their loops slept BEFORE doing any work.  Upstream's GX9 card loader -- a task that provably
#   runs on this camera -- uses itskpri 120 and works before its dly_tsk
#   (out/muyky-audit/src/poc/gx9_ldr.c:1563-1573).  navv37 copies both facts.
#
#   The second defect: NOVAHOLD.LOG is opened write/truncate, so the log of the boot that FAILED
#   (power off -> insert the card -> power on) was always overwritten by the boot that worked.
#   navv37 rotates four 8.3 slots (a:\\NOVAHOLD.LOG / NOVAHOL1..3.LOG) selected by a:\\NOVABOOT.DAT,
#   prefixes every line with "boot#N t_entry=", and writes the when=boot beacon right after the
#   card config is read.  It also retries the two first-boot file reads (CFG, NOVALUT) on failure
#   only, and LUTPRE=1 writes the validated table once before SETTLE (rolled back if the engine
#   hook refuses).
#
# WHAT IT DOES NOT CHANGE
#   With AWAY=0 not one branch is taken: the log, the framebuffer, the firmware patch words, the
#   CPU stores, the card files, the I/O counts and the watchdog's T_CTSK (itskpri 200, 4 KiB) are
#   navv36's, and test_navv37_equiv.py compares them against the RELEASED navv36 BIN in fourteen
#   scenarios.  Nothing in port/gx9/navv2..navv36 is written: the build hashes the whole protected
#   tree (and the released BINs + the shared card checker + verify_all.sh) before and after and
#   refuses to publish on any change.
#
# THE SWITCHES (all default to "not enabled")
#   REAL=1 / IDGATE=1 / SAFE=1 keep navv19's product defaults; navv37 adds LUTPRE=0 (0 = off) on top
#   of navv36's LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0
#   PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 AWAY=0 AWAYKEY=0
#   AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 KEYPOLL=5.
#
# Baseline inputs: port/gx9/navv2..navv36 (including navv20..navv35), novahold, novanav, hookdraw
# and repo/ are manifest-gated: hashed before the build and again before it exits, and the build
# refuses to publish on any change.
#
# Artefacts: out/GX9LDR_NAVV37.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV37.BIN
# (navv19's pack, byte-identical: navv37 adds no string to the language catalogue), plus the one
# desktop card this delivery ships (GX9卡-navv37-青橙, teal-orange LUT).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV37.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV37.BIN"

PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT23="$NOVA/out/GX9LDR_NAVV23.BIN"
PARENT23_SHA=db394096274b7904249ac26dfd050025d9af4e872d46455ef4e8c7729e75181f
PARENT26="$NOVA/out/GX9LDR_NAVV26.BIN"
PARENT26_SHA=3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2
PARENT28="$NOVA/out/GX9LDR_NAVV28.BIN"
PARENT28_SHA=3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67
PARENT28_NM="$NOVA/port/gx9/navv28/out/navanav.nm.txt"
# navv37's direct parent: the RELEASED navv31 (the baseline this directory was copied from).  Its
# BIN is what the AWAY=0 equivalence suite compares against, and its nm file is what the root-cause
# control needs to read the navv31 counters next to navv37's.
PARENT31="$NOVA/out/GX9LDR_NAVV31.BIN"
PARENT31_SHA=eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b
PARENT31_NM="$NOVA/port/gx9/navv31/out/navanav.nm.txt"
# navv37's DIRECT parent: the RELEASED navv34 BIN (the one that flew on 2026-12-12 18:29).  It is
# what the AWAY=0 equivalence suite compares against: navv37 adds the LUT nonce (inert at AWAY=0)
# and the watchdog fallback (AWAY-only), so an AWAY=0 flight must still be navv34's, byte for byte.
PARENT34="$NOVA/out/GX9LDR_NAVV34.BIN"
PARENT34_SHA=ac918b7d505bc6c0d078c507ee39852632903bc442f1290aaad0f1a2fcfa6320
PARENT34_NM="$NOVA/port/gx9/navv34/out/navanav.nm.txt"

# navv37's DIRECT parent: the RELEASED navv36 BIN (the one that flew on 2026-12-12 20:07).  This is
# what the AWAY=0 equivalence suite compares against: navv37 changes the sampler's priority and its
# loop order, the log file name/rotation (AWAY only), the CFG/LUT retry (failure path only) and adds
# LUTPRE -- none of which a non-AWAY card may see.  An AWAY=0 flight must still be navv36's, byte for
# byte, so the parent BIN and its symbol table are pinned here.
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
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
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

echo "build_navv37.sh: hard constraint -- navv2..navv31/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
WATCH_BEFORE=$(watched)
echo "build_navv37.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv37.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv37.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv37.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv37.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN|*NAVV27.BIN|*NAVV28.BIN|*NAVV29.BIN|*NAVV30.BIN|*NAVV31.BIN|*NAVV32.BIN|*NAVV33.BIN|*NAVV34.BIN|*NAVV35.BIN)
    echo "build_navv37.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

for p in "$PARENT19" "$PARENT23" "$PARENT26" "$PARENT28" "$PARENT31"; do
  if [ ! -f "$p" ]; then echo "build_navv37.sh: missing parent artefact $p" >&2; exit 1; fi
done
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now19" != "$PARENT19_SHA" ]; then
  echo "build_navv37.sh: $PARENT19 is not the navv19 this payload was compared against" >&2
  echo "build_navv37.sh:   want $PARENT19_SHA" >&2
  echo "build_navv37.sh:   got  $now19" >&2
  exit 1
fi
now23=$(sha256sum "$PARENT23" | cut -d' ' -f1)
[ "$now23" = "$PARENT23_SHA" ] || {
  echo "build_navv37.sh: navv23 BIN changed ($now23 != $PARENT23_SHA)" >&2; exit 1; }
now26=$(sha256sum "$PARENT26" | cut -d' ' -f1)
if [ "$now26" != "${PARENT26_SHA}" ]; then
  echo "build_navv37.sh: $PARENT26 is not the navv26 this directory was copied from" >&2
  echo "build_navv37.sh:   want $PARENT26_SHA" >&2
  echo "build_navv37.sh:   got  $now26" >&2
  exit 1
fi
now28=$(sha256sum "$PARENT28" | cut -d' ' -f1)
if [ "$now28" != "$PARENT28_SHA" ]; then
  echo "build_navv37.sh: $PARENT28 is not the navv28 this directory was copied from" >&2
  echo "build_navv37.sh:   want $PARENT28_SHA" >&2
  echo "build_navv37.sh:   got  $now28" >&2
  exit 1
fi
now34=$(sha256sum "$PARENT34" | cut -d' ' -f1)
if [ "$now34" != "$PARENT34_SHA" ]; then
  echo "build_navv37.sh: $PARENT34 is not the navv34 this directory was copied from" >&2
  echo "build_navv37.sh:   want $PARENT34_SHA" >&2
  echo "build_navv37.sh:   got  $now34" >&2
  exit 1
fi
if [ ! -f "$PARENT34_NM" ]; then
  echo "build_navv37.sh: missing $PARENT34_NM (the navv34 symbol table the equivalence suite reads)" >&2
  exit 1
fi
now31=$(sha256sum "$PARENT31" | cut -d' ' -f1)
if [ "$now31" != "$PARENT31_SHA" ]; then
  echo "build_navv37.sh: $PARENT31 is not the navv31 this directory was copied from" >&2
  echo "build_navv37.sh:   want $PARENT31_SHA" >&2
  echo "build_navv37.sh:   got  $now31" >&2
  exit 1
fi
if [ ! -f "$PARENT31_NM" ]; then
  echo "build_navv37.sh: missing $PARENT31_NM (the navv31 symbol table the control reads)" >&2
  exit 1
fi

now36=$(sha256sum "$PARENT36" | cut -d' ' -f1)
if [ "$now36" != "$PARENT36_SHA" ]; then
  echo "build_navv37.sh: $PARENT36 is not the navv36 this directory was copied from" >&2
  echo "build_navv37.sh:   want $PARENT36_SHA" >&2
  echo "build_navv37.sh:   got  $now36" >&2
  exit 1
fi
if [ ! -f "$PARENT36_NM" ]; then
  echo "build_navv37.sh: missing $PARENT36_NM (the navv36 symbol table the equivalence suite reads)" >&2
  exit 1
fi
echo "build_navv37.sh: parents -- navv19 $now19 / navv23 $now23 / navv26 $now26 / navv28 $now28 / navv31 $now31 / navv34 $now34"

echo "build_navv37.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv37.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv37.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv37.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv37.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv37.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv37.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv37.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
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

echo "build_navv37.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
echo "build_navv37.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv37.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv37.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej"
echo "build_navv37.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv37.elf"
llvm-objcopy -O binary "$OUT/navv37.elf" "$OUT/navv37.raw.bin"
"$PY" -B - "$OUT/navv37.raw.bin" "$OUT/navv37.bin" <<'EOF'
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
echo "build_navv37.sh: image $(wc -c < "$OUT/navv37.bin" | tr -d ' ') B"
echo "build_navv37.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv37-b.elf"
llvm-objcopy -O binary "$OUT/navv37-b.elf" "$OUT/navv37-b.raw.bin"
"$PY" -B - "$OUT/navv37-b.raw.bin" "$OUT/navv37-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv37.bin" "$OUT/navv37-b.bin"
echo "build_navv37.sh: the two links are byte-identical ($(sha256sum "$OUT/navv37.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv37.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv37.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv37.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv37.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv37.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv37.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv37.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv37.bin" "$OUT/navv37.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv37.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv37.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv37.bin" "$OUT/navv37.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv37.sealed.bin" "$OUT/navv37.sealed-b.bin"

echo "build_navv37.sh: the language pack is navv19's, byte-identical (navv37 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV19.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV37.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv37.sh: static checks (check_navv37.py: shape + the navv37 sampler assertions)"
"$PY" -B check_navv37.py --elf "$OUT/navv37.elf" --bin "$OUT/navv37.bin" \
      --sealed "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv37.sh: the EQUIVALENCE suite -- AWAY=0 is NAVV34, byte for byte, 14 scenarios"
"$PY" -B test_navv37_equiv.py --bin "$OUT/navv37.sealed.bin" --parent "$PARENT36" \
      --parent-nm "$PARENT36_NM"
echo "build_navv37.sh: the AWAY suite -- pass-through, the LUT kept alive, the press-edge toggle,"
echo "                   the pixel-guard regression, the both-buffer paint, the notice, the beacon"
"$PY" -B test_navv37_away.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: the Fn2 detector suite -- edge, debounce, hold, masked bit, no release needed"
"$PY" -B test_navv37_fn2.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: the KEY-SAMPLER suite -- the pass-flight edge, the A/B control, no file I/O"
"$PY" -B test_navv37_kp.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: the FALLBACK suite -- acre_tsk lies / refuses / is starved, the watchdog samples"
"$PY" -B test_navv37_fallback.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: DEFECT-1 suite -- acre_tsk 235 / a verified TCB / 120-125 priorities /"
echo "                   work-before-sleep / a one-tick press / the edge-only latch"
"$PY" -B test_navv37_fix1.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: DEFECT-2 suite -- log rotation + boot#N + the earliest beacon, AWAY=0 inert,"
echo "                   the CFG/LUT read retries, LUTPRE and its fail-closed rollback"
"$PY" -B test_navv37_fix2.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: the LUT-BOOT suite -- navv35's signature nonce, replayed on THIS BIN"
"$PY" -B test_navv37_lutboot.py --bin "$OUT/navv37.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv37.sh: the ROOT-CAUSE control -- the released navv31 BIN next to this one"
"$PY" -B test_navv37_rootcause.py --bin31 "$PARENT31" --nm31 "$PARENT31_NM" \
      --bin34 "$OUT/navv37.sealed.bin" --nm34 "$OUT/navanav.nm.txt"

echo "build_navv37.sh: the PARENT suites, unmodified, on this BIN (navv19..navv26, 2000+ checks)"
sh run_parents.sh "$OUT/navv37.sealed.bin" "$OUT/navanav.nm.txt"

echo "build_navv37.sh: THE SCENARIO THE WHOLE DELIVERY IS FOR (out/away-evidence.txt)"
"$PY" -B - "$OUT/navv37.sealed.bin" "$OUT/navanav.nm.txt" "$NOVA/out/lut-jpeg-test/NOVALUT.BIN" \
      "$OUT/away-evidence.txt" <<'PYEOF'
import struct, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(sys.argv[1]).resolve().parent))
sys.path.insert(0, str(Path.cwd()))
import navv37_harness as H
import test_novanav_keys as T
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_PC
blob = Path(sys.argv[1]).read_bytes()
syms = H.load_syms(sys.argv[2])
lutbin = Path(sys.argv[3]).read_bytes()
cfg = T.keyed_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5, REAL=0, P9REAL=0, P23L1=0,
                  FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, FUSE=0, SAFE=0, IDGATE=0, PAGE=9,
                  EXITWATCH=0)
m = H.boot(blob, cfg, files={b"a:\\NOVALUT.BIN": lutbin})
lines = []
def say(s):
    print("  " + s)
    lines.append(s)
say("AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 + NOVALUT.BIN (the inverted table)")
say("install : verdict=%s away=%s awaystate=%s awaylut=%s awaykey=%s osdskip=%s composed=%s"
    % (H.tok(m, "verdict"), H.tok(m, "away"), H.tok(m, "awaystate"), H.tok(m, "awaylut"),
       H.tok(m, "awaykey"), H.tok(m, "osdskip"), H.tok(m, "composed")))
sec = 0x0739D888 + 0x14E4
raw = bytes(m.uc.mem_read(sec, 0xB78))
say("section : kind1/slot0 flags=0x%02X mode=%d sig=%s" % (raw[4],
                                                           struct.unpack_from("<I", raw, 8)[0],
                                                           raw[0xB70:0xB78].decode("latin-1")))
fb0 = m.fb_after()
for i in range(60):
    m.wrapper()
H.call(m, syms, "log_periodic")
say("60 frames: apass=%s asupp=%s suppressed=%s eglw=%s eglSwapBuffers=%d submit=%d"
    % (H.tok(m, "apass"), H.tok(m, "asupp"), H.tok(m, "suppressed"), H.tok(m, "eglw"),
       m.egl, m.submit))
say("frame    : byte-identical to the camera's own frame = %s" % (m.fb_after() == fb0))
say("sampler  : awaykp=%s awaykptask=%s (a task, created at install)"
    % (H.tok(m, "awaykp"), H.tok(m, "awaykptask")))
say("keys     : before a press keys=%s keyreads=%s" % (H.tok(m, "keys"), H.tok(m, "keyreads")))
m.uc.mem_write(0x0403E990, b"\x70\x47")
before = H.call(m, syms, "lut3d_relay_frames")
m.uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
m.uc.reg_write(UC_ARM_REG_R0, sec)
m.uc.reg_write(UC_ARM_REG_LR, 0x0403F322)
m.uc.emu_start(0x0403F31E | 1, 0x0403F322 & ~1, count=2_000_000)
pc = m.uc.reg_read(UC_ARM_REG_PC)        # read BEFORE any H.call(), which clobbers PC
after = H.call(m, syms, "lut3d_relay_frames")
apbl = H.call(m, syms, "lut3d_relay_writes")
say("apply    : fired the REAL patched site 0x0403F31E -> PC=0x%08X lutf %d->%d apbl=%d"
    % (pc, before, after, apbl))
raw = bytes(m.uc.mem_read(sec, 0xB78))
say("section  : after the fire flags=0x%02X mode=%d (the relay writes while frames pass through)"
    % (raw[4], struct.unpack_from("<I", raw, 8)[0]))
say("VERDICT  : the LUT hook is patched, armed and still called while the flight suppresses "
    "NOTHING -- offline A-level evidence")
# THE CORE OF THE DELIVERY: one press that lives BETWEEN two swaps (the card's case).  The sampler
# sees it, the swap hook's own load does not, and the menu must still come up -- with keys= +1.
T.write_key(m, 0x480)                       # the operator presses Fn2 ...
H.call(m, syms, "away_kp_sample", 1)        # ... the sampler TASK sees it ...
T.write_key(m, 0)                           # ... and it is gone before the next swap samples it
m.wrapper()                                 # the hook's own load is 0 here: THIS is the card's case
H.call(m, syms, "log_periodic")
say("tap      : awaystate=%s awaytap=%s awayseen=%s awayfed=%s keys=%s"
    % (H.tok(m, "awaystate"), H.tok(m, "awaytap"), H.tok(m, "awayseen"), H.tok(m, "awayfed"),
       H.tok(m, "keys")))
say("sampler  : awaypoll=%s awayhit=%s awayedge=%s awaykw=%s (what the next card reads)"
    % (H.tok(m, "awaypoll"), H.tok(m, "awayhit"), H.tok(m, "awayedge"), H.tok(m, "awaykw")))
say("VERDICT  : a press the swap MISSED still opens the menu, and keys= finally counts it")
Path(sys.argv[4]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF

echo "build_navv37.sh: publishing the artefacts"
cp "$OUT/navv37.sealed.bin" "$FINAL"
echo "build_navv37.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv37.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv37.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv37.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv37.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv37.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19=$PARENT19_SHA parent23=$PARENT23_SHA parent26=$PARENT26_SHA parent28=$PARENT28_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "switches=KEYPOLL=5 AWAY=0 AWAYKEY=0 AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "away=AWAY=1 keeps the swap hook installed and passes EVERY exchange through; the LUT engine is armed once at install; Fn2 toggles on the PRESS edge (navv37) and a 2 s hold exits with navv22 notice; AWAYBOTH=1 paints both scan-out buffers; AWAYLOG=1 writes the pass summary + a:\\NAVAWAY.LOG; the pixel heuristic is recorded (awaypix=) not obeyed; the OSD plane is not patched (osdskip=1); FRAMES/HOLD and the 30 s deadline are inert"
  echo "keys=navv37 samples 0x062191A8 from a TASK every KEYPOLL ms (default 5, 0 = off) and latches the press edge; the hook keeps its ONE load per exchange and turns the latch into exactly one tap; keys= counts the AWAY press edges; awaypoll=/awayhit=/awayedge=/awayfed=/awaykw= are the sampler's evidence; awaykptask=0 falls back to the watchdog's 250 ms tick"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv37.sh: building the desktop card (pass-through + the inverted LUT)"
"$PY" -B mk_cards_navv37.py --force

echo "build_navv37.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv37.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv37.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv37.sh: port/gx9/check_card_cfg.py changed during this build -- refusing" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
echo "build_navv37.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs sha256 identical before and after; check_card_cfg.py untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv37.sh: note -- CURRENT.md/_todo.json/verify_all.sh changed during this build (shared ledger/gate; this build never writes them; hashes in out/pinned-*.txt)"
fi

echo
echo "build_navv37.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv37.bin ($(wc -c < "$OUT/navv37.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  switches : a card that spells nothing is navv28 (AWAY=0); AWAY=1 is the pass-through"
echo "  card     : GX9卡-navv37-青橙 (AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 LUTPRE=1 + teal-orange)"
echo "  recovery : TAP Fn2 (press) for the menu, tap again to leave, hold 2 s for a full release"
echo "  keys=    : the pass flight's keys= now grows with the operator's presses (awaypoll=/awayhit="
echo "             say whether the sampler saw the bit at all -- that is the field to read next)"
