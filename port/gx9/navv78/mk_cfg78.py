#!/usr/bin/env python3
"""mk_cfg78.py -- the navv78 delivery card's NOVAHOLD.CFG, from one template.

WHY A GENERATOR
  A card is the one artifact an operator cannot diff.  The generator makes two properties true by
  construction: every key this version reads is present, and every key starts inside the parser's
  512-byte window (the project has lost keys to that window twice).  --check re-derives the file
  and compares, so a hand edit is caught by the gate.

THE CARD, IN ONE LINE
  Seven slots: six looks + the factory slot; boot on slot 0; a 600 ms Fn2 hold advances one slot
  and shows that slot's NAME at the top centre.  navv78 draws it ONLY in the live view.
  the next switch; the factory slot shows OFF.  LUTMODE=0 is the ONE live-view hook + relay shape
  the 2026-12-14 hardware proved; the plate adds no second site and no new file.

THE NAVV75 KEYS
  TOAST=1|2|3      1 = show for TOASTMS after the FINGER COMES UP; 2 = ALWAYS (default); 3 = off
  TOASTMS=8000     the mode-1 window; ignored by modes 2 and 3
  TOASTFONT=5x7    the face: 5x7 (default) or 3x5 (much smaller)
  TOASTPOS=1|2|3   1 = top centre (default), 2 = bottom right, 3 = bottom left
  TOASTEVERY=1|2   1 = paint every exchange, 2 = every second one (half the bus traffic)
  TOASTSCALE=1|2   1 = the 5x7 face as-is (49x9 plate), 2 = 2x2 blocks (97x16, the default)
  TOASTBG=0|1|2    1 = solid plate (the look the camera proved); 0 = glyphs + outline with an
                   alpha=0 background (erases IF the display plane blends); 2 = dark plate at
                   alpha 0x60 (a translucent layer, or a dark grey plate if it does not blend)
  TOASTGATE=1|0    1 (default) = the plate lives in the LIVE VIEW only: draw while the firmware's
                   UI-screen cell reads 0x1001, erase the rectangle ONCE when it leaves.  0 = the
                   navv77 behaviour (draw on every exchange, never erase) -- the escape hatch if a
                   camera turns out not to report 0x1001 in its live view.

usage:
  python -B mk_cfg78.py --write   write cardconf/NOVAHOLD.CFG
  python -B mk_cfg78.py --check   compare cardconf/NOVAHOLD.CFG with the template
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = HERE / "cardconf" / "NOVAHOLD.CFG"
LIMIT = 511

KEYS = [
    ("LUTMODE", "0"),
    ("LUTSEL0", "0"),
    ("LUTSEL", "0"),
    ("LUTHOLD", "600"),
    ("LUTCYCLE", "1"),
    ("LOOKS", "7"),
    ("HOLDKEY", "fn2"),
    ("SELMIG", "0"),
    ("TOAST", "2"),
    ("TOASTMS", "8000"),
    ("TOASTFONT", "5x7"),
    ("TOASTPOS", "1"),
    ("TOASTEVERY", "1"),
    ("TOASTSCALE", "2"),
    ("TOASTBG", "1"),
    ("TOASTGATE", "1"),
]

HEAD = """\
# navv78：长按 fn2 换 look，名字【只在取景态】显示（进菜单/回放自动擦掉）；LUTMODE=0 = 1 个钩子 + relay。
# 槽 6 无 NOVALU6.BIN = 原厂；HOLDKEY=fn2|afae|disp。名字编在载荷里，不加站点、不加文件。
"""
TAIL = """\
# TOASTGATE=1 只在取景态画（默认；进菜单/回放擦掉）/0 一直画（万一看不到名字，改成 0）
# TOAST=2 常驻（默认）/1 松手后显示 TOASTMS/3 关；TOASTFONT=5x7|3x5；
# TOASTPOS=1 顶部中间（默认）/2 右下/3 左下；TOASTEVERY=1 每帧画/2 隔帧画；
# TOASTSCALE=2 双倍字（默认）；TOASTBG=1 实心黑牌（默认）/0 只有字+描边/2 浅底
# 0=钩子+relay+任务; 2=不做; LUTSEL0 开机槽; LUTHOLD ms; LUTCYCLE 1切/0计数
"""


def cfg_text() -> str:
    lines = ["%s=%s" % (k, v) for k, v in KEYS]
    lines += [""]
    lines += HEAD.rstrip("\n").splitlines()
    lines += TAIL.rstrip("\n").splitlines()
    return "\n".join(lines) + "\n"


def build() -> bytes:
    text = cfg_text()
    data = text.encode("utf-8")
    for k, _v in KEYS:
        at = data.find(("%s=" % k).encode())
        assert 0 <= at <= LIMIT, "%s starts at %d (limit %d)" % (k, at, LIMIT)
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    for k, _v in KEYS:
        n = sum(1 for ln in code if ln.split("=", 1)[0].strip().upper() == k)
        assert n == 1, "%s appears %d times in the key block" % (k, n)
    # the payload's cfg_read() accepts up to 2047 B (a file that FILLS its 2048 B buffer is
    # treated as clipped); the keys must still start in the first 512 B, which is the window the
    # project's older readers used and the one the rule is named after.
    assert len(data) <= 1023, "CFG grew to %d B" % len(data)
    return data


def main(argv: list) -> int:
    want = build()
    if "--write" in argv:
        CFG.parent.mkdir(parents=True, exist_ok=True)
        CFG.write_bytes(want)
        print("mk_cfg78: wrote %s (%d B, %d keys)" % (CFG, len(want), len(KEYS)))
        return 0
    if "--check" in argv:
        got = CFG.read_bytes() if CFG.is_file() else b""
        if got != want:
            print("mk_cfg78: %s differs from the template" % CFG)
            return 1
        print("mk_cfg78: %s matches (%d B)" % (CFG, len(want)))
        return 0
    print("usage: mk_cfg78.py --write | --check")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
