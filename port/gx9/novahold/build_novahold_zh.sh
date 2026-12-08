#!/bin/sh
# build_novahold_zh.sh -- one command for the GX9 final form: freeze the exchange + paint NOVA's page.
#
#   sh port/gx9/novahold/build_novahold.sh
#
# Steps (each gates the next):
#   1. assemble stub.S and cut the 48 B near-trampoline image out of the object (no relocations,
#      so objcopy of the section is exactly the bytes copied to 0x03E9F098 at run time)
#   2. compile upstream repo/developer/src/{gfx.c,assets.c} UNCHANGED (hashes printed), the shared
#      GX9 platform layer (one copy of port/gx9/nova_min/plat_gx9.c), the copied page (ui.c,
#      i18n_pack.c: the REAL card i18n), the merged payload (novahold.c) and blob.S (which .incbin's the stub image)
#   3. link at the memplan payload base 0x00A13000 through port/gx9/nova_payload_gx9.ld
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_novahold.py: static red lines (ABI, loadability, upstream renderer/fonts, UI layer,
#      hook constants, stub shape, B.W, address policy, Thumb bits, 0x70/0x40000000, stack budget,
#      card contract, source-hash/reuse)
#   6. test_novahold_unicorn.py: run the REAL binary under unicorn against the REAL funnel/wrapper
#      bytes, compare every pixel with ui_oracle.py, and prove suppression/release/fail-closed
#   7. copy the verified artefact to out/GX9LDR_NOVAHOLD.BIN + out/novahold/build-info.txt
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN"

cd "$HERE"
OUT=out_zh
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_novahold.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_novahold.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_novahold.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_novahold.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_novahold.sh: compiling upstream gfx.c/assets.c + platform + page + merged payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c novahold.c -o "$OUT/novahold_zh.o"
clang $CF -c blob.S -o "$OUT/blob.o"

echo "build_novahold.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T novahold.ld --entry=entry --no-undefined --gc-sections "$OUT/novahold_zh.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" -o "$OUT/novahold_zh.elf"
llvm-objcopy -O binary "$OUT/novahold_zh.elf" "$OUT/novahold_zh.raw.bin"
"$PY" - "$OUT/novahold_zh.raw.bin" "$OUT/novahold_zh.bin" <<'EOF'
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
echo "build_novahold.sh: image $(wc -c < "$OUT/novahold_zh.bin" | tr -d ' ') B"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/novahold_zh.elf" > "$OUT/novahold_zh.disasm.txt"
llvm-readelf -s -S -l "$OUT/novahold_zh.elf" > "$OUT/novahold_zh.readelf.txt"
llvm-nm "$OUT/novahold_zh.elf" | sort > "$OUT/novahold_zh.nm.txt"
llvm-size "$OUT/novahold_zh.elf" > "$OUT/novahold_zh.size.txt"

echo "build_novahold.sh: static checks"
"$PY" check_novahold.py --elf "$OUT/novahold_zh.elf" --bin "$OUT/novahold_zh.bin" --disasm "$OUT/novahold_zh.disasm.txt" --su "$OUT/novahold_zh.su"

echo "build_novahold_zh.sh: unicorn differential test (NOVAHOLD_ZH vs NOVAUI_ZH, same page, one has the hook)"
"$PY" test_novahold_zh_diff.py --zh "$OUT/novahold_zh.bin" --ui "$NOVA/out/GX9LDR_NOVAUI_ZH.BIN"
echo "build_novahold_zh.sh: pixel-exact comparison against the independent Chinese oracle"
"$PY" test_novahold_zh_oracle.py --zh "$OUT/novahold_zh.bin"
echo "build_novahold_zh.sh: damage-repair test (REPAIR=1)"
"$PY" test_novahold_repair.py --bin "$OUT/novahold_zh.bin"
echo "build_novahold_zh.sh: index-freeze counter test (idxflips=)"
"$PY" test_novahold_idxflip.py --bin "$OUT/novahold_zh.bin"

cp "$OUT/novahold_zh.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/novahold_zh.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NOVAHOLD_ZH -- freeze the exchange + the CHINESE NOVA Interface page on the frozen frame"
  echo "merges=out/GX9LDR_DISPHOLD.BIN (hook/funnel 0x0480A442) + out/GX9LDR_NOVAUI.BIN (page)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/novahold_zh.size.txt")"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\NOVAHOLD.CFG (fallback a:\\HOOKDRAW.CFG)"
  echo "log=a:\\NOVAHOLD.LOG"
  echo "i18n=port/gx9/nova_ui/i18n_pack.c reading a:\NOVALANG.BIN (no file = English, exactly the stub)
render=once by default; RERENDER=N re-paints every Nth suppressed exchange"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo
echo "build_novahold.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/novahold_zh.disasm.txt $OUT/novahold_zh.readelf.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG; L3 needs L1 passed first"
