#!/bin/sh
# build_navv17.sh -- one command for the GX9 navv17 payload:
#
#   navv17 = navv16 MINUS the crash fuse, PLUS a pure-RAM first-frame deadline.
#
# WHY THE FUSE IS CANCELLED (reports/navv17-decision.md)
#   This filesystem has no fsync and no rename, and fs_open(mode=1) truncates the whole file
#   (PAYLOAD-RULES 8, measured on the real camera).  navv15's 64 B counter could be destroyed by
#   ONE write the payload itself detected and refused (A3b/A3c).  navv16 fixed that direction and
#   introduced another: its append-only ledger is physically a truncate+rewrite, so a power cut
#   could drop the 0xFFFF RESET row, resurrect pre-reset failures and refuse a healthy card
#   (redteam-fuse2 H3e); its 128 B record reader also treated any short file as CORRUPT and threw
#   away a good first slot (H11).  A fourth "create-only ticket" design still needs directory
#   enumeration (the SDK has none), create-if-absent (it has none), sequence-aware OK markers and
#   generation cleanup (which needs deletes, i.e. the very operation the design forbids).  The
#   feature's only unique value is automating a recovery that is already one card operation:
#   delete/rename a:\GX9LDR.BIN (the flashed loader's fs_open fails -> stock path).  That is not
#   worth a new persistent failure surface on the one medium that cannot implement it.
#
# WHAT CHANGED IN navv17 (the rest is navv16/navv15/navv14)
#   1  No A:\\GX9BOOT.RUN, no A:\\GX9FAIL.LOG, no A:\\GX9FUSE.RESET.  FUSE= is still parsed so an
#      old card does not look unknown, but it is INERT: 1 only prints "fuse=retired" and no fuse
#      file is ever opened, read, written or removed.  Stale navv16 files are ignored.
#   2  SAFE (A:\\GX9SAFE.TXT -> refuse) and IDGATE (firmware/model/site identity) stay.  Both are
#      pure reads and cannot create the state they test.
#   3  FIRST_FRAME_DEADLINE_MS = 30000, pure RAM: if the first display callback arrives 30 s or
#      more after install(), restore the key/OSD/LUT/funnel sites and never take the screen over.
#      It is a late-frame guard, not a cross-boot fuse: nothing in RAM survives a reset or a hang.
#   4  Every other byte of behaviour is navv16's (which is navv14's plus SAFE/IDGATE).  With
#      FUSE=0 SAFE=0 IDGATE=0 the flight must be navv14's:
#      test_navv17_equiv.py compares the frozen framebuffer, the log (after cfg= normalisation),
#      the firmware patch words, the store audit and the card file set.
#
# SOURCE MAP
#   port/gx9/navv16/                    READ-ONLY INPUT: the parent's sources and BIN
#   everything except the files below   byte-identical copies from navv16
#   fuse.c / fuse.h                     DELETED; cardgate.c / cardgate.h replace only the SAFE read
#   navanav.c                           fuse gates/ARM/READY removed; read-only SAFE+IDGATE; the
#                                       RAM deadline; log has refuse= and late=1, no fuse state
#   plat_gx9.c                          p_file_read/p_file_write keep navv16's distinct error codes
#   check_navv17.py                     static checks: no fuse writer, no fuse path, order pins
#   navv17_harness.py                   the unicorn machine (FS + IO counters + torn-write helpers)
#   test_navv17_no_fuse.py              >=200 assertions: 20 damage shapes, power-cut matrix,
#                                       deadline, stale-fuse-files-are-inert, SAFE/IDGATE still work
#   test_navv17_equiv.py                navv17 vs navv14: all switches off = identical flight
#
# Baseline inputs: port/gx9/navv2..navv16, novahold, novanav, hookdraw and repo/ are
# manifest-gated: the build hashes them before it starts and again before it exits, and refuses
# to write on any change.  The 9 released BINs (navv2..navv10) plus navv11..navv16 are
# sha256-pinned before/after.
#
# Artefact: out/GX9LDR_NAVV17.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV17.BIN
# (navv16's pack = navv15's, byte-identical: navv17 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV17.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV17.BIN"
PARENT16="$NOVA/out/GX9LDR_NAVV16.BIN"
PARENT16_SHA=95ff1a5fb84fb7e99eafbf23bf403d3d5e16988e126b3e284a290be641c746f2
PARENT16_RAW_SHA=551de01d838a154ad48dee625ab654c067d7e0627f3ea9fcf48c535a39538b8a
# the released payloads navv17 must not touch: novahold/novanav, navv2..navv10, navv11..navv16
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $PARENT16"
# navv15's language pack, unchanged: navv17 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv17.sh: hard constraint -- navv2..navv15/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv17.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv17.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv17.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv17.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv17.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*|*NAVV14*|*NAVV15*|*NAVV16*)
    echo "build_navv17.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT16" ]; then echo "build_navv17.sh: missing parent artefact $PARENT16" >&2; exit 1; fi
now=$(sha256sum "$PARENT16" | cut -d' ' -f1)
if [ "$now" != "$PARENT16_SHA" ]; then
  echo "build_navv17.sh: $PARENT16 is not the navv15 this payload was derived from" >&2
  echo "build_navv17.sh:   want $PARENT16_SHA" >&2
  echo "build_navv17.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv17.sh: parent navv15 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv17.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv17.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv17.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv17.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv17.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv17.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv17.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv17.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv17.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv17.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv17"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv17.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv17.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv17.elf"
llvm-objcopy -O binary "$OUT/navv17.elf" "$OUT/navv17.raw.bin"
"$PY" -B - "$OUT/navv17.raw.bin" "$OUT/navv17.bin" <<'EOF'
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
echo "build_navv17.sh: image $(wc -c < "$OUT/navv17.bin" | tr -d ' ') B"
echo "build_navv17.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv17-b.elf"
llvm-objcopy -O binary "$OUT/navv17-b.elf" "$OUT/navv17-b.raw.bin"
"$PY" -B - "$OUT/navv17-b.raw.bin" "$OUT/navv17-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv17.bin" "$OUT/navv17-b.bin"
echo "build_navv17.sh: the two links are byte-identical ($(sha256sum "$OUT/navv17.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv17.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv17.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv17.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv17.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv17.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv17.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv17.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv17.bin" "$OUT/navv17.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv17.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv17.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv17.bin" "$OUT/navv17.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv17.sealed.bin" "$OUT/navv17.sealed-b.bin"
"$PY" -B - "$OUT/navv17.bin" "$OUT/navv17.sealed.bin" <<'PYEOF'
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

echo "build_navv17.sh: the language pack is navv15's, byte-identical (navv17 adds no pack entry)"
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
print("  NOVALANG_NAVV17.BIN <- NOVALANG_NAVV15.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv17.sh: static checks (check_navv17.py)"
"$PY" -B check_navv17.py --elf "$OUT/navv17.elf" --bin "$OUT/navv17.bin" --sealed "$OUT/navv17.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv17.sh: navv17's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv17.sh: the rebuilt fuse (dual slot / ledger / RESET / DRAW=0) + the seven exit paths"
"$PY" -B test_navv17_no_fuse.py --bin "$OUT/navv17.sealed.bin"
echo "build_navv17.sh: navv17 vs navv14 (all switches off): frames, log, patch words, store audit (test_navv17_equiv.py)"
"$PY" -B test_navv17_equiv.py --bin "$OUT/navv17.sealed.bin" --navv14 "$NOVA/out/GX9LDR_NAVV14.BIN"

echo "build_navv17.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv17.sh: publishing the artefacts"
cp "$OUT/navv17.sealed.bin" "$FINAL"
echo "build_navv17.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv17.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv17.sh: hard constraint re-check -- protected sources and the nineteen BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv17.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv17.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv17.sh: 9 released BINs + navv11..navv16 sha256 identical before and after; protected tree unchanged"
now16=$(sha256sum "$PARENT16" | cut -d' ' -f1)
raw16=$(sha256sum "$NOVA/port/gx9/navv16/out/navv16.bin" | cut -d' ' -f1)
[ "$now16" = "$PARENT16_SHA" ] || { echo "build_navv17.sh: navv16 sealed BIN changed" >&2; exit 1; }
[ "$raw16" = "$PARENT16_RAW_SHA" ] || { echo "build_navv17.sh: navv16 raw BIN changed" >&2; exit 1; }
echo "build_navv17.sh: parent navv16 sealed ($now16) and raw ($raw16) are the sources this build was derived from"

{
  echo "build_navv17.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv17.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv17.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv17.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv17.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent16_sealed=$PARENT16_SHA parent16_raw=$PARENT16_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=0 (RETIRED: 1 only logs fuse=retired, zero file I/O) SAFE=1 IDGATE=1 defaults; log refuse="
  echo "fuse=none: no persistent crash counter, no ledger, no RESET file; navv16 leftovers are ignored, never opened"
  echo "self_unload=FIRST_FRAME_DEADLINE_MS=30000 on the first display callback (pure RAM, no card I/O)"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=0x0480A442 404a70b5 / 0x041B5C2C fff790fa / 0x03F6D5B4 adf22ffc (only the ones installed)"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
echo "tests=check_navv17 + test_navv17_no_fuse + test_navv17_equiv + test_lut3d_pack + test_lut3d_hook + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv17.sh: building the two desktop cards (the fuse is cancelled, so no fuse-test card)"
"$PY" -B mk_cards_navv17.py --force

echo
echo "build_navv17.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv17.bin ($(wc -c < "$OUT/navv17.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv16's)"
echo "  gates    : FUSE retired; SAFE=1 IDGATE=1 by default; FUSE=0 SAFE=0 IDGATE=0 == navv14 (test_navv17_equiv.py)"
echo "  fuse     : REMOVED.  No persistent crash counter.  navv16 leftovers are ignored, never opened."
echo "  log      : refuse= (and fuse=retired when a card still says FUSE=1); no boot=/fail=/stage= state"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
