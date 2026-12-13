#!/bin/sh
# build48.sh -- navv48: the Luminol 864-wide UI with the three-level focus, on navv46.
#
# WHAT IT BUILDS (all sources are this directory's; repo/ is read, never written)
#   gfx_wide.c   the upstream renderer (repo/developer/src/gfx.c) compiled at SCR_W = 864.
#                It REPLACES gfx.o in the link -- every gfx.c symbol is defined there, once.
#   ui.c         the Luminol page: 864x480, header / L1 rail (180, or 40 when the list is
#                focused) / L2 rail (160) / list / footer, and the focus-dependent fills.
#   navanav.c    SCR_W = 864 (band buffer 864*48*4 = 165,888 B), no 720..863 fill block, and the
#                three-level focus state machine (L1/L2/LIST + EDIT).
#
# Everything else is navv46's source, unchanged.  The 37 objects that do not depend on either file
# are recompiled here anyway (a full build is the only honest way to produce the BIN), and
# check48.sh re-derives the "one file changed" claim from the sources, not from this script.
#
# Sources of the Luminol design: FuchaZ/gx9-nova-lab docs/analysis/Luminol-UI-2026-12-13.md 8.1/8.2
# /8.3 and out/fuchaz-1213/patches/0020-luminol-ui-wide-focus-2026-12-13.patch.  See
# reports/navv48-2026-12-13.md 8 for exactly what was copied, what was adapted to our page model,
# and what was written fresh.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
PY=${PY:-python}
OUT=out
SRC=../../../repo/developer/src

mkdir -p "$OUT"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build48: gfx.c     (upstream renderer, UNCHANGED) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build48: assets.c  (upstream fonts,    UNCHANGED) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"

# ---- assembly stubs (navv43's commands, unchanged) --------------------------------------------
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c lut_relay.S -o "$OUT/lut_relay.o"
python -B - "$OUT/lut_relay.o" <<'PYEOF'
import sys
p = sys.argv[1]
d = bytearray(open(p, "rb").read())
# the relay object is position-fixed by the linker script; nothing to do (navv43 did the same)
open(p, "wb").write(d)
PYEOF

# ---- C objects --------------------------------------------------------------------------------
# navv48's two changed translation units
clang $CF -fstack-usage -c gfx_wide.c -o "$OUT/gfx_wide.o"
clang $CF -fstack-usage -c ui.c       -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c  -o "$OUT/navanav.o"
# everything else: navv46's sources
clang $CF -fstack-usage -c "$SRC/assets.c"     -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c          -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c      -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c nav_pages_v8.c      -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c page0_live.c        -o "$OUT/page0_live.o"
clang $CF -fstack-usage -c page0_page.c        -o "$OUT/page0_page.o"
clang $CF -fstack-usage -c page9_live.c        -o "$OUT/page9_live.o"
clang $CF -fstack-usage -c pages_v11.c         -o "$OUT/pages_v11.o"
clang $CF -fstack-usage -c p23_page.c          -o "$OUT/p23_page.o"
clang $CF -fstack-usage -c nav_store_v4.c      -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c           -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c          -o "$OUT/mute_key.o"
clang $CF -fstack-usage -c mute_key2.c         -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c          -o "$OUT/smp_sync.o"
clang $CF -fstack-usage -c ui_queue.c          -o "$OUT/ui_queue.o"
clang $CF -fstack-usage -c eep_audit.c         -o "$OUT/eep_audit.o"
clang $CF -fstack-usage -c submit_guard.c      -o "$OUT/submit_guard.o"
clang $CF -fstack-usage -c whitelist.c         -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c        -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c          -o "$OUT/lut_hook.o"
clang $CF -fstack-usage -c lut9.c              -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c           -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c           -o "$OUT/lut_cfg.o"
clang $CF -fstack-usage -c looks_grid.c        -o "$OUT/looks_grid.o"
clang $CF -fstack-usage -c film_cfg.c          -o "$OUT/film_cfg.o"
clang $CF -fstack-usage -c cardgate.c          -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c            -o "$OUT/idgate.o"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S  -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

# ---- link ---------------------------------------------------------------------------------------
OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/looks_grid.o $OUT/film_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx_wide.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ui_row_box -u ui_preview_box -u ui_hints_box
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej
       -u looks_grid_hit -u looks_grid_default_name -u looks_grid_card_names
       -u osd_off_installed -u osd_off_menu_state -u osd_off_menu_switches"

ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv48.elf"
llvm-objcopy -O binary "$OUT/navv48.elf" "$OUT/navv48.raw.bin"
python -B - "$OUT/navv48.raw.bin" "$OUT/navv48.bin" <<'EOF'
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

# determinism: a second independent link must be byte-identical
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv48-b.elf"
llvm-objcopy -O binary "$OUT/navv48-b.elf" "$OUT/navv48-b.raw.bin"
python -B - "$OUT/navv48-b.raw.bin" "$OUT/navv48-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv48.bin" "$OUT/navv48-b.bin"
echo "build48: the two links are byte-identical"

python -B ../../../kit/payload_seal.py seal "$OUT/navv48.bin" "$OUT/navv48.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1 >/dev/null
python -B ../../../kit/payload_seal.py verify "$OUT/navv48.sealed.bin" --expect-fw 0x0151 --expect-abi 1 >/dev/null
python -B ../../../kit/payload_seal.py seal "$OUT/navv48.bin" "$OUT/navv48.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1 >/dev/null
cmp "$OUT/navv48.sealed.bin" "$OUT/navv48.sealed-b.bin"
echo "build48: seal is deterministic"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv48.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv48.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv48.elf" | sort > "$OUT/navanav.nm.txt"
# navv48's own suite also wants symbol SIZES (band_buf = 165,888 B is a requirement, not a comment)
llvm-nm -S "$OUT/navv48.elf" | sort > "$OUT/navanav.syms.txt"
llvm-size "$OUT/navv48.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build48: entry symbol is 0x$ENTRY_SYM, want 0x00a13008" >&2
  exit 1
fi
echo "build48: $(wc -c < "$OUT/navv48.sealed.bin" | tr -d ' ') B sealed, sha256 $(sha256sum "$OUT/navv48.sealed.bin" | cut -d' ' -f1)"
