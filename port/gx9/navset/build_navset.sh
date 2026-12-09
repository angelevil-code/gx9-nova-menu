#!/bin/sh
# build_navset.sh -- one command for the GX9 native-settings closed-loop payload:
# out/GX9LDR_NAVSET.BIN.
#
#   sh port/gx9/navset/build_navset.sh
#
# WHAT IT BUILDS
#   A payload that runs from the card-mount callback, dumps G_BLOCK and page 0's row table,
#   performs three LEVEL-0 dispatcher reads (item 0x0C, item 0x03, page-0 row 0's id), and -- only
#   when the card says L2SET=1 -- reads the current Aspect Ratio from mirror+0x48C, writes another
#   value through the firmware's own level-2 dispatcher, reads it back, restores the old value and
#   reports l2ok=0/1.  L2SET=0 (the default) never makes a level-2 call.  Every log line is written
#   before the next dangerous step (truncate-write, PAYLOAD-RULES 8).
#
# HARD CONSTRAINT: the 9 released BINs and repo/ are INPUTS.  This script hashes them before it
# starts, re-checks them before it exits, and writes out/GX9LDR_NAVSET.BIN only.  The other
# payload directories are snapshotted and every change is printed, but a change there is recorded
# as "another session is working in them" (navv7/navv8 are being written today) -- it is not a
# failure, because this payload reads none of their files.  repo/ and the 9 BINs have no escape
# hatch.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
# PYTHONDONTWRITEBYTECODE / -B: importing navprobe's harness must not create a __pycache__ inside a
# protected directory.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
FINAL="$NOVA/out/GX9LDR_NAVSET.BIN"
# the 9 released artefacts (the gate navv6 shipped with, unchanged)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN"
# newer artefacts: hashed for the record only (another session may rebuild them)
EXTRA_BINS="$NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVPROBE.BIN"
# every payload directory this build only READS (snapshot + report, not a gate)
PROTECTED_DIRS="port/gx9/navprobe port/gx9/navprobe2 port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

echo "build_navset.sh: hard constraint -- the 9 released BINs + repo/ are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
EXTRA_BEFORE=$(sha256sum $EXTRA_BINS 2>/dev/null | awk '{print $1}' | tr '\n' ' ')
echo "build_navset.sh: protected BIN sha256 before = $GUARD_BEFORE"

# path/size/mtime of every source file the payload does not read.  out* and __pycache__ are pruned:
# a payload's own out/ is a build artefact that other builds refresh, so putting it in the baseline
# makes this build fail on ORDER, not on content.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}
repo_manifest() {
  ( cd "$NOVA"; find repo \( -name 'out*' -o -name '__pycache__' \) -prune -o \
      -type f -printf '%p\t%s\t%T@\n' | sort )
}
if [ "${NAVSET_REBASE:-0}" = "1" ] && [ -f "$OUT/protected-before.txt" ]; then
  echo "build_navset.sh: NAVSET_REBASE=1 -- re-baselining the payload-source snapshot"
  manifest > "$OUT/protected-before.txt"
fi
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navset.sh: snapshot taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') payload files"
else
  echo "build_navset.sh: snapshot $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if [ ! -f "$OUT/repo-before.txt" ]; then
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_navset.sh: repo/ snapshot taken now -- $(wc -l < "$OUT/repo-before.txt" | tr -d ' ') files"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navset.sh: repo/ changed since the snapshot -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
CONCURRENT=0
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navset.sh: NOTE another session changed a protected payload directory:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  echo "build_navset.sh: snapshot re-taken (the change is listed above and in build-info.txt)"
  CONCURRENT=1
fi
echo "build_navset.sh: repo/ matches the snapshot; payload sources snapshotted ($([ "$CONCURRENT" = 1 ] && echo "concurrent edits seen" || echo "quiet"))"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV*|*NAVPROBE*)
    echo "build_navset.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navset.sh: compiling the payload + the platform layer"
clang $CF -fstack-usage -c navset.c -o "$OUT/navset.o"
clang $CF -fstack-usage -c plat_navset.c -o "$OUT/plat_navset.o"

echo "build_navset.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navset.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navset.o" "$OUT/plat_navset.o" -o "$OUT/navset.elf"
llvm-objcopy -O binary "$OUT/navset.elf" "$OUT/navset.raw.bin"
"$PY" -B - "$OUT/navset.raw.bin" "$OUT/navset.bin" <<'EOF'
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
echo "build_navset.sh: image $(wc -c < "$OUT/navset.bin" | tr -d ' ') B"

echo "build_navset.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navset.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navset.o" "$OUT/plat_navset.o" -o "$OUT/navset-b.elf"
llvm-objcopy -O binary "$OUT/navset-b.elf" "$OUT/navset-b.raw.bin"
"$PY" -B - "$OUT/navset-b.raw.bin" "$OUT/navset-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("second link: no GXLD")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("second link: size word mismatch")
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
EOF
cmp "$OUT/navset.bin" "$OUT/navset-b.bin"
echo "build_navset.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navset.elf" > "$OUT/navset.disasm.txt"
llvm-readelf -s -S -l "$OUT/navset.elf" > "$OUT/navset.readelf.txt"
llvm-nm "$OUT/navset.elf" | sort > "$OUT/navset.nm.txt"
llvm-size "$OUT/navset.elf" > "$OUT/navset.size.txt"

echo "build_navset.sh: static contract (layout / write surface / no takeover / L2SET structure)"
"$PY" -B check_navset.py --elf "$OUT/navset.elf" --bin "$OUT/navset.bin" \
  --disasm "$OUT/navset.disasm.txt" --readelf "$OUT/navset.readelf.txt" \
  --su "$OUT/navset.su" --su "$OUT/plat_navset.su"

echo "build_navset.sh: the payload under unicorn -- mock dispatcher + the REAL firmware dispatcher"
"$PY" -B test_navset_unicorn.py --bin "$OUT/navset.bin"

echo "build_navset.sh: the two card configs must pass the shared checker"
"$PY" -B "$GX9/check_card_cfg.py" "$HERE/card/GX9卡-设置读取/NAVSET.CFG"
"$PY" -B "$GX9/check_card_cfg.py" "$HERE/card/GX9卡-设置闭环/NAVSET.CFG"

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navset.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
EXTRA_AFTER=$(sha256sum $EXTRA_BINS 2>/dev/null | awk '{print $1}' | tr '\n' ' ')
cp "$OUT/navset.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navset.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")

# operator cards: the two folders live on the Desktop; refresh their GX9LDR.BIN when they exist
DESKTOP_CARDS=""
for d in "$HOME/Desktop/GX9卡-设置读取" "$HOME/Desktop/GX9卡-设置闭环"; do
  if [ -d "$d" ]; then
    cp "$FINAL" "$d/GX9LDR.BIN"
    DESKTOP_CARDS="$DESKTOP_CARDS $d"
  fi
done

{
  echo "payload=NOVA-GX9 NAVSET -- native-settings closed loop (read -> write -> read -> restore)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navset.size.txt")"
  echo "stack=$(cat "$OUT/navset.su" "$OUT/plat_navset.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "gblock=0613B0E0/2C (page@0 item@2 value@4 level@A table@C)"
  echo "dispatcher=04270042 (call 04270043, Thumb); identity gate = first word 2DE9F041"
  echo "page0=05EB08E0/100 (32 rows, 0xFFFF terminator); aspect row id 000C sub 05EB0E98"
  echo "readback=0613811C = mirror+48C (written by 0x040163CE, read by 0x04016332)"
  echo "level0=3 reads always (L2SET=0/1); level-2 calls only with L2SET=1 (max 3: write v1, restore v0, retry)"
  echo "config=a:\\\\NAVSET.CFG (fallback a:\\\\NOVAHOLD.CFG); log=a:\\\\NAVSET.LOG"
  echo "tools=check_navset.py, test_navset_unicorn.py (mock dispatcher + REAL dispatcher section), check_card_cfg.py"
  echo "cards=$HERE/card/GX9卡-设置读取, $HERE/card/GX9卡-设置闭环${DESKTOP_CARDS:+ (refreshed:$DESKTOP_CARDS)}"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "extra_bins_before=$EXTRA_BEFORE"
  echo "extra_bins_after=$EXTRA_AFTER"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navset.sh: hard constraint re-check (9 BINs + repo/ strict, payload dirs reported)"
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navset.sh: repo/ changed DURING this build -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navset.sh: WARNING another session changed a protected payload directory during this build:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  CONCURRENT=1
fi
echo "concurrent_edits=$CONCURRENT" >> "$OUT/build-info.txt"
echo "protected_bins_unchanged=1" >> "$OUT/build-info.txt"
[ "$EXTRA_BEFORE" = "$EXTRA_AFTER" ] || echo "extra_bins_changed=1" >> "$OUT/build-info.txt"
echo "build_navset.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navset.sh: repo/ unchanged; payload directories: $([ "$CONCURRENT" = 1 ] && echo "concurrent edits recorded (see build-info.txt)" || echo "unchanged")"

echo
echo "build_navset.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navset.disasm.txt $OUT/navset.readelf.txt"
echo "  cards    : card/GX9卡-设置读取 (L2SET=0) and card/GX9卡-设置闭环 (L2SET=1)"
echo "  next     : a:\\\\GX9LDR.BIN + a:\\\\NAVSET.CFG; copy a:\\\\NAVSET.LOG back"
