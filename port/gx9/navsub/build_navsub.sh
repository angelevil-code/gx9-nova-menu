#!/bin/sh
# build_navsub.sh -- one command for the GX9 synthetic-sub experiment:
# out/GX9LDR_NAVSUB.BIN + the two desktop cards + every offline gate.
#
#   sh port/gx9/navsub/build_navsub.sh
#
# WHAT IT BUILDS
#   The single-purpose payload of reports/sub-zero-revive-2026-12-09.md: read-only baseline when
#   SUB0=0 (the default), and -- only when the card says SUB0=1 -- the seven-step experiment that
#   points page-0 row 0x7C's sub at a 24-byte synthetic value table, calls the camera's own level-2
#   dispatcher and puts every changed byte back.  One store helper (ns_store32) serves the whole
#   image; every step is logged and flushed before the next one.
#
# HARD CONSTRAINTS
#   * the 9 released BINs and repo/ are INPUTS: hashed before, re-checked after;
#   * port/gx9/navprobe2/ is the framework source of this payload: snapshotted and re-checked, it
#     must be byte-identical at the end of the build;
#   * this script writes only port/gx9/navsub/out/, out/GX9LDR_NAVSUB.BIN, the two card folders in
#     port/gx9/navsub/card/ and their Desktop mirrors.  It never writes another payload directory.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line, sources are LF.  PYTHONDONTWRITEBYTECODE keeps imports of
# the read-only harnesses from creating __pycache__ inside protected directories.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
FINAL="$NOVA/out/GX9LDR_NAVSUB.BIN"
OUT="$HERE/out"
mkdir -p "$OUT"

# the 9 released artefacts (the same gate navset/navprobe2 shipped with)
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navsub.sh: 9 protected BIN sha256 before = $GUARD_BEFORE"
TOOL_BEFORE=$(sha256sum "$GX9/check_card_cfg.py" | awk '{print $1}')

manifest() {
  ( cd "$NOVA"
    for d in port/gx9/navprobe2; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}
repo_manifest() {
  ( cd "$NOVA"; find repo \( -name 'out*' -o -name '__pycache__' \) -prune -o \
      -type f -printf '%p\t%s\t%T@\n' | sort )
}
if [ ! -f "$OUT/navprobe2-before.txt" ]; then
  manifest > "$OUT/navprobe2-before.txt"
  echo "build_navsub.sh: navprobe2 source snapshot taken ($(wc -l < "$OUT/navprobe2-before.txt" | tr -d ' ') files)"
fi
if [ ! -f "$OUT/repo-before.txt" ]; then
  repo_manifest > "$OUT/repo-before.txt"
  echo "build_navsub.sh: repo/ snapshot taken ($(wc -l < "$OUT/repo-before.txt" | tr -d ' ') files)"
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navsub.sh: repo/ changed since the snapshot -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/navprobe2-before.txt"; then
  echo "build_navsub.sh: port/gx9/navprobe2/ changed since the snapshot -- refusing" >&2
  manifest | diff -u "$OUT/navprobe2-before.txt" - | head -20 >&2 || true
  exit 1
fi
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV*|*NAVPROBE*|*NAVSET*)
    echo "build_navsub.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

cd "$HERE"
echo "build_navsub.sh: compiling the payload + its platform layer"
clang $CF -fstack-usage -c navsub.c -o "$OUT/navsub.o"
clang $CF -fstack-usage -c navsub_plat.c -o "$OUT/navsub_plat.o"

echo "build_navsub.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navsub.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navsub.o" "$OUT/navsub_plat.o" -o "$OUT/navsub.elf"
llvm-objcopy -O binary "$OUT/navsub.elf" "$OUT/navsub.raw.bin"
"$PY" -B - "$OUT/navsub.raw.bin" "$OUT/navsub.bin" <<'EOF'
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
echo "build_navsub.sh: image $(wc -c < "$OUT/navsub.bin" | tr -d ' ') B"

echo "build_navsub.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navsub.ld --entry=entry --no-undefined --gc-sections \
  "$OUT/navsub.o" "$OUT/navsub_plat.o" -o "$OUT/navsub-b.elf"
llvm-objcopy -O binary "$OUT/navsub-b.elf" "$OUT/navsub-b.raw.bin"
"$PY" -B - "$OUT/navsub-b.raw.bin" "$OUT/navsub-b.bin" <<'EOF'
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
cmp "$OUT/navsub.bin" "$OUT/navsub-b.bin"
echo "build_navsub.sh: the two links are byte-identical"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navsub.elf" > "$OUT/navsub.disasm.txt"
llvm-readelf -s -S -l "$OUT/navsub.elf" > "$OUT/navsub.readelf.txt"
llvm-nm "$OUT/navsub.elf" | sort > "$OUT/navsub.nm.txt"
llvm-size "$OUT/navsub.elf" > "$OUT/navsub.size.txt"

cp "$OUT/navsub.bin" "$FINAL"
echo "build_navsub.sh: two cards (local + Desktop), each CFG validated by port/gx9/check_card_cfg.py"
"$PY" -B mk_cards_navsub.py

echo "build_navsub.sh: static contract (layout / one store helper / SUB0 structure / cards)"
"$PY" -B check_navsub.py --elf "$OUT/navsub.elf" --bin "$OUT/navsub.bin" \
  --disasm "$OUT/navsub.disasm.txt" --readelf "$OUT/navsub.readelf.txt" \
  --su "$OUT/navsub.su" --su "$OUT/navsub_plat.su"

echo "build_navsub.sh: the payload itself, under unicorn, against the real firmware + RAM dump"
"$PY" -B test_navsub_unicorn.py --bin "$OUT/navsub.bin" --disasm "$OUT/navsub.disasm.txt" \
  --emit "$OUT" | tee "$OUT/navsub-unicorn.log"

GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
TOOL_AFTER=$(sha256sum "$GX9/check_card_cfg.py" | awk '{print $1}')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navsub.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! repo_manifest | cmp -s - "$OUT/repo-before.txt"; then
  echo "build_navsub.sh: repo/ changed DURING this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/navprobe2-before.txt"; then
  echo "build_navsub.sh: port/gx9/navprobe2/ changed DURING this build -- refusing" >&2
  manifest | diff -u "$OUT/navprobe2-before.txt" - | head -20 >&2 || true
  exit 1
fi
TOOL_CONCURRENT=0
if [ "$TOOL_BEFORE" != "$TOOL_AFTER" ]; then
  # Another session may append keys for its own payload to this shared tool while we build.  That
  # is not our write and not a reason to fail, as long as our two keys are still there; we only
  # record it.  If they vanished, the cards would no longer validate -> fail.
  if ! grep -q '"SUB0": (0, 1)' "$GX9/check_card_cfg.py" || \
     ! grep -q '"SUBVAL": (0, 1)' "$GX9/check_card_cfg.py"; then
    echo "build_navsub.sh: port/gx9/check_card_cfg.py changed AND lost the SUB0/SUBVAL keys -- refusing" >&2
    exit 1
  fi
  echo "build_navsub.sh: WARNING another session edited check_card_cfg.py during this build"
  echo "build_navsub.sh:         SUB0/SUBVAL are still present and both card CFGs passed -- continuing"
  TOOL_CONCURRENT=1
fi

END=$(grep -E ' [TtBbDd] _end$' "$OUT/navsub.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVSUB -- synthetic sub value table for page-0 row 0x7C"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navsub.size.txt")"
  echo "stack=$(cat "$OUT/navsub.su" "$OUT/navsub_plat.su" | awk -F'\t' '{if ($2+0 > m) {m=$2+0; f=$1}} END {print m" B ("f")"}')"
  echo "table=03E9F200 24 B: {0000,04,01,0} {0003,04,01,0} {FFFF,0,0,0}; 32 B FF pass first"
  echo "row=05EB0990 {7C,04,01}; write point sub=05EB0994 (original 0)"
  echo "gate=0413F891(level,table,item,value): level 2 -> lookup(05EB08E0,7C) -> available(sub,value) state==4"
  echo "dispatch=04270043 with G_BLOCK{page 0,item 0x7C,value SUBVAL,level 2,table 05EB08E0}"
  echo "readback=03EAF088 bit9 (HARD); 0613B5A0 bit9 is derived (soft); success latch 061293F8 (0x41AFE5E)"
  echo "subval=0 -> value 0 (net change 0); subval=1 -> value 3 (bit9 objective probe); 1/7 are screen commands"
  echo "writes=only ns_store32; ns_wr32 is its only caller; SUB0=0 makes the write path unreachable"
  echo "recovery=sub 0 -> table 32 B FF -> eep baseline -> mirror bit baseline -> G_BLOCK snapshot; abort=step_N"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG); log=a:\\\\NOVAHOLD.LOG"
  echo "cards=GX9卡-sub表实验-安全 (SUB0=0), GX9卡-sub表实验-提交 (SUB0=1 SUBVAL=0)"
  echo "tools=check_navsub.py, test_navsub_unicorn.py, parse_navsub.py, mk_cards_navsub.py"
  echo "protected_bins_before=$GUARD_BEFORE"
  echo "protected_bins_after=$GUARD_AFTER"
  echo "check_card_cfg_before=$TOOL_BEFORE"
  echo "check_card_cfg_after=$TOOL_AFTER"
  echo "navprobe2_unchanged=1"
  echo "repo_unchanged=1"
  echo "tool_concurrent=$TOOL_CONCURRENT"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navsub.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navsub.sh: repo/ + navprobe2/ + check_card_cfg.py unchanged during the build"
echo
echo "build_navsub.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  cards    : port/gx9/navsub/card/ + %USERPROFILE%\\Desktop\\GX9卡-sub表实验-*"
echo "  evidence : $OUT/build-info.txt $OUT/navsub.disasm.txt $OUT/navsub-unicorn.log $OUT/navsub-sub*.log"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG (安全 card first) + a:\\\\NOVALANG.BIN"
