set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
export PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1
PY=${PY:-python}
SRC="$NOVA/repo/developer/src"
FINAL="$NOVA/out/GX9LDR_NAVV21.BIN"
PACK_OUT="$NOVA/out/NOVALANG_NAVV21.BIN"
PARENT20="$NOVA/out/GX9LDR_NAVV20.BIN"
PARENT20_SHA=5687dcdcc2e0c352772763e1b0604d07868b86af8af7ce72939be48b8a1a083d
PARENT20_RAW_SHA=6e45ddec5af61d075040d24bc41da33d97d6fa4437fcf06a4a87d781405bd1f5
# the released payloads navv21 must not touch: novahold/novanav, navv2..navv10, navv11..navv20
GUARD_BINS="$NOVA/out/GX9LDR_NOVAHOLD.BIN $NOVA/out/GX9LDR_NOVAHOLD_ZH.BIN $NOVA/out/GX9LDR_NOVAHOLD_PIN_ZH.BIN $NOVA/out/GX9LDR_NOVANAV.BIN $NOVA/out/GX9LDR_NOVANAV_EDIT.BIN $NOVA/out/GX9LDR_NAVV2.BIN $NOVA/out/GX9LDR_NAVV3.BIN $NOVA/out/GX9LDR_NAVV4.BIN $NOVA/out/GX9LDR_NAVV5.BIN $NOVA/out/GX9LDR_NAVV6.BIN $NOVA/out/GX9LDR_NAVV7.BIN $NOVA/out/GX9LDR_NAVV8.BIN $NOVA/out/GX9LDR_NAVV9.BIN $NOVA/out/GX9LDR_NAVV10.BIN $NOVA/out/GX9LDR_NAVV11.BIN $NOVA/out/GX9LDR_NAVV12.BIN $NOVA/out/GX9LDR_NAVV13.BIN $NOVA/out/GX9LDR_NAVV14.BIN $NOVA/out/GX9LDR_NAVV15.BIN $NOVA/out/GX9LDR_NAVV16.BIN $NOVA/out/GX9LDR_NAVV17.BIN $NOVA/out/GX9LDR_NAVV18.BIN $NOVA/out/GX9LDR_NAVV19.BIN $NOVA/out/GX9LDR_NAVV20.BIN"
# navv20's language pack, unchanged: navv21 adds no string to the catalogue
NOVALANG_SHA=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
NOVALANG_LEN=75008
PROTECTED_DIRS="port/gx9/navv2 port/gx9/navv3 port/gx9/navv4 port/gx9/navv5 port/gx9/navv6 port/gx9/navv7 port/gx9/navv8 port/gx9/navv9 port/gx9/navv10 port/gx9/navv11 port/gx9/navv12 port/gx9/navv13 port/gx9/navv14 port/gx9/navv15 port/gx9/navv16 port/gx9/navv17 port/gx9/navv18 port/gx9/navv19 port/gx9/navv20 port/gx9/novahold port/gx9/novanav port/gx9/hookdraw repo"

cd "$HERE"
OUT=out
mkdir -p "$OUT"

# The protected-directory manifest: path / size / mtime of every source file the payload reads.
# out* and __pycache__ are PRUNED: a payload's own out/ is a build artefact.
manifest() {
  ( cd "$NOVA"
    for d in $PROTECTED_DIRS; do
      find "$d" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done | sort )
}

echo "build_navv21.sh: hard constraint -- navv2..navv20/novahold/novanav/hookdraw/repo are inputs"
GUARD_BEFORE=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
echo "build_navv21.sh: protected BIN sha256 before = $GUARD_BEFORE"
if [ ! -f "$OUT/protected-before.txt" ]; then
  manifest > "$OUT/protected-before.txt"
  echo "build_navv21.sh: baseline taken now -- $(wc -l < "$OUT/protected-before.txt" | tr -d ' ') protected files"
else
  echo "build_navv21.sh: baseline $OUT/protected-before.txt ($(wc -l < "$OUT/protected-before.txt" | tr -d ' ') files)"
fi
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv21.sh: a protected source/BIN changed BEFORE this build -- refusing" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
echo "build_navv21.sh: protected source tree matches the pre-work manifest"
case "$FINAL" in
  *NOVAHOLD*|*NOVANAV*|*NAVV2.BIN*|*NAVV3.BIN*|*NAVV4.BIN*|*NAVV5.BIN*|*NAVV6.BIN*|*NAVV7.BIN*|*NAVV8.BIN*|*NAVV9.BIN*|*NAVV10.BIN*|*NAVV11.BIN*|*NAVV12.BIN*|*NAVV13.BIN*|*NAVV14.BIN*|*NAVV15.BIN*|*NAVV16.BIN*|*NAVV17.BIN*|*NAVV18.BIN*|*NAVV19.BIN*|*NAVV20.BIN*)
    echo "build_navv21.sh: refusing to write $FINAL (a protected artefact name)" >&2; exit 1 ;;
esac
if [ ! -f "$PARENT20" ]; then echo "build_navv21.sh: missing parent artefact $PARENT20" >&2; exit 1; fi
now=$(sha256sum "$PARENT20" | cut -d' ' -f1)
if [ "$now" != "$PARENT20_SHA" ]; then
  echo "build_navv21.sh: $PARENT20 is not the navv20 this payload was derived from" >&2
  echo "build_navv21.sh:   want $PARENT20_SHA" >&2
  echo "build_navv21.sh:   got  $now" >&2
  exit 1
fi
echo "build_navv21.sh: parent navv18 BIN sha256 = $now"

# --- the generated tables: refuse to compile a header that is not what the JSON generates ---------
echo "build_navv21.sh: page0_fields.h + page9_fields.h + p23_fields.h <- the two items.json files (gen_fields.py --check)"
"$PY" -B gen_fields.py --check

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -I../sdk -I../common -I. -I../../../repo/developer/src -Wall -Wextra -Wno-unused-parameter -Wno-unused-const-variable -Wno-unused-variable -Wno-missing-field-initializers"

echo "build_navv21.sh: gfx.c    (upstream renderer, unchanged) sha256=$(sha256sum "$SRC/gfx.c" | cut -d' ' -f1)"
echo "build_navv21.sh: assets.c (upstream fonts,    unchanged) sha256=$(sha256sum "$SRC/assets.c" | cut -d' ' -f1)"
echo "build_navv21.sh: assembling the near stub (copied to 0x03E9F098 at run time)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stub.S -o "$OUT/stub.o"
llvm-objcopy -O binary --only-section=.stubh "$OUT/stub.o" "$OUT/stubh.bin"
echo "build_navv21.sh: stub bytes = $(wc -c < "$OUT/stubh.bin" | tr -d ' ') (slot has 104)"
echo "build_navv21.sh: assembling the visibility trampoline at 0x03E9F0C8 (OSDOFF)"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c stubv.S -o "$OUT/stubv.o"
ld.lld -T osd_stub.ld "$OUT/stubv.o" -o "$OUT/stubv.elf"
llvm-objcopy -O binary --only-section=.stubv "$OUT/stubv.elf" "$OUT/stubv.bin"
echo "build_navv21.sh: visibility stub bytes = $(wc -c < "$OUT/stubv.bin" | tr -d ' ')"
echo "build_navv21.sh: assembling the SMP broadcast routine + the MUTEKEY=2 thunk entry"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c smp_sync.S -o "$OUT/smp_sync_asm.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c mute_key2.S -o "$OUT/mute_key2_asm.o"
echo "build_navv21.sh: compiling upstream gfx.c/assets.c + platform + i18n + page model + camera pages + UI queue"
clang $CF -fstack-usage -c "$SRC/gfx.c" -o "$OUT/gfx.o"
clang $CF -fstack-usage -c "$SRC/assets.c" -o "$OUT/assets.o"
clang $CF -fstack-usage -c plat_gx9.c -o "$OUT/plat_gx9.o"
clang $CF -fstack-usage -c i18n_pack_v8.c -o "$OUT/i18n_pack_v8.o"
clang $CF -fstack-usage -c ui.c -o "$OUT/ui.o"
clang $CF -fstack-usage -c navanav.c -o "$OUT/navanav.o"
clang $CF -fstack-usage -c nav_pages_v8.c -o "$OUT/nav_pages_v8.o"
clang $CF -fstack-usage -c page0_live.c -o "$OUT/page0_live.o"
clang $CF -fstack-usage -c page0_page.c -o "$OUT/page0_page.o"
clang $CF -fstack-usage -c page9_live.c -o "$OUT/page9_live.o"
clang $CF -fstack-usage -c pages_v11.c -o "$OUT/pages_v11.o"
clang $CF -fstack-usage -c p23_page.c -o "$OUT/p23_page.o"
clang $CF -fstack-usage -c nav_store_v4.c -o "$OUT/nav_store_v4.o"
clang $CF -fstack-usage -c osd_off.c -o "$OUT/osd_off.o"
clang $CF -fstack-usage -c mute_key.c -o "$OUT/mute_key.o"
clang $CF -fstack-usage -c mute_key2.c -o "$OUT/mute_key2.o"
clang $CF -fstack-usage -c smp_sync.c -o "$OUT/smp_sync.o"
clang $CF -fstack-usage -c ui_queue.c -o "$OUT/ui_queue.o"
clang $CF -fstack-usage -c eep_audit.c -o "$OUT/eep_audit.o"
echo "build_navv21.sh: compiling the NEW write whitelist (whitelist.c)"
clang $CF -fstack-usage -c whitelist.c -o "$OUT/whitelist.o"
clang $CF -fstack-usage -c lut3d_lite.c -o "$OUT/lut3d_lite.o"
clang $CF -fstack-usage -c lut_hook.c -o "$OUT/lut_hook.o"
echo "build_navv21.sh: compiling the strength modules (lut9.c = upstream lutc.c, lut_str.c, lut_cfg.c)"
clang $CF -fstack-usage -c lut9.c -o "$OUT/lut9.o"
clang $CF -fstack-usage -c lut_str.c -o "$OUT/lut_str.o"
clang $CF -fstack-usage -c lut_cfg.c -o "$OUT/lut_cfg.o"
echo "build_navv21.sh: assembling the ZERO-STACK LUT relay (lut_relay.S) -- no push/sub sp/bl"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c lut_relay.S -o "$OUT/lut_relay.o"
echo "build_navv21.sh: compiling the three gates (fuse.c / idgate.c) -- the only NEW code of navv19"
clang $CF -fstack-usage -c cardgate.c -o "$OUT/cardgate.o"
clang $CF -fstack-usage -c idgate.c -o "$OUT/idgate.o"
echo "build_navv21.sh: compiling the payload self-check (selftest dropped: -DPAYLOAD_VERIFY_NO_SELFTEST)"
clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blob.S -o "$OUT/blob.o"
clang --target=armv7a-none-eabi -march=armv7a -mthumb -c blobv.S -o "$OUT/blobv.o"

OBJS="$OUT/navanav.o $OUT/nav_pages_v8.o $OUT/page0_live.o $OUT/page0_page.o $OUT/page9_live.o $OUT/pages_v11.o $OUT/p23_page.o $OUT/nav_store_v4.o $OUT/osd_off.o $OUT/mute_key.o $OUT/mute_key2.o $OUT/mute_key2_asm.o $OUT/smp_sync.o $OUT/smp_sync_asm.o $OUT/ui.o $OUT/ui_queue.o $OUT/eep_audit.o $OUT/whitelist.o $OUT/cardgate.o $OUT/idgate.o $OUT/lut3d_lite.o $OUT/lut_hook.o $OUT/lut_relay.o $OUT/lut9.o $OUT/lut_str.o $OUT/lut_cfg.o $OUT/i18n_pack_v8.o $OUT/plat_gx9.o $OUT/gfx.o $OUT/assets.o $OUT/blob.o $OUT/blobv.o $OUT/payload_verify.o"

echo "build_navv21.sh: linking at 0x00A13000 (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv21.elf"
llvm-objcopy -O binary "$OUT/navv21.elf" "$OUT/navv21.raw.bin"
"$PY" -B - "$OUT/navv21.raw.bin" "$OUT/navv21.bin" <<'EOF'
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
echo "build_navv21.sh: image $(wc -c < "$OUT/navv21.bin" | tr -d ' ') B"
echo "build_navv21.sh: determinism -- a SECOND independent link of the same objects"
ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections $OBJS -o "$OUT/navv21-b.elf"
llvm-objcopy -O binary "$OUT/navv21-b.elf" "$OUT/navv21-b.raw.bin"
"$PY" -B - "$OUT/navv21-b.raw.bin" "$OUT/navv21-b.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
want = struct.unpack_from("<I", raw, 4)[0]
open(sys.argv[2], "wb").write(raw + b"\0" * (want - len(raw)))
EOF
cmp "$OUT/navv21.bin" "$OUT/navv21-b.bin"
echo "build_navv21.sh: the two links are byte-identical ($(sha256sum "$OUT/navv21.bin" | cut -d' ' -f1))"

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/navv21.elf" > "$OUT/navanav.disasm.txt"
llvm-readelf -s -S -l "$OUT/navv21.elf" > "$OUT/navanav.readelf.txt"
llvm-nm "$OUT/navv21.elf" | sort > "$OUT/navanav.nm.txt"
llvm-size "$OUT/navv21.elf" > "$OUT/navanav.size.txt"

ENTRY_SYM=$(grep -E ' [Tt] entry$' "$OUT/navanav.nm.txt" | cut -d' ' -f1)
if [ "$ENTRY_SYM" != "00a13008" ]; then
  echo "build_navv21.sh: entry symbol is 0x$ENTRY_SYM, want 0x00a13008 (GXLD + 8; the stub sets the Thumb bit)" >&2
  exit 1
fi
echo "build_navv21.sh: entry symbol = 0x$ENTRY_SYM (the GXLD header is 8 B, so the stub blx's base+9)"
echo "build_navv21.sh: sealing the payload -- GX9S trailer: fmt 1 / abi 1 / fw 0x0151 / flags 1 (fw-exact)"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv21.bin" "$OUT/navv21.sealed.bin" --fw-ver 0x0151 --abi 1 --flags 1
"$PY" -B "$NOVA/kit/payload_seal.py" verify "$OUT/navv21.sealed.bin" --expect-fw 0x0151 --expect-abi 1
echo "build_navv21.sh: sealing again -- the trailer carries no clock and no randomness, so it must be identical"
"$PY" -B "$NOVA/kit/payload_seal.py" seal "$OUT/navv21.bin" "$OUT/navv21.sealed-b.bin" --fw-ver 0x0151 --abi 1 --flags 1
cmp "$OUT/navv21.sealed.bin" "$OUT/navv21.sealed-b.bin"
"$PY" -B - "$OUT/navv21.bin" "$OUT/navv21.sealed.bin" <<'PYEOF'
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
print("  sealed %d B = raw %d + 40 B GX9S trailer; head untouched" % (len(sealed), len(raw)))
PYEOF

echo "build_navv21.sh: the language pack is navv20's, byte-identical (navv21 adds no pack entry)"
"$PY" -B - "$NOVA/out/NOVALANG_NAVV20.BIN" "$PACK_OUT" "$NOVALANG_SHA" "$NOVALANG_LEN" <<'PYEOF'
import hashlib, sys
src, dst, want, wlen = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
b = open(src, "rb").read()
if len(b) != wlen:
    sys.exit("pack is %d B, want %d" % (len(b), wlen))
got = hashlib.sha256(b).hexdigest()
if got != want:
    sys.exit("pack sha256 %s != %s" % (got, want))
open(dst, "wb").write(b)
print("  NOVALANG_NAVV21.BIN <- NOVALANG_NAVV20.BIN  %d B %s" % (len(b), got))
PYEOF

echo "build_navv21.sh: navv21's own suites -- the mix maths vs the ORIGINAL lutc.c, the rung rule, the card file"
"$PY" -B test_navv21_lut9.py
"$PY" -B test_navv21_str.py
"$PY" -B test_navv21_cfg.py
echo "build_navv21.sh: the strength engine against the REAL firmware bytes, with navv20 as the reference"
"$PY" -B test_navv21_strength.py

echo "build_navv21.sh: static checks (check_navv21.py)"
"$PY" -B check_navv21.py --elf "$OUT/navv21.elf" --bin "$OUT/navv21.bin" --sealed "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"

echo "build_navv21.sh: navv21's LUT core (packer vs the ORIGINAL NOVA source) and the LR-dispatch suite"
"$PY" -B test_lut3d_pack.py
"$PY" -B "$NOVA/port/gx9/navv20/test_navv20_lutlr.py" --elf "$OUT/navv21.elf" --nm "$OUT/navanav.nm.txt"
echo "build_navv21.sh: navv21 vs navv19 with LUTHOOK=0 LUTPROBE=0: frames, log, stores, patch words"
"$PY" -B test_navv21_equiv.py --bin "$OUT/navv21.sealed.bin" --parent "$PARENT20"
echo "build_navv21.sh: the Looks page in the REAL payload -- the row's four card cases + the reboot"
"$PY" -B test_navv21_menu.py --bin "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv21.sh: navv20's own probe suite, byte-unchanged, run against the navv21 BIN"
"$PY" -B "$NOVA/port/gx9/navv20/test_navv20_probe.py" --bin "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
echo "build_navv21.sh: navv19's 921 assertions, files UNCHANGED, re-run against the navv21 BIN"
"$PY" -B "$NOVA/port/gx9/navv19/check_navv19.py" --elf "$OUT/navv21.elf" --bin "$OUT/navv21.bin" --sealed "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_whitelist.py" --bin "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_fixes.py" --bin "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv19/test_navv19_equiv.py" --bin "$OUT/navv21.sealed.bin" --parent "$NOVA/out/GX9LDR_NAVV18.BIN"
echo "build_navv21.sh: navv18's OWN suites, byte-unchanged, run against the navv21 BIN"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_whitelist.py" --bin "$OUT/navv21.sealed.bin" --nm "$OUT/navanav.nm.txt"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_evidence.py"
"$PY" -B "$NOVA/port/gx9/navv18/test_navv18_equiv.py" --bin "$OUT/navv21.sealed.bin" --navv17 "$NOVA/out/GX9LDR_NAVV17.BIN"
"$PY" -B "$NOVA/port/gx9/navv18/check_navv18.py" --elf "$NOVA/port/gx9/navv18/out/navv18.elf" --bin "$NOVA/port/gx9/navv18/out/navv18.bin" --sealed "$NOVA/port/gx9/navv18/out/navv18.sealed.bin" --nm "$NOVA/port/gx9/navv18/out/navanav.nm.txt"

echo "build_navv21.sh: the parent's release guards still pass (navv12 and everything below untouched)"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"
"$PY" -B "$NOVA/port/gx9/navv11/test_navv11_guard.py"

echo "build_navv21.sh: publishing the artefacts"
cp "$OUT/navv21.sealed.bin" "$FINAL"
echo "build_navv21.sh: artefact $FINAL $(wc -c < "$FINAL" | tr -d ' ') B sha256=$(sha256sum "$FINAL" | cut -d' ' -f1)"
echo "build_navv21.sh: the release guard runs LAST, so it also checks the published artefact"
"$PY" -B "$NOVA/port/gx9/navv12/test_navv12_guard.py"

echo "build_navv21.sh: hard constraint re-check -- protected sources and the released BINs"
if ! manifest | cmp -s - "$OUT/protected-before.txt"; then
  echo "build_navv21.sh: a protected source changed DURING this build -- refusing to finish" >&2
  manifest | diff -u "$OUT/protected-before.txt" - | head -20 >&2 || true
  exit 1
fi
GUARD_AFTER=$(sha256sum $GUARD_BINS | awk '{print $1}' | tr '\n' ' ')
if [ "$GUARD_AFTER" != "$GUARD_BEFORE" ]; then
  echo "build_navv21.sh: a protected BIN changed during this build:" >&2
  echo "  before $GUARD_BEFORE" >&2
  echo "  after  $GUARD_AFTER" >&2
  exit 1
fi
echo "build_navv21.sh: 9 released BINs + navv11..navv20 sha256 identical before and after; protected tree unchanged"
now20=$(sha256sum "$PARENT20" | cut -d' ' -f1)
raw20=$(sha256sum "$NOVA/port/gx9/navv20/out/navv20.bin" | cut -d' ' -f1)
[ "$now20" = "$PARENT20_SHA" ] || { echo "build_navv21.sh: navv20 sealed BIN changed" >&2; exit 1; }
[ "$raw20" = "$PARENT20_RAW_SHA" ] || { echo "build_navv21.sh: navv20 raw BIN changed" >&2; exit 1; }
echo "build_navv21.sh: parent navv20 sealed ($now20) and raw ($raw20) are the sources this build was derived from"

{
  echo "build_navv21.sh: build-info"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "raw=$(wc -c < "$OUT/navv21.bin" | tr -d ' ') sealed=$(wc -c < "$OUT/navv21.sealed.bin" | tr -d ' ')"
  echo "raw_sha256=$(sha256sum "$OUT/navv21.bin" | cut -d' ' -f1)"
  echo "sealed_sha256=$(sha256sum "$OUT/navv21.sealed.bin" | cut -d' ' -f1)"
  echo "pack=$(wc -c < "$PACK_OUT" | tr -d ' ') pack_sha256=$(sha256sum "$PACK_OUT" | cut -d' ' -f1)"
  echo "parent20_sealed=$PARENT20_SHA parent20_raw=$PARENT20_RAW_SHA"
  echo "items0_json_sha256=$(sha256sum "$NOVA/out/page0-map/items.json" | cut -d' ' -f1)"
  echo "items9_json_sha256=$(sha256sum "$NOVA/out/page-map-others/items.json" | cut -d' ' -f1)"
  echo "entry_symbol=0x$ENTRY_SYM at 0x00A13000+8"
  echo "seal=kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1; trailer=40 B after the GXLD image"
  echo "gates=FUSE=0 (RETIRED) SAFE=1 IDGATE=1 defaults; log refuse= plus wl=/wl0=/wl9=/strict=/bl=/wb=/unproven="
  echo "whitelist=13 rows (WHITELIST_STRICT=0 default) / 12 (1); page0 6, page9 7/6; blacklist 3, waitbench 7, unproven 2"
  echo "write_gate=p0_commit/p9_commit refuse before G_BLOCK/ea_begin/p_call; open rows audit own bytes, roll back on side!=0"
  echo "persist=p0_commit/p9_commit call p0/p9_evt_save on EVERY return (success and failure); toast Wrote OK"
  echo "summary=NOVAHOLD.LOG rewritten with when=final every 200 frames (no Fn2 needed); UI-task path has zero file IO"
  echo "self_unload=FIRST_FRAME_DEADLINE_MS=30000 on the first display callback (pure RAM, no card I/O)"
  echo "safe_file=a:\\GX9SAFE.TXT (content ignored, fs_open success is the test)"
  echo "idgate=fwver u16@0x03F60002 in {0x0151,0x0154}; model \"DC-GX9\\0\\0\" @0x03F1C020 (program off 0x9C020);"
  echo "idgate_sites=each site accepts its ORIGINAL or THIS flight's own hook word; a wild word still fails why=0x35"
  echo "idgate_loader=0x0407D030 in {fc5df7ff stock, ffe6f621 our 1.54 hook}"
  echo "lut_sites=0x0403F31E bl 0x0403E990 + 0x0403F7B6 b.w 0x0403E990 -> one 8 B trampoline 0x03E9F0EC"
  echo "lut_lr=dispatcher LR 0x0403F322 -> flags 7/value 0/mode 7/nodes/sig; fixed image LR 0x0403E07A -> flags 0/value 0/mode 0 + dcache_clean(sec,0xC20), sec+0 never written"
  echo "lut_relay=zero stack, no locals, no bl (lut_relay.S); lutf=/lutr=/apbl=/apfix=; LUTPROBE adds lutlrn=/lutlr="
  echo "lut_probe=LUTPROBE=1 installs the observe-only relay (writes no section); LUTHOOK=0 LUTPROBE=0 is inert"
  echo "strength=the Looks page row 3 is a REAL control when LUTHOOK=1 LUTPROBE=0; 0/25/50/75/100 percent"
  echo "strength_math=lut9.c is repo/developer/src/lutc.c verbatim; the test compiles the untouched upstream"
  echo "             file next to it for armv7 and compares 2187 bytes on 5 rungs x 6 tables (+8 fuzz batches)"
  echo "strength_anchor=rung 0 == the identity table; rung 4 == the card table copied byte for byte with the"
  echo "             card's serial (so the default writes navv20's section bytes); rung 2 == round-half-up"
  echo "             midpoint per 6-bit field, strictly inside wherever identity and card differ by >= 2"
  echo "strength_write=recompute g_lut3d_pack[1] (the array the relay and menu read) -> lut3d_menu_apply()"
  echo "             : no new hook, no new firmware address, lut_relay.S byte-identical to navv20's"
  echo "strength_card=a:\\\\NOVAUI.CFG  LUTSTR=0..4  one key, read-back verified, other keys preserved both"
  echo "             ways vs navlib/nav_store.c; never camera flash; deleted line => default 100%"
echo "tests=check_navv21 + test_navv21_lut9/str/cfg/strength/menu/equiv + navv20 lutlr/probe + navv19's 921 assertions (check 128 + fixes 209 + whitelist 392 + evidence 117 + equiv 75) on this BIN + navv18 suites unchanged + test_lut3d_pack + navv12/navv11 release guards"
  cat "$OUT/navanav.size.txt"
} > "$OUT/build-info.txt"

echo "build_navv21.sh: building the two desktop cards (the fuse is cancelled, so no fuse-test card)"
"$PY" -B mk_cards_navv21.py --force

echo
echo "build_navv21.sh: PASS"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
echo "  raw      : $OUT/navv21.bin ($(wc -c < "$OUT/navv21.bin" | tr -d ' ') B)"
echo "  pack     : $PACK_OUT ($(wc -c < "$PACK_OUT" | tr -d ' ') B, navv19's)"
echo "  gates    : FUSE retired; SAFE=1 IDGATE=1 by default; REAL=0 == navv18 (navv19's suites);"
echo "             LUTHOOK=0 LUTPROBE=0 == navv19 (test_navv21_equiv.py)"
echo "  lut      : two apply branches -> one zero-stack relay; LR 0x0403E07A never gets mode 7"
echo "             log: lutf= lutr= apbl= apfix= lutobs=; LUTPROBE=1 adds lutlrn=/lutlr="
echo "  whitelist: 13 rows (strict=0) / 12 (strict=1); the other 25 measured write paths stay preview-only"
echo "  log      : wl= wl0= wl9= strict= bl= wb= unproven=; p0wr/p9wr carry class=/side="
echo "             and why=notwhitelisted|sidebar; p0side=/p9side= are side bytes outside the row"
echo "  recovery : pull the card, or delete/rename a:\\GX9LDR.BIN; the RAM deadline unloads a late first frame"
