#!/bin/sh
# build_navv5.sh -- one command for the GX9 navv5 payload: navv4 (6 pages, EDIT, OSDOFF) + MUTEKEY,
# the key-publisher mute that stops the camera freezing the display on every key press.
#
#   sh port/gx9/navv5/build_navv5.sh
#
# WHAT MUTEKEY IS (and is not)
#   MUTEKEY=1 overwrites ONE 4-byte firmware function entry -- 0x041B4EE4, the key-record publisher
#   `push {r4,r5,lr}; sub sp,#0x14` -> `movs r0,#1; bx lr` -- so the camera's own key path stops
#   eating the display for ~600 ms per press (measured 23.4-24.3 fps idle vs 1.66-11.85 fps while a
#   key is handled; FuchaZ's build measured 6.19 -> 19.62 fps with this exact patch).  Its only
#   caller branches on the result, so returning 1 takes the SUCCESS arm and the firmware clears its
#   own busy latch 0x05ECAC8C.  It is refused unless KEYADDR is still 0x062191A8 -- we must be able
#   to see the keys ourselves -- and every way out of the hold restores the original 4 bytes first.
#   MUTEKEY=0 (the default) does not read, write or cache-touch that path at all: it is navv4.
#   Evidence: reports/swallow-study-2026-12-09.md, out/swallow-study/verify_sites.py (22/22 PASS),
#   navv5/verify_mutekey_site.py (re-derived from THIS build's image), navv5/test_navv5_mutekey.py.
#
# Artefact: out/GX9LDR_NAVV5.BIN.
#
# HARD CONSTRAINT: navv2/, navv3/, navv4/, novahold/, novanav/, hookdraw/, repo/ and the seven
# released BINs are INPUTS.  This script hashes them before it starts, re-checks them before it
# exits, and writes out/GX9LDR_NAVV5.BIN only.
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
FINAL="$NOVA/out/GX9LDR_NAVV5.BIN"
PARENT_BIN="$NOVA/out/GX9LDR_NAVV4.BIN"
# the seven released artefacts of the earlier payloads: the gate navv4 shipped with, unchanged
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN"
# navv5 derives from navv4: its sources are an INPUT, and its BIN must be the one this build's
# provenance was verified against (a rebuilt-and-changed navv4 would invalidate "navv5 = navv4+MUTEKEY")
PARENT_BIN_SHA=c73e051cbeb4c0c1f11e566eb70c6d88beef4da939bcfb0edf41b632976ae3ab
# the language pack is unchanged by MUTEKEY: navv5 regenerates it and requires the same bytes
NOVALANG_SHA=dfa9ce19c0d38803149c3951204ea0859a4bf109d15763a3e3311e809a808d20
NOVALANG_LEN=49584
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# Root files owned by the lead (_todo.json / CURRENT.md / verify_all.sh) are deliberately NOT in the
# gate: the lead updates them while this payload is being built, and this script must not mistake
# that for its own change.
#
# out* and __pycache__ are PRUNED: a payload's own out/ (out/, out_zh/ ...) is a build artefact that
# the other builds in verify_all.sh refresh, so putting it in the baseline makes this build fail on
# ORDER, not on content (navv4 learned that on 2026-12-08).  Only source inputs and the released
# BINs are gated.
manifest() {
  # a subshell: the cd must not leak into the caller's "$OUT/..." paths (navv4's script got away
  # with it because every use was a pipeline; here the baseline is created too)
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv5.sh: hard constraint -- navv2/navv3/navv4/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv5.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv5.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv5.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv5.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv5.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*)
    echo "build_navv5.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT_BIN" ]; then
  echo "build_navv5.sh: missing parent artefact $PARENT_BIN" >&2; exit 1
fi
PARENT_SHA_NOW=$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)
if [ "$PARENT_SHA_NOW" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv5.sh: $PARENT_BIN is not the navv4 this payload was derived from" >&2
  echo "build_navv5.sh:   want $PARENT_BIN_SHA" >&2
  echo "build_navv5.sh:   got  $PARENT_SHA_NOW" >&2
  exit 1
fi
echo "build_navv5.sh: parent navv4 BIN sha256 = $PARENT_SHA_NOW (the derivation is still exact)"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv5.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv5.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv5.sh: nav_pages_v4.c base (navlib/nav_pages.c, read-only input) sha256=$(sha256sum ../navlib/nav_pages.c | cut -d' ' -f1)"
echo "build_navv5.sh: nav_store_v4.c wraps (navlib/nav_store.c, read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv5.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv5.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv5.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv5.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv5.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + mute + payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c ../nova_ui/i18n_pack.c -o "$OUT/i18n_pack.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v4.c -o "$OUT/nav_pages_v4.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv5.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v4.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" -o "$OUT/navv5.elf"
llvm-objcopy -O binary "$OUT/navv5.elf" "$OUT/navv5.raw.bin"
"$PY" -B - "$OUT/navv5.raw.bin" "$OUT/navv5.bin" <<'EOF'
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
echo "build_navv5.sh: image $(wc -c < "$OUT/navv5.bin" | tr -d ' ') B"
echo "build_navv5.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v4.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" -o "$OUT/navv5-b.elf"
llvm-objcopy -O binary "$OUT/navv5-b.elf" "$OUT/navv5-b.raw.bin"
"$PY" -B - "$OUT/navv5-b.raw.bin" "$OUT/navv5-b.bin" <<'EOF'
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
cmp "$OUT/navv5.bin" "$OUT/navv5-b.bin"
echo "build_navv5.sh: the two links are byte-identical ($(sha256sum "$OUT/navv5.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv5.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv5.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv5.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv5.elf" > "$OUT/navanav.size.txt"

echo "build_navv5.sh: static checks (navv4's 17 groups + the MUTEKEY contract)"
"$PY" -B check_navv5.py --elf "$OUT/navv5.elf" --bin "$OUT/navv5.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su" --su-pages "$OUT/nav_pages_v4.su" --su-gfx "$OUT/gfx.su" --su-ui "$OUT/ui.su" --su-plat "$OUT/plat_gx9.su" --su-osd "$OUT/osd_off.su" --su-mute "$OUT/mute_key.su"

echo "build_navv5.sh: the site evidence, re-derived from the image this build used (S1-S9)"
"$PY" -B verify_mutekey_site.py --img "$NOVA/out/gx9_dec/03_program.bin" --bin "$OUT/navv5.bin"

echo "build_navv5.sh: language pack -- unchanged by MUTEKEY, so it must be the same bytes"
( cd "$GX9/cjk" && "$PY" -B mklang.py "../navv5/out/NOVALANG.BIN" )
LANG_SHA=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)
LANG_LEN=$(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ')
if [ "$LANG_SHA" != "$NOVALANG_SHA" ] || [ "$LANG_LEN" != "$NOVALANG_LEN" ]; then
  echo "build_navv5.sh: the language pack changed ($LANG_LEN B $LANG_SHA) -- navv5 adds no strings" >&2
  exit 1
fi
echo "build_navv5.sh: pack $LANG_LEN B sha256=$LANG_SHA == navv4's"

echo "build_navv5.sh: MUTEKEY contract under unicorn (T1-T6)"
"$PY" -B test_navv5_mutekey.py --bin "$OUT/navv5.bin" --navv4 "$PARENT_BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv5.sh: navv4's own suites against THIS binary (MUTEKEY=0 must be navv4)"
"$PY" -B ../navv4/test_navv4_edit.py --bin "$OUT/navv5.bin" --readelf "$OUT/navanav.readelf.txt"
echo "build_navv5.sh: persistence suite (S1-S5 + defect B S6/S7/S8)"
"$PY" -B test_navv5_store.py
echo "build_navv5.sh: pages + accent + six-page + CJK contract (P1-P6)"
"$PY" -B ../navv4/test_navv4_pages.py --bin "$OUT/navv5.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"
echo "build_navv5.sh: OSDOFF contract against the real builder/applier (O0-O4)"
"$PY" -B ../navv4/test_navv4_osdoff.py --bin "$OUT/navv5.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv5.sh: P0 hook-recovery contract on THIS binary (H1-H7)"
"$PY" -B ../navv4/test_navv4_hooksafe.py --bin "$OUT/navv5.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv5.sh: regression -- novahold's own acceptance suites, KEYADDR=0, THIS binary"
echo "build_navv5.sh:   (one assertion superseded by P0-1: the 0xFF wipe after a REFUSE is now"
echo "build_navv5.sh:    'the leftover trampoline is executable and a stale B.W passes through')"
"$PY" -B ../navv4/test_navv4_novahold_regression.py --bin "$OUT/navv5.bin"

cp "$OUT/navv5.bin" "$FINAL"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVV5 -- navv4 + MUTEKEY (the camera's key-record publisher muted)"
  echo "provenance=port/gx9/navv5/navanav.c = port/gx9/navv4/navanav.c + v5-edits.patch (12 hunks); every other source is byte-identical to navv4's; mute_key.c|h are new"
  echo "parent=out/GX9LDR_NAVV4.BIN sha256=$PARENT_SHA_NOW"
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
  echo "mutekey=CFG MUTEKEY=0/1 (default 0); 1 overwrites the 4 bytes at 0x041B4EE4 with 01 20 70 47 (movs r0,#1; bx lr) and restores the original 30 b5 85 b0 on every way out of the hold"
  echo "mutekey_site=0x041B4EE4 original=0xB085B530 (30 b5 85 b0) patch=0x47702001 (01 20 70 47)"
  echo "mutekey_gates=site word + previous halfword 0xBDF8 + words at +4/+8 (0x24004605/0x20062201) + tail 0xFEEDF065 + caller bl 0xF920F7FF/cbz 0xB118; KEYADDR must be 0x062191A8 (else mute=0x47)"
  echo "mutekey_cache=dcache_clean 0x0432688C -> icache_invalidate_all 0x043269A0 -> read back, one retry, both on install and on release"
  echo "mutekey_log=mutereq= mute= mutest= muteq= mutel= (mute= 0 never patched / 1 patched / 0x4x refused)"
  echo "mutekey_writes=the 4 site bytes only: never the key word 0x062191A8, never key+0x50, never the busy latch 0x05ECAC8C, no key-task hook, no trampoline"
  echo "mutekey_evidence=reports/swallow-study-2026-12-09.md; out/swallow-study/verify_sites.py 22/22 PASS; port/gx9/navv5/out/mutekey/verify_site.json S1-S9"
  echo "pages=6: Interface(4) / Image Quality(5) / Exposure(4) / Focus(4) / Video(8) / Overlays(3) = 28 rows, 121 values"
  echo "osdoff=CFG OSDOFF=0/1 (default 0); 1 patches the visibility applier via the 28 B stub at 0x03E9F0C8 and clears v[8] on LCD only (0x05EE5DE4+0x1CC bit0)"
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
  echo "language=out/NOVALANG.BIN $LANG_LEN B sha256=$LANG_SHA (identical to navv4's: MUTEKEY adds no string)"
  echo "regression=navv4's edit/store/pages/osdoff suites and novahold's three suites all pass on THIS binary"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv5.sh: hard constraint re-check (protected BINs + source manifest + parent BIN)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv5.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv5.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
if [ "$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv5.sh: the parent navv4 BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv5.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv5.sh: protected source manifest unchanged"
echo "build_navv5.sh: parent navv4 BIN unchanged"

echo
echo "build_navv5.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/mutekey/verify_site.out"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (MUTEKEY=1) + a:\\NOVALANG.BIN"
