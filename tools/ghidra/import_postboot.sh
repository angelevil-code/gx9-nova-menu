#!/usr/bin/env bash
# Import one raw POSTBOOT section into Ghidra headless, analyze it, and export
# per-function C + a JSON function index.
#
#   tools/ghidra/import_postboot.sh <image> <bin> <base> [entry ...]
#
#   <image>   output name, e.g. gx80_pb1 / gx9_pb2  -> out/ghidra_pb/<image>/
#   <bin>     raw section image (no ELF header)     e.g. out/gx80_dec/05_postboot1.bin
#   <base>    link/load address of THAT section     (from reports/*_toc.json load_addr)
#   entry     seed addresses: 0x... (ARM) or T:0x... (force Thumb decode).
#
# This is a copy of tools/ghidra/import.sh (which is left untouched, it is the
# program-segment importer).  Differences, and why:
#
#   1. Output goes to out/ghidra_pb/<image>/ instead of out/ghidra/<image>/ so the
#      program exports are not disturbed.
#   2. Ghidra project dirs live under out/ghidra_pb/_proj/<image> (still no
#      leading dot: Ghidra rejects project path elements starting with '.').
#   3. Default seeds.  The postboot sections are NOT ARM vector tables: each one
#      starts with a 0x24-byte "LOAD" header (magic 4c4f4144 + sizes/checksums).
#      At +0x20 sits a Thumb `b.w` into the section, at +0x24 the first real
#      prologue.  When the caller passes no entries we seed both as Thumb, which
#      is exactly what the postboot loader does (single jump, Thumb mode).
#      Pass explicit entries to override.
#
# Everything it writes stays under out/ghidra_pb/.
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
MAXMEM=${NOVA_GHIDRA_MAXMEM:-4G}
TIMEOUT=${NOVA_DECOMP_TIMEOUT:-45}
MAXCPU=${NOVA_MAXCPU:-4}

usage() {
  sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
}

[ $# -ge 3 ] || usage
IMAGE=$1; BIN=$2; BASE=$3; shift 3
ENTRIES=("$@")

[ -f "$BIN" ] || { echo "import_postboot.sh: missing input $BIN" >&2; exit 2; }
[ -x "$JAVA_HOME/bin/java.exe" ] || [ -x "$JAVA_HOME/bin/java" ] || {
  echo "import_postboot.sh: no JDK at $JAVA_HOME (expected tools/ghidra/jdk)" >&2; exit 2; }
[ -n "${GHIDRA_HOME:-}" ] && [ -x "$GHIDRA_HOME/support/analyzeHeadless" ] || {
  echo "import_postboot.sh: no Ghidra under $HERE (expected ghidra_*_PUBLIC/support/analyzeHeadless)" >&2; exit 2; }

# Default seeds: Thumb entry at base+0x20 (b.w) and base+0x24 (first prologue).
if [ ${#ENTRIES[@]} -eq 0 ]; then
  E20=$(python - "$BASE" <<'PY'
import sys
b=int(sys.argv[1],0)
print(hex(b+0x20))
PY
)
  E24=$(python - "$BASE" <<'PY'
import sys
b=int(sys.argv[1],0)
print(hex(b+0x24))
PY
)
  ENTRIES=("T:$E20" "T:$E24")
fi

export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"
export GHIDRA_HEADLESS_MAXMEM="$MAXMEM"

OUT="out/ghidra_pb/$IMAGE"
PROJ="out/ghidra_pb/_proj/$IMAGE"
mkdir -p "$OUT" "$PROJ"
rm -rf "${OUT:?}/"*.c "${OUT:?}"/*.json "${OUT:?}"/*.tsv "${OUT:?}"/*.log 2>/dev/null

SHA=$(sha256sum "$BIN" | cut -d' ' -f1)
SIZE=$(stat -c %s "$BIN")
START=$(date +%s)

echo "== ghidra postboot import ======================================"
echo " image    : $IMAGE"
echo " bin      : $BIN  ($SIZE bytes)"
echo " sha256   : $SHA"
echo " base     : $BASE"
echo " processor: $PROC"
echo " ghidra   : $GHIDRA_HOME"
echo " entries  : ${ENTRIES[*]:-<none>}"
echo " out      : $OUT"
echo "================================================================"

"$GHIDRA_HOME/support/analyzeHeadless" \
  "$PROJ" "nova_$IMAGE" \
  -import "$BIN" \
  -processor "$PROC" \
  -loader BinaryLoader \
  -loader-baseAddr "$BASE" \
  -preScript NovaSeedEntries.java "${ENTRIES[@]}" \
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
  echo "import_postboot.sh: FAILED - no functions.json produced (see $OUT/ghidra.log)" >&2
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
