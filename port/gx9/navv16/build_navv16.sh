#!/bin/sh
# build_navv16.sh -- one command for the GX9 navv16 payload:
#
#   navv16 = navv15 + the fuse REBUILT after reports/redteam-fuse-2026-12-09.md.
#
# WHY A NEW VERSION AND NOT A PATCH OF navv15
#   The red team proved that navv15's single-copy, truncate-written 64 B counter can turn ONE I/O
#   accident (including a write the payload itself detected and refused) into a PERMANENT refusal:
#   A3b/A3c.  navv16 changes the persistent format and the write protocol; keeping the old file
#   reader as the only path would preserve the defect.  navv15 and everything below stay untouched.
#
# WHAT CHANGED IN THE FUSE (navv16; the rest is navv15, byte for byte)
#   1  A:\\GX9BOOT.RUN is 128 B = two 64 B slots (A/B).  A commit writes the INACTIVE slot with the
#      active slot copied through, then reads the whole 128 B back; p_file_write() now folds
#      fs_close()'s return code into its verdict (A8).  A torn slot is outvoted by the other one.
#   2  A:\GX9FAIL.LOG is an append-only 16 B-row ledger.  A flight that armed and never reached
#      READY is charged once per ARMED seq (idempotent), and the decision is
#      max(record.fail + ARMED, ledger failures since the last RESET row).  An append that does not
#      read back counts NOTHING and installs nothing (fail-safe to "no hooks", never "refuse").
#   3  A:\GX9FUSE.RESET is the explicit recovery: both slots become a fresh record, a 0xFFFF row is
#      appended, and the file is renamed to A:\GX9FUSE.RESET.DONE (copy + remove; no fs_rename).
#      Every fuse refusal logs "refuse=fuse reset=put GX9FUSE.RESET on card".
#   4  Both slots unusable = CORRUPT: no hooks for THIS flight, the record is reset immediately and
#      the next flight installs normally.  Never fail=3, never a permanent marker.
#   5  DRAW=0 (a legal configuration with no observable first frame) SKIPS the fuse entirely:
#      fuse=skipped why=nodraw, no read, no write, no self-lock (red team #4).
#   6  FUSE=0 never opens, reads or writes any fuse file (red team #10 stays a deliberate escape).
#   7  ARMED is committed before install(); READY after the first composed frame; a failed ARMED
#      commit installs nothing (refuse=fuse why=0x3a) and is NOT charged as a crash (design E).
#
# EVERYTHING ELSE IS NAVV15.  With FUSE=0 SAFE=0 IDGATE=0 the flight must be navv14/navv15's:
# test_navv16_equiv.py boots navv16 and navv14 with the same CFG and compares the frozen framebuffer,
# the log (after the documented cfg= normalisation), the firmware patch words, the store audit and
# the card file set.
#
# SOURCE MAP
#   port/gx9/navv15/                    READ-ONLY INPUT: the parent's sources and published BIN
#   everything except the files below   byte-identical copies from navv15
#   fuse.c / fuse.h                     REWRITTEN: dual-slot record + failure ledger + RESET file
#   plat_gx9.c                          p_file_read/p_file_write return distinct negative codes and
#                                       include fs_close()'s verdict
#   navanav.c                           navv15's gates + DRAW=0 skip, no terminal-marker writes,
#                                       fuse sub-codes 0x37..0x3b, fslot=/flog=/fcorrupt=, the reset
#                                       instruction line, READY only after a real composed frame
#   check_navv16.py                     binary/source pins for the new layout and order
#   navv16_harness.py                   the unicorn machine (dual-slot format, ledger, RESET file)
#   test_navv16_fuse.py                 the six fuse sections + the seven exit paths, >=260 assertions
#   test_navv16_equiv.py                navv16 vs navv14: all switches off = byte-identical flight
#
# Baseline inputs: port/gx9/navv2..navv15, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The 9 released BINs (navv2..navv10) plus navv11..navv15 are sha256-pinned before/after.
#
# Artefact: out/GX9LDR_NAVV16.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV16.BIN
# (navv15's pack, byte-identical: navv16 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV16.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV16.BIN"
PARENT15="$NOVA/out/GX9LDR_NAVV15.BIN"
PARENT15_SHA=ce62262042a80a2b5c46aa5fe79233964223c228885755a2660edc644e8a31bf
PARENT15_RAW_SHA=410f3289366566e85db14927f426dcce91d30be3a14d43d349f749948c078187
# the nine released payloads navv16 must not touch (navv2..navv10) + navv11 + navv12 + navv13 + navv14 + navv15
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $PARENT15"
# navv15's language pack, unchanged: navv16 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv16.sh: hard constraint -- navv2..navv15/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv16.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv16.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv16.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv16.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv16.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*|*NAVV14*|*NAVV15*)
    echo "build_navv16.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT15" ]; then echo "build_navv16.sh: missing parent artefact $PARENT15" >&2; exit 1; fi
now=$(sha256sum "$PARENT15" | cut -d' ' -f1)
if [ "$now" != "$PARENT15_SHA" ]; then
  echo "build_navv16.sh: $PARENT15 is not the navv15 this payload was derived from" >&2
  echo "build_navv16.sh:   want $PARENT15_SHA" >&2
  echo "build_navv16.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv16.sh: parent navv15 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv16.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv16.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv16.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv16.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv16.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv16.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv16.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv16.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv16.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv16.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv16"
clang $CF -fstack-usage -c fuse.c -o "$OUT/fuse.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv16.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/fuse.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv16.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv16.elf"
llvm-objcopy -O binary "$OUT/navv16.elf" "$OUT/navv16.raw.bin"
"$PY" -B - "$OUT/navv16.raw.bin" "$OUT/navv16.bin" <<'EOF'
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
echo "build_navv16.sh: image $(wc -c < "$OUT/navv16.bin" | tr -d ' ') B"
echo "build_navv16.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv16-b.elf"
llvm-objcopy -O binary "$OUT/navv16-b.elf" "$OUT/navv16-b.raw.bin"
"$PY" -B - "$OUT/navv16-b.raw.bin" "$OUT/navv16-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv16.bin" "$OUT/navv16-b.bin"
echo "build_navv16.sh: the two links are byte-identical ($(sha256sum "$OUT/navv16.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv16.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv16.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv16.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv16.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv16.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv16.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv16.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv16.bin" "$OUT/navv16.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv16.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv16.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv16.bin" "$OUT/navv16.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv16.sealed.bin" "$OUT/navv16.sealed-b.bin"
"$PY" -B - "$OUT/navv16.bin" "$OUT/navv16.sealed.bin" <<'PYEOF'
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

echo "build_navv16.sh: the language pack is navv15's, byte-identical (navv16 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV14.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV16.BIN <- NOVALANG_NAVV15.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv16.sh: static checks (check_navv16.py)"
"$PY" -B check_navv16.py --elf "$OUT/navv16.elf" --bin "$OUT/navv16.bin" --sealed "$OUT/navv16.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --nm "$OUT/navanav.nm.txt"

echo "build_navv16.sh: navv16's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv16.sh: the rebuilt fuse (dual slot / ledger / RESET / DRAW=0) + the seven exit paths"
"$PY" -B test_navv16_fuse.py --bin "$OUT/navv16.sealed.bin"
echo "build_navv16.sh: navv16 vs navv14 (all switches off): frames, log, patch words, store audit (test_navv16_equiv.py)"
"$PY" -B test_navv16_equiv.py --bin "$OUT/navv16.sealed.bin" --navv14 "$NOVA/out/GX9LDR_NAVV14.BIN"

echo "build_navv16.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv16.sh: publishing the artefacts"
cp "$OUT/navv16.sealed.bin" "$FINAL"
echo "build_navv16.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv16.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv16.sh: hard constraint re-check -- protected sources and the nineteen BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv16.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv16.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv16.sh: 9 released BINs + navv11..navv15 sha256 identical before and after; protected tree unchanged"
now14=$(sha256sum "$PARENT15" | cut -d' ' -f1)
raw14=$(sha256sum "$NOVA/port/gx9/navv15/out/navv15.bin" | cut -d' ' -f1)
[ "$now14" = "$PARENT15_SHA" ] || { echo "build_navv16.sh: navv15 sealed BIN changed" >&2; exit 1; }
[ "$raw14" = "$PARENT15_RAW_SHA" ] || { echo "build_navv16.sh: navv15 raw BIN changed" >&2; exit 1; }
echo "build_navv16.sh: navv15 sealed ($now14) and raw ($raw14) are the artefacts this build was derived from"

{
  echo "build_navv16.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv16.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv16.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv16.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv16.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent15_sealed=$PARENT15_SHA parent15_raw=$PARENT15_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=1 SAFE=1 IDGATE=1 defaults; log fuse= boot= fail= stage= fslot= flog= refuse= (fuse=skipped why=nodraw when DRAW=0)"
  echo "fuse_file=a:\\GX9BOOT.RUN 128 B = 2 x 64 B slots magic GX9F ver 2 crc32 over +0x00..+0x0f; inactive-slot commit + 128 B read-back"
  echo "fuse_stages=0 none 1 ARMED 2 READY 3 REFUSED 4 SAFE ; fail limit 3 (refusals write no terminal stage)"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=0x0480A442 404a70b5 / 0x041B5C2C fff790fa / 0x03F6D5B4 adf22ffc (only the ones installed)"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
  echo "fuse_log=a:\\GX9FAIL.LOG 16 B rows (code 0x0001 armed-not-ready / 0xFFFF reset); a:\\GX9FUSE.RESET is the recovery"
echo "tests=check_navv16 + test_navv16_fuse + test_navv16_equiv + test_lut3d_pack + test_lut3d_hook + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv16.sh: building the three desktop cards"
"$PY" -B mk_cards_navv16.py --force

echo
echo "build_navv16.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv16.bin ($(wc -c < "$OUT/navv16.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv15's)"
echo "  gates    : FUSE=1 SAFE=1 IDGATE=1 by default; FUSE=0 SAFE=0 IDGATE=0 == navv14 (test_navv16_equiv.py)"
echo "  fuse     : a:\\GX9BOOT.RUN 128 B = 2 x 64 B slots; ARMED before install(), READY after the first composed frame"
echo "  log      : fuse= boot= fail= stage= fslot= flog= refuse= (printed only when a gate switch is on)"
echo "  recovery : put a:\\GX9FUSE.RESET on the card (no reader needed); log line: refuse=fuse reset=put GX9FUSE.RESET on card"
