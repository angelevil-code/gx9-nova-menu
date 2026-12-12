#!/bin/sh
# build_navv27.sh -- ONE command for the payload that really changes the Photo Style:
#
#   navv27 = navv26, byte for byte, plus PSTYLE_SET:
#          + write 0x03EAF002/3 (the authoritative 664 B block header: style + variant)
#          + let the firmware publish (PSTYLE_PUB=1 -> hook 0x0401E03E; 0 -> wait for its next
#            republish) and read back all three representations
#          + a strict mask over the 664 B EEP block, the 664 B RAM block and 0x03E9F100, with the
#            original two bytes restored on any out-of-mask byte or unsynchronised read-back
#          + a:\NAVPS27.ORIG (the original pair, across a power cycle), a:\NAVPS27.LOG, the
#            PSTYLE_RESTORE=1 one-shot and the "Restore style" menu row
#          - every switch defaulting to OFF (PSTYLE_SET=0 is navv26 byte for byte)
#
# WHAT THIS TREE IS
#   navv27 is a COPY of navv26 with ONE feature added.  check_navv27.py section B proves every file
#   other than navanav.c, pages_v11.c/h, the new pstyle.c/h and the renamed test scripts is still
#   byte-identical to navv26 -- the "copy, then change" rule the task requires.
#
# THE ONE RELEASE PATH
#   nova_release_run() / nova_release_finish() (navv22) is the only release implementation.  It
#   restores the key publisher, the OSD applier + plane, BOTH LUT sites + the section words and the
#   UI recv site, then defers the funnel by the notice hold, reads every tracked fact back and
#   scores the report from the READ VALUES.  check_navv27.py section C counts the call sites.
#
# THE SWITCHES (all default to "not enabled")
#   REAL=1 / IDGATE=1 / SAFE=1 keep navv19's product defaults; the navv27 switches are
#   PSTYLE_SET=0 PSTYLE_STYLE=0 PSTYLE_VAR=1 PSTYLE_PUB=0 PSTYLE_RESTORE=0;
#   the merged navv26 features are
#   LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0
#   PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0.
#   With PSTYLE_SET=0 the flight is navv26's byte for byte (test_navv27_equiv.py), and navv26 is
#   navv19's byte for byte (the four navv26 suites run on this BIN at the end of the build).
#
# Baseline inputs: port/gx9/navv2..navv26, novahold, novanav,
# hookdraw and repo/ are manifest-gated: hashed before the build and again before it exits, and the
# build refuses to publish on any change.  The released BINs (novahold/novanav, navv2..navv19 and
# navv23/navv25) are sha256-pinned before/after.  The three parent artefacts this merge reads are
# pinned by content: navv19 (the equivalence baseline), navv23 (navv25's parent), navv25 (the tree
# this directory was copied from).
#
# Artefacts: out/GX9LDR_NAVV27.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV27.BIN
# (navv19's pack, byte-identical: navv27 adds no string to the language catalogue), plus the
# desktop card GX9卡-navv27-换风格.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV27.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV27.BIN"

PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273
PARENT26="$NOVA/out/GX9LDR_NAVV26.BIN"
PARENT26_SHA=3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2

# everything released before this build
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN $NOVA/out/GX9LDR_NAVV21.BIN $NOVA/out/GX9LDR_NAVV22.BIN $NOVA/out/GX9LDR_NAVV23.BIN $NOVA/out/GX9LDR_NAVV24.BIN $NOVA/out/GX9LDR_NAVV25.BIN"
# the shared card checker is NOT this build's to touch (pinned fatally).  verify_all.sh and the
# two ledger files are LONG-TASK-LEDGER shared files: other agents edit them while this ~15 minute
# build runs, so they are REPORTED (before/after sha256), not fatal -- this build has no code path
# that writes any of them, and the final note records exactly what changed.
PINNED_FILES="port/gx9/check_card_cfg.py"
SHARED_FILES="verify_all.sh"
WATCH_FILES="CURRENT.md _todo.json"
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv20 port/gx9/navv21 port/gx9/navv22 port/gx9/navv23 port/gx9/navv24 port/gx9/navv25 port/gx9/navv26 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv27.sh: hard constraint -- navv2..navv25/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
SHARED_BEFORE=$( ( cd "$NOVA"; for f in $SHARED_FILES; do sha256sum "$f"; done ) )
WATCH_BEFORE=$(watched)
echo "build_navv27.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv27.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv27.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv27.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv27.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN)
    echo "build_navv27.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

for p in "$PARENT19" "$PARENT26"; do
  if [ ! -f "$p" ]; then echo "build_navv27.sh: missing parent artefact $p" >&2; exit 1; fi
done
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
if [ "$now19" != "$PARENT19_SHA" ]; then
  echo "build_navv27.sh: $PARENT19 is not the navv19 this payload was compared against" >&2
  echo "build_navv27.sh:   want $PARENT19_SHA" >&2
  echo "build_navv27.sh:   got  $now19" >&2
  exit 1
fi
now26=$(sha256sum "$PARENT26" | cut -d' ' -f1)
if [ "$now26" != "$PARENT26_SHA" ]; then
  echo "build_navv27.sh: $PARENT26 is not the navv26 this directory was copied from" >&2
  echo "build_navv27.sh:   want $PARENT26_SHA" >&2
  echo "build_navv27.sh:   got  $now26" >&2
  exit 1
fi
echo "build_navv27.sh: parents -- navv19 $now19 / navv26 $now26"

echo "build_navv27.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv27.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv27.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv27.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv27.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv27.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv27.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv27.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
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

echo "build_navv27.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
echo "build_navv27.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv27.sh: compiling the Photo Style module (pstyle.c -- PSTYLE_SET)"
clang $CF -fstack-usage -c pstyle.c -o "$OUT/pstyle.o"
echo "build_navv27.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv27.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/pstyle.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej
       -u pst_init -u pst_on -u pst_restore_on -u pst_done -u pst_rest_ran -u pst_ran
       -u pst_ok -u pst_why -u pst_pub -u pst_sync_code -u pst_log_write -u pst_log_bytes
       -u pst_run -u pst_restore -u pst_defer_check -u pst_line -u pst_style_code -u pst_style_count"
echo "build_navv27.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv27.elf"
llvm-objcopy -O binary "$OUT/navv27.elf" "$OUT/navv27.raw.bin"
"$PY" -B - "$OUT/navv27.raw.bin" "$OUT/navv27.bin" <<'EOF'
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
echo "build_navv27.sh: image $(wc -c < "$OUT/navv27.bin" | tr -d ' ') B"
echo "build_navv27.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv27-b.elf"
llvm-objcopy -O binary "$OUT/navv27-b.elf" "$OUT/navv27-b.raw.bin"
"$PY" -B - "$OUT/navv27-b.raw.bin" "$OUT/navv27-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv27.bin" "$OUT/navv27-b.bin"
echo "build_navv27.sh: the two links are byte-identical ($(sha256sum "$OUT/navv27.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv27.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv27.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv27.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv27.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv27.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv27.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv27.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv27.bin" "$OUT/navv27.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv27.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv27.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv27.bin" "$OUT/navv27.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv27.sealed.bin" "$OUT/navv27.sealed-b.bin"

echo "build_navv27.sh: the language pack is navv19's, byte-identical (navv26 adds no pack entry)"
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
print("  NOVALANG_NAVV27.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv27.sh: static checks (check_navv27.py)"
"$PY" -B check_navv27.py --elf "$OUT/navv27.elf" --bin "$OUT/navv27.bin" \
      --sealed "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv27.sh: the EQUIVALENCE suite -- PSTYLE_SET=0 is navv26, byte for byte"
"$PY" -B test_navv27_equiv.py --bin "$OUT/navv27.sealed.bin" --parent "$PARENT26"
echo "build_navv27.sh: the Photo Style suite -- write/publish/read-back/bounds/restore/guard/fallback"
"$PY" -B test_navv27_set.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv27.sh: the navv26 feature switches still behave (single-switch suite)"
"$PY" -B test_navv27_features.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv27.sh: the combinations + the everything-on card"
"$PY" -B test_navv27_combo.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv27.sh: the release path is still the only one"
"$PY" -B test_navv27_release.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv27.sh: the PARENT suites, unmodified, on this BIN (navv19..navv25)"
"$PY" -B - "$OUT/navv27.sealed.bin" "$OUT/navanav.nm.txt" <<'PYEOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
if len(raw) != want + 40:
    sys.exit("not the sealed artefact")
print("  parent suites run against %s (%d B)" % (sys.argv[1], len(raw)))
PYEOF
sh run_parents.sh "$OUT/navv27.sealed.bin" "$OUT/navanav.nm.txt"
echo "build_navv27.sh: navv26's OWN suites, unmodified, on this BIN (the all-off regression)"
"$PY" -B ../navv26/test_navv26_equiv.py --bin "$OUT/navv27.sealed.bin" --parent "$PARENT19"
"$PY" -B ../navv26/test_navv26_features.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B ../navv26/test_navv26_combo.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B ../navv26/test_navv26_release.py --bin "$OUT/navv27.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv27.sh: publishing the artefacts"
cp "$OUT/navv27.sealed.bin" "$FINAL"
echo "build_navv27.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv27.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv27.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv27.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv27.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv27.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent19=$PARENT19_SHA parent26=$PARENT26_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "switches=PSTYLE_SET=0 PSTYLE_STYLE=0 PSTYLE_VAR=1 PSTYLE_PUB=0 PSTYLE_RESTORE=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  echo "photostyle=EEP 0x03EAF002/3 -> publisher 0x0401E03E -> RAM 0x0613B51A/B + eff 0x0613810C/D; orig=a:\\NAVPS27.ORIG log=a:\\NAVPS27.LOG"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv27.sh: building the desktop card GX9卡-navv27-换风格"
"$PY" -B mk_cards_navv27.py --force

echo "build_navv27.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv27.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv27.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv27.sh: port/gx9/check_card_cfg.py changed during this build (fatal)" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
SHARED_AFTER=$( ( cd "$NOVA"; for f in $SHARED_FILES; do sha256sum "$f"; done ) )
if [ "$SHARED_AFTER" != "$SHARED_BEFORE" ]; then
  echo "build_navv27.sh: note -- a SHARED ledger file changed during this build (another agent):"
  echo "$SHARED_BEFORE" | sed 's/^/  before /'
  echo "$SHARED_AFTER"  | sed 's/^/  after  /'
  echo "build_navv27.sh:   this build never writes it; the change is recorded, not hidden"
else
  echo "build_navv27.sh: shared ledger files unchanged during the build"
fi
echo "build_navv27.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') parent BINs sha256 identical before and after; check_card_cfg.py untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv27.sh: note -- CURRENT.md/_todo.json changed during this build (the long-task ledger is shared; this build never writes them)"
fi

echo
echo "build_navv27.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv27.bin ($(wc -c < "$OUT/navv27.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  switches : a card that spells nothing gets LUT off, guard off, probe off, watchdog on"
echo "  card     : GX9卡-navv27-换风格 (REAL=1 SUBMIT_GUARD=1 PSTYLE_SET=1 PSTYLE_PUB=1)"
echo "  recovery : the Exit NOVA row, pulling the card (watchdog), or BACK+AFAE for 2 s"
