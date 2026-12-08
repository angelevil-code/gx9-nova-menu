#!/bin/sh
# build_novahold_pin.sh -- NOVAHOLD + T147 planepin, one independent tree, one command.
#
#   sh port/gx9/novahold_pin/build_novahold_pin.sh
#
# What this is
# ------------
# port/gx9/novahold_pin is an independent COPY of port/gx9/novahold (the payload that is verified on
# the real GX9) with port/gx9/planepin (T147's two mechanisms) linked in.  It never writes to
# port/gx9/novahold/, port/gx9/planepin/ or out/GX9LDR_NOVAHOLD*.BIN; its artefact is
# out/GX9LDR_NOVAHOLD_PIN_ZH.BIN.
#
# Steps (each gates the next):
#   1. assemble + cut the 48 B swap trampoline (stub.S) and the two 28 B planepin trampolines
#      (stub_pin.S linked AT 0x03E9F0C8 / 0x03E9F0E4, then objcopy --only-section)
#   2. compile upstream repo/developer/src/{gfx.c,assets.c} UNCHANGED, the platform layer, the card
#      i18n pack, the page, the merged payload (novahold_pin.c), planepin.c and the two blob.S files
#   3. link at the memplan payload base 0x00A13000 through port/gx9/nova_payload_gx9.ld
#   4. llvm-objcopy -> GXLD binary; the header size word must equal the file length (pad <= 3 B)
#   5. check_novahold_pin.py: the original 133 static red lines PLUS the T147 contract (the three
#      stub shapes, the slot-protocol segment bases, the two planepin sites/continuations/builder,
#      its data addresses and its state array)
#   6. test_novahold_pin_unicorn.py: the original 124 scenarios PLUS the T147 groups
#      (installed-but-not-armed => zero writes; armed => only qualifying records are rewritten;
#      the three slot-coexistence shapes install; a foreign slot pattern refuses with zero writes;
#      release never wipes the trampolines)
#   7. reuse the UNCHANGED novahold suite (repair / idxflip / zh oracle / zh diff) against the new
#      artefact -- PIN defaults to 0, so those tests must see byte-for-byte NOVAHOLD behaviour
#   8. copy the verified artefact to out/GX9LDR_NOVAHOLD_PIN_ZH.BIN + out/novahold_pin/build-info.txt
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
FINAL="$NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_novahold_pin.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_novahold_pin.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"

echo "build_novahold_pin.sh: 1/8 assembling the 48 B swap trampoline (0x03E9F098)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_novahold_pin.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (segment has 48)"

echo "build_novahold_pin.sh: 2/8 assembling the two 28 B planepin trampolines (0x03E9F0C8 / 0x03E9F0E4)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub_pin.S -o "$OUT/stub_pin.o"
ld.lld -T stub_pin.ld --no-undefined --defsym=PP_VIS_CONT=0x0407F9AE --defsym=PP_SRC_CONT=0x0405F854 "$OUT/stub_pin.o" -o "$OUT/stub_pin.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stub_pin.elf" "$OUT/stubv.bin"
llvm-objcopy -O binary --only-section=.stubs "$OUT/stub_pin.elf" "$OUT/stubs.bin"
llvm-nm "$OUT/stub_pin.elf" > "$OUT/stub_pin.sym"
"$PY" - "$OUT" <<'EOF'
import os, sys
out = sys.argv[1]
fail = []
for name, replay in (("stubv", bytes([0x10, 0xb5, 0xce, 0xb0])), ("stubs", bytes([0x2d, 0xe9, 0xf0, 0x4f]))):
    b = open(os.path.join(out, name + ".bin"), "rb").read()
    if len(b) != 28:
        fail.append(f"{name}.bin is {len(b)} B, must be 28")
    if b[0x10:0x14] != replay:
        fail.append(f"{name}: replay bytes at +0x10 are {b[0x10:0x14].hex()}, expected {replay.hex()}")
    if int.from_bytes(b[0x18:0x1c], "little") != 0:
        fail.append(f"{name}: literal at +0x18 is not the 0 placeholder")
sv = open(os.path.join(out, "stubv.bin"), "rb").read()
ss = open(os.path.join(out, "stubs.bin"), "rb").read()
if sv[:0x18] == ss[:0x18]:
    fail.append("the two stubs are identical: `movs r1,#which` did not differ")
if fail:
    for f in fail:
        print("BUILD FAIL:", f)
    sys.exit(1)
print("  stubv/stubs = 28 B each, byte 4..5 = 00 21 / 01 21 (which=0 / which=1)")
EOF

echo "build_novahold_pin.sh: 3/8 compiling renderer, platform, page, i18n, payload, planepin"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c novahold_pin.c -o "$OUT/novahold_pin.o"
clang $CF -fstack-usage -c planepin.c -o "$OUT/planepin.o"
clang $CF -c blob.S -o "$OUT/blob.o"
clang $CF -c blob_pin.S -o "$OUT/blob_pin.o"

echo "build_novahold_pin.sh: 4/8 linking at 0x00A13000"
ld.lld -T novahold.ld --entry=entry --no-undefined --gc-sections "$OUT/novahold_pin.o" "$OUT/planepin.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blob_pin.o" -o "$OUT/novahold_pin.elf"
llvm-objcopy -O binary "$OUT/novahold_pin.elf" "$OUT/novahold_pin.raw.bin"
"$PY" - "$OUT/novahold_pin.raw.bin" "$OUT/novahold_pin.bin" <<'EOF'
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
echo "build_novahold_pin.sh: image $(wc -c < "$OUT/novahold_pin.bin" | tr -d ' ') B"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/novahold_pin.elf" > "$OUT/novahold_pin.disasm.txt"
llvm-readelf -s -S -l "$OUT/novahold_pin.elf" > "$OUT/novahold_pin.readelf.txt"
llvm-nm "$OUT/novahold_pin.elf" | sort > "$OUT/novahold_pin.nm.txt"
llvm-size "$OUT/novahold_pin.elf" > "$OUT/novahold_pin.size.txt"

echo "build_novahold_pin.sh: 5/8 static checks (133 original red lines + the T147 contract)"
"$PY" check_novahold_pin.py --elf "$OUT/novahold_pin.elf" --bin "$OUT/novahold_pin.bin" --disasm "$OUT/novahold_pin.disasm.txt" --su "$OUT/novahold_pin.su" --su-gfx "$OUT/gfx.su" --su-ui "$OUT/ui.su" --su-plat "$OUT/plat_gx9.su"

echo "build_novahold_pin.sh: 6/8 unicorn: original 124 scenarios + the T147 groups"
"$PY" test_novahold_pin_unicorn.py --bin "$OUT/novahold_pin.bin" --nm "$OUT/novahold_pin.nm.txt"

echo "build_novahold_pin.sh: 7/8 reusing the UNCHANGED novahold suite (PIN defaults to 0)"
"$PY" ../novahold/test_novahold_repair.py --bin "$OUT/novahold_pin.bin"
"$PY" ../novahold/test_novahold_idxflip.py --bin "$OUT/novahold_pin.bin"
"$PY" ../novahold/test_novahold_zh_oracle.py --zh "$OUT/novahold_pin.bin"
"$PY" ../novahold/test_novahold_zh_diff.py --zh "$OUT/novahold_pin.bin" --ui "$NOVA/out/GX9LDR_NOVAUI_ZH.BIN"

echo "build_novahold_pin.sh: 8/8 installing the artefact"
cp "$OUT/novahold_pin.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/novahold_pin.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
mkdir -p "$NOVA/out/novahold_pin"
{
  echo "payload=NOVA-GX9 NOVAHOLD_PIN_ZH -- NOVAHOLD (freeze + Interface page) + T147 planepin"
  echo "base=port/gx9/novahold (snapshot novahold.c sha256 $(sha256sum ../novahold/novahold.c | cut -d' ' -f1))"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel)"
  echo "stub_bytes=48 at 0x03E9F098 + 28 at 0x03E9F0C8 + 28 at 0x03E9F0E4 = 104 (slot filled exactly)"
  echo "planepin_sites=0x0407F9AA (visibility applier) / 0x0405F850 (plane setter)"
  echo "planepin_hook=0x$(grep -E ' planepin_hook$' "$OUT/novahold_pin.nm.txt" | cut -d' ' -f1)"
  echo "config=a:\\\\NOVAHOLD.CFG (PIN=0 default: linked in, not installed, not armed)"
  echo "log=a:\\\\NOVAHOLD.LOG"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/novahold_pin.size.txt")"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$NOVA/out/novahold_pin/build-info.txt"

echo
echo "build_novahold_pin.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt -> $NOVA/out/novahold_pin/build-info.txt"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVALANG.BIN + a:\\\\NOVAHOLD.CFG with PIN=0"
