#!/usr/bin/env python3
"""mk_cfg68.py -- the navv68 delivery card's NOVAHOLD.CFG, from one template.

WHY A GENERATOR
  A card is the one artifact an operator cannot diff.  The generator makes two properties true by
  construction: every key this version reads is present, and every key starts inside the parser's
  512-byte window (the project has lost keys to that window twice).  --check re-derives the file
  and compares, so a hand edit is caught by the gate.

THE CARD, IN ONE LINE
  Twelve looks; boot on slot 0; a 600 ms Fn2 hold advances one slot; a short press does nothing.
  The card's LUTMODE=0 is the ONE live-view hook + relay shape the 2026-12-14 hardware proved.

usage:
  python -B mk_cfg68.py --write   write cardconf/NOVAHOLD.CFG
  python -B mk_cfg68.py --check   compare cardconf/NOVAHOLD.CFG with the template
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
    ("LOOKS", "6"),
    ("HOLDKEY", "fn2"),
    ("SELMIG", "0"),
]

HEAD = """\
# navv68 v2 长按换 look；LUTMODE=0 = 1 个取景钩子 + relay 写活 section（真机 2026-12-14）。
# 第 6 位（槽 5）没有 NOVALU5.BIN = 原厂；长按键默认 Fn2（HOLDKEY=fn2|afae|disp）。
"""

TAIL = """\
# 0=装钩子+relay+长按任务; 2=不做; 其它拒绝; LUTSEL0 开机槽; LUTHOLD ms; LUTCYCLE 1切/0计数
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
    return data


def main(argv: list) -> int:
    want = build()
    if "--write" in argv:
        CFG.parent.mkdir(parents=True, exist_ok=True)
        CFG.write_bytes(want)
        print("mk_cfg68: wrote %s (%d B, %d keys)" % (CFG, len(want), len(KEYS)))
        return 0
    if "--check" in argv:
        got = CFG.read_bytes() if CFG.is_file() else b""
        if got != want:
            print("mk_cfg68: %s differs from the template" % CFG)
            return 1
        print("mk_cfg68: %s matches (%d B)" % (CFG, len(want)))
        return 0
    print("usage: mk_cfg68.py --write | --check")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
