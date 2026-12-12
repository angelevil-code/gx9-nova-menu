#!/bin/sh
# build_navv29.sh -- ONE command for the navv29 payload:
#
#   navv29 = navv26 (navv19 + LUT engine + exit + guard + PS probe, one card)
#          + the READ-ONLY LUT-consumer meter (CFG LUTINSTR=0/1, default 0)
#
# WHAT THE INSTRUMENT IS (reports/navv29-2026-12-12.md)
#   The GX9 splits the 3D-LUT section into a producer (0x041C7E80) and a consumer
#   (apply 0x0403E990 -> committer -> bank 0x040466C4 / staging 0x04046828), and the consumer is
#   statically only reachable from the display chain.  The one question the static work cannot
#   answer is H4: does a stills develop chain push its section anyway, through a runtime path?
#   LUTINSTR=1 answers it on hardware with three 4-byte B.W probes that ONLY COUNT: ap_calls,
#   up_calls, bnk_calls (plus per-unit counts, the distinct apply LRs and the last arguments), and
#   a menu-triggered "Snapshot" row that appends the three image pools + the staging buffer +
#   the counters to a:\NAVINSTR.LOG as a ph=before / ph=after pair.
#
#   READ-ONLY is the product: the relays are straight-line Thumb with no calls and no cache
#   instructions, the only firmware words written are the three probe branch words (restored by the
#   ONE release path), and every hook store targets this module's own BSS block.  check_navv29.py
#   R-group re-derives that from the linked disassembly; test_navv29_instr.py proves it at run time
#   (reference-vs-patched registers and memory) and with a whole-flight store audit.
#
# NOTHING ELSE CHANGES
#   With LUTINSTR=0 (the default) the flight is navv26's byte for byte: the same frame, the same
#   log, the same firmware patch words, the same store audit, the same card files -- except three
#   32-bit reads of the probe sites that restore a PREVIOUS instrument flight's leftovers (a write
#   happens only when a site holds exactly this build's B.W word).  test_navv29_equiv.py proves it.
#
# Baseline inputs: port/gx9/navv2..navv26 (including the LUT engine, the exit machinery and the
# guard), novahold, novanav, hookdraw and repo/ are manifest-gated the same way navv26 gated its
# parents: hashed before the build and again before it exits, and the build refuses to publish on
# any change.  The released BINs (novahold/novanav, navv2..navv26) are sha256-pinned before/after.
#
# Artefacts: out/GX9LDR_NAVV29.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV29.BIN
# (navv19's pack, byte-identical: the instrument adds no string to the language catalogue).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV29.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV29.BIN"

PARENT26="$NOVA/out/GX9LDR_NAVV26.BIN"
PARENT26_SHA=3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2
PARENT19="$NOVA/out/GX9LDR_NAVV19.BIN"
PARENT19_SHA=c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273

# everything released before this build
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN $NOVA/out/GX9LDR_NAVV21.BIN $NOVA/out/GX9LDR_NAVV22.BIN $NOVA/out/GX9LDR_NAVV23.BIN $NOVA/out/GX9LDR_NAVV24.BIN $NOVA/out/GX9LDR_NAVV25.BIN $NOVA/out/GX9LDR_NAVV26.BIN"
# The shared card checker and the release gate are NOT this build's to touch.
#   check_card_cfg.py  is pinned FATALLY: this build's card generator calls it.
#   verify_all.sh      is REPORTED, not fatal: the project has concurrent agents that add navv27/
#                      navv28 gates to it while this build runs, and this payload never writes it.
#                      The before/after hashes are printed so the change is visible either way.
# CURRENT.md / _todo.json are also not this build's to write, but they belong to the LONG-TASK
# LEDGER: other agents update them while this build runs, so they are only REPORTED.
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

shared() {
  ( cd "$NOVA"
    for f in $SHARED_FILES; do sha256sum "$f"; done )
}

watched() {
  ( cd "$NOVA"
    for f in $WATCH_FILES; do sha256sum "$f"; done )
}

echo "build_navv29.sh: hard constraint -- navv2..navv25/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
PINNED_BEFORE=$(pinned)
SHARED_BEFORE=$(shared)
WATCH_BEFORE=$(watched)
echo "build_navv29.sh: $(echo $GUARD_BINS | wc -w | tr -d ' ') released BINs pinned before = $(echo $GUARD_BEFORE | cut -c1-32)…"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv29.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv29.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv29.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv29.sh: protected source tree matches the pre-work manifest"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN|*NAVV3.BIN|*NAVV4.BIN|*NAVV5.BIN|*NAVV6.BIN|*NAVV7.BIN|*NAVV8.BIN|*NAVV9.BIN|*NAVV10.BIN|*NAVV11.BIN|*NAVV12.BIN|*NAVV13.BIN|*NAVV14.BIN|*NAVV15.BIN|*NAVV16.BIN|*NAVV17.BIN|*NAVV18.BIN|*NAVV19.BIN|*NAVV20.BIN|*NAVV21.BIN|*NAVV22.BIN|*NAVV23.BIN|*NAVV24.BIN|*NAVV25.BIN|*NAVV26.BIN|*NAVV27.BIN|*NAVV28.BIN)
    echo "build_navv29.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

for p in "$PARENT26" "$PARENT19"; do
  if [ ! -f "$p" ]; then echo "build_navv29.sh: missing parent artefact $p" >&2; exit 1; fi
done
now26=$(sha256sum "$PARENT26" | cut -d' ' -f1)
if [ "$now26" != "$PARENT26_SHA" ]; then
  echo "build_navv29.sh: $PARENT26 is not the navv26 this payload was compared against" >&2
  echo "build_navv29.sh:   want $PARENT26_SHA" >&2
  echo "build_navv29.sh:   got  $now26" >&2
  exit 1
fi
now19=$(sha256sum "$PARENT19" | cut -d' ' -f1)
[ "$now19" = "$PARENT19_SHA" ] || {
  echo "build_navv29.sh: navv19 BIN changed ($now19 != $PARENT19_SHA)" >&2; exit 1; }
echo "build_navv29.sh: parents -- navv26 $now26 / navv19 $now19"

echo "build_navv29.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv29.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv29.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv29.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv29.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv29.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv29.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv29.sh: assembling the SMP broadcast, the MUTEKEY=2 thunk and the ZERO-STACK LUT relay"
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

echo "build_navv29.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages"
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
echo "build_navv29.sh: compiling the navv21 strength modules (lut9.c = upstream lutc.c, lut_str, lut_cfg)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv29.sh: compiling the READ-ONLY instrument (nav_instr.c) + its three relays"
clang $CF -fstack-usage -c nav_instr.c -o "$OUT/nav_instr.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c nav_instr_relay.S -o "$OUT/nav_instr_relay.o"
"$PY" -B - "$OUT/nav_instr_relay.o" <<'PYEOF'
import re, subprocess, sys
d = subprocess.run(["llvm-objdump", "-d", "--triple=thumbv7a-none-eabi", sys.argv[1]],
                   capture_output=True, text=True).stdout
body = [ln for ln in d.splitlines() if re.match(r"\s+[0-9a-f]+:\s", ln)]
bad = [ln for ln in body if re.search(r"\b(bl|blx|bx|svc|smc|mcr|mcrr|mrc|cps|ldrex|strex)\b", ln)]
if bad:
    sys.exit("nav_instr_relay.S calls/branches out or touches CP15:\n" + "\n".join(bad[:4]))
pushes = [ln for ln in body if re.search(r"\bpush", ln)]
pops = [ln for ln in body if re.search(r"\bpop", ln)]
if len(pushes) != 4 or len(pops) != 2:
    sys.exit("nav_instr_relay.S stack profile changed: %d push / %d pop (want 4/2)" % (len(pushes), len(pops)))
if any(re.search(r"sub\s+sp|add\s+sp", ln) for ln in body if "#0x20" not in ln):
    sys.exit("nav_instr_relay.S moves SP outside the displaced sub sp,#0x20")
if any(re.search(r"str\w*\s+r\d+, \[r[01456789]", ln) for ln in body):
    sys.exit("nav_instr_relay.S stores through a register it must not write through")
print("  nav_instr_relay.S: %d instructions, no calls, stack profile 4 push / 2 pop" % len(body))
PYEOF
echo "build_navv29.sh: compiling the two surviving gates (cardgate.c / idgate.c)"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv29.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/nav_instr.o $OUT/nav_instr_relay.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej\n       -u nav_instr_relay_apply -u nav_instr_relay_upload -u nav_instr_relay_bank"
echo "build_navv29.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv29.elf"
llvm-objcopy -O binary "$OUT/navv29.elf" "$OUT/navv29.raw.bin"
"$PY" -B - "$OUT/navv29.raw.bin" "$OUT/navv29.bin" <<'EOF'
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
echo "build_navv29.sh: image $(wc -c < "$OUT/navv29.bin" | tr -d ' ') B"
echo "build_navv29.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv29-b.elf"
llvm-objcopy -O binary "$OUT/navv29-b.elf" "$OUT/navv29-b.raw.bin"
"$PY" -B - "$OUT/navv29-b.raw.bin" "$OUT/navv29-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv29.bin" "$OUT/navv29-b.bin"
echo "build_navv29.sh: the two links are byte-identical ($(sha256sum "$OUT/navv29.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv29.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv29.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv29.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv29.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv29.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv29.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv29.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv29.bin" "$OUT/navv29.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv29.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv29.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv29.bin" "$OUT/navv29.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv29.sealed.bin" "$OUT/navv29.sealed-b.bin"

echo "build_navv29.sh: the language pack is navv19's, byte-identical (the instrument adds no pack entry)"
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
print("  NOVALANG_NAVV29.BIN <- NOVALANG_NAVV19.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv29.sh: static checks (check_navv29.py)"
"$PY" -B check_navv29.py --elf "$OUT/navv29.elf" --bin "$OUT/navv29.bin" \
      --sealed "$OUT/navv29.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv29.sh: LUTINSTR=0 is navv26, byte for byte (frame/log/sites/stores/files)"
"$PY" -B test_navv29_equiv.py --bin "$OUT/navv29.sealed.bin" --parent "$PARENT26"
echo "build_navv29.sh: the instrument -- read-only proof, counters, snapshot format, release"
"$PY" -B test_navv29_instr.py --bin "$OUT/navv29.sealed.bin" --elf "$OUT/navv29.elf" \
      --nm "$OUT/navanav.nm.txt"

echo "build_navv29.sh: the PARENT suites, unmodified, on this BIN (navv19..navv26)"
"$PY" -B - "$OUT/navv29.sealed.bin" "$OUT/navanav.nm.txt" <<'PYEOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
if len(raw) != want + 40:
    sys.exit("not the sealed artefact")
print("  parent suites run against %s (%d B)" % (sys.argv[1], len(raw)))
PYEOF
sh run_parents.sh "$OUT/navv29.sealed.bin" "$OUT/navanav.nm.txt"

echo "build_navv29.sh: publishing the artefacts"
cp "$OUT/navv29.sealed.bin" "$FINAL"
echo "build_navv29.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"

{
  echo "build_navv29.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv29.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv29.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv29.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv29.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent26=$PARENT26_SHA parent19=$PARENT19_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "switches=LUTINSTR=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 EXITWATCH=1 UNINSTALL=0 (REAL=1 IDGATE=1 SAFE=1 are navv19's product defaults)"
  echo "release_path=nova_release_run()/nova_release_finish(); 4 triggers Fn2/menu/watchdog/hard + budget/first-frame/install-fail"
  echo "lut=two sites 0x0403F31E (bl) + 0x0403F7B6 (b.w) -> one trampoline 0x03E9F0EC -> lut_relay.S (zero stack), LR split at 0x0403E07A"
  echo "instrument=LUTINSTR probes 0x0403E990/0x04046828/0x040466C4 -> B.W -> trampolines 0x03E9F0C8/+0D0/+0D8 -> nav_instr_relay.S (read-only: own BSS only); snapshot -> a:\\NAVINSTR.LOG"
  echo "guard_regions=WIN 0x06137C90+0x4740 (contains MIR 0x0613B518+0x664) + EEP 0x03EAF000+0x664 + CTR 0x03E9F100+0x20"
  echo "pstyle_region=4th audit region 0x05EB0000+0x9800, enabled only by PSTYLE_PROBE=1"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv29.sh: building the two desktop cards (instrument + all-off)"
"$PY" -B mk_cards_navv29.py --force

echo "build_navv29.sh: hard constraint re-check -- protected sources, the released BINs and the shared files"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv29.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv29.sh: a released BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
PINNED_AFTER=$(pinned)
if [ "$PINNED_AFTER" != "$PINNED_BEFORE" ]; then
  echo "build_navv29.sh: port/gx9/check_card_cfg.py changed during this build -- refusing" >&2
  echo "$PINNED_AFTER" > "$OUT/pinned-after.txt"
  echo "$PINNED_BEFORE" > "$OUT/pinned-before.txt"
  diff -u "$OUT/pinned-before.txt" "$OUT/pinned-after.txt" >&2 || true
  exit 1
fi
SHARED_AFTER=$(shared)
if [ "$SHARED_AFTER" != "$SHARED_BEFORE" ]; then
  echo "build_navv29.sh: note -- verify_all.sh changed during this build (a concurrent agent's"
  echo "  gate, never written by this payload).  before: $SHARED_BEFORE"
  echo "  after : $SHARED_AFTER"
  { echo "shared-before: $SHARED_BEFORE"; echo "shared-after: $SHARED_AFTER"; } >> "$OUT/build-info.txt"
fi
echo "build_navv29.sh: protected tree unchanged; $(echo $GUARD_BINS | wc -w | tr -d ' ') parent BINs sha256 identical before and after; check_card_cfg.py untouched"
if [ "$(watched)" != "$(echo "$WATCH_BEFORE")" ]; then
  echo "build_navv29.sh: note -- CURRENT.md/_todo.json changed during this build (the long-task ledger is shared; this build never writes them)"
fi

echo
echo "build_navv29.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv29.bin ($(wc -c < "$OUT/navv29.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  switches : a card that spells nothing gets LUT off, guard off, probe off, watchdog on"
echo "  cards    : GX9卡-拍照LUT仪表 (LUTINSTR=1 LUTHOOK=1 LUTSTR=4 REAL=0) + GX9卡-navv29-全关"
echo "  recovery : the Exit NOVA row, pulling the card (watchdog), or BACK+AFAE for 2 s"
