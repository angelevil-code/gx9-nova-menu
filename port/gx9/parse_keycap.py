#!/usr/bin/env python3
"""parse_keycap.py -- 把按键捕获日志的 `ks=` 序列解成「按了哪个键 → 哪一位」。

日志来自诊断载荷（HOOKDRAW.CFG 里 `KEYADDR=0x062191A8 DRAW=0`）：
每次 `0x062191A8` 变化记一个 u32，最多 16 条，`keyev` 是变化总数。

一次按键会产生**两个**变化（按下：0→位；松开：位→0），所以按下值 = 非零且与上一个不同.

用法:
    python port/gx9/parse_keycap.py HOOKDRAW.LOG
    python port/gx9/parse_keycap.py HOOKDRAW.LOG --json
"""
from __future__ import annotations

import json
import re
import sys

# 已实测/推断的键位（来源：9 份 RAM dump + 固件键谓词 0x041B5DE6 的 0x508 掩码）
KNOWN = {
    0x008: "↑ UP（实测）",
    0x010: "↓ DOWN（实测）",
    0x400: "AF/AE LOCK（实测）",
    0x100: "PLAYBACK（固件掩码推断）",
    0x1000: "MENU/SET（实测）",
    0x40: "← LEFT（推断，本次待定）",
    0x20: "→ RIGHT（推断，本次待定）",
    0x80: "Fn2（推断，本次待定）",
}


def parse_log(path: str) -> dict:
    txt = open(path, "rb").read().decode("latin1", "replace")
    def field(name: str) -> str:
        m = re.search(rf"\b{name}=([^\s]+)", txt)
        return m.group(1) if m else ""
    keyaddr = field("keyaddr")
    keyev = field("keyev")
    ks_raw = field("ks")
    vals = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]+)", ks_raw)]
    verdict = field("verdict")
    frames = field("frames")
    return {"keyaddr": keyaddr, "keyev": int(keyev) if keyev.isdigit() else None,
            "ks": vals, "verdict": verdict, "frames": frames}


def decode(vals: list[int]) -> list[dict]:
    out, prev = [], 0
    for i, v in enumerate(vals):
        pressed = v & ~prev          # 新按下的位
        released = prev & ~v         # 松开的位
        out.append({
            "i": i + 1, "raw": v, "pressed": pressed, "released": released,
            "pressed_names": [KNOWN.get(b, f"未知 0x{b:X}") for b in _bits(pressed)],
            "released_names": [KNOWN.get(b, f"未知 0x{b:X}") for b in _bits(released)],
        })
        prev = v
    return out


def _bits(v: int):
    b = 0
    while v:
        if v & 1:
            yield 1 << b
        v >>= 1
        b += 1


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    if not args:
        print(__doc__)
        return 2
    d = parse_log(args[0])
    if as_json:
        print(json.dumps({**d, "decoded": decode(d["ks"])}, ensure_ascii=False, indent=1))
        return 0

    print(f"  文件: {args[0]}")
    print(f"  verdict={d['verdict'] or '?'}  frames={d['frames'] or '?'}  keyaddr={d['keyaddr'] or '?'}")
    print(f"  变化次数 keyev={d['keyev']}  记录到 {len(d['ks'])} 条\n")
    if not d["ks"]:
        print("  ⚠ 一条变化都没记到 —— 可能载荷还没跑起来就退出了，或按得太早/太晚。")
        return 1

    print("  #   原始值        按下          松开          说明")
    print("  --- ------------  ------------  ------------  ----------------------------------")
    for r in decode(d["ks"]):
        p = ",".join(r["pressed_names"]) or "-"
        q = ",".join(r["released_names"]) or "-"
        print(f"  {r['i']:<3} 0x{r['raw']:08X}  0x{r['pressed']:08X}  0x{r['released']:08X}  {p}")

    # 汇总：出现过的非零位
    union = 0
    for v in d["ks"]:
        union |= v
    print(f"\n  出现过的所有位: 0x{union:04X}")
    for b in _bits(union):
        print(f"    0x{b:<6X} {KNOWN.get(b, '未知（需要更多信息）')}")
    if d["keyev"] and d["keyev"] > len(d["ks"]):
        print(f"\n  ⚠ keyev={d['keyev']} 超过存储上限 16，后面 {d['keyev']-len(d['ks'])} 次变化没存下来（重飞时少按几个键）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
