#!/bin/sh
# publish47.sh -- the two delivery artifacts for navv47, and nothing else.
#
#   1  out/GX9LDR_NAVV47.BIN                            the sealed payload (the file a card carries)
#   2  C:\Users\Administrator\Desktop\GX9卡-navv47-胶卷   navv46's card, BIN replaced, everything
#                                                       else byte for byte (NOVAHOLD.CFG is navv46's
#                                                       710 B card, unchanged: this build adds no
#                                                       CFG key)
#
# It never writes the navv46 card or any earlier package.  Re-runnable: the card's BIN is replaced
# in place, the other files are compared, not trusted.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv47.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV47.BIN
CARD46="C:/Users/Administrator/Desktop/GX9卡-navv46-胶卷"
CARD47="C:/Users/Administrator/Desktop/GX9卡-navv47-胶卷"

[ -f "$SRC" ] || { echo "publish47: no $SRC -- run build47.sh" >&2; exit 1; }

# 1. the flat artifact
cp "$SRC" "$OUTBIN"
echo "publish47: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# 2. the desktop card: navv46's files, navv47's BIN
[ -d "$CARD46" ] || { echo "publish47: the navv46 card is missing" >&2; exit 1; }
mkdir -p "$CARD47"
for f in "$CARD46"/*; do
  b=$(basename "$f")
  [ "$b" = "GX9LDR.BIN" ] && continue
  if [ -f "$CARD47/$b" ] && cmp -s "$f" "$CARD47/$b"; then :; else cp "$f" "$CARD47/$b"; fi
done
cp "$SRC" "$CARD47/GX9LDR.BIN"
echo "publish47: $CARD47  $(ls "$CARD47" | wc -l) files"
# the card contract: the CFG must still be navv46's 710 B original, byte for byte
echo "publish47: NOVAHOLD.CFG $(wc -c < "$CARD47/NOVAHOLD.CFG") B  md5 $(md5sum "$CARD47/NOVAHOLD.CFG" | cut -d' ' -f1)"
cmp -s "$CARD47/NOVAHOLD.CFG" "$CARD46/NOVAHOLD.CFG" || { echo "publish47: CFG DIFFERS from navv46" >&2; exit 1; }
cmp -s "$CARD47/GX9LDR.BIN" "$SRC" || { echo "publish47: the card's BIN is not this build" >&2; exit 1; }
echo "publish47: OK"
