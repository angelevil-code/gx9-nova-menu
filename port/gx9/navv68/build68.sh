#!/bin/sh
# build68.sh -- navv68: ONE live-view hook + the long-press look switcher.
#
# THE OBJECT SET IS THE DELIVERY.  This is navv65's LUTMODE=0 shape (the one the 2026-12-14
# hardware showed colours the finder) plus hold68:
#
#   navanav.o        entry + read-only guard + CFG + log + hold_run()   (this directory)
#   hold68.o         the ONE task: key read, long-press FSM, RAM-only pack swap  (this directory)
#   lut_hook.o       hook install + the relay's RAM pack                navv65 + the navv68 pack API
#   lut_relay.S      the zero-stack relay: writes the LIVE section r0  navv65, byte for byte
#   smp_sync.o/_asm  gx9_code_write(): IRQ lock + SMP publish          navv65, byte for byte
#   lut3d_lite.o     section layout + NOVA packer                       navv65, byte for byte
#   lut9.o lut_str.o lut_cfg.o                                          navv65, byte for byte
#   plat_gx9.o       plat layer (p_file_*, p_ticks, p_peek*)            navv65, byte for byte
#   payload_verify.o the GX9S trailer self-check                        navv65, byte for byte
#
# The ONLY firmware write in this payload is the 12 bytes at LUT_SITE (4-byte BL) + LUT_STUB
# (8-byte trampoline).  There is NO direct section writer and NO C-level call to 0x0403E990: the
# only apply call is the relay's tail `bx` on the camera's own apply path, and the only section
# written is the runtime pointer r0 that path hands in.  The 2026-12-14 hardware proved the
# hard-coded-section route does not colour the finder.
#
# The seal (kit/payload_seal.py, --fw-ver 0x0151 --abi 1 --flags 1) is navv50's; the trailer is the
# same 40 bytes, so an operator's "is this our file" check and the payload's own check agree.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
. ../../../tools/env.sh
OUT=out
mkdir -p "$OUT"
CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -fno-optimize-sibling-calls -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

for src in navanav hold68 sel68 tel68 lut_hook lut3d_lite lut9 lut_str lut_cfg smp_sync plat_gx9; do
  clang $CF -fstack-usage -c "$src.c" -o "$OUT/$src.o"
done
clang $CF -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang $CF -c lut_relay.S -o "$OUT/lut_relay.o"
clang $CF -c smp_sync.S -o "$OUT/smp_sync_asm.o"

# The KEEPS list is the symbol set the suites address by name.  Everything else is garbage
# collected; that is how "the binary contains no menu code and no code-write module" becomes a
# property of the link.
KEEPS="-u guard_ro -u guard_class -u guard_site -u guard_orig -u guard_patch -u guard_window
       -u dec_bw -u dec_bl -u enc_bw -u enc_bl
       -u hold68_config -u hold68_preload -u hold68_arm -u hold68_start -u hold68_tick
       -u hold68_loaded -u hold68_mask -u hold68_cur -u hold68_presses -u hold68_releases
       -u hold68_hits -u hold68_switches -u hold68_swfail -u hold68_nocycle
       -u hold68_commit_rc -u hold68_task_id -u hold68_acre_rc -u hold68_task_booted
       -u hold68_hold_ms -u hold68_hold_clamped -u hold68_key_reads -u hold68_look_pack
       -u hold68_sites -u hold68_off -u hold68_key_bits
       -u sel68_parse -u sel68_note -u sel68_load -u sel68_store
       -u sel68_selfile -u sel68_selbad -u sel68_selw -u sel68_seltry -u sel68_last_slot
       -u tel68_entry_read -u tel68_entry_reset -u tel68_task_start
       -u tel68_tick -u tel68_key -u tel68_switch -u tel68_hold -u tel68_flush
       -u lut3d_ram_init -u lut3d_look_preload -u lut3d_live_commit
       -u lut3d_live_sec -u lut3d_live_stop -u lut3d_live_start -u lut3d_hook_installed
       -u lut3d_relay -u lut3d_hook_install -u lut3d_site_word -u lut3d_stub_bytes
       -u lut3d_site2_enable -u lut3d_fast_enable -u lut3d_relay_config
       -u lut3d_hook_active -u lut3d_hook_why -u lut3d_relay_frames -u lut3d_relay_writes
       -u lut3d_relay_skips -u lut3d_relay_apfix -u lut3d_pack -u lut3d_identity_lut -u lut_str_build
       -u lut3d_sig_bytes -u lut3d_sig_serial"

OBJS="$OUT/navanav.o $OUT/hold68.o $OUT/sel68.o $OUT/tel68.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut3d_lite.o
      $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/smp_sync.o $OUT/smp_sync_asm.o
      $OUT/plat_gx9.o $OUT/payload_verify.o"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv68.elf"
llvm-objcopy -O binary "$OUT/navv68.elf" "$OUT/navv68.raw.bin"
python -B - "$OUT/navv68.raw.bin" "$OUT/navv68.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
python -B ../../../kit/payload_seal.py seal "$OUT/navv68.bin" "$OUT/navv68.sealed.bin" \
       --fw-ver 0x0151 --abi 1 --flags 1 >/dev/null
# the suites read these; generated here so they can never be a previous build's
llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv68.elf" > "$OUT/navanav.disasm.txt"
llvm-nm "$OUT/navv68.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv68.elf" > "$OUT/navanav.size.txt"
llvm-readelf -s "$OUT/navv68.elf" > "$OUT/navanav.readelf.txt"
echo "build68: $(wc -c < "$OUT/navv68.sealed.bin") B sealed, sha256 $(sha256sum "$OUT/navv68.sealed.bin" | cut -d' ' -f1)"
