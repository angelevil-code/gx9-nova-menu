#!/bin/sh
# build_navv7.sh -- one command for the GX9 navv7 payload: navv6 + TWO third-party, hardware-verified
# improvements (both re-derived byte by byte from OUR out/gx9_dec/03_program.bin before use).
#
#   sh port/gx9/navv7/build_navv7.sh
#
# WHAT NAVV7 CHANGES (README.md has the full evidence and the limits; the sources are smp_sync.S,
# smp_sync.c and mute_key2.c/h + mute_key2.S)
#   1. SMP CODE PUBLISH (P0).  navv6 wrote instruction bytes and then called the firmware helper
#      0x043269A0 (icache_invalidate_all), whose last operation is ICIALLU -- a LOCAL invalidate.
#      The GX9 is a Cortex-A7 SMP part; the other core could keep executing the old B.W.  navv7
#      routes EVERY code write (swap stub, funnel, OSDOFF stub/applier, MUTEKEY site) through
#      gx9_code_write(): IRQ_LOCK(0x04326468) ... stores ... DCCMVAC + DSB + ICIALLUIS + ICIALLU +
#      BPIALLIS + BPIALL + DSB + ISB ... IRQ_RESTORE(0x041B1C30).  CFG SMPSYNC=0 keeps the old
#      local-only path as a documented escape hatch (the ACTLR is logged so the SMP bit is visible).
#   2. MUTEKEY=2, THE SELECTIVE KEY FILTER.  CFG MUTEKEY is now 0 (off, default) / 1 (the navv5
#      full mute at 0x041B4EE4) / 2 (navv7: the 0x041B5C2C `bl 0x041B5150` is redirected to an
#      8-byte thunk that calls the firmware's key-record builder, clears MUTE_MASK's bits in the
#      0x062191F8 record and resumes at 0x041B5C30).  MUTE_MASK defaults to the six keys the menu
#      decodes (UP/DOWN/PREV/NEXT/SET/BACK); the shutter, AE-LOCK (KEY_AFAE) and power bits are NOT
#      in that default, so those keys keep reaching the firmware while the menu keys do not.
#      MUTEKEY=0/1 are navv6, bit for bit (the build's equivalence suite compares frames, shadow
#      block and every log field against out/GX9LDR_NAVV6.BIN).
#
# BASELINE: navv7 = navv6 (9 pages / 47 rows / 147 values, read-only Language row, GX9S self-check)
# + the two changes above.  navv6/ is an INPUT of this build (manifest-gated, never written).
#
# Artefact: out/GX9LDR_NAVV7.BIN (SEALED: raw + 40 B GX9S trailer).
#
# HARD CONSTRAINT: navv2..navv6, novahold/, novanav/, hookdraw/, repo/ and the NINE released BINs
# (NOVAHOLD, NOVAHOLD_ZH, NOVAHOLD_PIN_ZH, NOVANAV, NOVANAV_EDIT, NAVV2..NAVV6) are INPUTS.  This
# script hashes them before it starts, re-checks them before it exits, and writes
# out/GX9LDR_NAVV7.BIN (and out/NOVALANG_NAVV7.BIN) only.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF.
# PYTHONDONTWRITEBYTECODE / -B: importing the shared harness must not create a __pycache__ inside a
# protected directory (those are read-only inputs).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV7.BIN"
PARENT_BIN="$NOVA/out/GX9LDR_NAVV6.BIN"
# the nine released artefacts of the earlier payloads (navv6's list) + navv6 itself
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN"
# navv7 derives from navv6: its sources are an INPUT, and its BIN must be the one this build's
# provenance was verified against.
PARENT_BIN_SHA=3deaf5a6624b93ab51ab716ff4f34d52a1495e08cc31a1136cb83ceaa72306e1
# navv7's language pack: navv6's catalogue, byte for byte (mklang_v6.py is copied unchanged; the
# product strings did not change in navv7).
NOVALANG_SHA=07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c
NOVALANG_LEN=68168
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# Root files owned by the lead (_todo.json / CURRENT.md / verify_all.sh) are deliberately NOT in the
# gate: the lead updates them while this payload is being built, and this script must not mistake
# that for its own change.
#
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact that the other builds in
# verify_all.sh refresh, so putting it in the baseline makes this build fail on ORDER, not on
# content (navv4 learned that on 2026-12-08).  Only source inputs and the released BINs are gated.
manifest() {
  # a subshell: the cd must not leak into the caller's "$OUT/..." paths
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv7.sh: hard constraint -- navv2..navv6/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv7.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv7.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv7.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv7.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv7.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*)
    echo "build_navv7.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT_BIN" ]; then
  echo "build_navv7.sh: missing parent artefact $PARENT_BIN" >&2; exit 1
fi
PARENT_SHA_NOW=$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)
if [ "$PARENT_SHA_NOW" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv7.sh: $PARENT_BIN is not the navv6 this payload was derived from" >&2
  echo "build_navv7.sh:   want $PARENT_BIN_SHA" >&2
  echo "build_navv7.sh:   got  $PARENT_SHA_NOW" >&2
  exit 1
fi
echo "build_navv7.sh: parent navv6 BIN sha256 = $PARENT_SHA_NOW (the derivation is still exact)"

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv7.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv7.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv7.sh: navlib/nav_store.c (read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv7.sh: nova_ui/i18n_pack.c (shared loader, unchanged) sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
echo "build_navv7.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv7.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv7.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv7.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv7.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry (navv7)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv7.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + mute + SMP + payload"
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
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
echo "build_navv7.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv7.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v6.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/mute_key2.o" "$OUT/mute_key2_asm.o" "$OUT/smp_sync.o" "$OUT/smp_sync_asm.o" "$OUT/ui.o" "$OUT/i18n_pack_v6.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv7.elf"
llvm-objcopy -O binary "$OUT/navv7.elf" "$OUT/navv7.raw.bin"
"$PY" -B - "$OUT/navv7.raw.bin" "$OUT/navv7.bin" <<'EOF'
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
echo "build_navv7.sh: image $(wc -c < "$OUT/navv7.bin" | tr -d ' ') B"
echo "build_navv7.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v6.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/mute_key2.o" "$OUT/mute_key2_asm.o" "$OUT/smp_sync.o" "$OUT/smp_sync_asm.o" "$OUT/ui.o" "$OUT/i18n_pack_v6.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv7-b.elf"
llvm-objcopy -O binary "$OUT/navv7-b.elf" "$OUT/navv7-b.raw.bin"
"$PY" -B - "$OUT/navv7-b.raw.bin" "$OUT/navv7-b.bin" <<'EOF'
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
cmp "$OUT/navv7.bin" "$OUT/navv7-b.bin"
echo "build_navv7.sh: the two links are byte-identical ($(sha256sum "$OUT/navv7.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv7.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv7.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv7.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv7.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv7.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv7.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv7.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv7.bin" "$OUT/navv7.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv7.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv7.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv7.bin" "$OUT/navv7.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv7.sealed.bin" "$OUT/navv7.sealed-b.bin"
"$PY" -B - "$OUT/navv7.bin" "$OUT/navv7.sealed.bin" <<'PYEOF'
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
SEALED_SHA=$(sha256sum "$OUT/navv7.sealed.bin" | cut -d' ' -f1)
echo "build_navv7.sh: sealed sha256=$SEALED_SHA"

echo "build_navv7.sh: language pack (navv6's catalogue, copied unchanged)"
"$PY" -B mklang_v6.py "$OUT/NOVALANG.BIN"
LANG_SHA=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)
LANG_LEN=$(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ')
if [ "$LANG_SHA" != "$NOVALANG_SHA" ] || [ "$LANG_LEN" != "$NOVALANG_LEN" ]; then
  echo "build_navv7.sh: the language pack changed ($LANG_LEN B $LANG_SHA)" >&2
  echo "build_navv7.sh:   want $NOVALANG_LEN B $NOVALANG_SHA" >&2
  exit 1
fi
echo "build_navv7.sh: pack $LANG_LEN B sha256=$LANG_SHA"

echo "build_navv7.sh: static checks (navv7: the two improvements + the navv6 model, P0 rebase and seal)"
"$PY" -B check_navv7.py --elf "$OUT/navv7.elf" --bin "$OUT/navv7.bin" --sealed "$OUT/navv7.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --img "$NOVA/out/gx9_dec/03_program.bin" --pb1 "$NOVA/out/gx9_dec/05_postboot1.bin" --pack "$OUT/NOVALANG.BIN"

echo "build_navv7.sh: the MUTEKEY=1 site evidence, re-derived from the image this build used (S1-S9)"
"$PY" -B verify_mutekey_site.py --img "$NOVA/out/gx9_dec/03_program.bin" --bin "$OUT/navv7.bin"

echo "build_navv7.sh: THE NAVV7 IMPROVEMENTS under unicorn (V1-V9: SMP publish + MUTEKEY=2 + equivalence)"
"$PY" -B test_navv7_mutekey.py --bin "$OUT/navv7.bin" --navv6 "$NOVA/out/GX9LDR_NAVV6.BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: MUTEKEY=0/1 byte-equivalence with navv6 (E1-E5)"
"$PY" -B test_navv7_equiv.py --bin "$OUT/navv7.bin" --navv6 "$NOVA/out/GX9LDR_NAVV6.BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: navv6's MUTEKEY contract (T1-T6) still holds against THIS binary"
"$PY" -B ../navv6/test_navv6_mutekey.py --bin "$OUT/navv7.bin" --navv4 "$NOVA/out/GX9LDR_NAVV4.BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: navv6's persistence suite (S1-S8) against THIS binary"
"$PY" -B ../navv6/test_navv6_store.py

echo "build_navv7.sh: navv6's pages/accent/language contract (P1-P7) against THIS binary"
"$PY" -B ../navv6/test_navv6_pages.py --bin "$OUT/navv7.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"

echo "build_navv7.sh: navv6's EDIT contract (K1-K4, E0-E8) against THIS binary"
"$PY" -B ../navv6/test_navv6_edit.py --bin "$OUT/navv7.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: the payload self-check (S0-S9 PC + R1-R8 runtime) against THIS binary"
"$PY" -B ../navv6/test_navv6_seal.py --raw "$OUT/navv7.bin" --sealed "$OUT/navv7.sealed.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: navv4's OSDOFF contract against the real builder/applier (O0-O4)"
"$PY" -B run_protected_test.py ../navv4/test_navv4_osdoff.py --bin "$OUT/navv7.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: navv4's P0 hook-recovery contract (H1-H7) against THIS binary"
"$PY" -B run_protected_test.py ../navv4/test_navv4_hooksafe.py --bin "$OUT/navv7.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv7.sh: release guard (9 released BINs + navv6, shared catalogues, protected tree)"
"$PY" -B test_navv7_guard.py

cp "$OUT/navv7.sealed.bin" "$FINAL"
RAW_LEN=$(wc -c < "$OUT/navv7.bin" | tr -d ' ')
RAW_SHA=$(sha256sum "$OUT/navv7.bin" | cut -d' ' -f1)
cp "$OUT/NOVALANG.BIN" "$NOVA/out/NOVALANG_NAVV7.BIN"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
SYNC_ADDR=$(grep -E ' [Tt] gx9_icache_sync_smp$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
THUNK_ADDR=$(grep -E ' [Tt] gx9_mute2_entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
{
  echo "payload=NOVA-GX9 NAVV7 -- navv6 + SMP code publish (improvement 1) + MUTEKEY=2 selective key filter (improvement 2)"
  echo "provenance=port/gx9/navv7/ = port/gx9/navv6/ (byte-identical where untouched) + smp_sync.S/.c/h, mute_key2.S/.c/h, the navv7 edits in navanav.c/mute_key.c/osd_off.c, and test_navv7_*.py; navv6 itself is an INPUT and is manifest-gated"
  echo "third_party=https://github.com/FuchaZ/gx9-firmware-lab/issues/1 (DC-GX9 v1.5 / fw 0x0151: 9^3 hardware 3D LUT + resident HUD report); the two improvements used here were re-derived byte by byte from OUR out/gx9_dec/03_program.bin before implementation -- see README.md 1.1/2.1"
  echo "parent=out/GX9LDR_NAVV6.BIN sha256=$PARENT_SHA_NOW"
  echo "file=$FINAL"
  echo "raw_file=$OUT/navv7.bin raw_size=$RAW_LEN raw_sha256=$RAW_SHA"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_store_c_sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
  echo "i18n_pack_c_sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
  echo "entry=0x00A13008 (GXLD + 8; the flashed stub calls base+9, i.e. the Thumb bit)"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image, the 8-byte head is untouched"
  echo "seal_verify=python kit/payload_seal.py verify -> PASS rc=0 (the build runs it, and test_navv6_seal.py re-derives it against this binary)"
  echo "seal_policy=entry(): payload_verify(gx, gx[1], loader_status.bytes_read); rc==0 runs; rc==1 runs only when bytes_read==the GXLD size word; anything else returns 0 = the stub's .Ldone = stock firmware, no card write, no RAM patch"
  echo "hook_site=0x0480A442 (swap funnel; 40 4a 70 b5 unique in postboot1)"
  echo "stub_bytes=$(wc -c < "$OUT/stubh.bin" | tr -d ' ') at 0x03E9F098 (104 B padding of the loader slot)"
  echo "slot_layout=+0..47 swap stub / +48..75 OSDOFF stub (only when OSDOFF=1) / +76..83 MUTEKEY=2 thunk (only when MUTEKEY=2) / +84..103 0xFF"
  echo "smp_sync=gx9_icache_sync_smp at 0x$SYNC_ADDR (ARM mode, even address; 19 instructions / 76 B: DCCMVAC loop + DSB + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL + DSB + ISB + bx lr)"
  echo "smp_sync_sequence=DCCMVAC(ee072f3a) DSB(f57ff04f) ICIALLUIS(ee070f11) ICIALLU(ee070f15) BPIALLIS(ee070fd1) BPIALL(ee070fd5) DSB ISB"
  echo "smp_lock=IRQ_LOCK 0x04326468 (mrs r3,apsr / cpsid i / per-CPU nesting / mov r0,r3) + IRQ_RESTORE 0x041B1C30 (msr cpsr_c,r0); every code write is inside that pair"
  echo "smp_fallback=CFG SMPSYNC=0 reverts to the navv6 local path (dcache_clean 0x0432688C + icache_invalidate_all 0x043269A0); the log prints smplocal= so a local-only flight is visible"
  echo "smp_evidence=the log prints smpcfg= actlr=0x... smpbit= smpsync= smplock= smplocal=; actlr bit6 (Cortex-A7 SMP) is read from CP15 and logged, so the very first flight answers the 'is SMP on' question"
  echo "mutekey=CFG MUTEKEY=0/1/2 (default 0); 0 = nothing, 1 = navv5 full mute at 0x041B4EE4, 2 = navv7 selective filter at 0x041B5C2C"
  echo "mutekey2_site=0x041B5C2C original=0xFA90F7FF (ff f7 90 fa = bl 0x041B5150) continuation=0x041B5C30"
  echo "mutekey2_thunk=0x03E9F0E4 (00 4b 18 47 = ldr r3,[pc,#0] ; bx r3, then the handler literal); handler=gx9_mute2_entry at 0x$THUNK_ADDR"
  echo "mutekey2_record=0x062191F8 (key 0x062191A8 + 0x50); MUTEKEY=2 clears MUTE_MASK's bits after the builder returns and before the publisher 0x041B4EE4 memcpy's it"
  echo "mutekey2_mask=CFG MUTE_MASK default = KEY_UP|KEY_DOWN|KEY_PREV|KEY_NEXT|KEY_SET|KEY_BACK (0x...); never includes KEY_AFAE (0x400, AE-LOCK), the shutter or the power bits unless the card spells them"
  echo "mutekey2_gates=record literal 0x062191A8 + site neighbours 0x0050F101/0x25006AE0/0xE02ABB90 + callee prologue 0x5FF0E92D + BL decode to 0x041B5150 + three-state site (ORIG/OUR_PATCH/OTHER) + thunk slot + read-back"
  echo "mutekey2_log=mutereq=2 mute=2 mutest=0xFA90F7FF muteq=1 mutel=1 mutemask=0x... mute2f= mute2c= mute2s= mute2w="
  echo "mutekey_writes=0x041B4EE4 (mode 1) / 0x041B5C2C+0x03E9F0E4 (mode 2); never the key word 0x062191A8, never the record's other 0x50 bytes, never the busy latch 0x05ECAC8C"
  echo "pages=9: Interface(4) / Image Quality(6) / Exposure(5) / Focus(6) / Video(8) / Overlays(3) / Looks(7) / Operation(5) / Audio(3) = 47 rows, 147 values (unchanged from navv6)"
  echo "language=read-only row 0 (unchanged from navv6)"
  echo "osdoff=CFG OSDOFF=0/1 (default 0), unchanged except that its two code writes now use the SMP door"
  echo "tests=check_navv7.py + verify_mutekey_site.py + test_navv7_mutekey.py + test_navv7_equiv.py + navv6's mutekey/store/pages/edit/seal suites + navv4's osdoff/hooksafe + test_navv7_guard.py (see the tail of the build log for the counts)"
  echo "limits=NOT hardware-verified: (1) ICIALLUIS/BPIALLIS execute on a Cortex-A7 only if the part implements them -- they are ARMv7-A architectural and QEMU/unicorn accepts them, but this build has never run on the camera; (2) the key+0x50 record's bit layout is assumed to be the key word's layout (third-party evidence + our address cross-check, NOT our own measurement); (3) the publisher is also called at 0x041B60E8 from a second path, which this site hook does not cover"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv7.sh: hard constraint re-check (protected BINs + source manifest + parent BIN)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv7.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv7.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
if [ "$(sha256sum "$PARENT_BIN" | cut -d' ' -f1)" != "$PARENT_BIN_SHA" ]; then
  echo "build_navv7.sh: the parent navv6 BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv7.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv7.sh: protected source manifest unchanged"
echo "build_navv7.sh: parent navv6 BIN unchanged"

echo
echo "build_navv7.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  pack     : $NOVA/out/NOVALANG_NAVV7.BIN ($LANG_LEN B, sha256 $LANG_SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (OSDOFF=1 MUTEKEY=2) + a:\\NOVALANG.BIN"
