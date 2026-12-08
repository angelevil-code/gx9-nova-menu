#!/bin/sh
# build_navanav.sh -- one command for the GX9 EDITABLE payload: novanav's interactive page plus the
# SET/EDIT mode (SET locks a row, UP/DOWN cycle its value, SET confirms, BACK cancels; a value change
# repaints that row AND the preview card).
#
#   sh port/gx9/navanav/build_navanav.sh
#
# Steps (each gates the next):
#   1. assemble stub.S and cut the 48 B near-trampoline image out of the object (no relocations,
#      so objcopy of the section is exactly the bytes copied to 0x03E9F098 at run time)
#   2. compile upstream repo/developer/src/{gfx.c,assets.c} UNCHANGED (hashes printed), the shared
#      GX9 platform layer (port/gx9/nova_min/plat_gx9.c), the real i18n (port/gx9/nova_ui/i18n_pack.c,
#      which reads NOVALANG.BIN from the card), the page (ui.c: upstream + the documented SEL/row/edit
#      edits), the payload (navanav.c) and blob.S
#   3. link at the memplan payload base 0x00A13000 through port/gx9/nova_payload_gx9.ld
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_navanav.py: static red lines (ABI, loadability, renderer/fonts, the page AND both of its
#      row/value interfaces, hook constants, stub shape, B.W, address policy, Thumb bits,
#      0x70/0x40000000, stack budget INCLUDING the edit key chain, card contract, provenance,
#      source reconstruction from nova_ui/ui.c and novanav/novanav.c, key + edit interface)
#   6. test_navanav_edit.py: novanav's interaction contract (K1-K8, K10, run unchanged against THIS
#      binary through the shared harness) plus the EDIT contract E1-E10: SET enters EDIT, a value step
#      changes the index and repaints ONLY the row + the preview card, BACK cancels and restores,
#      BACK in NAV exits, every untouched region is byte-identical, KEYADDR=0 is the static page
#   7. novanav's regression: novahold's OWN three suites, run against THIS binary with KEYADDR=0
#   8. copy the verified artefact to out/GX9LDR_NOVANAV_EDIT.BIN + out/ (build-info.txt, disasm, nm)
#
# HARD CONSTRAINT: out/GX9LDR_NOVAHOLD*.BIN, out/GX9LDR_NOVANAV.BIN, port/gx9/novahold/,
# port/gx9/novanav/ and out/bench/card-* are INPUTS.  This script hashes the protected BINs before it
# starts and re-checks them before it exits; the artefact it writes is GX9LDR_NOVANAV_EDIT.BIN only.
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
FINAL="$NOVA/out/GX9LDR_NAVV2.BIN"
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

echo "build_navanav.sh: hard constraint -- the NOVAHOLD and NOVANAV artefacts are inputs, not outputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navanav.sh: protected sha256 before = $GUARD_BEFORE"
case "$FINAL" in
  *NOVAHOLD*) echo "build_navanav.sh: refusing to write $FINAL (NOVAHOLD name)" >&2; exit 1 ;;
  *NOVANAV.BIN) echo "build_navanav.sh: refusing to write $FINAL (the novanav artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../navlib -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navanav.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navanav.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navanav.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navanav.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navanav.sh: compiling upstream gfx.c/assets.c + platform + i18n + page + payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c ../navlib/nav_store.c -o "$OUT/nav_store.o"
clang $CF -c blob.S -o "$OUT/blob.o"

echo "build_navanav.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_store.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" -o "$OUT/navv2.elf"
llvm-objcopy -O binary "$OUT/navv2.elf" "$OUT/navv2.raw.bin"
"$PY" -B - "$OUT/navv2.raw.bin" "$OUT/navv2.bin" <<'EOF'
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
echo "build_navanav.sh: image $(wc -c < "$OUT/navv2.bin" | tr -d ' ') B"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv2.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv2.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv2.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv2.elf" > "$OUT/navanav.size.txt"

echo "build_navanav.sh: static checks"
"$PY" -B check_navanav.py --elf "$OUT/navv2.elf" --bin "$OUT/navv2.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su"

echo "build_navanav.sh: unicorn execution test (interaction + EDIT contract)"
"$PY" -B test_navanav_edit.py --bin "$OUT/navv2.bin" --readelf "$OUT/navanav.readelf.txt"
echo "build_navanav.sh: v2 persistence suite (the four settings survive a power cycle)"
"$PY" -B test_navv2_store.py

echo "build_navanav.sh: regression -- novahold's own acceptance suites, KEYADDR=0, THIS binary"
"$PY" -B ../novanav/test_novanav_regression.py --bin "$OUT/navv2.bin"

cp "$OUT/navv2.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NOVANAV-EDIT -- novanav's interactive frozen page + SET/EDIT value mode"
  echo "provenance=port/gx9/novanav/novanav.c + the EDIT section (freeze/stub/page/key poll unchanged)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navanav.size.txt")"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "log=a:\\\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07)"
  echo "mode=NAV default; SET enters EDIT (row locked, UP/DOWN cycle its value); SET confirms; BACK cancels; BACK in NAV exits"
  echo "values=Language 20 (loop) / Menu style 2 / S9 menu guide line 2 / Accent colour 4 (loop); VAL0..VAL3 pick the start"
  echo "render=setup once; a selection move repaints ONLY the two rows; a value step repaints the row AND the preview card"
  echo "regression=novahold's three suites pass with KEYADDR=0 (build step 7); novanav's K1-K8/K10 run unchanged"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navanav.sh: hard constraint re-check (NOVAHOLD and NOVANAV artefacts must be untouched)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navanav.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navanav.sh: protected sha256 unchanged ($GUARD_AFTER)"

echo
echo "build_navanav.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/navanav.readelf.txt"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG + a:\\\\NOVALANG.BIN"
