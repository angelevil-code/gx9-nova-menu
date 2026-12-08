#!/usr/bin/env bash
# build-gx9.sh -- link a NOVA payload for the Lumix DC-GX9.
#
# Fails closed: without a verified address map and a generated SDK header this
# script exits 2 and prints what is missing.  It never substitutes a guess for
# an address, because a guessed address means running the wrong code inside
# someone's camera.
#
# usage:
#   bash port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv \
#                              --sdk out/gx9_port/sdk/gx9.h
#   bash port/gx9/build-gx9.sh --check
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MAP=""
SDK=""
CHECK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --map) MAP="$2"; shift 2;;
    --sdk) SDK="$2"; shift 2;;
    --check) CHECK=1; shift;;
    -h|--help) sed -n '2,16p' "$0"; exit 0;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done

MEM="$ROOT/out/gx9_memplan.json"
missing=0
need() { if [ ! -e "$1" ]; then echo "  MISSING  $2"; missing=1; fi; }

echo "NOVA-for-GX9 build -- preflight"
need "$ROOT/repo/developer/build.sh"            "upstream tree (repo/developer/build.sh)"
need "$ROOT/tools/llvm/bin/clang"               "ARM toolchain (tools/llvm, run: . tools/env.sh)"
need "$MEM"                                     "memory plan (python kit/memplan.py)"
if [ -z "$MAP" ]; then echo "  MISSING  verified address map (--map)"; missing=1; else need "$MAP" "verified address map (--map)"; fi
if [ -z "$SDK" ]; then echo "  MISSING  generated SDK header (--sdk)"; missing=1; else need "$SDK" "generated SDK header (--sdk)"; fi

if [ $missing -ne 0 ]; then
  cat <<'EOT'

The GX9 payload cannot be built yet.  Two things are required:

  1. the 16-byte per-model AES key, so the GX9 program image can be decrypted
     -> reports/gx9-key-runbook.md  (recover it from your own camera, ~20 min)
  2. decrypted GX80 firmware for the source side of the mapping
     -> the same USB service procedure on a GX80/GX85, or ask upstream

Once both exist:
     python port/gx9/pipeline.py --key <32hex> --gx80-plain <dir> --out out/gx9_port
     bash port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv --sdk out/gx9_port/sdk/gx9.h

EOT
  exit 2
fi

if [ $CHECK -eq 1 ]; then
  echo "preflight OK"
  exit 0
fi

# Reject a map that still contains REFUSE/medium rows: a partial map is not a map.
if grep -qE '	(REFUSE|medium)	' "$MAP"; then
  n=$(grep -cE '	(REFUSE|medium)	' "$MAP")
  echo "  REFUSED: $n address(es) in $MAP are not 'high' confidence." >&2
  echo "  A NOVA payload with unverified firmware addresses must not be built." >&2
  exit 2
fi

BASE=$(python - "$MEM" <<'PY'
import json,sys
d=json.load(open(sys.argv[1],encoding='utf-8'))
print(d["chosen"]["slot_start"])
PY
) || { echo "cannot read slot_start from $MEM" >&2; exit 2; }
echo "  payload base: $BASE"

WORK="$ROOT/build/gx9"
rm -rf "$WORK"
mkdir -p "$WORK"
cp -r "$ROOT/repo/developer/." "$WORK/"

. "$ROOT/tools/env.sh" || { echo "cannot source tools/env.sh" >&2; exit 2; }
export PY="${PY:-python}"
export SDK="$ROOT/port/gx9/sdk"
export CFLAGS_GX9="-DNOVA_MODEL_GX9=1 -DNOVA_PAYLOAD_BASE=$BASE"

echo "  building in $WORK (GX9 target)"
( cd "$WORK" && ./build.sh )
rc=$?
if [ $rc -ne 0 ]; then
  echo "build failed (exit $rc)" >&2
  exit $rc
fi
echo "  artefacts: $WORK/out/"
