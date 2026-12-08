#!/usr/bin/env python3
"""crosscheck_addrs.py -- 拿别人的地址表来验我们自己的地图。

为什么需要
----------
我们的 GX9 地图是 334/917（M2），每条带 channel 与 confidence。置信度再高也是自己证的，
最便宜的证伪方式是**别人独立得出的地址**：只要有一条对不上，就说明我们某条映射是错的。

输入可以很乱（对方给什么就用什么），脚本自己判断：
    - 一行两个地址      → 当成 (GX80 侧, GX9 侧) 配对
    - 一行一个地址      → 当成 GX9 侧地址（只查"我们地图里有没有这个目标"）
    - 带名字/注释        → 只取十六进制数字，名字原样保留进报告
    - 服务地址（>0x80000000）→ 自动减 0x80000000 转运行时地址

用法:
    python port/gx9/crosscheck_addrs.py --their-table theirs.txt
    python port/gx9/crosscheck_addrs.py --their-table theirs.txt --map out/gx9_port/gx9_addrmap_final.tsv
    python port/gx9/crosscheck_addrs.py --their-table theirs.txt --json out/crosscheck.json

退出码: 0 = 没有冲突；1 = 至少一条冲突（我们的地图需要复核）；2 = 输入读不了
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAP = ROOT / "out" / "gx9_port" / "gx9_addrmap_final.tsv"

HEX = re.compile(r"0x[0-9a-fA-F]{4,8}\b|\b[0-9a-fA-F]{8}\b")


def to_runtime(v: int) -> int:
    """服务地址 = 运行时 | 0x80000000；0x84622BAA -> 0x04622BAA。"""
    return v & 0x7FFFFFFF if v > 0x80000000 else v


def parse_their_table(path: Path):
    """-> [(gx80_or_None, gx9, raw_line)] ；无法判断方向的记为 None。"""
    out = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        addrs = [int(m, 16) if m.lower().startswith("0x") else int(m, 16) for m in HEX.findall(line)]
        if not addrs:
            continue
        if len(addrs) >= 2:
            a, b = to_runtime(addrs[0]), to_runtime(addrs[1])
            out.append((a, b, f"{lineno}: {line}"))
        else:
            out.append((None, to_runtime(addrs[0]), f"{lineno}: {line}"))
    return out


def load_map(path: Path):
    rows = list(csv.DictReader(path.open(encoding="utf-8"), delimiter="\t"))
    by_v12 = {}
    by_gx9 = {}
    for r in rows:
        try:
            v12 = int(r["v12"], 16)
            gx9 = int(r["gx9"], 16)
        except (KeyError, ValueError):
            continue
        by_v12.setdefault(v12, []).append(r)
        if gx9:
            by_gx9.setdefault(gx9, []).append(r)
    return rows, by_v12, by_gx9


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--their-table", required=True)
    ap.add_argument("--map", default=str(DEFAULT_MAP))
    ap.add_argument("--json", help="把结果写成 JSON（给别的脚本用）")
    a = ap.parse_args()

    tp, mp = Path(a.their_table), Path(a.map)
    if not tp.exists():
        print(f"读不到 {tp}", file=sys.stderr)
        return 2
    if not mp.exists():
        print(f"读不到 {mp}", file=sys.stderr)
        return 2

    theirs = parse_their_table(tp)
    rows, by_v12, by_gx9 = load_map(mp)
    print(f"他们的表: {len(theirs)} 行   我们的地图: {len(rows)} 行 ({mp.name})\n")

    agree, conflict, unknown, gx9only = [], [], [], []
    for g80, g9, raw in theirs:
        if g80 is not None:
            mine = by_v12.get(g80, [])
            if not mine:
                unknown.append((g80, g9, raw, "我们地图里没有这个 GX80 地址"))
                continue
            hit = [r for r in mine if int(r["gx9"], 16) == g9]
            if hit:
                agree.append((g80, g9, hit[0]["class"], raw))
            else:
                ours = ", ".join(f"{r['gx9']}({r['class']})" for r in mine[:3])
                conflict.append((g80, g9, ours, raw))
        else:
            mine = by_gx9.get(g9, [])
            if mine:
                gx9only.append((g9, mine[0]["class"], mine[0]["v12"], raw))
            else:
                unknown.append((None, g9, raw, "我们地图里没有这个目标"))

    def show(title, items, fmt):
        print(f"== {title}: {len(items)}")
        for it in items[:20]:
            print("   " + fmt(it))
        if len(items) > 20:
            print(f"   … 还有 {len(items)-20} 条")
        print()

    show("一致", agree, lambda t: f"GX80 {t[0]:#010x} -> GX9 {t[1]:#010x}  [{t[2]}]")
    show("**冲突（我们的可能是错的）**", conflict,
         lambda t: f"GX80 {t[0]:#010x}: 他们说 {t[1]:#010x}，我们 {t[2]}")
    show("他们给了 GX9 地址、我们地图里有", gx9only,
         lambda t: f"GX9 {t[0]:#010x}  [{t[1]}]  我们的 GX80 来源 {t[2]}")
    show("无法比对", unknown, lambda t: f"{t[3]}  ({t[2]})")

    print(f"结论: 一致 {len(agree)} / 冲突 {len(conflict)} / 仅 GX9 {len(gx9only)} / 无法比对 {len(unknown)}")
    if conflict:
        print("\n**有冲突 → 先复核我们地图的这几条，再决定谁对。**")
        print("复核顺序建议：① 看 channels 里最弱的那一路 ② 反汇编两侧函数体逐条比 ③ 若他们有字节级证据，以证据强的为准")

    if a.json:
        Path(a.json).write_text(json.dumps({
            "agree": [[hex(x[0]), hex(x[1]), x[2]] for x in agree],
            "conflict": [[hex(x[0]), hex(x[1]), x[2]] for x in conflict],
            "gx9_only": [[hex(x[0]), x[1], x[2]] for x in gx9only],
            "unknown": [[hex(x[0]) if x[0] else None, hex(x[1]), x[3]] for x in unknown],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nJSON -> {a.json}")

    return 1 if conflict else 0


if __name__ == "__main__":
    sys.exit(main())
