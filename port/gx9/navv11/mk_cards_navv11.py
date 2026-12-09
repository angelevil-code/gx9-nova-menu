#!/usr/bin/env python3
"""mk_cards_navv11.py -- build the two navv11 desktop cards from out/.

The card contract (novahold's, unchanged): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  navv11 ships a SEALED GX9LDR.BIN (raw + 40 B GX9S trailer) and
navv10's language pack, byte for byte -- navv11 adds no string to the catalogue.

  GX9卡-navv11-真读写   REAL=1 P9REAL=1: navv10's 10 pages + Camera9 (live) + Camera2/Camera3
                        (preview only).  Page 10 writes through the firmware's own level-2 commit.
  GX9卡-navv11-对照     REAL=0: the same image with every navv11 feature off -- navv10 byte for byte.

The two cards differ in ONE key (REAL=), so a flight on both isolates the three new pages.

Every card is validated with port/gx9/check_card_cfg.py (PASS required) and the sealed BIN with
kit/payload_seal.py verify (PASS required).  Cards are created fresh; an existing different card is
left alone unless --force.

usage: python port/gx9/navv11/mk_cards_navv11.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV11.BIN"
PACK = OUT / "NOVALANG_NAVV11.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv11 {which}：navv10 的 10 页 + **相机页 9**（真读真写）+ 相机页 2/3（只预览）
# REAL=1 三页都在 / REAL=0 与 navv10 逐字节等价（对照卡）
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
"""

READ_ME = """════════ navv11：相机第 9 页，这次是**真的**；第 2/3 页，**明说是预览** ════════

【这一版的新东西】
  菜单从 10 页变成 **13 页**（REAL=1 时）。在 navv10 的 Camera（相机页 0）之后多了三页：
    · 第 11 页 **Camera9** —— 相机自己的**第 9 页**（22 行）。其中 **17 行**能从相机读出真实值，
      **16 行**按 SET 会**真的写进相机**（走固件自己的 level-2 commit，和页 0 是**同一个函数、
      同一张 163 项跳表**），写完**立刻回读**校验。
    · 第 12 页 **Camera2**、第 13 页 **Camera3** —— 相机第 2/3 页。**明确降级：只预览**。
      相机这两页的 level-2 分派大部分行落“只刷新 UI”的默认分支（页 2 是 24/32，页 3 是 16/21），
      **没有可用的写通道**。所以这一版**一行都不写**：每行都带 `*`，值显示「?」，
      按 SET **打开相机自己的界面**（level-1），不做任何 level-2 调用。

【怎么到这三页】
  开机 → 等菜单（第 1 页 Interface）→ 按 **←** 到 Camera（10/13）→ 再按 **←** 到 Camera9（11/13）
  → 再按 **←** 到 Camera2（12/13）→ 再按 **←** 到 Camera3（13/13）→ 再按回到第 1 页。
  （← → 是翻页键；如果卡上 KEY_PREV/KEY_NEXT 不是 0x40/0x20，��按你卡上的实际键位。）

【Camera9 这一页怎么看】
  · **没有星号**、值显示具体文字/编号 → 真实行（16 行）。值是从相机 RAM 读来的（mirror+off）。
    SET 进入改值（黄色边框 +「>」光标）→ ↑↓ 选值 → SET 确认 = **写进相机并回读**
  · **带「*」** → 相机这一行没有值字段（5 行）。SET = 打开相机原生界面（level-1）
  · 值显示 **「?」** → 相机当前值不在该行值表里，或该行没有值表（1 行：0x08 Rec Quality，有字段
    但值表为空，闸门会拒）。**只读**：SET → level-1 或提示，**绝不猜、绝不写**。
  · 5 个位域（Continuous AF bit3 / Picture Mode bit4 / Mic Level Disp. bit8 / Ex. Tele Conv. bit9
    共用 mirror+0x390C；Diffraction bit11 在 mirror+0x3910）由固件自己 `bfi` 读-改-写，
    **同一字里的其它位不会被动**（离线用真固件字节逐位验过）。

【Camera2 / Camera3 这两页：只预览，不假装】
  每行都带 `*`，值显示「?」，底部 help 写「SET opens the camera's own menu」。
  按 SET = 调固件 level-1 打开相机自己的界面，然后把屏幕交还相机。
  P23L1=0 时只提示、不调用（一个固件调用都不发）。
  这两页**没有写通道**：载荷里没有它们的字段地址，也没有 level-2 调用（构建/测试都钉住这点）。

【真的会写相机 —— 判据在卡上的 NOVAHOLD.LOG】
  p0rd n=24 map=21 unk=3 none=8        页 0（相机页 0）的读数
  p9rd n=17 map=16 unk=1 none=5        页 9 的读数：17 行有字段 / 16 行对上值表 / 1 行对不上 / 5 行无字段
  p9rd id=0008 v=0020 idx=-1           0x08 读到 0x0020，但值表为空 ⇒「?」只读
  p9wr id=005B v=0001 back=0001 ok=1   **页 9 写成功**：写 1，回读 1
  p9wr id=0007 v=0001 back=0004 ok=0 why=back   **没写进去**（Stabilizer）：回读还是 4，屏幕保持真实值
  p9l1 id=0008 lv=1 rel=1 unver=1      页 9 的 level-1（打开相机原生界面，rel=1 = 屏幕已交还）
  p23l1=0 p23mode=1                    页 2/3 还没打开过 / P23L1 模式
  p23l1 pg=2 id=00ED lv=1 rel=1 unver=1  在 Camera2 上按 SET 打开了相机自己的界面
  real=1                               REAL 生效中（REAL=0 时整段都不出现）

【最小验证动线（每步间隔 2 秒）】
  1  ←←      到 Camera9（顶栏 11/13）
  2  ↓↓      光标移到第 3 行（0x005B）
  3  SET     **黄色边框 +「>」光标**，底部换成 改值/确认/取消
  4  ↓ SET   **选下一个值并确认** —— 看日志里有没有 p9wr ... ok=1
  5  ↓ 到带 `*` 的行，SET → 应**回到相机取景**（原生界面）
  6  ← 到 Camera2，SET → 同样打开相机自己的界面（level-1）
  7  Fn2     退出

【哪些没证实（真机还没跑过）】
  · 页 9 的 16 个可写行里 **15 行**用**真固件字节**跑通了（写→回读→还原），
    位域 5 项也逐位验过「其余位不动」。
  · **1 行离线证不了**：0x0007 Stabilizer（与页 0 的 0x07 同一行、同一现象）——setter 链要读
    外设状态，仿真里会回退。真机上**未证实**；失败路径已做好：回读不一致 → 显示「未生效」。
  · 页 9 按 SET 走 level-1 的行（4 个 sub==0 + 2 个无字段行）：屏幕交接**未证实**。
  · 页 2/3 的 level-1 打开：**未证实**；它们的 level-2 默认分支「不写字段」已用真固件字节验过
    （24/32 与 16/21 行，逐行）；但**它们的字段值怎么在相机内部提交，本版不追、不写**。
  · 写相机这一下会不会让相机重新取景/闪一下：未证实（只写 RAM 设置镜像，断电即复原）。

【风险与红线（和 navv10 一样）】
  · 只写 RAM（相机的设置镜像 + G_BLOCK），**不写任何非易失固件**；断电全部复原
  · 每次真写都先读后写：只写 items.json 里 **A/B 级证据**的字段；C 级/unknown 一律不写
  · 页 2/3 **没有任何字段地址进入镜像**，结构上就不可能写
  · 真写失败**不会**改显示值（显示回读值），也**不会**重试
  · 载荷自校验（GX9S 尾 CRC）失败 = 完全不运行，相机表现与没插卡一致

【两张卡怎么对照】
  「GX9卡-navv11-真读写」 REAL=1 P9REAL=1：13 页；Camera9 能读能写；Camera2/3 只预览
  「GX9卡-navv11-对照」   REAL=0：同一份 BIN，**只有 navv10 的 9 页**；
                          行为与 navv10 **逐字节等价**（帧、日志、站点都相同；离线已证）
  两卡除 REAL 外 CFG 完全一样，所以差异只可能来自这三页。

【只想隔离页 9】把真读写卡的 CFG 改成 P9REAL=0：Camera9 页还在，但 22 行全只读（「?」+ `*`），
  **0 次字段读、0 次写、0 次固件调用**，其它页不受影响。

【长时间不动】HOLD=0 不按 Fn2 就不计时，但 FRAMES=6000 仍是硬上限（约 4 分钟）自动退出。
【想强停】关机（只写 RAM，断电即恢复）
【如果不想让相机被动过】用「对照」卡（REAL=0）走一遍：它一个字节都不往相机写。

NOVA navv11 —— navv10 的 10 页 + 相机页 9（真读写）+ 相机页 2/3（只预览）· {osd_line} · MUTEKEY={mutekey} · REAL={real}

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}，REAL={real}，P9REAL={p9real}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，navv11 与 navv10 逐字节相同）
  怎么用.txt      本文件
"""

CARDS = [
    dict(name="GX9卡-navv11-真读写", real=1, p9real=1, osdoff=1, mutekey=2, which="真读写",
         osd="REAL=1 P9REAL=1（相机页 9 真读真写）", osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1"),
    dict(name="GX9卡-navv11-对照", real=0, p9real=1, osdoff=1, mutekey=2, which="对照",
         osd="REAL=0（与 navv10 逐字节等价）", osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=0"),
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
        raise SystemExit(f"missing {BIN} -- run build_navv11.sh first")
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
        print(f"  NOVAHOLD.CFG {len(cfg)} B  OSDOFF={spec['osdoff']} MUTEKEY={spec['mutekey']} "
              f"REAL={spec['real']} P9REAL={spec['p9real']}")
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV11.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv11 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
