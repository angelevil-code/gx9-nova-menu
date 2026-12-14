#!/bin/sh
# publish74.sh -- navv74's two delivery artifacts, and nothing else.
#
#   1  out/GX9LDR_NAVV74.BIN              the sealed payload (the file the card carries)
#   2  %USERPROFILE%\Desktop\GX9卡-navv74-无任务   five looks + slot 5 factory + the CFG
#
# The payload, CFG and how-to are always refreshed.  Existing NOVALU*.BIN / NOVALU.TXT are
# PRESERVED: the card's look set is a living deliverable (operators add/replace looks), so a
# re-publish must not clobber it.  Missing default slots are filled; the last slot must stay absent
# (the factory position).  Slot 0 is whatever the card carries -- the card's legend is NOVALU.TXT.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv74.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV74.BIN
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
LUTS=$NOVA/out/luts
CARD="$DESK/GX9卡-navv74-无任务"
LOOKS="gold-200 portra-400 portra-800 ektar-100 velvia-50"

[ -f "$SRC" ] || { echo "publish74: no $SRC -- run build74.sh" >&2; exit 1; }
[ -f "$LUTS/gold-200/NOVALUT.BIN" ] || { echo "publish74: no look tree at $LUTS" >&2; exit 1; }
[ -f "cardconf/NOVAHOLD.CFG" ] || { echo "publish74: no cardconf/NOVAHOLD.CFG -- run mk_cfg74.py --write" >&2; exit 1; }

# 1. the flat artifact
cp "$SRC" "$OUTBIN"
echo "publish74: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# 2. the card
mkdir -p "$CARD"
cp "$SRC" "$CARD/GX9LDR.BIN"
cp "cardconf/NOVAHOLD.CFG" "$CARD/NOVAHOLD.CFG"
cp "cardconf/怎么用-长按.txt" "$CARD/怎么用-长按.txt"
[ -f "$CARD/NOVALU.TXT" ] || cp "cardconf/NOVALU.TXT" "$CARD/NOVALU.TXT"
LOOKSN=$(grep -E '^LOOKS=' "$CARD/NOVAHOLD.CFG" | tail -1 | cut -d= -f2 | tr -d ' \r')
case "$LOOKSN" in ''|*[!0-9]*) echo "publish74: card has no numeric LOOKS" >&2; exit 1;; esac
FACT=$((LOOKSN - 1))
i=0
for look in $LOOKS; do
  [ "$i" -ge "$FACT" ] && break
  [ -f "$CARD/NOVALU$i.BIN" ] || cp "$LUTS/$look/NOVALUT.BIN" "$CARD/NOVALU$i.BIN"
  i=$((i + 1))
done
i=0
while [ "$i" -lt "$FACT" ]; do
  f="$CARD/NOVALU$i.BIN"
  [ -f "$f" ] || { echo "publish74: NOVALU$i.BIN missing" >&2; exit 1; }
  [ "$(wc -c < "$f")" -eq 2948 ] || { echo "publish74: NOVALU$i.BIN size" >&2; exit 1; }
  [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "publish74: NOVALU$i.BIN magic" >&2; exit 1; }
  i=$((i + 1))
done
[ ! -f "$CARD/NOVALU$FACT.BIN" ] || { echo "publish74: slot $FACT must stay the factory slot" >&2; exit 1; }
cmp -s "$CARD/GX9LDR.BIN" "$SRC" || { echo "publish74: card BIN != build" >&2; exit 1; }
n=$(ls "$CARD" | wc -l)
echo "publish74: $CARD  $n files"
echo "  CFG: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
echo "  md5: $(md5sum "$CARD/GX9LDR.BIN" | cut -d' ' -f1) (GX9LDR.BIN)"
echo "publish74: OK"
