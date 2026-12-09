#!/usr/bin/env python3
"""mk_cards_navv13.py -- build the two navv13 desktop cards from out/.

  GX9卡-navv13-LUT        OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 LUTHOOK=1
                          navv12's image + the real-time 3D LUT hook armed.  The Looks page
                          (page 7) turns it on/off; with the menu still OFF the hook is a
                          pass-through (it only calls the firmware's own apply).
  GX9卡-navv13-LUT探针    the same base card with LUTPROBE=1 and LUTHOOK=0: READ-ONLY.  It logs
                          the four known 3D-LUT sections (unit/flags/value/mode/signature) and
                          patches nothing.

The card contract is novahold's, unchanged: a:\\GX9LDR.BIN (sealed) + a:\\NOVAHOLD.CFG +
a:\\NOVALANG.BIN (+ 怎么用.txt).  Every card is validated with port/gx9/check_card_cfg.py and the
BIN with kit/payload_seal.py verify.

usage: python port/gx9/navv13/mk_cards_navv13.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV13.BIN"
PACK = OUT / "NOVALANG_NAVV13.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv13 {which}：navv12 + 实时 3D LUT（Looks 页 = 第 7 页）
# LUTHOOK=1 装 0x0403F31E 单点钩；LUTPROBE=1 只读探针；UIHOOK/UIQ 保持 0（navv12 默认）
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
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
UIHOOK=0
UIQ=0
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
"""

READ_ME = """════════ navv13：实时 3D LUT（NOVA 的 Looks/Film 引擎底座）════════

【这一版改了什么】
  navv12 的菜单里「Looks」页（第 7 页）此前只是显示。navv13 把真正的 3D LUT 引擎补上：
  · 段：image+0x14E4（**不是** 0x205C；0x205C = 0x14E4+0xB78，是签名之后的 0xA8 块）
  · 节点：729 × 4 B，NOVA 的 8 个奇偶子格序 {{0,4,1,2,5,6,3,7}}（我们与上游 lut3d.c 逐字节对拍）
  · flags=0x07（GX9 的 apply 把 flags 拆成 bit0/bit1/bit3，0x05 与 0x07 只差 bit1；
    0x05 只出色度，0x07 才是完整 LUT）
  · 钩：0x0403F31E 的单条 BL 是 apply(0x0403E990) 唯一的 `bl` 调用点（另一条是 b.w，来自
    备用径）。我们把它改到 0x03E9F0EC 的 8 字节跳板，跳板绝对跳到本载荷的 lut3d_relay：
    写 2916 B 表 + flags/value/mode + 签名，然后调用固件自己的 apply（返回地址仍是
    0x0403F322，与原来的 BL 完全同语义）。钩子里没有 SD 读取、没有浮点、没有阻塞。
  · 释放：站点恢复走 SMP 代码发布门（IRQ_LOCK + DCIALLUIS/BPIALLIS + 回读）；
    跳板**不擦**（别的核可能还持有旧分支，P0 规则）；section 的 flags/value/mode/签名恢复到
    安装时读到的原值。

【Looks 页怎么用（第 7 页）】
  LUT On/Off      SET 进入编辑，UP/DOWN 选 OFF/ON，再 SET 确认。
                  ON：把 flags=0x07、mode=7、value=0 和当前表写进 kind0/kind1 的 slot0；
                  OFF：flags=0、mode=0（一次性；此后 relay 在 OFF 下纯直通，只调用固件自己的 apply，
  不去禁相机 Photo Style 自己的 ROM LUT）。日志里 lutflags=0x07 lutmode=7 是“写什么”的常量。
  LUT select      内置恒等表 / 卡上的 a:\\NOVALUT.BIN（先用 tools/gen_lut_bin.py 生成）。
  LUT strength    ** 只预览 **：引擎还没有强度旋钮，行尾的 * 就是“不改相机”的声明。

【为什么需要 LUTPROBE（第一次真机先跑它）】
  LUTPROBE=1 是**零写**探针：只读 kind0/kind1 的 slot0/slot1 的 unit/flags/value/mode/签名，
  打进日志（lutk0i0=valid,unit,flags,value,mode,sig0,sig1,serial）。它回答三个问题：
  ① 1.5 固件上这些槽现在是什么值；② 菜单改 On/Off 后 mode/flags 是否真的变了；
  ③ 同一张卡第二次插电时值是否保留/变化。

【两张卡】
  「GX9卡-navv13-LUT」      OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 LUTHOOK=1。装 LUT 钩；
                           菜单 OFF 时钩子是纯直通（只调固件自己的 apply，不改一个字节）。
  「GX9卡-navv13-LUT探针」  同一份 BIN + LUTPROBE=1 LUTHOOK=0。只读；**第一次真机先跑这张**。
  两张卡都保留 navv12 的默认：UIHOOK=0 UIQ=0 UITEST=0（不装 UI 钩子，不改变 UI 消息路径）。

【回退旧版（重要）】
  跑过 navv13 之后，若要回到 navv11/navv12 的卡：**先关机重启，再插旧卡**。
  原因：旧版的主钩子安装会检查 loader 槽 `+76..+103` 必须全 FF，它不认识 navv13 在 +84 的
  8 字节 LUT 跳板，会 fail-closed REFUSE（不写任何字节，安全但 SWAP 冻结不生效）。
  反向（旧版先跑 → 再跑 navv13）没问题：navv13 会 adopt 旧槽。

【出问题第一件事】
  · UI 卡顿/菜单不稳 → CFG 里 UIHOOK=0（本来就是 0）
  · LUT 颜色不对 → 先跑探针卡看 lutk*：mode 是否为 7、flags 是否为 7
  · LUT 完全没效果 → LUTHOOK=1 时日志 lutst= 必须是 1；0x6x 表示安装被 fail-closed 拒绝
  · 想彻底关掉 LUT → LUTHOOK=0（站点一个字节都不读不写）且菜单 LUT On/Off=OFF

【日志字段（只有 LUTPROBE/LUTHOOK 至少一个非 0 时才出现）】
  lutprobe=0/1 luthook=0/1 lutst=1|0x6x luton=0/1 lutsel=0/1 lutcard=0/1
  lutw=N（菜单写 section 次数） lutf=N（relay 进入次数） lutr=N（relay 写表次数）
  lutrel=0|0x7x lutflags=0x07 lutmode=7
  lutk0i0 / lutk0i1 / lutk1i0 / lutk1i1 = valid,unit,flags,value,mode,sig0,sig1,serial

【未证实（真机没跑过）】
  · 0x0403F31E 单点钩在 1.5 机身上的实际效果（取景 + JPEG）**未在本项目真机验证**；
    上游 GX80 与第三方 GX9 路线有正面证据，我们的离线证据是字节级/unicorn 级。
  · GX9 的 8 个奇偶子格角序 {{0,4,1,2,5,6,3,7}} 只在 GX80 上验证过（我们与 NOVA 逐字节一致，
    但“NOVA 在 GX9 上也对”仍是一个待真机确认的假设）。
  · 轴名 a=Y / b=Cr / c=Cb 与 9 级输入域（BT.601 full range）同样是上游 LIKELY/假设。
  · 菜单直接写 section（LUTHOOK=0 时）只是“一次性证据”：固件下一次 build 会重写它；
    要“每帧都生效”必须 LUTHOOK=1。

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10/11/12 逐字节相同）
  怎么用.txt      本文件
"""

CARDS = [
    dict(name="GX9卡-navv13-LUT", real=1, p9real=1, osdoff=1, mutekey=2, luthook=1, lutprobe=0,
         which="LUT", osd="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + LUTHOOK=1",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + LUTHOOK=1 + LUTPROBE=0"),
    dict(name="GX9卡-navv13-LUT探针", real=1, p9real=1, osdoff=1, mutekey=2, luthook=0, lutprobe=1,
         which="LUT 探针（只读）", osd="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + LUTPROBE=1（LUTHOOK=0）",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + LUTPROBE=1 + LUTHOOK=0"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv13.sh first")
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
        if d.exists() and not a.force:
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV13.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv13 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
