#!/usr/bin/env python3
"""mk_cards_navv12.py -- build the two navv12 desktop cards from out/.

The card contract (novahold's, unchanged): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  navv12 ships a SEALED GX9LDR.BIN (raw + 40 B GX9S trailer) and
navv11's language pack, byte for byte -- navv12 adds no string to the catalogue.

  GX9卡-navv12-UI队列   REAL=1 P9REAL=1 UIHOOK=1 UIQ=1: navv11's 13 pages, and the page 0 / page 9
                        level-2 commit now runs as a JOB IN THE CAMERA'S OWN UI TASK (the upstream
                        native.c shape) instead of from the swap-hook context.
  GX9卡-navv12-对照     REAL=0, UI off: the same image with every navv12 addition off -- navv11
                        byte for byte.

The two cards differ in REAL= and in the two UI keys, on purpose: the control card must be the
navv11-equivalent flight AND must not install the UI hook (so a control flight really touches
nothing).  The UI card is the one that answers "does the commit work from the UI task?".

Every card is validated with port/gx9/check_card_cfg.py (PASS required) and the sealed BIN with
kit/payload_seal.py verify (PASS required).  Cards are created fresh; an existing different card is
left alone unless --force.

usage: python port/gx9/navv12/mk_cards_navv12.py [--desktop DIR] [--force]
exit 0 = both cards written and validated.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV12.BIN"
PACK = OUT / "NOVALANG_NAVV12.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv12 {which}: navv11 + the camera UI-task job queue; UIHOOK=1/UIQ=1 = jobs run in the UI task
# control card: REAL=0 + UIHOOK=0 UIQ=0 -> no hook, no wake, navv11 behaviour byte for byte
HOOK=1
DRAW=1
PROBE=0
INTACT=1
REPAIR=1
FRAMES=6000
HOLD=0
SETTLE=3000
RERENDER=0
PAGE=0
SEL=0
OSDOFF={osdoff}
MUTEKEY={mutekey}
REAL={real}
P9REAL={p9real}
P9L1=1
P23L1=1
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_DOWN=0x10
KEY_SET=0x1000
KEY_BACK=0x480
KEY_AFAE=0x400
KEY_PREV=0x40
KEY_NEXT=0x20
UIHOOK={uihook}
UIQ={uiq}
UITEST=0
"""

READ_ME = """════════ navv12：把「提交设置」排进相机自己的 UI 任务（采纳另一条路线的 ui_call 机制）════════

【这一版改了什么】
  navv11 的页 0 / 页 9 真写，是在**卡挂载/交换钩子上下文**里直接调固件的 level-2 提交器
  `0x04270043`。上游 NOVA 不这么做：它把 job 排进**相机自己的 UI 任务**，由固件在自己的键处理
  上下文里调同一个提交器（上游 `native.c` 的 ui_call/nv_ui_recv/ui_wait/ui_wake）。
  navv12 把这条运输层补上：站点 `0x03F6D5B4`（UI 任务消息循环里的 `bl 0x0421AE16`，
  原字节 `ad f2 2f fc`）改成 `bl 0x04758020`，那里放 12 字节 relay（`ldr.w r12,[pc,#4];
  bx r12; nop; .word nv_ui_recv|1`），由 `nv_ui_recv` 在调固件 msg_recv 前后各跑一次队列。

【为什么必须发“唤醒 tick”】
  UI 任务平时**阻塞在 msg_recv(0xC1, sp, -1)**。只改入口不会让这次阻塞返回；所以装钩后、
  以及**每次入队后**都必须给 0xC1 邮箱投一条空闲 tick（固件自己在 0x03F6D638 超时时合成的
  同一个 20 字节块）。没有它，job 要等下一条真实消息 —— 而我们可能永远没有。
  日志里 `uiwk=` 就是投出去的唤醒条数。

【这一版怎么用】
  · 「GX9卡-navv12-UI队列」：UIHOOK=1 UIQ=1。页 0 / 页 9 的 SET 确认仍走同一条 level-2 配方，
    只是**执行者变成相机的 UI 任务**：`p0wr/p9wr ... ok=1` 仍然出现，回读仍然校验。
  · 「GX9卡-navv12-对照」：REAL=0 + UIHOOK=0 UIQ=0。**不装任何 UI 钩子、0 次唤醒**，
    帧/日志/补丁字/写审计与 navv11 逐字节等价（离线 101 条断言已证）。
  · UITEST=1（默认 0）会让载荷排一个 no-op job 并等 300 ms，日志给 `uitest=1 uiself=1`
    —— 用来单独验证“job 真的在 UI 任务里跑”。

【出问题第一件事：把 UIHOOK 设 0】
  ⚠ 装钩会**改变 UI 任务的消息路径**（每次 recv 多一次 C 调用 + 一次可能的唤醒 tick）。
     如果 UI 变卡、菜单不稳、按键发涩：**把 CFG 里 `UIHOOK=0` 整个关掉**。
     **`UITEST=0` 不够** —— 它只是不发自测 job，钩子还在。UIHOOK=0 后：
        - 站点一个字节都不读、不写（回到固件原样）
        - 一次唤醒都不发
        - 日志不再出现 uihook=/uirecv= 等字段（回到 navv11 的日志）
        - 哪怕 UIQ=1，也会自动退回 navv11 的“直接调用”（日志 uiq=0）
     这是本版唯一的“一键回退”，设计上不需要重新刷 BIN。

【日志怎么看（只有 UIHOOK/UIQ/UITEST 至少一个非 0 时才出现这一行）】
  uihook=1          钩子已装且回读通过；0x51=站点字节不对（拒绝，什么都不写）；0x5x=其它拒绝
  uirecv=N          UI 任务里 nv_ui_recv 被调用的次数
  uijobs=N          队列里真正执行完的 job 数
  uitest=0/1/2      没要求 / 自测成功 / 自测超时
  uiself=0/1        no-op job 是否在 UI 任务栈上跑（1=是）
  uiq=0/1           有效开关（UIQ=1 但钩子没装成功时为 0）
  uiwk=N            投出的唤醒 tick 数（装钩 1 次 + 每次入队 1 次）
  uiwo=N            生产端等待超时次数（UIQ=1 的 job 1500 ms 没跑 = 失败，写 why=uitimeout）

【最小验证动线（每步间隔 2 秒）】
  1  ←←      到 Camera9（第 11 页，顶栏 11/13）
  2  ↓↓      光标移到第 3 行（0x005B）
  3  SET     进入改值（黄色边框 +「>」光标）
  4  ↓ SET   **提交** —— 看 a:\\NAVW11.LOG 里 p9wr ... ok=1，且 NOVAHOLD.LOG 里
                  uihook=1 uirecv=1 uijobs=1 uiq=1 uiwk=2 uiwo=0
  5  Fn2     退出

【哪些没证实（真机还没跑过）】
  · “job 在 UI 任务里跑”只在 unicorn 里用**串行化模型**证过（生产端在 ui_wait 暂停 →
    单独跑一次 nv_ui_recv → 恢复）。真机上 UI 任务是并发的，**“等待期间它真的会跑”未证实**；
    失败路径已做好：1500 ms 超时 → ok=0 why=uitimeout，屏幕保持相机真实值，绝不假装成功。
  · 从 UI 任务上下文调 `0x04270043` 是否 100% 安全（有没有它自己的锁/重入约束）**未证实**。
    上游 native.c 在它的相机上是这么做的；GX9 的固件版本未验证。
  · 空闲 tick 的第 3 个字：对方文档写 0xE8003（那是 0x03F6D5C2 的**比较**常量），但
    0x03F6D638 实际写进块里的字面量（0x03F6D70C）是 **0xE8004**。本版按**真正逐字节一致**
    取 0xE8004（所以唤醒走和固件超时完全相同的分支）。差 1 的那条路是 0x03F6D5E4 快捷分支，
    固件的超时路径自己都不走。
  · 释放时如果站点已经不再持有我们的 BL（别的代码改过），**不覆盖**，日志 ui_release_rc=0x55。
  · relay 留在 0x04758020 不擦（和 navv11 的 trampoline 同一条 P0-1 规则：别的核可能还在执行）。

【风险与红线（和 navv11 一样）】
  · 只写 RAM（相机的设置镜像 + G_BLOCK + 12 字节 relay + 4 字节站点），**不写任何非易失固件**
  · 站点装/卸都走项目已有的 SMP 代码发布门（IRQ_LOCK + ICIALLUIS/BPIALLIS）并回读
  · 页 0/页 9 的字段/证据/写面与 navv11 完全一样；navv12 只改“谁来调”
  · 不走 UI 队列时（UIHOOK=0/UIQ=0）与 navv11 逐字节等价，见 test_navv12_equiv.py
  · 真写失败不会改显示值，也不重试

【两张卡怎么对照】
  「GX9卡-navv12-UI队列」 UIHOOK=1 UIQ=1 REAL=1 P9REAL=1：13 页；页 0/页 9 的提交在 UI 任务里
  「GX9卡-navv12-对照」   REAL=0 + UIHOOK=0 UIQ=0：同一份 BIN，无 UI 钩子、0 唤醒，
                         行为 = navv11（离线逐字节等价）
  第一次真机建议：**先跑对照卡**（确认相机/菜单/日志与 navv11 一致、且 UIHOOK 完全没装），
  再跑 UI 队列卡；UI 队列卡一旦发现 UI 卡顿，CFG 改 UIHOOK=0 即可整个关掉。

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，navv12 与 navv10/11 逐字节相同）
  怎么用.txt      本文件
"""

CARDS = [
    dict(name="GX9卡-navv12-UI队列", real=1, p9real=1, osdoff=1, mutekey=2, uihook=1, uiq=1,
         which="UI队列", osd="REAL=1 P9REAL=1 UIHOOK=1 UIQ=1（提交在相机 UI 任务里执行）",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=1 + UIQ=1"),
    dict(name="GX9卡-navv12-对照", real=0, p9real=1, osdoff=1, mutekey=2, uihook=0, uiq=0,
         which="对照", osd="REAL=0 + UIHOOK=0 UIQ=0（与 navv11 逐字节等价）",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=0 + UIHOOK=0 + UIQ=0"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    args = ap.parse_args()
    desk = Path(args.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv12.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit(f"not the sealed artefact: {len(blob)} B, size word {size}, "
                         f"trailer {blob[size:size + 4]!r}")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify", str(BIN)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit(f"the language pack is {len(pack)} B {sha(PACK)} -- want {PACK_LEN} B {PACK_SHA}")
    print(f"artefact {BIN.name}: {len(blob):,} B (raw {size:,} + {TRAILER}) sha256={sha(BIN)}")
    print(f"pack     {PACK.name}: {len(pack):,} B sha256={sha(PACK)}\n")

    bad = 0
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = READ_ME.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                             cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
        if len(cfg) > 512:
            print(f"  x the CFG is {len(cfg)} B (the payload truncates over 512)")
            bad += 1
            continue
        if d.exists() and not args.force:
            print(f"  ! {d} already exists -- left alone (use --force to replace)")
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        print(f"=== {spec['name']}")
        print(f"  GX9LDR.BIN   {len(blob):,} B  sha256={sha(d / 'GX9LDR.BIN')}")
        print(f"  NOVAHOLD.CFG {len(cfg)} B  {spec['osd_line']}")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        tail = [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout.strip() else ""
        print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else 'FAIL'}  {tail}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV12.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv12 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
