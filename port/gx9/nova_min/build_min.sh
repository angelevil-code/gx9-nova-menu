#!/bin/sh
# build_min.sh -- one command for the NOVA-GX9 L1 "min draw" payload.
#
#   sh port/gx9/nova_min/build_min.sh --dry-run
#       compile/link/check with the documented FAKE OSD0 (0x05C00000).
#       Proves the pipeline; the artefact is named GX9LDR-DRYRUN.BIN and must
#       never be copied to a card.
#
#   sh port/gx9/nova_min/build_min.sh --osd0 0x05C12345
#       the real build: the measured OSD0 is injected as -DOSD0_BASE=....
#
#   sh port/gx9/nova_min/build_min.sh -DOSD0_BASE=0x05C12345      # same thing
#
# What it does, in order (all fail-closed):
#   1. negative test: min.c MUST NOT compile without OSD0_BASE (#error guard)
#   2. clang --target=armv7a-none-eabi ... -fPIC -c min.c
#   3. ld.lld -T min.ld --entry=entry --no-undefined --gc-sections
#   4. llvm-objcopy -O binary, then pad the 0..3 byte ALIGN(4) gap so that the
#      "GXLD" size word equals the file size the loader reads
#   5. build the host selftest from the SAME min.c and run it via check_min.py
#   6. check_min.py: magic/entry/size/red lines/address whitelist/OSD range,
#      host selftest, <= 1 MiB
#
# Output (default): out/dry-run/ or out/real/
#   min.elf min.bin min.disasm.txt min.readelf.txt min.nm.txt min_selftest.exe
#   GX9LDR.BIN (real) / GX9LDR-DRYRUN.BIN (dry)  build-info.txt
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}

usage() {
  sed -n '2,30p' "$HERE/build_min.sh" | sed 's/^# \{0,1\}//'
}

MODE=real
OSD0=
OSD1=
OUTREL=
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) MODE=dry; shift ;;
    --osd0) OSD0=${2:?--osd0 needs a value}; shift 2 ;;
    --osd0=*) OSD0=${1#--osd0=}; shift ;;
    -DOSD0_BASE=*) OSD0=${1#-DOSD0_BASE=}; shift ;;
    --osd1) OSD1=${2:?--osd1 needs a value}; shift 2 ;;
    --osd1=*) OSD1=${1#--osd1=}; shift ;;
    --out) OUTREL=${2:?--out needs a directory}; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "build_min.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ "$MODE" = dry ] && [ -z "$OSD0" ]; then
  OSD0=0x05C00000
fi
if [ -z "$OSD0" ]; then
  echo "build_min.sh: OSD0_BASE is not measured yet." >&2
  echo "  run:  sh port/gx9/nova_min/build_min.sh --osd0 0x<measured>" >&2
  echo "  or:   sh port/gx9/nova_min/build_min.sh --dry-run   (pipeline proof only)" >&2
  exit 2
fi

# --- validate / normalise the address (fail-closed before any compiler runs) ---
TRIPLE=$("$PY" - "$OSD0" "${OSD1:-}" <<'EOF'
import sys
FRAME = 0x384000
v = int(sys.argv[1], 16)
o1 = int(sys.argv[2], 16) if sys.argv[2] else v + FRAME
bad = []
if v & 3: bad.append("not 4-byte aligned")
if v < 0x04000000: bad.append("below the GX9 RAM window (a GX80 address?)")
if v >= 0x40000000: bad.append("at/above the forbidden 0x40000000")
if v + 2 * FRAME > 0x40000000: bad.append("the two buffers cross 0x40000000")
if o1 != v + FRAME: bad.append("OSD1 is not OSD0 + 0x384000 (re-measure, then edit osd_gx9.h)")
if bad:
    sys.stderr.write("build_min.sh: refusing OSD0=%#x: %s\n" % (v, "; ".join(bad)))
    sys.exit(2)
print(hex(v), hex(o1), hex(v))
EOF
)
set -- $TRIPLE
OSD0_HEX=$1
OSD1_HEX=$2

if [ "$OSD0_HEX" = "0x564cd00" ]; then
  echo "build_min.sh: 0x0564CD00 is the GX80 OSD0 -- measure the GX9 address, do not reuse it." >&2
  exit 2
fi

if [ -z "$OUTREL" ]; then
  if [ "$MODE" = dry ]; then OUTREL=out/dry-run; else OUTREL=out/real; fi
fi
cd "$HERE"
mkdir -p "$OUTREL"
OUT=$OUTREL

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC
    -fno-builtin -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables
    -ffunction-sections -fdata-sections -I../sdk -I.
    -Wall -Wextra -Wno-unused-const-variable -Wno-unused-variable"

echo "build_min.sh: mode=$MODE OSD0=$OSD0_HEX OSD1=$OSD1_HEX out=$OUT"
if [ "$MODE" = dry ]; then
  echo "build_min.sh: **********************************************************"
  echo "build_min.sh:  DRY RUN -- fake OSD0, the BIN is NOT for the camera"
  echo "build_min.sh: **********************************************************"
fi

rm -f "$OUT/min.o" "$OUT/min.elf" "$OUT/min.raw.bin" "$OUT/min.bin" \
      "$OUT/min_selftest.exe" "$OUT/GX9LDR.BIN" "$OUT/GX9LDR-DRYRUN.BIN"

# 1) fail-closed proof: no OSD0_BASE must not compile --------------------------
echo "build_min.sh: negative test (no -DOSD0_BASE must be refused at compile time)"
set +e
clang $CF -c min.c -o "$OUT/negative.o" >"$OUT/negative.log" 2>&1
neg_rc=$?
set -e
if [ "$neg_rc" -eq 0 ]; then
  echo "build_min.sh: FAIL-CLOSED BROKEN -- min.c compiled without OSD0_BASE" >&2
  exit 3
fi
if ! grep -qi "OSD0_BASE is not measured" "$OUT/negative.log"; then
  echo "build_min.sh: negative test failed for an unexpected reason:" >&2
  cat "$OUT/negative.log" >&2
  exit 3
fi
echo "  OK: $(grep -m1 -i 'OSD0_BASE is not measured' "$OUT/negative.log" | sed 's/^.*error: //')"

# 2) device compile -----------------------------------------------------------
echo "build_min.sh: compiling min.c (-DOSD0_BASE=${OSD0_HEX}u)"
clang $CF -DOSD0_BASE="${OSD0_HEX}u" -c min.c -o "$OUT/min.o"

# 3) link at 0x00A13008 through the real payload script ------------------------
echo "build_min.sh: linking with min.ld (INCLUDE ../nova_payload_gx9.ld, --entry=entry)"
ld.lld -T min.ld --entry=entry --no-undefined --gc-sections "$OUT/min.o" -o "$OUT/min.elf"

# 4) binary + the ALIGN(4) pad the size word expects ---------------------------
llvm-objcopy -O binary "$OUT/min.elf" "$OUT/min.raw.bin"
"$PY" - "$OUT/min.raw.bin" "$OUT/min.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("min.raw.bin does not start with GXLD -- linker layout drifted")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("size word %d vs raw %d: the .text/.data alignment changed" % (want, len(raw)))
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
print("  image %d B + %d pad = %d B (GXLD size word)" % (len(raw), gap, want))
EOF

llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/min.elf" > "$OUT/min.disasm.txt"
llvm-readelf -s "$OUT/min.elf" > "$OUT/min.readelf.txt"
llvm-nm "$OUT/min.elf" | sort > "$OUT/min.nm.txt"

# 5) host selftest: same min.c, emulated 32-bit address space -----------------
echo "build_min.sh: building the host selftest (same min.c, MIN_HOST)"
HCF="-DMIN_HOST -DOSD0_BASE=0x05000000u -DMIN_HOLD_MS=66u -DMIN_FRAME_MS=33u
     -O1 -Wall -Wextra -Wno-unused-const-variable -Wno-unused-variable -I$HERE"
LLDARG=
if [ -f "$NOVA_LLVM/bin/ld.lld.exe" ]; then
  if command -v cygpath >/dev/null 2>&1; then
    LLDARG="--ld-path=$(cygpath -m "$NOVA_LLVM/bin/ld.lld.exe")"
  else
    LLDARG="--ld-path=$NOVA_LLVM/bin/ld.lld.exe"
  fi
fi
clang $HCF selftest.c min_host.c $LLDARG -o "$OUT/min_selftest.exe"

# 6) static red-line check + selftest ----------------------------------------
DRYARG=
if [ "$MODE" = dry ]; then DRYARG=--dry-run; fi
echo "build_min.sh: running check_min.py"
"$PY" check_min.py \
  --elf "$OUT/min.elf" --bin "$OUT/min.bin" --disasm "$OUT/min.disasm.txt" \
  --osd0 "$OSD0_HEX" --osd1 "$OSD1_HEX" $DRYARG \
  --selftest "$OUT/min_selftest.exe" --require-selftest

if [ "$MODE" = dry ]; then
  cp "$OUT/min.bin" "$OUT/GX9LDR-DRYRUN.BIN"
  FINAL=$OUT/GX9LDR-DRYRUN.BIN
else
  cp "$OUT/min.bin" "$OUT/GX9LDR.BIN"
  FINAL=$OUT/GX9LDR.BIN
fi

{
  echo "mode=$MODE"
  echo "osd0=$OSD0_HEX"
  echo "osd1=$OSD1_HEX"
  echo "file=$FINAL"
  echo "size=$(wc -c < "$FINAL" | tr -d ' ')"
  echo "sha256=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$FINAL")"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo
echo "build_min.sh: PASS ($MODE)"
echo "  artefact : $FINAL ($(wc -c < "$FINAL" | tr -d ' ') B)"
if [ "$MODE" = dry ]; then
  echo "  WARNING  : fake OSD0 -- dry-run only, do not copy this BIN to a card"
else
  echo "  next     : copy $FINAL to the card root as a:\\GX9LDR.BIN"
fi
echo "  evidence : $OUT/build-info.txt $OUT/min.disasm.txt $OUT/min.readelf.txt"
