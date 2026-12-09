#!/bin/sh
# build_navv4.sh -- one command for the GX9 navv4 payload: navv3 (interactive page + SET/EDIT + the
# persistent settings + 4-page model + live accent) + the three navv4 changes, all documented in
# navv4/v4-edits.patch:
#   A. page keys are NAV-only (nav_page_step() has the mode gate v3's comment promised)
#   B. first-load store semantics: page values are adopted as the store baseline, so an empty card
#      writes nothing until a confirm and SET->SET writes exactly the values the page showed
#   C. menu content: pages 4 Video (8 rows) and 5 Overlays (3) from repo/developer/src/pages.c --
#      six pages / 28 rows / 121 values
# Artefact: out/GX9LDR_NAVV4.BIN.
#
#   sh port/gx9/navv4/build_navv4.sh
#
# HARD CONSTRAINT: navv2/, navv3/, novahold/, novanav/, hookdraw/, repo/ and the released BINs are
# INPUTS.  This script hashes them before it starts, re-checks them before it exits, and writes
# out/GX9LDR_NAVV4.BIN only.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
# PYTHONDONTWRITEBYTECODE / -B: importing port/gx9/novanav/test_novanav_keys.py must not create or
# update a __pycache__ inside a protected directory (those are read-only inputs).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV4.BIN"
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN"
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# same protected-directory file list/mtime manifest the baseline was taken with
# (out/protected-before.txt).  Root files owned by the lead (_todo.json / CURRENT.md /
# verify_all.sh) are deliberately NOT in the gate: the lead updates them while this payload is
# being built, and this script must not mistake that for its own change.
manifest() {
  cd "$NOVA"
  # 只保护**源码输入**与已发布的 BIN；各载荷自己的 out/ 是构建产物，门禁里别的构建会刷新它们，
  # 把它们算进基线会让 navv4 在整套门禁里必然失败（2026-12-08 实测）。
  for d in $PROTECTED_DIRS; do
    # 剪掉任何 out* 目录（out/、out_zh/ ……）与 __pycache__：它们是**构建产物**，
    # 整套门禁会先跑别的构建把它们刷新，算进基线就会让 navv4 在 verify_all 里必然失败。
    find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
         -type f -printf '%p\t%s\t%T@\n'
  done | sort
}

echo "build_navv4.sh: hard constraint -- navv2/navv3/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv4.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  echo "build_navv4.sh: missing $OUT/protected-before.txt (the pre-work source manifest)" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv4.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv4.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*)
    echo "build_navv4.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv4.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv4.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv4.sh: nav_pages_v4.c base (navlib/nav_pages.c, read-only input) sha256=$(sha256sum ../navlib/nav_pages.c | cut -d' ' -f1)"
echo "build_navv4.sh: nav_store_v4.c wraps (navlib/nav_store.c, read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv4.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv4.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv4.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv4.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv4.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v4.c -o "$OUT/nav_pages_v4.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv4.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v4.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" -o "$OUT/navv4.elf"
llvm-objcopy -O binary "$OUT/navv4.elf" "$OUT/navv4.raw.bin"
"$PY" -B - "$OUT/navv4.raw.bin" "$OUT/navv4.bin" <<'EOF'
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
echo "build_navv4.sh: image $(wc -c < "$OUT/navv4.bin" | tr -d ' ') B"
echo "build_navv4.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v4.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" -o "$OUT/navv4-b.elf"
llvm-objcopy -O binary "$OUT/navv4-b.elf" "$OUT/navv4-b.raw.bin"
"$PY" -B - "$OUT/navv4-b.raw.bin" "$OUT/navv4-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("raw image does not start with GXLD -- linker layout drifted")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("size word %d vs raw %d: .text/.data alignment changed" % (want, len(raw)))
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
EOF
cmp "$OUT/navv4.bin" "$OUT/navv4-b.bin"
echo "build_navv4.sh: the two links are byte-identical ($(sha256sum "$OUT/navv4.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv4.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv4.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv4.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv4.elf" > "$OUT/navanav.size.txt"

echo "build_navv4.sh: static checks (card ABI, provenance, defects, stack budget, CJK keys)"
"$PY" -B check_navv4.py --elf "$OUT/navv4.elf" --bin "$OUT/navv4.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su" --su-pages "$OUT/nav_pages_v4.su" --su-gfx "$OUT/gfx.su" --su-ui "$OUT/ui.su" --su-plat "$OUT/plat_gx9.su" --su-osd "$OUT/osd_off.su"

echo "build_navv4.sh: language pack from port/gx9/cjk/lang (the new pages' Chinese titles/labels)"
( cd "$GX9/cjk" && "$PY" -B mklang.py "../navv4/out/NOVALANG.BIN" )
echo "build_navv4.sh: pack $(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ') B sha256=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)"

echo "build_navv4.sh: unicorn execution test (interaction + EDIT contract incl. defect A E13)"
"$PY" -B test_navv4_edit.py --bin "$OUT/navv4.bin" --readelf "$OUT/navanav.readelf.txt"
echo "build_navv4.sh: persistence suite (S1-S5 + defect B S6/S7/S8)"
"$PY" -B test_navv4_store.py
echo "build_navv4.sh: pages + accent + six-page + CJK contract (P1-P6)"
"$PY" -B test_navv4_pages.py --bin "$OUT/navv4.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"

echo "build_navv4.sh: OSDOFF contract against the real builder/applier (O0-O4)"
"$PY" -B test_navv4_osdoff.py --bin "$OUT/navv4.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv4.sh: P0 hook-recovery contract (H1-H7: adopt, pass-through, rel=0x4x, two cycles)"
"$PY" -B test_navv4_hooksafe.py --bin "$OUT/navv4.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv4.sh: regression -- novahold's own acceptance suites, KEYADDR=0, THIS binary"
echo "build_navv4.sh:   (one assertion superseded by P0-1: the 0xFF wipe after a REFUSE is now"
echo "build_navv4.sh:    'the leftover trampoline is executable and a stale B.W passes through')"
"$PY" -B test_navv4_novahold_regression.py --bin "$OUT/navv4.bin"

cp "$OUT/navv4.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVV4 -- navv3 + defect A + defect B + pages 4 Video / 5 Overlays"
  echo "provenance=port/gx9/navv4/navanav.c|ui.c|ui.h = port/gx9/navv3/ + v4-edits.patch; nav_pages_v4.c|h = port/gx9/navlib/nav_pages.c|h + v4-edits.patch; nav_store_v4.c includes port/gx9/navlib/nav_store.c verbatim"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_pages_c_sha256=$(sha256sum ../navlib/nav_pages.c | cut -d' ' -f1)"
  echo "nav_store_c_sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
  echo "entry=0x00A13009 (GXLD +8, Thumb)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navanav.size.txt")"
  echo "pages=6: Interface(4) / Image Quality(5) / Exposure(4) / Focus(4) / Video(8) / Overlays(3) = 28 rows, 121 values"
  echo "new_pages=Video (pages.c:270 pg_video, rows pages.c:186-196, values pages.c:174-179,221) / Overlays (pages.c:273 pg_over, rows pages.c:202-204, values pages.c:198-200)"
  echo "defect_A=KEY_PREV/KEY_NEXT are decoded but nav_page_step() returns early in EDIT (pageblocked=); the same masks flip in NAV"
  echo "defect_B=on a card without NOVAUI.CFG the page values are adopted as the store baseline (not dirty); SET confirm commits them, so SET->SET writes LANG_IDX=1 and an accent-only edit never writes the old 0"
  echo "osdoff=CFG OSDOFF=0/1 (default 0); 1 patches the visibility applier via the 28 B stub at 0x03E9F0C8 and clears v[8] on LCD only (0x05EE5DE4+0x1CC bit0), never v[7]/v[1..3]/v[9]; capture+replay at arm, replay+restore at release"
  echo "osd_stub_bytes=$(wc -c < "$OUT/stubv.bin" | tr -d ' ') at 0x03E9F0C8 (after the 48 B swap stub; 104 B slot total)"
  echo "page_keys=KEY_PREV/KEY_NEXT are CFG bit masks, default 0 = OFF (the GX9 left/right masks are not measured); PAGE= opens on a page"
  echo "accent=pages.c:254-255 acc[] {Lumix yellow, Leica red, Teal, Mono}; the Accent colour row (page 0 row 3) selects it"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "store=a:\\\\NOVAUI.CFG (LANG_IDX / MENU_STYLE / S9_GUIDE / ACCENT; foreign keys preserved)"
  echo "log=a:\\\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07) KEY_PREV=0 KEY_NEXT=0"
  echo "mode=NAV default; SET enters EDIT (row locked, UP/DOWN cycle its value); SET confirms; BACK cancels; BACK in NAV exits; page keys are ignored in EDIT"
  echo "render=page flip = recompose; list-window scroll = recompose; selection move = two rows; value step = row + card"
  echo "language=port/gx9/cjk/lang/zh.txt carries the new titles/labels (appended; pack out/NOVALANG.BIN $(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ') B)"
  echo "regression=novahold's three suites pass with KEYADDR=0; navv3's K1-K10/E0-E12 run unchanged (E13 added); P1 still equals navv2"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv4.sh: hard constraint re-check (protected BINs + source manifest)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv4.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv4.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv4.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv4.sh: protected source manifest unchanged"

echo
echo "build_navv4.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/navanav.readelf.txt"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG + a:\\\\NOVALANG.BIN (navv4 pack)"
