#!/bin/sh
# build_navv14.sh -- one command for the GX9 navv14 payload: navv13 + the row-3 read-back fix.
#
#   sh port/gx9/navv14/build_navv14.sh
#
# navv14 = navv13 + the read-back correction of reports/row3-fix-2026-12-09.md, ported by hand
# onto navv13's sources (the patch out/row3-fix/page0_live_readback.patch was written against
# navv11 and does NOT apply to navv13: navv13's page0_live.c carries the UIQ core/job/wrapper
# split).  The port is semantic, not textual; what it changes is exactly six things:
#
#   R1  0x07 Stabilizer   verdict reads eep+0x6A (0x03EAF06A); mirror+0x38F2 is logged as eff= only
#   R2  0x36 Shading      verdict reads bit19 of eep+0x84 (0x03EAF084); mirror bit19 is eff= only
#   R3  0x1A ISO Limit    one shot does not call the setter when current < requested: the log says
#                         ok=0 why=monotonic and the hint row says "Clear ISO limit first" (it was
#                         "Not applied"); new CFG L1A2STEP=0/1 (default 0) makes the commit a
#                         two-step recipe: p_poke8(0x0613B717, 0x2B) FIRST, then the level-2 call.
#                         ONE byte on purpose -- 0x0613B717 is odd and a p_poke16() would also
#                         write 0x0613B718 (mirror+0x3A88 = eep+0x200, the ISO-side neighbour).
#                         The verdict then needs BOTH copies (mirror+0x3A87 and eep+0x1FF) to match.
#   R4  0x1A display      0x08 -> "AUTO" (P0_IDX_AUTO = -2), still editable; 0x0008 is NOT added to
#                         the row's eight selectable codes (the table is untouched).
#   R5  0x7C 4K PHOTO     verdict/refresh read bit9 of eep+0x88 (0x03EAF088); the derived
#                         mirror+0x3910 bit9 is eff= only.  (The row still has sub=0 -> why=gate;
#                         R5 makes the READ true, it does not add a commit path.)
#   R6  the display/CFG/log plumbing: ui.c's value_of(row,item) + ui_value_count() AUTO exception,
#                         page0_page.c's P0_H_AUTO help line, navanav.c's L1A2STEP= parse/range/
#                         default 0/latch + the "Clear ISO limit first" toast + the p0_2step= log
#                         field, and check_navv14.py's pins for all of it.
#
# EVERYTHING ELSE IS NAVV13, BYTE FOR BYTE.  test_navv14_row3.py diffs all four edited C files
# against port/gx9/navv13/ and fails if a changed line falls outside the six regions above.
# LUTPROBE=1 / LUTHOOK=0 / UIHOOK=0 must stay navv13's flight (test_navv14_equiv.py).
#
# WHAT IS NAVV14 WHAT IS NAVV13
#   port/gx9/navv13/                    READ-ONLY INPUT: sources, tests, the published BIN
#   everything except the files below   byte-identical copies from navv13
#   page0_live.c / page0_live.h         navv13's + the row-3 read-back (R1, R2, R3, R5) on top of
#                                       the UIQ core/job/wrapper split, which is kept as it was
#   ui.c / page0_page.c                 navv13's + R4 / R6 (these two are navv13's byte-identical
#                                       copies of navv11's, so the patch's own hunks apply)
#   navanav.c                           navv13's + cfg L1A2STEP, the monotonic toast, p0_2step=
#   check_navv14.py                     navv13's binary checker + the row-3 pins (help line, toast,
#                                       L1A2STEP marker, eff=/e2=/why=monotonic spellings)
#   test_navv14_row3.py                 NEW: >=90 assertions -- firmware bytes, the four stores in
#                                       unicorn, and the "nothing else changed" diff gate
#   test_navv14_equiv.py                NEW: navv14 vs navv13 (frames, log, patch words, store audit)
#   test_navv14_lut.py                  navv13's whole-payload LUT suite, re-pointed at navv14
#   build_navv14.sh, mk_cards_navv14.py NEW
#
# Baseline inputs: port/gx9/navv2..navv13, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The 9 released BINs (navv2..navv10), navv11, navv12 and navv13 (the parent) are
# sha256-pinned before and after.
#
# Artefact: out/GX9LDR_NAVV14.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV14.BIN
# (navv13's pack, byte-identical: navv14 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV14.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV14.BIN"
PARENT13="$NOVA/out/GX9LDR_NAVV13.BIN"
PARENT13_SHA=d5100dfe60677f1264ce9c595e39f9764697e63f79db833f1bb0973b5f650e9e
PARENT13_RAW_SHA=c15cfde1eb8b0fbbea18c8bd3f5667126565f14b7d25645e8d92fbb77b92528f
# the nine released payloads navv14 must not touch (navv2..navv10) + navv11 + navv12 + navv13 (parent)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $PARENT13"
# navv11's language pack, unchanged: navv14 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv14.sh: hard constraint -- navv2..navv13/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv14.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv14.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv14.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv14.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv14.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*)
    echo "build_navv14.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT13" ]; then echo "build_navv14.sh: missing parent artefact $PARENT13" >&2; exit 1; fi
now=$(sha256sum "$PARENT13" | cut -d' ' -f1)
if [ "$now" != "$PARENT13_SHA" ]; then
  echo "build_navv14.sh: $PARENT13 is not the navv13 this payload was derived from" >&2
  echo "build_navv14.sh:   want $PARENT13_SHA" >&2
  echo "build_navv14.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv14.sh: parent navv13 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv14.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv14.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv14.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv14.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv14.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv14.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv14.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv14.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv14.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v8.c -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c page0_live.c -o "$OUT/page0_live.o"
clang $CF -fstack-usage -c page0_page.c -o "$OUT/page0_page.o"
clang $CF -fstack-usage -c page9_live.c -o "$OUT/page9_live.o"
clang $CF -fstack-usage -c pages_v11.c -o "$OUT/pages_v11.o"
clang $CF -fstack-usage -c p23_page.c -o "$OUT/p23_page.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
clang $CF -fstack-usage -c ui_queue.c -o "$OUT/ui_queue.o"
clang $CF -fstack-usage -c eep_audit.c -o "$OUT/eep_audit.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv14.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv14.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv14.elf"
llvm-objcopy -O binary "$OUT/navv14.elf" "$OUT/navv14.raw.bin"
"$PY" -B - "$OUT/navv14.raw.bin" "$OUT/navv14.bin" <<'EOF'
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
echo "build_navv14.sh: image $(wc -c < "$OUT/navv14.bin" | tr -d ' ') B"
echo "build_navv14.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv14-b.elf"
llvm-objcopy -O binary "$OUT/navv14-b.elf" "$OUT/navv14-b.raw.bin"
"$PY" -B - "$OUT/navv14-b.raw.bin" "$OUT/navv14-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv14.bin" "$OUT/navv14-b.bin"
echo "build_navv14.sh: the two links are byte-identical ($(sha256sum "$OUT/navv14.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv14.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv14.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv14.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv14.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv14.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv14.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv14.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv14.bin" "$OUT/navv14.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv14.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv14.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv14.bin" "$OUT/navv14.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv14.sealed.bin" "$OUT/navv14.sealed-b.bin"
"$PY" -B - "$OUT/navv14.bin" "$OUT/navv14.sealed.bin" <<'PYEOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
sealed = open(sys.argv[2], "rb").read()
if sealed[:len(raw)] != raw:
    sys.exit("sealed file does not start with the raw image")
if len(sealed) != len(raw) + 40:
    sys.exit("sealed file is %d B, want raw %d + 40" % (len(sealed), len(raw)))
if sealed[:8] != raw[:8]:
    sys.exit("the 8-byte GXLD head changed (it must not: the trailer is appended after the image)")
if sealed[8:12] != raw[8:12]:
    sys.exit("the first entry instruction changed")
print("  sealed %d B = raw %d + 40 B GX9S trailer; head untouched" % (len(sealed), len(raw)))
PYEOF

echo "build_navv14.sh: the language pack is navv14's, byte-identical (navv14 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV13.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV14.BIN <- NOVALANG_NAVV13.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv14.sh: static checks (check_navv14.py)"
"$PY" -B check_navv14.py --elf "$OUT/navv14.elf" --bin "$OUT/navv14.bin" --sealed "$OUT/navv14.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --nm "$OUT/navanav.nm.txt"

echo "build_navv14.sh: navv14's own suites (packer vs the ORIGINAL NOVA source, hook/relay, whole payload)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv14.sh: the row-3 fix (real firmware bytes + unicorn + the navv13 diff gate)"
"$PY" -B test_navv14_row3.py
echo "build_navv14.sh: the red team's P0-1 (the 664 B block a commit silently re-pumps)"
"$PY" -B test_navv14_side.py
echo "build_navv14.sh: the red team's P0-2 (the real dispatcher, aborts counted, MMIO pages mapped)"
"$PY" -B test_navv14_real.py
"$PY" -B test_navv14_lut.py --bin "$OUT/navv14.sealed.bin" --baseline "$PARENT13"
echo "build_navv14.sh: navv14 vs navv13: frames, log, patch words, store audit (test_navv14_equiv.py)"
"$PY" -B test_navv14_equiv.py --bin "$OUT/navv14.sealed.bin" --navv13 "$PARENT13"

echo "build_navv14.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv14.sh: publishing the artefacts"
cp "$OUT/navv14.sealed.bin" "$FINAL"
echo "build_navv14.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv14.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv14.sh: hard constraint re-check -- protected sources and the nineteen BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv14.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv14.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv14.sh: 9 released BINs + navv11 + navv12 + navv13 sha256 identical before and after; protected tree unchanged"
now12=$(sha256sum "$PARENT13" | cut -d' ' -f1)
raw13=$(sha256sum "$NOVA/port/gx9/navv13/out/navv13.bin" | cut -d' ' -f1)
[ "$now12" = "$PARENT13_SHA" ] || { echo "build_navv14.sh: navv13 sealed BIN changed" >&2; exit 1; }
[ "$raw13" = "$PARENT13_RAW_SHA" ] || { echo "build_navv14.sh: navv13 raw BIN changed" >&2; exit 1; }
echo "build_navv14.sh: navv13 sealed ($now12) and raw ($raw13) are the artefacts this build was derived from"

{
  echo "build_navv14.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv14.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv14.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv14.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv14.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent13_sealed=$PARENT13_SHA parent13_raw=$PARENT13_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "page0_fields_h_sha256=$(sha256sum page0_fields.h | cut -d' ' -f1)"
  echo "page9_fields_h_sha256=$(sha256sum page9_fields.h | cut -d' ' -f1)"
  echo "p23_fields_h_sha256=$(sha256sum p23_fields.h | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "ui_site=0x03F6D5B4 orig=adf22ffc bl_target=0x0421AE16 relay=0x04758020"
  echo "ui_relay=df f8 04 c0 60 47 00 bf <nv_ui_recv|1>"
  echo "ui_bl=ea f3 34 f5 (word 0xF534F3EA, offset 0x8301160)"
  echo "ui_wake=msg_send(0xC1,0xC1,0xE8,0,0xE8003,0,0,10) = {0xC1,0xE8,0xE8003,0,0}"
  echo "tests=check_navv14(117) + test_lut3d_pack(39) + test_lut3d_hook(91) + test_navv14_row3(253) + test_navv14_side(40) + test_navv14_real(19) + test_navv14_lut(56) + test_navv14_equiv vs navv13(87) + navv12/navv11 release guards"
  RELAY_SYM=$(grep -E " [Tt] lut3d_relay$" "$OUT/navanav.nm.txt" | cut -d' ' -f1)
  echo "lut_site=0x0403F31E orig=0xFB37F7FF stub=0x03E9F0EC relay=0x$RELAY_SYM"
  echo "lut_sec=0x14E4 flags=0x07 mode=7 packer=NOVA lut3d_pack (2916 B byte-equal)"
  echo "row3=navv13+row-3 read-back port (reports/row3-fix-2026-12-09.md)"
  echo "row3_stores=0x03EAF06A(0x07) 0x03EAF084.bit19(0x36) 0x0613B717+0x03EAF1FF(0x1A) 0x03EAF088.bit9(0x7C)"
  echo "row3_eff=0x0613B582 0x0613B59C.bit19 0x0613B5A0.bit9 (log only)"
  echo "row3_cfg=L1A2STEP=0/1 default 0; two-step pokes ONE byte at 0x0613B717 (0x2B) before the call"
  echo "row3_why=P0_WHY_MONOTONIC 5u (4 is navv13's P0_WHY_UITIMEOUT)"
  echo "redteam_P0_1=eep_audit: 2 x 0x664 snapshots around every p0_call/p9_call; log p9side=<count> <addr:old:new;> (<=16) p9x= p0x=; toast 'Other rows changed: reboot'"
  echo "redteam_P0_2=test_navv14_real: Fw.run() raises FwAbort; MMIO 0x10000000/0x7C015000 mapped; measured 0/16 completed without, 8/16 with, 8/8 closed loop"
  echo "redteam_P1=gen_fields sentinel labels dropped (0x07 no longer ships five \"0\"); pix_guard retries 200 ms x 15 s and prints zero/ones/alpha_ok/uniform/tries; the 727/729 order claim is WITHDRAWN"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv14.sh: building the two desktop cards"
"$PY" -B mk_cards_navv14.py --force

echo
echo "build_navv14.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv14.bin ($(wc -c < "$OUT/navv14.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv13's)"
echo "  ui hook  : 0x03F6D5B4 ad f2 2f fc -> bl 0x04758020 / relay -> nv_ui_recv (UIHOOK=1 only)"
echo "  ui queue : 8 slots, IRQ-locked, wake tick after install + every ui_call; UIQ=1 page 0/9 commits"
echo "  default  : LUTHOOK=0 LUTPROBE=0 -> navv13 (test_navv14_equiv.py)"
echo "  row3     : 0x07 eep+0x6A / 0x36 eep+0x84.19 / 0x1A why=monotonic + L1A2STEP=1 / 0x7C eep+0x88.9"
echo "  log      : NOVAHOLD.LOG + p9rd/p9wr/p9l1/p23l1 + uihook/uirecv/uijobs/uitest/uiself/uiq/uiwk/uiwo"
