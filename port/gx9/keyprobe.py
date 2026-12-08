#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""keyprobe.py -- 一条命令完成"按住某个键"的真机 dump 取证。

    python port/gx9/keyprobe.py --label leftkey --card "/c/Users/Administrator/Desktop/GX9卡-dump/left"
    python port/gx9/keyprobe.py --label leftkey --card ... --key left
    python port/gx9/keyprobe.py --label leftkey --card ... --at 0x0621935E --at 0x062191A0
    python port/gx9/keyprobe.py --verify                  # 不上卡，只用已有 dump 重算交叉验证表
    python port/gx9/keyprobe.py --label X --no-collect    # out/ramdump/X.BIN 已归档，只分析

它做四件事（全部只读环境，只往 out/ramdump/ 写新归档）：

  1. 调 collect_dump.py 把卡根的 GX9RAM.BIN 归档成 out/ramdump/<label>.BIN（--no-collect 可跳过）；
  2. 读按键掩码字 0x062191A8，与 out/ramdump/ 里**所有**已有 dump 逐份比对；
  3. 判定：新位 / 已知位 / 与已知键撞位（异常）/ 掩码为 0（这个键没进这路扫描）；
  4. 用三路 ADC 阶梯原始值（0x0621935C/35A/35E）做旁证 —— 掩码和 ADC 必须同时自洽。

退出码（给流水线/脚本用）：
    0  判定完成：单一位、无冲突（已知位或新位候选都算）
    2  归档或读档失败
    3  该键没被扫描到：0x062191A8 == 0
    4  位冲突：与已知键撞位，或多份 dump 共用同一位
    5  多位置位（被当成组合键）或位表与 ADC 不自洽，需人工判读
    （参数错误走 argparse 默认的 2，与"归档失败"同码）

只写 out/ramdump/（新归档），不改任何载荷、rampeek.py、collect_dump.py。
"""
import argparse
import hashlib
import os
import re
import struct
import sys
import unicodedata

# Windows 上 python 往管道写时默认用 cp936，中文会变成乱码；这里统一成 UTF-8。
# 真控制台（isatty）不动它：Windows 控制台走 Unicode 通道，本身是对的。
if not sys.stdout.isatty() and not os.environ.get("PYTHONIOENCODING"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rampeek  # noqa: E402  （同目录，复用已定案的 GXRM 解析器）

RAMDUMP = os.path.join(ROOT, "out", "ramdump")
KEY_ADDR = 0x062191A8          # 按键扫描结构 +0x00：u32 原始按键掩码（只读）
STRUCT_LEN = 0x50              # 结构前 0x50 字节：只有 +0x00/+0x01 该变
CARD_SRC = "GX9RAM.BIN"

# 三路 ADC 阶梯原始值（u16）：0x06219354 结构 +0x1e/+0x20/+0x22
ADC_LADDERS = (
    (0x0621935C, "阶梯A"),
    (0x0621935A, "阶梯B"),
    (0x0621935E, "阶梯C"),
)
ADC_RAIL = 0x03FF              # 空闲轨值（没键按下时三路都在这）
ADC_TOL = 0x38                 # 解码器判据 |raw - thr| <= 0x38

# 每路阶梯的窗口 → 位（来自解码器常量 0x41B57E2 / 0x41B57A2 / 0x41B5830）
# 顺序：阈值（u16）、该窗口产出的位
ADC_WINDOWS = {
    0x0621935C: [(0, 19, "Fn1"), (184, 11, "DISP"), (387, 10, "AFAE"), (602, 14, "bit14")],
    0x0621935A: [(0, 8, "PLAY"), (184, 12, "MENU/SET"), (387, 7, "Fn2")],
    0x0621935E: [(0, 5, "RIGHT"), (184, 3, "UP"), (387, 6, "LEFT"), (602, 4, "DOWN")],
}

# 位表：bit -> (掩码, 名字, 证据等级, 来源)
# 证据等级：实测 = 有按住该键的 dump；推断 = 由解码器常量 + GX80 枚举推出
KNOWN_BITS = {
    0: ("0x00000001", "HALF 快门半按", "推断", "GPIO 0x7F084020 bit3"),
    1: ("0x00000002", "未命名(疑快门全按)", "未知", "GPIO 0x7F084040 bit4 取反"),
    3: ("0x00000008", "UP 上", "实测", "阶梯C 窗 184；U-upkey dump"),
    4: ("0x00000010", "DOWN 下", "实测", "阶梯C 窗 602；D-downkey dump"),
    5: ("0x00000020", "RIGHT 右", "推断", "阶梯C 窗 0；GX80 K_RIGHT"),
    6: ("0x00000040", "LEFT 左", "推断", "阶梯C 窗 387；GX80 K_LEFT"),
    7: ("0x00000080", "Fn2 返回", "推断", "阶梯B 窗 387；GX80 K_FN2"),
    8: ("0x00000100", "PLAY 回放", "推断", "阶梯B 窗 0；GX80 K_PLAY"),
    10: ("0x00000400", "AF/AE LOCK", "实测", "阶梯A 窗 387；K-aeflock dump"),
    11: ("0x00000800", "DISP", "推断", "阶梯A 窗 184；GX80 K_DISP"),
    12: ("0x00001000", "MENU/SET", "实测", "阶梯B 窗 184；M-menukey dump"),
    13: ("0x00002000", "MOVIE 录像", "推断", "GPIO 0x05EC67EA bit12 低有效"),
    14: ("0x00004000", "未命名(疑 ISO/4K)", "未知", "阶梯A 窗 602；GX80 枚举无此名"),
    19: ("0x00080000", "Fn1", "推断", "阶梯A 窗 0；GX80 K_FN1"),
    26: ("0x04000000", "DIAL 拨轮/转盘", "推断", "GPIO 0x05EC67E8 bit6 低有效"),
}

# 已登记的 dump（label -> 该份 dump 的期望掩码）。--verify 只用这张表 + 下面自动扫描。
REGISTERED = {
    "GX9RAM": 0x00000000,        # 旧格式 442,488 B / 13 块（2026-12-06），同一结构块
    "A1-liveview": 0x00000000,
    "GX9RAM_full": 0x00000000,
    "B1-4x3": 0x00000000,
    "B2-3x2": 0x00000000,
    "B3-16x9": 0x00000000,
    "B4-1x1": 0x00000000,
    "U-upkey": 0x00000008,
    "D-downkey": 0x00000010,
    "M-menukey": 0x00001000,
    "K-aeflock": 0x00000400,
}

# --key 名字 -> 期望位（None = 未知/无对应位）
KEY_ALIASES = {
    "up": 3, "down": 4, "right": 5, "left": 6, "fn2": 7, "play": 8,
    "afae": 10, "af": 10, "disp": 11, "menu": 12, "set": 12,
    "movie": 13, "iso": 14, "4k": 14, "fn1": 19, "dial": 26,
    "half": 0,
}
ADDR_RE = re.compile(r"^(0[xX][0-9a-fA-F]+|\d+)$")
LABEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


# ---------------------------------------------------------------- 小工具

def dwidth(s):
    """终端显示宽度（CJK 算 2 列），保证表格对得齐。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, width, align="<"):
    gap = max(0, width - dwidth(s))
    if align == ">":
        return " " * gap + s
    if align == "^":
        left = gap // 2
        return " " * left + s + " " * (gap - left)
    return s + " " * gap


def fmt_table(headers, rows, aligns=None):
    aligns = aligns or ["<"] * len(headers)
    widths = [dwidth(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], dwidth(cell))
    out = ["  " + "  ".join(pad(h, widths[i]) for i, h in enumerate(headers))]
    out.append("  " + "  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        out.append("  " + "  ".join(pad(c, widths[i], aligns[i]) for i, c in enumerate(row)))
    return "\n".join(out)


def bit_list(value):
    return [b for b in range(32) if (value >> b) & 1]


def bits_str(value):
    bits = bit_list(value)
    return "+".join(f"bit{b}" for b in bits) if bits else "—"


def names_str(value):
    bits = bit_list(value)
    if not bits:
        return "—"
    return " + ".join(KNOWN_BITS.get(b, (None, f"新位 bit{b}", "未知", ""))[1] for b in bits)


def short_name(value):
    """表格里用的短判定，别把整段解释塞进单元格。"""
    if value == 0:
        return "空闲"
    bits = bit_list(value)
    if len(bits) == 1:
        k = KNOWN_BITS.get(bits[0])
        return k[1] if k else f"新位 bit{bits[0]}"
    return "组合 " + bits_str(value)


def mask_of(bit):
    return 1 << bit


def known(bit):
    return KNOWN_BITS.get(bit)


def fmt_size(n):
    return f"{n:,}"


def normalize_card(p):
    """把 MSYS 风格 /c/... 转成 Windows 的 C:/...；也接受直接给 GX9RAM.BIN 文件。"""
    p = (p or "").strip().strip('"').strip("'").replace("\\", "/")
    if os.name == "nt":
        m = re.match(r"^/([A-Za-z])(/.*)?$", p)
        if m:
            p = m.group(1).upper() + ":" + (m.group(2) or "/")
    if os.path.isfile(p) and p.lower().endswith(".bin"):
        return os.path.dirname(p), os.path.basename(p)
    p = p.rstrip("/") or p
    if re.match(r"^[A-Za-z]:$", p):      # 裸盘根：collect_dump 会 rstrip("/")，用 /. 保住语义
        p += "/."
    return p, CARD_SRC


# ---------------------------------------------------------------- 读 dump

class Dump:
    def __init__(self, path):
        self.path = path
        self.label = os.path.splitext(os.path.basename(path))[0]
        self.size = 0
        self.blocks = 0
        self.value = None       # 0x062191A8 的 u32；None = 该地址不在任何块内
        self.struct = None      # 结构前 0x50 字节
        self.sha = None
        self.error = None

    @property
    def covered(self):
        return self.value is not None

    @property
    def registered(self):
        return self.label in REGISTERED

    @property
    def expected(self):
        return REGISTERED.get(self.label)

    def read(self):
        try:
            data, blocks = rampeek.load(self.path)
        except SystemExit as e:                 # 不是 GXRM（rampeek 用 sys.exit 报错）
            self.error = str(e)
            return self
        self.size = len(data)
        self.blocks = len(blocks)
        self.sha = hashlib.sha256(data).hexdigest()
        off = rampeek.find(blocks, KEY_ADDR)
        if off is not None:
            self.value = struct.unpack_from("<I", data, off)[0]
            self.struct = data[off:off + STRUCT_LEN]
        self._data = data
        self._blocks = blocks
        return self

    def peek(self, addr, n=4):
        if getattr(self, "_data", None) is None:
            return None
        off = rampeek.find(self._blocks, addr)
        return None if off is None else self._data[off:off + n]


def scan_all():
    """读 out/ramdump/ 下所有 .BIN：先登记的，再未登记的，各自按名字排。"""
    rows = []
    if not os.path.isdir(RAMDUMP):
        return rows
    for name in sorted(os.listdir(RAMDUMP)):
        if not name.upper().endswith(".BIN"):
            continue
        rows.append(Dump(os.path.join(RAMDUMP, name)).read())
    rows.sort(key=lambda d: (0 if d.registered else 1, d.label))
    return rows


# ---------------------------------------------------------------- 归档

def archive(card, label, src):
    """调 collect_dump.py 的 main()：归档一份卡上 dump 到 out/ramdump/<label>.BIN。"""
    import collect_dump
    argv = sys.argv
    sys.argv = ["collect_dump.py", "--card", card, "--label", label, "--src", src]
    try:
        rc = collect_dump.main()
    except SystemExit as e:                     # argparse 参数错误
        rc = e.code if isinstance(e.code, int) else 2
    finally:
        sys.argv = argv
    return rc


# ---------------------------------------------------------------- 判定

def classify(value):
    """把掩码值翻译成 (等级, 说明, 退出码建议)。"""
    if value == 0:
        return "idle", "空闲（没有键按住 / 这个键没进这路扫描）", 3
    bits = bit_list(value)
    no_dial = [b for b in bits if b != 26]
    if len(bits) == 1 and bits[0] == 26:
        return "dial", "只有转盘位 0x04000000（拨轮是模拟量，不是稳定按键）", 5
    if len(no_dial) == 1:
        b = no_dial[0]
        extra = " + 转盘位 0x04000000" if 26 in bits else ""
        if known(b):
            mask, name, grade, src = known(b)
            return "known", f"单一位 {mask} = {name}（{grade}：{src}）{extra}", 0
        return "new", f"单一位 0x{1 << b:08X} = bit{b}，位表里没有 → 新键候选{extra}", 0
    if len(no_dial) > 1:
        return "combo", f"多位置位（{len(no_dial)} 个）：" + names_str(value & ~mask_of(26)), 5
    return "other", "无法归类", 5


def probe(label, key_arg, at_addrs):
    scans = scan_all()
    mark_dump = next((d for d in scans if d.label == label), None)
    if mark_dump is None:
        print(f"[FAIL] out/ramdump/{label}.BIN 不存在，也没有归档成功")
        return 2
    if not mark_dump.covered:
        print(f"[FAIL] out/ramdump/{label}.BIN 不覆盖 0x{KEY_ADDR:08X}"
              f"（{fmt_size(mark_dump.size)} B / {mark_dump.blocks} 块）")
        return 2
    others = [d for d in scans if d.label != label]
    value = mark_dump.value
    bits = bit_list(value)
    kind, verdict, code = classify(value)

    # ---------------- [1] 本次 dump
    print()
    print(f"[1] 本次 dump  {label}")
    print(f"    文件      out/ramdump/{label}.BIN")
    print(f"    大小      {fmt_size(mark_dump.size)} B / {mark_dump.blocks} 块")
    print(f"    sha256    {mark_dump.sha[:16]}…")
    print(f"    掩码      0x{value:08X}   {bits_str(value)}")
    same = [d.label for d in others if d.sha == mark_dump.sha]
    if same:
        print(f"    [!] 与已有 dump 字节完全相同：{', '.join(same)}")
        print("        → 这次没有产生新状态（没按到 / 载荷没重跑 / 归档拿错文件）。"
              "如果本来就是要复验同一个键，这条可忽略。")

    # ---------------- [2] 全部 dump 表
    print()
    print("[2] 全部 dump × 0x062191A8")
    rows, aligns = [], ["<", "<", ">", "<", "<", "<", "<"]
    for d in scans:
        if not d.covered:
            rows.append([("→ " if d.label == label else "  ") + d.label, "不覆盖",
                         "—", "—", "—", "—", "—"])
            continue
        reg = "空闲" if d.expected == 0 else (f"0x{d.expected:08X}" if d.expected is not None else "—")
        if d.expected is not None:
            ok = (d.value == d.expected)
            if d.expected == 0:
                judge = "空闲 [登记]" if ok else "[FAIL] 登记=空闲"
            else:
                judge = ("[OK] " + short_name(d.value)) if ok else f"[FAIL] 登记 0x{d.expected:08X}"
        else:
            judge = "未登记: " + short_name(d.value)
        rows.append([("→ " if d.label == label else "  ") + d.label,
                     fmt_size(d.size), f"0x{d.value:08X}", bits_str(d.value), reg, judge,
                     "同值" if d.value == value else "不同"])
    print(fmt_table(["标签", "字节", "掩码", "置位", "登记值", "判定", "与本次"], rows, aligns))

    # ---------------- [3] 判定
    print()
    print("[3] 判定")
    if kind == "idle":
        print("    [--] 掩码 = 0：这个键不在这一路扫描，需要换别的键或换地址。")
        print("         三种可能，按概率排：")
        print("         ① 该键走 GPIO 直连，不产生阶梯窗口位（候选位 0x01/0x02/0x2000/0x04000000）；")
        print("         ② 按键时机与 dump 错开（卡插进去才开始 dump，要在 30 秒窗口里一直按住）；")
        print("         ③ 该键被固件吞掉（关机/回放/菜单态下不扫描）。")
        print("         下一步：python port/gx9/keyprobe.py --label <换个键> --card <同一张卡>")
        print("               或 python port/gx9/keyprobe.py --label <label> --no-collect --at 0x0621935A")
    elif kind == "known":
        b = next(x for x in bits if x != 26)
        mask, name, grade, src = known(b)
        print(f"    [OK] 0x{mask[2:]:0>8} = {name}（{grade}）")
        if grade == "实测":
            print(f"         这一位已有实测 dump 打底，本次是重复验证（{src}）")
        else:
            print(f"         预测值命中 → 该键从「{grade}」升为「实测」，依据 {src}")
        # 与 --key 声明是否一致
        if key_arg is not None:
            want = KEY_ALIASES.get(key_arg)
            if want is None:
                print(f"    [--] --key {key_arg} 不在别名表里，跳过对照")
            elif want == b:
                print(f"    [OK] 与 --key {key_arg} 的预测位一致")
            else:
                print(f"    [FAIL] 你声明按的是 --key {key_arg}（预测 bit{want} = 0x{mask_of(want):08X}），"
                      f"实测却是 bit{b}（{name}）")
                print("         按的键和预期不符，先确认没按错，再决定是否改位表。")
                code = 4
                kind = "conflict"
        # 撞位检查：同一位还出现在别的 dump 里（重复 dump 不算冲突）
        owners = [d for d in others if d.value is not None and (d.value & mask_of(b))]
        repeat = [d for d in owners if d.sha == mark_dump.sha or d.expected == mask_of(b)]
        clash = [d for d in owners if d not in repeat]
        if repeat:
            print("    [--] 该位也出现在：" + ", ".join(
                f"{d.label}（同键重复 dump，正常）" for d in repeat))
        if clash:
            print("    [FAIL] 位冲突：同一个位还出现在 " + ", ".join(
                f"{d.label}(0x{d.value:08X})" for d in clash))
            print("         两个不同状态的 dump 共用同一位 ⇒ 要么其中一份按的是同一个键，"
                  "要么该位不是独立键（同排窗口被复用）。")
            code = 4
            kind = "conflict"
    elif kind == "new":
        b = next(x for x in bits if x != 26)
        mask = mask_of(b)
        owners = [d for d in others if d.value is not None and (d.value & mask)]
        repeat = [d for d in owners if d.sha == mark_dump.sha]
        clash = [d for d in owners if d not in repeat]
        print(f"    [OK] 新位：bit{b} = 0x{mask:08X}（位表里没登记）")
        if repeat:
            print("    [!] 与已有 dump 字节完全相同：" + ", ".join(d.label for d in repeat)
                  + " ⇒ 这是同一份 dump 的副本，不能算两次独立证据")
        if clash:
            print("    [FAIL] 位冲突：这一位也出现在 " + ", ".join(
                f"{d.label}(0x{d.value:08X})" for d in clash))
            code = 4
            kind = "conflict"
        else:
            print("         全部已有 dump 里都没有这个位 ⇒ 真·新位。")
            print("         还不能直接定名：再按一次同一个键做一份 dump（应稳定复现），"
                  "或按相邻键确认不是邻位串扰。")
            print(f"         复现命令：python port/gx9/keyprobe.py --label {(label + '2')[:64]} --card <同一张卡>")
        if key_arg is not None:
            want = KEY_ALIASES.get(key_arg)
            if want is not None and want == b:
                print(f"    [OK] 与 --key {key_arg} 的预测位一致（预测命中）")
    elif kind == "dial":
        print("    [--] 掩码只有转盘位 0x04000000：拨轮/转盘是模拟量（+0x2E/+0x30 的差值对），")
        print("         按住它不会留下稳定的按键位。这个键不值得再做 dump，改用差值字段。")
    else:
        print(f"    [--] {verdict}")
        print("         多个位同时置位 ⇒ 可能是组合（如 MENU + 转盘），先松手重按一次；")
        print("         若稳定复现，按位拆开逐个按键，确认哪一位属于哪只手。")

    # ---------------- [4] ADC 旁证
    print()
    print("[4] ADC 旁证（三路阶梯原始值；空闲轨值 = 0x03FF）")
    adc_rows, adc_aligns = [], ["<", "<", ">", ">", "<"]
    adc_data = {}
    for addr, name in ADC_LADDERS:
        raw = mark_dump.peek(addr, 2)
        if raw is None:
            adc_rows.append([name, f"0x{addr:08X}", "不覆盖", "—", "—"])
            continue
        v = struct.unpack("<H", raw)[0]
        adc_data[addr] = v
        near = [(abs(v - thr), thr, b, label_) for thr, b, label_ in ADC_WINDOWS[addr]
                if abs(v - thr) <= ADC_TOL]
        if not near:
            hit = "空闲轨道值" if v >= ADC_RAIL - ADC_TOL else "无窗口匹配"
        else:
            near.sort()
            _, thr, b, label_ = near[0]
            hit = f"≈窗口 {thr} → bit{b} {label_}"
        adc_rows.append([name, f"0x{addr:08X}", f"0x{v:04X}", str(v), hit])
    print(fmt_table(["路", "地址", "值", "十进制", "解释"], adc_rows, adc_aligns))

    # 掩码 ↔ ADC 自洽检查
    adc_ok = True
    for b in [b for b in bits if b != 26]:
        src = next(((addr, thr) for addr, ws in ADC_WINDOWS.items()
                    for thr, wb, _ in ws if wb == b), None)
        if src is None:
            print(f"    [--] bit{b} 不在三路阶梯的任何窗口里（不是阶梯位，可能是 GPIO 直连）：没有 ADC 旁证")
            continue
        addr, thr = src
        if addr not in adc_data:
            print(f"    [!!] bit{b} 的阶梯 0x{addr:08X} 不在本次 dump 覆盖范围，无法旁证")
            adc_ok = False
            continue
        raw = adc_data[addr]
        name = dict((a, n) for a, n in ADC_LADDERS)[addr]
        if abs(raw - thr) <= ADC_TOL:
            print(f"    [OK] bit{b} ↔ {name} = 0x{raw:04X}，落在窗口 {thr}±{ADC_TOL} 内（两级证据闭合）")
        elif raw >= ADC_RAIL - ADC_TOL:
            print(f"    [!!] bit{b} 属 {name} 窗口 {thr}，但 {name} 还在轨道值 0x{raw:04X}"
                  f"（没键按下）")
            print("         ⇒ 这一位不是这路 ADC 产出的；掩码和 ADC 不闭合，先别把位表写死。")
            adc_ok = False
        else:
            print(f"    [!!] bit{b} 属 {name} 窗口 {thr}，但 {name} = 0x{raw:04X} 落在别的窗口")
            print("         ⇒ 同一路阶梯上按的是另一个键，或解码器窗口顺序与假设不同。")
            adc_ok = False
    adc_moved_idle = False
    if kind == "idle":
        moved = [f"{n}=0x{v:04X}" for (a, n) in ADC_LADDERS if (v := adc_data.get(a)) is not None
                 and v < ADC_RAIL - ADC_TOL]
        if moved:
            print("    [!!] 掩码是 0，但 ADC 动了（" + ", ".join(moved) + "）")
            print("         ⇒ 扫描在跑、键也按到了，只是位没写进 0x062191A8 的这几位；查别处地址。")
            adc_ok = False
            adc_moved_idle = True
            code = 5
        else:
            print("    [OK] 三路 ADC 全在轨道值 ⇒ 这个键确实没被这路扫描看到（不是时机问题）。")
    if not adc_ok and code == 0:
        code = 5

    # ---------------- [5] 额外地址
    if at_addrs:
        print()
        print("[5] 额外地址（--at）")
        rows, aligns = [], ["<", "<", ">", ">", "<"]
        for addr in at_addrs:
            raw = mark_dump.peek(addr, 4)
            if raw is None:
                rows.append([f"0x{addr:08X}", "不在这份 dump 的块里", "—", "—", "—"])
                continue
            u32 = struct.unpack_from("<I", raw, 0)[0] if len(raw) >= 4 else None
            u16 = struct.unpack_from("<H", raw, 0)[0] if len(raw) >= 2 else None
            note = ""
            for a, n in ADC_LADDERS:
                if addr == a:
                    note = f"{n} 原始 ADC"
            if addr in (KEY_ADDR,):
                note = "按键掩码字"
            rows.append([f"0x{addr:08X}", raw.hex(" "), f"0x{u32:08X}" if u32 is not None else "—",
                         str(u16) if u16 is not None else "—", note])
        print(fmt_table(["地址", "原始字节", "u32", "u16(dec)", "说明"], rows, aligns))
        # 与空闲基线比一下，方便看"这一路是不是真的动了"
        base = next((d for d in others if d.expected == 0 and d.covered), None)
        if base is not None:
            base_adc = {}
            for addr in at_addrs:
                raw = base.peek(addr, 2)
                if raw is not None:
                    base_adc[addr] = struct.unpack("<H", raw)[0]
            diffs = [f"0x{a:08X}: 基线 0x{base_adc[a]:04X} → 本次 0x{struct.unpack('<H', mark_dump.peek(a, 2))[0]:04X}"
                     for a in at_addrs if a in base_adc]
            if diffs:
                print(f"    vs 空闲基线 {base.label}：" + "；".join(diffs))

    # ---------------- 结论
    print()
    if code == 0:
        print(f"[结论] OK  {label}: 0x{value:08X}  {names_str(value)}")
    elif code == 3:
        print(f"[结论] 未扫描  {label}: 0x00000000（这个键不在这路 ADC；换键或换地址，见 [3]）")
    elif code == 4:
        print(f"[结论] 冲突  {label}: 0x{value:08X}（见 [3] 的 [FAIL] 行）")
    elif adc_moved_idle:
        print(f"[结论] 地址可疑  {label}: 0x00000000，但 ADC 动了 ⇒ 键被扫到了、没写在这几位；换地址")
    else:
        print(f"[结论] 需人工判读  {label}: 0x{value:08X} — {verdict}")
    return code


# ---------------------------------------------------------------- 交叉验证

def verify():
    """用登记表 + 全部已有 dump 重算已知位，任何一条不满足都报 [FAIL]。"""
    scans = [d for d in scan_all() if d.covered]
    reg = {d.label: d for d in scans if d.registered}
    missing = [k for k in REGISTERED if k not in reg]
    fails, warns = [], []

    print("[1] 覆盖情况")
    if missing:
        print(f"    [FAIL] 登记表里有 {len(missing)} 份 dump 不在 out/ramdump/：{', '.join(missing)}")
        fails.append(f"缺 dump: {', '.join(missing)}")
    n_idle = sum(1 for v in REGISTERED.values() if v == 0)
    n_key = len(REGISTERED) - n_idle
    print(f"    登记 {len(REGISTERED)} 份（空闲 {n_idle}、按键 {n_key}），"
          f"覆盖 0x{KEY_ADDR:08X} 的 {len(reg)} 份；另有 {len(scans) - len(reg)} 份未登记 dump")
    for d in scans:
        if not d.registered:
            print(f"    [--] 未登记：{d.label} = 0x{d.value:08X}（不参与判定）")

    # 空闲 dump
    print()
    print("[2] 空闲 dump 必须为 0")
    idle_ok = 0
    for label, exp in REGISTERED.items():
        if exp != 0 or label not in reg:
            continue
        d = reg[label]
        if d.value == 0:
            idle_ok += 1
            print(f"    [OK] {label:<14} 0x{d.value:08X}")
        else:
            print(f"    [FAIL] {label:<14} 0x{d.value:08X} ≠ 0（空闲状态不该有按键位）")
            fails.append(f"{label} 空闲却 = 0x{d.value:08X}")
    print(f"    {idle_ok}/{n_idle} 份空闲 dump 为 0")

    # 每个已知键
    print()
    print("[3] 已知键：按住该键的 dump = 预期位；其它 dump 里该位必须为 0")
    rows, aligns = [], ["<", "<", "<", "<", "<", "<"]
    for label, exp in REGISTERED.items():
        if exp == 0 or label not in reg:
            continue
        d = reg[label]
        bits = bit_list(d.value)
        single = len(bits) == 1
        bit = bits[0] if single else None
        others = [(o.label, o.value) for o in reg.values() if o.label != label]
        # "其它 dump 里为 0" 的严谨写法：空闲 dump 的整体值必须为 0（[2] 已单独查），
        # 对按键 dump 只能要求"该位为 0"——其它键按下去时整体值本来就不是 0。
        bit_owners = [o.label for o in reg.values() if o.label != label and (o.value & exp)]
        ok = (d.value == exp) and single and not bit_owners
        name = known(bit)[1] if bit is not None and known(bit) else (f"bit{bit}" if bit is not None else "多位")
        rows.append([label, f"0x{d.value:08X}", f"0x{exp:08X}",
                     "是" if d.value == exp else "否", bits_str(d.value), "[OK] " + name if ok else "[FAIL]"])
        if not ok:
            detail = []
            if d.value != exp:
                detail.append(f"实测 0x{d.value:08X} ≠ 预期 0x{exp:08X}")
            if not single:
                detail.append(f"不是单一位（{bits_str(d.value)}）")
            if bit_owners:
                detail.append("同一位还出现在：" + ", ".join(bit_owners))
            print(f"    [FAIL] {label}: " + "；".join(detail))
            fails.append(f"{label}: " + "；".join(detail))
        else:
            print(f"    [OK] {label:<14} 0x{d.value:08X} = {name}；"
                  f"其余 {len(others)} 份该位全部为 0（其中空闲 {sum(1 for _, v in others if v == 0)} 份整体为 0）")
    print()
    print(fmt_table(["键 dump", "实测", "预期", "相等", "置位", "判定"], rows, aligns))

    # 每一位只能属于一份 dump
    print()
    print("[4] 每一位只出现在一份 dump 里")
    owners = {}
    for d in reg.values():
        for b in bit_list(d.value):
            owners.setdefault(b, []).append(d.label)
    dup = {b: v for b, v in owners.items() if len(v) > 1}
    if dup:
        for b, v in sorted(dup.items()):
            print(f"    [FAIL] bit{b} 出现在 {len(v)} 份 dump：" + ", ".join(v))
            fails.append(f"bit{b} 重复: {', '.join(v)}")
    else:
        print("    [OK] 无重复位：" + ", ".join(
            f"bit{b}←{v[0]}" for b, v in sorted(owners.items())))

    # 结构纯净性（只有 +0x00/+0x01 该变）
    print()
    print("[5] 结构前 0x50 字节纯度（除 +0x00/+0x01 外不该变）")
    ref = next((d for d in reg.values() if d.expected == 0 and d.struct), None)
    bad = []
    for d in reg.values():
        if not d.struct or d is ref:
            continue
        diffs = [i for i in range(STRUCT_LEN) if d.struct[i] != ref.struct[i]]
        extra = [i for i in diffs if i not in (0x00, 0x01)]
        if extra:
            bad.append((d.label, extra))
    if bad:
        for label, extra in bad:
            print(f"    [WARN] {label} 在 " + ", ".join(f"+0x{i:02X}" for i in extra) + " 有差异")
        print(f"    参照 {ref.label}。+0x26 是转盘/计数对（活动量，不是掩码位）；"
              "若差异只在 +0x26 属正常，出现在 +0x00/+0x01 之外要人工确认。")
        warns.append("结构纯度：" + ", ".join(f"{l}({', '.join(f'+0x{i:02X}' for i in e)})" for l, e in bad))
    else:
        print(f"    [OK] {len(reg)} 份 dump 只有 +0x00/+0x01 变化（参照 {ref.label}）")

    # 结论
    print()
    if fails:
        print(f"[结论] FAIL  交叉验证不通过 {len(fails)} 条：")
        for f in fails:
            print(f"        - {f}")
        return 1
    print(f"[结论] PASS  已知 {n_key} 个键全部对上：按键 dump = 预期单个位，{len(reg) - 1} 份其它 dump 该位均为 0，"
          f"位无重复")
    if warns:
        print("        附 " + str(len(warns)) + " 条 WARN（不影响掩码判定）：" + "；".join(warns))
    return 0


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(
        description="按住一个键 → dump → 一条命令判定掩码（只读 0x062191A8，只写 out/ramdump/）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="例子：\n"
               "  python port/gx9/keyprobe.py --label leftkey --card /c/Users/Administrator/Desktop/GX9卡-dump/left\n"
               "  python port/gx9/keyprobe.py --label leftkey --card ... --key left\n"
               "  python port/gx9/keyprobe.py --verify\n"
               "  python port/gx9/keyprobe.py --label X --no-collect --at 0x0621935E\n")
    ap.add_argument("--label", help="归档名（out/ramdump/<label>.BIN）")
    ap.add_argument("--card", help="卡目录（含 GX9RAM.BIN），或直接给 GX9RAM.BIN 文件")
    ap.add_argument("--src", default=CARD_SRC, help=f"卡上的 dump 文件名（默认 {CARD_SRC}）")
    ap.add_argument("--key", help="声明按的是哪个键（up/down/left/right/fn2/disp/play/menu/afae/fn1/iso），"
                                  "给了就当场对照预测位")
    ap.add_argument("--at", action="append", default=[], metavar="0xADDR",
                    help="顺带看别的地址（可重复），如某键的 ADC 窗口 0x0621935E")
    ap.add_argument("--no-collect", action="store_true", help="不调 collect_dump，只分析已归档 dump")
    ap.add_argument("--verify", action="store_true", help="不上卡：用已有 dump 重算交叉验证表")
    a = ap.parse_args()

    if a.verify:
        return verify()

    if not a.label:
        ap.error("--label 必填（或用 --verify）")
    if not LABEL_RE.match(a.label):
        ap.error("--label 只允许字母数字和 . _ -，最长 64")
    at_addrs = []
    for x in a.at:
        if not ADDR_RE.match(x.strip()):
            ap.error(f"--at 不是地址：{x}")
        at_addrs.append(int(x, 0))
        if not 0 <= at_addrs[-1] <= 0xFFFFFFFF:
            ap.error(f"--at 超出 32 位：{x}")

    if a.key and a.key.lower() not in KEY_ALIASES:
        ap.error(f"--key 不认识：{a.key}（可选 {', '.join(sorted(KEY_ALIASES))}）")

    if not a.no_collect:
        if not a.card:
            ap.error("--card 必填（除非 --no-collect）")
        card, src = normalize_card(a.card)
        print(f"[0] 归档  {card.rstrip('/')}/{src}  ->  out/ramdump/{a.label}.BIN")
        print(f"    （卡目录解析为 {card}）")
        sys.stdout.flush()                       # 保证 collect_dump 的输出排在我们后面
        rc = archive(card, a.label, a.src if a.src != CARD_SRC else src)
        if rc not in (0, None):
            print(f"[FAIL] collect_dump 失败（退出码 {rc}）：卡上没找到 {src}？"
                  "确认 --card 指向含 GX9RAM.BIN 的目录（卡还没插 / 30 秒没等够 / 按错盘符）")
            return 2
        if not os.path.isfile(os.path.join(RAMDUMP, f"{a.label}.BIN")):
            print("[FAIL] 归档后找不到 out/ramdump/<label>.BIN")
            return 2
        print("    注：上面 collect_dump 打印的「块数」读的是文件头 magic（GXRM→十进制），"
              "不是真实块数；真实块数看 [1]。collect_dump.py 本轮不改。")

    return probe(a.label, a.key.lower() if a.key else None, at_addrs)


if __name__ == "__main__":
    sys.exit(main())
