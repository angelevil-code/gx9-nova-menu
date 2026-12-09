#!/usr/bin/env python3
"""mk_cards_navv14.py -- build the two navv14 desktop cards from out/.

  GX9卡-navv14-全功能     OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1
                          everything navv13 could do (LUT hook armed, UI queue live) plus the
                          row-3 read-back fix: the camera page's 0x07/0x36/0x7C rows verify on
                          the STORE field, 0x1A shows AUTO and says "Clear ISO limit first".
  GX9卡-navv14-LUT探针    the same base card with LUTPROBE=1 and LUTHOOK=0: READ-ONLY.  It logs
                          the four known 3D-LUT sections (unit/flags/value/mode/signature) and
                          patches nothing (UIHOOK=0 UIQ=0 UITEST=0).

The card contract is novahold's, unchanged: a:\\GX9LDR.BIN (sealed) + a:\\NOVAHOLD.CFG +
a:\\NOVALANG.BIN (+ 怎么用.txt).  Every card is validated with port/gx9/check_card_cfg.py and the
BIN with kit/payload_seal.py verify.

usage: python port/gx9/navv14/mk_cards_navv14.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV14.BIN"
PACK = OUT / "NOVALANG_NAVV14.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv14 {which}：navv13 + 页 0 回读修复（row3）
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
UIHOOK={uihook}
UIQ={uiq}
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
# L1A2STEP=1：0x1A 两步（先单字节 poke 0x0613B717=0x2B）；默认 0
L1A2STEP=0
"""

READ_ME = """════════ navv14：navv13 + 相机页 0 四行回读修复（row3-fix）════════

【一句话】
  navv13 的全部能力都在（实时 3D LUT、UI 任务队列 UIQ、SMP 发布、自校验、P0 修复），
  再加一条**回读判据修正**：0x07 防抖 / 0x36 阴影补偿 / 0x1A ISO 上限 / 0x7C 4K PHOTO 这四行
  以前显示"未生效"，其实**已经写进去了** —— 旧代码读的是固件**派生**出来的镜像字段，
  不是真正存下来的字节。

【四行到底读哪里（证据 = 固件指令字节，见 reports/row3-fix-2026-12-09.md）】
  0x07 Stabilizer    存 eep+0x6A（0x03EAF06A）；旧的 mirror+0x38F2 是 1→4 / 2→5 的派生码
  0x36 Shading Comp. 存 eep+0x84 的 bit19（0x03EAF084）；旧 mirror+0x390C bit19 是能力门控位
  0x1A ISO Limit     存 mirror+0x3A87 与 eep+0x1FF（0x03EAF1FF），**但 setter 有单调闸门**：
                     仅当"当前值 >= 请求值"才写。出厂卡当前是 0x08，八个合法码都 > 0x08，
                     所以单发**按设计**不写 —— 这不是失败。
  0x7C 4K PHOTO      存 eep+0x88 的 bit9（0x03EAF088）；旧 mirror+0x3910 bit9 是派生副本。
                     注意：该行 sub=0（没有值表），SET 仍然打开相机原生屏，**不是可提交行**；
                     本版只是把它的"读"改真（回读/日志）。

【屏幕上的变化（你会看到的）】
  · 0x1A 出厂卡显示 **AUTO**（不是 "?"），并且**可以按 SET 编辑**（AUTO 不是第 9 项，
    0x0008 也没有进值表；进去后仍是从 0x2B/0x0B/... 那 8 项里选）。
  · 0x1A 单发失败时的提示从 "Not applied" 改成 **"Clear ISO limit first"**
    （"先解除 ISO 上限"）。日志同时给出 ok=0 why=monotonic。
  · 0x07 / 0x36 写成功后不再误报"未生效"；日志里多一个 eff= 字段（派生字段，仅供参考）。
  · 0x1A 的写日志有 e2=（eep+0x1FF 那份副本），两份都对才算 PASS。

【想让 0x1A 一次就成功：L1A2STEP=1（可选，默认 0）】
  配方 = 先写一个"永远合法"的 0x2B 到 mirror+0x3A87，让单调闸门放行，再提交你要的值。
  实现上**只写一个字节**：p_poke8(0x0613B717, 0x2B)。
  为什么不是 poke16：0x0613B717 是**奇地址**，16 位写会同时写 0x0613B718
  （= mirror+0x3A88 = eep+0x200，ISO 侧邻字节），把它清 0 —— 那不是配方的一部分。
  两步的 PASS 判据更严：mirror+0x3A87 **和** eep+0x1FF 都必须等于请求值。
  风险：0x2B 这个特殊码在真机上代表什么，**未证**（离线只证明了固件会存它）。
  默认 0 = 老实单发（只报 why=monotonic，绝不假装成功）。

【一次提交会动别的东西（红队 P0-1，本版起有审计）】
  固件的一次提交会把 664 B 设置总块（0x03EAF000 + 它的 RAM 镜像 0x0613B518）整块重灌，
  所以一个 item 会静默改掉别的 item。本版在每次调用前后快照这两块，日志里给：
    p9side=<改了几个字节>  <地址:旧:新;...>   （最多列 16 项，计数是精确的）
    p9x=<页 9 有几行被连带改了>  p0x=<页 0 有几行>
  非 0 时提示行会说 **"Other rows changed: reboot"**：RAM 镜像只有断电才会复原。

【两张卡】
  「GX9卡-navv14-全功能」 OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1
                          LUT 钩已装、UI 队列已开；菜单 LUT On/Off 仍默认 OFF（纯直通）。
                          注意：UIHOOK=1 会在相机 UI 任务的 msg_recv 站点装一个 BL（离线证过，
                          真机未证）。若菜单卡顿/不稳，把 UIHOOK 与 UIQ 改回 0 即可回到直调。
  「GX9卡-navv14-LUT探针」 同一份 BIN + LUTPROBE=1 LUTHOOK=0 + UIHOOK=0 UIQ=0。
                          **第一次真机先跑这张**：只读、零写、不装任何钩子。

【回退旧版（重要）】
  跑过 navv14/navv13 之后，若要回到 navv11/navv12 的卡：**先关机重启，再插旧卡**。
  原因：旧版主钩子安装会检查 loader 槽 `+76..+103` 必须全 FF；navv13/navv14 在 +84 留了
  8 字节 LUT 跳板，旧版会 fail-closed REFUSE（不写任何字节，安全，但 SWAP 冻结不生效）。
  反向（旧版先跑 → 再跑 navv14）没问题：navv14 会 adopt 旧槽。

【出问题第一件事】
  · UI 卡顿/菜单不稳 → CFG 改 UIHOOK=0 UIQ=0（本卡默认 1，这是 navv14 唯一"更激进"的地方）
  · LUT 颜色不对 → 先跑探针卡看 lutk*：mode 是否为 7、flags 是否为 7
  · 0x1A 按 SET 只提示 "Clear ISO limit first" → 那是设计行为；要真写就 L1A2STEP=1
  · 0x07/0x36 仍报 "Not applied" → 看日志 p0wr 行的 back=/eff=：back 才是存储值

【日志字段（REAL=1 时）】
  real=1 p0rd= p0map= p0unk= p0none= p0wr= p0wrok= p0l1= **p0_2step=0/1**
  p0wr id=XXXX v=YYYY back=ZZZZ [eff=EEEE] [e2=FFFF] ok=0/1 [why=gate|back|uitimeout|monotonic|range]
  p9side=<count> <addr:old:new;...>  p9x=N  p0x=N   （红队 P0-1 的侧写审计）
  pix=zero=… ones=… alpha_ok=… uniform=… tries=…   （只在像素守卫拒绝时出现；守卫每 200 ms 重试 15 s）
  p0rd id=XXXX v=YYYY idx=N（-1 = "?"，-2 = AUTO，日志里按 idx=-2 打印成 idx=-2）
  LUT 字段（LUTPROBE/LUTHOOK 至少一个非 0 时）：lutprobe= luthook= lutst= luton= lutsel= lutcard=
  lutw= lutf= lutr= lutrel= lutflags= lutmode= lutk0i0=...
  UI 字段（UIHOOK/UIQ/UITEST 至少一个非 0 时）：uihook= uirecv= uijobs= uitest= uiself= uiq= uiwk= uiwo=

【未证实（真机没跑过）】
  · 全部结论来自固件字节 + unicorn；**本版没有真机飞行**。
  · 0x1A 两步配方在真机上的效果、以及 0x2B 这个码的副作用：**未证**。
  · 0x07/0x36/0x7C 改到存储字段后，真机上报"写成功"是否与画面一致：**未证**（离线方向明确）。
  · UIHOOK=1/UIQ=1（本全功能卡默认开启）在真机 UI 任务里跑 level-2 commit：**未证**。

【放卡】卡根四个：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10/11/12/13 逐字节相同）
  怎么用.txt      本文件
"""

CARDS = [
    dict(name="GX9卡-navv14-全功能", real=1, p9real=1, osdoff=1, mutekey=2, uihook=1, uiq=1,
         luthook=1, lutprobe=0, which="全功能",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=1 + UIQ=1 + LUTHOOK=1"),
    dict(name="GX9卡-navv14-LUT探针", real=1, p9real=1, osdoff=1, mutekey=2, uihook=0, uiq=0,
         luthook=0, lutprobe=1, which="LUT 探针（只读）",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=0 + UIQ=0 + LUTPROBE=1 + LUTHOOK=0"),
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
        raise SystemExit(f"missing {BIN} -- run build_navv14.sh first")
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV14.BIN")
            bad += 1
        print()
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv14 cards written; CFG checker PASS; sealed BIN verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
