#!/bin/sh
# publish68.sh -- navv68's two delivery artifacts, and nothing else.
#
#   1  out/GX9LDR_NAVV68.BIN              the sealed payload (the file the card carries)
#   2  %USERPROFILE%\Desktop\GX9卡-navv68-长按   five looks + slot 5 factory + the CFG
#
# The payload, CFG and how-to are always refreshed.  Existing NOVALU*.BIN / NOVALU.TXT are
# PRESERVED: the card's look set is a living deliverable (operators add/replace looks), so a
# re-publish must not clobber it.  Missing default slots are filled; slot 5 must stay absent (the
# factory position).  Slot 0 is whatever the card carries -- the current card's legend is
# NOVALU.TXT, not this script.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv68.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV68.BIN
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
LUTS=$NOVA/out/luts
CARD="$DESK/GX9卡-navv68-长按"
LOOKS="gold-200 portra-400 portra-800 ektar-100 velvia-50"

[ -f "$SRC" ] || { echo "publish68: no $SRC -- run build68.sh" >&2; exit 1; }
[ -f "$LUTS/gold-200/NOVALUT.BIN" ] || { echo "publish68: no look tree at $LUTS" >&2; exit 1; }
[ -f "cardconf/NOVAHOLD.CFG" ] || { echo "publish68: no cardconf/NOVAHOLD.CFG -- run mk_cfg68.py --write" >&2; exit 1; }

# 1. the flat artifact
cp "$SRC" "$OUTBIN"
echo "publish68: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# 2. the card
mkdir -p "$CARD"
cp "$SRC" "$CARD/GX9LDR.BIN"
[ -f "$CARD/NOVAHOLD.CFG" ] || cp "cardconf/NOVAHOLD.CFG" "$CARD/NOVAHOLD.CFG"
cp "cardconf/怎么用-长按.txt" "$CARD/怎么用-长按.txt"
[ -f "$CARD/NOVALU.TXT" ] || cp "cardconf/NOVALU.TXT" "$CARD/NOVALU.TXT"
LOOKSN=$(grep -E '^LOOKS=' "$CARD/NOVAHOLD.CFG" | tail -1 | cut -d= -f2 | tr -d ' \r')
case "$LOOKSN" in ''|*[!0-9]*) echo "publish68: card has no numeric LOOKS" >&2; exit 1;; esac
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
  [ -f "$f" ] || { echo "publish68: NOVALU$i.BIN missing" >&2; exit 1; }
  [ "$(wc -c < "$f")" -eq 2948 ] || { echo "publish68: NOVALU$i.BIN size" >&2; exit 1; }
  [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "publish68: NOVALU$i.BIN magic" >&2; exit 1; }
  i=$((i + 1))
done
cmp -s "$CARD/GX9LDR.BIN" "$SRC" || { echo "publish68: card BIN != build" >&2; exit 1; }
i=0
while [ "$i" -lt 5 ]; do
  f="$CARD/NOVALU$i.BIN"
  [ -f "$f" ] || { echo "publish68: NOVALU$i.BIN missing" >&2; exit 1; }
  [ "$(wc -c < "$f")" -eq 2948 ] || { echo "publish68: NOVALU$i.BIN size" >&2; exit 1; }
  [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "publish68: NOVALU$i.BIN magic" >&2; exit 1; }
  i=$((i + 1))
done
n=$(ls "$CARD" | wc -l)
echo "publish68: $CARD  $n files"
echo "  CFG: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
echo "  md5: $(md5sum "$CARD/GX9LDR.BIN" | cut -d' ' -f1) (GX9LDR.BIN)"
echo "publish68: OK"
