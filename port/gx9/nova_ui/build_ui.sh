#!/bin/sh
# build_ui.sh -- one command for the GX9 "NOVA UI page" payload (out/GX9LDR_NOVAUI.BIN).
#
#   sh port/gx9/nova_ui/build_ui.sh
#
# What it does, in order (each step gates the next):
#   1. compile upstream repo/developer/src/assets.c UNCHANGED (fonts; hash recorded) and upstream
#      repo/developer/src/gfx.c UNCHANGED (renderer; hash recorded), plus the GX9 platform layer,
#      the English-only i18n shim, ui.c (one static page) and nvui.c (band render + g_present)
#   2. link at the memplan payload base through port/gx9/nova_payload_gx9.ld
#   3. llvm-objcopy -> GXLD binary; the header size word must equal the file size (pad <= 3 bytes)
#   4. check_ui.py: static red lines (ABI, loadability, upstream symbols/fonts, page strings,
#      address policy with the two measured buffers, Thumb bits, 0x70/0x40000000, card contract,
#      source hashes)
#   5. test_ui_unicorn.py: the REAL binary under unicorn, 11 scenarios, every pixel against the
#      Python oracle that decodes the upstream fonts itself (PAYLOAD-RULES 1)
#   6. copies the verified artefact to out/GX9LDR_NOVAUI.BIN + writes build-info.txt
#
# Refuses to produce the deliverable if any step fails.
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I<msys
# /d/... path>); every command is on ONE line (a stray CRLF would break a backslash continuation);
# sources are LF-only.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NOVAUI.BIN"

cd "$HERE"
OUT=out/ui
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_ui.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_ui.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
clang $CF -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -c ui_i18n.c -o "$OUT/ui_i18n.o"
clang $CF -c ui.c -o "$OUT/ui.o"
clang $CF -c nvui.c -o "$OUT/nvui.o"

echo "build_ui.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T nvui.ld --entry=entry --no-undefined --gc-sections "$OUT/nvui.o" "$OUT/ui.o" "$OUT/ui_i18n.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" -o "$OUT/nvui.elf"

llvm-objcopy -O binary "$OUT/nvui.elf" "$OUT/nvui.raw.bin"
"$PY" - "$OUT/nvui.raw.bin" "$OUT/nvui.bin" <<'EOF'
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

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/nvui.elf" > "$OUT/nvui.disasm.txt"
llvm-readelf -s -S -l "$OUT/nvui.elf" > "$OUT/nvui.readelf.txt"
llvm-nm "$OUT/nvui.elf" | sort > "$OUT/nvui.nm.txt"
llvm-size "$OUT/nvui.elf" > "$OUT/nvui.size.txt"

echo "build_ui.sh: static checks"
"$PY" check_ui.py --elf "$OUT/nvui.elf" --bin "$OUT/nvui.bin" --disasm "$OUT/nvui.disasm.txt"

echo "build_ui.sh: unicorn execution test (the real BIN, pixel-exact oracle)"
"$PY" test_ui_unicorn.py --bin "$OUT/nvui.bin"

cp "$OUT/nvui.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/nvui.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA UI page on GX9 (upstream gfx.c + assets.c fonts + one static page)"
  echo "page=Interface (pages.c:274): 4 rows, row 0 selected"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(cat "$OUT/nvui.size.txt" | tail -1)"
  echo "framebuffer_defaults=0x09A2C800/0x09DB0800 (T137/T138 measured on the camera; validated before write)"
  echo "framebuffer_override=a:\\\\NVADDR.TXT (OSD0=0x..., OSD0=AUTO, OSD0=NONE)"
  echo "log=a:\\\\NUIVIEW.LOG"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo
echo "build_ui.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  evidence : $OUT/build-info.txt $OUT/nvui.disasm.txt $OUT/nvui.readelf.txt"
echo "  next     : copy to the card root as a:\\\\GX9LDR.BIN; no a:\\\\NVADDR.TXT needed for the"
echo "             measured buffers, OSD0=NONE gives a zero-write pass, OSD0=AUTO reads the record"
