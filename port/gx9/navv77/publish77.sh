#!/bin/sh
# publish77.sh -- navv77's two delivery artifacts, and nothing else.
#
#   1  out/GX9LDR_NAVV77.BIN                    the sealed payload (the file the card carries)
#   2  %USERPROFILE%\Desktop\GX9卡-navv77-名字  six looks + slot 6 factory + the CFG + the names
#
# The payload, CFG, legend and how-to are always refreshed.  Existing NOVALU*.BIN on the navv77 card
# are PRESERVED: the card's look set is a living deliverable, so a re-publish must not clobber it.
# A NEW navv77 card is seeded from the CURRENT navv72 card (the six looks the product ships with,
# named by NOVALU.TXT) -- never from a different look tree, so the pictures do not change by
# accident.  Override the source with GX9_PREV_CARD=<dir>.
#
# navv77 adds NO new FILE to the card: the seven names are compiled into the payload, and the five
# new keys (TOAST/TOASTMS/TOASTFONT/TOASTPOS/TOASTEVERY) live in the same NOVAHOLD.CFG.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv77.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV77.BIN
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
CARD="$DESK/GX9卡-navv77-大字"
PREV="${GX9_PREV_CARD:-$DESK/GX9卡-navv77-大字}"
FACT=6

[ -f "$SRC" ] || { echo "publish77: no $SRC -- run build75.sh" >&2; exit 1; }
[ -f "cardconf/NOVAHOLD.CFG" ] || { echo "publish77: no cardconf/NOVAHOLD.CFG -- run mk_cfg75.py --write" >&2; exit 1; }
[ -f "cardconf/NOVALU.TXT" ] || { echo "publish77: no cardconf/NOVALU.TXT" >&2; exit 1; }
[ -f "cardconf/怎么用-名字.txt" ] || { echo "publish77: no cardconf/怎么用-名字.txt" >&2; exit 1; }
[ -f "cardconf/GX9FS.VER" ] || { echo "publish77: no cardconf/GX9FS.VER" >&2; exit 1; }

# 1. the flat artifact
cp "$SRC" "$OUTBIN"
echo "publish77: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# 2. the card
mkdir -p "$CARD"
cp "$SRC" "$CARD/GX9LDR.BIN"
cp "cardconf/NOVAHOLD.CFG" "$CARD/NOVAHOLD.CFG"
cp "cardconf/NOVALU.TXT" "$CARD/NOVALU.TXT"
cp "cardconf/怎么用-名字.txt" "$CARD/怎么用-名字.txt"

# seed the six looks only when this card has none yet
if [ ! -f "$CARD/NOVALU0.BIN" ]; then
  [ -d "$PREV" ] || {
    echo "publish77: no looks yet and no previous card at $PREV" >&2
    echo "publish77: set GX9_PREV_CARD to the folder that has NOVALU0..5.BIN" >&2
    exit 1
  }
  echo "publish77: seeding looks from $PREV"
  i=0
  while [ "$i" -lt "$FACT" ]; do
    f="$PREV/NOVALU$i.BIN"
    [ -f "$f" ] || { echo "publish77: $f missing" >&2; exit 1; }
    cp "$f" "$CARD/NOVALU$i.BIN"
    i=$((i + 1))
  done
fi

# the card's own invariants: six looks, slot 6 absent, every file valid
i=0
while [ "$i" -lt "$FACT" ]; do
  f="$CARD/NOVALU$i.BIN"
  [ -f "$f" ] || { echo "publish77: NOVALU$i.BIN missing" >&2; exit 1; }
  [ "$(wc -c < "$f")" -eq 2948 ] || { echo "publish77: NOVALU$i.BIN size" >&2; exit 1; }
  [ "$(head -c 8 "$f")" = "NVLUTBIN" ] || { echo "publish77: NOVALU$i.BIN magic" >&2; exit 1; }
  i=$((i + 1))
done
[ ! -f "$CARD/NOVALU$FACT.BIN" ] || {
  echo "publish77: NOVALU$FACT.BIN exists -- slot $FACT must stay FACTORY (delete it)" >&2; exit 1; }
LOOKSN=$(grep -E '^LOOKS=' "$CARD/NOVAHOLD.CFG" | tail -1 | cut -d= -f2 | tr -d ' \r')
[ "$LOOKSN" = "7" ] || { echo "publish77: card LOOKS=$LOOKSN, want 7" >&2; exit 1; }
cmp -s "$CARD/GX9LDR.BIN" "$SRC" || { echo "publish77: card BIN != build" >&2; exit 1; }
cp "cardconf/GX9FS.VER" "$CARD/GX9FS.VER"

n=$(ls "$CARD" | wc -l)
echo "publish77: $CARD  $n files"
echo "  CFG: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
echo "  looks: $(i=0; while [ $i -lt $FACT ]; do printf 'NOVALU%s=%s ' "$i" \
        "$(sha256sum "$CARD/NOVALU$i.BIN" | cut -c1-12)"; i=$((i+1)); done)"
echo "  md5: $(md5sum "$CARD/GX9LDR.BIN" | cut -d' ' -f1) (GX9LDR.BIN)"
echo "publish77: OK"
