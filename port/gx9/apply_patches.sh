#!/bin/sh
# apply_patches.sh -- re-apply every GX9 patch onto a freshly rewritten tree.
#
# rewrite_gx9.py rebuilds the tree from repo/, which wipes any source patch.
# Run this after every rewrite and before build-tree.sh.
#
# Usage: sh port/gx9/apply_patches.sh [TREE]
set -e
TREE=${1:-build/gx9/tree}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$(dirname "$HERE")")
cd "$ROOT"
if [ ! -d "$TREE" ]; then
    echo "apply_patches: no tree at $TREE" >&2
    exit 2
fi
# Pick a distinctive line the patch ADDS and look for it in the tree.
marker_present() {
    tree=$1; p=$2
    marker=$(awk '/^\+[^+]/ { s=substr($0,2); gsub(/[ \t]+$/,"",s); if (length(s)>=12) { print s; exit } }' "$p")
    [ -n "$marker" ] || return 1
    grep -rqF -- "$marker" "$tree/src" 2>/dev/null
}

applied=0
for p in "$HERE"/patches/*.patch; do
    [ -e "$p" ] || continue
    name=$(basename "$p")
    if ( cd "$TREE" && patch -p1 --dry-run --silent < "$p" >/dev/null 2>&1 ); then
        ( cd "$TREE" && patch -p1 --silent < "$p" )
        echo "  applied  $name"
        applied=$((applied+1))
    elif marker_present "$TREE" "$p"; then
        echo "  already  $name"
    else
        echo "  CONFLICT $name -- tree does not match either direction" >&2
        exit 3
    fi
done
echo "apply_patches: $applied applied, tree=$TREE"
