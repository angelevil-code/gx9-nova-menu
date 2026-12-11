#!/bin/sh
# build_navv23.sh -- one command for the GX9 navv23 payload:
#
#   navv23 = navv19 PLUS the SUBMIT GUARD around every level-2 camera submit:
#   read-modify-write, mask diff, and a snapshot rollback when the diff leaves the row's mask.
#
# WHY (the measured problem)
#   reports/p0-rest-rows-2026-12-11.md: 13 of page 0's 14 un-opened rows change ANOTHER row's
#   declared field BEFORE the emulator aborts (0x0613B63D 00->01, 0x005B's field, is written by 12
#   of them).  The navv18 whitelist's answer was "close them all" -- safe, but it makes the rows
#   unmeasurable.  navv23 makes such a write detectable and reversible, so a row can be tried on
#   the real camera and the result read per row.
#
#   SUBMIT_GUARD=0 (the default) is navv19, byte for byte: no snapshot, no extra log field, no
#   store.  SUBMIT_GUARD=1 arms submit_guard.c around p0_call()/p9_call()'s level-2 dispatcher
#   call: snapshot the live regions -> G_BLOCK + p_call(0x04270043) -> snapshot again -> diff
#   against the row's mask (its own field address + bitfield) -> write the out-of-mask bytes back
#   from the snapshot -> snapshot a third time to PROVE the write-back -> log
#   `guard=ok|rollback|cap side=N rb=ok|fail` and up to 8 `addr:old:new` triples -> the page says
#   "Rolled back".  A commit that changes more than 64 bytes fails the cap and is rolled back too.
#
#   GUARD_MEASURE=1 (needs SUBMIT_GUARD=1, OFF by default) runs the per-row measurement: page 0's
#   26 closed rows + page 9's 15 closed rows are each given ONE guarded commit of a legal value and
#   then restored with the original value; one a:\NAVGUARD.LOG line per row plus a round line.
#   It really changes camera settings -- it is a bench card, never a default.
#
# WHAT DID NOT CHANGE
#   The navv19 suite, the 13/12 whitelist split, the navv14/18 own-byte audit, REAL=0, the log
#   fields and the card contract.  With SUBMIT_GUARD absent or 0 a flight is navv19's, byte for
#   byte (test_navv23_equiv.py), and navv19's own suites run against this BIN unchanged.
#
# SOURCE MAP
#   port/gx9/navv19/                    READ-ONLY INPUT: the parent's sources, BIN and pack
#   everything except the files below   byte-identical copies from navv19
#   submit_guard.c / submit_guard.h     NEW: the guard (regions, mask diff, snapshot rollback,
#                                       confirmation, measurement round, a:\NAVGUARD.LOG)
#   page0_live.c/.h page9_live.c/.h     p?_call() arms the guard around the L2 submit; p?_mask()
#                                       derives the mask from the COMPILED field table; ok=0
#                                       why=guard; the guard's address list gets its own log ring
#   navanav.c                           SUBMIT_GUARD / GUARD_WIN / GUARD_MEASURE CFG keys, the
#                                       REAL=1 guard census line (printed only when armed), the
#                                       measurement trigger at the 2nd suppressed exchange,
#                                       "Rolled back" / "Rollback failed" toasts
#   check_navv23.py                     static checks: inherited + the guard's own properties
#   navv23_harness.py                   the unicorn machine + the guard's fault injectors
#   test_navv23_guard.py                NEW: the guard's 7 required behaviours + the measure round
#   test_navv23_equiv.py                NEW: SUBMIT_GUARD=0 vs navv19, byte for byte
#
# Baseline inputs: port/gx9/navv2..navv19, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The released BINs (novahold/novanav, navv2..navv10) plus navv11..navv19 are sha256-pinned
# before/after.  navv20/21/22 are PARALLEL branches: this build neither reads nor pins them.
#
# Artefact: out/GX9LDR_NAVV23.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV23.BIN
# (navv19's pack, byte-identical: navv23 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV23.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV23.BIN"
PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT19_RAW_SHA=fa844df3328ca2a857a26e12ac52dd455214b7d723955052c3ec1de808558411
# everything released before this build: novahold/novanav, navv2..navv19 (navv20/21/22 excluded on
# purpose -- they are parallel branches and may be rebuilt by another agent while this runs)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $PARENT19"
# navv19's language pack, unchanged: navv23 adds no string to the catalogue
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

echo "build_navv23.sh: hard constraint -- navv2..navv19/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv23.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv23.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv23.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv23.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv23.sh: protected source tree matches the pre-work manifest"
# exact artefact names, not prefixes: *NAVV2* would also match NAVV23
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN)
    echo "build_navv23.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT19" ]; then echo "build_navv23.sh: missing parent artefact $PARENT19" >&2; exit 1; fi
now=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now" != "$PARENT19_SHA" ]; then
  echo "build_navv23.sh: $PARENT19 is not the navv19 this payload was derived from" >&2
  echo "build_navv23.sh:   want $PARENT19_SHA" >&2
  echo "build_navv23.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv23.sh: parent navv19 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv23.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv23.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv23.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv23.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv23.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv23.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv23.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv23.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv23.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv23.sh: compiling the NEW submit guard (submit_guard.c)"
clang $CF -fstack-usage -c submit_guard.c -o "$OUT/submit_guard.o"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv23.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv23.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

# The test-facing accessors: navv19 has the same need (ea_count is kept only because log_emit()
# calls it).  These are exports the suites read; -u keeps their sections through --gc-sections.
KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get"
echo "build_navv23.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv23.elf"
llvm-objcopy -O binary "$OUT/navv23.elf" "$OUT/navv23.raw.bin"
"$PY" -B - "$OUT/navv23.raw.bin" "$OUT/navv23.bin" <<'EOF'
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
echo "build_navv23.sh: image $(wc -c < "$OUT/navv23.bin" | tr -d ' ') B"
echo "build_navv23.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv23-b.elf"
llvm-objcopy -O binary "$OUT/navv23-b.elf" "$OUT/navv23-b.raw.bin"
"$PY" -B - "$OUT/navv23-b.raw.bin" "$OUT/navv23-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv23.bin" "$OUT/navv23-b.bin"
echo "build_navv23.sh: the two links are byte-identical ($(sha256sum "$OUT/navv23.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv23.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv23.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv23.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv23.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv23.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv23.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv23.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv23.bin" "$OUT/navv23.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv23.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv23.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv23.bin" "$OUT/navv23.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv23.sealed.bin" "$OUT/navv23.sealed-b.bin"
"$PY" -B - "$OUT/navv23.bin" "$OUT/navv23.sealed.bin" <<'PYEOF'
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

echo "build_navv23.sh: the language pack is navv19's, byte-identical (navv23 adds no pack entry)"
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
print("  NOVALANG_NAVV23.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv23.sh: static checks (check_navv23.py)"
"$PY" -B check_navv23.py --elf "$OUT/navv23.elf" --bin "$OUT/navv23.bin" --sealed "$OUT/navv23.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv23.sh: the guard suite -- 7 required behaviours + the measurement round"
"$PY" -B test_navv23_guard.py --bin "$OUT/navv23.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv23.sh: SUBMIT_GUARD=0 vs navv19, byte for byte"
"$PY" -B test_navv23_equiv.py --bin "$OUT/navv23.sealed.bin" --parent "$PARENT19" --nm "$OUT/navanav.nm.txt"
echo "build_navv23.sh: navv19's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B "$NOVA/port/gx9/navv19/test_lut3d_pack.py"
"$PY" -B "$NOVA/port/gx9/navv19/test_lut3d_hook.py"
echo "build_navv23.sh: the write gate -- 38 write paths, strict mode, blacklist, sub==0, rollback stub"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_whitelist.py" --bin "$OUT/navv23.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv23.sh: the parent's two fixes -- adoption/refusal, save-on-every-path, 600-frame summary"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_fixes.py" --bin "$OUT/navv23.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv23.sh: the 13 whitelist rows re-run through the REAL dispatcher (navv19's suite)"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_evidence.py"
echo "build_navv23.sh: navv19 vs navv18 with REAL=0 (the parent's own equivalence, unchanged)"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_equiv.py" --bin "$OUT/navv23.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
echo "build_navv23.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv23.sh: publishing the artefacts"
cp "$OUT/navv23.sealed.bin" "$FINAL"
echo "build_navv23.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv23.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv23.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv23.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv23.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv23.sh: released BINs (novahold/novanav, navv2..navv19) sha256 identical before and after; protected tree unchanged"
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
raw19=$(sha256sum "$NOVA/port/gx9/navv19/out/navv19.bin" | cut -d' ' -f1)
[ "$now19" = "$PARENT19_SHA" ] || { echo "build_navv23.sh: navv19 sealed BIN changed" >&2; exit 1; }
[ "$raw19" = "$PARENT19_RAW_SHA" ] || { echo "build_navv23.sh: navv19 raw BIN changed" >&2; exit 1; }
echo "build_navv23.sh: parent navv19 sealed ($now19) and raw ($raw19) are the sources this build was derived from"

{
  echo "build_navv23.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv23.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv23.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv23.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv23.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19_sealed=$PARENT19_SHA parent19_raw=$PARENT19_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=SAFE=1 IDGATE=1 defaults; write whitelist 13 rows (strict=0) / 12 (strict=1)"
  echo "submit_guard=SUBMIT_GUARD=0 default (navv19 byte for byte); GUARD_WIN=1 default; GUARD_MEASURE=0 default"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "guard_mask=from the compiled P0F[]/P9F[] rows (addr/width/bit), exported as sg_mask_of()"
  echo "guard_cap=64 changed bytes; rollback=snapshot bytes written back + third snapshot confirm (rb=ok|fail)"
  echo "guard_log=guard=ok|rollback|cap side=N rb=ok|fail on p0wr/p9wr; p0gd/p9gd carries <=8 addr:old:new"
  echo "guard_measure=a:\\\\NAVGUARD.LOG, one line per closed row + round=ok|residual line; off by default"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv23.sh: building the two desktop cards"
"$PY" -B mk_cards_navv23.py --force

echo
echo "build_navv23.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv23.bin ($(wc -c < "$OUT/navv23.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  guard    : SUBMIT_GUARD=0 == navv19 (test_navv23_equiv.py); =1 adds the mask diff + rollback"
echo "  measure  : GUARD_MEASURE=1 -> a:\\NAVGUARD.LOG (bench card only; it changes settings)"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
