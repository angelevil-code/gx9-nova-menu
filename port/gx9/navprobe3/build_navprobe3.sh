#!/bin/sh
# build_navprobe3.sh -- one command for the GX9 navprobe v3 payload: out/GX9LDR_NAVPROBE3.BIN.
#
#   sh port/gx9/navprobe3/build_navprobe3.sh
#
# WHAT IT BUILDS
#   A payload that runs from the card-mount callback.  Before anything else it reads four code
#   sites (did a patch from a previous flight survive the power cycle?), the rebuild call edge
#   (0x0413E9D2 movs r0,#1 ; bl 0x041386CC), the 23-item My Menu list 0x0613B9F4, page 0x15
#   (0x05EB9660, 0xC0 bytes) and the G_BLOCK twin 0x0613B0E0, then dumps the native-menu memory to
#   a:\NOVAHOLD.LOG (nine blocks, three samples 1 s apart, a G_BLOCK candidate scan, a byte-for-byte
#   comparison against the ROM template) and returns.
#   MYMENU=0 (default) writes nothing at all.
#   MYMENU=1 writes TWO BYTES -- 0x0613B9F4 = 0x0019, My Menu list item 0 -- so the firmware's own
#   MenuRefreshStates builder copies the REAL page-0 row into My Menu slot 0; 500 ms later it
#   re-reads the list and slot 0 (a reset to 0xFFFF is rewritten ONCE), a bounded late watch polls
#   slot 0 for the user's menu open, and REVERT=1 (default) writes 0xFFFF back before returning.
#
# WHY v3: page 0x15 is REBUILT from that list at the end of every MenuRefreshStates, so v2's 8-byte
# row written into 0x05EB9660 dies on the next menu open (reports/menu-draw-2026-12-09.md 5).
#
# HARD CONSTRAINT: the NINE released BINs, repo/, port/gx9/navprobe/ (v1) and port/gx9/navprobe2/
# (v2) are INPUTS.  This script hashes them before it starts and re-checks them before it exits,
# and writes out/GX9LDR_NAVPROBE3.BIN only.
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
FINAL="$NOVA/out/GX9LDR_NAVPROBE3.BIN"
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
# the v1 and v2 probe trees must stay byte-identical: this payload is a copy + edit, never an
# in-place change of a released probe.
tree_hash() {
  ( cd "$NOVA/$1"
    find . \( -name 'out*' -o -name '__pycache__' \) -prune -o -type f -print | LC_ALL=C sort \
      | while read -r f; do sha256sum "$f"; done | sha256sum | cut -d' ' -f1 )
}

echo "build_navprobe3.sh: hard constraint -- 9 released BINs + repo/ + v1 navprobe + v2 navprobe are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navprobe3.sh: protected BIN sha256 before = $GUARD_BEFORE"
V1_BEFORE=$(tree_hash port/gx9/navprobe)
V2_BEFORE=$(tree_hash port/gx9/navprobe2)
echo "build_navprobe3.sh: v1 navprobe tree sha256 before = $V1_BEFORE"
echo "build_navprobe3.sh: v2 navprobe tree sha256 before = $V2_BEFORE"

CONCURRENT=0
if [ "${NAVPROBE3_REBASE:-0}" = "1" ] && [ -f "$OUT/protected-before.txt" ]; then
  echo "build_navprobe3.sh: NAVPROBE3_REBASE=1 -- re-baselining the payload-source snapshot"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  CONCURRENT=1
fi
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_navprobe3.sh: snapshot taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') payload files, $(wc -l < "$OUT/repo-before.txt" | tr -d ' ') repo files"
else
  echo "build_navprobe3.sh: snapshot $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe3.sh: repo/ changed since the snapshot -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe3.sh: WARNING another session changed a protected payload directory:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  manifest > "$OUT/protected-before.txt"
  echo "build_navprobe3.sh: snapshot re-taken (the change is listed above and in build-info.txt)"
  CONCURRENT=1
fi
echo "build_navprobe3.sh: repo/ matches the snapshot; payload sources snapshotted ($([ "$CONCURRENT" = 1 ] && echo "concurrent edits seen" || echo "quiet"))"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*HOOKDRAW*|*NAVPROBE.BIN*|*NAVPROBE2.BIN*)
    echo "build_navprobe3.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navprobe3.sh: compiling the payload + the read-only platform layer"
clang $CF -fstack-usage -c navprobe3.c -o "$OUT/navprobe3.o"
clang $CF -fstack-usage -c probe_plat.c -o "$OUT/probe_plat.o"

echo "build_navprobe3.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navprobe3.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe3.o" "$OUT/probe_plat.o" -o "$OUT/navprobe3.elf"
llvm-objcopy -O binary "$OUT/navprobe3.elf" "$OUT/navprobe3.raw.bin"
"$PY" -B - "$OUT/navprobe3.raw.bin" "$OUT/navprobe3.bin" <<'EOF'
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
echo "build_navprobe3.sh: image $(wc -c < "$OUT/navprobe3.bin" | tr -d ' ') B"

echo "build_navprobe3.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navprobe3.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navprobe3.o" "$OUT/probe_plat.o" -o "$OUT/navprobe3-b.elf"
llvm-objcopy -O binary "$OUT/navprobe3-b.elf" "$OUT/navprobe3-b.raw.bin"
"$PY" -B - "$OUT/navprobe3-b.raw.bin" "$OUT/navprobe3-b.bin" <<'EOF'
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
cmp "$OUT/navprobe3.bin" "$OUT/navprobe3-b.bin"
echo "build_navprobe3.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navprobe3.elf" > "$OUT/navprobe3.disasm.txt"
llvm-readelf -s -S -l "$OUT/navprobe3.elf" > "$OUT/navprobe3.readelf.txt"
llvm-nm "$OUT/navprobe3.elf" | sort > "$OUT/navprobe3.nm.txt"
llvm-size "$OUT/navprobe3.elf" > "$OUT/navprobe3.size.txt"

echo "build_navprobe3.sh: static contract (layout / one 2-byte store / list gates / no v2 row writer)"
"$PY" -B check_navprobe3.py --elf "$OUT/navprobe3.elf" --bin "$OUT/navprobe3.bin" \
  --disasm "$OUT/navprobe3.disasm.txt" --readelf "$OUT/navprobe3.readelf.txt" \
  --su "$OUT/navprobe3.su" --su "$OUT/probe_plat.su"

echo "build_navprobe3.sh: the payload itself, under unicorn, against the real firmware + RAM dump"
"$PY" -B test_navprobe3_unicorn.py --bin "$OUT/navprobe3.bin"

echo "build_navprobe3.sh: the two shipped card CFGs"
for c in "card/GX9卡-探针v3-安全/NOVAHOLD.CFG" "card/GX9卡-探针v3-我的菜单/NOVAHOLD.CFG"; do
  "$PY" -B "$GX9/check_card_cfg.py" "$c" | tail -1
done

V1_AFTER=$(tree_hash port/gx9/navprobe)
V2_AFTER=$(tree_hash port/gx9/navprobe2)
if [ "$V1_BEFORE" != "$V1_AFTER" ]; then
  echo "build_navprobe3.sh: the v1 navprobe tree changed during this build -- refusing" >&2
  exit 1
fi
if [ "$V2_BEFORE" != "$V2_AFTER" ]; then
  echo "build_navprobe3.sh: the v2 navprobe tree changed during this build -- refusing" >&2
  exit 1
fi

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navprobe3.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
cp "$OUT/navprobe3.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navprobe3.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVPROBE3 -- My Menu LIST injection (2 bytes) + read-only evidence"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navprobe3.size.txt")"
  echo "stack=$(cat "$OUT/navprobe3.su" "$OUT/probe_plat.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "presit=0480A442/041B4EE4/0407F9AA/041B5C2C: ORIG=404A70B5/30B585B0/10B5CEB0/FFF790FA; code 0=ORIG 1=our patch word 2=other"
  echo "patchwords=funnel 9E29F694 pub 47702001 app BB8DF61F key BA5AF4E9"
  echo "mrs=0413E53A ORIG 70B5F2F7 | build call edge 0413E9D2 = 01 20 F9 F7 7A FE (movs r0,#1 ; bl 0x041386CC)"
  echo "mylist=0613B9F4 23 x u16 (0xFFFF empty) | p15=05EB9660 0xC0 (23 slots + the F7 row) | gblock=0613B0E0 0x2C"
  echo "write=MYMENU=1: 2 bytes 0613B9F4=0019, dcache_clean(0613B9C0,0x40), dsb sy, read-back"
  echo "gates=0x47 presit | 0x41 list not empty | 0x42 id 0019 absent | 0x43 list changed | 0x44 read-back | 0x45 revert refused"
  echo "recheck=500 ms dly_tsk: list + slot0; a reset to FFFF is rewritten ONCE; slot0 id 0019 => mymenu_slot"
  echo "watch=MYMENU=1: up to WATCH ms (default 6000) polling slot0 every 250 ms, bounded by steps and p_ticks"
  echo "revert=REVERT=1 (default): 0613B9F4=FFFF, ownership checked first; REVERT=0 leaves the item"
  echo "readonly=MYMENU=0 stores nothing: probe_store16 is the image's only camera-store helper, called only by mymenu_put; mymenu_try/mymenu_revert return first"
  echo "writes=MYMENU=1 REVERT=1: 2 x 16-bit stores at 0613B9F4 (install + restore); +1 if the list is reset"
  echo "display=the funnel is READ once (4 B, presit) and never branched to; 03E9F098 / 03E9F0C8 do not appear"
  echo "config=a:\\NOVAHOLD.CFG (fallback a:\\HOOKDRAW.CFG) -- the novahold card contract"
  echo "log=a:\\NOVAHOLD.LOG (truncate-writes: header+presit+evidence, each sample, the final dump)"
  echo "tools=parse_dump.py (v3-aware: mylist / p15 / gblock / mymenu_*), check_navprobe3.py, test_navprobe3_unicorn.py"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "v1_navprobe_sha256=$V1_AFTER"
  echo "v2_navprobe_sha256=$V2_AFTER"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navprobe3.sh: hard constraint re-check (9 BINs + repo/ + v1/v2 navprobe strict)"
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navprobe3.sh: repo/ changed DURING this build -- refusing" >&2
  repo_manifest | diff -u "$OUT/repo-before.txt" - | head -20 >&2 || true
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navprobe3.sh: WARNING another session changed a protected payload directory during this build:"
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 || true
  CONCURRENT=1
fi
echo "concurrent_edits=$CONCURRENT" >> "$OUT/build-info.txt"
echo "protected_bins_unchanged=1" >> "$OUT/build-info.txt"
echo "v1_navprobe_unchanged=1" >> "$OUT/build-info.txt"
echo "v2_navprobe_unchanged=1" >> "$OUT/build-info.txt"
echo "build_navprobe3.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navprobe3.sh: v1 navprobe tree unchanged ($V1_AFTER)"
echo "build_navprobe3.sh: v2 navprobe tree unchanged ($V2_AFTER)"

echo
echo "build_navprobe3.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navprobe3.disasm.txt $OUT/navprobe3.readelf.txt $OUT/navprobe3-unicorn.log"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (the 安全 card first) + a:\\NOVALANG.BIN"
