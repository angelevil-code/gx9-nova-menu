#!/bin/sh
# build-tree.sh -- build the GX9 payload chain from an unmodified repo/.
#
#   sh port/gx9/build-tree.sh              # refresh build/gx9 + run ./build.sh
#   sh port/gx9/build-tree.sh --prepare    # refresh build/gx9 only (no build)
#   sh port/gx9/build-tree.sh --tree DIR   # build an already-prepared tree (rewrite_gx9.py)
#                                          #   no SDK/linker substitution, no -O3 patch needed
#
# What it does (never writes to repo/):
#   1. regenerate port/gx9/sdk/gx9.h + gx9_probe.h (gen_sdk_gx9.py; exit 2 = unresolved)
#   2. copy repo/developer -> build/gx9
#   3. substitute sdk/gx80.h with sdk/gx9.h and both linker scripts with the GX9 ones;
#      one tiny patch to build.sh: -O3 -> ${OPT:--O2} (clang 23 bloat, same as build/tree)
#   4. run ./build.sh 0x00a13000 (the memplan anchor)
#
# --tree DIR skips 1-3: DIR is a source tree already prepared by port/gx9/rewrite_gx9.py
# (rewritten sdk/gx80.h, GX9 link scripts, build.sh ${OPT:--O2}).  Steps 4-5 -- build and
# the check_literals gate -- are identical, so a rewritten tree is held to the same gate.
#
# Expected TODAY (default mode): the build fails at compile time with the 19
# `#error "gx9 unresolved: ..."` lines from the SDK header.  That is the point.
# Exit codes: 0 = built (all SDK entries + literals resolved), 2 = preparation refused,
#             3 = fail-closed compile failure (expected), 4 = literal gate refused.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
NOVA=$(cd "$HERE/../.." && pwd)
. "$NOVA/tools/env.sh"
PY=${PY:-python}

MODE=build
TREE_OPT=""
case "${1:-}" in
  ""|--build)   MODE=build ;;
  --prepare|--no-build) MODE=prepare ;;
  --tree)       MODE=tree
                TREE_OPT=${2:-}
                [ -n "$TREE_OPT" ] || { echo "build-tree.sh: --tree needs a directory" >&2; exit 2; } ;;
  -h|--help)    sed -n '2,23p' "$0"; exit 0 ;;
  *) echo "build-tree.sh: unknown option '$1' (use --prepare | --tree DIR)" >&2; exit 2 ;;
esac

if [ "$MODE" = tree ]; then
  TREE=$(cd "$TREE_OPT" 2>/dev/null && pwd) || { echo "build-tree.sh: --tree '$TREE_OPT' is not a directory" >&2; exit 2; }
  LOG="$NOVA/build/gx9-rewrite-build.log"
  GENLOG="$NOVA/build/gx9-rewrite-gen-sdk.log"
  LITLOG="$NOVA/build/gx9-rewrite-literals.log"
else
  TREE="$NOVA/build/gx9"
  LOG="$NOVA/build/gx9-build.log"
  GENLOG="$NOVA/build/gx9-gen-sdk.log"
  LITLOG="$NOVA/build/gx9-literals.log"
fi

# ---- memplan is the single source of truth for the anchor -------------------
set -- $( cd "$NOVA" && "$PY" - <<'EOF'
import json
m = json.load(open('out/gx9_memplan.json'))
print(m['layout']['payload_base'], m['layout']['slot_end'],
      m['chosen']['hole_end'], m['layout']['far_base'])
EOF
)
BASE=$1; SLOT_END=$2; HOLE_END=$3; FAR_BASE=$4
echo "build-tree.sh: memplan payload_base=$BASE slot_end=$SLOT_END hole_end=$HOLE_END far_base=$FAR_BASE"
# Uppercase form for the summary line (memplan stores 0x00b33000).
SLOT_END_U=$(printf '%s' "$SLOT_END" | tr 'a-f' 'A-F')

if [ "$MODE" = tree ]; then
  # --tree DIR: rewrite_gx9.py already prepared this tree (its own sdk/gx80.h,
  # the GX9 link scripts, build.sh ${OPT:--O2}); only verify it is not stale.
  [ -f "$TREE/build.sh" ] || { echo "build-tree.sh: $TREE has no build.sh (not a prepared tree)" >&2; exit 2; }
  for f in nova.ld nova_payload.ld; do
    [ -f "$TREE/$f" ] || { echo "build-tree.sh: $TREE/$f missing (not a prepared tree)" >&2; exit 2; }
    for want in "$BASE" "$SLOT_END" "$HOLE_END" "$FAR_BASE"; do
      if ! grep -qi "$want" "$TREE/$f"; then
        echo "build-tree.sh: $TREE/$f does not contain $want -- stale against out/gx9_memplan.json" >&2
        exit 2
      fi
    done
  done
  # fwdisp.ld only places the card dispatcher at the payload base; its upper
  # bound is the 2 KiB header reservation, not slot_end.
  [ -f "$TREE/fwdisp.ld" ] || { echo "build-tree.sh: $TREE/fwdisp.ld missing" >&2; exit 2; }
  if ! grep -qi "$BASE" "$TREE/fwdisp.ld"; then
    echo "build-tree.sh: $TREE/fwdisp.ld does not contain $BASE -- stale" >&2
    exit 2
  fi
  # build.sh defaults are fixed by rewrite_gx9.py (_fix_build_sh); here we only
  # verify the tree really points at the GX9 base and slot bound.
  grep -qF "BASE=\${1:-$BASE}" "$TREE/build.sh" || {
    echo "build-tree.sh: $TREE/build.sh default base is not $BASE (stale tree?)" >&2
    exit 2
  }
  if ! grep -q 'OPT:--O2' "$TREE/build.sh"; then
    sed -i 's/ -O3 / ${OPT:--O2} /' "$TREE/build.sh"
    # rewrite build.sh defaults so a bare ./build.sh cannot link GX9 code at the
  # GX80 base, and so the printed "limit" is the real GX9 slot bound
  sed -i "s/BASE=\${1:-0x80c000}/BASE=\${1:-$BASE}/" "$TREE/build.sh"
  sed -i "s/(limit 00910000)/(limit $SLOT_END_U)/" "$TREE/build.sh"
  if ! grep -q "BASE=\${1:-$BASE}" "$TREE/build.sh"; then
    echo "build-tree.sh: could not rewrite build.sh default base" >&2
    exit 2
  fi
  if ! grep -q 'OPT:--O2' "$TREE/build.sh"; then
      echo "build-tree.sh: could not patch $TREE/build.sh (-O3 -> \${OPT:--O2})" >&2
      exit 2
    fi
    echo "build-tree.sh: patched $TREE/build.sh -O3 -> \${OPT:--O2}"
  fi
  echo "build-tree.sh: --tree mode: prepared tree $TREE (no SDK/linker substitution)"
  echo "  tree: $(cd "$TREE" && find . -type f | wc -l) files"
else

for f in nova_gx9.ld nova_payload_gx9.ld; do
  for want in "$BASE" "$SLOT_END" "$HOLE_END" "$FAR_BASE"; do
    if ! grep -qi "$want" "$HERE/$f"; then
      echo "build-tree.sh: $f does not contain $want -- stale against out/gx9_memplan.json" >&2
      exit 2
    fi
  done
done

# ---- 1. SDK generation ------------------------------------------------------
echo "build-tree.sh: generating port/gx9/sdk/gx9.h"
set +e
( cd "$NOVA" && "$PY" port/gx9/gen_sdk_gx9.py >"$GENLOG" 2>&1 )
GEN_RC=$?
set -e
if [ "$GEN_RC" -ne 0 ] && [ "$GEN_RC" -ne 2 ]; then
  echo "build-tree.sh: gen_sdk_gx9.py failed (exit $GEN_RC), see $GENLOG" >&2
  tail -5 "$GENLOG" >&2
  exit 2
fi
head -3 "$GENLOG"
[ -f "$HERE/sdk/gx9.h" ] || { echo "build-tree.sh: sdk/gx9.h was not generated" >&2; exit 2; }

# ---- 2. refresh the build tree ---------------------------------------------
echo "build-tree.sh: refreshing $TREE from repo/developer"
rm -rf "$TREE"
mkdir -p "$TREE"
( cd "$NOVA/repo/developer" && tar cf - . ) | ( cd "$TREE" && tar xf - )

# ---- 3. substitution --------------------------------------------------------
cp "$HERE/sdk/gx9.h"          "$TREE/sdk/gx80.h"
cp "$HERE/nova_gx9.ld"        "$TREE/nova.ld"
cp "$HERE/nova_payload_gx9.ld" "$TREE/nova_payload.ld"
[ -f "$HERE/fwdisp_gx9.ld" ] && cp "$HERE/fwdisp_gx9.ld" "$TREE/fwdisp.ld"

# the only source patch: upstream hardcodes -O3; clang 23.1.7 overflows the GX80
# journal with it, and the GX9 layout must stay inside the slot.
sed -i 's/ -O3 / ${OPT:--O2} /' "$TREE/build.sh"
if ! grep -q 'OPT:--O2' "$TREE/build.sh"; then
  echo "build-tree.sh: could not patch build.sh (-O3 -> \${OPT:--O2}); upstream changed?" >&2
  exit 2
fi
( cd "$NOVA/repo/developer" && diff -u build.sh "$TREE/build.sh" ) > "$NOVA/build/gx9-buildsh.diff" || true

echo "build-tree.sh: substitutions:"
echo "  sdk/gx80.h        <- port/gx9/sdk/gx9.h"
echo "  nova.ld           <- port/gx9/nova_gx9.ld"
echo "  nova_payload.ld   <- port/gx9/nova_payload_gx9.ld"
echo "  fwdisp.ld         <- port/gx9/fwdisp_gx9.ld"
echo "  build.sh          -O3 -> \${OPT:--O2}   (diff: build/gx9-buildsh.diff)"
echo "  tree: $(cd "$TREE" && find . -type f | wc -l) files"

fi   # end of default-mode preparation (gen SDK + copy + substitute)

if [ "$MODE" = prepare ]; then
  echo "build-tree.sh: --prepare only; tree at $TREE"
  exit 0
fi

# ---- 4. build ---------------------------------------------------------------
export FW=12
export OPT=${OPT:--O2}
echo "build-tree.sh: ./build.sh $BASE  (FW=$FW OPT=$OPT)"
cd "$TREE"
set +e
./build.sh "$BASE" >"$LOG" 2>&1
BUILD_RC=$?
set -e

# ---- 4b. literal gate (always, so the report has the number) ----------------
set +e
( cd "$NOVA" && "$PY" port/gx9/check_literals.py --tree "$TREE" \
    --report "$NOVA/out/gx9_sdk_report.json" >"$LITLOG" 2>&1 )
LIT_RC=$?
set -e
sed -n '1,6p' "$LITLOG"

# IMPORTANT: upstream build.sh starts every clang in the background and then
# `wait`s; a failed compile does not stop it, and the release link then succeeds
# with a header-only NOVA.BIN (ld.lld only warns "cannot find entry symbol").
# So build-tree.sh must treat ANY `error:` diagnostic as fatal, not just $?.
COMPILE_ERR=0
if grep -qE '\berror:' "$LOG"; then COMPILE_ERR=1; fi
ENTRY_MISSING=0
if ! grep -q ' nova_entry$' "$TREE/out/nova.sym" 2>/dev/null; then ENTRY_MISSING=1; fi

if [ "$BUILD_RC" -ne 0 ] || [ "$COMPILE_ERR" -ne 0 ] || [ "$ENTRY_MISSING" -ne 0 ]; then
  echo
  echo "build-tree.sh: BUILD FAILED AT COMPILE TIME -- this is the fail-closed behaviour"
  grep -oE 'error: "gx9 unresolved: [^"]*"' "$LOG" | sed 's/^error: "//; s/"$//' | sort -u \
    > "$NOVA/build/gx9-unresolved.txt" || true
  N=$(wc -l < "$NOVA/build/gx9-unresolved.txt" | tr -d ' ')
  echo "  $N unresolved SDK entries emitted as #error:"
  sed 's/^/    /' "$NOVA/build/gx9-unresolved.txt"
  echo
  echo "  raw v1.2 literals still in src/: $(sed -n 's/.*: \([0-9][0-9]*\) raw v1.2 literal.*/\1/p' "$LITLOG") sites"
  echo "  (these would still target the GX80 image even if the SDK were complete)"
  echo "  build.sh exit $BUILD_RC, compiler errors: $COMPILE_ERR, nova_entry defined: $([ "$ENTRY_MISSING" -eq 0 ] && echo yes || echo no)"
  PARTIAL=""
  for f in out/NOVA.BIN out/GX80LDR_nova.BIN out/test/NOVA.BIN out/test/GX80LDR_nova.BIN out/nova.sym out/nova_payload.sym; do
    [ -f "$TREE/$f" ] && PARTIAL="$PARTIAL $f"
  done
  if [ -n "$PARTIAL" ]; then
    echo "  PARTIAL ARTIFACTS removed (a compile error must never leave a NOVA binary):$PARTIAL"
  fi
  rm -rf "$TREE/out"
  echo "  artifacts: none kept (build/gx9/out removed)"
  echo "  full log: $LOG"
  exit 3
fi

# ---- 5. build succeeded: the literal gate decides ---------------------------
if [ "$LIT_RC" -ne 0 ]; then
  echo "build-tree.sh: REFUSED -- the tree compiled but still contains raw v1.2 firmware"
  echo "               addresses; refusing to emit a NOVA binary.  See $LITLOG"
  # Summary note: upstream build.sh enforces/prints a hard-coded GX80 limit
  # (0x910000), which is NOT the GX9 budget.  The real bound is memplan slot_end,
  # asserted in port/gx9/nova_gx9.ld.  Print it here so the refusal is not read
  # as "over the limit" (fail-closed behaviour/exit code is unchanged).
  printf '  _end %s; real GX9 slot upper bound %s (from port/gx9/nova_gx9.ld ASSERT; upstream "limit 00910000" is the static GX80 value)\n' \
    "$(awk '/ _end$/{print $1}' "$TREE/out/nova.sym" 2>/dev/null)" "$SLOT_END_U"
  rm -rf "$TREE/out"
  exit 4
fi

echo
echo "build-tree.sh: build OK (all SDK entries and literals resolved)"
for f in out/NOVA.BIN out/GX80LDR_nova.BIN out/nova.sym out/nova_payload.sym; do
  [ -f "$TREE/$f" ] && printf '  %-28s %s B\n' "$f" "$(wc -c < "$TREE/$f")"
done
printf '  _end %s (limit %s)\n' "$(awk '/ _end$/{print $1}' "$TREE/out/nova.sym" 2>/dev/null)" "$HOLE_END"
# 汇总里必须给出真实的 GX9 slot 上界（来自 nova_gx9.ld 的 ASSERT），否则容易把
# 上游 build.sh 打印的静态 GX80 limit 00910000 误当成 GX9 的上界。
printf '  real GX9 slot upper bound %s (from port/gx9/nova_gx9.ld ASSERT)\n' "$SLOT_END_U"
