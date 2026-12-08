#!/bin/sh
# build_nvdraw.sh -- one command for the GX9 "NOVA display path" payload (out/GX9LDR_NOVADRAW.BIN).
#
#   sh port/gx9/nova_min/build_nvdraw.sh
#
# What it does, in order (each step gates the next):
#   1. compile upstream repo/developer/src/gfx.c UNCHANGED (hash recorded, never edited) + our
#      plat_gx9.c (GX9 platform layer) + nvdraw.c (band render + g_present + dcache flush)
#   2. link at the memplan payload base through port/gx9/nova_payload_gx9.ld
#   3. llvm-objcopy -> GXLD binary; the header size word must equal the file size (pad <= 3 bytes)
#   4. check_nvdraw.py: static red-line checks (ABI, loadability, NOVA symbols present, no
#      framebuffer address baked in, no GX80 address, 0x70 / 0x40000000, card contract strings)
#   5. test_nvdraw_unicorn.py: runs the REAL binary under unicorn in 7 scenarios (PAYLOAD-RULES 1)
#   6. copies the verified artefact to out/GX9LDR_NOVADRAW.BIN + writes build-info.txt
#
# Refuses to produce the deliverable if any step fails.
# Notes for this box: include paths must stay RELATIVE (this Windows clang does not resolve
# -I<msys /d/... path>), every command is on ONE line (the sources are LF; a stray CRLF would
# break a backslash continuation), and output paths stay relative for the same reason.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NOVADRAW.BIN"

cd "$HERE"
OUT=out/nvdraw
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable"

echo "build_nvdraw.sh: gfx.c (upstream, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_nvdraw.sh: compiling gfx.c (NOVA renderer, 0 platform edits)"
clang $CF -c "$SRC/gfx.c" -o "$OUT/gfx.o"
echo "build_nvdraw.sh: compiling plat_gx9.c (GX9 platform layer)"
clang $CF -c plat_gx9.c -o "$OUT/plat_gx9.o"
echo "build_nvdraw.sh: compiling nvdraw.c (band render + present)"
clang $CF -c nvdraw.c -o "$OUT/nvdraw.o"

echo "build_nvdraw.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T nvdraw.ld --entry=entry --no-undefined --gc-sections "$OUT/nvdraw.o" "$OUT/gfx.o" "$OUT/plat_gx9.o" -o "$OUT/nvdraw.elf"

llvm-objcopy -O binary "$OUT/nvdraw.elf" "$OUT/nvdraw.raw.bin"
"$PY" - "$OUT/nvdraw.raw.bin" "$OUT/nvdraw.bin" <<'EOF'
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

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/nvdraw.elf" > "$OUT/nvdraw.disasm.txt"
llvm-readelf -s -S -l "$OUT/nvdraw.elf" > "$OUT/nvdraw.readelf.txt"
llvm-nm "$OUT/nvdraw.elf" | sort > "$OUT/nvdraw.nm.txt"
llvm-size "$OUT/nvdraw.elf" > "$OUT/nvdraw.size.txt"

echo "build_nvdraw.sh: static checks"
"$PY" check_nvdraw.py --elf "$OUT/nvdraw.elf" --bin "$OUT/nvdraw.bin" --disasm "$OUT/nvdraw.disasm.txt"

echo "build_nvdraw.sh: unicorn execution test (the real BIN, not a recompile)"
"$PY" test_nvdraw_unicorn.py --bin "$OUT/nvdraw.bin"

cp "$OUT/nvdraw.bin" "$OUT/GX9LDR_NOVADRAW.BIN"
cp "$OUT/nvdraw.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/nvdraw.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA display path on GX9 (upstream gfx.c g_band/g_fill/g_present/g_band_hash)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(cat "$OUT/nvdraw.size.txt" | tail -1)"
  echo "framebuffer_address_baked_in=none (a:\\NVADDR.TXT supplies the measured OSD0)"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo
echo "build_nvdraw.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  evidence : $OUT/build-info.txt $OUT/nvdraw.disasm.txt $OUT/nvdraw.readelf.txt"
echo "  next     : copy to the card root as a:\\GX9LDR.BIN; only a measured OSD0 in a:\\NVADDR.TXT"
echo "             makes it present (otherwise it renders into its own band and writes the log)"
