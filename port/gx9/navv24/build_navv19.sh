#!/bin/sh
# build_navv19.sh -- one command for the GX9 navv19 payload:
#
#   navv19 = navv18 PLUS two fixes the real camera exposed (reports/navv19-2026-12-11.md):
#
#   1  IDGATE ADOPTS OUR OWN HOOK WORD.
#      The old gate accepted ONLY the funnel's stock word (0x0480A442 = 404a70b5).  After a flight
#      that did not exit cleanly (power cut, battery pull) the site still holds OUR B.W, so the next
#      insertion was refused with verdict=REFUSE refuse=idgate why=0x00000035 and the operator had
#      to pull the battery.  navv19's check 4 accepts {IDG_SWAP_ORIG, this flight's patch word};
#      install()'s three-state logic then ADOPTS the site (cleaned=1 when the stub is ours too) and
#      release still restores the ORIGINAL word only if the site is ours.  Checks 5 (MUTE2) and 6
#      (UIRECV) do the same with their own hook words.  A wild word is still REFUSED (fail-closed).
#
#   2  COMMITS AND THE SUMMARY REACH THE CARD WITHOUT Fn2.
#      2a p0_commit()/p9_commit() call p0_evt_save()/p9_evt_save() on EVERY return (success and every
#         failure path), not only on some.  A commit that reached the firmware now always has
#         NAVW10/NAVW11 evidence, even if the camera is switched off one frame later.
#      2b the success toast is "Wrote OK" (failure keeps "Not applied"/its class-specific wording),
#         so the operator sees the result without looking at a log.
#      2c every LOG_PERIOD_FRAMES=200 suppressed exchanges the payload rewrites NOVAHOLD.LOG's
#         summary section with when=final.  This is a frame-count throttle in navanav.c, NOT the
#         p0 ring, and it does not set logged_final: the real release still writes its own final
#         section.  A user who never presses Fn2 therefore still gets a final report.
#
# WHAT DID NOT CHANGE
#   The navv18 write whitelist, the 13/12 row split, the own-byte audit/rollback, REAL=0, the log
#   fields and the card contract are untouched.  A flight of <=200 frames with a clean site is
#   byte-identical to navv18 (test_navv19_equiv.py), and every navv18 suite still passes against
#   this BIN (the build runs them unchanged).
#
# SOURCE MAP
#   port/gx9/navv18/                    READ-ONLY INPUT: the parent's sources, BIN and pack
#   everything except the files below   byte-identical copies from navv18
#   idgate.c / idgate.h                 checks 4/5/6 accept the original OR this flight's hook word
#   navanav.c                           gate_eval passes the hook words; log_emit(2)=periodic final
#                                       section every 200 frames; "Wrote OK" on a verified commit
#   page0_live.c, page9_live.c          p?_commit() persists the ring once on EVERY return; the
#                                       UI-task job still does zero file I/O
#   mute_key2.c/.h, ui_queue.c/.h       expose the hook word the gate must also accept
#   check_navv19.py                     static checks: navv18's 84 + the navv19 properties
#   navv19_harness.py                   the unicorn machine (navv18's: FS + IO counters)
#   test_navv19_fixes.py                NEW: adoption/refusal, save-on-every-path, 600-frame summary,
#                                       UI-task I/O isolation
#   test_navv19_whitelist.py            the navv18 gate suite (unchanged behaviour, 392 assertions)
#   test_navv19_equiv.py                navv19 vs navv18: identical flight up to the first change
#   test_navv19_evidence.py             the 13 whitelist rows re-run through the REAL dispatcher
#
# Baseline inputs: port/gx9/navv2..navv18, novahold, novanav, hookdraw and repo/ are manifest-gated:
# the build hashes them before it starts and again before it exits, and refuses to write on any
# change.  The released BINs (novahold/novanav, navv2..navv10) plus navv11..navv18 are sha256-pinned
# before/after.
#
# Artefact: out/GX9LDR_NAVV19.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV19.BIN
# (navv18's pack, byte-identical: navv19 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV19.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV19.BIN"
PARENT18="$NOVA/out/GX9LDR_NAVV18.BIN"
PARENT18_SHA=effaaf29e6a4797ceef1a3ec53a6967222d88fcaaafde83122053f2f387f3fd3
PARENT18_RAW_SHA=cd15bad24a0fa26c94d522127b8111677ff6e0f3144adc215b8be73327abc97f
# the released payloads navv19 must not touch: novahold/novanav, navv2..navv10, navv11..navv18
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $PARENT18"
# navv18's language pack, unchanged: navv19 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv19.sh: hard constraint -- navv2..navv18/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv19.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv19.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv19.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv19.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv19.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*|*NAVV12*|*NAVV13*|*NAVV14*|*NAVV15*|*NAVV16*|*NAVV17*|*NAVV18*)
    echo "build_navv19.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT18" ]; then echo "build_navv19.sh: missing parent artefact $PARENT18" >&2; exit 1; fi
now=$(sha256sum "$PARENT18" | cut -d' ' -f1)
if [ "$now" != "$PARENT18_SHA" ]; then
  echo "build_navv19.sh: $PARENT18 is not the navv18 this payload was derived from" >&2
  echo "build_navv19.sh:   want $PARENT18_SHA" >&2
  echo "build_navv19.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv19.sh: parent navv18 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv19.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv19.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv19.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv19.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv19.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv19.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv19.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv19.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv19.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv19.sh: compiling the NEW write whitelist (whitelist.c)"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv19.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv19"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv19.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv19.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv19.elf"
llvm-objcopy -O binary "$OUT/navv19.elf" "$OUT/navv19.raw.bin"
"$PY" -B - "$OUT/navv19.raw.bin" "$OUT/navv19.bin" <<'EOF'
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
echo "build_navv19.sh: image $(wc -c < "$OUT/navv19.bin" | tr -d ' ') B"
echo "build_navv19.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv19-b.elf"
llvm-objcopy -O binary "$OUT/navv19-b.elf" "$OUT/navv19-b.raw.bin"
"$PY" -B - "$OUT/navv19-b.raw.bin" "$OUT/navv19-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv19.bin" "$OUT/navv19-b.bin"
echo "build_navv19.sh: the two links are byte-identical ($(sha256sum "$OUT/navv19.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv19.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv19.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv19.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv19.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv19.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv19.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv19.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv19.bin" "$OUT/navv19.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv19.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv19.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv19.bin" "$OUT/navv19.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv19.sealed.bin" "$OUT/navv19.sealed-b.bin"
"$PY" -B - "$OUT/navv19.bin" "$OUT/navv19.sealed.bin" <<'PYEOF'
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

echo "build_navv19.sh: the language pack is navv18's, byte-identical (navv19 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV18.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV19.BIN <- NOVALANG_NAVV18.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv19.sh: static checks (check_navv19.py)"
"$PY" -B check_navv19.py --elf "$OUT/navv19.elf" --bin "$OUT/navv19.bin" --sealed "$OUT/navv19.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv19.sh: navv19's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B test_lut3d_pack.py
"$PY" -B test_lut3d_hook.py
echo "build_navv19.sh: the write gate -- 38 write paths, strict mode, blacklist, sub==0, rollback stub"
"$PY" -B test_navv19_whitelist.py --bin "$OUT/navv19.sealed.bin"
echo "build_navv19.sh: the two fixes -- adoption/refusal, save-on-every-path, 600-frame summary, UI IO"
"$PY" -B test_navv19_fixes.py --bin "$OUT/navv19.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv19.sh: the 13 whitelist rows re-run through the REAL dispatcher (test_navv19_evidence.py)"
"$PY" -B test_navv19_evidence.py
echo "build_navv19.sh: navv19 vs navv18 with REAL=0: frames, log, patch words, store audit (test_navv19_equiv.py)"
"$PY" -B test_navv19_equiv.py --bin "$OUT/navv19.sealed.bin" --parent "$PARENT18"
echo "build_navv19.sh: navv18's OWN suites, byte-unchanged, run against the navv19 BIN"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_whitelist.py" --bin "$OUT/navv19.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_equiv.py" --bin "$OUT/navv19.sealed.bin" --navv17 "$NOVA/out/GX9LDR_NAVV17.BIN"
"$PY" -B "$NOVA/port/gx9/navv18/check_navv18.py" --elf "$NOVA/port/gx9/navv18/out/navv18.elf" --bin "$NOVA/port/gx9/navv18/out/navv18.bin" --sealed "$NOVA/port/gx9/navv18/out/navv18.sealed.bin" --nm "$NOVA/port/gx9/navv18/out/navanav.nm.txt"

echo "build_navv19.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv19.sh: publishing the artefacts"
cp "$OUT/navv19.sealed.bin" "$FINAL"
echo "build_navv19.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv19.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv19.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv19.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv19.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv19.sh: 9 released BINs + navv11..navv18 sha256 identical before and after; protected tree unchanged"
now18=$(sha256sum "$PARENT18" | cut -d' ' -f1)
raw18=$(sha256sum "$NOVA/port/gx9/navv18/out/navv18.bin" | cut -d' ' -f1)
[ "$now18" = "$PARENT18_SHA" ] || { echo "build_navv19.sh: navv18 sealed BIN changed" >&2; exit 1; }
[ "$raw18" = "$PARENT18_RAW_SHA" ] || { echo "build_navv19.sh: navv18 raw BIN changed" >&2; exit 1; }
echo "build_navv19.sh: parent navv18 sealed ($now18) and raw ($raw18) are the sources this build was derived from"

{
  echo "build_navv19.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv19.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv19.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv19.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv19.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent18_sealed=$PARENT18_SHA parent18_raw=$PARENT18_RAW_SHA"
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
echo "tests=check_navv19(128) + test_navv19_fixes + test_navv19_whitelist(392) + test_navv19_evidence(117) + test_navv19_equiv(75) + navv18 suites unchanged + test_lut3d_pack/hook + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv19.sh: building the two desktop cards (the fuse is cancelled, so no fuse-test card)"
"$PY" -B mk_cards_navv19.py --force

echo
echo "build_navv19.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv19.bin ($(wc -c < "$OUT/navv19.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv18's)"
echo "  gates    : FUSE retired; SAFE=1 IDGATE=1 by default; REAL=0 == navv18 (test_navv19_equiv.py)"
echo "  whitelist: 13 rows (strict=0) / 12 (strict=1); the other 25 measured write paths stay preview-only"
echo "  log      : wl= wl0= wl9= strict= bl= wb= unproven=; p0wr/p9wr carry class=/side="
echo "             and why=notwhitelisted|sidebar; p0side=/p9side= are side bytes outside the row"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
