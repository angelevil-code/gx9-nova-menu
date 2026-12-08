#!/bin/sh
# build_probe.sh -- GX9 payload pipeline self-proof ("can a GX9 payload link?").
#
#   sh port/gx9/probe_payload/build_probe.sh
#
# This builds a MINIMAL, NON-NOVA payload that calls only resolved SDK entries
# (sys_ticks / dly_tsk) and links it with the real GX9 payload linker script at
# out/gx9_memplan.json -> layout.payload_base (0x00A13000).  It then checks the
# artefact: GXLD header, entry 0xA13009, _end below the hole, .data LMA-in-image,
# the two GX9 addresses present as raw words, and that using an unresolved entry
# fails to compile (fail-closed proof).
#
# NOTE: clang/lld here are native Windows binaries, so every path handed to them
# is relative (the script cd's into the right directory).  MSYS /d/... paths are
# only used inside this shell and by Python via relative paths.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}

BASE=$(cd "$NOVA" && "$PY" - <<'EOF'
import json
m=json.load(open('out/gx9_memplan.json'))
print(m['layout']['payload_base'], m['layout']['slot_end'], m['chosen']['hole_end'], m['layout']['far_base'])
EOF
)
set -- $BASE
PAYLOAD_BASE=$1; SLOT_END=$2; HOLE_END=$3; FAR_BASE=$4
echo "build_probe.sh: memplan payload_base=$PAYLOAD_BASE slot_end=$SLOT_END hole_end=$HOLE_END far_base=$FAR_BASE"

# 0) the linker script must still agree with the memory plan (fail-closed on drift)
for want in "$PAYLOAD_BASE" "$SLOT_END" "$HOLE_END" "$FAR_BASE"; do
  if ! grep -qi "$want" "$GX9/nova_payload_gx9.ld"; then
    echo "build_probe.sh: nova_payload_gx9.ld does not contain $want -- stale against out/gx9_memplan.json" >&2
    exit 2
  fi
done

# 1) regenerate the SDK headers.  Exit 2 = unresolved entries, expected: the probe
#    uses only the resolved-only subset (sdk/gx9_probe.h).
set +e
( cd "$GX9" && "$PY" port/gx9/gen_sdk_gx9.py >/dev/null 2>&1 )
gen_rc=$?
set -e
if [ "$gen_rc" -ne 0 ] && [ "$gen_rc" -ne 2 ]; then
  echo "build_probe.sh: gen_sdk_gx9.py failed (exit $gen_rc)" >&2
  exit 2
fi
[ -f "$GX9/sdk/gx9_probe.h" ] || { echo "build_probe.sh: sdk/gx9_probe.h was not generated" >&2; exit 2; }

OUT=out
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O3 -ffreestanding -fno-builtin -nostdlib -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections -I../sdk -Wall -Wextra -Wno-unused-parameter"
cd "$HERE"
rm -rf "$OUT"; mkdir -p "$OUT"

echo "build_probe.sh: compiling probe.c"
clang $CF -c probe.c -o "$OUT/probe.o"

# 2) FAIL-CLOSED negative test: an unresolved entry must not compile.
echo "build_probe.sh: negative test (key_scan is unresolved and must not compile)"
set +e
clang $CF -c negative_use.c -o "$OUT/negative_use.o" >"$OUT/negative.log" 2>&1
neg_rc=$?
set -e
if [ "$neg_rc" -eq 0 ]; then
  echo "build_probe.sh: FAIL-CLOSED BROKEN -- negative_use.c compiled although key_scan is unresolved" >&2
  exit 3
fi
if ! grep -qi "undeclared\|implicit declaration\|unknown type" "$OUT/negative.log"; then
  echo "build_probe.sh: negative test failed for an unexpected reason:" >&2
  cat "$OUT/negative.log" >&2
  exit 3
fi
echo "  negative test OK: $(grep -m1 -oi "use of undeclared identifier .*\|undeclared identifier .*" "$OUT/negative.log" || echo 'compile refused')"

# 3) link with the real GX9 payload script (probe.ld INCLUDEs it), then objcopy
echo "build_probe.sh: linking at $PAYLOAD_BASE"
ld.lld -T probe.ld --gc-sections -Map="$OUT/probe.map" "$OUT/probe.o" -o "$OUT/probe_payload.elf"
llvm-objcopy -O binary "$OUT/probe_payload.elf" "$OUT/probe_payload.bin"
llvm-nm "$OUT/probe_payload.elf" | sort > "$OUT/probe.nm.txt"
llvm-readelf -s "$OUT/probe_payload.elf" > "$OUT/probe.readelf.txt"
llvm-objdump -d --triple=thumbv7a-none-eabi "$OUT/probe_payload.elf" > "$OUT/probe.disasm.txt"

# also prove the non-payload variant script (nova_gx9.ld, no GXLD header) links the same object
echo "build_probe.sh: linking the same object with nova_gx9.ld (no GXLD header)"
ld.lld -T ../nova_gx9.ld --gc-sections "$OUT/probe.o" -o "$OUT/probe_nohdr.elf"
llvm-nm "$OUT/probe_nohdr.elf" | sort > "$OUT/probe_nohdr.nm.txt"
llvm-readelf -s "$OUT/probe_nohdr.elf" > "$OUT/probe_nohdr.readelf.txt"

# 4) first 20 instructions for the report
awk '/<nova_entry>:/{f=1} f && /^[[:space:]]*[0-9a-f]+:/{print; n++} n==20{exit}' "$OUT/probe.disasm.txt" | tee "$OUT/probe.first20.txt"

# 5) assertions
echo
"$PY" check_probe.py
rc=$?
if [ "$rc" -ne 0 ]; then
  echo "build_probe.sh: probe checks FAILED" >&2
  exit 4
fi
echo "build_probe.sh: PASS -- pipeline self-proof complete"
