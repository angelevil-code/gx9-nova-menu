#!/bin/sh
# build_navv24.sh -- one command for the GX9 navv24 payload:
#
#   navv24 = navv19 PLUS the RAM crash fuse (RAMFUSE=0/1, default 0).
#
# WHY THIS IS NOT ANOTHER FAT-FUSE ROUND
#   navv15 (64 B single slot), navv16 (dual slot + append-only ledger) and navv17 (cancelled) all
#   needed an atomic rewrite of a small file on a filesystem with no fsync and no rename, where
#   fs_open(mode=1) truncates the whole file.  Each design had a torn-write direction that could
#   lock the card permanently.  navv24 moves the state into loader_status (0x03E9F100), the 32 B
#   block the flashed loader stub already owns:
#
#       +0x10 user[0] = fail_count        +0x14 user[1] = boot_ok (0x4B4F564E "NVOK")
#
#   gate (before any hook): fail>=2 -> refuse `refuse=ramfuse fail=N`, install nothing;
#                           boot_ok!=MAGIC -> fail++; then claim (boot_ok=0, fail=<attempt>).
#   success (end of entry(), after the first frame): boot_ok=MAGIC, fail=0.
#   ZERO card I/O in the new path (a static check asserts source AND disassembly).
#
#   RAMFUSE=0 is the default and must be navv19's flight byte for byte: no read and no write of
#   user[], no new log field.  test_navv24_equiv.py proves it against out/GX9LDR_NAVV19.BIN.
#
# WHAT DID NOT CHANGE
#   Everything navv19 delivered -- the write whitelist, IDGATE adoption, save-on-every-return,
#   the periodic `when=final` summary, SAFE, REAL=0, the log fields and the card contract.  The
#   navv19 suites are run UNCHANGED against this BIN, and the navv18 suites after them.
#
# SOURCE MAP
#   port/gx9/navv19/                    READ-ONLY INPUT: the parent's sources, BIN and pack
#   everything except the files below   byte-identical copies from navv19
#   ramfuse.c / ramfuse.h               NEW: the RAM fuse (layout proof, gate, success marker)
#   navanav.c                           RAMFUSE key + gate (SAFE > IDGATE > RAMFUSE) + success
#                                       marker + log fields; RAMFUSE=0 changes nothing
#   check_navv24.py                     navv19's 128 static checks + the navv24 RAM-fuse checks
#   navv24_harness.py                   navv19's machine + loader_status save/restore (a "next boot")
#   test_navv24_ramfuse.py              NEW: the 7 delivery verifications, >= 200 assertions
#   test_navv24_equiv.py                NEW: RAMFUSE=0 vs navv19: identical flight
#   mk_cards_navv24.py                  the two desktop cards (RAMFUSE=1 REAL=1 / RAMFUSE=0)
#
# Baseline inputs: port/gx9/navv2..navv19, novahold, novanav, hookdraw, navprobe..navset and repo/
# are manifest-gated: the build hashes them before it starts and again before it exits, and refuses
# to write on any change.  The released BINs (novahold/novanav, navv2..navv10) plus navv11..navv19
# are sha256-pinned before/after.
#
# Artefact: out/GX9LDR_NAVV24.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV24.BIN
# (navv19's pack, byte-identical: navv24 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV24.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV24.BIN"
PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT19_RAW_SHA=fa844df3328ca2a857a26e12ac52dd455214b7d723955052c3ec1de808558411
# the released payloads navv24 must not touch: novahold/novanav, navv2..navv10, navv11..navv19
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $PARENT19"
# navv19's language pack, unchanged: navv24 adds no string to the catalogue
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

echo "build_navv24.sh: hard constraint -- navv2..navv19/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv24.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv24.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv24.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv24.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv24.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*|*NAVV14*|*NAVV15*|*NAVV16*|*NAVV17*|*NAVV18*|*NAVV19*|*NAVV20*|*NAVV21*|*NAVV22*|*NAVV23*)
    echo "build_navv24.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT19" ]; then echo "build_navv24.sh: missing parent artefact $PARENT19" >&2; exit 1; fi
now=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now" != "$PARENT19_SHA" ]; then
  echo "build_navv24.sh: $PARENT19 is not the navv19 this payload was derived from" >&2
  echo "build_navv24.sh:   want $PARENT19_SHA" >&2
  echo "build_navv24.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv24.sh: parent navv19 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv24.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv24.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv24.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv24.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv24.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv24.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv24.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv24.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv24.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv24.sh: compiling the write whitelist (whitelist.c)"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv24.sh: compiling the gates (cardgate.c / idgate.c) + the NEW RAM fuse (ramfuse.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
clang $CF -fstack-usage -c ramfuse.c -o "$OUT/ramfuse.o"
echo "build_navv24.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/ramfuse.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv24.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv24.elf"
llvm-objcopy -O binary "$OUT/navv24.elf" "$OUT/navv24.raw.bin"
"$PY" -B - "$OUT/navv24.raw.bin" "$OUT/navv24.bin" <<'EOF'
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
echo "build_navv24.sh: image $(wc -c < "$OUT/navv24.bin" | tr -d ' ') B"
echo "build_navv24.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv24-b.elf"
llvm-objcopy -O binary "$OUT/navv24-b.elf" "$OUT/navv24-b.raw.bin"
"$PY" -B - "$OUT/navv24-b.raw.bin" "$OUT/navv24-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv24.bin" "$OUT/navv24-b.bin"
echo "build_navv24.sh: the two links are byte-identical ($(sha256sum "$OUT/navv24.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv24.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv24.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv24.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv24.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv24.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv24.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv24.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv24.bin" "$OUT/navv24.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv24.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv24.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv24.bin" "$OUT/navv24.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv24.sealed.bin" "$OUT/navv24.sealed-b.bin"
"$PY" -B - "$OUT/navv24.bin" "$OUT/navv24.sealed.bin" <<'PYEOF'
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

echo "build_navv24.sh: the language pack is navv19's, byte-identical (navv24 adds no pack entry)"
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
print("  NOVALANG_NAVV24.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv24.sh: static checks (check_navv24.py)"
"$PY" -B check_navv24.py --elf "$OUT/navv24.elf" --bin "$OUT/navv24.bin" --sealed "$OUT/navv24.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv24.sh: navv24's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv24.sh: navv19's suites, byte-unchanged, run against the navv24 BIN"
"$PY" -B test_navv19_whitelist.py --bin "$OUT/navv24.sealed.bin"
"$PY" -B test_navv19_fixes.py --bin "$OUT/navv24.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B test_navv19_evidence.py
"$PY" -B test_navv19_equiv.py --bin "$OUT/navv24.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
echo "build_navv24.sh: the NEW RAM-fuse suite -- the 7 delivery verifications (>= 200 assertions)"
"$PY" -B test_navv24_ramfuse.py --bin "$OUT/navv24.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV19.BIN" --nm "$OUT/navanav.nm.txt"
echo "build_navv24.sh: RAMFUSE=0 vs navv19: the same flight, byte for byte"
"$PY" -B test_navv24_equiv.py --bin "$OUT/navv24.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV19.BIN"
echo "build_navv24.sh: navv18's OWN suites, byte-unchanged, run against the navv24 BIN"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_whitelist.py" --bin "$OUT/navv24.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv18/check_navv18.py" --elf "$NOVA/port/gx9/navv18/out/navv18.elf" --bin "$NOVA/port/gx9/navv18/out/navv18.bin" --sealed "$NOVA/port/gx9/navv18/out/navv18.sealed.bin" --nm "$NOVA/port/gx9/navv18/out/navanav.nm.txt"

echo "build_navv24.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv24.sh: publishing the artefacts"
cp "$OUT/navv24.sealed.bin" "$FINAL"
echo "build_navv24.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv24.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv24.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv24.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv24.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv24.sh: 9 released BINs + navv11..navv19 sha256 identical before and after; protected tree unchanged"
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
raw19=$(sha256sum "$NOVA/port/gx9/navv19/out/navv19.bin" | cut -d' ' -f1)
[ "$now19" = "$PARENT19_SHA" ] || { echo "build_navv24.sh: navv19 sealed BIN changed" >&2; exit 1; }
[ "$raw19" = "$PARENT19_RAW_SHA" ] || { echo "build_navv24.sh: navv19 raw BIN changed" >&2; exit 1; }
echo "build_navv24.sh: parent navv19 sealed ($now19) and raw ($raw19) are the sources this build was derived from"

{
  echo "build_navv24.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv24.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv24.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv24.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv24.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19_sealed=$PARENT19_SHA parent19_raw=$PARENT19_RAW_SHA"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=0 (RETIRED) SAFE=1 IDGATE=1 RAMFUSE=0 defaults; priority SAFE > IDGATE > RAMFUSE"
  echo "ramfuse=loader_status.user[0]@0x03E9F110 fail_count / user[1]@0x03E9F114 boot_ok=0x4B4F564E"
  echo "ramfuse_limit=2 (attempt 1, attempt 2, the third insertion installs nothing); success writes boot_ok + fail=0"
  echo "ramfuse_io=zero card I/O (source + disassembly asserted); state is RAM only, wiped by the boot image reload"
  echo "whitelist=13 rows (WHITELIST_STRICT=0 default) / 12 (1); inherited from navv19 unchanged"
  echo "persist=p0_commit/p9_commit call p0/p9_evt_save on EVERY return; summary when=final every 200 frames"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test) -- checked BEFORE RAMFUSE"
  echo "idgate=navv19's checks (fwver / DC-GX9 / sites accept original or this flight's own hook word)"
  echo "tests=check_navv24 + test_navv24_ramfuse + test_navv24_equiv + navv19 suites unchanged + navv18 suites + guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv24.sh: building the two desktop cards (RAMFUSE=1 REAL=1 and RAMFUSE=0 control)"
"$PY" -B mk_cards_navv24.py --force

echo
echo "build_navv24.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv24.bin ($(wc -c < "$OUT/navv24.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  fuse     : RAMFUSE=0 default == navv19 (test_navv24_equiv.py); 1 = loader_status.user[] only"
echo "  recovery : a successful flight writes boot_ok; a battery pull zeroes the block (kept= tells you)"
