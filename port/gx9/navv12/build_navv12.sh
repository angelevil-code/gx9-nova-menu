#!/bin/sh
# build_navv12.sh -- one command for the GX9 navv12 payload: navv11 + the camera UI task's job queue.
#
#   sh port/gx9/navv12/build_navv12.sh
#
# navv12 = navv11 + ONE transport: the camera's own UI task runs the level-2 commit when the card
# asks it to (upstream NOVA native.c's ui_call/nv_ui_recv/ui_wait/ui_wake shape), instead of the
# payload calling 0x04270043 from the card-mount/swap-hook context.  Everything is behind three CFG
# keys that ALL DEFAULT TO 0; with them 0 the flight is navv11 byte for byte:
#
#   UIHOOK=0/1  install the UI task's msg_recv hook: site 0x03F6D5B4 (`ad f2 2f fc`, `bl
#               0x0421AE16`) -> `bl 0x04758020` -> 12-byte relay -> nv_ui_recv.  The original bytes
#               are hard-verified first, the patch is published through the navv7 SMP door
#               (IRQ_LOCK + DCCMVAC + ICIALLUIS/BPIALLIS) and read back; release restores them the
#               same way.  A refusal is logged, never fatal.
#   UIQ=0/1     page 0 / page 9 level-2 commits become ui_call(p0_job/p9_job) + ui_wait(1500 ms);
#               the job does the G_BLOCK save/call/restore and the read-back IN THE UI TASK, keeps
#               the log in RAM, and the producer writes a:\NAVW10.LOG / a:\NAW11.LOG after the wait.
#               UIQ=1 needs a live UIHOOK; otherwise it falls back to navv11's direct call.
#   UITEST=0/1  queue ONE no-op job and wait 300 ms (the card log then says uitest=1 uiself=1).
#
# WHAT IS NAVV12 WHAT IS NAVV11
#   port/gx9/navv11/                    READ-ONLY INPUT: sources, tests, the published BIN
#   everything except the files below   byte-identical copies from navv11 (sha-pinned by
#                                       check_navv12.py where a copy must not drift)
#   ui_queue.c / ui_queue.h             NEW: the queue, nv_ui_recv, the relay, ui_wake, UITEST
#   page0_live.c/h, page9_live.c/h      navv11's + the UIQ split (core / job / wrapper).  UIQ=0
#                                       runs the core with save=1 exactly as navv11 did.
#   navanav.c                           navv11's + cfg UIHOOK/UIQ/UITEST, the install call after the
#                                       display hook is armed, ui_release() in unhook(), the new log
#                                       line (only when a UI key is on)
#   gen_fields.py                       navv11's generator, path text updated; same three headers
#   check_navv12.py, navv12_harness.py, NEW: the static checker and the unicorn machine
#   test_navv12_*.py, mk_cards_navv12.py
#
# Baseline inputs: port/gx9/navv11/ (sources + published BIN), navv2..navv10, novahold, novanav,
# hookdraw and repo/ are manifest-gated: the build hashes them before it starts and again before it
# exits, and refuses to write on any change.  The 9 released BINs (navv2..navv10) and navv11 are
# sha256-pinned before and after.
#
# Artefact: out/GX9LDR_NAVV12.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV12.BIN
# (navv11's pack, byte-identical: navv12 adds no string to the catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV12.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV12.BIN"
PARENT11="$NOVA/out/GX9LDR_NAVV11.BIN"
PARENT11_SHA=08d1b7c090d886126bf7dc2cb945b4dfedab258e526db5002ec10ad940e6847a
PARENT11_RAW_SHA=7782e08a7284b6fd6d0f72bd5004b1812f0fcfa1d31153098d04a9a17051cafe
# the nine released payloads navv12 must not touch (navv2..navv10) + navv11 (its parent)
GUARD_BINS="$NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $PARENT11"
# navv11's language pack, unchanged: navv12 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv12.sh: hard constraint -- navv2..navv11/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv12.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv12.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv12.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv12.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv12.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*|*NAVV9*|*NAVV10*|*NAVV11*)
    echo "build_navv12.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT11" ]; then echo "build_navv12.sh: missing parent artefact $PARENT11" >&2; exit 1; fi
now=$(sha256sum "$PARENT11" | cut -d' ' -f1)
if [ "$now" != "$PARENT11_SHA" ]; then
  echo "build_navv12.sh: $PARENT11 is not the navv11 this payload was derived from" >&2
  echo "build_navv12.sh:   want $PARENT11_SHA" >&2
  echo "build_navv12.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv12.sh: parent navv11 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv12.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv12.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv12.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv12.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv12.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv12.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv12.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv12.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv12.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv12.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv12.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv12.elf"
llvm-objcopy -O binary "$OUT/navv12.elf" "$OUT/navv12.raw.bin"
"$PY" -B - "$OUT/navv12.raw.bin" "$OUT/navv12.bin" <<'EOF'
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
echo "build_navv12.sh: image $(wc -c < "$OUT/navv12.bin" | tr -d ' ') B"
echo "build_navv12.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv12-b.elf"
llvm-objcopy -O binary "$OUT/navv12-b.elf" "$OUT/navv12-b.raw.bin"
"$PY" -B - "$OUT/navv12-b.raw.bin" "$OUT/navv12-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv12.bin" "$OUT/navv12-b.bin"
echo "build_navv12.sh: the two links are byte-identical ($(sha256sum "$OUT/navv12.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv12.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv12.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv12.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv12.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv12.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv12.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv12.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv12.bin" "$OUT/navv12.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv12.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv12.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv12.bin" "$OUT/navv12.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv12.sealed.bin" "$OUT/navv12.sealed-b.bin"
"$PY" -B - "$OUT/navv12.bin" "$OUT/navv12.sealed.bin" <<'PYEOF'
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

echo "build_navv12.sh: the language pack is navv11's, byte-identical (navv12 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV11.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV12.BIN <- NOVALANG_NAVV11.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv12.sh: static checks (check_navv12.py)"
"$PY" -B check_navv12.py --elf "$OUT/navv12.elf" --bin "$OUT/navv12.bin" --sealed "$OUT/navv12.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --json9 "$NOVA/out/page-map-others/items.json" --hdr0 page0_fields.h --hdr9 page9_fields.h --hdr23 p23_fields.h

echo "build_navv12.sh: navv12's own suites"
"$PY" -B test_navv12_equiv.py --bin "$OUT/navv12.bin" --navv11 "$PARENT11"
"$PY" -B test_navv12_uiq.py --bin "$OUT/navv12.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv12.sh: the parent's release guard still passes (navv11 and below untouched)"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv12.sh: publishing the artefacts"
cp "$OUT/navv12.sealed.bin" "$FINAL"
echo "build_navv12.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv12.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B test_navv12_guard.py

echo "build_navv12.sh: hard constraint re-check -- protected sources and the ten BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv12.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv12.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv12.sh: 9 released BINs + navv11 sha256 identical before and after; protected tree unchanged"
now11=$(sha256sum "$PARENT11" | cut -d' ' -f1)
raw11=$(sha256sum "$NOVA/port/gx9/navv11/out/navv11.bin" | cut -d' ' -f1)
[ "$now11" = "$PARENT11_SHA" ] || { echo "build_navv12.sh: navv11 sealed BIN changed" >&2; exit 1; }
[ "$raw11" = "$PARENT11_RAW_SHA" ] || { echo "build_navv12.sh: navv11 raw BIN changed" >&2; exit 1; }
echo "build_navv12.sh: navv11 sealed ($now11) and raw ($raw11) are the artefacts this build was derived from"

{
  echo "build_navv12.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv12.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv12.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv12.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv12.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent11_sealed=$PARENT11_SHA parent11_raw=$PARENT11_RAW_SHA"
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
  echo "ui_wake=msg_send(0xC1,0xC1,0xE8,0,0xE8004,0,0,10) = {0xC1,0xE8,0xE8004,0,0}"
  echo "tests=check_navv12 + equiv(UIQ=0 vs navv11) + uiq(unicorn) + guard + navv11's release guard"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo
echo "build_navv12.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv12.bin ($(wc -c < "$OUT/navv12.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv11's)"
echo "  ui hook  : 0x03F6D5B4 ad f2 2f fc -> bl 0x04758020 / relay -> nv_ui_recv (UIHOOK=1 only)"
echo "  ui queue : 8 slots, IRQ-locked, wake tick after install + every ui_call; UIQ=1 page 0/9 commits"
echo "  default  : UIHOOK=0 UIQ=0 UITEST=0 -> navv11 byte for byte (test_navv12_equiv.py)"
echo "  log      : NOVAHOLD.LOG + p9rd/p9wr/p9l1/p23l1 + uihook/uirecv/uijobs/uitest/uiself/uiq/uiwk/uiwo"
