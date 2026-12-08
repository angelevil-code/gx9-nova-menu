#!/bin/sh
# build_plane.sh -- one command for the NOVA-GX9 "self-built plane" payload.
#
#   sh port/gx9/nova_min/build_plane.sh                  # real build -> out/GX9LDR_PLANE.BIN
#   sh port/gx9/nova_min/build_plane.sh --hold 5000      # shorter on-screen hold
#   sh port/gx9/nova_min/build_plane.sh --no-rollback    # leave our buffer on the plane
#
# Unlike build_min.sh this needs NO measured address: the whole point of the plane
# route is that it never touches the framebuffer. That is why there is no --dry-run
# and no placeholder: the pipeline either runs the real contract or it fails closed.
#
# Steps (fail-closed at each one):
#   1. device compile   clang --target=armv7a-none-eabi -ffreestanding ...
#   2. link at 0x00A13008 through the real payload script (plane_test.ld ->
#      ../nova_payload_gx9.ld: the memplan asserts live there)
#   3. objcopy -O binary, pad the ALIGN(4) gap so the GXLD size word == file size
#   4. host build + run of the SAME plane_test.c (49 assertions)
#   5. check_plane.py: ABI, memory plan, contract-in-binary, drift, red lines,
#      host selftest, and the unicorn proof of the firmware contract
#   6. copy to out/GX9LDR_PLANE.BIN + build-info.txt
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}

HOLD=15000
REISSUE=500
ROLLBACK=1
OUTREL=out
while [ $# -gt 0 ]; do
  case "$1" in
    --hold) HOLD=${2:?--hold needs milliseconds}; shift 2 ;;
    --hold=*) HOLD=${1#--hold=}; shift ;;
    --reissue) REISSUE=${2:?--reissue needs milliseconds}; shift 2 ;;
    --reissue=*) REISSUE=${1#--reissue=}; shift ;;
    --no-rollback) ROLLBACK=0; shift ;;
    --out) OUTREL=${2:?--out needs a directory}; shift 2 ;;
    -h|--help) sed -n '2,28p' "$HERE/build_plane.sh" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "build_plane.sh: unknown argument: $1" >&2; exit 2 ;;
  esac
done

cd "$HERE"
# --out is relative to the project root (the repo, not this directory)
case "$OUTREL" in
  /*) OUT=$OUTREL ;;
  *)  OUT="$NOVA/$OUTREL" ;;
esac
mkdir -p "$OUT"
rm -f "$OUT/plane.o" "$OUT/plane.elf" "$OUT/plane.raw.bin" "$OUT/plane.bin" \
      "$OUT/plane_selftest.exe" "$OUT/plane.disasm.txt" "$OUT/plane.readelf.txt" \
      "$OUT/plane.nm.txt" "$OUT/GX9LDR_PLANE.BIN"

# native Windows tools (clang, ld.lld, llvm-*, python) need drive-letter paths;
# the MSYS shell needs the /d/... form. W() converts for the former.
if command -v cygpath >/dev/null 2>&1; then
  W() { cygpath -m "$1"; }
else
  W() { printf '%s' "$1"; }
fi
OW=$(W "$OUT")

CF="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC
    -fno-builtin -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables
    -ffunction-sections -fdata-sections -I../sdk -I.
    -Wall -Wextra -Wno-unused-const-variable -Wno-unused-variable"

echo "build_plane.sh: hold=${HOLD}ms reissue=${REISSUE}ms rollback=$ROLLBACK out=$OUT"

# 1) device compile -----------------------------------------------------------
echo "build_plane.sh: compiling plane_test.c (device)"
clang $CF -DPLANE_HOLD_MS="${HOLD}u" -DPLANE_REISSUE_MS="${REISSUE}u" \
      -DPLANE_ROLLBACK=$ROLLBACK -c plane_test.c -o "$OW/plane.o"

# 2) link at 0x00A13008 -------------------------------------------------------
echo "build_plane.sh: linking with plane_test.ld (INCLUDE ../nova_payload_gx9.ld)"
ld.lld -T plane_test.ld --entry=entry --no-undefined --gc-sections \
       "$OW/plane.o" -o "$OW/plane.elf"

# 3) binary + the GXLD size-word pad -----------------------------------------
llvm-objcopy -O binary "$OW/plane.elf" "$OW/plane.raw.bin"
"$PY" - "$OW/plane.raw.bin" "$OW/plane.bin" <<'EOF'
import struct, sys
raw = open(sys.argv[1], "rb").read()
if raw[:4] != b"GXLD":
    sys.exit("plane.raw.bin does not start with GXLD -- linker layout drifted")
want = struct.unpack_from("<I", raw, 4)[0]
gap = want - len(raw)
if not 0 <= gap <= 3:
    sys.exit("size word %d vs raw %d: the .text/.data alignment changed" % (want, len(raw)))
open(sys.argv[2], "wb").write(raw + b"\0" * gap)
print("  image %d B + %d pad = %d B (GXLD size word)" % (len(raw), gap, want))
EOF

llvm-objdump -d --triple=thumbv7a-none-eabi "$OW/plane.elf" > "$OUT/plane.disasm.txt"
llvm-readelf -s "$OW/plane.elf" > "$OUT/plane.readelf.txt"
llvm-nm "$OW/plane.elf" | sort > "$OUT/plane.nm.txt"

# 4) host selftest ------------------------------------------------------------
echo "build_plane.sh: building + running the host selftest (same plane_test.c)"
HCF="-DPLANE_HOST -DPLANE_HOLD_MS=1500u -DPLANE_REISSUE_MS=500u
     -O1 -Wall -Wextra -Wno-unused-const-variable -Wno-unused-variable -I$HERE"
LLDARG=
if [ -f "$NOVA_LLVM/bin/ld.lld.exe" ]; then
  if command -v cygpath >/dev/null 2>&1; then
    LLDP=$(cygpath -m "$NOVA_LLVM/bin/ld.lld.exe")
  else
    LLDP="$NOVA_LLVM/bin/ld.lld.exe"
  fi
  LLDARG="-fuse-ld=lld --ld-path=$LLDP"
fi
clang $HCF plane_selftest.c plane_host.c $LLDARG -o "$OW/plane_selftest.exe"
"$OW/plane_selftest.exe" > "$OUT/plane_selftest.log" 2>&1 || {
  echo "build_plane.sh: host selftest FAILED (see $OUT/plane_selftest.log)" >&2
  exit 4
}
tail -1 "$OUT/plane_selftest.log"

# 5) the gate -----------------------------------------------------------------
echo "build_plane.sh: running check_plane.py"
"$PY" check_plane.py --elf "$OW/plane.elf" --bin "$OW/plane.bin" \
      --disasm "$OW/plane.disasm.txt" --selftest "$OW/plane_selftest.exe"

# 6) deliver --------------------------------------------------------------
cp "$OUT/plane.bin" "$NOVA/out/GX9LDR_PLANE.BIN"
{
  echo "payload=plane-present"
  echo "hold_ms=$HOLD"
  echo "reissue_ms=$REISSUE"
  echo "rollback=$ROLLBACK"
  echo "file=$NOVA/out/GX9LDR_PLANE.BIN"
  echo "size=$(wc -c < "$NOVA/out/GX9LDR_PLANE.BIN" | tr -d ' ')"
  echo "sha256=$("$PY" -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$NOVA/out/GX9LDR_PLANE.BIN")"
  echo "built=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} > "$OUT/build-info.txt"

echo "build_plane.sh: wrote $NOVA/out/GX9LDR_PLANE.BIN"
cat "$OUT/build-info.txt"
