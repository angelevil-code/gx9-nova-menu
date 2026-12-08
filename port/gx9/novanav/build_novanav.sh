#!/bin/sh
# build_novanav.sh -- one command for the GX9 INTERACTIVE payload: novahold's frozen page + a key
# word that moves the selection and repaints only the two rows it touches.
#
#   sh port/gx9/novanav/build_novanav.sh
#
# Steps (each gates the next):
#   1. assemble stub.S and cut the 48 B near-trampoline image out of the object (no relocations,
#      so objcopy of the section is exactly the bytes copied to 0x03E9F098 at run time)
#   2. compile upstream repo/developer/src/{gfx.c,assets.c} UNCHANGED (hashes printed), the shared
#      GX9 platform layer (port/gx9/nova_min/plat_gx9.c), the page (ui.c: upstream + the three
#      documented SEL/row edits), the interaction payload (novanav.c) and blob.S
#   3. link at the memplan payload base 0x00A13000 through port/gx9/nova_payload_gx9.ld
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_novanav.py: static red lines (ABI, loadability, renderer/fonts, the page AND its
#      row interface, hook constants, stub shape, B.W, address policy, Thumb bits, 0x70/0x40000000,
#      stack budget INCLUDING the two-row key chain, card contract, provenance, key interface)
#   6. test_novanav_keys.py: the interaction contract under unicorn -- sel 0->1->2->1, "no change =
#      no repaint", "only the two affected rows were written" (byte diff + a full-page oracle),
#      KEY_BACK release, HOLD release, fail-closed KEYADDR, and KEYADDR=0 == novahold
#   7. novahold's OWN three suites, run against THIS binary with KEYADDR=0 (they do not know the
#      key word, so test_novanav_regression.py hands them the "keys off" CFG): the regression is
#      novahold's entire acceptance set, not a re-statement of it by this build
#   8. copy the verified artefact to out/GX9LDR_NOVANAV.BIN + out/ (build-info.txt, disasm, nm)
#
# HARD CONSTRAINT: out/GX9LDR_NOVAHOLD*.BIN, port/gx9/novahold/ and out/bench/card-* are INPUTS.
# This script hashes the NOVAHOLD BINs before it starts and re-checks them before it exits; the
# artefact it writes is GX9LDR_NOVANAV.BIN only.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
# PYTHONDONTWRITEBYTECODE / -B: importing port/gx9/novahold/test_novahold_unicorn.py must not
# create or update a __pycache__ inside port/gx9/novahold/ (that directory is read-only input).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NOVANAV.BIN"
HOLD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

echo "build_novanav.sh: hard constraint -- the NOVAHOLD artefacts are inputs, not outputs"
HOLD_BEFORE=$(sha256sum $HOLD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_novanav.sh: NOVAHOLD sha256 before = $HOLD_BEFORE"
case "$FINAL" in
  *NOVAHOLD*) echo "build_novanav.sh: refusing to write $FINAL (NOVAHOLD name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_novanav.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_novanav.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_novanav.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_novanav.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_novanav.sh: compiling upstream gfx.c/assets.c + platform + page + interaction payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c novanav.c -o "$OUT/novanav.o"
clang $CF -c blob.S -o "$OUT/blob.o"

echo "build_novanav.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T novanav.ld --entry=entry --no-undefined --gc-sections "$OUT/novanav.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" -o "$OUT/novanav.elf"
llvm-objcopy -O binary "$OUT/novanav.elf" "$OUT/novanav.raw.bin"
"$PY" -B - "$OUT/novanav.raw.bin" "$OUT/novanav.bin" <<'EOF'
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
echo "build_novanav.sh: image $(wc -c < "$OUT/novanav.bin" | tr -d ' ') B"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/novanav.elf" > "$OUT/novanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/novanav.elf" > "$OUT/novanav.readelf.txt"
llvm-nm "$OUT/novanav.elf" | sort > "$OUT/novanav.nm.txt"
llvm-size "$OUT/novanav.elf" > "$OUT/novanav.size.txt"

echo "build_novanav.sh: static checks"
"$PY" -B check_novanav.py --elf "$OUT/novanav.elf" --bin "$OUT/novanav.bin" --disasm "$OUT/novanav.disasm.txt" --su "$OUT/novanav.su"

echo "build_novanav.sh: unicorn execution test (interaction contract: keys, two-row repaint, KEYADDR=0)"
"$PY" -B test_novanav_keys.py --bin "$OUT/novanav.bin" --readelf "$OUT/novanav.readelf.txt"

echo "build_novanav.sh: regression -- novahold's own acceptance suites, KEYADDR=0, THIS binary"
"$PY" -B test_novanav_regression.py --bin "$OUT/novanav.bin"

cp "$OUT/novanav.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/novanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NOVANAV -- novahold's frozen page + a card-configured key word"
  echo "provenance=port/gx9/novahold/novahold.c + the INTERACTION section (freeze/stub/page unchanged)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/novanav.size.txt")"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\NOVAHOLD.CFG (fallback a:\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "log=a:\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07)"
  echo "keys_defaults=ON (an empty card is interactive); KEYADDR=0 turns the layer off; every value is a CFG key"
  echo "render=once; a key move repaints ONLY the two rows it changed (5 of 10 bands, no preview card)"
  echo "regression=novahold's three suites pass with KEYADDR=0 (build step 7)"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_novanav.sh: hard constraint re-check (the NOVAHOLD artefacts must be untouched)"
HOLD_AFTER=$(sha256sum $HOLD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$HOLD_BEFORE" != "$HOLD_AFTER" ]; then
  echo "build_novanav.sh: a GX9LDR_NOVAHOLD*.BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_novanav.sh: NOVAHOLD sha256 unchanged ($HOLD_AFTER)"

echo
echo "build_novanav.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/novanav.disasm.txt $OUT/novanav.readelf.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN; L3 needs L1 passed first"
