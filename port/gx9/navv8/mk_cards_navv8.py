#!/usr/bin/env python3
"""mk_cards_navv6.py -- build the two navv6 desktop cards from out/.

The card contract (novahold's, unchanged): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  navv6 ships a SEALED GX9LDR.BIN (raw + 40 B GX9S trailer); the
camera's stub ignores the trailer and navv6's entry() verifies it before doing anything.

  GX9卡-navv8-9页全开    OSDOFF=1  (the camera OSD plane off -- the grid should disappear)
  GX9卡-navv8-9页只静音  OSDOFF=0  (OSD plane kept -- isolates what MUTEKEY alone does)

Every card is validated with port/gx9/check_card_cfg.py (PASS required), and the sealed BIN with
kit/payload_seal.py verify (PASS required).  Cards are created fresh; an existing different card is
left alone unless --force.

usage: python port/gx9/navv8/mk_cards_navv6.py [--desktop DIR] [--force]
exit 0 = both cards written and validated.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV8.BIN"
PACK = OUT / "NOVALANG_NAVV8.BIN"
PACK_LEN = 68168
PACK_SHA = "07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c"
TRAILER = 40
RAW_LEN = 210968

CFG = """# navv6 {which}：9 pages / 47 rows / 147 values + {osd} + key mute + sealed payload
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
SEL=3
OSDOFF={osdoff}
MUTEKEY=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_DOWN=0x10
KEY_SET=0x1000
KEY_BACK=0x480
KEY_AFAE=0x400
KEY_PREV=0x40
KEY_NEXT=0x20
"""

READ_ME = """════════ ⚠️ 这一版菜单里，哪些是真的 ════════

【真的生效】
  · 强调色（Accent）：改了以后画面高亮颜色真的变
  · 翻页 / 选行 / 退出：真的动
  · SET 确认后的值：退出时会写进卡上的 NOVAUI.CFG

【只是显示，不改相机】
  · 页 2–9 里大多数行（画质、曝光、对焦、视频、叠层、Looks、Operation、Audio）：**只改屏幕上的字，不动相机设置**
  · 而且那些行显示的"当前值"是**占位值**，不代表相机真实设置
  · 语言行（第 1 页第 1 行）：本版改成**只读**，SET 不会有任何反应；只记录，**不会切换界面语言**（卡上语言包只有中文）

【按键的真实语义】
  · 改值态按 Fn2 = **撤销这次修改**（不是退出），画面看起来没变化是正常的
  · SET 确认只写内存；**退出（Fn2 或超时）才写卡**
  · 改值态按 ←/→ 会被忽略（不会翻页）

NOVA navv6 —— 9 页 / 47 行 / 147 值 · {osd_line} + MUTEKEY=1（按键对相机静音）· 载荷已封尾自校验

【这一版多了什么】
  · 菜单从 6 页扩到 9 页：第 7 页 Looks、第 8 页 Operation、第 9 页 Audio（三页都是新的；
    其中 Operation / Audio 是相机里两个真实的子选项卡，Looks 是 NOVA 自己的 Looks 标签页）
  · Image Quality / Exposure / Focus 各多了一行（共 4 行新行）
  · 第 1 页的「语言」行改为只读（只显示语言包真正带的那一种，SET 无反应）

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾；文件名必须是 GX9LDR.BIN）
  NOVAHOLD.CFG   {cfg_len:,} B（{osdoff_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，只有简体中文一块）
  怎么用.txt      本文件
       相机开机 → 插卡 → 等 5~8 秒出菜单（9 页，光标停在「强调色」）

【4 步，每步间隔 2 秒】
  1  SET   进入改值
  2  ↓     颜色 黄 → 红
  3  SET   确认
  4  Fn2   退出 → 等屏幕变回相机取景 → 关机

【想翻到新页】在菜单里按 ← / →：第 7/8/9 页是 Looks / Operation / Audio
  （若 ←/→ 无反应，说明这台机器的左右键掩码与卡上的 KEY_PREV/KEY_NEXT 不同，本卡只测第 1–6 页即可；
    上/下只移动选中行，不翻页）

【重点观察三件事】
  ① 按方向键时：相机的对焦点网格 / 四箭头 还在不在？{grid_line}
  ② 按键反应：是不是比以前快？（以前约 0.2-0.6 秒延迟）
  ③ 翻页：按 ← / → 能不能到第 7/8/9 页 Looks / Operation / Audio

【没有时间限制】HOLD=0；不按 Fn2 就一直停在菜单上
【想强停】关机（只写 RAM，断电即恢复）
【卡住时】等 Fn2 无效的话，直接关机；本版静音会在退出/超时时自动恢复

【判据】
  1) 卡上出现 NOVAUI.CFG（44 B，ACCENT=1）= 保存闭环
  2) 卡上 NOVAHOLD.LOG 里能看到：
       seal=0            载荷自校验通过（GX9S 尾的 CRC / ABI / 固件版本都对）
       pages=9           九页模型
       rel=0             退出时 swap 站点原字节已恢复并回读
       sitew=0xB5704A40  swap 站点安装时读到的原 4 字节
       {osd_site_line}
  3) {criterion}
     对照卡：「GX9卡-navv8-{other}」= {other_note}

【如果 GX9LDR.BIN 坏了怎么办】
  载荷在碰任何内存之前先校验封尾的 CRC；失败就直接返回原厂路径——
  相机表现与没插这张卡完全一样：不出菜单、不写卡、不改任何字节。
  （所以"菜单没出来"本身也是一种判据；换备份卡或重新拷 GX9LDR.BIN。）
"""

CARDS = [
    dict(name="GX9卡-navv8-9页全开", osdoff=1, which="全开",
         osd="OSD off", osd_line="OSDOFF=1（关相机叠层）", osdoff_line="OSDOFF=1",
         grid_line="（本卡 OSDOFF=1，应该消失）",
         osd_site_line="osdrel=0 / osdsite=0xB0CEB510（OSDOFF 站点原字节已恢复，安装时读到的原 4 字节）",
         criterion="本卡 OSDOFF=1：按方向键时对焦点网格应消失；若黑屏立刻关机（只写 RAM）",
         other="9页只静音", other_note="OSDOFF=0，用来隔离「网格消失」是不是 OSDOFF 的功劳"),
    dict(name="GX9卡-navv8-9页只静音", osdoff=0, which="只静音",
         osd="OSD kept", osd_line="OSDOFF=0（保留叠层）", osdoff_line="OSDOFF=0",
         grid_line="（本卡 OSDOFF=0，应该还在）",
         osd_site_line="osdrel=0 / osdsite=0x00000000（OSDOFF=0：OSD 这条路不读站点，两个都是常量 0）",
         criterion="本卡 OSDOFF=0：对焦点网格**应该还在**；它消失才需要查是不是别的原因",
         other="9页全开", other_note="OSDOFF=1，两卡对照就知网格消失是谁的功劳"),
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
        raise SystemExit(f"missing {BIN} -- run build_navv8.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit(f"not the sealed artefact: {len(blob)} B, size word {size}, "
                         f"trailer {blob[size:size + 4]!r}")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify", str(BIN)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    if size != RAW_LEN:
        raise SystemExit(f"the raw image is {size} B, expected {RAW_LEN}")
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
            print(f"  ✗ the CFG is {len(cfg)} B (the payload truncates over 512)")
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
        print(f"  NOVAHOLD.CFG {len(cfg)} B  OSDOFF={spec['osdoff']} MUTEKEY=1")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout.strip() else ""
        print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else 'FAIL'}  {tail}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  ✗ the card BIN does not hash equal to out/GX9LDR_NAVV8.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv6 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
