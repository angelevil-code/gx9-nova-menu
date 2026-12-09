#!/bin/sh
# build_navv11.sh -- one command for the GX9 navv11 payload: navv10 + camera page 9, for real,
# plus camera pages 2/3 as an explicit preview-only downgrade.
#
#   sh port/gx9/navv11/build_navv11.sh
#
# navv11 = navv10 + three menu pages behind REAL=1:
#   page 10  Camera9  camera page 9 read live and committed through the firmware's own level-2
#                     handler (0x04270042 with G_BLOCK{page 9,item,value,level=2,table=0x05EB23C0})
#                     -- the handler and the 163-entry jump table are PAGE 0's, which is why the
#                     navv10 machine is reused unchanged; 17 field rows, 16 committable.
#   page 11  Camera2  camera page 2: PREVIEW ONLY (24/32 rows are the handler's default branch and
#   page 12  Camera3  camera page 3: write nothing; 16/21 ditto).  Every row is marked " *", no
#                     field is read, no field is written; SET calls level 1 when P23L1=1.
#
# WHAT IS NAVV10 AND WHAT IS NAVV11
#   port/gx9/navv10/                     READ-ONLY INPUT: page 0's machine, navv9's sources, tests
#   nav_pages_v8.*, i18n_pack_v8.c,       byte-identical copies (sha-pinned by check_navv11.py)
#   plat_gx9.*, nav_store_v4.*, osd_off.*,
#   mute_key.*, mute_key2.*, smp_sync.*,
#   sites.h, stub*.S, blob*.S, *.ld, ui.h,
#   page0_live.c/h, page0_page.c/h
#   ui.c                                  navv10's + 3 hunks (13 pages, p9 slots, p9 read-only rule)
#   navanav.c                             navv10's + the P9REAL/P9L1/P23L1 switches, page-9 commit,
#                                         page-9 level-1, pages-2/3 level-1, the p9/p23 log section
#   page0_fields.h                        GENERATED from out/page0-map/items.json (field-for-field
#                                         navv10's)
#   page9_fields.h                        GENERATED from out/page-map-others/items.json page 9
#   p23_fields.h                          GENERATED from the same file, pages 2/3 (labels/ids only;
#                                         NO address member exists in p23_item)
#   page9_live.c/h                        NEW: page 9's read / level-2 commit / level-1 open
#   pages_v11.c/h                         NEW: the 13-page dispatcher (v10 + 3)
#   p23_page.c/h                          NEW: pages 2/3 as preview-only pages + level-1
#   gen_fields.py, navv11_harness.py,     NEW: the multi-page generator and the test machine
#   test_navv11_*.py, check_navv11.py, mk_cards_navv11.py, README.md
#
# REAL=0 (CFG) is navv10/navv9 byte for byte: the four new pages are not in the model, every navv11
# entry point returns without a load or a store, and no navv11 log field is printed.  P9REAL=0
# isolates camera page 9 (present, all read-only); P23L1 controls only the level-1 open on 2/3.
#
# Baseline inputs: port/gx9/navv10/ (sources + the published BIN), navv2..navv9, novahold/,
# novanav/, hookdraw/, repo/ and the earlier BINs.  All of them are manifest-gated: the build hashes
# them before it starts and again before it exits, and refuses to write on any change.
#
# Artefact: out/GX9LDR_NAVV11.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV11.BIN
# (navv10's pack, byte-identical: navv11 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV11.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV11.BIN"
PARENT10="$NOVA/out/GX9LDR_NAVV10.BIN"
# the fourteen artefacts of the earlier releases + navv10 (this build's parent) + its pack
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $PARENT10"
PARENT10_SHA=8a390f051856c0ca82fc583b0532cc0a27e05126c04f9e4ab68fce185cb8f9ba
PARENT10_RAW_SHA=e821e860439963a3d8f75d9666b260c61d7e3191c64f6bb6810aaaa23713b65f
# navv10's language pack, unchanged: navv11 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv11.sh: hard constraint -- navv2..navv10/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv11.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv11.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv11.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv11.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv11.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*)
    echo "build_navv11.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT10" ]; then echo "build_navv11.sh: missing parent artefact $PARENT10" >&2; exit 1; fi
now=$(sha256sum "$PARENT10" | cut -d' ' -f1)
if [ "$now" != "$PARENT10_SHA" ]; then
  echo "build_navv11.sh: $PARENT10 is not the navv10 this payload was derived from" >&2
  echo "build_navv11.sh:   want $PARENT10_SHA" >&2
  echo "build_navv11.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv11.sh: parent navv10 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv11.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv11.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv11.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv11.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv11.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv11.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv11.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv11.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv11.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
echo "build_navv11.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv11.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv11.elf"
llvm-objcopy -O binary "$OUT/navv11.elf" "$OUT/navv11.raw.bin"
"$PY" -B - "$OUT/navv11.raw.bin" "$OUT/navv11.bin" <<'EOF'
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
echo "build_navv11.sh: image $(wc -c < "$OUT/navv11.bin" | tr -d ' ') B"
echo "build_navv11.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv11-b.elf"
llvm-objcopy -O binary "$OUT/navv11-b.elf" "$OUT/navv11-b.raw.bin"
"$PY" -B - "$OUT/navv11-b.raw.bin" "$OUT/navv11-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv11.bin" "$OUT/navv11-b.bin"
echo "build_navv11.sh: the two links are byte-identical ($(sha256sum "$OUT/navv11.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv11.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv11.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv11.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv11.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv11.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv11.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv11.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv11.bin" "$OUT/navv11.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv11.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv11.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv11.bin" "$OUT/navv11.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv11.sealed.bin" "$OUT/navv11.sealed-b.bin"
"$PY" -B - "$OUT/navv11.bin" "$OUT/navv11.sealed.bin" <<'PYEOF'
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

echo "build_navv11.sh: the language pack is navv10's, byte-identical (navv11 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV10.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV11.BIN <- NOVALANG_NAVV10.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv11.sh: static checks (check_navv11.py)"
"$PY" -B check_navv11.py --elf "$OUT/navv11.elf" --bin "$OUT/navv11.bin" --sealed "$OUT/navv11.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --json9 "$NOVA/out/page-map-others/items.json" --hdr0 page0_fields.h --hdr9 page9_fields.h --hdr23 p23_fields.h

echo "build_navv11.sh: navv11's own suites"
"$PY" -B test_navv11_fields.py
"$PY" -B test_navv11_real.py --img "$NOVA/out/gx9_dec/03_program.bin" --dump "$NOVA/out/ramdump/GX9RAM.BIN"
"$PY" -B test_navv11_live.py --bin "$OUT/navv11.bin" --readelf "$OUT/navanav.readelf.txt"
"$PY" -B test_navv11_equiv.py --bin "$OUT/navv11.bin" --navv10 "$PARENT10"

echo "build_navv11.sh: navv10's own six suites still pass against navv10's artefacts (parent gate: 466)"
"$PY" -B "$NOVA/port/gx9/navv10/check_navv10.py" --elf "$NOVA/port/gx9/navv10/out/navv10.elf" --bin "$NOVA/port/gx9/navv10/out/navv10.bin" --sealed "$NOVA/port/gx9/navv10/out/navv10.sealed.bin" --disasm "$NOVA/port/gx9/navv10/out/navanav.disasm.txt" --readelf "$NOVA/port/gx9/navv10/out/navanav.readelf.txt" --json "$NOVA/out/page0-map/items.json" --hdr "$NOVA/port/gx9/navv10/page0_fields.h"
"$PY" -B "$NOVA/port/gx9/navv10/test_navv10_fields.py"
"$PY" -B "$NOVA/port/gx9/navv10/test_navv10_real.py" --img "$NOVA/out/gx9_dec/03_program.bin" --dump "$NOVA/out/ramdump/GX9RAM.BIN"
"$PY" -B "$NOVA/port/gx9/navv10/test_navv10_live.py" --bin "$NOVA/port/gx9/navv10/out/navv10.bin" --readelf "$NOVA/port/gx9/navv10/out/navanav.readelf.txt"
"$PY" -B "$NOVA/port/gx9/navv10/test_navv10_equiv.py" --bin "$NOVA/port/gx9/navv10/out/navv10.bin" --navv9 "$NOVA/out/GX9LDR_NAVV9.BIN"
"$PY" -B "$NOVA/port/gx9/navv10/test_navv10_guard.py"

echo "build_navv11.sh: publishing the artefacts"
cp "$OUT/navv11.sealed.bin" "$FINAL"
echo "build_navv11.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv11.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B test_navv11_guard.py

echo "build_navv11.sh: hard constraint re-check -- protected sources and the 14 BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv11.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv11.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv11.sh: 14 BIN sha256 identical before and after; protected tree unchanged"
now10=$(sha256sum "$PARENT10" | cut -d' ' -f1)
raw10=$(sha256sum "$NOVA/port/gx9/navv10/out/navv10.bin" | cut -d' ' -f1)
[ "$now10" = "$PARENT10_SHA" ] || { echo "build_navv11.sh: navv10 sealed BIN changed" >&2; exit 1; }
[ "$raw10" = "$PARENT10_RAW_SHA" ] || { echo "build_navv11.sh: navv10 raw BIN changed" >&2; exit 1; }
echo "build_navv11.sh: navv10 sealed ($now10) and raw ($raw10) are the artefacts this build was derived from"

{
  echo "build_navv11.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv11.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv11.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv11.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv11.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent10_sealed=$PARENT10_SHA parent10_raw=$PARENT10_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "page0_fields_h_sha256=$(sha256sum page0_fields.h | cut -d' ' -f1)"
  echo "page9_fields_h_sha256=$(sha256sum page9_fields.h | cut -d' ' -f1)"
  echo "p23_fields_h_sha256=$(sha256sum p23_fields.h | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "tests=check_navv11 + fields + real + live + equiv + guard + navv10's six suites (parent gate)"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo
echo "build_navv11.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv11.bin ($(wc -c < "$OUT/navv11.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv10's)"
echo "  page 9   : 17 rows read live, 16 committable at level 2, 6 rows open the camera's screen"
echo "  pages2/3 : preview only; 24/32 and 16/21 default rows write no declared field"
echo "  real=0   : navv10 byte for byte (test_navv11_equiv.py)"
echo "  log      : NOVAHOLD.LOG + p9rd/p9wr/p9l1/p23l1; NAVW11.LOG = the p9 ring after every write"
