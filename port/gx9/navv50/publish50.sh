#!/bin/sh
# publish50.sh -- the two delivery artifacts for navv50, and nothing else.
#
#   1  out/GX9LDR_NAVV50.BIN                            the sealed payload (the file a card carries)
#   2  C:\Users\Administrator\Desktop\GX9卡-navv50-胶卷   navv46's card, BIN replaced, everything
#                                                       else byte for byte (NOVAHOLD.CFG is navv46's
#                                                       710 B original: navv50 adds no CFG key)
#
# It never writes the navv46 card or any earlier package.  Re-runnable: the card's BIN is replaced
# in place, the other files are compared, not trusted.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv50.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV50.BIN
CARD46="C:/Users/Administrator/Desktop/GX9卡-navv46-胶卷"
CARD50="C:/Users/Administrator/Desktop/GX9卡-navv50-胶卷"

[ -f "$SRC" ] || { echo "publish50: no $SRC -- run build50.sh" >&2; exit 1; }

# 1. the flat artifact
cp "$SRC" "$OUTBIN"
echo "publish50: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# 2. the desktop card: navv46's files, navv50's BIN
[ -d "$CARD46" ] || { echo "publish50: the navv46 card is missing" >&2; exit 1; }
mkdir -p "$CARD50"
for f in "$CARD46"/*; do
  b=$(basename "$f")
  [ "$b" = "GX9LDR.BIN" ] && continue
  if [ -f "$CARD50/$b" ] && cmp -s "$f" "$CARD50/$b"; then :; else cp "$f" "$CARD50/$b"; fi
done
cp "$SRC" "$CARD50/GX9LDR.BIN"
echo "publish50: $CARD50  $(ls "$CARD50" | wc -l) files"
# the card contract: the CFG must still be navv46's 710 B original, byte for byte
echo "publish50: NOVAHOLD.CFG $(wc -c < "$CARD50/NOVAHOLD.CFG") B  md5 $(md5sum "$CARD50/NOVAHOLD.CFG" | cut -d' ' -f1)"
cmp -s "$CARD50/NOVAHOLD.CFG" "$CARD46/NOVAHOLD.CFG" || { echo "publish50: CFG DIFFERS from navv46" >&2; exit 1; }
cmp -s "$CARD50/GX9LDR.BIN" "$SRC" || { echo "publish50: the card's BIN is not this build" >&2; exit 1; }
# no stale extra file from an earlier run: the card is exactly navv46's set + the new BIN
[ "$(ls "$CARD50" | wc -l)" -eq "$(ls "$CARD46" | wc -l)" ] || { echo "publish50: card file count differs" >&2; exit 1; }
echo "publish50: OK"
