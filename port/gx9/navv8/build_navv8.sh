#!/bin/sh
# build_navv8.sh -- one command for the GX9 navv8 payload: navv6 (9 pages, OSDOFF, MUTEKEY, the
# sealed self-check, the P0 hook fix) + the six user-visible UX fixes of
# reports/ux-review-2026-12-09.md.
#
#   sh port/gx9/navv8/build_navv8.sh
#
# WHAT NAVV8 CHANGES (all six are documented in README.md, and each one names its source)
#   H1  PAGES 1..8 SAY THEY ARE PREVIEWS.  On navv6 a row that cannot change the camera looked
#       exactly like one that can: it showed a "current value" that is really the first entry of a
#       list the model never reads from the camera (nav_pages_v8.c: "this model does not read it
#       yet").  43 of the 47 rows are like that.  Every one of them now draws " *" after its label
#       (and after its card caption) and carries the help "Preview only: does not change the
#       camera".  Page 0's four rows get NO mark: three of them really persist a number in
#       a:\NOVAUI.CFG and the fourth really recolours the page.  The set is derived from the code
#       (nav_confirm_edit() commits only for page 0), never from a hand-kept list.
#   H5  the long upstream feature paragraphs (Texture, Grain type, ...) are gone from the preview
#       rows: they describe what upstream NOVA does and this build does not.  A help text that is
#       true upstream and false here is the same lie as a false value.
#   H3  SET IS NOW A VISIBLE EVENT.  navv4/5/6 painted NOTHING on entering EDIT -- and their test
#       froze it ("entering EDIT wrote not one framebuffer byte").  Entering/leaving EDIT now
#       repaints the locked row (2 px accent frame, 3 -> 5 px rail, a ">" cursor) and the hint row
#       (NAV words -> EDIT words).  THE TEST WAS REVERSED WITH IT: test_navv8_edit.py now asserts
#       the two frames DIFFER, by pixels, with a measured minimum.
#   M1  the fake "DISP Peek" keycap is DELETED.  DISP is decoded nowhere (nav_key() has no branch)
#       and no card sets KEY_DISP; a keycap for a key that cannot work is the defect itself.
#   M2  the hint row says what the keys DO, per mode: NAV "^v Select / <> Page / SET Change /
#       Fn2 Exit", EDIT "^v Value / SET Confirm / Fn2 Cancel".  navv6's single legend called
#       LEFT/RIGHT "Select" (they page) and UP/DOWN "Change" (they select in NAV).
#   M3  the fake clock is GONE.  The top-right slot printed the literal "21:07" -- a string that is
#       always wrong, in exactly the place the camera shows its own time.  It now prints the page
#       position ("3/9"), the payload's one true number for that slot (which also answers the
#       review's L3: there was no page indicator anywhere).
#   L1/L2/L3/M6/L4
#       a key that hits a boundary, and a wrap, now say so in the hint row for ~1 s ("First row" /
#       "Last page" / "List wraps" / "Read-only row"); the value "Off" became "OFF", the spelling
#       the pack already translates (navv6 drew 长曝光降噪 = 开 beside 质感 = Off on one page); and
#       the third accent finally has a Chinese name (Teal = 青色, plus Mono and Leica red).
#
# BASELINE: navv8 = the SEALED navv6 of 2026-12-09 (out/GX9LDR_NAVV6.BIN, 211,008 B,
# sha256 3deaf5a6...; 9 pages / 47 rows / 147 values, OSDOFF, MUTEKEY, the GX9S self-check and the
# navsafe P0 hook fix).  `navv6/navanav.c + v8-edits.patch == navv8/navanav.c` is checked by
# check_navv8.py group 15, and navv4's P0 suite (H1-H7) plus navv4's OSDOFF suite still run against
# THIS binary, so the rebase is behavioural and not merely textual.
#
# Artefact: out/GX9LDR_NAVV8.BIN.
#
# HARD CONSTRAINT: navv2/ navv3/ navv4/ navv5/ navv6/ novahold/ novanav/ hookdraw/ repo/ and the
# released BINs are INPUTS.  This script hashes them before it starts, re-checks them before it
# exits, and writes out/GX9LDR_NAVV8.BIN (and out/NOVALANG_NAVV8.BIN) only -- so "navv8 did not
# touch navv6" is a build gate, not a promise.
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
FINAL="$NOVA/out/GX9LDR_NAVV8.BIN"
PARENT_BIN="$NOVA/out/GX9LDR_NAVV6.BIN"
# the seven released artefacts of the earlier payloads + the two parents navv6 was derived from
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN"
# navv8 derives from the SEALED navv6: navv6/'s sources are an INPUT (they are in PROTECTED_DIRS),
# and its BIN must be the one this build's provenance was verified against -- a rebuilt-and-changed
# navv6 would invalidate "navv8 = navv6 + the UX fixes".
PARENT_BIN_SHA=3deaf5a6624b93ab51ab716ff4f34d52a1495e08cc31a1136cb83ceaa72306e1
# navv8's language pack: 75,008 B, one zh block of 74,956 B (over the shared loader's 64 KiB
# ceiling, which is why i18n_pack_v8.c exists).  Pinned so a translation change is visible here.
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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
  # a subshell: the cd must not leak into the caller's "$OUT/..." paths
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv8.sh: hard constraint -- navv2..navv6/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv8.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv8.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv8.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv8.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv8.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*)
    echo "build_navv8.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT_BIN" ]; then
  echo "build_navv8.sh: missing parent artefact $PARENT_BIN" >&2; exit 1
fi
PARENT_SHA_NOW=$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)
if [ "$PARENT_SHA_NOW" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv8.sh: $PARENT_BIN is not the navv6 this payload was derived from" >&2
  echo "build_navv8.sh:   want $PARENT_BIN_SHA" >&2
  echo "build_navv8.sh:   got  $PARENT_SHA_NOW" >&2
  exit 1
fi
echo "build_navv8.sh: parent navv6 BIN sha256 = $PARENT_SHA_NOW (the derivation is still exact)"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv8.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv8.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv8.sh: navlib/nav_store.c (read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv8.sh: nova_ui/i18n_pack.c (shared loader, unchanged) sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
echo "build_navv8.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv8.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv8.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv8.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv8.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + mute + payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v8.c -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
echo "build_navv8.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv8.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v8.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack_v8.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv8.elf"
llvm-objcopy -O binary "$OUT/navv8.elf" "$OUT/navv8.raw.bin"
"$PY" -B - "$OUT/navv8.raw.bin" "$OUT/navv8.bin" <<'EOF'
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
echo "build_navv8.sh: image $(wc -c < "$OUT/navv8.bin" | tr -d ' ') B"
echo "build_navv8.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v8.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack_v8.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv8-b.elf"
llvm-objcopy -O binary "$OUT/navv8-b.elf" "$OUT/navv8-b.raw.bin"
"$PY" -B - "$OUT/navv8-b.raw.bin" "$OUT/navv8-b.bin" <<'EOF'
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
cmp "$OUT/navv8.bin" "$OUT/navv8-b.bin"
echo "build_navv8.sh: the two links are byte-identical ($(sha256sum "$OUT/navv8.bin" | cut -d' ' -f1))"


llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv8.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv8.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv8.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv8.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv8.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv8.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv8.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv8.bin" "$OUT/navv8.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv8.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv8.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv8.bin" "$OUT/navv8.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv8.sealed.bin" "$OUT/navv8.sealed-b.bin"
"$PY" -B - "$OUT/navv8.bin" "$OUT/navv8.sealed.bin" <<'PYEOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
sealed = open(sys.argv[2], "rb").read()
if sealed[:len(raw)] != raw:
    sys.exit("sealed file does not start with the raw image")
if len(sealed) != len(raw) + 40:
    sys.exit("sealed file is %d B, want raw %d + 40" % (len(sealed), len(raw)))
if sealed[:8] != raw[:8]:
    sys.exit("the 8-byte GXLD head changed (it must not: the trailer is appended after the image)")
if sealed[8:12] != raw[8:12]:
    sys.exit("the first entry instruction changed")
if sealed[len(raw):len(raw) + 4] != b"GX9S":
    sys.exit("no GX9S trailer at the size word")
print("  sealed %d B (raw %d + 40), GXLD head and entry 0x00A13009 unchanged" % (len(sealed), len(raw)))
PYEOF
SEALED_SHA=$(sha256sum "$OUT/navv8.sealed.bin" | cut -d' ' -f1)
echo "build_navv8.sh: sealed sha256=$SEALED_SHA"

echo "build_navv8.sh: language pack (navv6's catalogue, 128 KiB loader ceiling)"
"$PY" -B mklang_v8.py "$OUT/NOVALANG.BIN"
LANG_SHA=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)
LANG_LEN=$(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ')
# the zh block's own size (header: NLNG u16 ver u16 count, then count x 44 B; block at offset 12)
LANG_BLK=$("$PY" -B -c "import struct,sys;d=open(sys.argv[1],'rb').read();print(struct.unpack_from('<I',d,16)[0])" "$OUT/NOVALANG.BIN")
if [ "$LANG_SHA" != "$NOVALANG_SHA" ] || [ "$LANG_LEN" != "$NOVALANG_LEN" ]; then
  echo "build_navv8.sh: the language pack changed ($LANG_LEN B $LANG_SHA)" >&2
  echo "build_navv8.sh:   want $NOVALANG_LEN B $NOVALANG_SHA" >&2
  exit 1
fi
echo "build_navv8.sh: pack $LANG_LEN B sha256=$LANG_SHA"

# Run one gate suite: show its output, abort the build on a non-zero exit, and collect the
# "<N> checks" / "X/Y checks passed" summary line it prints.  build-info.txt then states the REAL
# total instead of a number someone has to keep in step by hand.
CHECKS_FILE="$OUT/checks.txt"
: > "$CHECKS_FILE"
suite() {
  _label=$1; shift
  echo "build_navv8.sh: $_label"
  if ! "$@" > "$OUT/.suite.log" 2>&1; then
    cat "$OUT/.suite.log"
    echo "build_navv8.sh: $_label FAILED" >&2
    return 1
  fi
  cat "$OUT/.suite.log"
  _n=$(sed -n -e 's/^\([0-9]\{1,\}\) checks,.*/\1/p' -e 's/^\([0-9]\{1,\}\)\/\([0-9]\{1,\}\) checks passed/\2/p' "$OUT/.suite.log" | tail -1)
  [ -n "$_n" ] || _n=0
  echo "$_label $_n" >> "$CHECKS_FILE"
  echo
}

suite static-check "$PY" -B check_navv8.py --elf "$OUT/navv8.elf" --bin "$OUT/navv8.bin" --sealed "$OUT/navv8.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su" --su-pages "$OUT/nav_pages_v8.su" --su-gfx "$OUT/gfx.su" --su-ui "$OUT/ui.su" --su-plat "$OUT/plat_gx9.su" --su-osd "$OUT/osd_off.su" --su-mute "$OUT/mute_key.su" --pack "$OUT/NOVALANG.BIN"

suite site-evidence "$PY" -B verify_mutekey_site.py --img "$NOVA/out/gx9_dec/03_program.bin" --bin "$OUT/navv8.bin"

suite mutekey "$PY" -B test_navv8_mutekey.py --bin "$OUT/navv8.bin" --navv4 "$NOVA/out/GX9LDR_NAVV4.BIN" --readelf "$OUT/navanav.readelf.txt"

suite store "$PY" -B test_navv8_store.py

suite pages "$PY" -B test_navv8_pages.py --bin "$OUT/navv8.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"

suite edit "$PY" -B test_navv8_edit.py --bin "$OUT/navv8.bin" --readelf "$OUT/navanav.readelf.txt"
suite ux "$PY" -B test_navv8_ux.py --bin "$OUT/navv8.bin" --readelf "$OUT/navanav.readelf.txt" --out "$OUT/navv8"

suite seal "$PY" -B test_navv8_seal.py --raw "$OUT/navv8.bin" --sealed "$OUT/navv8.sealed.bin" --readelf "$OUT/navanav.readelf.txt"

suite osdoff "$PY" -B run_protected_test.py ../navv4/test_navv4_osdoff.py --bin "$OUT/navv8.bin" --readelf "$OUT/navanav.readelf.txt"

suite hooksafe "$PY" -B run_protected_test.py ../navv4/test_navv4_hooksafe.py --bin "$OUT/navv8.bin" --readelf "$OUT/navanav.readelf.txt"

suite guard "$PY" -B test_navv8_guard.py

cp "$OUT/navv8.sealed.bin" "$FINAL"
RAW_LEN=$(wc -c < "$OUT/navv8.bin" | tr -d ' ')
RAW_SHA=$(sha256sum "$OUT/navv8.bin" | cut -d' ' -f1)
cp "$OUT/NOVALANG.BIN" "$NOVA/out/NOVALANG_NAVV8.BIN"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
TEST_TOTALS=$(awk 'BEGIN{s=0;d=""} {s+=$2; d=d (d==""?"":", ") $1 "(" $2 ")"} END{printf "%d assertions across %d suites -- %s", s, NR, d}' "$CHECKS_FILE")
{
  echo "payload=NOVA-GX9 NAVV8 -- navv6 (sealed) + the six user-visible UX fixes of reports/ux-review-2026-12-09.md"
  echo "provenance=port/gx9/navv8/navanav.c = port/gx9/navv6/navanav.c + v8-edits.patch (the mode is now visible, a hint-row toast, and three log counters; every other line is navv6's)"
  echo "provenance_ui=ui.c/ui.h = navv6's + the preview mark, the EDIT frame, the per-mode hint row, the page indicator, the toasts (v8-edits-ui.patch)"
  echo "provenance_model=nav_pages_v8.c/h = navv6's model with the same 9 pages / 47 rows / 147 values; helps replaced by HELP_PREVIEW on pages 1..8, the per-page preview flag, and Off -> OFF"
  echo "p0_rebase=navv6's navsafe 2026-12-09 fix is carried unchanged: the trampoline is never wiped, hook_swap() has the st.done gate, install() is three-state (ORIG/OUR_PATCH/OTHER, OUR_PATCH adopted), restore_site() reads back, log rel=/sitew=/osdsite=/osdrel=; ../navv4/test_navv4_hooksafe.py H1-H7 run against THIS binary"
  echo "other_sources=plat_gx9.c/h osd_off.c/h mute_key.c/h nav_store_v4.c/h sites.h stub.S stubv.S blob.S blobv.S navanav.ld osd_stub.ld ui_i18n.c are byte-identical to navv6's"
  echo "parent=out/GX9LDR_NAVV6.BIN sha256=$PARENT_SHA_NOW (211008 B, the sealed navv6)"
  echo "file=$FINAL"
  echo "raw_file=$OUT/navv8.bin raw_size=$RAW_LEN raw_sha256=$RAW_SHA"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_store_c_sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
  echo "i18n_pack_c_sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
  echo "entry=0x00A13008 (GXLD + 8; the flashed stub calls base+9, i.e. the Thumb bit)"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image, the 8-byte head is untouched"
  echo "seal_verify=python kit/payload_seal.py verify -> PASS rc=0 (the build runs it, and test_navv8_seal.py S1-S9 re-derives it)"
  echo "seal_policy=entry(): payload_verify(gx, gx[1], loader_status.bytes_read); rc==0 runs; rc==1 runs only when bytes_read==the GXLD size word (exact old format); anything else returns 0 = the stub's .Ldone = stock firmware, no card write, no RAM patch"
  echo "seal_magic=GX9S; trailer fields: fmt=1 abi=1 fw_ver=0x0151 payload_len=$RAW_LEN crc32=the CRC over the raw image; reserved/pad zero"
  echo "log_seal=the first log line carries seal=0 (sealed, trailer verified) or seal=1 (exact old-format image)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navanav.sizes.txt" 2>/dev/null || tail -1 "$OUT/navanav.size.txt")"
  echo "pages=9: Interface(4) / Image Quality(6) / Exposure(5) / Focus(6) / Video(8) / Overlays(3) / Looks(7) / Operation(5) / Audio(3) = 47 rows, 147 values"
  echo "ux_h1=pages 1..8 are DISPLAY ONLY and now say so: 43 of the 47 rows draw \" *\" after their label and after their card caption, and their help is HELP_PREVIEW (\"Preview only: does not change the camera\").  Page 0's four rows carry NO mark (three persist a number in a:\\NOVAUI.CFG, one recolours the page).  The set comes from nav_confirm_edit()'s ui_page_index()==0 gate, reported by nav_page_row_preview()"
  echo "ux_h3=SET is a visible event: entering/leaving EDIT repaints the locked row (2 px accent frame, rail 3->5 px, a \">\" cursor) and the hint row (words change); the navv4 assertion \"entering EDIT wrote not one framebuffer byte\" is REVERSED in test_navv8_edit.py (E2: the frames differ by a measured pixel count)"
  echo "ux_hint_nav=^v Select  <> Page  SET Change  Fn2 Exit   (zh: 选择 / 翻页 / 修改 / 退出)"
  echo "ux_hint_edit=^v Value  SET Confirm  Fn2 Cancel      (zh: 改值 / 确认 / 取消)"
  echo "ux_m1=DISP Peek is DELETED: nav_key() decodes no DISP bit and no card sets KEY_DISP, so the keycap advertised a key that cannot work"
  echo "ux_m3=no fake clock: the top-right slot prints the page position \"3/9\" (payload state) instead of the literal 21:07"
  echo "ux_toasts=a key that hits a boundary, or a wrap, answers in the hint row for ~1 s: First row / Last row / First page / Last page / List wraps (once per EDIT session) / Read-only row"
  echo "ux_m6=the value \"Off\" is \"OFF\" in all 7 lists that had it, the spelling the pack already translates (navv6 drew 长曝光降噪 = 开 beside 质感 = Off)"
  echo "ux_l4=Teal/Mono/Leica red now have Chinese names (青色/单色/徕卡红); zh.txt itself is untouched"
  echo "language=read-only row 0: value list = {Chinese} (navv6's product string, translated to 简体中文); help says the pack carries Simplified Chinese only; SET enters no EDIT and now says \"Read-only row\" in the hint row; the file still persists LANG_IDX=0"
  echo "language_pack=out/NOVALANG_NAVV8.BIN $LANG_LEN B sha256=$LANG_SHA -- one zh block of $LANG_BLK B, 86 strings (navv6: 69), over the shared 64 KiB buffer, hence i18n_pack_v8.c (128 KiB); the shared port/gx9/nova_ui/i18n_pack.c is untouched"
  echo "language_catalogue=shared zh.txt (unmodified, sha256 as navv5/navv6 consumed) + navv8/lang_zh_v8.txt merged at pack time, catalogue en.txt + navv8/lang_extra_v8.txt; navv8 does NOT append to the shared files because build_navv5.sh and build_navv6.sh pin the packs generated from them"
  echo "osdoff=CFG OSDOFF=0/1 (default 0); 1 patches the visibility applier via the 28 B stub at 0x03E9F0C8 and clears v[8] on LCD only (0x05EE5DE4+0x1CC bit0)"
  echo "osd_stub_bytes=$(wc -c < "$OUT/stubv.bin" | tr -d ' ') at 0x03E9F0C8 (after the 48 B swap stub; 104 B slot total)"
  echo "mutekey=CFG MUTEKEY=0/1 (default 0); 1 overwrites the 4 bytes at 0x041B4EE4 with 01 20 70 47 (movs r0,#1; bx lr) and restores the original 30 b5 85 b0 on every way out of the hold"
  echo "mutekey_site=0x041B4EE4 original=0xB085B530 (30 b5 85 b0) patch=0x47702001 (01 20 70 47)"
  echo "mutekey_gates=site word + previous halfword 0xBDF8 + words at +4/+8 (0x24004605/0x20062201) + tail 0xFEEDF065 + caller bl 0xF920F7FF/cbz 0xB118; KEYADDR must be 0x062191A8 (else mute=0x47)"
  echo "mutekey_cache=dcache_clean 0x0432688C -> icache_invalidate_all 0x043269A0 -> read back, one retry, both on install and on release"
  echo "mutekey_log=mutereq= mute= mutest= muteq= mutel= (mute= 0 never patched / 1 patched / 0x4x refused)"
  echo "mutekey_writes=the 4 site bytes only: never the key word 0x062191A8, never key+0x50, never the busy latch 0x05ECAC8C, no key-task hook, no trampoline"
  echo "mutekey_evidence=reports/swallow-study-2026-12-09.md; out/swallow-study/verify_sites.py 22/22 PASS; port/gx9/navv6/out/mutekey/verify_site.json S1-S9"
  echo "page_keys=KEY_PREV/KEY_NEXT are CFG bit masks, default 0 = OFF (the GX9 left/right masks are not measured); PAGE= opens on a page 0..8"
  echo "accent=pages.c:254-255 acc[] {Lumix yellow, Leica red, Teal, Mono}; the Accent colour row (page 0 row 3) selects it"
  echo "framebuffer=the surface record's front, and ONLY the measured pair {0x09DB0800,0x09A2C800}"
  echo "config=a:\\NOVAHOLD.CFG (fallback a:\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "store=a:\\NOVAUI.CFG (LANG_IDX / MENU_STYLE / S9_GUIDE / ACCENT; foreign keys preserved)"
  echo "log=a:\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07) KEY_PREV=0 KEY_NEXT=0"
  echo "mode=NAV default; SET enters EDIT on a row with 2+ values (row locked, UP/DOWN cycle) and now REPAINTS the row + hint row; SET confirms (repaints back); BACK cancels (repaints); BACK in NAV exits; page keys are ignored in EDIT"
  echo "render=page flip = recompose; list-window scroll = recompose; selection move = two rows; value step = row + card; MODE change = row + hint row; toast = hint row"
  echo "log_paths=redraws=/navbands= (two-row move), scrolls= (window scroll), pagesw=/pageblocked= (page keys), editbands= (value step), modebands= (mode change), hintbands=/toasts= (hint-row messages)"
  echo "tests=$TEST_TOTALS"
  echo "test_suites=$(sed 's/ /:/2' "$CHECKS_FILE" | tr '\n' ' ')"
  echo "novahold_regression=not run on navv8: novahold's pixel oracle models the OLD page 0 (the 20-language row); test_navv8_edit.py K4 asserts navv8 equals novahold everywhere EXCEPT that row and the card"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"


echo "build_navv8.sh: hard constraint re-check (protected BINs + source manifest + parent BIN)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv8.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv8.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
if [ "$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv8.sh: the parent navv6 BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv8.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv8.sh: protected source manifest unchanged"
echo "build_navv8.sh: parent navv6 BIN unchanged"

echo
echo "build_navv8.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  pack     : $NOVA/out/NOVALANG_NAVV8.BIN ($LANG_LEN B, sha256 $LANG_SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/mutekey/verify_site.out"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG (OSDOFF=1 MUTEKEY=1) + a:\\\\NOVALANG.BIN"
