#!/bin/sh
# build_navv6.sh -- one command for the GX9 navv6 payload: navv5 (OSDOFF, MUTEKEY) + three new menu
# pages (9 pages / 47 rows / 147 values) + the read-only Language row.
#
#   sh port/gx9/navv6/build_navv6.sh
#
# WHAT NAVV6 CHANGES (both documented in README.md, both in nav_pages_v6.c)
#   1. MORE MENU PAGES.  navv5's six pages (Interface / Image Quality / Exposure / Focus / Video /
#      Overlays) become nine: Looks (pages.c:269), Operation (natmenu_table.inc:749) and Audio
#      (:745), plus one row on each of Image Quality (:588), Exposure (pages.c:208) and Focus
#      (:649,:650).  Every new row carries its file:line in the source.  The interaction layer is
#      unchanged; only the model's page list changed.
#   2. THE LANGUAGE ROW IS READ-ONLY.  navv5 offered 20 upstream language names while the card's
#      NOVALANG.BIN carried one block (Chinese) and the payload picks the block by `LANG=` in
#      NOVAUI.CFG, never by this row -- so choosing "French" changed a persisted index and nothing
#      on screen.  navv6 keeps the ONE value the pack can really draw and says so in the help text;
#      SET on it enters nothing (navanav.c refuses a row with fewer than two values).  The pack's
#      zh block is 68,116 B, over the shared loader's 64 KiB buffer, so navv6 owns a copy of
#      i18n_pack.c with a 128 KiB ceiling (i18n_pack_v6.c); the shared file is untouched.
#   3. PAYLOAD SELF-CHECK (new in navv6).  entry() verifies the GX9S trailer kit/payload_seal.py
#      appends (fmt / abi / fw_ver / payload_len / crc32 / flags) BEFORE it touches one byte of RAM.
#      The released artefact out/GX9LDR_NAVV6.BIN is the SEALED file (raw + 40 B); the GXLD head is
#      unchanged, so entry is still 0x00A13009.  POLICY: rc 0 (sealed, intact) -> run; rc 1 with
#      bytes_read == the GXLD size word (a genuine pre-trailer image) -> run as old format; anything
#      else -> return 0, which is the stub's .Ldone: stock firmware path, no card write, no RAM
#      patch.  The build seals twice and requires the two files to be byte-identical.
#
# BASELINE: navv6 = the P0-FIXED navv5 of 2026-12-09 (never-wipe trampoline, hook_swap's done gate,
# three-state install with adoption, read-back restore, rel=/sitew=/osdsite=/osdrel=) + the two
# product changes above.  `navv5/navanav.c + v6-edits.patch == navv6/navanav.c` is checked by
# check_navv6.py group 15, and test_navv4_hooksafe.py H1-H7 (navv4's P0 suite, read-only) runs
# against THIS binary so the rebase is behavioural, not textual.
#
# Artefact: out/GX9LDR_NAVV6.BIN.
#
# HARD CONSTRAINT: navv2/, navv3/, navv4/, navv5/, novahold/, novanav/, hookdraw/, repo/ and the
# seven released BINs PLUS navv4/navv5 are INPUTS.  This script hashes them before it starts,
# re-checks them before it exits, and writes out/GX9LDR_NAVV6.BIN (and out/NOVALANG_NAVV6.BIN) only.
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
FINAL="$NOVA/out/GX9LDR_NAVV6.BIN"
PARENT_BIN="$NOVA/out/GX9LDR_NAVV5.BIN"
# the seven released artefacts of the earlier payloads + the two parents navv6 was derived from
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN"
# navv6 derives from navv5: its sources are an INPUT, and its BIN must be the one this build's
# provenance was verified against (a rebuilt-and-changed navv5 would invalidate "navv6 = navv5 + ...")
PARENT_BIN_SHA=aeba46c0fbb8e2a135dd0dffda7f0ac627cd87f84a9e15585cb40bb282b6459f
# navv6's language pack: 68,168 B, one zh block of 68,116 B (over the shared loader's 64 KiB
# ceiling, which is why i18n_pack_v6.c exists).  Pinned so a translation change is visible here.
NOVALANG_SHA=07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c
NOVALANG_LEN=68168
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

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

echo "build_navv6.sh: hard constraint -- navv2/navv3/navv4/navv5/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv6.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv6.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv6.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv6.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv6.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*)
    echo "build_navv6.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT_BIN" ]; then
  echo "build_navv6.sh: missing parent artefact $PARENT_BIN" >&2; exit 1
fi
PARENT_SHA_NOW=$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)
if [ "$PARENT_SHA_NOW" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv6.sh: $PARENT_BIN is not the navv5 this payload was derived from" >&2
  echo "build_navv6.sh:   want $PARENT_BIN_SHA" >&2
  echo "build_navv6.sh:   got  $PARENT_SHA_NOW" >&2
  exit 1
fi
echo "build_navv6.sh: parent navv5 BIN sha256 = $PARENT_SHA_NOW (the derivation is still exact)"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv6.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv6.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv6.sh: navlib/nav_store.c (read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv6.sh: nova_ui/i18n_pack.c (shared loader, unchanged) sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
echo "build_navv6.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv6.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv6.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv6.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv6.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + mute + payload"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v6.c -o "$OUT/i18n_pack_v6.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v6.c -o "$OUT/nav_pages_v6.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
echo "build_navv6.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv6.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v6.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack_v6.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv6.elf"
llvm-objcopy -O binary "$OUT/navv6.elf" "$OUT/navv6.raw.bin"
"$PY" -B - "$OUT/navv6.raw.bin" "$OUT/navv6.bin" <<'EOF'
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
echo "build_navv6.sh: image $(wc -c < "$OUT/navv6.bin" | tr -d ' ') B"
echo "build_navv6.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v6.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/ui.o" "$OUT/i18n_pack_v6.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv6-b.elf"
llvm-objcopy -O binary "$OUT/navv6-b.elf" "$OUT/navv6-b.raw.bin"
"$PY" -B - "$OUT/navv6-b.raw.bin" "$OUT/navv6-b.bin" <<'EOF'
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
cmp "$OUT/navv6.bin" "$OUT/navv6-b.bin"
echo "build_navv6.sh: the two links are byte-identical ($(sha256sum "$OUT/navv6.bin" | cut -d' ' -f1))"


llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv6.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv6.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv6.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv6.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv6.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv6.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv6.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv6.bin" "$OUT/navv6.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv6.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv6.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv6.bin" "$OUT/navv6.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv6.sealed.bin" "$OUT/navv6.sealed-b.bin"
"$PY" -B - "$OUT/navv6.bin" "$OUT/navv6.sealed.bin" <<'PYEOF'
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
SEALED_SHA=$(sha256sum "$OUT/navv6.sealed.bin" | cut -d' ' -f1)
echo "build_navv6.sh: sealed sha256=$SEALED_SHA"

echo "build_navv6.sh: language pack (navv6's catalogue, 128 KiB loader ceiling)"
"$PY" -B mklang_v6.py "$OUT/NOVALANG.BIN"
LANG_SHA=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)
LANG_LEN=$(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ')
if [ "$LANG_SHA" != "$NOVALANG_SHA" ] || [ "$LANG_LEN" != "$NOVALANG_LEN" ]; then
  echo "build_navv6.sh: the language pack changed ($LANG_LEN B $LANG_SHA)" >&2
  echo "build_navv6.sh:   want $NOVALANG_LEN B $NOVALANG_SHA" >&2
  exit 1
fi
echo "build_navv6.sh: pack $LANG_LEN B sha256=$LANG_SHA"

echo "build_navv6.sh: static checks (navv5's 18 groups + the model, the P0 rebase, the self-check)"
"$PY" -B check_navv6.py --elf "$OUT/navv6.elf" --bin "$OUT/navv6.bin" --sealed "$OUT/navv6.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --su "$OUT/navanav.su" --su-pages "$OUT/nav_pages_v6.su" --su-gfx "$OUT/gfx.su" --su-ui "$OUT/ui.su" --su-plat "$OUT/plat_gx9.su" --su-osd "$OUT/osd_off.su" --su-mute "$OUT/mute_key.su" --pack "$OUT/NOVALANG.BIN"

echo "build_navv6.sh: the site evidence, re-derived from the image this build used (S1-S9)"
"$PY" -B verify_mutekey_site.py --img "$NOVA/out/gx9_dec/03_program.bin" --bin "$OUT/navv6.bin"

echo "build_navv6.sh: MUTEKEY contract under unicorn (T1-T6, re-based for the page model)"
"$PY" -B test_navv6_mutekey.py --bin "$OUT/navv6.bin" --navv4 "$NOVA/out/GX9LDR_NAVV4.BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv6.sh: persistence suite (S1-S8, re-based for the read-only row)"
"$PY" -B test_navv6_store.py

echo "build_navv6.sh: pages + accent + nine-page + new-page + language contract (P1-P7)"
"$PY" -B test_navv6_pages.py --bin "$OUT/navv6.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"

echo "build_navv6.sh: EDIT contract + the read-only row (K1-K4, E0-E8)"
"$PY" -B test_navv6_edit.py --bin "$OUT/navv6.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv6.sh: the payload self-check (S0-S9 PC + R1-R8 runtime): sealed runs, one flipped byte does not"
"$PY" -B test_navv6_seal.py --raw "$OUT/navv6.bin" --sealed "$OUT/navv6.sealed.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv6.sh: navv4's OSDOFF contract against the real builder/applier (O0-O4)"
"$PY" -B run_protected_test.py ../navv4/test_navv4_osdoff.py --bin "$OUT/navv6.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv6.sh: navv4's P0 hook-recovery contract (H1-H7) against THIS binary"
"$PY" -B run_protected_test.py ../navv4/test_navv4_hooksafe.py --bin "$OUT/navv6.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv6.sh: release guard (7 released BINs + navv4/navv5, shared language catalogues, protected tree)"
"$PY" -B test_navv6_guard.py

cp "$OUT/navv6.sealed.bin" "$FINAL"
RAW_LEN=$(wc -c < "$OUT/navv6.bin" | tr -d ' ')
RAW_SHA=$(sha256sum "$OUT/navv6.bin" | cut -d' ' -f1)
cp "$OUT/NOVALANG.BIN" "$NOVA/out/NOVALANG_NAVV6.BIN"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
{
  echo "payload=NOVA-GX9 NAVV6 -- the P0-fixed navv5 + three new menu pages + the read-only Language row + a sealed self-check"
  echo "provenance=port/gx9/navv6/navanav.c = port/gx9/navv5/navanav.c (the P0-fixed navv5 of 2026-12-09) + v6-edits.patch (8 hunks: the page count, the read-only-row guard, the payload self-check; every other change is prose)"
  echo "p0_rebase=navsafe 2026-12-09: the trampoline is never wiped, hook_swap() has the st.done gate, install() is three-state (ORIG/OUR_PATCH/OTHER, OUR_PATCH adopted), restore_site() reads back, and the log carries rel=/sitew=/osdsite=/osdrel=; osd_off.c/h are navv5's byte for byte; ../navv4/test_navv4_hooksafe.py H1-H7 run against THIS binary"
  echo "other_sources=ui_i18n.c nav_store_v4.c/h osd_off.c/h plat_gx9.c/h sites.h stub.S stubv.S blob.S blobv.S navanav.ld osd_stub.ld mute_key.c/h are byte-identical to navv5's; nav_pages_v6.c/h replace nav_pages_v4.c/h; ui.c carries the page-0 changes; i18n_pack_v6.c is the shared loader with a 128 KiB ceiling"
  echo "parent=out/GX9LDR_NAVV5.BIN sha256=$PARENT_SHA_NOW"
  echo "file=$FINAL"
  echo "raw_file=$OUT/navv6.bin raw_size=$RAW_LEN raw_sha256=$RAW_SHA"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_store_c_sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
  echo "i18n_pack_c_sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
  echo "entry=0x00A13008 (GXLD + 8; the flashed stub calls base+9, i.e. the Thumb bit)"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image, the 8-byte head is untouched"
  echo "seal_verify=python kit/payload_seal.py verify -> PASS rc=0 (the build runs it, and test_navv6_seal.py S1-S9 re-derives it)"
  echo "seal_policy=entry(): payload_verify(gx, gx[1], loader_status.bytes_read); rc==0 runs; rc==1 runs only when bytes_read==the GXLD size word (exact old format); anything else returns 0 = the stub's .Ldone = stock firmware, no card write, no RAM patch"
  echo "seal_magic=GX9S; trailer fields: fmt=1 abi=1 fw_ver=0x0151 payload_len=$RAW_LEN crc32=the CRC over the raw image; reserved/pad zero"
  echo "log_seal=the first log line carries seal=0 (sealed, trailer verified) or seal=1 (exact old-format image)"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "_end=0x$END"
  echo "sizes=$(tail -1 "$OUT/navanav.size.txt")"
  echo "pages=9: Interface(4) / Image Quality(6) / Exposure(5) / Focus(6) / Video(8) / Overlays(3) / Looks(7) / Operation(5) / Audio(3) = 47 rows, 147 values"
  echo "pages_added=Looks (pages.c:269), Operation (natmenu_table.inc:749), Audio (natmenu_table.inc:745); rows added: Vignetting Comp. (:588), Exposure comp. in M (pages.c:208), AF/AE Lock Hold (:649), AF+MF (:650)"
  echo "language=read-only row 0: value list = {Chinese} (navv6's product string, translated to 简体中文); help says the pack carries Simplified Chinese only; SET enters no EDIT (navanav.c: ui_value_count(row) < 2 -> return); the file still persists LANG_IDX=0"
  echo "language_pack=out/NOVALANG_NAVV6.BIN $LANG_LEN B sha256=$LANG_SHA -- one zh block of 68,116 B, over the shared 64 KiB buffer, hence i18n_pack_v6.c (128 KiB); the shared port/gx9/nova_ui/i18n_pack.c is untouched"
  echo "language_catalogue=shared zh.txt (136 lines, sha256 as navv5 consumed) + navv6/lang_zh_v6.txt merged at pack time; navv6 does NOT append to the shared file because build_navv5.sh:182 pins the pack generated from it"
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
  echo "config=a:\\\\NOVAHOLD.CFG (fallback a:\\\\HOOKDRAW.CFG) -- the novahold card contract, unchanged"
  echo "store=a:\\\\NOVAUI.CFG (LANG_IDX / MENU_STYLE / S9_GUIDE / ACCENT; foreign keys preserved)"
  echo "log=a:\\\\NOVAHOLD.LOG (novahold's name on purpose: its suites read it for the regression)"
  echo "keys=KEYADDR=0x062191A8 KEY_UP=8 KEY_DOWN=10 KEY_SET=1000 KEY_BACK=80 KEY_AFAE=400 (measured 2026-12-07) KEY_PREV=0 KEY_NEXT=0"
  echo "mode=NAV default; SET enters EDIT on a row with 2+ values (row locked, UP/DOWN cycle); SET confirms; BACK cancels; BACK in NAV exits; page keys are ignored in EDIT"
  echo "render=page flip = recompose; list-window scroll = recompose; selection move = two rows; value step = row + card"
  echo "tests=check_navv6.py (499) + verify_mutekey_site.py (19) + test_navv6_mutekey.py (138) + test_navv6_store.py (41) + test_navv6_pages.py (423) + test_navv6_edit.py (227) + test_navv6_seal.py (85) + ../navv4/test_navv4_osdoff.py (43) + ../navv4/test_navv4_hooksafe.py (57) + test_navv6_guard.py (23) = 1555 assertions"
  echo "novahold_regression=not run on navv6: novahold's pixel oracle models the OLD page 0 (the 20-language row); test_navv6_edit.py K4 asserts navv6 equals novahold everywhere EXCEPT that row and the card"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv6.sh: hard constraint re-check (protected BINs + source manifest + parent BIN)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv6.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv6.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
if [ "$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv6.sh: the parent navv5 BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv6.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv6.sh: protected source manifest unchanged"
echo "build_navv6.sh: parent navv5 BIN unchanged"

echo
echo "build_navv6.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  pack     : $NOVA/out/NOVALANG_NAVV6.BIN ($LANG_LEN B, sha256 $LANG_SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt $OUT/mutekey/verify_site.out"
echo "  next     : card root a:\\\\GX9LDR.BIN + a:\\\\NOVAHOLD.CFG (OSDOFF=1 MUTEKEY=1) + a:\\\\NOVALANG.BIN"
