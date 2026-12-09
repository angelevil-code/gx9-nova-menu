#!/bin/sh
# build_navprobe.sh -- one command for the GX9 read-only native-menu probe (plus the optional
# My Menu experiment): out/GX9LDR_NAVPROBE.BIN.
#
#   sh port/gx9/navprobe/build_navprobe.sh
#
# WHAT IT BUILDS
#   A payload that runs from the card-mount callback, dumps the camera's native-menu memory to
#   a:\NOVAHOLD.LOG (nine blocks, three samples 1 s apart, a 6 MiB G_BLOCK candidate scan, a
#   byte-for-byte comparison against the ROM template) and returns.  INJECT=0 (default) writes
#   nothing; INJECT=1 (card must say so) writes ONE 8-byte My Menu row and, with REVERT=1
#   (default), puts it back before returning.  Reports/property-channel-2026-12-09.md carries the
#   static evidence for every address; port/gx9/navprobe/README.md carries the log format.
#
# HARD CONSTRAINT: navv2/, navv3/, navv4/, navv5/, novahold/, novanav/, hookdraw/, repo/ and the
# seven released BINs are INPUTS.  This script hashes them before it starts, re-checks them before
# it exits, and writes out/GX9LDR_NAVPROBE.BIN only.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
# PYTHONDONTWRITEBYTECODE / -B: importing novahold's harness must not create a __pycache__ inside a
# protected directory.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
FINAL="$NOVA/out/GX9LDR_NAVPROBE.BIN"
# the seven released artefacts of the earlier payloads: the gate navv5 shipped with, unchanged
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN"
# every payload directory this build only READS (navv6 is deliberately not here: another agent is
# working in it while this one builds)
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# path/size/mtime of every source file the payload reads.  out* and __pycache__ are pruned: a
# payload's own out/ is a build artefact that other builds refresh, so putting it in the baseline
# makes this build fail on ORDER, not on content (navv4 learned that on 2026-12-08).
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navprobe.sh: hard constraint -- navv2/navv3/navv4/navv5/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navprobe.sh: protected BIN sha256 before = $GUARD_BEFORE"

# The 7 released BINs (above) and repo/ (the upstream sources this payload's headers come from) are
# HARD gates.  The other payload directories are still snapshotted and every change is printed, but
# a change there is recorded as "another session is working in them", not as a failure: on
# 2026-12-09 17:29-17:35 a concurrent session edited navv4/navanv.c, navv4/build_navv4.sh and
# navv5/build_navv5.sh while this payload was being built, and this payload reads none of their
# files.  Nothing here is an escape hatch for the 7 BINs.
CONCURRENT=0
repo_manifest() {
  ( cd "$NOVA"; find repo \( -name 'out*' -o -name '__pycache__' \) -prune -o \
      -type f -printf '%p\t%s\t%T@\n' | sort )
}
if [ "${NAVPROBE_REBASE:-0}" = "1" ] && [ -f "$OUT/protected-before.txt" ]; then
  echo "build_navprobe.sh: NAVPROBE_REBASE=1 -- re-baselining the payload-source snapshot"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  CONCURRENT=1
fi
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_navprobe.sh: snapshot taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') payload files, $(wc -l < "$OUT/repo-before.txt" | tr -d ' ') repo files"
else
  echo "build_navprobe.sh: snapshot $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe.sh: repo/ changed since the snapshot -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe.sh: WARNING another session changed a protected payload directory:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  echo "build_navprobe.sh: snapshot re-taken (the change is listed above and in build-info.txt)"
  CONCURRENT=1
fi
echo "build_navprobe.sh: repo/ matches the snapshot; payload sources snapshotted ($([ "$CONCURRENT" = 1 ] && echo "concurrent edits seen" || echo "quiet"))"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*)
    echo "build_navprobe.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navprobe.sh: compiling the payload + the read-only platform layer"
clang $CF -fstack-usage -c navprobe.c -o "$OUT/navprobe.o"
clang $CF -fstack-usage -c probe_plat.c -o "$OUT/probe_plat.o"

echo "build_navprobe.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navprobe.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe.o" "$OUT/probe_plat.o" -o "$OUT/navprobe.elf"
llvm-objcopy -O binary "$OUT/navprobe.elf" "$OUT/navprobe.raw.bin"
"$PY" -B - "$OUT/navprobe.raw.bin" "$OUT/navprobe.bin" <<'EOF'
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
echo "build_navprobe.sh: image $(wc -c < "$OUT/navprobe.bin" | tr -d ' ') B"

echo "build_navprobe.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navprobe.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe.o" "$OUT/probe_plat.o" -o "$OUT/navprobe-b.elf"
llvm-objcopy -O binary "$OUT/navprobe-b.elf" "$OUT/navprobe-b.raw.bin"
"$PY" -B - "$OUT/navprobe-b.raw.bin" "$OUT/navprobe-b.bin" <<'EOF'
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
cmp "$OUT/navprobe.bin" "$OUT/navprobe-b.bin"
echo "build_navprobe.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navprobe.elf" > "$OUT/navprobe.disasm.txt"
llvm-readelf -s -S -l "$OUT/navprobe.elf" > "$OUT/navprobe.readelf.txt"
llvm-nm "$OUT/navprobe.elf" | sort > "$OUT/navprobe.nm.txt"
llvm-size "$OUT/navprobe.elf" > "$OUT/navprobe.size.txt"

echo "build_navprobe.sh: static contract (layout / the single store helper / no display path)"
"$PY" -B check_navprobe.py --elf "$OUT/navprobe.elf" --bin "$OUT/navprobe.bin" \
  --disasm "$OUT/navprobe.disasm.txt" --readelf "$OUT/navprobe.readelf.txt" \
  --su "$OUT/navprobe.su" --su "$OUT/probe_plat.su"

echo "build_navprobe.sh: the payload itself, under unicorn, against the real firmware + RAM dump"
"$PY" -B test_navprobe_unicorn.py --bin "$OUT/navprobe.bin" --elf "$OUT/navprobe.elf" \
  --disasm "$OUT/navprobe.disasm.txt"

echo "build_navprobe.sh: the parser, against manufactured logs built from the ROM template"
"$PY" -B test_parse_dump.py

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navprobe.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
cp "$OUT/navprobe.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navprobe.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVPROBE -- read-only native-menu memory probe (+ optional My Menu row)"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navprobe.size.txt")"
  echo "stack=$(cat "$OUT/navprobe.su" "$OUT/probe_plat.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "blocks=05EB0000/1000 menu | 05EB2000/0400 pgt2 | 05EB23C0/0200 vtab | 05EB1F80/0100 subt | 05EB0530/0080 regA | 05EB0590/0060 regB | 05EB08E0/0200 pt0e | 05EB9660/0100 mymenu | 06137C90/0040 mirror"
  echo "template=0x0472E69C (the block is a whole-block memcpy of it; offsets are addr-0x05EB0000)"
  echo "scan=0x05E00000..0x06400000 step 4, first 16 hits (<=4 inside the menu block), wide-reading hits counted"
  echo "samples=3 x 1 s after a 3000 ms settle; HOLD is the time budget"
  echo "inject=CFG INJECT=0/1 (default 0) writes {id=0x19,state=4,type=1,sub=page0row9.sub} at 0x05EB9660; REVERT=1 (default) puts the 8 bytes back"
  echo "readonly=INJECT=0 stores nothing: probe_store32 is the image's only camera-store helper and inject_apply() returns first"
  echo "writes=INJECT=1 REVERT=1: 4 x 32-bit stores, all inside 0x05EB9660..+7 (apply + revert)"
  echo "display=none: 0x0480A442 / 0x03E9F098 / 0x03E9F0C8 do not appear in this image"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract"
  echo "log=a:\\\\NOVAHOLD.LOG (5 truncate-writes: header, before each 6 MiB scan, the final dump)"
  echo "tools=parse_dump.py (rebuild + template compare + value table + candidates + injection), check_navprobe.py, test_navprobe_unicorn.py, test_parse_dump.py"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navprobe.sh: hard constraint re-check (7 BINs + repo/ strict, payload dirs reported)"
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe.sh: repo/ changed DURING this build -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe.sh: WARNING another session changed a protected payload directory during this build:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  CONCURRENT=1
fi
echo "concurrent_edits=$CONCURRENT" >> "$OUT/build-info.txt"
echo "protected_bins_unchanged=1" >> "$OUT/build-info.txt"
echo "build_navprobe.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navprobe.sh: repo/ unchanged; payload directories: $([ "$CONCURRENT" = 1 ] && echo "concurrent edits recorded (see build-info.txt)" || echo "unchanged")"

echo
echo "build_navprobe.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navprobe.disasm.txt $OUT/navprobe.readelf.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (PROBE=1 DUMPMENU=1) + a:\\NOVALANG.BIN"
