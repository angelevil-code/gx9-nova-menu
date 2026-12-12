#!/bin/sh
# build_navv33.sh -- ONE command for the GX9 MERGED payload:
#
#   navv33 = navv32 (LUTSLOT: one card, several LUT files, switched live)
#          + navv31 (the Fn2 rebuild: the PRESS is the event, the pixel verdict is recorded and
#            not obeyed, both scan-out buffers are painted, and the flight leaves a beacon)
#
# WHY THIS VERSION EXISTS
#   navv31 and navv32 were built on two branches of navv28 by two agents.  navv32 has the slots and
#   navv31 has the working Fn2; a card cannot have had both.  navv33 is navv32's tree with
#   navv31's navanav.c changes MERGED in -- one source file, five hunks, three of them textual
#   (the Looks-page sync is the real conflict, see below).  Nothing in port/gx9/navv31 or
#   port/gx9/navv32 is written: the build hashes BOTH sibling trees and BOTH released BINs before
#   and after and refuses to publish on any change.
#
# WHAT THE MERGE HAD TO RECONCILE
#   navv32 made the Looks page four rows (On/Off, select, strength, SLOT) and synced rows 0/1 from
#   the engine's menu state only on a slot card.  navv31 made rows 0/1 follow the SECTION
#   unconditionally, because an AWAY card arms the LUT at install behind the page model's back --
#   that is what stopped "change the strength" from switching the look OFF.  The merged rule is:
#   rows 0/1 read the section ONLY when the payload itself could have written it (a slot card, or
#   an AWAY flight whose install arm landed); row 3 stays navv32's slot row.  A flight that can
#   have done neither keeps navv32's exact page, which is what the AWAY=0 byte-for-byte comparison
#   with the released navv32 needs.
#
# TWO REAL PARENTS
#   test_navv33_equiv.py  AWAY=0            == out/GX9LDR_NAVV32.BIN, byte for byte (265 checks)
#   test_navv33_vs31.py   AWAY=1, no slot   == out/GX9LDR_NAVV31.BIN, byte for byte (188 checks)
#   test_navv33_combo.py  AWAY=1 + LUTSLOT  the combination: boot on slot N, switch in the menu,
#                                           leave, and the section is the new table (81 checks)
#   test_navv33_slots.py  navv32's slot suite, on this BIN (332 checks)
#   test_navv33_away.py   navv31's AWAY suite, on this BIN (145 checks)
#   check_navv33.py       the static half: one changed file, one release path, both branches' keys,
#                         the merge boundary, no lost capability (261 checks)
#
# WHAT IT DOES NOT CHANGE
#   Every file except navanav.c is byte-identical to navv32's: the LUT module (lut_hook.c/.h), the
#   page model, the two gates, the relay, the renderer.  The slot loader's one reader, one
#   fallback, content-hash signature and single apply path are untouched; the detector's four
#   properties (press edge, masked bit, level hold, beacon) are navv31's.
#
# THE SWITCHES (all default to "not enabled")
#   REAL=1 / IDGATE=1 / SAFE=1 are navv19's product defaults; LUTHOOK=0 LUTPROBE=0 LUTSTR=0
#   SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0
#   EXITWATCH=1 UNINSTALL=0 AWAY=0 AWAYKEY=0 AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1
#   LUTSLOT=0(unset) LUTNAME0..7(unset).
#
# Artefacts: out/GX9LDR_NAVV33.BIN (SEALED: raw + 40 B GX9S trailer), out/NOVALANG_NAVV33.BIN
# (navv19's pack, byte-identical: navv33 adds no string to the library) and the desktop card
# GX9卡-LUT总卡 (AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 AWAYBOTH=1 AWAYLOG=1 + three tables).
# PARENTS=0 skips the 2000+ parent assertions while iterating; the released build runs them.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV33.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV33.BIN"

PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT23="$NOVA/out/GX9LDR_NAVV23.BIN"
PARENT23_SHA=db394096274b7904249ac26dfd050025d9af4e872d46455ef4e8c7729e75181f
PARENT26="$NOVA/out/GX9LDR_NAVV26.BIN"
PARENT26_SHA=3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2
PARENT28="$NOVA/out/GX9LDR_NAVV28.BIN"
PARENT28_SHA=3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67
# the two branches this delivery MERGES: navv31 (the Fn2 rebuild) and navv32 (the LUT slots).
# Both are read-only inputs here -- they are hashed before AND after the build, and their whole
# trees are in the protected manifest, because the iron rule of this delivery is that neither
# directory may change by one byte.
PARENT31="$NOVA/out/GX9LDR_NAVV31.BIN"
PARENT31_SHA=eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b
PARENT32="$NOVA/out/GX9LDR_NAVV32.BIN"
PARENT32_SHA=237f66829744bde3eb22151ed0a78d244e4547d59aa20b6bd5424de355c3d9a0

# everything released before this build
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN $NOVA/out/GX9LDR_NAVV21.BIN $NOVA/out/GX9LDR_NAVV22.BIN $NOVA/out/GX9LDR_NAVV23.BIN $NOVA/out/GX9LDR_NAVV24.BIN $NOVA/out/GX9LDR_NAVV25.BIN $NOVA/out/GX9LDR_NAVV26.BIN $NOVA/out/GX9LDR_NAVV27.BIN $NOVA/out/GX9LDR_NAVV28.BIN $NOVA/out/GX9LDR_NAVV31.BIN $NOVA/out/GX9LDR_NAVV32.BIN"
# the shared card checker and the release gate are NOT this build's to touch (they are pinned
# fatally).  CURRENT.md / _todo.json are also not this build's to write, but they belong to the
# LONG-TASK LEDGER: other agents update them while this build runs, so they are only REPORTED.
PINNED_FILES="port/gx9/check_card_cfg.py verify_all.sh"
WATCH_FILES="CURRENT.md _todo.json"
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv20 port/gx9/navv21 port/gx9/navv22 port/gx9/navv23 port/gx9/navv24 port/gx9/navv25 port/gx9/navv26 port/gx9/navv27 port/gx9/navv28 port/gx9/navv31 port/gx9/navv32 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

pinned() {
  ( cd "$NOVA"
    for f in $PINNED_FILES; do sha256sum "$f"; done )
}

watched() {
  ( cd "$NOVA"
    for f in $WATCH_FILES; do sha256sum "$f"; done )
}

echo "build_navv33.sh: hard constraint -- navv2..navv26/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
WATCH_BEFORE=$(watched)
echo "build_navv33.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv33.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv33.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv33.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv33.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN|*NAVV27.BIN|*NAVV28.BIN|*NAVV29.BIN|*NAVV30.BIN|*NAVV31.BIN|*NAVV32.BIN)
    echo "build_navv33.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

for p in "$PARENT19" "$PARENT23" "$PARENT26" "$PARENT28"; do
  if [ ! -f "$p" ]; then echo "build_navv33.sh: missing parent artefact $p" >&2; exit 1; fi
done
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now19" != "$PARENT19_SHA" ]; then
  echo "build_navv33.sh: $PARENT19 is not the navv19 this payload was compared against" >&2
  echo "build_navv33.sh:   want $PARENT19_SHA" >&2
  echo "build_navv33.sh:   got  $now19" >&2
  exit 1
fi
now23=$(sha256sum "$PARENT23" | cut -d' ' -f1)
[ "$now23" = "$PARENT23_SHA" ] || {
  echo "build_navv33.sh: navv23 BIN changed ($now23 != $PARENT23_SHA)" >&2; exit 1; }
now26=$(sha256sum "$PARENT26" | cut -d' ' -f1)
if [ "$now26" != "${PARENT26_SHA}" ]; then
  echo "build_navv33.sh: $PARENT26 is not the navv26 this directory was copied from" >&2
  echo "build_navv33.sh:   want $PARENT26_SHA" >&2
  echo "build_navv33.sh:   got  $now26" >&2
  exit 1
fi
now28b=$(sha256sum "$PARENT28" | cut -d' ' -f1)
if [ "$now28b" != "$PARENT28_SHA" ]; then
  echo "build_navv33.sh: $PARENT28 is not the released navv28 ($now28b != $PARENT28_SHA)" >&2; exit 1
fi
now31=$(sha256sum "$PARENT31" | cut -d' ' -f1)
if [ "$now31" != "$PARENT31_SHA" ]; then
  echo "build_navv33.sh: $PARENT31 is not the released navv31 ($now31 != $PARENT31_SHA)" >&2
  echo "build_navv33.sh: (another agent rebuilding navv31 would trip this -- the merge must not race)" >&2
  exit 1
fi
now32=$(sha256sum "$PARENT32" | cut -d' ' -f1)
if [ "$now32" != "$PARENT32_SHA" ]; then
  echo "build_navv33.sh: $PARENT32 is not the released navv32 ($now32 != $PARENT32_SHA)" >&2
  exit 1
fi
echo "build_navv33.sh: parents -- navv19 $now19 / navv23 $now23 / navv26 $now26 / navv28 $now28b"
echo "build_navv33.sh: merging  -- navv31 $now31 + navv32 $now32 (both read-only, both pinned)"

echo "build_navv33.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv33.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv33.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv33.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv33.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv33.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv33.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv33.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c lut_relay.S -o "$OUT/lut_relay.o"
"$PY" -B - "$OUT/lut_relay.o" <<'PYEOF'
import re, subprocess, sys
d = subprocess.run(["llvm-objdump", "-d", "--triple=thumbv7a-none-eabi", sys.argv[1]],
                   capture_output=True, text=True).stdout
body = [ln for ln in d.splitlines() if re.match(r"\s+[0-9a-f]+:", ln)]
bad = [ln for ln in body if re.search(r"\b(push|pop|bl|blx)\b", ln) or "sub\tsp" in ln
       or "add\tsp" in ln or "sub sp" in ln or "add sp" in ln]
if bad:
    sys.exit("lut_relay.S is not zero-stack/branch-free:\n" + "\n".join(bad[:4]))
print("  lut_relay.S: %d instructions, no push/pop, no sub/add sp, no bl/blx" % len(body))
PYEOF

echo "build_navv33.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
clang $CF -fstack-usage -c submit_guard.c -o "$OUT/submit_guard.o"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv33.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv33.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv33.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej
       -u lut3d_slot_set -u lut3d_slot_name -u lut3d_slot_config -u lut3d_slot
       -u lut3d_slot_cfg -u lut3d_slot_fallback -u lut3d_slot_file -u lut3d_slot_serial"
echo "build_navv33.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv33.elf"
llvm-objcopy -O binary "$OUT/navv33.elf" "$OUT/navv33.raw.bin"
"$PY" -B - "$OUT/navv33.raw.bin" "$OUT/navv33.bin" <<'EOF'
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
echo "build_navv33.sh: image $(wc -c < "$OUT/navv33.bin" | tr -d ' ') B"
echo "build_navv33.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv33-b.elf"
llvm-objcopy -O binary "$OUT/navv33-b.elf" "$OUT/navv33-b.raw.bin"
"$PY" -B - "$OUT/navv33-b.raw.bin" "$OUT/navv33-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv33.bin" "$OUT/navv33-b.bin"
echo "build_navv33.sh: the two links are byte-identical ($(sha256sum "$OUT/navv33.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv33.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv33.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv33.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv33.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv33.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv33.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv33.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv33.bin" "$OUT/navv33.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv33.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv33.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv33.bin" "$OUT/navv33.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv33.sealed.bin" "$OUT/navv33.sealed-b.bin"

echo "build_navv33.sh: the language pack is navv19's, byte-identical (navv28 adds no pack entry)"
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
print("  NOVALANG_NAVV33.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv33.sh: static checks (check_navv33.py)"
"$PY" -B check_navv33.py --elf "$OUT/navv33.elf" --bin "$OUT/navv33.bin" \
      --sealed "$OUT/navv33.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv33.sh: DIRECTION 1 -- AWAY=0 is the released navv32, byte for byte"
echo "                   (camera path, LUT engine, slot cards, the live Looks page, every refusal)"
"$PY" -B test_navv33_equiv.py --bin "$OUT/navv33.sealed.bin" --parent32 "$PARENT32" \
      --nm "$OUT/navanav.nm.txt"

echo "build_navv33.sh: DIRECTION 2 -- AWAY=1 with no slot key is the released navv31, byte for byte"
echo "                   (both taps, all three detector keys, the hold, the beacon, the relay)"
"$PY" -B test_navv33_vs31.py --bin "$OUT/navv33.sealed.bin" --parent31 "$PARENT31" \
      --nm "$OUT/navanav.nm.txt"

echo "build_navv33.sh: the AWAY suite -- navv31's Fn2 contract on this BIN"
"$PY" -B test_navv33_away.py --bin "$OUT/navv33.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv33.sh: the SLOT suite -- 8 slots, names, fallback, menu switching, LUTSTR, release"
"$PY" -B test_navv33_slots.py --bin "$OUT/navv33.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv33.sh: THE COMBINATION -- AWAY=1 + LUTSLOT boots on a slot, the menu switches it,"
echo "                   the exit keeps it, the Looks rows follow the section, the release is one"
"$PY" -B test_navv33_combo.py --bin "$OUT/navv33.sealed.bin" --nm "$OUT/navanav.nm.txt"

if [ "${PARENTS:-1}" = "1" ]; then
  echo "build_navv33.sh: the PARENT suites, unmodified, on this BIN (navv19..navv28, 2200+ checks)"
  sh run_parents.sh "$OUT/navv33.sealed.bin" "$OUT/navanav.nm.txt"
else
  echo "build_navv33.sh: PARENTS=0 -- parent suites skipped (iteration build, NOT a release)"
fi

echo "build_navv33.sh: THE SCENARIO THE WHOLE DELIVERY IS FOR (out/away-evidence.txt)"
"$PY" -B away_evidence.py "$OUT/navv33.sealed.bin" "$OUT/navanav.nm.txt" \
      "$NOVA/out/lut-jpeg-test/NOVALUT.BIN" "$OUT/away-evidence.txt"

echo "build_navv33.sh: publishing the artefacts"
cp "$OUT/navv33.sealed.bin" "$FINAL"
echo "build_navv33.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv33.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv33.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv33.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv33.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv33.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19=$PARENT19_SHA parent23=$PARENT23_SHA parent26=$PARENT26_SHA parent28=$PARENT28_SHA"
  echo "merged_from=navv31:$PARENT31_SHA+navv32:$PARENT32_SHA (read-only; both trees + BINs pinned)"
  echo "merge=navv32 tree + navv31 navanav.c changes; only navanav.c differs from navv32"
  echo "merge_proof=AWAY=0 == NAVV32 BIN (265 checks); AWAY=1 no-slot == NAVV31 BIN (188 checks)"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "lutslot=LUTSLOT=0..7 + LUTNAME0..7 in a:\\NOVAHOLD.CFG; slot 0 NOVALUT.BIN, 1..7 NOVALU0..NOVALU6.BIN; content-hash serial in slot mode; fallback to NOVALUT.BIN; Looks row 3 switches live"
  echo "switches=AWAY=0 AWAYKEY=0 AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "away=AWAY=1 keeps the swap hook installed and passes EVERY exchange through; the LUT engine is armed once at install; Fn2 acts on the PRESS edge (masked bit), the release only re-arms, a 2 s LEVEL hold exits with the navv22 notice; AWAYBOTH=1 paints both scan-out buffers; AWAYLOG=1 rewrites the summary every 200 exchanges and the watchdog writes a beacon on every state change"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv33.sh: building the desktop card GX9卡-LUT总卡 (three tables + the fixed Fn2)"
"$PY" -B mk_cards_navv33.py --force

echo "build_navv33.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv33.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv33.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv33.sh: port/gx9/check_card_cfg.py / CURRENT.md / _todo.json / verify_all.sh changed" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
echo "build_navv33.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') parent BINs sha256 identical before and after; check_card_cfg.py/verify_all.sh untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv33.sh: note -- CURRENT.md/_todo.json changed during this build (the long-task ledger is shared; this build never writes them)"
fi

echo
echo "build_navv33.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv33.bin ($(wc -c < "$OUT/navv33.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  switches : AWAY=0 = navv32 byte for byte; AWAY=1 no slot = navv31 byte for byte;"
echo "             AWAY=1 + LUTSLOT=n = both features on one card"
echo "  card     : GX9卡-LUT总卡 (AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 AWAYBOTH=1 AWAYLOG=1;"
echo "             NOVALUT inverted / NOVALU0 identity / NOVALU1 warm, switchable in the menu)"
echo "  recovery : tap Fn2 to see the menu, hold Fn2 2 s / Exit NOVA / pull the card to leave"
