#!/bin/sh
# build_navv3.sh -- one command for the GX9 v3 payload: navv2 (interactive page + SET/EDIT + the
# persistent settings) plus the navlib PAGE MODEL (4 pages / 17 rows / 76 values) and the live
# ACCENT colour.  Artefact: out/GX9LDR_NAVV3.BIN.
#
#   sh port/gx9/navv3/build_navv3.sh
#
# Steps (each gates the next):
#   1. assemble stub.S and cut the 48 B near-trampoline image out of the object (no relocations,
#      so objcopy of the section is exactly the bytes copied to 0x03E9F098 at run time)
#   2. compile upstream repo/developer/src/{gfx.c,assets.c} UNCHANGED (hashes printed), the shared
#      GX9 platform layer (port/gx9/nova_min/plat_gx9.c), the real i18n (port/gx9/nova_ui/i18n_pack.c,
#      which reads NOVALANG.BIN from the card), the page (ui.c: nav_pages.c driven, accent table,
#      scroll window), the payload (navanav.c: navv2 + KEY_PREV/KEY_NEXT/PAGE + the page log), the
#      page MODEL (../navlib/nav_pages.c, read-only input), the persistence layer
#      (../navlib/nav_store.c, read-only input) and blob.S
#   3. link at the memplan payload base 0x00A13000 through port/gx9/nova_payload_gx9.ld; link a
#      SECOND time from the same objects and require the two images to be byte-identical
#      (determinism is a gate here, not a claim in the report)
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_navanav.py: static red lines (ABI, loadability, renderer/fonts, the page AND both of its
#      row/value interfaces, the page-model calls, the four accents, hook constants, stub shape,
#      B.W, address policy, Thumb bits, 0x70/0x40000000, stack budget INCLUDING the page-flip
#      chain, card contract, provenance: novanav -> navanav -> navv2 -> navv3 by patch, hunk counts,
#      key + edit + page interface)
#   6. test_navv3_edit.py: novanav's interaction contract (K1-K8, K10) + the EDIT contract E0-E12,
#      run unchanged against THIS binary through the shared harness
#   7. test_navv3_store.py: v2's persistence suite (5 scenarios), retargeted at this binary
#   8. test_navv3_pages.py: the v3 contract P1-P5 -- P1 KEY_PREV/NEXT=0 is navv2 pixel for pixel,
#      P2 KEY_NEXT -> page 1 (Image Quality, 5 rows), P3 four pages and back is the same picture,
#      P4 the accent really recolours the page and nothing outside the accent rectangles moves,
#      P5 pages 1..3 draw the new language pack (no '?')
#   9. novanav's regression: novahold's OWN three suites, run against THIS binary with KEYADDR=0
#  10. copy the verified artefact to out/GX9LDR_NAVV3.BIN + out/ (build-info.txt, disasm, nm)
#
# HARD CONSTRAINT: out/GX9LDR_NOVAHOLD*.BIN, out/GX9LDR_NOVANAV*.BIN, out/GX9LDR_NAVV2.BIN,
# port/gx9/novahold/, port/gx9/novanav/, port/gx9/navanav/, port/gx9/navv2/ and out/bench/card-* are
# INPUTS.  This script hashes the protected BINs before it starts and re-checks them before it exits;
# the artefact it writes is out/GX9LDR_NAVV3.BIN only.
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
FINAL="$NOVA/out/GX9LDR_NAVV3.BIN"
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

echo "build_navv3.sh: hard constraint -- the NOVAHOLD/NOVANAV/NAVV2 artefacts are inputs, not outputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv3.sh: protected sha256 before = $GUARD_BEFORE"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*)
    echo "build_navv3.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../navlib -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv3.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv3.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv3.sh: nav_pages.c (page model, read-only input) sha256=$(sha256sum ../navlib/nav_pages.c | cut -d' ' -f1)"
echo "build_navv3.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv3.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv3.sh: compiling upstream gfx.c/assets.c + platform + i18n + page + payload + model"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c ../navlib/nav_pages.c -o "$OUT/nav_pages.o"
clang $CF -fstack-usage -c ../navlib/nav_store.c -o "$OUT/nav_store.o"
clang $CF -c blob.S -o "$OUT/blob.o"

echo "build_navv3.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages.o" "$OUT/nav_store.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" -o "$OUT/navv3.elf"
llvm-objcopy -O binary "$OUT/navv3.elf" "$OUT/navv3.raw.bin"
"$PY" -B - "$OUT/navv3.raw.bin" "$OUT/navv3.bin" <<'EOF'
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
echo "build_navv3.sh: image $(wc -c < "$OUT/navv3.bin" | tr -d ' ') B"
echo "build_navv3.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages.o" "$OUT/nav_store.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" -o "$OUT/navv3-b.elf"
llvm-objcopy -O binary "$OUT/navv3-b.elf" "$OUT/navv3-b.raw.bin"
"$PY" -B - "$OUT/navv3-b.raw.bin" "$OUT/navv3-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("raw image does not start with GXLD -- linker layout drifted")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("size word %d vs raw %d: .text/.data alignment changed" % (want, len(raw)))
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
EOF
cmp "$OUT/navv3.bin" "$OUT/navv3-b.bin"
echo "build_navv3.sh: the two links are byte-identical ($(sha256sum "$OUT/navv3.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv3.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv3.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv3.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv3.elf" > "$OUT/navanav.size.txt"

echo "build_navv3.sh: static checks"
"$PY" -B check_navanav.py --elf "$OUT/navv3.elf" --bin "$OUT/navv3.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su" --su-pages "$OUT/nav_pages.su"

echo "build_navv3.sh: unicorn execution test (interaction + EDIT contract, unchanged)"
"$PY" -B test_navv3_edit.py --bin "$OUT/navv3.bin" --readelf "$OUT/navanav.readelf.txt"
echo "build_navv3.sh: persistence suite (the four settings survive a power cycle)"
"$PY" -B test_navv3_store.py
echo "build_navv3.sh: v3 contract (pages + accent)"
"$PY" -B test_navv3_pages.py --bin "$OUT/navv3.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv3.sh: regression -- novahold's own acceptance suites, KEYADDR=0, THIS binary"
"$PY" -B ../novanav/test_novanav_regression.py --bin "$OUT/navv3.bin"

cp "$OUT/navv3.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVV3 -- navv2 + navlib page model (4 pages) + live accent colour"
  echo "provenance=port/gx9/navv3/navanav.c = port/gx9/navv2/navanav.c + v3-edits.patch; page data = port/gx9/navlib/nav_pages.c (read-only)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_pages_c_sha256=$(sha256sum ../navlib/nav_pages.c | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navanav.size.txt")"
  echo "pages=4 (Interface 4 rows / Image Quality 5 / Exposure 4 / Focus 4) = 17 rows, 76 values"
  echo "page_keys=KEY_PREV/KEY_NEXT are CFG bit masks, default 0 = OFF (the GX9 left/right masks are not measured); PAGE= opens on a page"
  echo "accent=pages.c:254-255 acc[] {Lumix yellow, Leica red, Teal, Mono}; the Accent colour row (page 0 row 3) selects it"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "log=a:\\\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07) KEY_PREV=0 KEY_NEXT=0"
  echo "mode=NAV default; SET enters EDIT (row locked, UP/DOWN cycle its value); SET confirms; BACK cancels; BACK in NAV exits"
  echo "render=page flip = recompose; list-window scroll (page 1 has 5 rows) = recompose; selection move = two rows; value step = row + card"
  echo "regression=novahold's three suites pass with KEYADDR=0 (build step 9); navv2's K1-K10/E0-E12 run unchanged (step 6)"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv3.sh: hard constraint re-check (NOVAHOLD/NOVANAV/NAVV2 artefacts must be untouched)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv3.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv3.sh: protected sha256 unchanged ($GUARD_AFTER)"

echo
echo "build_navv3.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/navanav.readelf.txt"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG + a:\\\\NOVALANG.BIN"
