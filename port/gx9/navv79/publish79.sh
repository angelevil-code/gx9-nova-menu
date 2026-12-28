#!/bin/sh
# publish79.sh -- navv79's delivery artifacts, and nothing else.
#
#   1  out/GX9LDR_NAVV79.BIN              the sealed payload (the file a card carries)
#   2  %USERPROFILE%\Desktop\GX9卡-FILMX-v1   GX9LDR.BIN + FILMX.VER + NOVAHOLD.CFG updated
#
# WHY THE FILMX CARD AND NOT A NEW ONE
#   The product card is `GX9卡-FILMX-v1` (it carries the eleven look files and NOVALU.TXT).  A gate
#   release is a payload change only, so this script rewrites exactly the three files that describe
#   the payload and leaves NOVALU0..8.BIN / NOVALU.TXT untouched -- the pictures on the card must not
#   change by accident.  GX9_FILMX_CARD overrides the directory (for a fresh machine).
#
# WHAT IT ASSERTS (so a half-copied card cannot ship)
#   * out/GX9LDR_NAVV79.BIN and the card's GX9LDR.BIN are byte-identical to the build;
#   * the card's NOVAHOLD.CFG carries TOASTGATE=1 in its key block (keys must start in the first
#     511 B -- the window the project has lost keys to before) and every OTHER key is untouched;
#   * the nine look files are 2948 B "NVLUTBIN" and .VER names the payload's real size/sha256.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
NOVA=../../..
SRC=out/navv79.sealed.bin
OUTBIN=$NOVA/out/GX9LDR_NAVV79.BIN
DESK="${GX9_DESKTOP:-$HOME/Desktop}"
CARD="${GX9_FILMX_CARD:-$DESK/GX9卡-FILMX-v1}"
NLOOKS=11

[ -f "$SRC" ] || { echo "publish79: no $SRC -- run build79.sh" >&2; exit 1; }
[ -f "cardconf/NOVAHOLD.CFG" ] || { echo "publish79: no cardconf/NOVAHOLD.CFG -- run mk_cfg79.py --write" >&2; exit 1; }
[ -d "$CARD" ] || { echo "publish79: no card at $CARD (set GX9_FILMX_CARD)" >&2; exit 1; }

# ---- 1. the flat artifact -------------------------------------------------------------------
cp "$SRC" "$OUTBIN"
echo "publish79: $OUTBIN  $(wc -c < "$OUTBIN") B  sha256 $(sha256sum "$OUTBIN" | cut -d' ' -f1)"

# ---- 2. the card: payload, version stamp, and the ONE new key -------------------------------
cp "$SRC" "$CARD/GX9LDR.BIN"
python -B - "$CARD" "$SRC" "$NLOOKS" <<'PY'
import hashlib, sys
from pathlib import Path

card = Path(sys.argv[1]); src = Path(sys.argv[2]); nlooks = int(sys.argv[3])
data = src.read_bytes()
sha = hashlib.sha256(data).hexdigest()

# FILMX.VER: the operator's "is this our file" page.  One payload line; the gate is stated so a
# reader of the card knows the name is a live-view thing now.
(card / "FILMX.VER").write_text(
    "FILMX 1.0\n"
    "build   2026-12-28\n"
    "payload navv79  %d B  sha256 %s\n"
    "site    0x0403F31E   (one hook, 12 firmware bytes)\n"
    "looks   11 + OFF (E100 slot 9, C800T slot 10; long-press Fn2 cycles)\n"
    "gate    TOASTGATE=1: the name is drawn only while 0x05EC0B4C reads 0x1001 (live view);\n"
    "        leaving the live view erases the rectangle once.  TOASTGATE=0 = always draw.\n"
    "engine  spectral_film_lut (MIT) + character layer; community: Leica/Ricoh (MIT + Commons Clause)\n"
    "made by gx9-nova-menu\n" % (len(data), sha[:16]),
    encoding="utf-8", newline="\n")

# NOVAHOLD.CFG: add TOASTGATE=1 to the KEY BLOCK if it is absent; every other line stays as the
# operator left it (the card's TOASTBG=0, LOOKS=12, ... are a living deliverable).
cfg = card / "NOVAHOLD.CFG"
text = cfg.read_text(encoding="utf-8")
lines = text.splitlines()
key_end = 0
for i, ln in enumerate(lines):
    s = ln.strip()
    if s and not s.startswith("#") and "=" in s:
        key_end = i + 1
have = any(ln.strip().upper().startswith("TOASTGATE=") for ln in lines)
# the card's header comment is the operator's one-line manual: keep it true for THIS payload
old_head = "# FILMX v1（navv78）：长按 fn2 换 look，名字只在取景态显示（进菜单/回放自动擦掉）；LUTMODE=0 = 1 个钩子 + relay。"
new_head = "# FILMX v1（navv79）：长按 fn2 换 look（11 支 + 原厂 OFF；槽 9 E100 / 槽 10 C800T），名字只在取景态显示；LUTMODE=0 = 1 个钩子 + relay。"
if old_head in text:
    text = text.replace(old_head, new_head)
    cfg.write_text(text, encoding="utf-8", newline="\n")
    print("publish79: card CFG header comment now describes navv79")
if not have:
    lines.insert(key_end, "TOASTGATE=1")
    # one comment line next to the key block, so the escape hatch is discoverable on the card
    lines.insert(key_end + 1, "# TOASTGATE=1 名字只在取景态显示（默认）；0 = 一直画（看不到名字就改 0）")
    text = "\n".join(lines) + "\n"
    cfg.write_text(text, encoding="utf-8", newline="\n")
    print("publish79: card CFG gained TOASTGATE=1 (after key `%s`)"
          % lines[key_end - 1].split("=")[0])

# invariants: the new key starts inside the 511-byte window; the key is unique
raw = cfg.read_bytes()
at = raw.find(b"TOASTGATE=")
assert 0 <= at <= 511, "TOASTGATE starts at %d (511-byte window)" % at
code = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
assert sum(1 for ln in code if ln.split("=", 1)[0].strip().upper() == "TOASTGATE") == 1

# the eleven look files are the product's, not ours to touch
for i in range(nlooks):
    f = card / ("NOVALU%d.BIN" % i)
    assert f.is_file(), "missing %s" % f
    b = f.read_bytes()
    assert len(b) == 2948 and b[:8] == b"NVLUTBIN", "%s is not a look file" % f.name
assert (card / "NOVALU.TXT").is_file(), "NOVALU.TXT missing"
assert not (card / ("NOVALU%d.BIN" % nlooks)).exists(), "slot %d must stay FACTORY" % nlooks
assert (card / "GX9LDR.BIN").read_bytes() == data, "card GX9LDR.BIN != build"
print("publish79: card CFG TOASTGATE at byte %d, %d keys, %d looks" % (at, len(code), nlooks))
PY

# ---- 3. summary ------------------------------------------------------------------------------
n=$(ls "$CARD" | wc -l)
echo "publish79: $CARD  $n files"
echo "  FILMX.VER: $(grep '^payload' "$CARD/FILMX.VER")"
echo "  CFG keys: $(grep -v '^#' "$CARD/NOVAHOLD.CFG" | grep . | tr '\n' ' ')"
echo "  md5: $(md5sum "$CARD/GX9LDR.BIN" | cut -d' ' -f1) (GX9LDR.BIN)"
cmp -s "$CARD/GX9LDR.BIN" "$SRC" || { echo "publish79: card BIN != build" >&2; exit 1; }
echo "publish79: OK"
