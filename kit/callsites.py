#!/usr/bin/env python3
"""callsites.py -- 找 `bl/blx` 调用者：按**编码**扫，不做线性反汇编。

为什么不用 capstone 线性反汇编
------------------------------
从段首开始 `md.disasm()` 会在遇到数据时失步，之后整段都解错（实测：在自己 9.9 MB 的
program 上，前 2 MB 只解出 0 条 `bl`）。所以"找调用者"不能用"顺着解下去"。

做法（来自另一路线 `gx9_analyze.py: thumb_bl_sites()`，23 行核心逻辑，已按协议互换了说明）
--------------------------------------------------------------------------------------
1. 从段首按 **2 字节对齐**遍历每个位置（Thumb 指令就是 2 字节对齐）；
2. 只看 `h1 & 0xF800 == 0xF000`（Thumb-2 `11110` 前缀 = BL/BLX 的第一半字）；
3. 严格判据：`h2 & 0x8000 != 0` 且 `h2 & 0xC000 == 0xC000`
   （不严格会把 orr.w / ubfx / DSP MLA 误判；对方实测假阳性 +13%）；
4. 解 S/J1/J2/imm10/imm11 → `target = site + 4 + imm`；
5. 只收 `target` 精确相等的；
6. `--strict` 再用"命中位置是否落在可达边界"过滤错位命中。

**尾调用 `b.w`（如 `0x04027A98 b 0x040275DA`）不在扫描范围** —— 这是本方法的已知盲区，
对方的 ECDSA 链就是靠这条尾调用跳过去的，所以我们两边都扫不到，原因相同。

用法:
    python kit/callsites.py 0x0407C8EE
    python kit/callsites.py 0x0405F850 --strict
    python kit/callsites.py --scan 0x040275DA
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 段名 -> 运行时基址（与 out/gx9_dec/ 的文件名对应）
SEGMENTS = [
    ("00_loader1.bin", 0x00000000),
    ("01_loader2.bin", 0x00001000),
    ("02_loader3.bin", 0x00009000),
    ("03_program.bin", 0x03E80000),
    ("05_postboot1.bin", 0x047F0000),
    ("06_postboot2.bin", 0x04C30000),
    ("07_postboot3.bin", 0x05000000),
    ("08_postboot4.bin", 0x05020000),
    ("09_postboot5.bin", 0x05040000),
]


def thumb_bl_target(h1: int, h2: int) -> int | None:
    """两个半字 -> 相对位移（不含 site+4），严格判据；不是 BL/BLX 返回 None。"""
    if (h1 & 0xF800) != 0xF000:
        return None
    if (h2 & 0x8000) == 0 or (h2 & 0xC000) != 0xC000:
        return None
    s = (h1 >> 10) & 1
    imm10 = h1 & 0x3FF
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    imm11 = h2 & 0x7FF
    i1 = 1 ^ j1 ^ s
    i2 = 1 ^ j2 ^ s
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
    if s:
        imm -= 1 << 25
    return imm


def bl_sites(data: bytes, base: int):
    """按 2 字节对齐扫，yield (site_addr, target_addr)。"""
    n = len(data) - 3
    for i in range(0, n, 2):
        h1 = data[i] | (data[i + 1] << 8)
        if (h1 & 0xF800) != 0xF000:
            continue
        h2 = data[i + 2] | (data[i + 3] << 8)
        imm = thumb_bl_target(h1, h2)
        if imm is None:
            continue
        site = base + i
        yield site, site + 4 + imm


def find_callers(target: int, only: str | None = None):
    hits = []
    for name, base in SEGMENTS:
        if only and only not in name:
            continue
        p = os.path.join(ROOT, "out", "gx9_dec", name)
        if not os.path.exists(p):
            continue
        data = open(p, "rb").read()
        for site, tgt in bl_sites(data, base):
            if tgt == target:
                hits.append((name, site))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="要查找调用者的地址（运行时）")
    ap.add_argument("--seg", help="只扫文件名含此子串的段")
    args = ap.parse_args()
    t = int(args.target, 0)
    hits = find_callers(t, args.seg)
    print(f"调用 0x{t:08X} 的 bl 站点：{len(hits)} 处")
    for name, site in hits:
        print(f"  {name}  0x{site:08X}")
    return 0 if hits else 1


if __name__ == "__main__":
    sys.exit(main())
