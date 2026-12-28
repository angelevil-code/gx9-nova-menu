#!/bin/sh
# build79.sh -- navv79: navv78's no-task plate + live-view gate, name table widened to 12.
#
# WHAT NAVV79 CHANGES AGAINST NAVV78 (the name table only; paint/gate/erase/relay untouched)
#   T79_NSLOT 10 -> 12, T79_NLOOK 9 -> 11, T79_OFFI 9 -> 11.  Slots 9/10 are E100 / C800T and the
#   factory word OFF moves to slot 11 (eleven looks + OFF).  Slot 11 has no NOVALU11.BIN, so a
#   12-slot card treats it as the factory slot.  hold74.h's HOLD_LOOKS_MAX was already 12.
#
# WHAT THE ONE NEW BEHAVIOUR IS
#   toast79_frame() now reads ONE u16 (firmware UI-screen cell 0x05EC0B4C) per exchange and
#   paints only while it is 0x1001 (rec live view).  The first exchange that finds any other value
#   erases the rectangle it last painted, once, with alpha=0 into BOTH scan-out buffers.  TOASTGATE=0
#   disables the gate entirely and restores navv77's "always paint" behaviour.
#
# THE OBJECT SET IS THE DELIVERY.  This is navv68's object set with the task removed:
#
#   navanav.o        entry + read-only guard + CFG + log + hold_run()   (this directory)
#   hold74.o         the long-press RAM (packs, serials, cells) -- NO hold68_task, NO acre_tsk
#   lut_relay.S      the zero-stack relay: the key FSM + the live-section writer, one entry each
#   lut_hook.o       hook install + the relay's live pack pointer       navv65/68 + navv78 pointer
#   smp_sync.o/_asm  gx9_code_write(): IRQ lock + SMP publish          navv65, byte for byte
#   lut3d_lite.o     section layout + NOVA packer                       navv65, byte for byte
#   lut9.o lut_str.o lut_cfg.o                                          navv65, byte for byte
#   plat_gx9.o       plat layer (p_file_*, p_ticks, p_peek*)            navv65, byte for byte
#   payload_verify.o the GX9S trailer self-check                        navv65, byte for byte
#
# The ONLY firmware write in this payload is the 12 bytes at LUT_SITE (4-byte BL) + LUT_STUB
# (8-byte trampoline).  There is NO direct section writer and NO C-level call to 0x0403E990: the
# only apply call is the relay's tail `bx` on the camera's own apply path, and the only section
# written is the runtime pointer r0 that path hands in.
#
# THE ACCEPTANCE THIS BUILD MUST SATISFY (test_navv79_pure.py asserts it; this script gates the
# sources before the link):
#   * the linked image contains NO reference to acre_tsk (0x03FC2820) or dly_tsk (0x041B2F34):
#     not as a symbol, not as a `bl` target, not as a literal;
#   * exactly ONE site is patched, firmware RAM changes by exactly 12 bytes at boot;
#   * the relay's FSM is the only key reader, and the relay has no stack, no `bl` except the one
#     `bl toast79_frame` navv73 proved on hardware;
#   * navv78: the UI-screen cell 0x05EC0B4C / the value 0x1001 are in the sources, the paint reads
#     the cell as ONE u16 load, the erase uses the alpha=0 word, and the log carries
#     TOASTGATE/tgate=/tscreen=/tscr=/terase=.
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

# ---- gate 1: the TWELVE-name table (eleven looks + the factory word), each ^[A-Z0-9]{1,8}$ ----
python -B - <<'PY'
import re, sys
src = open("toast79.c", encoding="utf-8").read()
m = re.search(r"T79_NAMES\[T79_NSLOT\]\s*=\s*\{(.*?)\};", src, re.S)
if not m:
    sys.exit("build79: no T79_NAMES[T79_NSLOT] table in toast79.c")
names = re.findall(r'"([^"]*)"', m.group(1))
want = ["PORTRA4", "PORTRA8", "UMAX400", "250D", "500T", "TRIX400",
        "LCLASSIC", "KDKCHRM", "XPROTEAL", "E100", "C800T", "OFF"]
if names != want:
    sys.exit("build79: name table %r != %r" % (names, want))
bad = [n for n in names if not re.fullmatch(r"[A-Z0-9]{1,8}", n)]
if bad:
    sys.exit("build79: names outside ^[A-Z0-9]{1,8}$: %r" % (bad,))
for k, v in (("T79_NSLOT", 12), ("T79_NLOOK", 11), ("T79_OFFI", 11)):
    if not re.search(r"#define %s\s+%du" % (k, v), src):
        sys.exit("build79: %s is not %du" % (k, v))
hdr = open("toast79.h", encoding="utf-8").read()
for k, v in (("T79_WMAX", 97), ("T79_HMAX", 16), ("T79_STATE_WORDS", 24),
             ("T79_MAXC", 8), ("T79_VIS_W", 864), ("T79_VIS_H", 480), ("T79_STRIDE", 5120)):
    m2 = re.search(r"#define %s\s+(\d+)u" % k, hdr)
    if not m2 or int(m2.group(1)) != v:
        sys.exit("build79: %s is not %d" % (k, v))
font = open("font79.inc", encoding="utf-8").read()
if "#define FONT_N 37" not in font or "#define FONT5_COLS 5" not in font or "#define FONT3_COLS 3" not in font:
    sys.exit("build79: font79.inc is not the two-face table")
if "build79.sh re-derives" not in src:
    sys.exit("build79: toast79.c does not name THIS gate")
# ---- gate 2: the live-view gate is in the source with the ONE address/value pair -------------
if "#define T79_UI_SCREEN      0x05EC0B4Cu" not in hdr or \
   "#define T79_SCREEN_LIVE    0x1001u" not in hdr:
    sys.exit("build79: toast79.h does not define the UI-screen cell / the live-view value")
if "*(volatile const u16 *)T79_UI_SCREEN" not in src:
    sys.exit("build79: toast79.c does not read the UI-screen cell as ONE u16 load")
if "T79_GATE_OFF" not in src or "t79_erase" not in src:
    sys.exit("build79: toast79.c has no gate off-branch or no erase")
if "T79_TRANSPARENT" not in src:
    sys.exit("build79: the erase does not use the alpha=0 word")
nav = open("navanav.c", encoding="utf-8").read()
for k in ("TOASTGATE", "tgate=", "tscreen=0x", "tscr=0x", "terase="):
    if k not in nav:
        sys.exit("build79: navanav.c does not carry %r" % k)
print("build79: names OK (12: %s); plate 97x16 max; gate T79_UI_SCREEN/0x1001 in source"
      % " ".join(names))
PY
python -B tools/font79.py --check

for src in navanav hold74 sel68 tel68 lut_hook toast79 lut3d_lite lut9 lut_str lut_cfg smp_sync plat_gx9; do
  clang $CF -fstack-usage -c "$src.c" -o "$OUT/$src.o"
done
clang $CF -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang $CF -c lut_relay.S -o "$OUT/lut_relay.o"
clang $CF -c smp_sync.S -o "$OUT/smp_sync_asm.o"

# The KEEPS list is the symbol set the suites address by name.  Everything else is garbage
# collected; that is how "the binary contains no task-create call and no menu code" becomes a
# property of the link.
KEEPS="-u guard_ro -u guard_class -u guard_site -u guard_orig -u guard_patch -u guard_window
       -u dec_bw -u dec_bl -u enc_bw -u enc_bl
       -u toast79_boot -u toast79_frame -u toast79_config -u toast79_name -u g_t79
       -u hold74_config
       -u hold74_config_bad -u hold74_preload -u hold74_prepare -u hold74_start
       -u hold74_prepared -u hold74_loaded -u hold74_mask -u hold74_cur -u hold74_keys
       -u hold74_releases -u hold74_hits -u hold74_switches -u hold74_swfail -u hold74_nocycle
       -u hold74_frames -u hold74_maxhold -u hold74_hold_ms -u hold74_cycle -u hold74_hold_clamped
       -u hold74_key_bits -u hold74_sites -u hold74_off -u hold74_pack -u hold74_serial
       -u hold74_cell1
       -u sel68_parse -u sel68_note -u sel68_load -u sel68_store -u sel68_cell_word1
       -u sel68_selfile -u sel68_selbad -u sel68_selw -u sel68_seltry -u sel68_last_slot
       -u tel68_entry_read -u tel68_entry_reset -u tel68_task_start
       -u tel68_tick -u tel68_key -u tel68_switch -u tel68_hold -u tel68_flush
       -u lut3d_ram_init -u lut3d_look_preload -u lut3d_live_serial_prepare
       -u lut3d_live_sec -u lut3d_live_stop -u lut3d_live_start -u lut3d_hook_installed
       -u lut3d_relay -u lut3d_hook_install -u lut3d_site_word -u lut3d_stub_bytes
       -u lut3d_site2_enable -u lut3d_fast_enable -u lut3d_relay_config
       -u lut3d_hook_active -u lut3d_hook_why -u lut3d_relay_frames -u lut3d_relay_writes
       -u lut3d_relay_skips -u lut3d_relay_apfix -u lut3d_pack -u lut3d_identity_lut -u lut_str_build
       -u lut3d_sig_bytes -u lut3d_sig_serial -u lut3d_set_nonce"

OBJS="$OUT/navanav.o $OUT/hold74.o $OUT/toast79.o $OUT/sel68.o $OUT/tel68.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut3d_lite.o
      $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/smp_sync.o $OUT/smp_sync_asm.o
      $OUT/plat_gx9.o $OUT/payload_verify.o"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $KEEPS $OBJS -o "$OUT/navv79.elf"
llvm-objcopy -O binary "$OUT/navv79.elf" "$OUT/navv79.raw.bin"
python -B - "$OUT/navv79.raw.bin" "$OUT/navv79.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
python -B ../../../kit/payload_seal.py seal "$OUT/navv79.bin" "$OUT/navv79.sealed.bin" \
       --fw-ver 0x0151 --abi 1 --flags 1 >/dev/null
# the suites read these; generated here so they can never be a previous build's
llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv79.elf" > "$OUT/navanav.disasm.txt"
llvm-nm "$OUT/navv79.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv79.elf" > "$OUT/navanav.size.txt"
llvm-readelf -s "$OUT/navv79.elf" > "$OUT/navanav.readelf.txt"
llvm-readelf -r "$OUT/navv79.elf" > "$OUT/navanav.relocs.txt"
echo "build79: $(wc -c < "$OUT/navv79.sealed.bin") B sealed, sha256 $(sha256sum "$OUT/navv79.sealed.bin" | cut -d' ' -f1)"
