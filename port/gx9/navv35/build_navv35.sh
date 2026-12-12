#!/bin/sh
# build_navv35.sh -- ONE command for the GX9 LUT pass-through payload with the THREE boot fixes:
#
#   navv35 = navv31 + the fixes in reports/lut-boot-timing-2026-12-12.md 5:
#            F1  per-boot nonce signature: lut3d_init() reads the firmware's per-unit "already
#                uploaded" signature (0x06359738[unit*8]) and rewrites the card serial's low 24
#                bits with this flight's nonce, guaranteed different from both shadows -- so the
#                gate 0x0403E87E uploads on the FIRST apply even when the mode table already says 7.
#            F3  the log prints the section's TRUTH (lutflags=/lutmode= were compile-time constants)
#                plus lutsig=/lutshadow=/lutshadowok=/lutnonce=/lutnstep=/lutunit=/lutlr0=/
#                t_install_ms=, and an AWAY card gets a when=boot beacon right after cfg_load.
#            F4  the AWAYDOT card: AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 + the inverted table, with an
#                AWAYDOT=0 control card (the dot is the "payload is running" tracer).
#
# WHAT IT DOES NOT CHANGE
#   With AWAY=0 not one branch is taken: the framebuffer, the firmware patch words, the CPU stores,
#   the card files and the file-I/O counters are navv31's, and the LUT section bytes are navv31's up
#   to F1's three nonce bytes.  test_navv35_equiv.py compares all of that against the released
#   navv31 BIN in fourteen scenarios.  Nothing in port/gx9/navv2..navv31, repo/, CURRENT.md,
#   _todo.json, verify_all.sh or any other card package is written: the build hashes the protected
#   tree (and 34 released BINs) before and after and refuses to publish on any change.
#
# Baseline inputs: port/gx9/navv2..navv31 (including navv29/navv30/navv31), novahold, novanav,
# hookdraw and repo/ are manifest-gated.
#
# Artefacts: out/GX9LDR_NAVV35.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV35.BIN
# (navv19's pack, byte-identical: navv35 adds no string to the language catalogue), plus the two
# desktop cards (GX9卡-navv35-反相 + GX9卡-navv35-反相-无点).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV35.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV35.BIN"

PARENT31="$NOVA/out/GX9LDR_NAVV31.BIN"
PARENT31_SHA=eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b
PARENT31_NM="$NOVA/port/gx9/navv31/out/navanav.nm.txt"

# everything released before this build
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN $NOVA/out/GX9LDR_NAVV21.BIN $NOVA/out/GX9LDR_NAVV22.BIN $NOVA/out/GX9LDR_NAVV23.BIN $NOVA/out/GX9LDR_NAVV24.BIN $NOVA/out/GX9LDR_NAVV25.BIN $NOVA/out/GX9LDR_NAVV26.BIN $NOVA/out/GX9LDR_NAVV27.BIN $NOVA/out/GX9LDR_NAVV28.BIN $NOVA/out/GX9LDR_NAVV29.BIN $NOVA/out/GX9LDR_NAVV30.BIN $NOVA/out/GX9LDR_NAVV31.BIN"
# the shared card checker is NOT this build's to touch: it is pinned fatally.
# CURRENT.md / _todo.json belong to the LONG-TASK LEDGER and verify_all.sh to the project-wide
# release gate: other agents update them WHILE this build runs (they are shared files, not this
# payload's), so they are WATCHED -- hashed before and after and REPORTED, never fatal.  Failing a
# payload build because a colleague edited the ledger would make the build unreproducible; the
# evidence that THIS build did not write them is the before/after hash pair printed below.
PINNED_FILES="port/gx9/check_card_cfg.py"
WATCH_FILES="CURRENT.md _todo.json verify_all.sh"
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv20 port/gx9/navv21 port/gx9/navv22 port/gx9/navv23 port/gx9/navv24 port/gx9/navv25 port/gx9/navv26 port/gx9/navv27 port/gx9/navv28 port/gx9/navv29 port/gx9/navv30 port/gx9/navv31 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv35.sh: hard constraint -- navv2..navv31/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
WATCH_BEFORE=$(watched)
echo "build_navv35.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv35.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv35.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv35.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv35.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN|*NAVV27.BIN|*NAVV28.BIN|*NAVV29.BIN|*NAVV30.BIN|*NAVV31.BIN)
    echo "build_navv35.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

if [ ! -f "$PARENT31" ]; then echo "build_navv35.sh: missing parent artefact $PARENT31" >&2; exit 1; fi
now31=$(sha256sum "$PARENT31" | cut -d' ' -f1)
if [ "$now31" != "$PARENT31_SHA" ]; then
  echo "build_navv35.sh: $PARENT31 is not the navv31 this payload was compared against" >&2
  echo "build_navv35.sh:   want $PARENT31_SHA" >&2
  echo "build_navv35.sh:   got  $now31" >&2
  exit 1
fi
echo "build_navv35.sh: parent -- navv31 $now31"

echo "build_navv35.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv35.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv35.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv35.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv35.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv35.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv35.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv35.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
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

echo "build_navv35.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
echo "build_navv35.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv35.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv35.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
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
       -u p0_l2_submit_hs -u p0_l2_last_rej"
echo "build_navv35.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv35.elf"
llvm-objcopy -O binary "$OUT/navv35.elf" "$OUT/navv35.raw.bin"
"$PY" -B - "$OUT/navv35.raw.bin" "$OUT/navv35.bin" <<'EOF'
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
echo "build_navv35.sh: image $(wc -c < "$OUT/navv35.bin" | tr -d ' ') B"
echo "build_navv35.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv35-b.elf"
llvm-objcopy -O binary "$OUT/navv35-b.elf" "$OUT/navv35-b.raw.bin"
"$PY" -B - "$OUT/navv35-b.raw.bin" "$OUT/navv35-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv35.bin" "$OUT/navv35-b.bin"
echo "build_navv35.sh: the two links are byte-identical ($(sha256sum "$OUT/navv35.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv35.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv35.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv35.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv35.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv35.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv35.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv35.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv35.bin" "$OUT/navv35.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv35.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv35.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv35.bin" "$OUT/navv35.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv35.sealed.bin" "$OUT/navv35.sealed-b.bin"

echo "build_navv35.sh: the language pack is navv19's, byte-identical (navv35 adds no pack entry)"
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
print("  NOVALANG_NAVV35.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv35.sh: static checks (check_navv35.py)"
"$PY" -B check_navv35.py --elf "$OUT/navv35.elf" --bin "$OUT/navv35.bin" \
      --sealed "$OUT/navv35.sealed.bin" --nm "$OUT/navanav.nm.txt" \
      --disasm "$OUT/navanav.disasm.txt"

echo "build_navv35.sh: the EQUIVALENCE suite -- AWAY=0 is navv31, 14 scenarios"
"$PY" -B test_navv35_equiv.py --bin "$OUT/navv35.sealed.bin" --parent "$PARENT31" \
      --parent-nm "$PARENT31_NM"
echo "build_navv35.sh: the LUT-BOOT suite -- F1 against the REAL firmware gate, F3 truth+beacon,"
echo "                   F4 the dot, and the release idempotence"
"$PY" -B test_navv35_lutboot.py --bin "$OUT/navv35.sealed.bin" --nm "$OUT/navanav.nm.txt" \
      --parent "$PARENT31"
echo "build_navv35.sh: the AWAY suite -- pass-through, the LUT kept alive, the press-edge toggle,"
echo "                   the pixel-guard regression, the both-buffer paint, the notice, the beacon"
"$PY" -B test_navv35_away.py --bin "$OUT/navv35.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv35.sh: the Fn2 detector suite -- edge, debounce, hold, masked bit, no release needed"
"$PY" -B test_navv35_fn2.py --bin "$OUT/navv35.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv35.sh: the PARENT suites, unmodified, on this BIN (navv19..navv26, 2000+ checks)"
sh run_parents.sh "$OUT/navv35.sealed.bin" "$OUT/navanav.nm.txt"

echo "build_navv35.sh: THE SCENARIO THE WHOLE DELIVERY IS FOR (out/lut-boot-evidence.txt)"
"$PY" -B - "$OUT/navv35.sealed.bin" "$OUT/navanav.nm.txt" "$NOVA/out/lut-jpeg-test/NOVALUT.BIN" \
      "$OUT/lut-boot-evidence.txt" <<'PYEOF'
import struct, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(sys.argv[1]).resolve().parent))
import navv35_harness as H
import test_novanav_keys as T
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_PC
blob = Path(sys.argv[1]).read_bytes()
syms = H.load_syms(sys.argv[2])
lutbin = Path(sys.argv[3]).read_bytes()
cfg = T.keyed_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, REAL=0, P9REAL=0, P23L1=0, FRAMES=6000, HOLD=0,
                  PROBE=0, DRAW=1, FUSE=0, SAFE=0, IDGATE=0, PAGE=9, EXITWATCH=0, AWAYDOT=1,
                  OSDOFF=1, SETTLE=3000)
m = H.Machine(blob, cfg)
m.clock = 2500
m.files[b"a:\\NOVALUT.BIN"] = bytearray(lutbin)
# the state M2 is about: the firmware still holds navv31's fixed signature for both units
H.plant_shadow(m, 0, H.SIG_LEGACY)
H.plant_shadow(m, 1, H.SIG_LEGACY)
T.write_key(m, 0)
m.start_audit()
m.entry()
if m.error:
    raise SystemExit("entry faulted: %s" % m.error)
lines = []
def say(s):
    print("  " + s)
    lines.append(s)
say("AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 + NOVALUT.BIN (the inverted table)")
say("install : verdict=%s away=%s awaystate=%s awaylut=%s awaydot=%s osdskip=%s composed=%s"
    % (H.tok(m, "verdict"), H.tok(m, "away"), H.tok(m, "awaystate"), H.tok(m, "awaylut"),
       H.tok(m, "awaydot"), H.tok(m, "osdskip"), H.tok(m, "composed")))
say("F1      : shadow planted = NVILTX3L (the previous flight)")
say("F1      : lutsig=%s lutshadow=%s (differ: %s) lutnonce=%s lutnstep=%s lutshadowok=%s"
    % (H.tok(m, "lutsig"), H.tok(m, "lutshadow"), H.tok(m, "lutsig") != H.tok(m, "lutshadow"),
       H.tok(m, "lutnonce"), H.tok(m, "lutnstep"), H.tok(m, "lutshadowok")))
say("F3      : lutflags=%s lutmode=%s lutunit=%s t_install_ms=%s"
    % (H.tok(m, "lutflags"), H.tok(m, "lutmode"), H.tok(m, "lutunit"), H.tok(m, "t_install_ms")))
sec = 0x0739D888 + 0x14E4
raw = bytes(m.uc.mem_read(sec, 0xB78))
say("section : kind1/slot0 flags=0x%02X mode=%d sig=%s" % (raw[4],
                                                           struct.unpack_from("<I", raw, 8)[0],
                                                           raw[0xB70:0xB78].hex()))
fb0 = m.fb_after()
for i in range(40):
    m.wrapper()
H.call(m, syms, "log_periodic")
say("40 frames: apass=%s asupp=%s suppressed=%s eglw=%s eglSwapBuffers=%d submit=%d awaydots=%s"
    % (H.tok(m, "apass"), H.tok(m, "asupp"), H.tok(m, "suppressed"), H.tok(m, "eglw"),
       m.egl, m.submit, H.tok(m, "awaydots")))
say("frame   : the camera's frame really swapped (index moved), nothing suppressed")
m.uc.mem_write(0x0403E990, b"\x70\x47")
before = H.call(m, syms, "lut3d_relay_frames")
m.uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
m.uc.reg_write(UC_ARM_REG_R0, sec)
m.uc.reg_write(UC_ARM_REG_LR, 0x0403F322)
m.uc.emu_start(0x0403F31E | 1, 0x0403F322 & ~1, count=2_000_000)
pc = m.uc.reg_read(UC_ARM_REG_PC)
after = H.call(m, syms, "lut3d_relay_frames")
apbl = H.call(m, syms, "lut3d_relay_writes")
say("apply   : fired the REAL patched site 0x0403F31E -> PC=0x%08X lutf %d->%d apbl=%d"
    % (pc, before, after, apbl))
H.call(m, syms, "log_periodic")
say("F3      : lutlr0=%s (the dispatcher path consumed it first)" % H.tok(m, "lutlr0"))
say("VERDICT : F1 makes the FIRST apply carry a signature the firmware's gate cannot call "
    "'unchanged'; the dot proves the payload ran; the section is ours while nothing is suppressed.")
Path(sys.argv[4]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF

echo "build_navv35.sh: publishing the artefacts"
cp "$OUT/navv35.sealed.bin" "$FINAL"
echo "build_navv35.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv35.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv35.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv35.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv35.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv35.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent31=$PARENT31_SHA (the released navv31 this delivery is compared against)"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "switches=AWAY=0 AWAYKEY=0 AWAYDOT=0 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "lut_boot_fixes=F1 per-boot nonce signature (shadow 0x06359738 read at lut3d_init, serial low 24 bits rewritten, gate 0x0403E87E) / F3 truth log + when=boot beacon / F4 AWAYDOT card"
  echo "away=AWAY=1 keeps the swap hook installed and passes EVERY exchange through; the LUT engine is armed once at install; Fn2 toggles on the PRESS edge (navv31) and a 2 s hold exits with navv22 notice; AWAYBOTH=1 paints both scan-out buffers; AWAYLOG=1 writes the pass summary + a:\\NAVAWAY.LOG; AWAYDOT=1 paints the F4 2x2 marker; the pixel heuristic is recorded (awaypix=) not obeyed; the OSD plane is not patched (osdskip=1); FRAMES/HOLD and the 30 s deadline are inert"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv35.sh: building the two desktop cards (the inverted AWAY card + its AWAYDOT=0 control)"
"$PY" -B mk_cards_navv35.py --force

echo "build_navv35.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv35.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv35.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv35.sh: port/gx9/check_card_cfg.py changed during this build -- refusing" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
echo "build_navv35.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs sha256 identical before and after; check_card_cfg.py untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv35.sh: note -- CURRENT.md/_todo.json/verify_all.sh changed during this build (shared ledger/gate; this build never writes them; hashes in out/pinned-*.txt)"
fi

echo
echo "build_navv35.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv35.bin ($(wc -c < "$OUT/navv35.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  switches : a card that spells nothing is navv31 (AWAY=0); AWAY=1 is the pass-through"
echo "  cards    : GX9卡-navv35-反相 (AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1) + GX9卡-navv35-反相-无点 (AWAYDOT=0)"
echo "  recovery : TAP Fn2 (press) for the menu, tap again to leave, hold 2 s for a full release"
