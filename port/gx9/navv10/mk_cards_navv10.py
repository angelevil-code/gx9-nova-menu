#!/usr/bin/env python3
"""mk_cards_navv10.py -- build the two navv10 desktop cards from out/.

The card contract (novahold's, unchanged): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  navv10 ships a SEALED GX9LDR.BIN (raw + 40 B GX9S trailer) and
navv9's language pack, byte for byte -- navv10 adds no string to the catalogue.

  GX9卡-navv10-真读写   REAL=1: the camera's page 0 is a real menu page (10th page, press <- once)
  GX9卡-navv10-对照     REAL=0: the same image with the feature off -- navv9, byte for byte

The two cards differ in ONE key (REAL=), so a flight on both isolates the camera page: same pixels,
same log, same keys, until the tenth page is opened.

Every card is validated with port/gx9/check_card_cfg.py (PASS required) and the sealed BIN with
kit/payload_seal.py verify (PASS required).  Cards are created fresh; an existing different card is
left alone unless --force.

usage: python port/gx9/navv10/mk_cards_navv10.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV10.BIN"
PACK = OUT / "NOVALANG_NAVV10.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40
RAW_LEN = 221408

CFG = """# navv10 {which}：navv9 的 9 页 + **相机页 0**（10 页）+ {osd}
# REAL=1 真读真写 / REAL=0 与 navv9 逐字节等价（对照卡）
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

READ_ME = """════════ navv10：相机第 0 页，这次是**真的** ════════

【这一版唯一的新东西】
  菜单从 9 页变成 **10 页**（REAL=1 时）。第 10 页标题 **Camera**，就是**相机自己的第 0 页**：
  32 行，顺序和相机菜单一致，其中 **24 行**能从相机里**读出真实值**，**22 行**按 SET
  会**真的写进相机**（走固件自己的 level-2 commit），写完**立刻回读**校验。
  另外 10 行（相机本来就没有可写字段 / 该行值表为空）**按 SET 会打开相机原生界面**（level-1），
  并把屏幕交还给相机。

【怎么到这个页】
  开机 → 插卡 → 等 5~8 秒出菜单（第 1 页 Interface）→ **按一次 ←**（向左键）
  → 顶栏右上角变成 **10/10**，标题 **Camera**。再按 → 回到第 1 页。

【这一页上三行怎么看】
  · **没有星号**、值显示具体文字/编号 → 真实行。值是**从相机 RAM 读来的**（mirror+off）。
    SET 进入改值（黄色边框 + 「>」光标）→ ↑↓ 选值 → SET 确认 = **写进相机并回读**
  · **带「*」** → 相机这一行**没有值字段**（6 个 no-op + 2 个 action 行）。SET = 打开相机原生界面
  · 值显示 **「?」** → 相机当前值**不在这一行的值表里**（或该行没有值表），
    所以**只读**：SET 只会提示「只读行」，绝不猜、绝不写。真机 dump 里
    ISO Limit Set 就是这种（回读 0x08，值表里没有 8）

【真的会写相机 —— 判据在卡上的 NOVAHOLD.LOG】
  p0rd n=24 map=21 unk=3 none=8        进相机页时读了多少行 / 其中 21 行能对上值表 / 3 行对不上 / 8 行无字段
  p0rd id=000C v=0100 idx=0            某一行读到什么（v=原始值，idx=显示索引，-1 = 显示「?」）
  p0wr id=000C v=0400 back=0400 ok=1   **写成功**：写 0x0400，回读 0x0400
  p0wr id=001A v=002B back=0008 ok=0 why=back   **没写进去**：回读还是 0x0008，屏幕上**保持相机真实值**
  p0l1 id=0002 lv=1 rel=1 unver=1      走 level-1 打开相机原生界面（rel=1 = 屏幕已交还相机）
  real=1                               REAL 生效中（REAL=0 时整行都不出现）

【最小验证动线（4 步，每步间隔 2 秒）】
  1  ←       到 Camera 页（顶栏 10/10）
  2  ↓↓      光标移到第 3 行 Quality（或第 1 行 Aspect Ratio）
  3  SET     **立刻看到黄色边框 + 「>」光标**，底部换成 改值/确认/取消
  4  ↓ SET   **选到下一个值并按 SET 确认** —— 然后看日志里有没有 p0wr ... ok=1
     再按 ↓ 走到「Picture Size」（带 *），按 SET → 应该**直接回到相机取景**（原生界面）
  5  Fn2     退出

【判据（回家后只读日志就够）】
  p0wr ... ok=1 出现      → **相机真的被改了**（写完回读一致）
  p0wr ... ok=0 why=back  → 固件拒绝了这次写；屏幕停在相机的真实值（没假装成功）
  p0rd 24 行 + map=21     → 读通道通了
  出现「?」的行            → 只读（相机当前值不在值表里），这是设计，不是 bug

【哪些没证实（真机还没跑过）】
  · 22 行里 **19 行**在离线用**真固件字节**跑通了（写→回读→还原）。**3 行离线证不了**：
    ISO Limit Set（0x1A）、Shading Comp.（0x36）、Stabilizer（0x07）——它们的 setter 链要读
    外设状态，仿真里那段跑不到。这 3 行真机上还**未证实**，它们的写会照常回读校验：
    不成功就显示「未生效」。
  · 按 SET 走 level-1（打开相机原生界面）的那 10 行：**未证实**。
    载荷会先调固件 level-1，然后**解除冻结把屏幕交还相机**（P0L1=1）。若屏幕没回来 → 按 Fn2 或关机。
  · 写相机这一下会不会让相机重新取景 / 闪一下：未证实（只写 RAM 设置镜像，断电即复原）。

【风险与红线（和 navv9 一样）】
  · 只写 RAM（相机的设置镜像 + G_BLOCK），**不写任何非易失固件**；断电全部复原
  · 每次真写都先读后写：只写**items.json 里 A/B 级证据**的字段；C 级/unknown 一律不写
  · 位域项（红眼/长曝光降噪/阴影补偿/衍射补偿/4K/0x8D）由**固件自己 bfi 读-改-写**，
    我们从不整字节覆盖，所以同一 32 位字里的别的位不会被动
  · 真写失败**不会**改显示值（显示的是回读值），也**不会**重试
  · 载荷自校验（GX9S 尾 CRC）失败 = 完全不运行，相机表现与没插卡一致

【两张卡怎么对照】
  「GX9卡-navv10-真读写」 REAL=1：第 10 页是相机页，能读能写
  「GX9卡-navv10-对照」   REAL=0：同一份 BIN，**没有第 10 页**（按 → 只会 1..9 循环），
                          行为与 navv9 **逐字节等价**（帧、日志、站点都相同；离线已证）
  两卡除 REAL 外 CFG 完全一样，所以差异只可能来自这一页。

【长时间不动】HOLD=0 不按 Fn2 就不计时，但 FRAMES=6000 仍是硬上限（约 4 分钟）自动退出；
  改值态超时会丢这次修改。要保住就 **SET → Fn2**。
【想强停】关机（只写 RAM，断电即恢复）
【如果不想让相机被动过】用「对照」卡（REAL=0）走一遍：它一个字节都不往相机写。

NOVA navv10 —— navv9 的 9 页 + 相机页 0 · {osd_line} · MUTEKEY={mutekey} · REAL={real}

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}，REAL={real}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，navv10 与 navv9 逐字节相同）
  怎么用.txt      本文件
"""

CARDS = [
    dict(name="GX9卡-navv10-真读写", real=1, osdoff=1, mutekey=2, which="真读写",
         osd="REAL=1（相机页真读真写）", osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1"),
    dict(name="GX9卡-navv10-对照", real=0, osdoff=1, mutekey=2, which="对照",
         osd="REAL=0（与 navv9 逐字节等价）", osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=0"),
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
        raise SystemExit(f"missing {BIN} -- run build_navv10.sh first")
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
              f"REAL={spec['real']}")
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV10.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv10 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
