#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verdict_flight.py -- 一次命令把 GX9 卡包 + 真机日志判成 通过/失败/待定。

用法:
    python tests/verdict_flight.py <卡目录或日志路径> --expect <模式> [--keys N]

模式:
    navv4-osdoff1    navv4 207,472 B + OSDOFF=1（第 1 次飞行）
    navv5-full       navv5 208,460 B + OSDOFF=1 + MUTEKEY=1（第 2 次飞行）
    navv5-muteonly   navv5 208,460 B + OSDOFF=0 + MUTEKEY=1（备用隔离卡）
    baseline-osdoff0 基线（DISPHOLD / OSDOFF=0）：只判释放、why、帧率

退出码:
    0 = 全部通过
    1 = 至少一项失败
    2 = 没有失败，但数据不足（无日志 / 日志停在 install / 未翻页 / 未保存……）

设计说明（与源码一致，别凭印象改）:
  * 卡上日志 a:\\NOVAHOLD.LOG 是 truncate-write：install 那一条会被 final 覆盖，
    所以真机拿回来的通常只有 when=final 一条。final 路径先 osd_off_disarm(1) 再
    log_final()，因此 osdreq=1 的 final 日志里 osd0 是 **还原后** 的影子字（bit0=1）；
    install 日志（若通过 out/hwlogs 留档或中途取卡保留）才是关断值（bit0=0）。
    navv4/test_navv4_osdoff.py 的 O3 断言了这一点。
  * osd0=0x...40（bit0=0）出现在 final 日志里不判失败：它只说明日志取在还原前/安装期，
    真正判“关断已验证”的是 osdoff=1 + osdst=0（install 成功才置 1）。
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

PAYLOAD_NAVV4 = 207_472
PAYLOAD_NAVV5 = 208_460
LANG_SIZE = 49_584
FPS_NONINTERACTIVE_LO = 23.0
FPS_NONINTERACTIVE_HI = 25.0
FPS_MUTE_MIN = 18.0
DEFAULT_KEYADDR = 0x062191A8

OSD_WHY = {
    0x31: "补丁站点字节不符",
    0x32: "后续指令不是 04 46",
    0x33: "trampoline 槽位不是 0xFF",
    0x34: "trampoline 镜像不符",
    0x35: "B.W 编码/回读失败",
    0x36: "trampoline 回读不符",
    0x37: "applier 回读不符",
    0x38: "未捕获固件可见性记录",
    0x39: "replay 没清掉 +0x1CC bit0",
    0x3A: "replay 动了 UI 平面/源",
}

MUTE_WHY = {
    0x41: "站点序言不是我们分析的那四字节",
    0x42: "相邻字（+4 / 尾部）变了",
    0x43: "调用者 cbz 变了",
    0x44: "补丁字回读不一致",
    0x45: "释放时站点已是别人的字节（未覆盖）",
    0x46: "恢复原四字节失败",
    0x47: "KEYADDR 不匹配（必须是 0x062191A8）",
}

WHY = {
    0x11: "不是两块屏幕之一",
    0x12: "记录指针不可信",
    0x13: "几何/索引/双缓冲不一致",
    0x14: "缓冲对不是实测的 {0x09DB0800,0x09A2C800}",
    0x15: "地址越过 RAM 窗口",
    0x16: "前缓冲不像像素（像素闸门）",
    0x21: "funnel/字面量/邻字变了",
    0x22: "loader 槽或 104 B stub 填充不是我们的",
    0x23: "钩子站点自己的字节变了",
    0x24: "内嵌 stub blob 形状不符",
    0x25: "B.W 编码/解码失败",
    0x26: "stub 回读不符",
    0x27: "站点回读不符（已还原）",
    0x28: "固件入口处于 ARM 态",
}


# ---------------------------------------------------------------------------
# 模式
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Mode:
    key: str
    title: str
    payload_size: Optional[int]
    osd_req: Optional[int]       # None = 不要求；出现 osdreq 时必须为 0
    mute_req: Optional[int]      # None = 不要求；出现 mutereq 时必须为 0
    fps_min: Optional[float]     # None = 按非交互/交互两档判断
    nav_pages: bool
    persist: bool


MODES: Dict[str, Mode] = {
    "navv4-osdoff1": Mode(
        key="navv4-osdoff1",
        title="navv4 + OSDOFF=1（第 1 次飞行）",
        payload_size=PAYLOAD_NAVV4,
        osd_req=1,
        mute_req=None,
        fps_min=None,
        nav_pages=True,
        persist=True,
    ),
    "navv5-full": Mode(
        key="navv5-full",
        title="navv5 全开 OSDOFF=1 + MUTEKEY=1（第 2 次飞行）",
        payload_size=PAYLOAD_NAVV5,
        osd_req=1,
        mute_req=1,
        fps_min=FPS_MUTE_MIN,
        nav_pages=True,
        persist=True,
    ),
    "navv5-muteonly": Mode(
        key="navv5-muteonly",
        title="navv5 只静音 OSDOFF=0 + MUTEKEY=1（备用隔离）",
        payload_size=PAYLOAD_NAVV5,
        osd_req=0,
        mute_req=1,
        fps_min=FPS_MUTE_MIN,
        nav_pages=True,
        persist=True,
    ),
    "baseline-osdoff0": Mode(
        key="baseline-osdoff0",
        title="基线 OSDOFF=0（DISPHOLD / novahold）",
        payload_size=None,
        osd_req=None,
        mute_req=None,
        fps_min=None,
        nav_pages=False,
        persist=False,
    ),
}


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)")


def parse_records(text: str) -> List[Dict[str, str]]:
    """把日志拆成若干条 when=install|final 记录（每行 key=value）。"""
    records: List[Dict[str, str]] = []
    cur: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("NOVA-GX9") and cur:
            records.append(cur)
            cur = {}
        for key, val in TOKEN_RE.findall(line):
            cur[key] = val
    if cur:
        records.append(cur)
    return records


def as_int(rec: Dict[str, str], key: str) -> Optional[int]:
    val = rec.get(key)
    if val is None:
        return None
    val = val.strip().strip(",")
    try:
        return int(val, 16) if val.lower().startswith("0x") else int(val, 10)
    except ValueError:
        return None


def phase_of(rec: Dict[str, str]) -> str:
    return rec.get("when", "?")


def pick_final(records: Sequence[Dict[str, str]]) -> Optional[Dict[str, str]]:
    finals = [r for r in records if r.get("when") == "final"]
    return finals[-1] if finals else None


def pick_install(records: Sequence[Dict[str, str]]) -> Optional[Dict[str, str]]:
    installs = [r for r in records if r.get("when") == "install"]
    return installs[-1] if installs else None


def find_ci(directory: Path, name: str) -> Optional[Path]:
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    low = name.lower()
    for entry in entries:
        if entry.is_file() and entry.name.lower() == low:
            return entry
    return None


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def find_logs(directory: Path) -> List[Path]:
    try:
        entries = [e for e in directory.iterdir() if e.is_file()]
    except OSError:
        return []
    logs = [e for e in entries if e.suffix.lower() == ".log"]
    logs.sort(key=lambda p: (p.stat().st_mtime, p.name.lower()), reverse=True)
    return logs


def parse_cfg(path: Path) -> Dict[str, str]:
    vals: Dict[str, str] = {}
    for raw in read_text(path).splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or "=" not in line:
            continue
        key, val = line.split("=", 1)
        vals[key.strip().upper()] = val.strip()
    return vals


# ---------------------------------------------------------------------------
# 判决表
# ---------------------------------------------------------------------------

@dataclass
class Row:
    item: str
    expect: str
    actual: str
    status: str       # pass / fail / pending / na
    detail: str = ""


class Verdict:
    def __init__(self, mode: Mode, target: Path):
        self.mode = mode
        self.target = target
        self.rows: List[Row] = []
        self.log_label = "未找到"

    def add(self, item: str, expect: str, actual: str, status: str,
            detail: str = "") -> None:
        self.rows.append(Row(item, expect, actual, status, detail))

    def ok(self, item: str, expect: str, actual: str, detail: str = "") -> None:
        self.add(item, expect, actual, "pass", detail)

    def fail(self, item: str, expect: str, actual: str, detail: str) -> None:
        self.add(item, expect, actual, "fail", detail)

    def pending(self, item: str, expect: str, actual: str, detail: str) -> None:
        self.add(item, expect, actual, "pending", detail)

    def na(self, item: str, actual: str, detail: str = "该模式不需要") -> None:
        self.add(item, "—", actual, "na", detail)

    def counts(self) -> Dict[str, int]:
        c = {"pass": 0, "fail": 0, "pending": 0, "na": 0}
        for row in self.rows:
            c[row.status] += 1
        return c

    def exit_code(self) -> int:
        c = self.counts()
        if c["fail"]:
            return 1
        if c["pending"]:
            return 2
        return 0


# ---------------------------------------------------------------------------
# 各项检查
# ---------------------------------------------------------------------------

def check_card_files(v: Verdict, card_dir: Path) -> None:
    """只判卡上文件；没有日志也能跑。"""
    bin_path = find_ci(card_dir, "GX9LDR.BIN")
    lang_path = find_ci(card_dir, "NOVALANG.BIN")
    cfg_path = find_ci(card_dir, "NOVAHOLD.CFG")

    has_bin = bin_path is not None
    has_cfg = cfg_path is not None

    # --- 载荷 ---
    if v.mode.payload_size is None:
        if has_bin:
            size = bin_path.stat().st_size
            v.ok("载荷 GX9LDR.BIN", "—（基线不锁载荷）", f"{size:,} B")
        else:
            v.na("载荷 GX9LDR.BIN", "未提供整卡目录")
    elif not has_bin:
        if has_cfg:
            v.pending("载荷 GX9LDR.BIN", f"{v.mode.payload_size:,} B",
                      "缺失", "卡包不完整：有 CFG 但没有 GX9LDR.BIN")
        else:
            v.na("载荷 GX9LDR.BIN", "未提供整卡目录")
    else:
        size = bin_path.stat().st_size
        expect = v.mode.payload_size
        if size == expect:
            v.ok("载荷 GX9LDR.BIN", f"{expect:,} B", f"{size:,} B")
        else:
            v.fail("载荷 GX9LDR.BIN", f"{expect:,} B", f"{size:,} B",
                   f"载荷不对：{size:,} B ≠ {expect:,} B（插错卡或拷错 BIN）")

    # --- 语言包 ---
    if not has_bin:
        v.na("语言包 NOVALANG.BIN", "未提供整卡目录")
    elif lang_path is None:
        v.fail("语言包 NOVALANG.BIN", f"{LANG_SIZE:,} B", "缺失",
               "缺新版语言包（navv4/v5 新词条需要 49,584 B）")
    else:
        size = lang_path.stat().st_size
        if size == LANG_SIZE:
            v.ok("语言包 NOVALANG.BIN", f"{LANG_SIZE:,} B", f"{size:,} B")
        else:
            v.fail("语言包 NOVALANG.BIN", f"{LANG_SIZE:,} B", f"{size:,} B",
                   "语言包不对（旧包 37,512 B 不适配 navv4/v5）")

    # --- 卡配置 ---
    if not has_cfg:
        if has_bin:
            v.fail("卡配置 NOVAHOLD.CFG", "存在且 OSDOFF/MUTEKEY 正确", "缺失",
                   "卡根缺 NOVAHOLD.CFG：载荷会走默认 OSDOFF=0，整趟飞行白跑")
        else:
            v.na("卡配置 NOVAHOLD.CFG", "未提供整卡目录")
        return

    cfg = parse_cfg(cfg_path)
    osdoff_raw = cfg.get("OSDOFF", "0")
    mute_raw = cfg.get("MUTEKEY", "0")
    keyaddr_raw = cfg.get("KEYADDR", "")
    try:
        osdoff = int(osdoff_raw, 10)
    except ValueError:
        osdoff = None
    try:
        mutekey = int(mute_raw, 10)
    except ValueError:
        mutekey = None

    expect_bits = []
    expect_bits.append(f"OSDOFF={v.mode.osd_req}" if v.mode.osd_req is not None else "OSDOFF 未要求")
    if v.mode.mute_req is not None:
        expect_bits.append(f"MUTEKEY={v.mode.mute_req}")
    elif v.mode.key in ("navv4-osdoff1", "baseline-osdoff0"):
        expect_bits.append("MUTEKEY=0/无")
    expect_txt = " ".join(expect_bits)
    actual_txt = f"OSDOFF={osdoff_raw} MUTEKEY={mute_raw}"

    problems: List[str] = []
    if v.mode.osd_req is not None and osdoff != v.mode.osd_req:
        problems.append(f"OSDOFF 应为 {v.mode.osd_req}，卡上是 {osdoff_raw}")
    if v.mode.mute_req is not None and mutekey != v.mode.mute_req:
        problems.append(f"MUTEKEY 应为 {v.mode.mute_req}，卡上是 {mute_raw}")
    if v.mode.mute_req is None and mutekey not in (0, None):
        problems.append(f"这张卡不应有 MUTEKEY={mute_raw}")
    if (mutekey == 1 or v.mode.mute_req == 1) and keyaddr_raw:
        try:
            keyaddr = int(keyaddr_raw, 16) if keyaddr_raw.lower().startswith("0x") else int(keyaddr_raw, 10)
        except ValueError:
            keyaddr = None
        if keyaddr != DEFAULT_KEYADDR:
            problems.append(f"KEYADDR={keyaddr_raw}（MUTEKEY=1 必须是 0x062191A8，否则 mute=0x47）")

    if problems:
        v.fail("卡配置 NOVAHOLD.CFG", expect_txt, actual_txt, "；".join(problems))
    else:
        v.ok("卡配置 NOVAHOLD.CFG", expect_txt, actual_txt)


def check_release(v: Verdict, final: Optional[Dict[str, str]],
                  install: Optional[Dict[str, str]]) -> None:
    if final is None:
        phase = phase_of(install) if install else "无"
        v.pending("释放 when=final", "verdict=HOOKED-THEN-RELEASED",
                  f"日志停在 when={phase}", "没有 final 记录（中途取卡/断电/只留了 install 日志）")
        return
    verdict = final.get("verdict", "缺失")
    if verdict == "HOOKED-THEN-RELEASED":
        v.ok("释放 when=final", "verdict=HOOKED-THEN-RELEASED", verdict)
    elif verdict == "REFUSE":
        why = as_int(final, "why")
        if why is None:
            v.fail("释放 when=final", "verdict=HOOKED-THEN-RELEASED", verdict,
                   "REFUSE 且日志缺 why=（拒绝原因不明）")
            return
        reason = WHY.get(why, "安装/渲染被拒绝") if why else "安装/渲染被拒绝"
        v.fail("释放 when=final", "verdict=HOOKED-THEN-RELEASED", verdict,
               f"REFUSE why=0x{why:08X} · {reason}")
    else:
        v.fail("释放 when=final", "verdict=HOOKED-THEN-RELEASED", verdict,
               f"退出没有真正释放（verdict={verdict}）")


def check_why(v: Verdict, chosen: Optional[Dict[str, str]]) -> None:
    if chosen is None:
        v.pending("安装 why", "why=0x00000000", "无日志", "没有可判的日志")
        return
    why = as_int(chosen, "why")
    if why is None:
        v.pending("安装 why", "why=0x00000000", "日志缺 why=", "日志不完整")
    elif why == 0:
        v.ok("安装 why", "why=0x00000000", "0x00000000")
    else:
        reason = WHY.get(why, "未知/载荷自定义失败码")
        v.fail("安装 why", "why=0x00000000", f"0x{why:08X}", f"失败码 {reason}")


def check_fps(v: Verdict, final: Optional[Dict[str, str]]) -> None:
    if final is None:
        v.pending("帧率 fps", "需要 final 的 frames/held_ms", "无 final 记录", "安装日志的帧数没有意义")
        return
    frames = as_int(final, "frames")
    held = as_int(final, "held_ms")
    if frames is None or held is None or held <= 0:
        v.pending("帧率 fps", "frames / (held_ms/1000)", "字段缺失或 held_ms=0", "日志数据不足")
        return
    fps = frames / (held / 1000.0)
    keys = as_int(final, "keys") or 0
    pagesw = as_int(final, "pagesw") or 0
    edits = as_int(final, "edits") or 0
    interactive = keys > 0 or pagesw > 0 or edits > 0
    actual = f"{fps:.2f} fps（{frames} 帧 / {held} ms）"

    if fps < 0.5 or fps > 60.0:
        v.pending("帧率 fps", "合理值", actual, "fps 数值异常，检查日志是否截断")
        return

    if v.mode.fps_min is not None:
        expect = f"≥ {v.mode.fps_min:.0f} fps（MUTEKEY 生效）"
        if fps >= v.mode.fps_min:
            v.ok("帧率 fps", expect, actual)
        else:
            if keys > 0:
                detail = (f"只有 {fps:.2f} fps：按键仍让相机停帧，MUTEKEY 未生效"
                          "（没装成 / 装了没命中，看 mute/mutel；mute 仍低帧用只静音卡隔离）")
            else:
                detail = f"只有 {fps:.2f} fps：即使没按键也远低于 24 fps 基线"
            v.fail("帧率 fps", expect, actual, detail)
        return

    if interactive:
        # navv4 / 基线没有静音：交互掉帧是相机的已知行为，不是这次飞行的判据。
        expect = "交互未静音：≥1.0 fps（历史 1.66–11.85）"
        if fps >= 1.0:
            v.ok("帧率 fps", expect, actual)
        else:
            v.fail("帧率 fps", expect, actual,
                   f"只有 {fps:.2f} fps，交互期几乎冻结（≥1.0 才算正常掉帧）")
    else:
        expect = f"非交互 {FPS_NONINTERACTIVE_LO:.1f}–{FPS_NONINTERACTIVE_HI:.1f} fps"
        if FPS_NONINTERACTIVE_LO <= fps <= FPS_NONINTERACTIVE_HI:
            v.ok("帧率 fps", expect, actual)
        elif fps < FPS_NONINTERACTIVE_LO:
            v.fail("帧率 fps", expect, actual,
                   f"只有 {fps:.2f} fps，低于非交互基线（疑似停帧/载荷没跑对）")
        else:
            v.pending("帧率 fps", expect, actual,
                      f"{fps:.2f} fps 高于历史基线，检查 held_ms 是否被截断")


def check_keys(v: Verdict, final: Optional[Dict[str, str]], expected: Optional[int]) -> None:
    if final is None:
        if expected is not None:
            v.pending("按键数 keys", f"{expected} 下", "无 final 记录", "没有 keys= 可判")
        else:
            v.na("按键数 keys", "无 final 记录")
        return
    keys = as_int(final, "keys")
    if keys is None:
        if expected is not None:
            v.pending("按键数 keys", f"{expected} 下", "日志缺 keys=", "日志不完整")
        else:
            v.na("按键数 keys", "日志无 keys= 字段（DISPHOLD）")
        return
    if expected is None:
        v.ok("按键数 keys", "未指定（--keys N 可判）", f"{keys} 下", "仅记录")
    elif keys == expected:
        v.ok("按键数 keys", f"{expected} 下", f"{keys} 下")
    else:
        v.fail("按键数 keys", f"{expected} 下", f"{keys} 下",
               f"只识别到 {keys} 下（期望 {expected}）：漏按/多按，或按键链路丢事件")


def check_pages(v: Verdict, final: Optional[Dict[str, str]]) -> None:
    if not v.mode.nav_pages:
        if final is not None and final.get("pages") is not None:
            v.ok("菜单页数", "—（基线不要求）", f"pages={final.get('pages')}")
        else:
            v.na("菜单页数", "该模式不要求")
        v.na("翻页 pagesw", "该模式不要求")
        return

    if final is None:
        v.pending("菜单页数", "6 页（page 0..5）", "无 final 记录", "没有 pages= 可判")
        v.pending("翻页 pagesw", "pagesw>0", "无 final 记录", "没有 pagesw= 可判")
        return

    pages = as_int(final, "pages")
    page = as_int(final, "page")
    pagesw = as_int(final, "pagesw")

    if pages is None or page is None:
        v.pending("菜单页数", "6 页（page 0..5）", "日志缺 pages=/page=",
                  "载荷可能不是 navv4/v5，或日志不完整")
    elif pages != 6:
        v.fail("菜单页数", "6 页（page 0..5）", f"pages={pages} page={page}",
               f"只有 {pages} 页：插错载荷（v3 是 4 页）")
    elif not (0 <= page <= 5):
        v.fail("菜单页数", "6 页（page 0..5）", f"pages={pages} page={page}",
               f"page={page} 越界")
    else:
        v.ok("菜单页数", "6 页（page 0..5）", f"pages={pages} page={page}")

    if pagesw is None:
        v.pending("翻页 pagesw", "pagesw>0", "日志缺 pagesw=", "日志不完整")
    elif pagesw > 0:
        v.ok("翻页 pagesw", "pagesw>0（←/→ 走过重排路径）", f"pagesw={pagesw}")
    else:
        v.pending("翻页 pagesw", "pagesw>0", "pagesw=0",
                  "这次没有翻页：6 页菜单未验证（清单要求 →×5、←×5）")


def check_osd(v: Verdict, final: Optional[Dict[str, str]],
              install: Optional[Dict[str, str]]) -> None:
    chosen = final if final is not None else install
    if chosen is None:
        if v.mode.osd_req is not None:
            v.pending("OSD 关断", f"osdreq={v.mode.osd_req}", "无日志", "没有 OSDOFF 字段")
        else:
            v.na("OSD 关断", "无日志")
        return

    req = as_int(chosen, "osdreq")
    if req is None:
        if v.mode.osd_req is not None:
            v.pending("OSD 关断", f"osdreq={v.mode.osd_req} → osdoff={v.mode.osd_req}",
                      "日志无 OSDOFF 字段", "跑的不是 navv4/navv5，或日志不完整")
        else:
            v.na("OSD 关断", "日志无 OSDOFF 字段（DISPHOLD）")
            v.na("OSD 影子字 bit0", "日志无 osd0 字段")
            return

    if v.mode.osd_req is not None and req != v.mode.osd_req:
        v.fail("OSD 关断", f"osdreq={v.mode.osd_req}", f"osdreq={req}",
               f"这张卡/这个载荷的 OSDOFF 请求值不对（应为 {v.mode.osd_req}）")
        return
    if v.mode.osd_req is None and req == 1:
        v.fail("OSD 关断", "该模式 OSDOFF=0", "osdreq=1",
               "日志来自 OSDOFF=1 的载荷，但这次按基线判：插错卡或 --expect 选错")
        return

    osdoff = as_int(chosen, "osdoff")
    osdst = as_int(chosen, "osdst")
    osdarm = as_int(chosen, "osdarm")
    osd0 = as_int(chosen, "osd0")

    if req == 1:
        expect = "osdreq=1 → osdoff=1，osdst=0"
        dst_txt = f"0x{osdst:02X}" if osdst is not None else "—"
        actual = f"osdreq=1 osdoff={osdoff} osdst={dst_txt} osdarm={osdarm}"
        if osdoff is None:
            v.pending("OSD 关断", expect, "日志缺 osdoff=", "日志不完整")
            return
        if osdoff != 1:
            code = f" osdst=0x{osdst:02X}" if osdst is not None else ""
            reason = OSD_WHY.get(osdst, "OSD 安装未通过") if osdst is not None else "OSD 安装未通过"
            v.fail("OSD 关断", expect, actual, f"osdoff=0{code} · {reason}（网格不会消失）")
            v.pending("OSD 影子字 bit0", "0（关断）", "未关断，没有关断值",
                      "OSD 安装失败，先看上一行的 osdst 原因")
            return
        elif osdst is None:
            v.pending("OSD 关断", expect, "日志缺 osdst=", "日志不完整")
        elif osdst != 0:
            reason = OSD_WHY.get(osdst, "OSD 状态码非 0")
            v.fail("OSD 关断", expect, actual, f"osdst=0x{osdst:02X} · {reason}")
        else:
            v.ok("OSD 关断", expect, actual)

        # install 日志（如果留档了）里的影子字必须是关断值；final 先 disarm 再写日志。
        if install is not None and final is not None:
            i_req = as_int(install, "osdreq")
            i_off = as_int(install, "osdoff")
            i_arm = as_int(install, "osdarm")
            i_0 = as_int(install, "osd0")
            if i_req == 1 and i_off == 1:
                if i_arm is None:
                    v.pending("OSD 影子字 bit0（安装期）", "osdarm=1 且 bit0=0",
                              "日志缺 osdarm=", "日志不完整")
                elif i_arm != 1:
                    v.fail("OSD 影子字 bit0（安装期）", "osdarm=1 且 bit0=0",
                           f"osdarm={i_arm}", "安装日志显示 OSD 过滤器没有武装")
                elif i_0 is None:
                    v.pending("OSD 影子字 bit0（安装期）", "osdarm=1 且 bit0=0",
                              "日志缺 osd0=", "日志不完整")
                elif (i_0 & 1) == 0:
                    v.ok("OSD 影子字 bit0（安装期）", "osdarm=1 且 bit0=0",
                         f"osd0=0x{i_0:08X}（bit0=0, osdarm=1）")
                else:
                    v.fail("OSD 影子字 bit0（安装期）", "osdarm=1 且 bit0=0",
                           f"osd0=0x{i_0:08X}（bit0=1）",
                           "安装日志显示影子字仍为使能态，网格其实没关掉")

        # 影子字 bit0：final 的 0/1 分别表示仍关断/已还原，两者都不算失败。
        if osd0 is None:
            v.pending("OSD 影子字 bit0", "0（关断）/ 1（退出已还原）", "日志缺 osd0=", "日志不完整")
        elif osd0 == 0:
            v.fail("OSD 影子字 bit0", "0（关断）/ 1（退出已还原）", "osd0=0x00000000",
                   "影子字读成 0：OSD 路径没有真正生效")
        elif osd0 & 1:
            if phase_of(chosen) == "install" and osdarm == 1:
                v.fail("OSD 影子字 bit0", "install 期 bit0=0", f"osd0=0x{osd0:08X}（bit0=1）",
                       "安装期影子字仍为使能态，网格没关掉")
            else:
                v.ok("OSD 影子字 bit0", "0（关断）/ 1（退出已还原）",
                     f"osd0=0x{osd0:08X}（bit0=1，退出已还原）")
        else:
            v.ok("OSD 影子字 bit0", "0（关断）/ 1（退出已还原）",
                 f"osd0=0x{osd0:08X}（bit0=0）")

        if final is not None:
            if osdarm is None:
                v.pending("OSD 退出解除", "osdarm=0", "日志缺 osdarm=", "日志不完整")
            elif osdarm == 0:
                v.ok("OSD 退出解除", "osdarm=0", "osdarm=0")
            else:
                v.fail("OSD 退出解除", "osdarm=0", "osdarm=1",
                       "退出时 OSD 过滤器仍武装：网格可能继续被压掉，重启相机确认")
    else:
        expect = "osdreq=0 → osdoff=0"
        actual = f"osdreq=0 osdoff={osdoff} osd0={'0x%08X' % osd0 if osd0 is not None else '—'}"
        if osdoff != 0:
            v.fail("OSD 关断", expect, actual, "没有请求关 OSD，却把网格关了")
        elif osd0 is not None and (osd0 & 1):
            v.fail("OSD 影子字 bit0", "bit0=0（不关）", f"osd0=0x{osd0:08X}（bit0=1）",
                   "osdreq=0 时影子字却处于关断态")
        else:
            v.ok("OSD 关断", expect, actual)


def check_mute(v: Verdict, final: Optional[Dict[str, str]],
               install: Optional[Dict[str, str]]) -> None:
    chosen = final if final is not None else install
    if chosen is None:
        if v.mode.mute_req is not None:
            v.pending("静音安装", f"mutereq={v.mode.mute_req}", "无日志", "没有 MUTEKEY 字段")
        else:
            v.na("静音安装", "无日志")
            v.na("静音释放", "无日志")
        return

    mutereq = as_int(chosen, "mutereq")
    if mutereq is None:
        if v.mode.mute_req is not None:
            v.pending("静音安装", f"mutereq={v.mode.mute_req} → mute=1",
                      "日志无 mute 字段", "跑的不是 navv5，或日志不完整")
            v.pending("静音释放", "mutel=1", "日志无 mutel 字段", "日志不完整")
        else:
            v.na("静音安装", "无 mute 字段（navv4 无此功能）")
            v.na("静音释放", "日志无 mute 字段")
        return

    if v.mode.mute_req is None and mutereq == 1:
        v.fail("静音安装", "该模式没有 MUTEKEY", "mutereq=1",
               "日志来自 navv5，但这次按 navv4/基线判：插错卡或 --expect 选错")
        return

    mute = as_int(chosen, "mute")
    mute_txt = f"0x{mute:02X}" if mute is not None and mute > 1 else str(mute)
    actual = f"mutereq={mutereq} mute={mute_txt}"

    if v.mode.mute_req is not None and mutereq != v.mode.mute_req:
        v.fail("静音安装", f"mutereq={v.mode.mute_req} → mute=1", actual,
               f"mutereq 应为 {v.mode.mute_req}（卡片 MUTEKEY 配错）")
        return

    if mutereq == 1:
        if mute is None:
            v.pending("静音安装", "mutereq=1 → mute=1", "日志缺 mute=", "日志不完整")
        elif mute == 1:
            v.ok("静音安装", "mutereq=1 → mute=1", actual)
        elif mute in MUTE_WHY:
            v.fail("静音安装", "mutereq=1 → mute=1", actual,
                   MUTE_WHY[mute])
        elif mute == 0:
            v.fail("静音安装", "mutereq=1 → mute=1", actual,
                   "从未安装（站点没写成）：按键仍会卡")
        else:
            v.fail("静音安装", "mutereq=1 → mute=1", actual,
                   f"未知拒绝码 0x{mute:02X}")

        mutel = as_int(chosen, "mutel")
        if mute != 1:
            # install 失败/拒绝：一个字节都没写，mutel=0 正是预期（README §5）。
            if mutel not in (0, None):
                v.fail("静音释放", "未安装 → mutel=0", f"mutel={mutel}",
                       "从未安装却报告释放过")
            else:
                v.ok("静音释放", "未安装 → mutel=0（无需还原）", f"mutel={mutel}")
        elif final is None:
            v.pending("静音释放", "mutel=1（退出已还原）", "日志停在 install", "没有退出记录")
        elif mutel is None:
            v.pending("静音释放", "mutel=1（退出已还原）", "日志缺 mutel=", "日志不完整")
        elif mutel == 1:
            v.ok("静音释放", "mutel=1（退出已还原）", "mutel=1")
        else:
            v.fail("静音释放", "mutel=1（退出已还原）", f"mutel={mutel}",
                   "退出时没还原按键站点：先关机重启，别再插这张卡")
    else:
        # MUTEKEY=0：五个字段应保持常量，站点一个字节都不该写
        if mute not in (0, None):
            v.fail("静音安装", "mutereq=0 → mute=0", actual,
                   "没请求静音却有安装记录")
        else:
            v.ok("静音安装", "mutereq=0 → mute=0", actual)
        mutel = as_int(chosen, "mutel")
        if mutel not in (0, None):
            v.fail("静音释放", "mutereq=0 → mutel=0", f"mutel={mutel}",
                   "没装过却报告释放过")
        else:
            v.ok("静音释放", "mutereq=0 → mutel=0", f"mutel={mutel}")


def check_persist(v: Verdict, card_dir: Path, has_log: bool,
                  card_context: bool = True) -> None:
    if not v.mode.persist:
        if find_ci(card_dir, "NOVAUI.CFG"):
            check_config_content(v, card_dir)
        else:
            v.na("保存 NOVAUI.CFG", "该模式不要求")
        return

    if not card_context:
        v.na("保存 NOVAUI.CFG", "只给了日志文件，没有卡根目录可查")
        return

    cfg = find_ci(card_dir, "NOVAUI.CFG")
    if cfg is None:
        if has_log:
            v.fail("保存 NOVAUI.CFG", "存在（44 B，四行，ACCENT=1）", "缺失",
                   "退出后没有生成 NOVAUI.CFG：SET 确认没有落盘（保存闭环失败）")
        else:
            v.pending("保存 NOVAUI.CFG", "存在（44 B，四行，ACCENT=1）", "尚未生成",
                      "飞行前拷卡时没有这个文件属正常；飞行后再判")
        return
    check_config_content(v, card_dir)


def check_config_content(v: Verdict, card_dir: Path) -> None:
    path = find_ci(card_dir, "NOVAUI.CFG")
    if path is None:
        return
    raw = path.read_bytes()
    text = raw.decode("latin-1", errors="replace")
    size = len(raw)
    vals: Dict[str, int] = {}
    bad: List[str] = []
    limits = {"LANG_IDX": 19, "MENU_STYLE": 1, "S9_GUIDE": 1, "ACCENT": 3}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().upper()
        if key not in limits:
            continue
        try:
            num = int(val.strip(), 10)
        except ValueError:
            bad.append(f"{key}={val.strip()} 不是数字")
            continue
        if not (0 <= num <= limits[key]):
            bad.append(f"{key}={num} 越界（0..{limits[key]}）")
        vals[key] = num

    missing = [k for k in limits if k not in vals]
    expect = "44 B；四行；ACCENT=1"
    actual = (f"{size} B；" +
              " ".join(f"{k}={vals[k]}" for k in ("LANG_IDX", "MENU_STYLE", "S9_GUIDE", "ACCENT")
                       if k in vals))
    if missing:
        v.fail("保存 NOVAUI.CFG", expect, actual,
               "缺字段：" + ", ".join(missing))
    elif bad:
        v.fail("保存 NOVAUI.CFG", expect, actual, "；".join(bad))
    elif vals.get("ACCENT") != 1 and v.mode.persist:
        v.fail("保存 NOVAUI.CFG", expect, actual,
               f"ACCENT={vals.get('ACCENT')}：颜色没保存成红色（清单要求 ↓ 一次后 ACCENT=1）")
    elif size != 44:
        v.ok("保存 NOVAUI.CFG", expect, actual, f"含附加行/注释（{size} B），四键合法")
    else:
        v.ok("保存 NOVAUI.CFG", expect, actual)


def check_edit_chain(v: Verdict, final: Optional[Dict[str, str]]) -> None:
    if not v.mode.persist:
        return
    if final is None:
        v.pending("改值链路", "edits≥1", "无 final 记录", "没有 edits= 可判")
        return
    edits = as_int(final, "edits")
    if edits is None:
        v.pending("改值链路", "edits≥1", "日志缺 edits=", "日志不完整")
    elif edits >= 1:
        v.ok("改值链路", "edits≥1（SET/↓ 生效）", f"edits={edits}")
    else:
        v.fail("改值链路", "edits≥1（SET/↓ 生效）", "edits=0",
               "一次改值都没记录：SET/↓ 没生效，或根本没做 4 步")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def build_verdict(target: Path, mode: Mode, expected_keys: Optional[int]) -> Verdict:
    v = Verdict(mode, target)
    is_dir = target.is_dir()
    card_dir = target if is_dir else target.parent
    card_context = is_dir or any(
        find_ci(card_dir, name) is not None
        for name in ("GX9LDR.BIN", "NOVAHOLD.CFG", "NOVAUI.CFG", "NOVALANG.BIN")
    )

    check_card_files(v, card_dir)

    if is_dir:
        primary = find_ci(card_dir, "NOVAHOLD.LOG")
        logs: List[Path] = [primary] if primary is not None else find_logs(card_dir)
    else:
        logs = [target]
    records: List[Dict[str, str]] = []
    used_logs: List[str] = []
    for log in logs:
        recs = parse_records(read_text(log))
        if recs:
            records.extend(recs)
            used_logs.append(log.name)

    has_log = bool(used_logs)
    v.log_label = ", ".join(used_logs) if used_logs else "未找到"
    if not has_log:
        if is_dir and logs:
            v.pending("飞行日志 NOVAHOLD.LOG", "含 when=final 的记录",
                      f"找到 {len(logs)} 个 .LOG 但都解析不出 when=", "日志损坏或不是本工具认识的格式")
        else:
            v.pending("飞行日志 NOVAHOLD.LOG", "含 when=final 的记录", "未找到",
                      "只判卡上文件；插卡飞行后再跑一次")
        check_persist(v, card_dir, has_log=False, card_context=card_context)
        return v

    final = pick_final(records)
    install = pick_install(records)
    chosen = final if final is not None else (records[-1] if records else None)

    check_release(v, final, install)
    check_why(v, chosen)
    check_fps(v, final)
    check_keys(v, final, expected_keys)
    check_pages(v, final)
    check_osd(v, final, install)
    check_mute(v, final, install)
    check_persist(v, card_dir, has_log=True, card_context=card_context)
    check_edit_chain(v, final)
    return v


def disp_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def wrap_display(text: str, limit: int) -> List[str]:
    if limit <= 0 or disp_width(text) <= limit:
        return [text]
    lines: List[str] = []
    cur = ""
    width = 0
    for ch in text:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if width + cw > limit and cur:
            lines.append(cur)
            cur = ch
            width = cw
        else:
            cur += ch
            width += cw
    if cur:
        lines.append(cur)
    return lines


def pad(text: str, width: int) -> str:
    return text + " " * max(0, width - disp_width(text))


def conclusion(row: Row) -> str:
    if row.status == "fail":
        return "失败：" + (row.detail or row.actual)
    if row.status == "pending":
        return "待定：" + (row.detail or "数据不足")
    if row.status == "na":
        return "不需要" + (f"：{row.detail}" if row.detail and row.detail != "该模式不需要" else "")
    return "通过" + (f"：{row.detail}" if row.detail else "")


def render(v: Verdict) -> str:
    headers = ("检查项", "期望", "实际", "结论")
    body = [(r.item, r.expect, r.actual, conclusion(r)) for r in v.rows]
    caps = (30, 32, 38, 56)
    widths = []
    for i in range(4):
        longest = max([disp_width(headers[i])] + [disp_width(row[i]) for row in body])
        widths.append(min(max(longest, disp_width(headers[i])), caps[i]))

    out: List[str] = []
    out.append("=" * (sum(widths) + 6))
    out.append(f"NOVA-GX9 回归判决 · {v.mode.title}")
    out.append(f"输入: {v.target}")
    out.append(f"日志: {v.log_label}")
    out.append(f"模式: {v.mode.key}")
    out.append("=" * (sum(widths) + 6))
    out.append("  ".join(pad(headers[i], widths[i]) for i in range(4)).rstrip())
    out.append("  ".join("-" * widths[i] for i in range(4)))
    for row in body:
        wrapped = [wrap_display(cell, widths[i]) for i, cell in enumerate(row)]
        height = max(len(cell) for cell in wrapped)
        for line_no in range(height):
            parts = []
            for i in range(4):
                cell = wrapped[i][line_no] if line_no < len(wrapped[i]) else ""
                parts.append(pad(cell, widths[i]))
            out.append("  ".join(parts).rstrip())

    counts = v.counts()
    code = v.exit_code()
    if code == 0:
        verdict = "通过"
    elif code == 1:
        verdict = "失败"
    else:
        verdict = "数据不足（待定）"
    out.append("-" * (sum(widths) + 6))
    out.append(f"共 {len(v.rows)} 项：通过 {counts['pass']} / 失败 {counts['fail']} / "
               f"待定 {counts['pending']} / 不需要 {counts['na']}")
    out.append(f"判决: {verdict}    退出码: {code}")
    if counts["fail"]:
        out.append("")
        out.append("需要处理：")
        for row in v.rows:
            if row.status == "fail":
                out.append(f"  - {row.item}: {row.detail or row.actual}")
    return "\n".join(out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    # The table is Chinese; force UTF-8 so the output is pasteable regardless of the
    # Windows console code page (cmd.exe users can `chcp 65001` first).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(
        description="把真机日志 + 卡上文件判成 通过/失败/待定（不碰相机）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python tests/verdict_flight.py \"D:/卡/GX9卡-navv4-OSDOFF1\" --expect navv4-osdoff1 --keys 14\n"
               "  python tests/verdict_flight.py \"out/hwlogs/20261208/joint-12step-60s.LOG\" --expect baseline-osdoff0 --keys 17",
    )
    parser.add_argument("target", help="卡根目录，或单个日志文件")
    parser.add_argument("--expect", required=True, choices=sorted(MODES),
                        help="这次插的是哪张卡")
    parser.add_argument("--keys", type=int, default=None,
                        help="这次实际按了几下（不传则只记录 keys=，不判对错）")
    args = parser.parse_args(argv)

    target = Path(args.target)
    if not target.exists():
        print(f"输入不存在: {target}", file=sys.stderr)
        return 2
    if args.keys is not None and args.keys < 0:
        print("--keys 不能是负数", file=sys.stderr)
        return 2

    v = build_verdict(target, MODES[args.expect], args.keys)
    print(render(v))
    return v.exit_code()


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
