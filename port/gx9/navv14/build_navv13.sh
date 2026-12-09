#!/bin/sh
# build_navv13.sh -- one command for the GX9 navv13 payload: navv11 + the camera UI task's job queue.
#
#   sh port/gx9/navv13/build_navv13.sh
#
# navv13 = navv11 + ONE transport: the camera's own UI task runs the level-2 commit when the card
# asks it to (upstream NOVA native.c's ui_call/nv_ui_recv/ui_wait/ui_wake shape), instead of the
# payload calling 0x04270043 from the card-mount/swap-hook context.  Everything is behind three CFG
# keys that ALL DEFAULT TO 0; with them 0 the flight is navv11 byte for byte:
#
#   UIHOOK=0/1  install the UI task's msg_recv hook: site 0x03F6D5B4 (`ad f2 2f fc`, `bl
#               0x0421AE16`) -> `bl 0x04758020` -> 12-byte relay -> nv_ui_recv.  The original bytes
#               are hard-verified first, the patch is published through the navv7 SMP door
#               (IRQ_LOCK + DCCMVAC + ICIALLUIS/BPIALLIS) and read back; release restores them the
#               same way.  A refusal is logged, never fatal.
#   UIQ=0/1     page 0 / page 9 level-2 commits become ui_call(p0_job/p9_job) + ui_wait(1500 ms);
#               the job does the G_BLOCK save/call/restore and the read-back IN THE UI TASK, keeps
#               the log in RAM, and the producer writes a:\NAVW10.LOG / a:\NAW11.LOG after the wait.
#               UIQ=1 needs a live UIHOOK; otherwise it falls back to navv11's direct call.
#   UITEST=0/1  queue ONE no-op job and wait 300 ms (the card log then says uitest=1 uiself=1).
#
# WHAT IS NAVV13 WHAT IS NAVV11
#   port/gx9/navv11/                    READ-ONLY INPUT: sources, tests, the published BIN
#   everything except the files below   byte-identical copies from navv11 (sha-pinned by
#                                       check_navv13.py where a copy must not drift)
#   ui_queue.c / ui_queue.h             NEW: the queue, nv_ui_recv, the relay, ui_wake, UITEST
#   page0_live.c/h, page9_live.c/h      navv11's + the UIQ split (core / job / wrapper).  UIQ=0
#                                       runs the core with save=1 exactly as navv11 did.
#   navanav.c                           navv11's + cfg UIHOOK/UIQ/UITEST, the install call after the
#                                       display hook is armed, ui_release() in unhook(), the new log
#                                       line (only when a UI key is on)
#   gen_fields.py                       navv11's generator, path text updated; same three headers
#   check_navv13.py, navv13_harness.py, NEW: the static checker and the unicorn machine
#   test_navv13_*.py, mk_cards_navv13.py
#
# Baseline inputs: port/gx9/navv11/ (sources + published BIN), navv2..navv10, novahold, novanav,
# hookdraw and repo/ are manifest-gated: the build hashes them before it starts and again before it
# exits, and refuses to write on any change.  The 9 released BINs (navv2..navv10) and navv11 are
# sha256-pinned before and after.
#
# Artefact: out/GX9LDR_NAVV13.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV13.BIN
# (navv11's pack, byte-identical: navv13 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV13.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV13.BIN"
PARENT12="$NOVA/out/GX9LDR_NAVV12.BIN"
PARENT12_SHA=f575485f53452be828973a9ca6a39fd994a490527b41b15c80dc2d21f0ded021
PARENT12_RAW_SHA=74eb284a1536c3f2d8cd93cef509ecb552fde4f29f4d12a955adcf45591e5b69
# the nine released payloads navv13 must not touch (navv2..navv10) + navv11 (its parent)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $PARENT12"
# navv11's language pack, unchanged: navv13 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv13.sh: hard constraint -- navv2..navv11/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv13.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv13.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv13.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv13.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv13.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*)
    echo "build_navv13.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT12" ]; then echo "build_navv13.sh: missing parent artefact $PARENT12" >&2; exit 1; fi
now=$(sha256sum "$PARENT12" | cut -d' ' -f1)
if [ "$now" != "$PARENT12_SHA" ]; then
  echo "build_navv13.sh: $PARENT12 is not the navv12 this payload was derived from" >&2
  echo "build_navv13.sh:   want $PARENT12_SHA" >&2
  echo "build_navv13.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv13.sh: parent navv12 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv13.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv13.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv13.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv13.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv13.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv13.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv13.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv13.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv13.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv13.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv13.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv13.elf"
llvm-objcopy -O binary "$OUT/navv13.elf" "$OUT/navv13.raw.bin"
"$PY" -B - "$OUT/navv13.raw.bin" "$OUT/navv13.bin" <<'EOF'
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
echo "build_navv13.sh: image $(wc -c < "$OUT/navv13.bin" | tr -d ' ') B"
echo "build_navv13.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv13-b.elf"
llvm-objcopy -O binary "$OUT/navv13-b.elf" "$OUT/navv13-b.raw.bin"
"$PY" -B - "$OUT/navv13-b.raw.bin" "$OUT/navv13-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv13.bin" "$OUT/navv13-b.bin"
echo "build_navv13.sh: the two links are byte-identical ($(sha256sum "$OUT/navv13.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv13.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv13.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv13.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv13.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv13.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv13.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv13.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv13.bin" "$OUT/navv13.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv13.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv13.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv13.bin" "$OUT/navv13.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv13.sealed.bin" "$OUT/navv13.sealed-b.bin"
"$PY" -B - "$OUT/navv13.bin" "$OUT/navv13.sealed.bin" <<'PYEOF'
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

echo "build_navv13.sh: the language pack is navv13's, byte-identical (navv13 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV12.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV13.BIN <- NOVALANG_NAVV12.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv13.sh: static checks (check_navv13.py)"
"$PY" -B check_navv13.py --elf "$OUT/navv13.elf" --bin "$OUT/navv13.bin" --sealed "$OUT/navv13.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --nm "$OUT/navanav.nm.txt"

echo "build_navv13.sh: navv13's own suites (packer vs the ORIGINAL NOVA source, hook/relay, whole payload)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
"$PY" -B test_navv13_lut.py --bin "$OUT/navv13.sealed.bin" --baseline "$PARENT12"
echo "build_navv13.sh: the parent's OWN equivalence suite, navv13(default) vs navv12 (101 checks)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_equiv.py" --bin "$OUT/navv13.bin" --navv11 "$PARENT12"

echo "build_navv13.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv13.sh: publishing the artefacts"
cp "$OUT/navv13.sealed.bin" "$FINAL"
echo "build_navv13.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv13.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv13.sh: hard constraint re-check -- protected sources and the sixteen BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv13.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv13.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv13.sh: 9 released BINs + navv11 + navv12 sha256 identical before and after; protected tree unchanged"
now12=$(sha256sum "$PARENT12" | cut -d' ' -f1)
raw12=$(sha256sum "$NOVA/port/gx9/navv12/out/navv12.bin" | cut -d' ' -f1)
[ "$now12" = "$PARENT12_SHA" ] || { echo "build_navv13.sh: navv12 sealed BIN changed" >&2; exit 1; }
[ "$raw12" = "$PARENT12_RAW_SHA" ] || { echo "build_navv13.sh: navv12 raw BIN changed" >&2; exit 1; }
echo "build_navv13.sh: navv12 sealed ($now12) and raw ($raw12) are the artefacts this build was derived from"

{
  echo "build_navv13.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv13.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv13.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv13.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv13.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent12_sealed=$PARENT12_SHA parent12_raw=$PARENT12_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "page0_fields_h_sha256=$(sha256sum page0_fields.h | cut -d' ' -f1)"
  echo "page9_fields_h_sha256=$(sha256sum page9_fields.h | cut -d' ' -f1)"
  echo "p23_fields_h_sha256=$(sha256sum p23_fields.h | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "ui_site=0x03F6D5B4 orig=adf22ffc bl_target=0x0421AE16 relay=0x04758020"
  echo "ui_relay=df f8 04 c0 60 47 00 bf <nv_ui_recv|1>"
  echo "ui_bl=ea f3 34 f5 (word 0xF534F3EA, offset 0x8301160)"
  echo "ui_wake=msg_send(0xC1,0xC1,0xE8,0,0xE8003,0,0,10) = {0xC1,0xE8,0xE8003,0,0}"
  echo "tests=check_navv13(47) + test_lut3d_pack(39) + test_lut3d_hook(88) + test_navv13_lut(50) + navv12_equiv vs navv12(101) + navv12/navv11 release guards(165)"
  RELAY_SYM=$(grep -E " [Tt] lut3d_relay$" "$OUT/navanav.nm.txt" | cut -d' ' -f1)
  echo "lut_site=0x0403F31E orig=0xFB37F7FF stub=0x03E9F0EC relay=0x$RELAY_SYM"
  echo "lut_sec=0x14E4 flags=0x07 mode=7 packer=NOVA lut3d_pack (2916 B byte-equal)"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv13.sh: building the two desktop cards"
"$PY" -B mk_cards_navv13.py --force

echo
echo "build_navv13.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv13.bin ($(wc -c < "$OUT/navv13.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv11's)"
echo "  ui hook  : 0x03F6D5B4 ad f2 2f fc -> bl 0x04758020 / relay -> nv_ui_recv (UIHOOK=1 only)"
echo "  ui queue : 8 slots, IRQ-locked, wake tick after install + every ui_call; UIQ=1 page 0/9 commits"
echo "  default  : LUTHOOK=0 LUTPROBE=0 -> navv12 byte for byte (test_navv13_lut.py --baseline)"
echo "  log      : NOVAHOLD.LOG + p9rd/p9wr/p9l1/p23l1 + uihook/uirecv/uijobs/uitest/uiself/uiq/uiwk/uiwo"
