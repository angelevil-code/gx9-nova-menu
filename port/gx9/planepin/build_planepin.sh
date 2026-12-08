#!/bin/sh
# build_planepin.sh -- T147 module: pin the plane source + keep the overlay layers off.
#
#   sh port/gx9/planepin/build_planepin.sh
#
# This builds a MODULE image, not a card payload:
#   1. assemble stub_pin.S, link it AT its final addresses (0x03E9F0C8 / 0x03E9F0E4)
#      so the replay+continue tail is plain PC-relative code, and cut the two 28 B
#      stub images out with objcopy --only-section (pure bytes, no relocations left)
#   2. compile planepin.c + blob_pin.S (which .incbin's those two images)
#   3. link at 0x00A13000 (a payload-slot address; the module itself is base independent)
#   4. write out/planepin.bin (the loadable image), out/planepin.sym (symbols for the
#      unicorn test) and out/stub{v,s}.bin (the trampolines the test also pokes at)
#
# Every step is gated: a stub that is not exactly 28 B, a literal that is not at +0x18,
# or a missing symbol fails the build instead of producing a plausible-looking file.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
PY=${PY:-python}

cd "$HERE"
OUT=out
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O2 -ffreestanding -nostdlib -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -Wall -Wextra -Wno-unused-parameter"

echo "build_planepin.sh: 1/4 assembling the two near stubs"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub_pin.S -o "$OUT/stub_pin.o"
ld.lld -T stub_pin.ld --no-undefined --defsym=PP_VIS_CONT=0x0407F9AE --defsym=PP_SRC_CONT=0x0405F854 "$OUT/stub_pin.o" -o "$OUT/stub_pin.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stub_pin.elf" "$OUT/stubv.bin"
llvm-objcopy -O binary --only-section=.stubs "$OUT/stub_pin.elf" "$OUT/stubs.bin"
llvm-nm "$OUT/stub_pin.elf" > "$OUT/stub_pin.sym"

echo "build_planepin.sh: 2/4 compiling the module + the embedded stubs"
clang $CF -fstack-usage -c planepin.c -o "$OUT/planepin.o"
clang $CF -c blob_pin.S -o "$OUT/blob_pin.o"

echo "build_planepin.sh: 3/4 linking at 0x00A13000"
ld.lld -T planepin.ld --entry=planepin_install --no-undefined \
    "$OUT/planepin.o" "$OUT/blob_pin.o" -o "$OUT/planepin.elf"
llvm-objcopy -O binary --only-section=.text "$OUT/planepin.elf" "$OUT/planepin.bin"
llvm-nm "$OUT/planepin.elf" > "$OUT/planepin.sym"
llvm-size "$OUT/planepin.elf" > "$OUT/planepin.size.txt"

echo "build_planepin.sh: 4/4 checking the artefact"
"$PY" - "$OUT" <<'EOF'
import os, re, sys
out = sys.argv[1]
def sym(path):
    d = {}
    for ln in open(path, encoding="utf-8"):
        p = ln.split()
        if len(p) == 3:
            d[p[2]] = int(p[0], 16)
    return d
sv = open(os.path.join(out, "stubv.bin"), "rb").read()
ss = open(os.path.join(out, "stubs.bin"), "rb").read()
fail = []
for name, b in (("stubv", sv), ("stubs", ss)):
    if len(b) != 28:
        fail.append(f"{name}.bin is {len(b)} B, must be 28")
    if b[0x10:0x14] not in (bytes([0x10, 0xb5, 0xce, 0xb0]), bytes([0x2d, 0xe9, 0xf0, 0x4f])):
        fail.append(f"{name}: replay bytes at +0x10 are {b[0x10:0x14].hex()}, not a displaced prologue")
    if int.from_bytes(b[0x18:0x1c], "little") != 0:
        fail.append(f"{name}: literal at +0x18 is not the 0 placeholder")
    if len(b) > 28:
        fail.append(f"{name}.bin overflows the 28 B budget")
s = sym(os.path.join(out, "planepin.sym"))
for want in ("planepin_hook", "planepin_install", "planepin_uninstall", "planepin_arm",
             "planepin_disarm", "planepin_latch", "planepin_state", "pp_st",
             "pp_stub_v_blob", "pp_stub_s_blob"):
    if want not in s:
        fail.append(f"symbol {want} missing from the image")
if sv and ss and sv == ss:
    fail.append("the two stubs are identical: the `movs r1,#which` did not differ")
if fail:
    for f in fail:
        print("BUILD FAIL:", f)
    sys.exit(1)
print(f"build_planepin.sh: stubv={len(sv)} B stubs={len(ss)} B image={os.path.getsize(os.path.join(out,'planepin.bin'))} B")
print(f"build_planepin.sh: planepin_hook=0x{s['planepin_hook']:08X} install=0x{s['planepin_install']:08X} state=0x{s['planepin_state']:08X}")
EOF
echo "build_planepin.sh: done ($OUT/planepin.bin)"
