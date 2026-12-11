#!/bin/sh
# build_navv25.sh -- one command for the GX9 navv25 payload:
#
#   navv25 = navv23 PLUS the Photo-Style probe and the FOURTH audit region.
#
#   navv23 (the read-only baseline) is navv19 + the submit guard: every level-2 camera submit is
#   snapshotted, diffed against the row's mask, and rolled back when the diff leaves it.
#   navv25 adds exactly two things on top, both OFF by default:
#
#   PSTYLE_PROBE=0/1 (default 0)
#     =1: at the 2nd suppressed exchange, submit the SAME item twice through the SAME verified
#     path every other commit uses -- G_BLOCK{page=0,item=PSTYLE_ITEM,value=PSTYLE_VALUE,level=2,
#     table=0x05EB08E0} -> p_call(0x04270043) -- with an EMPTY guard mask.  reports/pstyle-probe-
#     2026-12-11.md measured that 0x001F (not 0x0032) is reachable and its case body 0x0426E814
#     runs 0x0413E53A (the derived-menu/PS refresh) and 0x041AFE5E (writes 0x061293F8=1): the
#     FIRST submit rewrites 127 B of DERIVED menu state, the SECOND changes 0 B (idempotent).
#     The probe reports pscase/psapply/psflag/psrej/psreg1/psreg2, writes a:\\NAVPS.LOG, shows
#     "PS probe: ok" or "PS probe: no effect", and fails if any setting-region byte moved.
#     It needs REAL=1 AND SUBMIT_GUARD=1 (latched in entry()); it is one-shot.
#     psapply == pscase by construction: the only path to the G_BLOCK+0x14 completion handshake
#     (0x04265868) runs `bl 0x0413E53A` first; the sl==0 branch never reaches the handshake.
#   The FOURTH region
#     SG_MENU 0x05EB0000 + 0x9800 (derived menu/description tables).  navv23's guard window
#     cannot see the 127 B.  The fourth region has its OWN snapshot/diff (sg_menu_*) and its own
#     judgement (idempotence, not zero-change), is enabled only by PSTYLE_PROBE=1, and is NOT part
#     of the setting-region rollback set.
#
# WHAT DID NOT CHANGE
#   Everything navv23: SUBMIT_GUARD / GUARD_WIN / GUARD_MEASURE, the mask from the compiled field
#   tables, the 64-byte cap, the counter exemption, the measurement round, REAL=0, the log
#   fields, the card contract.  With PSTYLE_PROBE absent or 0 a flight is navv23's byte for byte
#   (test_navv25_equiv.py), and navv23's own guard suites run against this BIN unchanged.
#
# SOURCE MAP
#   port/gx9/navv23/                    READ-ONLY INPUT: the parent's sources, BIN and pack
#   everything except the files below   byte-identical copies from navv23
#   submit_guard.c / submit_guard.h     + SG_MENU (the 4th region), sg_menu_*, the per-region
#                                       census, the PSTYLE probe (ps_*), a:\\NAVPS.LOG
#   page0_live.c                        + p0_l2_submit_hs(): the raw guarded G_BLOCK + p_call for
#                                       an item with no field row, returning the +0x14 handshake
#   navanav.c                           + PSTYLE_PROBE / PSTYLE_ITEM / PSTYLE_VALUE keys, the
#                                       one-shot trigger, the toast, the psprobe= summary line
#   check_navv25.py                     static checks: navv23's + the probe's own properties
#   mk_cards_navv25.py                  the two desktop cards (PS probe + control)
#   test_navv25_probe.py                NEW: the probe, both witnesses, the 4th region, the guard
#   test_navv25_equiv.py                NEW: PSTYLE_PROBE=0 vs navv23, byte for byte
#
# Baseline inputs: port/gx9/navv2..navv19 + navv23, novahold, novanav, hookdraw and repo/ are
# manifest-gated: the build hashes them before it starts and again before it exits, and refuses to
# write on any change.  The released BINs (novahold/novanav, navv2..navv10) plus navv11..navv19
# and navv23 are sha256-pinned before/after.  navv20/21/22/24 are PARALLEL branches: this build
# neither reads nor pins them.
#
# Artefact: out/GX9LDR_NAVV25.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV25.BIN
# (navv19's pack, byte-identical: navv25 adds no string to the language catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV25.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV25.BIN"
PARENT23="$NOVA/out/GX9LDR_NAVV23.BIN"
PARENT23_SHA=db394096274b7904249ac26dfd050025d9af4e872d46455ef4e8c7729e75181f
PARENT23_RAW_SHA=c54b70d96abad2bebc2e233044df2986e4e96c38a2435166f888557b49c0b1da
# everything released before this build: novahold/novanav, navv2..navv19 (navv20/21/22 excluded on
# purpose -- they are parallel branches and may be rebuilt by another agent while this runs)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV23.BIN"
# navv19's language pack, unchanged: navv23 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv23 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv25.sh: hard constraint -- navv2..navv19/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv25.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv25.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv25.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv25.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv25.sh: protected source tree matches the pre-work manifest"
# exact artefact names, not prefixes: *NAVV2* would also match NAVV23
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN)
    echo "build_navv25.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT23" ]; then echo "build_navv25.sh: missing parent artefact $PARENT23" >&2; exit 1; fi
now=$(sha256sum "$PARENT23" | cut -d' ' -f1)
if [ "$now" != "$PARENT23_SHA" ]; then
  echo "build_navv25.sh: $PARENT23 is not the navv23 this payload was derived from" >&2
  echo "build_navv25.sh:   want $PARENT23_SHA" >&2
  echo "build_navv25.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv25.sh: parent navv23 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv25.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv25.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv25.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv25.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv25.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv25.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv25.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv25.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv25.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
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
echo "build_navv25.sh: compiling the NEW submit guard (submit_guard.c)"
clang $CF -fstack-usage -c submit_guard.c -o "$OUT/submit_guard.o"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv25.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv25.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

# The test-facing accessors: navv19 has the same need (ea_count is kept only because log_emit()
# calls it).  These are exports the suites read; -u keeps their sections through --gc-sections.
KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej"
echo "build_navv25.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv25.elf"
llvm-objcopy -O binary "$OUT/navv25.elf" "$OUT/navv25.raw.bin"
"$PY" -B - "$OUT/navv25.raw.bin" "$OUT/navv25.bin" <<'EOF'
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
echo "build_navv25.sh: image $(wc -c < "$OUT/navv25.bin" | tr -d ' ') B"
echo "build_navv25.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv25-b.elf"
llvm-objcopy -O binary "$OUT/navv25-b.elf" "$OUT/navv25-b.raw.bin"
"$PY" -B - "$OUT/navv25-b.raw.bin" "$OUT/navv25-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv25.bin" "$OUT/navv25-b.bin"
echo "build_navv25.sh: the two links are byte-identical ($(sha256sum "$OUT/navv25.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv25.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv25.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv25.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv25.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv25.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv25.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv25.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv25.bin" "$OUT/navv25.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv25.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv25.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv25.bin" "$OUT/navv25.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv25.sealed.bin" "$OUT/navv25.sealed-b.bin"
"$PY" -B - "$OUT/navv25.bin" "$OUT/navv25.sealed.bin" <<'PYEOF'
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

echo "build_navv25.sh: the language pack is navv19's, byte-identical (navv23 adds no pack entry)"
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
print("  NOVALANG_NAVV25.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv25.sh: static checks (check_navv25.py)"
"$PY" -B check_navv25.py --elf "$OUT/navv25.elf" --bin "$OUT/navv25.bin" --sealed "$OUT/navv25.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv25.sh: the navv25 probe suite -- PSTYLE_PROBE, the 4th region, both witnesses"
"$PY" -B test_navv25_probe.py --bin "$OUT/navv25.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv25.sh: PSTYLE_PROBE=0 vs navv23, byte for byte"
"$PY" -B test_navv25_equiv.py --bin "$OUT/navv25.sealed.bin" --parent "$PARENT23"
echo "build_navv25.sh: the INHERITED navv23 guard suite (7 behaviours + the measurement round)"
"$PY" -B "$NOVA/port/gx9/navv23/test_navv23_guard.py" --bin "$OUT/navv25.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv25.sh: SUBMIT_GUARD=0 vs navv19 (the parent's own equivalence, unchanged)"
"$PY" -B "$NOVA/port/gx9/navv23/test_navv23_equiv.py" --bin "$OUT/navv25.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV19.BIN"
echo "build_navv25.sh: navv19's inherited suites (packer vs the ORIGINAL NOVA source, hook/relay)"
"$PY" -B "$NOVA/port/gx9/navv19/test_lut3d_pack.py"
"$PY" -B "$NOVA/port/gx9/navv19/test_lut3d_hook.py"
echo "build_navv25.sh: the write gate -- 38 write paths, strict mode, blacklist, sub==0, rollback stub"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_whitelist.py" --bin "$OUT/navv25.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv25.sh: the parent's two fixes -- adoption/refusal, save-on-every-path, 600-frame summary"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_fixes.py" --bin "$OUT/navv25.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv25.sh: the 13 whitelist rows re-run through the REAL dispatcher (navv19's suite)"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_evidence.py"
echo "build_navv25.sh: navv19 vs navv18 with REAL=0 (the parent's own equivalence, unchanged)"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_equiv.py" --bin "$OUT/navv25.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
echo "build_navv25.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv25.sh: publishing the artefacts"
cp "$OUT/navv25.sealed.bin" "$FINAL"
echo "build_navv25.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv25.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv25.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv25.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv25.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv25.sh: released BINs (novahold/novanav, navv2..navv19) sha256 identical before and after; protected tree unchanged"
now19=$(sha256sum "$PARENT23" | cut -d' ' -f1)
raw19=$(sha256sum "$NOVA/port/gx9/navv23/out/navv23.bin" | cut -d' ' -f1)
[ "$now19" = "$PARENT23_SHA" ] || { echo "build_navv25.sh: navv23 sealed BIN changed" >&2; exit 1; }
[ "$raw19" = "$PARENT23_RAW_SHA" ] || { echo "build_navv25.sh: navv23 raw BIN changed" >&2; exit 1; }
echo "build_navv25.sh: parent navv23 sealed ($now19) and raw ($raw19) are the sources this build was derived from"

{
  echo "build_navv25.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv25.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv25.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv25.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv25.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent23_sealed=$PARENT23_SHA parent23_raw=$PARENT23_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=SAFE=1 IDGATE=1 defaults; write whitelist 13 rows (strict=0) / 12 (strict=1)"
  echo "submit_guard=SUBMIT_GUARD=0 default (navv19 byte for byte); GUARD_WIN=1 default; GUARD_MEASURE=0 default"
  echo "pstyle_probe=PSTYLE_PROBE=0 default; PSTYLE_ITEM=0x001F default; PSTYLE_VALUE=0 default"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  echo "pstyle_success=psflag=0->1 && psrej=0000 && win/eep/ctr/x664=0 && second=0"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "guard_mask=from the compiled P0F[]/P9F[] rows (addr/width/bit), exported as sg_mask_of()"
  echo "guard_cap=64 changed bytes; rollback=snapshot bytes written back + third snapshot confirm (rb=ok|fail)"
  echo "guard_log=guard=ok|rollback|cap side=N rb=ok|fail on p0wr/p9wr; p0gd/p9gd carries <=8 addr:old:new"
  echo "guard_measure=a:\\\\NAVGUARD.LOG, one line per closed row + round=ok|residual line; off by default"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv25.sh: building the two desktop cards (PS probe + control)"
"$PY" -B mk_cards_navv25.py --force

echo
echo "build_navv25.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv25.bin ($(wc -c < "$OUT/navv25.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  guard    : SUBMIT_GUARD=0 == navv19 (test_navv23_equiv.py); =1 adds the mask diff + rollback"
echo "  measure  : GUARD_MEASURE=1 -> a:\\NAVGUARD.LOG (bench card only; it changes settings)"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
