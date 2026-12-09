#!/usr/bin/env python3
"""mk_cards_navv9.py -- build the two navv9 desktop cards from out/.

The card contract (novahold's, unchanged): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  navv9 ships a SEALED GX9LDR.BIN (raw + 40 B GX9S trailer); the
camera's stub ignores the trailer and navv9's entry() verifies it before doing anything.

  GX9卡-navv9-全开     OSDOFF=1 + MUTEKEY=2  (OSD plane off AND the selective key filter)
  GX9卡-navv9-只关屏   OSDOFF=1 + MUTEKEY=0  (same picture, no key filtering: isolates the filter)

Every card is validated with port/gx9/check_card_cfg.py (PASS required), and the sealed BIN with
kit/payload_seal.py verify (PASS required).  Cards are created fresh; an existing different card is
left alone unless --force.

usage: python port/gx9/navv9/mk_cards_navv9.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV9.BIN"
PACK = OUT / "NOVALANG_NAVV9.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40
RAW_LEN = 214400

CFG = """# navv9 {which}：9 pages / 47 rows / 147 values + {osd} + sealed payload + SMP publish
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
MUTEKEY={mutekey}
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

【真的会改变东西】
  · 强调色（第 1 页第 4 行）：改完**画面立刻变颜色**（行左竖条、值文字、卡片图标、卡片选中项）
  · 语言 / 菜单样式 / S9 辅助线（第 1 页前三行）：SET 确认后会**往卡上的 NOVAUI.CFG 写一个数字**
    （只记录，不改相机；语言那一行还是**只读**，按 SET 只会在底部回一句「只读行」）
  · 翻页 / 选行 / 退出：真的动
  · SET 确认后的值：**退出时才**写进卡上的 NOVAUI.CFG

【只是显示，不改相机 —— 现在屏幕上会明说】
  · 第 2–9 页（画质、曝光、对焦、视频、叠层、Looks、Operation、Audio）**每一行**都是预览：
    行标题后面带一个 **「*」**，预览卡片底部的小标题也带「*」，
    卡片里的帮助文字写着 **「仅预览 不改相机」**（英文 Preview only: does not change the camera）
  · 这些行显示的「当前值」**仍然是占位值**（列表第一项），不代表相机的真实设置；
    改它只改屏幕上的字，**不动相机，也不写卡**
  · 第 1 页的四行**没有**「*」——因为它们确实会做点什么（写数字 / 立刻变色）

【九个页面（navv9 与 navv8 完全相同）】
  第 1 页 Interface（4 行）      第 6 页 Overlays（3 行）
  第 2 页 Image Quality（6 行）  第 7 页 Looks（7 行）
  第 3 页 Exposure（5 行）       第 8 页 Operation（5 行）
  第 4 页 Focus（6 行）          第 9 页 Audio（3 行）
  第 5 页 Video（8 行）
  合计 9 页 / 47 行 / 147 值。翻页：菜单里按 ← / →。

【按键的真实语义 —— 改成了**看得见**的】
  · 按 SET 进入改值态：**该行会出现黄色边框、左侧竖条变粗、并出现「>」光标**，
    底部提示条同时换成「改值 / 确认 / 取消」——不再是一个像素都不变
  · 底部提示条按模式换词：
       正常：^v 选择 · <> 翻页 · SET 修改 · Fn2 退出
       改值：^v 改值 · SET 确认 · Fn2 取消
  · 改值态按 Fn2 = **撤销这次修改**（回到菜单，不是退出）；再按一次才退出
  · 改值态按 ←/→ 会被忽略（不会翻页）
  · SET 确认只写内存；**退出（Fn2 / AF-AE LOCK / 超时）才写卡**
  · 没有「DISP Peek」这个键帽（DISP 键在载荷里没有接），顶栏也不是 21:07 假时钟，而是**页码 N/9**
  · 走到头 / 绕回去时，底部提示条会**闪一句**（约 1 秒）：首行/末行/首页/末页/列表首尾相接/只读行

【navv9 是什么 —— navv8 的界面 + navv7 的两项底层改进】
  · 界面/页面/语言包/像素 = navv8（上面的 UX 修复一个不少）
  · 底层 1：SMP 代码发布。每次写指令字节都先关中断，写完做
    DCCMVAC + DSB + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL（跨核广播失效）+ DSB/ISB，再开中断
  · 底层 2：MUTEKEY=2（本卡「全开」启用）——**选择性**静音：
    只吞方向键 / SET / BACK，**快门、AE-LOCK（KEY_AFAE）、电源键照常进相机**；
    「只关屏」那张卡 MUTEKEY=0，一个键都不吞，用来对照

NOVA navv9 —— 9 页 / 47 行 / 147 值 · {osd_line} · MUTEKEY={mutekey} · 载荷已封尾自校验

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾；文件名必须是 GX9LDR.BIN）
  NOVAHOLD.CFG   {cfg_len:,} B（{osdoff_line}，MUTEKEY={mutekey}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，只有简体中文一块）
  怎么用.txt      本文件
       相机开机 → 插卡 → 等 5~8 秒出菜单（9 页，光标停在「强调色」）

【4 步，每步间隔 2 秒】
  1  SET   进入改值 → **应该立刻看到黄色边框 + 「>」光标，底部换成 改值/确认/取消**
  2  ↓     颜色 黄 → 红（画面同时变色）
  3  SET   确认 → **黄色边框消失，底部换回 选择/翻页/修改/退出**
  4  Fn2   退出 → 等屏幕变回相机取景 → 再等 1~2 秒 → 关机

【重点观察五件事】
  ① 按 SET：**有没有**黄色边框和「>」光标？
  ② 底部提示条：正常态和改值态的词是不是**不一样**？
  ③ 按方向键时：相机的对焦点网格 / 四箭头 还在不在？{grid_line}
  ④ 翻页：顶栏右上角的页码变不变？能不能到第 7/8/9 页？
  ⑤ 「全开」卡：按方向键菜单照常动，但相机那边**不该**跟着动；按快门/AE-LOCK **应该照常进相机**
      （如果快门也没反应，说明掩码写错了：本卡不设 MUTE_MASK，默认只含六个菜单键）

【判据：卡上的 NOVAHOLD.LOG（关键在这几个词）】
  seal=0            载荷自校验通过（GX9S 尾的 CRC / ABI / 固件版本都对）
  pages=9 / rows=4  九页模型、当前页 4 行
  mode=EDIT / NAV   最后的模式（改完记得是 NAV）
  edits= / modebands= / hintbands= / toasts=   改值态和底部提示各画了多少次
  smpsync=N         SMP 广播发布了几次（安装/恢复的每一次代码写都算一次）
  smplock=N         IRQ_LOCK/IRQ_RESTORE 配对次数（应与 smpsync 相等）
  smplocal=N        SMPSYNC=0 回退路径走了几次（本卡不写 SMPSYNC，默认 1 → 应为 0）
  smpbit=0/1        ACTLR 的 SMP 位（Cortex-A7 bit6）——**这是实机答案**
  actlr=0x........  进入时读到的 ACTLR
  mutereq= / mute= / mutemask= / mute2c= / mute2f=   选择性静音的实际状态与清位次数
  rel=0             退出时 swap 站点原字节已恢复并回读
  sitew=0xB5704A40  swap 站点安装时读到的原 4 字节
  {osd_site_line}
  另外：卡上出现 NOVAUI.CFG 且里面有 **ACCENT=1** = 保存闭环

【如果卡上没有 NOVAHOLD.LOG —— install 阶段就崩了】
  日志是 entry() 跑完安装之后才第一次写的。**没有日志 + 菜单没出来** = 崩在安装里，
  最常见的就是 ICIALLUIS/BPIALLIS 这条跨核广播（本版的 SMP 发布）。
  急救：在 NOVAHOLD.CFG 末尾**加一行 `SMPSYNC=0`**（默认是 1），重飞一次。
  SMPSYNC=0 回到 navv6 的「只失效本核 I-cache」老路径，不执行广播指令；
  日志里会看到 smpsync=0 / smplocal=N，证明走了回退。然后关机重开 → 拔卡即恢复原厂。
  （RAM 断电即复原；这张卡不会写任何非易失的固件。）

【没有时间限制？】HOLD=0 表示"不按 Fn2 就不计时退出"，但 **FRAMES=6000 仍是硬上限**：
  按 24 fps 算约 **4 分钟**不动会自动退出，那时如果还在改值态，**改的值不写卡**。
  要保住就 **SET → Fn2**。
【想强停】关机（只写 RAM，断电即恢复）
【卡住时】等 Fn2 无效的话，直接关机；本版静音会在退出/超时时自动恢复

【两张卡怎么对照】
  「GX9卡-navv9-全开」  = OSDOFF=1 + MUTEKEY=2：叠层关掉、方向键/SET/BACK 被选择性吞掉
  「GX9卡-navv9-只关屏」= OSDOFF=1 + MUTEKEY=0：画面同上，**一个键都不吞**
  两卡屏幕上应当一模一样（navv9 的界面不随 MUTEKEY 变），差别只在「相机那边有没有跟着动」。
  若两卡菜单行为一致 → 选择性静音没生效；若「全开」快捷键也没反应 → 掩码过宽，报上来。

【如果 GX9LDR.BIN 坏了怎么办】
  载荷在碰任何内存之前先校验封尾的 CRC；失败就直接返回原厂路径——
  相机表现与没插这张卡完全一样：不出菜单、不写卡、不改任何字节。
"""

CARDS = [
    dict(name="GX9卡-navv9-全开", osdoff=1, mutekey=2, which="全开",
         osd="OSD off + selective mute", osd_line="OSDOFF=1（关相机叠层）+ MUTEKEY=2（选择性静音）",
         osdoff_line="OSDOFF=1", grid_line="（本卡 OSDOFF=1，应该消失）",
         osd_site_line="osdrel=0 / osdsite=0xB0CEB510（OSDOFF 站点原字节已恢复，安装时读到的原 4 字节）",
         criterion="本卡 OSDOFF=1：按方向键时对焦点网格应消失；若黑屏立刻关机（只写 RAM）",
         other="只关屏", other_note="OSDOFF=1 + MUTEKEY=0：画面相同，但一个键都不吞"),
    dict(name="GX9卡-navv9-只关屏", osdoff=1, mutekey=0, which="只关屏",
         osd="OSD off, no key mute", osd_line="OSDOFF=1（关相机叠层）+ MUTEKEY=0（不吞任何键）",
         osdoff_line="OSDOFF=1", grid_line="（本卡 OSDOFF=1，应该消失）",
         osd_site_line="osdrel=0 / osdsite=0xB0CEB510（OSDOFF 站点原字节已恢复，安装时读到的原 4 字节）",
         criterion="本卡 OSDOFF=1 + MUTEKEY=0：网格应消失，相机对方向键的反应与不插卡一致",
         other="全开", other_note="OSDOFF=1 + MUTEKEY=2：画面相同，但方向键/SET/BACK 被选择性吞掉"),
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
        raise SystemExit(f"missing {BIN} -- run build_navv9.sh first")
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
        print(f"  NOVAHOLD.CFG {len(cfg)} B  OSDOFF={spec['osdoff']} MUTEKEY={spec['mutekey']} (SMPSYNC default 1)")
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
            print("  ✗ the card BIN does not hash equal to out/GX9LDR_NAVV9.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv9 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
