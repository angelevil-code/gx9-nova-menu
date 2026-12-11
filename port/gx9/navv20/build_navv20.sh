#!/bin/sh
# build_navv20.sh -- one command for the GX9 navv20 payload:
#
#   navv20 = navv19 PLUS "LUT apply is dispatched by the CALLER's LR", so the alternate fixed-image
#   path (playback / auto review preview) is never coloured by our real-time LUT:
#
#   1  TWO APPLY ENTRY BRANCHES, ONE RELAY.
#      out/gx9_dec/03_program.bin has exactly two callers of the LUT apply 0x0403E990:
#        0x0403F31E  bl  0x0403E990   dispatcher / live view   (LR at apply 0x0403F322)
#        0x0403F7B6  b.w 0x0403E990   alternate fixed image    (the caller's LR 0x0403E07A is
#                                     still live: 0x0403F71E does pop {r4,r5,r6,lr} then tail-calls)
#      navv13/navv19 patched only the first.  navv20 patches BOTH 4-byte branches to the same 8-byte
#      trampoline; the relay reads LR and:
#        LR & ~1 == 0x0403E07A  -> the FIXED-IMAGE path: reset the image's section to factory
#                                 (flags 0 / value 0 / mode 0), dcache_clean(sec, 0xC20), never write
#                                 sec+0x000 (the firmware already put unit 0/1 there), then apply.
#        anything else          -> the dispatcher path: write flags 0x07 / value 0 / mode 7 / nodes /
#                                 signature exactly as navv19 did, then apply.
#      apfix= counts the fixed-image resets; apbl= (== the existing lutr=) counts the dispatcher
#      writes.  With LUTPROBE=1 the relay also keeps the first eight DISTINCT apply LRs (lutlr=),
#      which is how the real camera can confirm the ratio of the two paths.
#
#   2  THE RELAY HAS NO STACK FRAME.
#      The apply hook's stack is tiny -- the third party froze their menu once by putting locals in
#      it.  lut_relay.S therefore: never touches SP, has no local variables, never writes r4-r11 or
#      LR, contains no `bl`/`blx` (the D-cache clean is an inlined DCCMVAC loop), and ends with a
#      `bx` tail call to apply so apply's own `pop {r4,pc}` returns exactly where the displaced
#      branch would have.  check_navv20.py and test_navv20_lutlr.py both re-derive this from the
#      linked bytes.
#
#   3  LUTPROBE=1 NOW INSTALLS THE HOOK IN OBSERVE-ONLY MODE.
#      navv13..navv19's LUTPROBE=1 only read the four known sections; it could not see an LR.  To
#      make the probe card (REAL=0 LUTHOOK=0 LUTPROBE=1) able to prove which apply path fires, a
#      LUTPROBE=1 flight now installs the same two sites but the relay writes NO section on either
#      path (lutobs=1).  LUTHOOK=0 LUTPROBE=0 is still completely inert: no install, no LUT log
#      fields, and a LUTHOOK=0/LUTPROBE=0 flight is byte-identical to navv19 (test_navv20_equiv.py).
#
# WHAT DID NOT CHANGE
#   navv19's adoption fixes, the write whitelist, the 13/12 row split, own-byte audit/rollback,
#   REAL=0, the log fields, the card contract and the menu/Looks API are untouched.  lut3d_lite.c/.h
#   (the packer, apply_packed, disable, signature) are byte-identical copies, and the menu still
#   writes the kind0/kind1 slot-0 sections through lut3d_menu_apply().
#
# SOURCE MAP
#   port/gx9/navv19/                    READ-ONLY INPUT: the parent's sources, BIN and pack
#   everything except the files below   byte-identical copies from navv19
#   lut_hook.h / lut_hook.c             two-site install/release, LR-dispatch state, apfix/LR getters
#   lut_relay.S                         NEW: the zero-stack relay (LR -> write or factory-reset)
#   navanav.c                           LUT install now runs for LUTHOOK OR LUTPROBE; log gains
#                                       apbl= apfix= lutobs= and (LUTPROBE) lutlrn=/lutlr=
#   check_navv20.py                     navv19's 128 static checks + the navv20 LUT properties
#   test_navv20_lutlr.py                NEW: real firmware bytes + unicorn, both LR paths, zero-stack
#                                       disassembly gates, apfix/LR-ring counters
#   test_navv20_equiv.py                NEW: LUTHOOK=0 LUTPROBE=0 vs navv19, byte for byte
#   mk_cards_navv20.py                  the two LUT cards, CFG-checked and booted
#
# Baseline inputs: port/gx9/navv2..navv19, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The released BINs (novahold/novanav, navv2..navv10) plus navv11..navv19 are sha256-pinned
# before/after.
#
# Artefact: out/GX9LDR_NAVV20.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV20.BIN
# (navv19's pack, byte-identical: navv20 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV20.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV20.BIN"
PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT19_RAW_SHA=fa844df3328ca2a857a26e12ac52dd455214b7d723955052c3ec1de808558411
# the released payloads navv20 must not touch: novahold/novanav, navv2..navv10, navv11..navv19
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN"
# navv19's language pack, unchanged: navv20 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv20.sh: hard constraint -- navv2..navv18/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv20.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv20.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv20.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv20.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv20.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*GX9LDR_NAVV2.BIN|*GX9LDR_NAVV3.BIN|*GX9LDR_NAVV4.BIN|*GX9LDR_NAVV5.BIN|*GX9LDR_NAVV6.BIN|*GX9LDR_NAVV7.BIN|*GX9LDR_NAVV8.BIN|*GX9LDR_NAVV9.BIN|*GX9LDR_NAVV10.BIN|*GX9LDR_NAVV11.BIN|*GX9LDR_NAVV12.BIN|*GX9LDR_NAVV13.BIN|*GX9LDR_NAVV14.BIN|*GX9LDR_NAVV15.BIN|*GX9LDR_NAVV16.BIN|*GX9LDR_NAVV17.BIN|*GX9LDR_NAVV18.BIN|*GX9LDR_NAVV19.BIN)
    echo "build_navv20.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT19" ]; then echo "build_navv20.sh: missing parent artefact $PARENT19" >&2; exit 1; fi
now=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now" != "$PARENT19_SHA" ]; then
  echo "build_navv20.sh: $PARENT19 is not the navv18 this payload was derived from" >&2
  echo "build_navv20.sh:   want $PARENT19_SHA" >&2
  echo "build_navv20.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv20.sh: parent navv18 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv20.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv20.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv20.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv20.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv20.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv20.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv20.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv20.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv20.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv20.sh: compiling the NEW write whitelist (whitelist.c)"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv20.sh: assembling the ZERO-STACK LUT relay (lut_relay.S) -- no push/sub sp/bl"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c lut_relay.S -o "$OUT/lut_relay.o"
echo "build_navv20.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv19"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv20.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv20.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv20.elf"
llvm-objcopy -O binary "$OUT/navv20.elf" "$OUT/navv20.raw.bin"
"$PY" -B - "$OUT/navv20.raw.bin" "$OUT/navv20.bin" <<'EOF'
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
echo "build_navv20.sh: image $(wc -c < "$OUT/navv20.bin" | tr -d ' ') B"
echo "build_navv20.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv20-b.elf"
llvm-objcopy -O binary "$OUT/navv20-b.elf" "$OUT/navv20-b.raw.bin"
"$PY" -B - "$OUT/navv20-b.raw.bin" "$OUT/navv20-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv20.bin" "$OUT/navv20-b.bin"
echo "build_navv20.sh: the two links are byte-identical ($(sha256sum "$OUT/navv20.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv20.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv20.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv20.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv20.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv20.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv20.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv20.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv20.bin" "$OUT/navv20.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv20.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv20.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv20.bin" "$OUT/navv19.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv20.sealed.bin" "$OUT/navv19.sealed-b.bin"
"$PY" -B - "$OUT/navv20.bin" "$OUT/navv20.sealed.bin" <<'PYEOF'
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

echo "build_navv20.sh: the language pack is navv18's, byte-identical (navv19 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV19.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV20.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv20.sh: static checks (check_navv20.py)"
"$PY" -B check_navv20.py --elf "$OUT/navv20.elf" --bin "$OUT/navv20.bin" --sealed "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv20.sh: navv20's LUT core (packer vs the ORIGINAL NOVA source) and the LR-dispatch suite"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_navv20_lutlr.py --elf "$OUT/navv20.elf" --nm "$OUT/navanav.nm.txt"
echo "build_navv20.sh: the REAL payload -- probe card (observe-only), engine card, inert card"
"$PY" -B test_navv20_probe.py --bin "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv20.sh: navv20 vs navv19 with LUTHOOK=0 LUTPROBE=0: frames, log, stores, patch words"
"$PY" -B test_navv20_equiv.py --bin "$OUT/navv20.sealed.bin" --parent "$PARENT19"
echo "build_navv20.sh: navv19's 921 assertions, files UNCHANGED, re-run against the navv20 BIN"
"$PY" -B "$NOVA/port/gx9/navv19/check_navv19.py" --elf "$OUT/navv20.elf" --bin "$OUT/navv20.bin" --sealed "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_whitelist.py" --bin "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_fixes.py" --bin "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_equiv.py" --bin "$OUT/navv20.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
echo "build_navv20.sh: navv18's OWN suites, byte-unchanged, run against the navv20 BIN"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_whitelist.py" --bin "$OUT/navv20.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_equiv.py" --bin "$OUT/navv20.sealed.bin" --navv17 "$NOVA/out/GX9LDR_NAVV17.BIN"
"$PY" -B "$NOVA/port/gx9/navv18/check_navv18.py" --elf "$NOVA/port/gx9/navv18/out/navv18.elf" --bin "$NOVA/port/gx9/navv18/out/navv18.bin" --sealed "$NOVA/port/gx9/navv18/out/navv18.sealed.bin" --nm "$NOVA/port/gx9/navv18/out/navanav.nm.txt"

echo "build_navv20.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv20.sh: publishing the artefacts"
cp "$OUT/navv20.sealed.bin" "$FINAL"
echo "build_navv20.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv20.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv20.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv20.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv20.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv20.sh: 9 released BINs + navv11..navv19 sha256 identical before and after; protected tree unchanged"
now18=$(sha256sum "$PARENT19" | cut -d' ' -f1)
raw18=$(sha256sum "$NOVA/port/gx9/navv19/out/navv19.bin" | cut -d' ' -f1)
[ "$now18" = "$PARENT19_SHA" ] || { echo "build_navv20.sh: navv19 sealed BIN changed" >&2; exit 1; }
[ "$raw18" = "$PARENT19_RAW_SHA" ] || { echo "build_navv20.sh: navv19 raw BIN changed" >&2; exit 1; }
echo "build_navv20.sh: parent navv19 sealed ($now18) and raw ($raw18) are the sources this build was derived from"

{
  echo "build_navv20.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv20.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv20.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv20.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv20.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19_sealed=$PARENT19_SHA parent19_raw=$PARENT19_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=0 (RETIRED) SAFE=1 IDGATE=1 defaults; log refuse= plus wl=/wl0=/wl9=/strict=/bl=/wb=/unproven="
  echo "whitelist=13 rows (WHITELIST_STRICT=0 default) / 12 (1); page0 6, page9 7/6; blacklist 3, waitbench 7, unproven 2"
  echo "write_gate=p0_commit/p9_commit refuse before G_BLOCK/ea_begin/p_call; open rows audit own bytes, roll back on side!=0"
  echo "persist=p0_commit/p9_commit call p0/p9_evt_save on EVERY return (success and failure); toast Wrote OK"
  echo "summary=NOVAHOLD.LOG rewritten with when=final every 200 frames (no Fn2 needed); UI-task path has zero file IO"
  echo "self_unload=FIRST_FRAME_DEADLINE_MS=30000 on the first display callback (pure RAM, no card I/O)"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=each site accepts its ORIGINAL or THIS flight's own hook word; a wild word still fails why=0x35"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
  echo "lut_sites=0x0403F31E bl 0x0403E990 + 0x0403F7B6 b.w 0x0403E990 -> one 8 B trampoline 0x03E9F0EC"
  echo "lut_lr=dispatcher LR 0x0403F322 -> flags 7/value 0/mode 7/nodes/sig; fixed image LR 0x0403E07A -> flags 0/value 0/mode 0 + dcache_clean(sec,0xC20), sec+0 never written"
  echo "lut_relay=zero stack, no locals, no bl (lut_relay.S); lutf=/lutr=/apbl=/apfix=; LUTPROBE adds lutlrn=/lutlr="
  echo "lut_probe=LUTPROBE=1 installs the observe-only relay (writes no section); LUTHOOK=0 LUTPROBE=0 is inert"
echo "tests=check_navv20 + test_navv20_lutlr + test_navv20_probe + test_navv20_equiv + navv19's 921 assertions (check 128 + fixes 209 + whitelist 392 + evidence 117 + equiv 75) on this BIN + navv18 suites unchanged + test_lut3d_pack + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv20.sh: building the two desktop cards (the fuse is cancelled, so no fuse-test card)"
"$PY" -B mk_cards_navv20.py --force

echo
echo "build_navv20.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv20.bin ($(wc -c < "$OUT/navv20.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  gates    : FUSE retired; SAFE=1 IDGATE=1 by default; REAL=0 == navv18 (navv19's suites);"
echo "             LUTHOOK=0 LUTPROBE=0 == navv19 (test_navv20_equiv.py)"
echo "  lut      : two apply branches -> one zero-stack relay; LR 0x0403E07A never gets mode 7"
echo "             log: lutf= lutr= apbl= apfix= lutobs=; LUTPROBE=1 adds lutlrn=/lutlr="
echo "  whitelist: 13 rows (strict=0) / 12 (strict=1); the other 25 measured write paths stay preview-only"
echo "  log      : wl= wl0= wl9= strict= bl= wb= unproven=; p0wr/p9wr carry class=/side="
echo "             and why=notwhitelisted|sidebar; p0side=/p9side= are side bytes outside the row"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
