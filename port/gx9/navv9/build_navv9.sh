#!/bin/sh
# build_navv9.sh -- one command for the GX9 navv9 payload: navv7 + navv8.
#
#   sh port/gx9/navv9/build_navv9.sh
#
# navv9 is a MERGE of two sibling payloads that were both built on navv6:
#   * navv7 (port/gx9/navv7, out/GX9LDR_NAVV7.BIN) carried TWO improvements:
#       1. SMP CODE PUBLISH: every instruction-byte write goes through gx9_code_write()
#          (IRQ_LOCK 0x04326468 ... stores ... DCCMVAC+DSB+ICIALLUIS+ICIALLU+BPIALLIS+BPIALL+
#          DSB/ISB ... IRQ_RESTORE 0x041B1C30), with CFG SMPSYNC=0 as the local-only fallback;
#       2. MUTEKEY=2: the selective key filter at 0x041B5C2C (an 8-byte thunk at 0x03E9F0E4 that
#          calls the firmware key-record builder, clears MUTE_MASK's bits in 0x062191F8 and
#          resumes at 0x041B5C30).  MUTEKEY=0/1 are navv6's.
#   * navv8 (port/gx9/navv8, out/GX9LDR_NAVV8.BIN) carried the USER-VISIBLE UX fixes:
#       preview " *" marks + "preview only" help on pages 1..8 (page 0 stays unmarked because it
#       really writes the card), a visible EDIT mode (2 px frame + 5 px rail + ">" cursor + mode
#       words in the hint row), a real page number instead of the fake clock 21:07, no fake
#       DISP/Peek keycap, toasts for clamped/wrapped/read-only actions, and the 86-entry pack.
#
# navv9 keeps BOTH: navv7's behaviour (SMPSYNC/MUTEKEY 0/1/2, every log field of navv7) and navv8's
# UI (the binaries' draw paths, page model, hint words and language pack are navv8's).  The only
# file that had to be merged by hand is navanav.c: it is navv7's (SMP + MUTEKEY=2) with navv8's
# ten navanav hunks applied; the build rebuilds that merge from the two parents and compares it
# byte for byte, so "the merge is exactly these hunks" is a check, not a claim.
#
# Baseline inputs: port/gx9/navv7/ and port/gx9/navv8/ sources, plus navv2..navv6, novahold/,
# novanav/, hookdraw/, repo/ and the eleven earlier BINs.  All of them are manifest-gated: the build
# hashes them before it starts and again before it exits, and refuses to write on any change.
#
# Artefact: out/GX9LDR_NAVV9.BIN (SEALED: raw + 40 B GX9S trailer) and out/NOVALANG_NAVV9.BIN.
#
# Notes for this box: include paths stay RELATIVE (this Windows clang does not resolve -I/d/...
# paths), every command is on ONE line (a stray CRLF would break a continuation), sources are LF
# (navv8's were CRLF; navv9 stores them LF -- the same bytes to the compiler).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV9.BIN"
PARENT7="$NOVA/out/GX9LDR_NAVV7.BIN"
PARENT8="$NOVA/out/GX9LDR_NAVV8.BIN"
# the nine released artefacts + the three parents this build reads
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $PARENT7 $PARENT8"
PARENT7_SHA=a279e12867a87636cb8c765fed100ae90f1832b39a060d7413f303ad9e948125
PARENT8_SHA=e539a16c5bd3e02d1d057bc324eff7117c59963167b5080f6f53f947bcb18588
# navv9's language pack: navv8's 86-entry catalogue (mklang_v8.py, 75,008 B), pinned here.
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact, so putting it in the
# baseline makes this build fail on ORDER, not on content.  Only source inputs are gated.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv9.sh: hard constraint -- navv2..navv8/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv9.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv9.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv9.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv9.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv9.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2*|*NAVV3*|*NAVV4*|*NAVV5*|*NAVV6*|*NAVV7*|*NAVV8*)
    echo "build_navv9.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
for pair in "$PARENT7:$PARENT7_SHA:navv7" "$PARENT8:$PARENT8_SHA:navv8"; do
  bin=${pair%%:*}; rest=${pair#*:}; want=${rest%%:*}; name=${rest#*:}
  if [ ! -f "$bin" ]; then echo "build_navv9.sh: missing parent artefact $bin" >&2; exit 1; fi
  now=$(sha256sum "$bin" | cut -d' ' -f1)
  if [ "$now" != "$want" ]; then
    echo "build_navv9.sh: $bin is not the $name this payload was derived from" >&2
    echo "build_navv9.sh:   want $want" >&2
    echo "build_navv9.sh:   got  $now" >&2
    exit 1
  fi
  echo "build_navv9.sh: parent $name BIN sha256 = $now"
done

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv9.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv9.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv9.sh: navlib/nav_store.c (read-only input) sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
echo "build_navv9.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv9.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv9.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv9.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ') (slot has 104, swap stub 48)"
echo "build_navv9.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry (navv7)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv9.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + OSD + mute + SMP + payload"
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
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
echo "build_navv9.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

echo "build_navv9.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v8.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/mute_key2.o" "$OUT/mute_key2_asm.o" "$OUT/smp_sync.o" "$OUT/smp_sync_asm.o" "$OUT/ui.o" "$OUT/i18n_pack_v8.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv9.elf"
llvm-objcopy -O binary "$OUT/navv9.elf" "$OUT/navv9.raw.bin"
"$PY" -B - "$OUT/navv9.raw.bin" "$OUT/navv9.bin" <<'EOF'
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
echo "build_navv9.sh: image $(wc -c < "$OUT/navv9.bin" | tr -d ' ') B"
echo "build_navv9.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/nav_pages_v8.o" "$OUT/nav_store_v4.o" "$OUT/osd_off.o" "$OUT/mute_key.o" "$OUT/mute_key2.o" "$OUT/mute_key2_asm.o" "$OUT/smp_sync.o" "$OUT/smp_sync_asm.o" "$OUT/ui.o" "$OUT/i18n_pack_v8.o" "$OUT/plat_gx9.o" "$OUT/gfx.o" "$OUT/assets.o" "$OUT/blob.o" "$OUT/blobv.o" "$OUT/payload_verify.o" -o "$OUT/navv9-b.elf"
llvm-objcopy -O binary "$OUT/navv9-b.elf" "$OUT/navv9-b.raw.bin"
"$PY" -B - "$OUT/navv9-b.raw.bin" "$OUT/navv9-b.bin" <<'EOF'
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
cmp "$OUT/navv9.bin" "$OUT/navv9-b.bin"
echo "build_navv9.sh: the two links are byte-identical ($(sha256sum "$OUT/navv9.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv9.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv9.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv9.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv9.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv9.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv9.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv9.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv9.bin" "$OUT/navv9.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv9.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv9.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv9.bin" "$OUT/navv9.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv9.sealed.bin" "$OUT/navv9.sealed-b.bin"
"$PY" -B - "$OUT/navv9.bin" "$OUT/navv9.sealed.bin" <<'PYEOF'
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
SEALED_SHA=$(sha256sum "$OUT/navv9.sealed.bin" | cut -d' ' -f1)
echo "build_navv9.sh: sealed sha256=$SEALED_SHA"

echo "build_navv9.sh: language pack (navv8's 86-entry catalogue)"
"$PY" -B mklang_v8.py "$OUT/NOVALANG.BIN"
LANG_SHA=$(sha256sum "$OUT/NOVALANG.BIN" | cut -d' ' -f1)
LANG_LEN=$(wc -c < "$OUT/NOVALANG.BIN" | tr -d ' ')
if [ "$LANG_SHA" != "$NOVALANG_SHA" ] || [ "$LANG_LEN" != "$NOVALANG_LEN" ]; then
  echo "build_navv9.sh: the language pack changed ($LANG_LEN B $LANG_SHA)" >&2
  echo "build_navv9.sh:   want $NOVALANG_LEN B $NOVALANG_SHA" >&2
  exit 1
fi
echo "build_navv9.sh: pack $LANG_LEN B sha256=$LANG_SHA"

echo "build_navv9.sh: static checks (merge provenance + navv7 SMP/MUTEKEY=2 + navv8 UX + P0 + seal)"
"$PY" -B check_navv9.py --elf "$OUT/navv9.elf" --bin "$OUT/navv9.bin" --sealed "$OUT/navv9.sealed.bin" --disasm "$OUT/navanav.disasm.txt" --readelf "$OUT/navanav.readelf.txt" --img "$NOVA/out/gx9_dec/03_program.bin" --pb1 "$NOVA/out/gx9_dec/05_postboot1.bin" --pack "$OUT/NOVALANG.BIN"

echo "build_navv9.sh: the MUTEKEY=1 site evidence, re-derived from the image this build used (S1-S9)"
"$PY" -B verify_mutekey_site.py --img "$NOVA/out/gx9_dec/03_program.bin" --bin "$OUT/navv9.bin"

echo "build_navv9.sh: navv7's improvements under unicorn (V1-V9: SMP publish + MUTEKEY=2)"
"$PY" -B test_navv9_mutekey.py --bin "$OUT/navv9.bin" --navv7 "$PARENT7" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: MUTEKEY=0/1 byte-equivalence with navv8 (E1-E5)"
"$PY" -B test_navv9_equiv.py --bin "$OUT/navv9.bin" --navv8 "$PARENT8" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: navv8's MUTEKEY suite (T1-T6, navv6 contract) still holds against THIS binary"
"$PY" -B ../navv8/test_navv8_mutekey.py --bin "$OUT/navv9.bin" --navv4 "$NOVA/out/GX9LDR_NAVV4.BIN" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: navv8's persistence suite (S1-S8) against THIS binary"
"$PY" -B ../navv8/test_navv8_store.py

echo "build_navv9.sh: navv8's pages/accent/language contract (P1-P7) against THIS binary"
"$PY" -B ../navv8/test_navv8_pages.py --bin "$OUT/navv9.bin" --readelf "$OUT/navanav.readelf.txt" --pack "$OUT/NOVALANG.BIN"

echo "build_navv9.sh: navv8's EDIT contract (K1-K4, E0-E8) against THIS binary"
"$PY" -B ../navv8/test_navv8_edit.py --bin "$OUT/navv9.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: navv8's UX contract (U1-U9) against THIS binary"
"$PY" -B ../navv8/test_navv8_ux.py --bin "$OUT/navv9.bin" --readelf "$OUT/navanav.readelf.txt" --out "$OUT/navv9"

echo "build_navv9.sh: the payload self-check (S0-S9 PC + R1-R8 runtime) against THIS binary"
"$PY" -B ../navv8/test_navv8_seal.py --raw "$OUT/navv9.bin" --sealed "$OUT/navv9.sealed.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: navv4's OSDOFF contract against the real builder/applier (O0-O4)"
"$PY" -B run_protected_test.py ../navv4/test_navv4_osdoff.py --bin "$OUT/navv9.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: navv4's P0 hook-recovery contract (H1-H7) against THIS binary"
"$PY" -B run_protected_test.py ../navv4/test_navv4_hooksafe.py --bin "$OUT/navv9.bin" --readelf "$OUT/navanav.readelf.txt"

echo "build_navv9.sh: release guard (11 earlier BINs + shared catalogues + protected tree)"
"$PY" -B test_navv9_guard.py

cp "$OUT/navv9.sealed.bin" "$FINAL"
RAW_LEN=$(wc -c < "$OUT/navv9.bin" | tr -d ' ')
RAW_SHA=$(sha256sum "$OUT/navv9.bin" | cut -d' ' -f1)
cp "$OUT/NOVALANG.BIN" "$NOVA/out/NOVALANG_NAVV9.BIN"
END=$(grep -E ' [TtBbDd] _end$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
SHA=$("$PY" -B -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")
SYNC_ADDR=$(grep -E ' [Tt] gx9_icache_sync_smp$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
THUNK_ADDR=$(grep -E ' [Tt] gx9_mute2_entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
{
  echo "payload=NOVA-GX9 NAVV9 -- navv7 (SMP code publish + MUTEKEY=2 selective key filter) + navv8 (UX fixes)"
  echo "provenance=port/gx9/navv9/ = port/gx9/navv7/ (SMP/MUTEKEY=2 sources) with navv8's UI: ui.c/ui.h, nav_pages_v8.c/h, i18n_pack_v8.c, mklang_v8.py, lang_*.txt, and navv8's ten navanav.c hunks; navv7/ and navv8/ are INPUTS and are manifest-gated"
  echo "merge=navanav.c rebuilt by check_navv9.py group 15 from navv7/navanav.c + navv8's navanav hunks and compared byte for byte; ui.c/ui.h/nav_pages_v8.c/h/i18n_pack_v8.c compared byte for byte with navv8's"
  echo "third_party=https://github.com/FuchaZ/gx9-firmware-lab/issues/1 (DC-GX9 v1.5 / fw 0x0151 report); navv7's two improvements were re-derived byte by byte from OUR out/gx9_dec/03_program.bin -- see navv7/README.md 1.1/2.1"
  echo "parent7=out/GX9LDR_NAVV7.BIN sha256=$PARENT7_SHA"
  echo "parent8=out/GX9LDR_NAVV8.BIN sha256=$PARENT8_SHA"
  echo "file=$FINAL"
  echo "raw_file=$OUT/navv9.bin raw_size=$RAW_LEN raw_sha256=$RAW_SHA"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$SHA"
  echo "gfx_c_sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
  echo "assets_c_sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
  echo "nav_store_c_sha256=$(sha256sum ../navlib/nav_store.c | cut -d' ' -f1)"
  echo "i18n_pack_c_sha256=$(sha256sum ../nova_ui/i18n_pack.c | cut -d' ' -f1)"
  echo "entry=0x00A13008 (GXLD + 8; the flashed stub calls base+9, i.e. the Thumb bit)"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image, the 8-byte head is untouched"
  echo "seal_verify=python kit/payload_seal.py verify -> PASS rc=0 (the build runs it, and test_navv8_seal.py re-derives it against this binary)"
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
  echo "mutekey2_mask=CFG MUTE_MASK default = KEY_UP|KEY_DOWN|KEY_PREV|KEY_NEXT|KEY_SET|KEY_BACK; never includes KEY_AFAE (0x400, AE-LOCK), the shutter or the power bits unless the card spells them"
  echo "mutekey2_gates=record literal 0x062191A8 + site neighbours 0x0050F101/0x25006AE0/0xE02ABB90 + callee prologue 0x5FF0E92D + BL decode to 0x041B5150 + three-state site (ORIG/OUR_PATCH/OTHER) + thunk slot + read-back"
  echo "mutekey2_log=mutereq=2 mute=2 mutest=0xFA90F7FF muteq=1 mutel=1 mutemask=0x... mute2f= mute2c= mute2s= mute2w="
  echo "mutekey_writes=0x041B4EE4 (mode 1) / 0x041B5C2C+0x03E9F0E4 (mode 2); never the key word 0x062191A8, never the record's other 0x50 bytes, never the busy latch 0x05ECAC8C"
  echo "pages=9: Interface(4) / Image Quality(6) / Exposure(5) / Focus(6) / Video(8) / Overlays(3) / Looks(7) / Operation(5) / Audio(3) = 47 rows, 147 values (navv6/navv7/navv8 counts)"
  echo "preview_marks=rows of pages 1..8 carry ' *' and 'Preview only: does not change the camera'; page 0's four rows are NOT marked because they really write a:\NOVAUI.CFG or change the accent immediately"
  echo "ui_ux=page number 'N/9' (real, no fake 21:07 clock), NAV hints '^v Select / <> Page / SET Change / Fn2 Exit', EDIT hints '^v Value / SET Confirm / Fn2 Cancel', toasts for First/Last row, First/Last page, List wraps, Read-only row"
  echo "language=read-only row 0 (navv6/navv7 behaviour) with navv8's 86-entry pack (75,008 B)"
  echo "osdoff=CFG OSDOFF=0/1 (default 0), navv7's SMP door for its two code writes"
  echo "tests=check_navv9.py + verify_mutekey_site.py + test_navv9_mutekey.py + test_navv9_equiv.py + navv6's mutekey + navv8's store/pages/edit/ux/seal + navv4's osdoff/hooksafe + test_navv9_guard.py (see the tail of the build log for the counts)"
  echo "limits=NOT hardware-verified: (1) ICIALLUIS/BPIALLIS execute on a Cortex-A7 only if the part implements them -- they are ARMv7-A architectural, but this build has never run on the camera; (2) the key+0x50 record's bit layout is third-party evidence + our address cross-check, NOT our own measurement; (3) the publisher is also called at 0x041B60E8 from a second path, which this site hook does not cover; (4) the navv8 UX is a code/pixel contract, not a field report"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_navv9.sh: hard constraint re-check (protected BINs + source manifest + parent BINs)"
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_BEFORE" != "$GUARD_AFTER" ]; then
  echo "build_navv9.sh: a protected BIN changed during this build -- refusing" >&2
  exit 1
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv9.sh: a protected source file changed during this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
if [ "$(sha256sum "$PARENT7" | cut -d' ' -f1)" != "$PARENT7_SHA" ] || [ "$(sha256sum "$PARENT8" | cut -d' ' -f1)" != "$PARENT8_SHA" ]; then
  echo "build_navv9.sh: a parent BIN changed during this build -- refusing" >&2
  exit 1
fi
echo "build_navv9.sh: protected BIN sha256 unchanged ($GUARD_AFTER)"
echo "build_navv9.sh: protected source manifest unchanged"
echo "build_navv9.sh: parent BINs unchanged"

echo
echo "build_navv9.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B, sha256 $SHA)"
echo "  pack     : $NOVA/out/NOVALANG_NAVV9.BIN ($LANG_LEN B, sha256 $LANG_SHA)"
echo "  evidence : $OUT/build-info.txt $OUT/navanav.disasm.txt"
echo "  next     : card root a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG (OSDOFF=1 MUTEKEY=2) + a:\\NOVALANG.BIN"
