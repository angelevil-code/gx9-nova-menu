#!/bin/sh
# build47.sh -- relink-only iteration build for navv47 (navv46's objects, one recompiled file).
# Mirrors build46.sh exactly; only the output names differ, plus the readelf dump the boot-guard
# suite needs to bound nova_boot_guard() (its symbol SIZE, which llvm-nm does not print).
# The deliverable is out/navv47.sealed.bin (copied to ../../../out/GX9LDR_NAVV47.BIN by publish47.sh).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"
[ -f "$OUT/gfx.o" ] || { echo "build47: no objects -- copy a built navv46/out first" >&2; exit 1; }
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
# navv47: navanav.c only.  Every other object is navv46's, byte for byte, and test_navv47_guard.py
# re-checks that against port/gx9/navv46/out/*.o.
OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/submit_guard.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/looks_grid.o $OUT/film_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"
KEEPS="-u p0_guard -u p9_guard -u sg_measure -u sg_changed -u sg_ctr -u sg_side_named
       -u sg_mask_of -u sg_exempt -u ui_toast_get
       -u ps_probe_run -u ps_reset -u ps_ok -u ps_case -u ps_apply -u ps_hs1 -u ps_hs2
       -u ps_flag0 -u ps_flag1 -u ps_flag2 -u ps_rej0 -u ps_rej1 -u ps_rej2
       -u ps_reg1 -u ps_reg2 -u ps_win -u ps_eep -u ps_ctr -u ps_mir -u ps_item -u ps_value
       -u ps_probe_done -u ps_report_line -u ps_log_write -u ps_log_bytes
       -u sg_menu_on -u sg_menu_snap -u sg_menu_diff -u sg_menu_rebase -u sg_menu_len
       -u sg_menu_addr -u sg_last_win -u sg_last_eep -u sg_last_ctr -u sg_last_mir
       -u p0_l2_submit_hs -u p0_l2_last_rej
       -u looks_grid_hit -u looks_grid_default_name -u looks_grid_card_names
       -u osd_off_installed -u osd_off_menu_state -u osd_off_menu_switches"
# navv47: the boot guard is a P0 path -- keep its symbols even though nothing outside entry()
# references them (the suites call them directly).
KEEPS="$KEEPS -u nova_boot_guard -u guard_class -u guard_window -u dec_bl -u guard_put -u guard_site -u guard_orig -u guard_patch"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv47.elf"
llvm-objcopy -O binary "$OUT/navv47.elf" "$OUT/navv47.raw.bin"
python -B - "$OUT/navv47.raw.bin" "$OUT/navv47.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
python -B ../../../kit/payload_seal.py seal "$OUT/navv47.bin" "$OUT/navv47.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1 >/dev/null
# the merge suite reads a disassembly TEXT file; generate it here so it can never be stale.
llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv47.elf" > "$OUT/navanav.disasm.txt"
llvm-nm "$OUT/navv47.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv47.elf" > "$OUT/navanav.size.txt"
# navv47: symbol sizes for the boot-guard suite (nova_boot_guard's extent, so "no fs_* call has its
# return address inside the guard" is a measured property, not a source-reading claim).
llvm-readelf -s "$OUT/navv47.elf" > "$OUT/navanav.readelf.txt"
echo "build47: $(wc -c < "$OUT/navv47.sealed.bin") B sealed, sha256 $(sha256sum "$OUT/navv47.sealed.bin" | cut -d' ' -f1)"
