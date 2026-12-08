#!/usr/bin/env python3
"""bench_preflight.py -- 相机一上电就跑的「60 秒只读体检」，一条命令回答交接里所有悬而未决的状态。

为什么需要它
------------
交接（reports/HANDOVER-2026-12-06.md）里 §一 #4 证明的是 **1.53** 的钩子+loader；
CURRENT.md 另有一句「真 loader 失败路径 可用（1.54）」**没有留下任何可核证据**。
于是"相机现在闪存里到底是真 loader 还是直通 stub"变成了只有上一轮会话知道的事。

**这件事不需要问人** —— 读回来就能判定。本脚本就是那次读取。

读什么、判什么（全部只读；只用 0x5C 块读 + 0x38 identify）
-----------------------------------------------------------
P1 相机在不在          usb_read --list
P2 身份                usb_read --identify
P3 钩子装没装          服务地址 0x8407D030 处的指令是不是 `bl 0x03E9F000`
                       （用 capstone 解码判定，不比对"记忆中的字节"，更稳）
P4 装的是哪种 loader    服务地址 0x83E9F000 起 288 B 与 out/loader_gx9.bin 比对
                       → 相等 = 真 loader（T105 的 Step 2b 已落地）
                       → 不等 = 还是直通 stub / 或别的构建（那就先别谈 L1）
P5 policy 旁路状态      服务地址 0x83F1801A 半字；0x0000=已复位（正常） 0x0001=旁路仍开着
P6 版本字               从 program 映像里读（可选，失败不阻断）

产物
----
out/bench/<UTC时间戳>/preflight.json   机器可读
out/bench/<UTC时间戳>/preflight.md     人可读（含每个判据的结论与"下一步做什么")
out/bench/<UTC时间戳>/blk_*.bin        原始块（可复算）

红线
----
* **只读**：只允许 0x5C / 0x38，绝不写相机、不碰闪存、不发任何写 opcode。
* 读失败 = **UNKNOWN**，不猜。UNKNOWN 不阻断，但会写清"因为哪一条没读到，所以哪个决定先不做"。
* 地址一律用**服务地址**（link | 0x80000000）——0x5C 收的是服务地址。

用法
----
    python port/gx9/bench_preflight.py --plan     # 不碰相机，打印要做什么（可在无相机时跑）
    python port/gx9/bench_preflight.py --run      # 相机插上后跑这个
"""

import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
USB = os.path.join(ROOT, "port", "gx9", "usb_read.py")
LOADER = os.path.join(ROOT, "out", "loader_gx9.bin")

SVCLINK = 0x80000000

# (名字, link 地址, 说明) -- 一律换算成服务地址再读
REGIONS = [
    ("hook",    0x0407D000, "钩子站点所在块（bl 在 +0x30）"),
    ("loader",  0x03E9F000, "loader 槽（288 B 真 loader 应在此）"),
    ("policy",  0x03F18000, "policy 半字所在块（目标在 +0x1A）"),
    ("ver",     0x03F60000, "版本半字所在块（目标在 +0x02）"),
]

HOOK_OFF = 0x30
HOOK_TARGET = 0x03E9F000          # 钩子应当 bl 到这里（loader 槽）
# 1.53/1.54 装钩后，reports/HW-SESSION-LOG-2026-12-06.md §D 记录的真机读回值（4 字节，原序）
HOOK_BYTES_153 = bytes([0x21, 0xF6, 0xE6, 0xFF])   # capstone: bl #0x3e9f000
POLICY_OFF = 0x1A
VER_OFF = 0x02
LOADER_LEN = 288


def sh(cmd, timeout=90):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def read_block(svc_addr, out_path):
    """0x5C 只读 1 KiB 块。返回 (ok, bytes|None, note)。"""
    rc, so, se = sh([sys.executable, USB, "--block", hex(svc_addr), "--out", out_path, "--send"])
    if rc != 0:
        return False, None, (se.strip().splitlines()[-1:] or ["exit %d" % rc])[0][:160]
    if not os.path.exists(out_path):
        return False, None, "usb_read 未产出文件"
    with open(out_path, "rb") as f:
        return True, f.read(), ""


def decode_bl(data, off, addr):
    """在 addr 处解码 4 字节；返回 (mnemonic, target|None, note)。"""
    try:
        import capstone
    except ImportError:
        return "?", None, "capstone 未安装"
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    for ins in md.disasm(data[off:off + 4], addr):
        tgt = None
        if ins.mnemonic in ("bl", "b.w", "b") and ins.op_str.startswith("#"):
            try:
                tgt = int(ins.op_str[1:], 16)
            except ValueError:
                pass
        return ins.mnemonic, tgt, f"{ins.mnemonic} {ins.op_str}"
    return "?", None, "解码失败（不足 4 字节?）"


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--plan", action="store_true", help="只打印体检计划（不碰相机）")
    g.add_argument("--run", action="store_true", help="真的读相机（只读）")
    a = ap.parse_args(argv[1:])
    if not a.run:
        a.plan = True

    ts = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    outdir = os.path.join(ROOT, "out", "bench", ts)

    print("bench_preflight: GX9 上电 60 秒只读体检")
    print("  只读 opcode：0x5C（块读）/ 0x38（identify）；不写相机、不碰闪存")
    for name, link, desc in REGIONS:
        print(f"  {name:7s} link 0x{link:08X} -> 服务 0x{link | SVCLINK:08X}   {desc}")
    print(f"  钩子判据：0x0407D030 处应为 bl -> 0x{HOOK_TARGET:08X}")
    print(f"  loader 判据：0x03E9F000 起 {LOADER_LEN} B == {os.path.relpath(LOADER, ROOT)}")
    print()

    if a.plan and not a.run:
        if os.path.exists(LOADER):
            with open(LOADER, "rb") as f:
                lb = f.read()
            print(f"[plan] 期望 loader：{len(lb)} B  sha256 {hashlib.sha256(lb).hexdigest()[:16]}…")
        else:
            print(f"[plan] 警告：{os.path.relpath(LOADER, ROOT)} 不存在，P4 无法判定")
        print("[plan] 结论：不碰相机。相机插上后改用 --run。")
        return 0

    os.makedirs(outdir, exist_ok=True)
    results = []

    def add(cid, title, status, detail):
        results.append({"id": cid, "title": title, "status": status, "detail": detail})
        icon = {"PASS": "PASS", "FAIL": "FAIL", "UNKNOWN": " ?? "}[status]
        print(f"  [{icon}] {cid} {title}: {detail}")

    # P1 在不在
    rc, so, se = sh([sys.executable, USB, "--list"])
    text = (so + se)
    present = ("04da" in text.lower()) or ("panasonic" in text.lower() and "no " not in text.lower())
    add("P1", "相机在线", "PASS" if present else "FAIL", (text.strip().replace("\n", " ")[:140] or "无输出"))
    if not present:
        print("\n  相机不在线 → 后续全跳过。按 reports/hardware-runbook.md §0.1 进 service 模式。")
        _write(outdir, results, note="camera offline")
        return 1

    # P2 身份
    rc, so, se = sh([sys.executable, USB, "--identify"])
    add("P2", "identify", "PASS" if rc == 0 else "UNKNOWN", (so + se).strip().replace("\n", " ")[:160])

    blocks = {}
    for name, link, _desc in REGIONS:
        svc = link | SVCLINK
        path = os.path.join(outdir, f"blk_{name}_0x{svc:08X}.bin")
        ok, data, note = read_block(svc, path)
        if not ok:
            add(f"BLK-{name}", f"读块 {name}", "UNKNOWN", note)
            continue
        blocks[name] = data
        add(f"BLK-{name}", f"读块 {name}", "PASS", f"{len(data)} B -> {os.path.basename(path)}")

    # P3 钩子
    if "hook" in blocks:
        mn, tgt, note = decode_bl(blocks["hook"], HOOK_OFF, 0x0407D030)
        raw = bytes(blocks["hook"][HOOK_OFF:HOOK_OFF + 4])
        same = (raw == HOOK_BYTES_153)
        if tgt == HOOK_TARGET:
            add("P3", "钩子已安装", "PASS",
                f"0x0407D030: {note}（目标对）；原始 4 字节 {raw.hex(' ')}"
                f"{' == 1.53/1.54 记录值' if same else ' ≠ 记录值(但仍指向 loader 槽,可接受)'}")
        elif tgt is None:
            add("P3", "钩子已安装", "FAIL",
                f"0x0407D030: {note}（不是分支指令 → 钩子不在）；原始 4 字节 {raw.hex(' ')}")
        else:
            add("P3", "钩子已安装", "FAIL",
                f"0x0407D030: {note}（目标是 0x{tgt:08X}，不是 0x{HOOK_TARGET:08X}）")
    else:
        add("P3", "钩子已安装", "UNKNOWN", "hook 块没读到")

    # P4 loader 比对
    if "loader" in blocks and os.path.exists(LOADER):
        with open(LOADER, "rb") as f:
            want = f.read()
        got = blocks["loader"][:len(want)]
        if got == want:
            add("P4", "loader 类型", "PASS",
                f"== out/loader_gx9.bin（真 loader，{len(want)} B，sha256 {hashlib.sha256(want).hexdigest()[:12]}…）")
        else:
            diff = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), None)
            add("P4", "loader 类型", "FAIL",
                f"与 out/loader_gx9.bin 不同（首个差异 off 0x{diff:03X}）→ 直通 stub 或别的构建；"
                f"L1 前需先按 T105 刷真 loader" if diff is not None else "长度不同")
    else:
        add("P4", "loader 类型", "UNKNOWN", "loader 块没读到或本地无 loader_gx9.bin")

    # P5 policy
    if "policy" in blocks:
        import struct
        val = struct.unpack_from("<H", blocks["policy"], POLICY_OFF)[0]
        add("P5", "policy 旁路", "PASS",
            f"0x03F1801A = 0x{val:04X}（{'旁路仍开着，重启后应复位为 0' if val else '已复位，正常'}）")
    else:
        add("P5", "policy 旁路", "UNKNOWN", "policy 块没读到")

    # P6 版本字（读点取自 reports/HW-SESSION-LOG-2026-12-06.md §D：0x83F60002）
    if "ver" in blocks:
        import struct
        ver = struct.unpack_from("<H", blocks["ver"], VER_OFF)[0]
        # 经验映射（reports/hwlog-archive.md §2）：0x0151=官方1.51 / 0x0152 / 0x0153 / 0x0154
        known = {0x0151: "官方 1.51 (stock)", 0x0152: "自建 1.52", 0x0153: "自建 1.53 (hook+直通 stub)",
                 0x0154: "自建 1.54 (hook + 真 loader)"}
        add("P6", "固件版本", "PASS", f"0x03F60002 = 0x{ver:04X} → {known.get(ver, '未登记版本')}")
        if 0x0153 <= ver <= 0x0199:
            print(f"       ↳ 期望 P4 为 PASS（1.53 起已含 loader 槽镜像）")
    else:
        add("P6", "固件版本", "UNKNOWN", "version 块没读到")

    _write(outdir, results, note="ok")

    npass = sum(1 for r in results if r["status"] == "PASS")
    nfail = sum(1 for r in results if r["status"] == "FAIL")
    nunk = sum(1 for r in results if r["status"] == "UNKNOWN")
    print(f"\n汇总：{npass} PASS / {nfail} FAIL / {nunk} UNKNOWN")
    print(f"产物：{os.path.relpath(outdir, ROOT)}")
    if nfail:
        bad = [r["id"] for r in results if r["status"] == "FAIL"]
        print(f"⚠ {bad} 未通过 —— 在这些项修好之前，不要做 L1（换屏/钩帧）。")
    return 0 if nfail == 0 else 2


def _write(outdir, results, note=""):
    os.makedirs(outdir, exist_ok=True)
    js = {"generated": datetime.datetime.now().isoformat(timespec="seconds"),
          "note": note, "readonly": True, "results": results}
    with open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=2)
    lines = ["# GX9 上电只读体检", "",
             f"> 生成 {js['generated']} · **只读**（0x5C/0x38，不写相机）· note={note}", "",
             "| 判据 | 结论 | 细节 |", "|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} {r['title']} | **{r['status']}** | {r['detail']} |")
    lines += ["", "## 怎么用这个结果", "",
              "- **P4 PASS** → 闪存里是真 loader，可直接做 L1（`out/GX9LDR_DISPHOLD.BIN`）。",
              "- **P4 FAIL** → 还是直通 stub；先按台账 T105 刷真 loader，再谈 L1。",
              "- **P3 FAIL** → 钩子没装（可能被官方固件覆盖）；先重装钩子。",
              "- **P5 = 0x0001** → policy 旁路仍开着（本不该，重启应复位）；说明这次不是冷启动。"]
    with open(os.path.join(outdir, "preflight.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
