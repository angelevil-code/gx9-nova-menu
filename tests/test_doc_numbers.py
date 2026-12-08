#!/usr/bin/env python3
"""test_doc_numbers.py -- 文档里引用的产物大小/哈希，必须与磁盘上真实文件一致。

为什么需要
----------
这个项目靠文档交接：`reports/HANDOVER-2026-12-08.md` 里写着每个载荷的字节数和 sha256 前缀，
而 `CURRENT.md` 顶部横幅写着当前状态。载荷重建过（v2 → v3、语言包 36,928 → 37,512）之后，
文档很容易停在旧值 —— 下一个人照着旧哈希找文件就会白费时间，或者更糟：以为某个包是验证过的那一版。

所以这里把"文档说的"和"磁盘上的"直接比：不一致就 FAIL。

检查范围（只查**当前产物**，历史表格里的旧值不管）：
    out/GX9LDR_NOVAHOLD_ZH.BIN      196,404 B  7a5a43b3
    out/GX9LDR_NOVANAV.BIN          197,940 B  d036d527
    out/GX9LDR_NOVANAV_EDIT.BIN     199,236 B  104b0b9a
    out/GX9LDR_NAVV2.BIN            201,172 B  32310fd3
    out/GX9LDR_NAVV3.BIN            204,448 B  d8b45b77
    out/cjk/NOVALANG.BIN             37,512 B  d609bf95

用法: python tests/test_doc_numbers.py
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ARTIFACTS = [
    ("GX9LDR_NOVAHOLD_ZH.BIN", "out/GX9LDR_NOVAHOLD_ZH.BIN"),
    ("GX9LDR_NOVANAV.BIN", "out/GX9LDR_NOVANAV.BIN"),
    ("GX9LDR_NOVANAV_EDIT.BIN", "out/GX9LDR_NOVANAV_EDIT.BIN"),
    ("GX9LDR_NAVV2.BIN", "out/GX9LDR_NAVV2.BIN"),
    ("GX9LDR_NAVV3.BIN", "out/GX9LDR_NAVV3.BIN"),
    ("NOVALANG.BIN", "out/cjk/NOVALANG.BIN"),
]
DOCS = ["reports/HANDOVER-2026-12-08.md", "CURRENT.md"]

FAILED: list[str] = []


def ck(ok, what, detail=""):
    print(f"  {'[PASS]' if ok else '[FAIL]'} {what}  {detail}")
    if not ok:
        FAILED.append(what)


def main() -> int:
    real = {}
    for name, path in ARTIFACTS:
        p = ROOT / path
        if not p.exists():
            ck(False, f"{path} 存在")
            continue
        d = p.read_bytes()
        real[name] = (len(d), hashlib.sha256(d).hexdigest())

    docs = {}
    for d in DOCS:
        p = ROOT / d
        if p.exists():
            docs[d] = p.read_text(encoding="utf-8")

    for name, (size, sha) in real.items():
        h8 = sha[:8]
        # 大小可能在文档里写成 196,404 或 196404
        forms = {f"{size:,}", str(size)}
        found_size = any(any(f in txt for f in forms) for txt in docs.values())
        found_sha = any(h8 in txt for txt in docs.values())
        ck(found_size, f"文档引用了 {name} 的真实大小 ({size:,} B)")
        ck(found_sha, f"文档引用了 {name} 的真实哈希 ({h8}…)")

    # 语言包必须仍在 LANG_MAX 之内（文档里写着余量，这里复核真实值）
    if "NOVALANG.BIN" in real:
        ck(real["NOVALANG.BIN"][0] <= 65536, "NOVALANG.BIN 仍在 LANG_MAX 65,536 内",
           f"{real['NOVALANG.BIN'][0]:,} B")

    print()
    if FAILED:
        print(f"FAIL ({len(FAILED)} 项) —— 文档与产物不一致，去改文档或重建产物")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("PASS -- 文档里引用的每个产物大小与哈希，都与磁盘上的一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
