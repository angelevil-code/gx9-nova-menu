#!/usr/bin/env python3
"""rampeek.py -- 读 GX9RAM*.BIN（多块 RAM dump）里的任意地址，并比较两个 dump 的差异。

    python port/gx9/rampeek.py out/ramdump/A1-liveview.BIN --at 0x05ec2c78 --at 0x05ec2c80
    python port/gx9/rampeek.py out/ramdump/A1-liveview.BIN --diff out/ramdump/B1-4x3.BIN --top 20

文件格式（由 out/sweep/t109_ram_dump_check.py 确认，载荷 out/GX9LDR_RAM2.BIN 写出）：

    16 B 文件头:  magic "GXRM" | u32 ver | u32 count | u32 crc
    然后按块交错: [u32 addr][u32 len][len 字节数据] × count
"""
import argparse
import struct
import sys


def load(path):
    d = open(path, "rb").read()
    if d[:4] != b"GXRM":
        sys.exit(f"{path}: 不是 GXRM dump（头 {d[:4]!r}）")
    ver, cnt, _crc = struct.unpack_from("<III", d, 4)
    off, blocks = 16, []
    for _ in range(cnt):
        a, l = struct.unpack_from("<II", d, off)
        off += 8
        blocks.append((a, l, off))          # 只记偏移，不复制
        off += l
    if off != len(d):
        print(f"  警告: 解析到 {off:,} B，文件 {len(d):,} B", file=sys.stderr)
    return d, blocks


def find(blocks, addr):
    for a, l, off in blocks:
        if a <= addr < a + l:
            return off + (addr - a)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--at", action="append", default=[], help="地址，如 0x05ec2c78")
    ap.add_argument("--len", type=int, default=4, help="每个地址读多少字节（默认 4）")
    ap.add_argument("--diff", help="与另一个 dump 比较")
    ap.add_argument("--top", type=int, default=20, help="--diff 时列前 N 个不同的块")
    a = ap.parse_args()

    d, blocks = load(a.dump)
    print(f"{a.dump}: {len(d):,} B, {len(blocks)} 块, 覆盖 {sum(l for _, l, _ in blocks):,} B")
    for x in a.at:
        addr = int(x, 0)
        p = find(blocks, addr)
        if p is None:
            print(f"  0x{addr:08X}: 不在任何块内")
            continue
        raw = d[p:p + a.len]
        print(f"  0x{addr:08X}: {raw.hex(' ')}  (u32 = 0x{struct.unpack_from('<I', d, p)[0]:08X})")

    if a.diff:
        d2, blocks2 = load(a.diff)
        print(f"\n比较: {a.dump}  vs  {a.diff}")
        rows = []
        for (a1, l1, o1) in blocks:
            p2 = find(blocks2, a1)
            if p2 is None:
                continue
            n = min(l1, len(d2) - p2)
            diff = sum(1 for i in range(n) if d[o1 + i] != d2[p2 + i])
            rows.append((diff, a1, l1, n))
        rows.sort(reverse=True)
        print(f"  {'块基址':>12} {'长度':>10} {'不同字节':>10} {'占比':>8}")
        for diff, base, l, n in rows[:a.top]:
            print(f"  0x{base:08X} {l:>10,} {diff:>10,} {diff / n * 100:>7.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
