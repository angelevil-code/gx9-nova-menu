#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_verdict_flight.py -- verdict_flight.py 的回归测试（标准库 unittest）。

用 evidence/hwlogs（若存在）与 out/hwlogs 里的真机日志当输入，断言已知结果判对；
再用临时目录造 navv5 的通过/失败日志，断言负向用例真的 FAIL。

跑法:
    python -m unittest tests.test_verdict_flight -v
    python tests/test_verdict_flight.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = Path(__file__).resolve().parent / "verdict_flight.py"

def real_log(*parts: str) -> Path:
    """优先 evidence/hwlogs（如果这份工作区有），否则用 out/hwlogs。"""
    for base in (ROOT / "evidence" / "hwlogs", ROOT / "out" / "hwlogs"):
        candidate = base.joinpath(*parts)
        if candidate.exists():
            return candidate
    return ROOT / "out" / "hwlogs" / Path(*parts)


L1_LOG = real_log("20261206", "L1-DISPHOLD.LOG")
JOINT_LOG = real_log("20261208", "joint-12step-60s.LOG")


def nav_log(
    phase: str = "final",
    verdict: str = "HOOKED-THEN-RELEASED",
    why: str = "0x00000000",
    frames: int = 1200,
    held_ms: int = 60000,
    keys: int = 14,
    pages: int = 6,
    page: int = 0,
    pagesw: int = 10,
    edits: int = 1,
    osdreq: int | None = 1,
    osdoff: int | None = 1,
    osdarm: int | None = 0,
    osdst: int = 0,
    osd0: int | None = 0x41,
    mutereq: int | None = 1,
    mute: int = 1,
    mutel: int = 1,
) -> str:
    """拼一份与 navanav.c log_emit() 同形的日志。"""
    lines = [
        f"NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00032E4C when={phase} verdict={verdict} "
        f"why={why} cfg=20 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=1",
        "rec=0x07F98198 surf=0x0977A200 idx=0 idxflips=0 w=1280 h=720 stride=5120 "
        "front=0x09A2C800 back=0x09DB0800 mfb=0x09DB0800/0x09A2C800",
        f"frames={frames} suppressed={max(frames - 1, 0)} passed=1 skip=0 eglw={max(frames - 1, 0)} "
        "rerenders=0 intact=12/12 repairs=0 rep_bands=0 composed=1 panelw=864 "
        f"waited=0 held_ms={held_ms} band0=0xB5126720",
        "ui=Overlays rows=4 sel=3 tw=1758",
        "nav keyaddr=0x062191A8 keybad=0 "
        f"keys={keys} sel=3 fullsel=1 fullval=0 page={page} pages={pages} fullpage=0 "
        f"pagesw={pagesw} scrolls=0 keyreads=99 redraws=14 navbands=18 mode=NAV val=1 "
        f"edits={edits} editbands=9 "
        "m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000480 "
        "m_afae=0x00000400 m_prev=0x00000040 m_next=0x00000020",
    ]
    if osdreq is not None:
        dst = f"0x{osdst:02X}" if osdst > 1 else str(osdst)
        zero = f"0x{osd0:08X}" if osd0 is not None else "0x00000000"
        arm = "" if osdarm is None else f" osdarm={osdarm}"
        lines.append(f"osdreq={osdreq} osdoff={osdoff} osdst={dst}{arm} osd0={zero}")
    if mutereq is not None:
        mute_txt = f"0x{mute:02X}" if mute > 1 else str(mute)
        mutest = "0xB085B530" if mute == 1 else "0x00000000"
        muteq = 1 if mute == 1 else 0
        lines.append(
            f"mutereq={mutereq} mute={mute_txt} mutest={mutest} muteq={muteq} mutel={mutel}"
        )
    return "\n".join(lines) + "\n"


def cfg_text(osdoff: int = 1, mutekey: int | None = None,
             keyaddr: str = "0x062191A8") -> str:
    lines = [
        "# GX9 navv4/navv5 card",
        "HOOK=1",
        "DRAW=1",
        "PROBE=0",
        "INTACT=1",
        "REPAIR=1",
        "FRAMES=6000",
        "HOLD=0",
        "SETTLE=3000",
        "RERENDER=0",
        "PAGE=0",
        "SEL=3",
        f"OSDOFF={osdoff}",
    ]
    if mutekey is not None:
        lines.append(f"MUTEKEY={mutekey}")
    lines.append(f"KEYADDR={keyaddr}")
    return "\n".join(lines) + "\n"


def ui_cfg(accent: int = 1) -> bytes:
    return (
        f"LANG_IDX=1\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT={accent}\n"
    ).encode("ascii")


class VerdictFlightTest(unittest.TestCase):
    def run_tool(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    def make_card(self, *, payload: int | None = 208460, lang: int | None = 49584,
                  cfg: str | None = None, accent: int | None = 1,
                  log: str | None = None) -> Path:
        d = Path(tempfile.mkdtemp(prefix="vf-"))
        self.addCleanup(shutil.rmtree, d, True)
        if payload is not None:
            (d / "GX9LDR.BIN").write_bytes(b"\0" * payload)
        if lang is not None:
            (d / "NOVALANG.BIN").write_bytes(b"\0" * lang)
        if cfg is not None:
            (d / "NOVAHOLD.CFG").write_bytes(cfg.encode("ascii"))
        if accent is not None:
            (d / "NOVAUI.CFG").write_bytes(ui_cfg(accent))
        if log is not None:
            (d / "NOVAHOLD.LOG").write_bytes(log.encode("ascii"))
        return d

    # ------------------------------------------------------------------
    # 真机日志（已知结果）
    # ------------------------------------------------------------------

    def test_real_l1_displayhold_baseline(self):
        """L1-DISPHOLD：非交互 195 帧 / 8023 ms ≈ 24.3 fps，无 OSDOFF 字段。"""
        self.assertTrue(L1_LOG.exists(), f"缺真机日志 {L1_LOG}")
        r = self.run_tool(str(L1_LOG), "--expect", "baseline-osdoff0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("24.31 fps", r.stdout)
        self.assertIn("日志无 OSDOFF 字段", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_real_joint_12step_interactive(self):
        """joint-12step-60s：交互未静音 100 帧 / 60370 ms ≈ 1.66 fps，keys=17。"""
        self.assertTrue(JOINT_LOG.exists(), f"缺真机日志 {JOINT_LOG}")
        r = self.run_tool(str(JOINT_LOG), "--expect", "baseline-osdoff0", "--keys", "17")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1.66 fps", r.stdout)
        self.assertIn("17 下", r.stdout)
        self.assertIn("pages=4", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_evidence_hwlogs_copy_runs(self):
        """开源镜像里的 evidence/hwlogs 平铺副本也要能直接喂给工具。"""
        ev = ROOT.parent / "gx9-nova-menu" / "evidence" / "hwlogs"
        if not ev.exists():
            self.skipTest("没有 ../gx9-nova-menu/evidence/hwlogs")
        for name, expect in (
            ("L1-DISPHOLD.LOG", "24.31 fps"),
            ("joint-12step-60s.LOG", "1.66 fps"),
        ):
            log = ev / name
            self.assertTrue(log.exists(), f"缺证据日志 {log}")
            r = self.run_tool(str(log), "--expect", "baseline-osdoff0")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(expect, r.stdout)

    def test_real_install_only_log_is_pending(self):
        """install-only 日志（相机在退出前被取卡/挂起）不能判通过，应 exit 2。"""
        log = ROOT / "out" / "hwlogs" / "20261208-v2-installonly.LOG"
        if not log.exists():
            self.skipTest("没有 install-only 真机日志")
        r = self.run_tool(str(log), "--expect", "baseline-osdoff0")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("日志停在 when=install", r.stdout)
        self.assertIn("没有 final 记录", r.stdout)

    # ------------------------------------------------------------------
    # 构造的 navv5 通过用例
    # ------------------------------------------------------------------

    def test_fake_navv5_full_passes(self):
        card = self.make_card(
            cfg=cfg_text(osdoff=1, mutekey=1),
            log=nav_log(),
        )
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("20.00 fps", r.stdout)
        self.assertIn("mutel=1", r.stdout)
        self.assertIn("44 B", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_fake_navv5_final_osd0_bit0_zero_passes(self):
        """任务书指定的假日志：final 里 osd0=0x…40（bit0=0）也要判通过。"""
        card = self.make_card(
            cfg=cfg_text(osdoff=1, mutekey=1),
            log=nav_log(osd0=0x40),
        )
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("osd0=0x00000040（bit0=0）", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_fake_navv5_install_plus_final_osd_phases(self):
        """有 install+final 两条时，安装期 bit0 必须 0，退出期 1 表示已还原。"""
        log = (
            nav_log(phase="install", verdict="HOOKED", frames=1, held_ms=56,
                    keys=0, pagesw=0, edits=0, osdarm=1, osd0=0x40,
                    mutereq=1, mute=1, mutel=0)
            + nav_log(phase="final", osdarm=0, osd0=0x41)
        )
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), log=log)
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OSD 影子字 bit0（安装期）", r.stdout)
        self.assertIn("osd0=0x00000040（bit0=0", r.stdout)
        self.assertIn("退出已还原", r.stdout)

    def test_fake_navv5_install_bit0_one_fails(self):
        """安装期 bit0=1（网格没关掉）必须失败，即使 final 看起来正常。"""
        log = (
            nav_log(phase="install", verdict="HOOKED", frames=1, held_ms=56,
                    keys=0, pagesw=0, edits=0, osdarm=1, osd0=0x41,
                    mutereq=1, mute=1, mutel=0)
            + nav_log(phase="final", osdarm=0, osd0=0x41)
        )
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), log=log)
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("安装日志显示影子字仍为使能态", r.stdout)

    def test_fake_navv4_osdoff1_passes_without_mute_fields(self):
        card = self.make_card(
            payload=207472,
            cfg=cfg_text(osdoff=1, mutekey=None),
            log=nav_log(frames=300, held_ms=60000, mutereq=None, osdarm=0, osd0=0x41),
        )
        r = self.run_tool(str(card), "--expect", "navv4-osdoff1", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("navv4 无此功能", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_fake_navv5_muteonly_passes(self):
        card = self.make_card(
            cfg=cfg_text(osdoff=0, mutekey=1),
            log=nav_log(frames=1320, held_ms=60000, osdreq=0, osdoff=0,
                        osdarm=0, osd0=0),
        )
        r = self.run_tool(str(card), "--expect", "navv5-muteonly", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("22.00 fps", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    # ------------------------------------------------------------------
    # 负向用例：必须真的 FAIL
    # ------------------------------------------------------------------

    def test_fail_mute_0x47_and_osd_install(self):
        """mute=0x47（KEYADDR 不匹配）+ osdreq=1 但 osdoff=0 → FAIL 并指出原因。"""
        card = self.make_card(
            cfg=cfg_text(osdoff=1, mutekey=1, keyaddr="0x06219200"),
            log=nav_log(osdoff=0, osdst=0x31, osd0=0,
                        mutereq=1, mute=0x47, mutel=0),
        )
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("0x47", r.stdout)
        self.assertIn("KEYADDR 不匹配", r.stdout)
        self.assertIn("osdst=0x31", r.stdout)
        self.assertIn("需要处理", r.stdout)

    def test_fail_navv5_fps_six(self):
        """navv5 全开 fps≈6 → FAIL，指出 MUTEKEY 没生效。"""
        card = self.make_card(
            cfg=cfg_text(osdoff=1, mutekey=1),
            log=nav_log(frames=360, held_ms=60000),
        )
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("6.00 fps", r.stdout)
        self.assertIn("≥ 18 fps", r.stdout)
        self.assertIn("MUTEKEY 未生效", r.stdout)

    def test_fail_refuse_reports_why(self):
        card = self.make_card(
            cfg=cfg_text(osdoff=1, mutekey=1),
            log=nav_log(verdict="REFUSE", why="0x00000021"),
        )
        r = self.run_tool(str(card), "--expect", "navv5-full")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("REFUSE why=0x00000021", r.stdout)
        self.assertIn("funnel", r.stdout)

    def test_fail_keys_mismatch(self):
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), log=nav_log(keys=14))
        r = self.run_tool(str(card), "--expect", "navv5-full", "--keys", "15")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("只识别到 14 下", r.stdout)

    def test_fail_wrong_payload_size(self):
        card = self.make_card(payload=207472, cfg=cfg_text(osdoff=1, mutekey=1),
                              log=nav_log())
        r = self.run_tool(str(card), "--expect", "navv5-full")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("载荷不对", r.stdout)
        self.assertIn("208,460", r.stdout)

    def test_fail_pages_four(self):
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), log=nav_log(pages=4))
        r = self.run_tool(str(card), "--expect", "navv5-full")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("只有 4 页", r.stdout)

    # ------------------------------------------------------------------
    # 保存 / 数据不足 / 只判卡
    # ------------------------------------------------------------------

    def test_fail_missing_novaui_after_flight(self):
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), accent=None,
                              log=nav_log())
        r = self.run_tool(str(card), "--expect", "navv5-full")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("保存闭环失败", r.stdout)

    def test_fail_bad_accent(self):
        card = self.make_card(cfg=cfg_text(osdoff=1, mutekey=1), accent=0,
                              log=nav_log())
        r = self.run_tool(str(card), "--expect", "navv5-full")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ACCENT=0", r.stdout)

    def test_log_only_file_path_skips_card_checks(self):
        """只给一个 NOVAHOLD.LOG 时，卡文件/保存项应显示“不需要”，不能误判失败。"""
        d = Path(tempfile.mkdtemp(prefix="vf-log-"))
        self.addCleanup(shutil.rmtree, d, True)
        log = d / "NOVAHOLD.LOG"
        log.write_bytes(nav_log().encode("ascii"))
        r = self.run_tool(str(log), "--expect", "navv5-full", "--keys", "14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("没有卡根目录可查", r.stdout)
        self.assertIn("判决: 通过", r.stdout)

    def test_no_log_card_is_data_insufficient(self):
        """只判卡上文件：卡备好了但还没飞 → 全部文件通过，整体待定（exit 2）。"""
        card = self.make_card(payload=207472, cfg=cfg_text(osdoff=1, mutekey=None),
                              accent=None, log=None)
        r = self.run_tool(str(card), "--expect", "navv4-osdoff1")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("未找到", r.stdout)
        self.assertIn("207,472 B", r.stdout)
        self.assertIn("退出码: 2", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
