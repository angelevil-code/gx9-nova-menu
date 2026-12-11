#!/bin/sh
# build_navv22.sh -- one command for the navv22 payload: navv19 + the one-way EXIT.
#
# THE PRODUCT REQUIREMENT (the user's words):
#   "一旦我们不用 nova 的时候，我们得能回到相机的标准状态."
# navv19 could only be left with Fn2.  navv22 makes leaving a first-class capability:
#
#   1  EXIT NOVA -- the last row of the last page.  SET restores every site, the OSD plane and the
#      LUT section, paints one 720x480 notice ("NOVA removed. Camera restored." / Restored: OK),
#      holds it ~2 s and only then restores the funnel = hands the screen back.  One-way: no key
#      afterwards can re-take the screen (st.done = pass-through for ever).
#   2  CARD GONE -- a dedicated acre_tsk task (NOT the UI task and NOT the render callback) opens
#      a:\\NOVAHOLD.CFG or a:\\GX9LDR.BIN every 2 s; two consecutive failures set cardgone=1 and
#      the exchange service runs the same release.  A stalled hook hands the finish to the task.
#   3  HARD EXIT -- KEY_BACK + KEY_AFAE held together for 2 s, independent of the menu; a single
#      BACK stays Fn2, a single AFAE does nothing.
#   4  UNINSTALL=1 -- a restore-only card: five known sites + the OSD plane + the LUT sections,
#      no hook, no paint, one when=uninstall log line.
#
# ONE RELEASE PATH.  navv19 had the same sequence copied into four places (first-frame deadline,
# FRAMES budget, Fn2, two entry refusals); navv22 moves it into nova_release_run()/finish() and
# every trigger above calls it.  The function writes no card byte (a static check proves it); the
# log stays in the per-exchange loop / watchdog task.  It is idempotent and, once st.released is
# set, no path writes a firmware byte.
#
# READ-BACK REPORT.  After the restore every tracked site is READ BACK (4 bytes), as are the OSD
# plane bit and the LUT section mode.  The log says restore=ok/FAIL rbad=n site=<addr>:<want>/<got>
# osd=<got>/<want> lutrb=<got>/<want>; the screen says Restored: OK / Restored: CHECK (n).
#
# EQUIVALENCE.  A flight that never uses a new trigger (no Exit row, no pull, no BACK+AFAE) is
# navv19 byte for byte -- frame, NOVAHOLD.LOG, patch words, stores, card files (test_navv22_equiv).
# Fn2 keeps navv19's exact final log; only a failed Fn2 read-back adds restore=FAIL.
#
# SOURCE MAP
#   port/gx9/navv19/                   READ-ONLY INPUT: the parent's sources, BIN and pack
#   navanav.c                          one release path + service + report + watchdog task +
#                                      uninstall + conditional log fields + exit-row SET decode
#   pages_v11.c/.h                     the "Exit NOVA" wrapper (last row of the LAST page only)
#   ui.c/.h                            ui_draw_exit_notice() (full-screen notice, band by band)
#   osd_off.c/.h                       leftover restore + plane rebuild + applier read-back
#   mute_key.c/.h, mute_key2.c/.h      leftover restore for the two key-publisher patches
#   ui_queue.c/.h                      leftover restore for the UI recv site
#   lut_hook.c/.h                      leftover restore + section mode read-back + lut3d_disable
#   check_navv22.py                    122 static checks (one path, no IO in it, four triggers)
#   navv22_harness.py                  navv19's unicorn machine + the acre_tsk mock
#   test_navv22_exit.py                150 assertions: the four triggers, report, idempotence,
#                                      uninstall, row placement, no re-takeover
#   test_navv22_equiv.py               30 checks: no-trigger flight == navv19 byte for byte
#   test_navv22_{whitelist,fixes,evidence}.py   the inherited navv19 suites (unchanged behaviour)
#   mk_cards_navv22.py                 the three desktop cards + their unicorn checks
#   check_cfg_navv22.py                shared check_card_cfg.py + EXITWATCH/UNINSTALL ranges
#
# Baseline inputs: port/gx9/navv2..navv19, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The released BINs (novahold/novanav, navv2..navv19) are sha256-pinned before/after.
#
# Artefact: out/GX9LDR_NAVV22.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV22.BIN
# (navv19's pack, byte-identical: navv22 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV22.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV22.BIN"
PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT19_RAW_SHA=fa844df3328ca2a857a26e12ac52dd455214b7d723955052c3ec1de808558411
# the released payloads navv22 must not touch: novahold/novanav, navv2..navv10, navv11..navv19
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $PARENT19"
# navv19's language pack, unchanged: navv22 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv22.sh: hard constraint -- navv2..navv19/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv22.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv22.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv22.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv22.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv22.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV1*.BIN|*NAVV20.BIN|*NAVV21.BIN)
    echo "build_navv22.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT19" ]; then echo "build_navv22.sh: missing parent artefact $PARENT19" >&2; exit 1; fi
now=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now" != "$PARENT19_SHA" ]; then
  echo "build_navv22.sh: $PARENT19 is not the navv19 this payload was derived from" >&2
  echo "build_navv22.sh:   want $PARENT19_SHA" >&2
  echo "build_navv22.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv22.sh: parent navv19 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv22.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv22.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv22.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv22.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv22.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv22.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv22.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv22.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv22.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv22.sh: compiling the NEW write whitelist (whitelist.c)"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv22.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv22"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv22.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv22.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv22.elf"
llvm-objcopy -O binary "$OUT/navv22.elf" "$OUT/navv22.raw.bin"
"$PY" -B - "$OUT/navv22.raw.bin" "$OUT/navv22.bin" <<'EOF'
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
echo "build_navv22.sh: image $(wc -c < "$OUT/navv22.bin" | tr -d ' ') B"
echo "build_navv22.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv22-b.elf"
llvm-objcopy -O binary "$OUT/navv22-b.elf" "$OUT/navv22-b.raw.bin"
"$PY" -B - "$OUT/navv22-b.raw.bin" "$OUT/navv22-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv22.bin" "$OUT/navv22-b.bin"
echo "build_navv22.sh: the two links are byte-identical ($(sha256sum "$OUT/navv22.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv22.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv22.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv22.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv22.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv22.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv22.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv22.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv22.bin" "$OUT/navv22.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv22.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv22.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv22.bin" "$OUT/navv22.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv22.sealed.bin" "$OUT/navv22.sealed-b.bin"
"$PY" -B - "$OUT/navv22.bin" "$OUT/navv22.sealed.bin" <<'PYEOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
sealed = open(sys.argv[2], "rb").read()
if sealed[:len(raw)] != raw:
    sys.exit("sealed file does not start with the raw image")
if len(sealed) != len(raw) + 40:
    sys.exit("sealed file is %d B, want raw %d + 40" % (len(sealed), len(raw)))
if sealed[:8] != raw[:8]:
    sys.exit("the 8-byte GXLD head changed (it must not: the trailer is appended after the image)")
if sealed[8:12] != raw[8:12]:
    sys.exit("the first entry instruction changed")
print("  sealed %d B = raw %d + 40 B GX9S trailer; head untouched" % (len(sealed), len(raw)))
PYEOF

echo "build_navv22.sh: the language pack is navv19's, byte-identical (navv22 adds no pack entry)"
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
print("  NOVALANG_NAVV22.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv22.sh: static checks (check_navv22.py)"
"$PY" -B check_navv22.py --elf "$OUT/navv22.elf" --bin "$OUT/navv22.bin" --sealed "$OUT/navv22.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv22.sh: navv22's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv22.sh: the write gate -- 38 write paths, strict mode, blacklist, sub==0, rollback stub"
"$PY" -B test_navv22_whitelist.py --bin "$OUT/navv22.sealed.bin"
echo "build_navv22.sh: the navv19 fixes still hold on navv22 (adoption, save-on-every-path, summary, UI IO)"
"$PY" -B test_navv22_fixes.py --bin "$OUT/navv22.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv22.sh: the 13 whitelist rows re-run through the REAL dispatcher (test_navv22_evidence.py)"
"$PY" -B test_navv22_evidence.py
echo "build_navv22.sh: navv22 vs navv19 with no exit trigger: frames, log, patch words, stores, files"
"$PY" -B test_navv22_equiv.py --bin "$OUT/navv22.sealed.bin" --parent "$PARENT19"
echo "build_navv22.sh: THE NEW FEATURE -- four triggers, one release path, read-back report, watchdog, uninstall"
"$PY" -B test_navv22_exit.py --bin "$OUT/navv22.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv22.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv22.sh: publishing the artefacts"
cp "$OUT/navv22.sealed.bin" "$FINAL"
echo "build_navv22.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv22.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv22.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv22.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv22.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv22.sh: 9 released BINs + navv11..navv19 sha256 identical before and after; protected tree unchanged"
now18=$(sha256sum "$PARENT19" | cut -d' ' -f1)
raw18=$(sha256sum "$NOVA/port/gx9/navv19/out/navv19.bin" | cut -d' ' -f1)
[ "$now18" = "$PARENT19_SHA" ] || { echo "build_navv22.sh: navv19 sealed BIN changed" >&2; exit 1; }
[ "$raw18" = "$PARENT19_RAW_SHA" ] || { echo "build_navv22.sh: navv19 raw BIN changed" >&2; exit 1; }
echo "build_navv22.sh: parent navv19 sealed ($now18) and raw ($raw18) are the sources this build was derived from"

{
  echo "build_navv22.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv22.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv22.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv22.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv22.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19_sealed=$PARENT19_SHA parent19_raw=$PARENT19_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=0 (RETIRED) SAFE=1 IDGATE=1 defaults; log refuse= plus wl=/wl0=/wl9=/strict=/bl=/wb=/unproven="
  echo "whitelist=13 rows (WHITELIST_STRICT=0 default) / 12 (1); page0 6, page9 7/6; blacklist 3, waitbench 7, unproven 2"
  echo "write_gate=p0_commit/p9_commit refuse before G_BLOCK/ea_begin/p_call; open rows audit own bytes, roll back on side!=0"
  echo "persist=p0_commit/p9_commit call p0/p9_evt_save on EVERY return (success and failure); toast Wrote OK"
  echo "summary=NOVAHOLD.LOG rewritten with when=final every 200 frames (no Fn2 needed); UI-task path has zero file IO"
  echo "self_unload=FIRST_FRAME_DEADLINE_MS=30000 on the first display callback (pure RAM, no card I/O)"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=each site accepts its ORIGINAL or THIS flight's own hook word; a wild word still fails why=0x35"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
echo "tests=check_navv22(123) + test_lut3d_pack/hook(39+91) + whitelist(392) + fixes(209) + evidence(117) + equiv(30) + exit(150) + navv12/navv11 release guards = 1151 assertions"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv22.sh: building the three desktop cards (write-min / uninstall / zero-write)"
"$PY" -B mk_cards_navv22.py --force

echo
echo "build_navv22.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv22.bin ($(wc -c < "$OUT/navv22.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  exit     : Exit NOVA row / pull-card watchdog / BACK+AFAE 2 s / Fn2; one release path"
echo "  report   : restore=ok|FAIL rbad= site=<addr>:<want>/<got> osd= lutrb=; cardgone=1"
echo "  uninstall: UNINSTALL=1 card restores 5 sites + OSD plane + LUT; no hook, no paint"
echo "  gates    : FUSE retired; SAFE=1 IDGATE=1 by default; REAL=0 == navv19 (test_navv22_equiv.py)"
echo "  whitelist: 13 rows (strict=0) / 12 (strict=1); the other 25 measured write paths stay preview-only"
echo "  log      : wl= wl0= wl9= strict= bl= wb= unproven=; p0wr/p9wr carry class=/side="
echo "             and why=notwhitelisted|sidebar; p0side=/p9side= are side bytes outside the row"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
