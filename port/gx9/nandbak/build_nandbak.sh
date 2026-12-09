#!/bin/sh
# build_nandbak.sh -- one command for the GX9 read-only factory-partition backup: 
# out/GX9LDR_NANDBACKUP.BIN.
#
#   sh port/gx9/nandbak/build_nandbak.sh
#
# WHAT IT BUILDS
#   A payload that runs from the card-mount callback and, only when the card says NANDBAK=1, calls
#   the firmware's own logical NAND read (0x041FFECE, Thumb, called through 0x041FFECF) for ten
#   calibration/identity partitions, computes the IEEE CRC32 of each, keeps the first 64 bytes of
#   each in the log, and (FULL=1, default) writes each raw partition to its own 8.3 file.  It does
#   not install a hook, does not touch the screen, does not store one byte of camera memory, and
#   contains no NAND program/erase entry at all.
#
# HARD CONSTRAINT: navv2/, navv3/, navv4/, navv5/, navprobe/, novahold/, novanav/, hookdraw/,
# repo/ and the nine released BINs are INPUTS.  The nine BINs and repo/ are hashed before and
# after and a change aborts the build; the payload directories are snapshotted and any change is
# printed and recorded as concurrent_edits= (the same policy navprobe shipped with, because other
# sessions edit those directories while this one builds).
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
FINAL="$NOVA/out/GX9LDR_NANDBACKUP.BIN"

# the nine released artefacts (port/gx9/navv6/test_navv6_guard.py PINNED, unchanged since navv5)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN"
GUARD_SHA="$NOVA/port/gx9/nandbak/guard-bins.sha256"
# every directory this build only READS (the framework it was copied from, the SDK header, repo)
PROTECTED_DIRS="port/gx9/navprobe port/gx9/navv5 port/gx9/sdk repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# path/size/mtime of every source file this payload reads.  out* and __pycache__ are pruned: a
# payload's own out/ is a build artefact that other builds refresh, so keeping it in the baseline
# makes the build fail on ORDER, not on content (the navv4 lesson, 2026-12-08).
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

echo "build_nandbak.sh: hard constraint -- navprobe/navv5/sdk/repo are inputs, the 9 BINs are pinned"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ -f "$GUARD_SHA" ]; then
  if ! sha256sum $GUARD_BINS | cmp -s - "$GUARD_SHA"; then
    echo "build_nandbak.sh: a released BIN does not match guard-bins.sha256 -- refusing" >&2
    sha256sum $GUARD_BINS | diff -u "$GUARD_SHA" - >&2 || true
    exit 1
  fi
  echo "build_nandbak.sh: the 9 released BINs match guard-bins.sha256"
else
  sha256sum $GUARD_BINS > "$GUARD_SHA"
  echo "build_nandbak.sh: guard-bins.sha256 created"
fi
echo "build_nandbak.sh: protected BIN sha256 before = $GUARD_BEFORE"

CONCURRENT=0
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_nandbak.sh: snapshot taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') payload files, $(wc -l < "$OUT/repo-before.txt" | tr -d ' ') repo files"
else
  echo "build_nandbak.sh: snapshot $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_nandbak.sh: repo/ changed since the snapshot -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_nandbak.sh: WARNING another session changed a protected payload directory:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  echo "build_nandbak.sh: snapshot re-taken (the change is listed above and in build-info.txt)"
  CONCURRENT=1
fi
echo "build_nandbak.sh: repo/ matches the snapshot; payload sources snapshotted ($([ "$CONCURRENT" = 1 ] && echo "concurrent edits seen" || echo "quiet"))"

# the platform header must stay byte-identical to the one the flown payloads use
if ! cmp -s plat_gx9.h "$GX9/navv5/plat_gx9.h"; then
  echo "build_nandbak.sh: plat_gx9.h differs from navv5/plat_gx9.h -- refusing" >&2; exit 1
fi
echo "build_nandbak.sh: plat_gx9.h == navv5/plat_gx9.h ($(sha256sum plat_gx9.h | cut -d' ' -f1))"

case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVPROBE*)
    echo "build_nandbak.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

# -O0, deliberately: at -O1 clang emits IT blocks (e.g. sb_c's `itttt ne` around an `ldrd`), and
# unicorn 2.1.4 mis-models the flag update of the `subs` that follows such a block (it runs the
# emit loop in sb_d forever).  The payload itself is correct -- but we refuse to ship an image that
# the offline emulator cannot reproduce, so the tested image and the shipped image are the same
# -O0 build.  check_nandbak.py asserts the image contains no IT instruction at all.
CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O0 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_nandbak.sh: compiling the payload + the read-only platform layer"
clang $CF -fstack-usage -c nandbak.c -o "$OUT/nandbak.o"
clang $CF -fstack-usage -c plat_nandbak.c -o "$OUT/plat_nandbak.o"

echo "build_nandbak.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T nandbak.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/nandbak.o" "$OUT/plat_nandbak.o" -o "$OUT/nandbak.elf"
llvm-objcopy -O binary "$OUT/nandbak.elf" "$OUT/nandbak.raw.bin"
"$PY" -B - "$OUT/nandbak.raw.bin" "$OUT/nandbak.bin" <<'EOF'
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
echo "build_nandbak.sh: image $(wc -c < "$OUT/nandbak.bin" | tr -d ' ') B"

echo "build_nandbak.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T nandbak.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/nandbak.o" "$OUT/plat_nandbak.o" -o "$OUT/nandbak-b.elf"
llvm-objcopy -O binary "$OUT/nandbak-b.elf" "$OUT/nandbak-b.raw.bin"
"$PY" -B - "$OUT/nandbak-b.raw.bin" "$OUT/nandbak-b.bin" <<'EOF'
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
cmp "$OUT/nandbak.bin" "$OUT/nandbak-b.bin"
echo "build_nandbak.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/nandbak.elf" > "$OUT/nandbak.disasm.txt"
llvm-readelf -s -S -l "$OUT/nandbak.elf" > "$OUT/nandbak.readelf.txt"
llvm-nm "$OUT/nandbak.elf" | sort > "$OUT/nandbak.nm.txt"
llvm-size "$OUT/nandbak.elf" > "$OUT/nandbak.size.txt"

echo "build_nandbak.sh: static contract (layout / ONE NAND entry / no store / no write or erase)"
"$PY" -B check_nandbak.py --elf "$OUT/nandbak.elf" --bin "$OUT/nandbak.bin" \
  --disasm "$OUT/nandbak.disasm.txt" --readelf "$OUT/nandbak.readelf.txt" --nm "$OUT/nandbak.nm.txt" \
  --su "$OUT/nandbak.su" --su "$OUT/plat_nandbak.su"

echo "build_nandbak.sh: the offline truth (function at 0x041FFECE, partition addresses, CRC gate, CFG)"
"$PY" -B test_nandbak_offline.py --card "card/GX9卡-NAND备份/NOVAHOLD.CFG" --bin "$OUT/nandbak.bin"

echo "build_nandbak.sh: the payload itself, under unicorn, against the real partition bytes"
"$PY" -B test_nandbak.py --bin "$OUT/nandbak.bin"

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_nandbak.sh: a released BIN changed during this build -- refusing" >&2
  exit 1
fi
cp "$OUT/nandbak.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/nandbak.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NANDBACKUP -- read-only factory-partition backup (CRC32 + head64 + raw file)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/nandbak.size.txt")"
  echo "stack=$(cat "$OUT/nandbak.su" "$OUT/plat_nandbak.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "nand_read=0x041FFECE code / 0x041FFECF pointer (Thumb); bounds 0x40000000..0x470C0000, 512-byte sectors"
  echo "plan=10 partitions, 0x1C0000 B: postboot3 40B80000/20000 | eep_ow_a 40DA0000/20000 | eep_ow_b 40DC0000/20000 | eep_adj 40DE0000/20000 | eep_fix 40E00000/20000 | ninsho_db 42440000/A0000 | eep_net_a 42520000/20000 | eep_net_b 42540000/20000 | wifi_info 42560000/20000 | nfc_info 42580000/20000"
  echo "gate=postboot3 IEEE CRC32 0x989B8927 (offline source of the value: out/gx9_dec/07_postboot3.bin)"
  echo "log=a:\\\\NOVAHOLD.LOG (2 truncate-writes: header+plan, then the results; per block: name/logical/len/crc32/head64)"
  echo "files=FULL=1 (default) writes a:\\\\NBPOST3.BIN ... one raw partition each, 8.3, one open + sequential writes"
  echo "readonly=no p_poke*/probe_store32/p_code_patch in the image; no NAND erase (0x041FFFA4) or command (0x041FFB1A) constant"
  echo "display=none: the payload installs nothing and returns"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_nandbak.sh: hard constraint re-check (9 BINs + repo/ strict, payload dirs reported)"
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_nandbak.sh: repo/ changed DURING this build -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_nandbak.sh: WARNING another session changed a protected payload directory during this build:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  CONCURRENT=1
fi
echo "concurrent_edits=$CONCURRENT" >> "$OUT/build-info.txt"
echo "protected_bins_unchanged=1" >> "$OUT/build-info.txt"
echo "build_nandbak.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_nandbak.sh: repo/ unchanged; payload directories: $([ "$CONCURRENT" = 1 ] && echo "concurrent edits recorded (see build-info.txt)" || echo "unchanged")"

echo
echo "build_nandbak.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/nandbak.disasm.txt $OUT/nandbak.readelf.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (NANDBAK=1)"
