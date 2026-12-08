#!/usr/bin/env python3
"""upd_version.py -- UPD 版本字纪律：**永远读 0x1C 的版本字，不要信文件名**。

为什么需要这个工具
------------------
2026-12-06 实测发现：**同一个文件名 `GX9__V15.bin` 对应四种不同镜像**
（1.51 官方 / 1.52 / 1.53 / 1.54 自建）。桌面上那个"`GX9__V15.bin`"其实是
**我们自己的 1.54 构建**（与 `out/gx9_pkg/step2b_real_loader.bin` 逐字节相同）。
详见 `reports/hwlog-archive.md §2`。

在没有变砖恢复方案的相机上，把自建包当官方基线用/刷，代价极高。
本工具的唯一职责：**把"文件名不可信"这件事变成一条可执行的检查**。

判据
----
    UPD 头：偏移 0x00 = 'UPD'，偏移 0x1C = u16 版本字（0x0151 = 1.51，0x0154 = 1.54 …）
    官方基线：只有 sha256 == c08354c9…f2f5b801 且版本 0x0151 才算 stock V15

用法
----
    python port/gx9/upd_version.py <file> [<file> ...]      # 逐个报告
    python port/gx9/upd_version.py --scan <dir>            # 扫一个目录里的 *.bin/*.upd
    python port/gx9/upd_version.py --expect 0x0154 <file>   # 断言版本（不符 → 退出 1）
    python port/gx9/upd_version.py --json <file>            # 机器可读

退出码
------
    0 = 全部检查通过（仅报告时恒 0）
    1 = --expect 不符
    2 = 文件名/版本自相矛盾（例如叫 GX9__V15 但版本不是 0x0151）——**这一条是重点**
"""

import argparse
import hashlib
import json
import os
import struct
import sys

VER_OFF = 0x1C
MAGIC = b"UPD"
OFFICIAL_SHA = "c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801"
OFFICIAL_VER = 0x0151
KNOWN = {
    0x0151: "官方 1.51 (stock V15)",
    0x0152: "自建 1.52（首次签名旁路验证）",
    0x0153: "自建 1.53（hook + 直通 stub）",
    0x0154: "自建 1.54（hook + 真 loader）",
}


def version_text(ver):
    """版本字是 BCD：0x0151 -> '1.51'，0x0154 -> '1.54'（不是十六进制 0x51=81）。"""
    if ver is None:
        return "?"
    b = ver & 0xFF
    hi, lo = (b >> 4) & 0xF, b & 0xF
    if hi > 9 or lo > 9:                      # 不是合法 BCD，退回十六进制并标注
        return f"0x{ver:04X}(非 BCD)"
    return f"1.{hi}{lo}"


def read_one(path):
    with open(path, "rb") as f:
        head = f.read(0x40)
    size = os.path.getsize(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            blk = f.read(1 << 20)
            if not blk:
                break
            h.update(blk)
    sha = h.hexdigest()
    magic_ok = head[:3] == MAGIC
    ver = struct.unpack_from("<H", head, VER_OFF)[0] if len(head) >= VER_OFF + 2 else None
    return {
        "path": path, "size": size, "sha256": sha, "magic_ok": magic_ok,
        "version": ver, "version_str": version_text(ver),
        "official": (sha == OFFICIAL_SHA),
    }


def verdict(rec):
    """返回 (level, message)。level: ok / warn / fail"""
    name = os.path.basename(rec["path"]).lower()
    if not rec["magic_ok"]:
        return "fail", "不是 UPD 镜像（头部不是 'UPD'）—— 这不该被当成固件包"
    ver = rec["version"]
    if ver is None:
        return "fail", "读不到版本字"
    looks_official = "v15" in name or "gx9__v15" in name
    if rec["official"]:
        return "ok", f"官方 stock V15（版本 0x{ver:04X}，sha256 匹配）"
    # 核心检查：名字像官方，但内容不是
    if looks_official:
        return "fail", (f"文件名看起来是官方 V15，但内容是 **{KNOWN.get(ver, '未知版本')}**"
                        f"（版本 0x{ver:04X}，sha256 {rec['sha256'][:12]}… ≠ 官方）"
                        f" —— 绝不能当官方基线用，也不能误刷")
    if ver != OFFICIAL_VER:
        return "warn", f"{KNOWN.get(ver, '未登记版本')}（版本 0x{ver:04X}，自建包）"
    return "ok", f"版本 0x{ver:04X}"


def show(rec, level, msg):
    tag = {"ok": " OK ", "warn": "WARN", "fail": "FAIL"}[level]
    print(f"[{tag}] {rec['path']}")
    print(f"       版本 0x{rec['version']:04X} = {rec['version_str']} · {rec['size']:,} B · sha256 {rec['sha256'][:16]}…")
    print(f"       {msg}")
    return level


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--scan", metavar="DIR")
    ap.add_argument("--expect", metavar="0xVVVV")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv[1:])

    paths = list(a.files)
    if a.scan:
        for root, _dirs, fs in os.walk(a.scan):
            for f in fs:
                if f.lower().endswith((".bin", ".upd")):
                    paths.append(os.path.join(root, f))
    if not paths:
        ap.print_help()
        return 0

    worst = 0
    out = []
    for p in paths:
        try:
            rec = read_one(p)
        except OSError as e:
            print(f"[FAIL] {p}: 读不了（{e}）")
            worst = max(worst, 2)
            continue
        level, msg = verdict(rec)
        rec["level"] = level
        rec["message"] = msg
        out.append(rec)
        if not a.json:
            show(rec, level, msg)
        worst = max(worst, {"ok": 0, "warn": 0, "fail": 2}[level])

    if a.expect:
        want = int(a.expect, 16) if a.expect.lower().startswith("0x") else int(a.expect)
        bad = [r for r in out if r["version"] != want]
        if bad:
            print(f"\n[FAIL] --expect 0x{want:04X}：{len(bad)} 个文件版本不符")
            for r in bad:
                print(f"       {r['path']}: 0x{r['version']:04X}")
            worst = max(worst, 1)
        else:
            print(f"\n[ OK ] --expect 0x{want:04X}：全部相符")

    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))

    if worst:
        print("\n提醒：官方基线只认 sha256 "
              f"{OFFICIAL_SHA[:16]}… / 版本 0x{OFFICIAL_VER:04X}。"
              "刷机前务必先跑本工具（见 reports/hwlog-archive.md §2）。")
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
