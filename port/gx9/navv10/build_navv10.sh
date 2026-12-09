#!/bin/sh
# build_navv10.sh -- one command for the GX9 navv10 payload: navv9 + the camera's page 0, for real.
#
#   sh port/gx9/navv10/build_navv10.sh
#
# navv10 is navv9 plus ONE product change, the M7 milestone: page 0 of the camera's own menu becomes a
# real page of this menu.  Its 24 field rows are READ from `mirror + off` before the page is drawn and
# its 22 committable rows are WRITTEN through the firmware's own level-2 commit (0x04270042 with
# G_BLOCK{page 0,item,value,level=2,table=0x05EB08E0}), then verified by reading the field back.
# The other rows (9 with sub==0 + 0x1F) open the camera's own screen at level 1 instead.
#
# WHAT IS NAVV9 AND WHAT IS NAVV10
#   port/gx9/navv9/                       READ-ONLY INPUT: every source below was copied from it
#   nav_pages_v8.c/h, i18n_pack_v8.c,     byte-identical copies (sha256-pinned by check_navv10.py)
#   plat_gx9.*, nav_store_v4.*, osd_off.*,
#   mute_key.*, mute_key2.*, smp_sync.*,
#   sites.h, stub*.S, blob*.S, *.ld, ui.h
#   ui.c                                  navv9's + 4 hunks (the page dispatcher + the "?" value)
#   navanav.c                             navv9's + 6 hunks (REAL=/P0L1=, confirm, SET, log)
#   page0_fields.h                        GENERATED from out/page0-map/items.json (gen_fields.py)
#   page0_live.c/h                        NEW: the live read, the level-2 commit, the level-1 open
#   page0_page.c/h                        NEW: the camera page as menu page 9 + its help texts
#   gen_fields.py, navv10_harness.py,     NEW: the generator and the test machine
#   test_navv10_*.py, check_navv10.py, mk_cards_navv10.py, README.md
#
# REAL=0 (CFG) is the fallback: the camera page is not in the model, page0_live's entry points return
# without a load or a store, and no log field is added -- navv9, byte for byte (test_navv10_equiv.py).
#
# Baseline inputs: port/gx9/navv9/ (sources + out/navv9.bin), navv2..navv8, novahold/, novanav/,
# hookdraw/, repo/ and the 12 earlier BINs.  All of them are manifest-gated: the build hashes them
# before it starts and again before it exits, and refuses to write on any change.
#
# Artefact: out/GX9LDR_NAVV10.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV10.BIN
# (navv9's 86-entry pack, byte-identical: navv10 adds no string to the pack, see README section 6).
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line, sources are LF.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV10.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV10.BIN"
PARENT9="$NOVA/out/GX9LDR_NAVV9.BIN"
# the twelve artefacts of the earlier releases + navv9 (this build's parent) + navv9's language pack
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $PARENT9"
PARENT9_SHA=1df755dfcc1569a56ff0728730420c41d58b874c646cf2807cefa2c60972eae2
PARENT9_RAW_SHA=9df85643d51a1f9c023b4fa3e5d8aabc1a9331a876bcc0f205aac0785b2c8701
# navv9's language pack, unchanged: navv10 adds no string to the catalogue (README 6)
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact, so putting it in the
# baseline makes this build fail on ORDER, not on CONTENT.  Only source inputs are gated.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv10.sh: hard constraint -- navv2..navv9/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv10.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv10.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv10.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv10.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv10.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*)
    echo "build_navv10.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT9" ]; then echo "build_navv10.sh: missing parent artefact $PARENT9" >&2; exit 1; fi
now=$(sha256sum "$PARENT9" | cut -d' ' -f1)
if [ "$now" != "$PARENT9_SHA" ]; then
  echo "build_navv10.sh: $PARENT9 is not the navv9 this payload was derived from" >&2
  echo "build_navv10.sh:   want $PARENT9_SHA" >&2
  echo "build_navv10.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv10.sh: parent navv9 BIN sha256 = $now"

# --- the generated table: refuse to compile a header that is not what items.json generates -------
echo "build_navv10.sh: page0_fields.h <- out/page0-map/items.json (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv10.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv10.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv10.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv10.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv10.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv10.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv10.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv10.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera page"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v8.c -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c page0_live.c -o "$OUT/page0_live.o"
clang $CF -fstack-usage -c page0_page.c -o "$OUT/page0_page.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
echo "build_navv10.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv10.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv10.elf"
llvm-objcopy -O binary "$OUT/navv10.elf" "$OUT/navv10.raw.bin"
"$PY" -B - "$OUT/navv10.raw.bin" "$OUT/navv10.bin" <<'EOF'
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
echo "build_navv10.sh: image $(wc -c < "$OUT/navv10.bin" | tr -d ' ') B"
echo "build_navv10.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv10-b.elf"
llvm-objcopy -O binary "$OUT/navv10-b.elf" "$OUT/navv10-b.raw.bin"
"$PY" -B - "$OUT/navv10-b.raw.bin" "$OUT/navv10-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv10.bin" "$OUT/navv10-b.bin"
echo "build_navv10.sh: the two links are byte-identical ($(sha256sum "$OUT/navv10.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv10.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv10.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv10.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv10.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv10.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv10.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv10.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv10.bin" "$OUT/navv10.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv10.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv10.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv10.bin" "$OUT/navv10.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv10.sealed.bin" "$OUT/navv10.sealed-b.bin"
"$PY" -B - "$OUT/navv10.bin" "$OUT/navv10.sealed.bin" <<'PYEOF'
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

echo "build_navv10.sh: the language pack is navv9's, byte-identical (navv10 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV9.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV10.BIN <- NOVALANG_NAVV9.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv10.sh: static checks (check_navv10.py)"
"$PY" -B check_navv10.py --elf "$OUT/navv10.elf" --bin "$OUT/navv10.bin" --sealed "$OUT/navv10.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --json "$NOVA/out/page0-map/items.json" --hdr page0_fields.h

echo "build_navv10.sh: the camera page's own suites (navv10)"
"$PY" -B test_navv10_fields.py
"$PY" -B test_navv10_real.py --img "$NOVA/out/gx9_dec/03_program.bin" --dump "$NOVA/out/ramdump/GX9RAM.BIN"
"$PY" -B test_navv10_live.py --bin "$OUT/navv10.bin" --readelf "$OUT/navanav.readelf.txt"
"$PY" -B test_navv10_equiv.py --bin "$OUT/navv10.bin" --navv9 "$PARENT9"

echo "build_navv10.sh: publishing the artefacts"
cp "$OUT/navv10.sealed.bin" "$FINAL"
echo "build_navv10.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv10.sh: artefact $PACK_OUT $(wc -c < "$PACK_OUT" | tr -d ' ') B sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
echo "build_navv10.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B test_navv10_guard.py

echo "build_navv10.sh: hard constraint re-check -- protected sources and the 13 BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv10.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv10.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv10.sh: 13 BIN sha256 identical before and after; protected tree unchanged"
now9=$(sha256sum "$PARENT9" | cut -d' ' -f1)
raw9=$(sha256sum "$NOVA/port/gx9/navv9/out/navv9.bin" | cut -d' ' -f1)
[ "$now9" = "$PARENT9_SHA" ] || { echo "build_navv10.sh: navv9 sealed BIN changed" >&2; exit 1; }
[ "$raw9" = "$PARENT9_RAW_SHA" ] || { echo "build_navv10.sh: navv9 raw BIN changed" >&2; exit 1; }
echo "build_navv10.sh: navv9 sealed ($now9) and raw ($raw9) are the artefacts this build was derived from"

{
  echo "build_navv10.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv10.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv10.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv10.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv10.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent9_sealed=$PARENT9_SHA parent9_raw=$PARENT9_RAW_SHA"
  echo "items_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "page0_fields_h_sha256=$(sha256sum page0_fields.h | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "tests=check_navv10.py + test_navv10_fields.py + test_navv10_real.py + test_navv10_live.py + test_navv10_equiv.py + test_navv10_guard.py (the guard runs after publishing)"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo
echo "build_navv10.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv10.bin ($(wc -c < "$OUT/navv10.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv9's)"
echo "  real=1   : 24 rows read live, 22 committable at level 2, 9+1 rows open the camera's screen"
echo "  real=0   : navv9 byte for byte (test_navv10_equiv.py)"
echo "  log      : NOVAHOLD.LOG + the p0rd/p0wr/p0l1 ring; NAVW10.LOG = the ring after every write"
