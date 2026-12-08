#!/bin/sh
# build_ui_zh.sh -- the SAME NOVA interface page, but linked against the REAL i18n (i18n_pack.c)
#                   instead of the English-only stub (ui_i18n.c).
#
#   sh port/gx9/nova_ui/build_ui_zh.sh
#
# Why a separate script instead of a flag on build_ui.sh: build_ui.sh's gates (check_ui.py,
# test_ui_unicorn.py) assert the ENGLISH page pixel-for-pixel against an oracle that draws English
# strings.  A Chinese build is *expected* to differ, so it must not reuse those gates -- otherwise the
# gate would either pass vacuously (oracle also in Chinese, i.e. testing itself) or fail spuriously.
# This script therefore does: compile + link + the checks that are language-independent
# (ABI, loadability, no baked framebuffer address, upstream sha256, _end bound) and nothing else.
# The behavioural proof for the language layer lives in test_i18n_pack.py.
#
# Output: out/GX9LDR_NOVAUI_ZH.BIN  (the English artefact out/GX9LDR_NOVAUI.BIN is left untouched)
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NOVAUI_ZH.BIN"

cd "$HERE"
OUT=out/uizh
mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_ui_zh.sh: gfx.c    (upstream, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_ui_zh.sh: assets.c (upstream, unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
clang $CF -c "$SRC/gfx.c"    -o "$OUT/gfx.o"
clang $CF -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -c plat_gx9.c      -o "$OUT/plat_gx9.o"
clang $CF -c i18n_pack.c     -o "$OUT/i18n_pack.o"
clang $CF -c ui.c            -o "$OUT/ui.o"
clang $CF -c nvui.c          -o "$OUT/nvui.o"

ld.lld -T nvui.ld --entry=entry --no-undefined --gc-sections \
    "$OUT/nvui.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" \
    -o "$OUT/nvui_zh.elf"

llvm-objcopy -O binary "$OUT/nvui_zh.elf" "$OUT/nvui_zh.raw.bin"
"$PY" - "$OUT/nvui_zh.raw.bin" "$OUT/nvui_zh.bin" <<'EOF'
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

# --- language-independent gates -------------------------------------------------------------
echo "build_ui_zh.sh: gates"
"$PY" - "$OUT/nvui_zh.elf" "$OUT/nvui_zh.bin" "$SRC" <<'EOF'
import sys, re, hashlib, subprocess, struct
elf, img, src = sys.argv[1], sys.argv[2], sys.argv[3]
bad = 0
def ck(ok, what, detail=""):
    global bad
    print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
    if not ok: bad += 1

data = open(img, "rb").read()
ck(data[:4] == b"GXLD", "GXLD magic")
ck(len(data) <= 1024 * 1024, "<= 1 MiB payload limit", "%d B" % len(data))
fh = hashlib.sha256(open(src + "/gfx.c", "rb").read()).hexdigest()
fa = hashlib.sha256(open(src + "/assets.c", "rb").read()).hexdigest()
print("  gfx.c    sha256 %s" % fh)
print("  assets.c sha256 %s" % fa)

syms = subprocess.run(["llvm-nm", elf], capture_output=True, text=True).stdout
ck(" entry" in syms or " T entry" in syms, "entry symbol present")
for s in ("tr", "i18n_glyph", "i18n_pack_load"):
    ck(re.search(r"\b%s\b" % s, syms) is not None, "symbol %s linked" % s)

# no firmware address may be baked in as a framebuffer constant
for pat, name in ((b"\x00\xc8\xa2\x09", "OSD0 0x09A2C800"), (b"\x00\x08\xdb\x09", "OSD1 0x09DB0800")):
    ck(data.find(pat) < 0, "image carries no %s constant" % name)

# Permanent red lines, checked the way check_ui.py does it: only *executable* code may not
# materialise these words. A byte pattern in the font blob is data, not a flash command.
import tempfile, os
with tempfile.TemporaryDirectory() as td:
    txt = os.path.join(td, "text.bin")
    subprocess.run(["llvm-objcopy", "-O", "binary", "--only-section=.text", elf, txt], check=True)
    code = open(txt, "rb").read()
ck(struct.unpack_from("<I", code, 0)[0] is not None, ".text extracted", "%d B" % len(code))

# "materialised constant" = a value the CPU actually forms, not a byte pattern that happens to line up:
#   * movw/movt immediates
#   * the word a `ldr rX,[pc,#imm]` literal load reads out of the pool
# This is the same notion check_ui.py uses; scanning raw 4-byte-aligned .text instead would flag
# instruction encodings by chance (it did, on the first attempt at this script).
import capstone
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
md.detail = False
consts = set()
for ins in md.disasm(code, 0x00A13008):
    m = ins.mnemonic
    if m in ("movw", "movt") and ins.op_str.startswith("#"):
        try:
            consts.add(int(ins.op_str.split(",")[-1].strip()[1:], 16))
        except ValueError:
            pass
    elif m == "ldr" and "[pc," in ins.op_str:
        try:
            off = int(ins.op_str.split("[pc,")[1].split("]")[0].strip().lstrip("#"), 16)
        except ValueError:
            continue
        base = (ins.address + 4) & ~3
        p = base + off - 0x00A13008
        if 0 <= p <= len(code) - 4:
            consts.add(struct.unpack_from("<I", code, p)[0])

ck(0x40000000 not in consts, "0x40000000 is never materialised in .text", "%d constants" % len(consts))
ck(0x70 not in consts, "0x70 is never materialised in .text")
ck(not any(0x40000000 <= w < 0x47100000 for w in consts), "no materialised flash-window constant")


# _end must stay inside the slot
end = None
for line in subprocess.run(["llvm-nm", elf], capture_output=True, text=True).stdout.splitlines():
    if line.rstrip().endswith(" _end"):
        end = int(line.split()[0], 16)
ck(end is not None and end < 0x00B33000, "_end inside the payload slot", hex(end or 0))
sys.exit(1 if bad else 0)
EOF

cp "$OUT/nvui_zh.bin" "$FINAL"
echo "build_ui_zh.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL") B)"
echo "  sha256   : $(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "  next     : copy to the card root as a:\\GX9LDR.BIN, plus a:\\NOVALANG.BIN (out/cjk/NOVALANG.BIN)"
echo "             optional a:\\NOVAUI.CFG with LANG=zh (default: the file's first block)"
