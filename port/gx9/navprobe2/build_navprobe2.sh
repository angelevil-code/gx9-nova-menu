#!/bin/sh
# build_navprobe2.sh -- one command for the GX9 navprobe v2 payload: out/GX9LDR_NAVPROBE2.BIN.
#
#   sh port/gx9/navprobe2/build_navprobe2.sh
#
# WHAT IT BUILDS
#   A payload that runs from the card-mount callback and, before anything else, reads four code
#   sites to answer "did a patch from a previous flight survive the power cycle?" (upstream NOVA's
#   unhook.h says the power switch does not clear RAM).  It then dumps the native-menu memory to
#   a:\\NOVAHOLD.LOG (nine blocks, three samples 1 s apart, a G_BLOCK candidate scan, a byte-for-byte
#   comparison against the ROM template) and returns.  INJECT=0 (default) writes nothing; INJECT=1
#   (the card must say so) writes ONE 8-byte My Menu row in the v2 ORDER (sub -> state/type -> id),
#   re-checks it after 500 ms and rewrites at most twice; REVERT=1 (default) restores it in the safe
#   reverse order before returning.
#
# HARD CONSTRAINT: the NINE released BINs, repo/ and the v1 port/gx9/navprobe/ tree are INPUTS.
# This script hashes them before it starts, re-checks them before it exits, and writes
# out/GX9LDR_NAVPROBE2.BIN only.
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
FINAL="$NOVA/out/GX9LDR_NAVPROBE2.BIN"
# the NINE released artefacts of the earlier payloads
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN"
# every payload directory this build only READS (navv6/navv7/navv8 are deliberately not here:
# other agents work in them while this one builds)
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# path/size/mtime of every source file the payload reads.  out* and __pycache__ are pruned: a
# payload's own out/ is a build artefact that other builds refresh, so putting it in the baseline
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
# the v1 navprobe tree must stay byte-identical: this payload is a copy + edit, never an in-place
# change of the released probe.
v1_hash() {
  ( cd "$NOVA/port/gx9/navprobe"
    find . \( -name 'out*' -o -name '__pycache__' \) -prune -o -type f -print | LC_ALL=C sort \
      | while read -r f; do sha256sum "$f"; done | sha256sum | cut -d' ' -f1 )
}

echo "build_navprobe2.sh: hard constraint -- 9 released BINs + repo/ + v1 navprobe are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navprobe2.sh: protected BIN sha256 before = $GUARD_BEFORE"
V1_BEFORE=$(v1_hash)
echo "build_navprobe2.sh: v1 navprobe tree sha256 before = $V1_BEFORE"

CONCURRENT=0
if [ "${NAVPROBE2_REBASE:-0}" = "1" ] && [ -f "$OUT/protected-before.txt" ]; then
  echo "build_navprobe2.sh: NAVPROBE2_REBASE=1 -- re-baselining the payload-source snapshot"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  CONCURRENT=1
fi
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_navprobe2.sh: snapshot taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') payload files, $(wc -l < "$OUT/repo-before.txt" | tr -d ' ') repo files"
else
  echo "build_navprobe2.sh: snapshot $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe2.sh: repo/ changed since the snapshot -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe2.sh: WARNING another session changed a protected payload directory:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  echo "build_navprobe2.sh: snapshot re-taken (the change is listed above and in build-info.txt)"
  CONCURRENT=1
fi
echo "build_navprobe2.sh: repo/ matches the snapshot; payload sources snapshotted ($([ "$CONCURRENT" = 1 ] && echo "concurrent edits seen" || echo "quiet"))"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*HOOKDRAW*)
    echo "build_navprobe2.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ "$FINAL" = "$NOVA/out/GX9LDR_NAVPROBE.BIN" ]; then
  echo "build_navprobe2.sh: refusing to overwrite the v1 artefact" >&2; exit 1
fi

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navprobe2.sh: compiling the payload + the read-only platform layer"
clang $CF -fstack-usage -c navprobe2.c -o "$OUT/navprobe2.o"
clang $CF -fstack-usage -c probe_plat.c -o "$OUT/probe_plat.o"

echo "build_navprobe2.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navprobe2.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe2.o" "$OUT/probe_plat.o" -o "$OUT/navprobe2.elf"
llvm-objcopy -O binary "$OUT/navprobe2.elf" "$OUT/navprobe2.raw.bin"
"$PY" -B - "$OUT/navprobe2.raw.bin" "$OUT/navprobe2.bin" <<'EOF'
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
echo "build_navprobe2.sh: image $(wc -c < "$OUT/navprobe2.bin" | tr -d ' ') B"

echo "build_navprobe2.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navprobe2.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe2.o" "$OUT/probe_plat.o" -o "$OUT/navprobe2-b.elf"
llvm-objcopy -O binary "$OUT/navprobe2-b.elf" "$OUT/navprobe2-b.raw.bin"
"$PY" -B - "$OUT/navprobe2-b.raw.bin" "$OUT/navprobe2-b.bin" <<'EOF'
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
cmp "$OUT/navprobe2.bin" "$OUT/navprobe2-b.bin"
echo "build_navprobe2.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navprobe2.elf" > "$OUT/navprobe2.disasm.txt"
llvm-readelf -s -S -l "$OUT/navprobe2.elf" > "$OUT/navprobe2.readelf.txt"
llvm-nm "$OUT/navprobe2.elf" | sort > "$OUT/navprobe2.nm.txt"
llvm-size "$OUT/navprobe2.elf" > "$OUT/navprobe2.size.txt"

echo "build_navprobe2.sh: static contract (layout / one store helper / v2 order / presit / no stub)"
"$PY" -B check_navprobe2.py --elf "$OUT/navprobe2.elf" --bin "$OUT/navprobe2.bin" \
  --disasm "$OUT/navprobe2.disasm.txt" --readelf "$OUT/navprobe2.readelf.txt" \
  --su "$OUT/navprobe2.su" --su "$OUT/probe_plat.su"

echo "build_navprobe2.sh: the payload itself, under unicorn, against the real firmware + RAM dump"
"$PY" -B test_navprobe2_unicorn.py --bin "$OUT/navprobe2.bin"

V1_AFTER=$(v1_hash)
if [ "$V1_BEFORE" != "$V1_AFTER" ]; then
  echo "build_navprobe2.sh: the v1 navprobe tree changed during this build -- refusing" >&2
  exit 1
fi

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navprobe2.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
cp "$OUT/navprobe2.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navprobe2.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVPROBE2 -- persistence check + ordered My Menu write + delayed re-check"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navprobe2.size.txt")"
  echo "stack=$(cat "$OUT/navprobe2.su" "$OUT/probe_plat.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "presit=0480A442/041B4EE4/0407F9AA/041B5C2C: ORIG=404A70B5/30B585B0/10B5CEB0/FFF790FA; code 0=ORIG 1=our patch word 2=other"
  echo "patchwords=funnel 9E29F694 (B.W 0480A442->03E9F098) pub 47702001 (movs r0,#1;bx lr) app BB8DF61F (B.W 0407F9AA->03E9F0C8) key BA5AF4E9 (B.W 041B5C2C->03E9F0E4)"
  echo "mrs=0413E53A ORIG 70B5F2F7 (upstream MenuRefreshStates 0x2152CC)"
  echo "inject_order=+4 sub, +0 state/type (id=0), +0 id -- each a 32-bit store + 32-byte dcache_clean, then dsb sy + clean"
  echo "recheck=500 ms via dly_tsk; up to 2 rewrites; signature excludes row state (+2)"
  echo "revert_order=+0 id/state/type, +4 sub (safe reverse); ownership test excludes +2"
  echo "blocks=05EB0000/1000 menu | 05EB2000/0400 pgt2 | 05EB23C0/0200 vtab | 05EB1F80/0100 subt | 05EB0530/0080 regA | 05EB0590/0060 regB | 05EB08E0/0200 pt0e | 05EB9660/0100 mymenu | 06137C90/0040 mirror | 05EB9620/0040 p15_pre | 05EB9760/0040 p15_aft"
  echo "scan=0x05E00000..0x06400000 step 4, first 16 hits (<=4 inside the menu block), wide-reading hits counted"
  echo "samples=3 x 1 s after a 3000 ms settle; HOLD is the time budget"
  echo "readonly=INJECT=0 stores nothing: probe_store32 is the image's only camera-store helper, called only by inj_write_row/inj_restore_row; inject_apply returns first"
  echo "writes=INJECT=1 REVERT=1: 5 x 32-bit stores, all inside 0x05EB9660..+7 (install 3 + restore 2)"
  echo "display=the funnel is READ once (4 B, presit) and never branched to; 03E9F098 / 03E9F0C8 do not appear"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract"
  echo "log=a:\\\\NOVAHOLD.LOG (truncate-writes: header+presit+context, each sample, the final dump)"
  echo "tools=parse_dump.py (v2-aware: presit, inject_seq/inject_recheck/inject_final), check_navprobe2.py, test_navprobe2_unicorn.py"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "v1_navprobe_sha256=$V1_AFTER"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navprobe2.sh: hard constraint re-check (9 BINs + repo/ + v1 navprobe strict)"
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe2.sh: repo/ changed DURING this build -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe2.sh: WARNING another session changed a protected payload directory during this build:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  CONCURRENT=1
fi
echo "concurrent_edits=$CONCURRENT" >> "$OUT/build-info.txt"
echo "protected_bins_unchanged=1" >> "$OUT/build-info.txt"
echo "v1_navprobe_unchanged=1" >> "$OUT/build-info.txt"
echo "build_navprobe2.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navprobe2.sh: v1 navprobe tree unchanged ($V1_AFTER)"

echo
echo "build_navprobe2.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navprobe2.disasm.txt $OUT/navprobe2.readelf.txt $OUT/navprobe2-unicorn.log"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG (the 安全 card first) + a:\\\\NOVALANG.BIN"
