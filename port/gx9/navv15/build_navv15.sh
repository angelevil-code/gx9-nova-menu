#!/bin/sh
# build_navv15.sh -- one command for the GX9 navv15 payload: navv14 + the three pre-install gates.
#
#   sh port/gx9/navv15/build_navv15.sh
#
# navv15 = navv14 + the three things reports/muyky-audit-2026-12-09.md 4.2 named as P0:
#
#   FUSE=0/1    (default 1)  A:\GX9BOOT.RUN, a 64-byte crash counter.  A flight that ARMS and never
#                            reaches READY costs one failure; fail_count >= 3 (or a corrupt file, or
#                            an unwritable card) and NOTHING is installed.  README 2 has the state
#                            machine and the file layout; the layout is not the sketch's literal
#                            offsets because those overlap (see fuse.h and README 2.1).
#   SAFE=0/1    (default 1)  A:\GX9SAFE.TXT exists -> zero hooks, refuse=safefile, stage=4.
#   IDGATE=0/1  (default 1)  version word 0x03F60002 in {0x0151,0x0154}, "DC-GX9" at 0x03F1C020,
#                            the installer hook word, and every site this flight will patch must
#                            hold its known original.  Anything else -> refuse=idgate.
#
# EVERYTHING ELSE IS NAVV14, BYTE FOR BYTE.  With FUSE=0 SAFE=0 IDGATE=0 the flight is navv14:
# test_navv15_equiv.py boots both images with the same CFG and compares the frozen framebuffer,
# the log (after two documented normalisations), the firmware patch words, the store audit and the
# card file set.
#
# WHAT IS NAVV15 WHAT IS NAVV14
#   port/gx9/navv14/                    READ-ONLY INPUT: sources, tests, the published BIN
#   everything except the files below   byte-identical copies from navv14
#   fuse.c / fuse.h                     NEW: the crash counter (A:\GX9BOOT.RUN)
#   idgate.c / idgate.h                 NEW: the identity gate
#   navanav.c                           navv14's + CFG FUSE/SAFE/IDGATE, gate_eval(), the log fields
#                                       fuse= boot= fail= stage= refuse=, fuse_arm() before
#                                       install() and fuse_ready() after the first composed frame
#   check_navv15.py                     navv14's binary checker + the navv15 pins (zero-write order,
#                                       the five log spellings, the layout constants)
#   test_navv15_gate.py                 NEW: fuse/SAFE/IDGATE in unicorn, persistence across boots,
#                                       write failure, corruption, the whole-address-space audit
#   test_navv15_exits.py                NEW: the seven ways out of a flight
#   test_navv15_equiv.py                NEW: navv15 vs navv14 (frames, log, patch words, audit, files)
#
# Baseline inputs: port/gx9/navv2..navv14, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The 9 released BINs (navv2..navv10), navv11, navv12, navv13 and navv14 (the parent) are
# sha256-pinned before and after.
#
# Artefact: out/GX9LDR_NAVV15.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV15.BIN
# (navv14's pack, byte-identical: navv15 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV15.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV15.BIN"
PARENT14="$NOVA/out/GX9LDR_NAVV14.BIN"
PARENT14_SHA=146fdc990f5cd3c595bc0cb4c8f78185cd68879e1f41cb1cf6c42a54e219f41a
PARENT14_RAW_SHA=f55ddd3798f627c7fb843369d27b3ba139f5b1528f6aeff072e5f889ea3cd295
# the nine released payloads navv15 must not touch (navv2..navv10) + navv11 + navv12 + navv13 + navv14
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $PARENT14"
# navv14's language pack, unchanged: navv15 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv15.sh: hard constraint -- navv2..navv14/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv15.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv15.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv15.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv15.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv15.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*|*NAVV14*)
    echo "build_navv15.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT14" ]; then echo "build_navv15.sh: missing parent artefact $PARENT14" >&2; exit 1; fi
now=$(sha256sum "$PARENT14" | cut -d' ' -f1)
if [ "$now" != "$PARENT14_SHA" ]; then
  echo "build_navv15.sh: $PARENT14 is not the navv14 this payload was derived from" >&2
  echo "build_navv15.sh:   want $PARENT14_SHA" >&2
  echo "build_navv15.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv15.sh: parent navv14 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv15.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv15.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv15.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv15.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv15.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv15.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv15.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv15.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv15.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv15.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv15"
clang $CF -fstack-usage -c fuse.c -o "$OUT/fuse.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv15.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/fuse.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv15.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv15.elf"
llvm-objcopy -O binary "$OUT/navv15.elf" "$OUT/navv15.raw.bin"
"$PY" -B - "$OUT/navv15.raw.bin" "$OUT/navv15.bin" <<'EOF'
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
echo "build_navv15.sh: image $(wc -c < "$OUT/navv15.bin" | tr -d ' ') B"
echo "build_navv15.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv15-b.elf"
llvm-objcopy -O binary "$OUT/navv15-b.elf" "$OUT/navv15-b.raw.bin"
"$PY" -B - "$OUT/navv15-b.raw.bin" "$OUT/navv15-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv15.bin" "$OUT/navv15-b.bin"
echo "build_navv15.sh: the two links are byte-identical ($(sha256sum "$OUT/navv15.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv15.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv15.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv15.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv15.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv15.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv15.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv15.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv15.bin" "$OUT/navv15.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv15.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv15.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv15.bin" "$OUT/navv15.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv15.sealed.bin" "$OUT/navv15.sealed-b.bin"
"$PY" -B - "$OUT/navv15.bin" "$OUT/navv15.sealed.bin" <<'PYEOF'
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

echo "build_navv15.sh: the language pack is navv14's, byte-identical (navv15 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV14.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV15.BIN <- NOVALANG_NAVV14.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv15.sh: static checks (check_navv15.py)"
"$PY" -B check_navv15.py --elf "$OUT/navv15.elf" --bin "$OUT/navv15.bin" --sealed "$OUT/navv15.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --nm "$OUT/navanav.nm.txt"

echo "build_navv15.sh: navv15's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv15.sh: the three gates (fuse / SAFE / IDGATE) in unicorn"
"$PY" -B test_navv15_gate.py --bin "$OUT/navv15.sealed.bin"
echo "build_navv15.sh: the seven exit paths"
"$PY" -B test_navv15_exits.py --bin "$OUT/navv15.sealed.bin"
echo "build_navv15.sh: navv15 vs navv14: frames, log, patch words, store audit (test_navv15_equiv.py)"
"$PY" -B test_navv15_equiv.py --bin "$OUT/navv15.sealed.bin" --navv14 "$PARENT14"

echo "build_navv15.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv15.sh: publishing the artefacts"
cp "$OUT/navv15.sealed.bin" "$FINAL"
echo "build_navv15.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv15.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv15.sh: hard constraint re-check -- protected sources and the nineteen BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv15.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv15.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv15.sh: 9 released BINs + navv11 + navv12 + navv13 + navv14 sha256 identical before and after; protected tree unchanged"
now14=$(sha256sum "$PARENT14" | cut -d' ' -f1)
raw14=$(sha256sum "$NOVA/port/gx9/navv14/out/navv14.bin" | cut -d' ' -f1)
[ "$now14" = "$PARENT14_SHA" ] || { echo "build_navv15.sh: navv14 sealed BIN changed" >&2; exit 1; }
[ "$raw14" = "$PARENT14_RAW_SHA" ] || { echo "build_navv15.sh: navv14 raw BIN changed" >&2; exit 1; }
echo "build_navv15.sh: navv14 sealed ($now14) and raw ($raw14) are the artefacts this build was derived from"

{
  echo "build_navv15.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv15.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv15.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv15.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv15.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent14_sealed=$PARENT14_SHA parent14_raw=$PARENT14_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=1 SAFE=1 IDGATE=1 defaults; log fuse= boot= fail= stage= refuse="
  echo "fuse_file=a:\\GX9BOOT.RUN 64 B magic GX9F ver 1 crc32 over +0x00..+0x0f"
  echo "fuse_stages=0 none 1 ARMED 2 READY 3 REFUSED 4 SAFE ; fail limit 3"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=0x0480A442 404a70b5 / 0x041B5C2C fff790fa / 0x03F6D5B4 adf22ffc (only the ones installed)"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
  echo "tests=check_navv15 + test_navv15_gate + test_navv15_exits + test_navv15_equiv + test_lut3d_pack + test_lut3d_hook + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv15.sh: building the three desktop cards"
"$PY" -B mk_cards_navv15.py --force

echo
echo "build_navv15.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv15.bin ($(wc -c < "$OUT/navv15.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv14's)"
echo "  gates    : FUSE=1 SAFE=1 IDGATE=1 by default; FUSE=0 SAFE=0 IDGATE=0 == navv14 (test_navv15_equiv.py)"
echo "  fuse     : a:\\GX9BOOT.RUN 64 B; ARMED before install(), READY after the first composed frame"
echo "  log      : fuse= boot= fail= stage= refuse= (printed only when a gate switch is on)"
