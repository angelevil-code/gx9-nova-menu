#!/usr/bin/env bash
# Import one raw firmware program into Ghidra headless, analyze it, and export
# per-function C + a JSON function index.
#
#   tools/ghidra/import.sh <image> <bin> <base> [entry ...]
#
#   <image>   output name, e.g. gx80 / gx9      -> out/ghidra/<image>/
#   <bin>     raw program image (no ELF header)  e.g. out/gx80_dec/03_program.bin
#   <base>    link base address                  e.g. 0x20000
#   entry     seed addresses: 0x... (ARM) or T:0x... (force Thumb decode).
#             Both NOVA images start with an ARM boot stub that BLXes into Thumb;
#             seeding the ARM stub is enough for interworking analysis, but the
#             explicit Thumb seeds make the mode unambiguous.
#
# Everything it writes stays under out/ghidra/.  Project files live in
# out/ghidra/_proj/<image> so two imports can run in parallel.
#
# Requires: tools/ghidra/jdk (JDK 21) and tools/ghidra/ghidra_<ver>_PUBLIC.
# Override with NOVA_JAVA_HOME / NOVA_GHIDRA_HOME.

set -u -o pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
cd "$ROOT" || { echo "cannot cd to $ROOT" >&2; exit 2; }

JAVA_HOME=${NOVA_JAVA_HOME:-$HERE/jdk}
GHIDRA_HOME=${NOVA_GHIDRA_HOME:-$(ls -d "$HERE"/ghidra_*_PUBLIC 2>/dev/null | sort -V | tail -1)}
PROC=${NOVA_PROC:-ARM:LE:32:v7}
MAXMEM=${NOVA_GHIDRA_MAXMEM:-6G}
TIMEOUT=${NOVA_DECOMP_TIMEOUT:-45}
MAXCPU=${NOVA_MAXCPU:-8}

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
}

[ $# -ge 3 ] || usage
IMAGE=$1; BIN=$2; BASE=$3; shift 3
ENTRIES=("$@")

[ -f "$BIN" ] || { echo "import.sh: missing input $BIN" >&2; exit 2; }
[ -x "$JAVA_HOME/bin/java.exe" ] || [ -x "$JAVA_HOME/bin/java" ] || {
  echo "import.sh: no JDK at $JAVA_HOME (expected tools/ghidra/jdk)" >&2; exit 2; }
[ -n "${GHIDRA_HOME:-}" ] && [ -x "$GHIDRA_HOME/support/analyzeHeadless" ] || {
  echo "import.sh: no Ghidra under $HERE (expected ghidra_*_PUBLIC/support/analyzeHeadless)" >&2; exit 2; }

export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"
export GHIDRA_HEADLESS_MAXMEM="$MAXMEM"

OUT="out/ghidra/$IMAGE"
# Ghidra rejects project path elements that start with '.', so no hidden dir here.
PROJ="out/ghidra/_proj/$IMAGE"
mkdir -p "$OUT" "$PROJ"
rm -rf "${OUT:?}/"*.c "${OUT:?}"/*.json "${OUT:?}"/*.tsv "${OUT:?}"/*.log 2>/dev/null

SHA=$(sha256sum "$BIN" | cut -d' ' -f1)
SIZE=$(stat -c %s "$BIN")
START=$(date +%s)

echo "== ghidra import ==============================================="
echo " image    : $IMAGE"
echo " bin      : $BIN  ($SIZE bytes)"
echo " sha256   : $SHA"
echo " base     : $BASE"
echo " processor: $PROC"
echo " ghidra   : $GHIDRA_HOME"
echo " jdk      : $($JAVA_HOME/bin/java.exe -version 2>&1 | head -1)"
echo " entries  : ${ENTRIES[*]:-<none>}"
echo " out      : $OUT"
echo "================================================================"

# seed script args (arm/thumb markers preserved)
SEED_ARGS=()
for e in "${ENTRIES[@]}"; do SEED_ARGS+=("$e"); done

"$GHIDRA_HOME/support/analyzeHeadless" \
  "$PROJ" "nova_$IMAGE" \
  -import "$BIN" \
  -processor "$PROC" \
  -loader BinaryLoader \
  -loader-baseAddr "$BASE" \
  -preScript NovaSeedEntries.java "${SEED_ARGS[@]}" \
  -postScript NovaExportDecomp.java "$OUT" "$IMAGE" "$BASE" "$SHA" "$BIN" "$TIMEOUT" \
  -scriptPath "$HERE/scripts" \
  -max-cpu "$MAXCPU" \
  -analysisTimeoutPerFile 7200 \
  -overwrite \
  -log "$OUT/ghidra.log" \
  -scriptlog "$OUT/script.log"
RC=$?
END=$(date +%s)

echo "rc=$RC elapsed=$((END-START))s"

if [ ! -s "$OUT/functions.json" ]; then
  echo "import.sh: FAILED - no functions.json produced (see $OUT/ghidra.log)" >&2
  exit 1
fi
python - "$OUT/summary.json" <<'PY'
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding='utf-8'))
    print("SUMMARY image=%s functions=%d decompiled=%d warnings=%d seconds=%d" % (
        d["image"], d["functions"], d["decompiled"], d["with_warnings"], d["seconds"]))
except Exception as e:
    print("summary unreadable:", e)
PY
exit "$RC"
