#!/usr/bin/env python3
"""collect_dump.py -- 把卡上的 GX9RAM.BIN 归档成 out/ramdump/<label>.BIN 并校验块数。

    python port/gx9/collect_dump.py --card H:/ --label A1-liveview

只读卡、只写 out/ramdump/，不动卡上任何东西。
"""
import argparse, hashlib, os, shutil, struct, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--src", default="GX9RAM.BIN")
    a = ap.parse_args()
    card = a.card.replace("\\", "/").rstrip("/")
    src = os.path.join(card, a.src)
    if not os.path.isfile(src):
        print(f"[FAIL] 卡上没有 {a.src}：{src}")
        return 2
    data = open(src, "rb").read()
    # 格式：0 = magic "GXRM"，+0x04 = ver，+0x08 = count，+0x0C = crc
    n = struct.unpack_from("<I", data, 8)[0] if len(data) >= 12 else 0
    dst_dir = os.path.join(ROOT, "out", "ramdump")
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, f"{a.label}.BIN")
    shutil.copy2(src, dst)
    h = hashlib.sha256(data).hexdigest()
    print(f"  {len(data):,} B  块数={n}  sha256={h[:16]}")
    print(f"  归档 -> out/ramdump/{a.label}.BIN")
    # 与已知基线比较（同一个 dump 在别的状态下只应有少量差异）
    base = os.path.join(dst_dir, "GX9RAM_full.BIN")
    if os.path.isfile(base) and os.path.abspath(base) != os.path.abspath(dst):
        b = open(base, "rb").read()
        if len(b) == len(data):
            diff = sum(1 for x, y in zip(b, data) if x != y)
            print(f"  与 GX9RAM_full.BIN 相比：{diff:,} 字节不同（{diff / len(data) * 100:.3f}%）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
