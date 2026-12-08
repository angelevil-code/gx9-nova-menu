#!/bin/sh
# build_hookdraw.sh -- one command for the GX9 "freeze the exchange" payload.
#
#   sh port/gx9/hookdraw/build_hookdraw.sh
#
# Steps (each gates the next):
#   1. assemble stub.S and cut the two section images out of the object (no relocations in it,
#      so objcopy of a section is exactly the bytes the payload will copy to 0x03E9F098)
#   2. compile upstream repo/developer/src/gfx.c UNCHANGED (hash printed) + the platform layer
#      (a byte-identical copy of port/gx9/nova_min/plat_gx9.c, asserted by the checker) +
#      hookdraw.c + blob.S (which .incbin's the stub image)
#   3. link at the memplan payload base through port/gx9/nova_payload_gx9.ld
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_hookdraw.py: static red lines (ABI, loadability, hook contract in the image, stub
#      shape, B.W range, red lines, stack budget, card strings, platform-layer reuse)
#   6. test_hookdraw_unicorn.py: run the REAL binary under unicorn against the REAL funnel and
#      wrapper bytes, with a negative control (PAYLOAD-RULES 1)
#      (the damage locator's own test is separate: python test_hookdraw_damage.py --bin out/...)
#   7. copy the verified artefact to out/GX9LDR_DISPHOLD.BIN (the name the brief for this line
#      asked for is out/GX9LDR_HOOKDRAW.BIN, so both get the same bytes) + build-info.txt
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve
# -I/d/... paths), every command is on ONE line, and the sources are LF.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL_A="$NOVA/out/GX9LDR_DISPHOLD.BIN"
FINAL_B="$NOVA/out/GX9LDR_HOOKDRAW.BIN"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable"

echo "build_hookdraw.sh: gfx.c (upstream, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_hookdraw.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_hookdraw.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_hookdraw.sh: compiling gfx.c / plat_gx9.c / hookdraw.c / blob.S"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c hookdraw.c -o "$OUT/hookdraw.o"
clang $CF -c blob.S -o "$OUT/blob.o"

echo "build_hookdraw.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T hookdraw.ld --entry=entry --no-undefined --gc-sections "$OUT/hookdraw.o" "$OUT/gfx.o" "$OUT/plat_gx9.o" "$OUT/blob.o" -o "$OUT/hookdraw.elf"
llvm-objcopy -O binary "$OUT/hookdraw.elf" "$OUT/hookdraw.raw.bin"
"$PY" -c "import sys,struct;raw=open(sys.argv[1],'rb').read();w=struct.unpack_from('<I',raw,4)[0];g=w-len(raw);sys.exit('GXLD size word %d vs raw %d (gap %d): linker layout drifted'%(w,len(raw),g)) if not (raw[:4]==b'GXLD' and 0<=g<=3) else open(sys.argv[2],'wb').write(raw+b'\0'*g)" "$OUT/hookdraw.raw.bin" "$OUT/hookdraw.bin"
echo "build_hookdraw.sh: image $(wc -c < "$OUT/hookdraw.bin" | tr -d ' ') B"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/hookdraw.elf" > "$OUT/hookdraw.disasm.txt"
llvm-readelf -s -S -l "$OUT/hookdraw.elf" > "$OUT/hookdraw.readelf.txt"
llvm-nm "$OUT/hookdraw.elf" | sort > "$OUT/hookdraw.nm.txt"
llvm-size "$OUT/hookdraw.elf" > "$OUT/hookdraw.size.txt"

echo "build_hookdraw.sh: static checks"
"$PY" check_hookdraw.py --elf "$OUT/hookdraw.elf" --bin "$OUT/hookdraw.bin" --disasm "$OUT/hookdraw.disasm.txt" --su "$OUT/hookdraw.su"

echo "build_hookdraw.sh: unicorn execution test (the real BIN, real funnel/wrapper bytes)"
"$PY" test_hookdraw_unicorn.py --bin "$OUT/hookdraw.bin"
echo "build_hookdraw.sh: key capture (READ ONLY, KEYADDR=)"
"$PY" -B test_hookdraw_keycap.py

cp "$OUT/hookdraw.bin" "$FINAL_A"
cp "$OUT/hookdraw.bin" "$FINAL_B"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/hookdraw.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL_A")
{
  echo "payload=NOVA-GX9 DISPHOLD -- freeze the buffer exchange (funnel hook 0x0480A442)"
  echo "files=$FINAL_A $FINAL_B (identical bytes)"
  echo "size=$(wc -c < "$FINAL_A" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/hookdraw.size.txt")"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo
echo "build_hookdraw.sh: PASS"
echo "  artefact : $FINAL_A ($(wc -c < "$FINAL_A" | tr -d ' ') B)"
echo "  evidence : $OUT/build-info.txt $OUT/hookdraw.disasm.txt $OUT/hookdraw.readelf.txt"
echo "  next     : copy to the card root as a:\\GX9LDR.BIN; optional a:\\HOOKDRAW.CFG"
