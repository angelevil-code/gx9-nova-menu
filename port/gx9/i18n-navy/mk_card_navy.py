#!/usr/bin/env python3
"""mk_card_navy.py -- build out/GX9卡-navv19-中文: navv19's BIN (UNCHANGED) + the new zh pack.

The firmware BIN is copied from out/GX9LDR_NAVV19.BIN and must hash equal to it: this card is a
LANGUAGE-PACK test, not a new payload.  The CFG is navv19's own 写-最小 configuration (imported
from port/gx9/navv19/mk_cards_navv19.py, not retyped), so the only difference from the proven
navv19 card is NOVALANG.BIN.

usage: python3 port/gx9/i18n-navy/mk_card_navy.py [--force]
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
NAV = ROOT / "port" / "gx9" / "navv19"
CARD = OUT / "GX9卡-navv19-中文"
BIN = OUT / "GX9LDR_NAVV19.BIN"
PACK = OUT / "NOVALANG_NAVV19_ZH.BIN"
BIN_SHA = "c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273"

sys.path.insert(0, str(NAV))
sys.dont_write_bytecode = True
import mk_cards_navv19 as MC  # noqa: E402  (the navv19 card contract: CFG text + six-key masks)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


HOWTO = """════ navv19 中文界面测试卡（语言包专用）════
  本卡固件：navv19，与 out/GX9LDR_NAVV19.BIN 逐字节相同（sha256 {bin_sha}）
  本卡语言包：out/NOVALANG_NAVV19_ZH.BIN（{pack_len:,} B，sha256 {pack_sha}）
  本卡配置：navv19 写-最小（REAL=1 P9REAL=0 LUTHOOK=0 MUTEKEY=0 OSDOFF=1）

【这张卡测什么】
  只测中文。固件一个字节没改，换的只有卡根目录的 NOVALANG.BIN：
    · 仍是 86 条旧译文（与 navv19 原包逐条相同）+ 36 条新增译文；
    · 改前：页 0/页 9 的帮助、提示行、LUT 行、白名单拒绝原因显示英文；
    · 改后：这些位置显示中文（见下表）。
  语言落在卡上，不写相机；拔卡/删文件即回原厂英文界面。

【放卡】把本目录里 4 个文件放到 SD 卡根目录（不是放进某个文件夹）：
  GX9LDR.BIN      {bin_len:,} B  固件（navv19，未改）
  NOVALANG.BIN    {pack_len:,} B  新的中文语言包
  NOVAHOLD.CFG    {cfg_len:,} B   写-最小配置
  怎么用.txt      本说明
  卡上不要再放旧的 NOVALANG.BIN；同名文件覆盖。

【在哪看新增中文（真机）】
  页 0（相机页 0）：help 行
    Live camera value...        -> 相机实时值 SET 写入并回读
    No list here...             -> 本行无列表 SET 打开相机菜单
    No value here...            -> 本行无值 SET 打开相机菜单
    Not in this row's list...   -> 不在本行列表 只读
    AUTO (not set)...           -> 自动（未设定） SET 选择上限
    白名单拒绝（黑名单/待测等） -> 未开放 此写入会改其他设置 等
  页 0/9 提示行（toast）
    写入成功 / 未生效 / 侧写已回滚 / 其他行已改动 请重启 / 仅预览 /
    卡上无 LUT / LUT 未生效 / 请先解除 ISO 上限 / 请用相机自身菜单 / 已打开相机菜单
  页 0/9 行内值
    0x1A 的 0x08 显示“自动”（原来是 AUTO）
  LUT 页（原 Looks 页）
    LUT 开关 / LUT 选择 / LUT 强度；值：内置 / 卡上文件
  页 9（P9REAL=0 时）
    每行 help -> P9REAL=0 第9页只读
  页 2/3
    help -> SET 打开相机自身菜单

【日志仍然是英文 ASCII（故意）】
  NAVW10.LOG / NAVW11.LOG 里的 class=blacklist / waitbench / unproven / strict / preview
  是日志字段，不是界面文案，**没有翻译**，也不会出现中文/乱码；static 断言见
  port/gx9/i18n-navy/verify_navy.py 的 F 段。

【怎么退出 / 恢复】
  · Fn2 或 AF/AE LOCK 退出菜单；HOLD=0、FRAMES=6000 仍会按帧数自动释放。
  · 画面卡住：拨电源关机（RAM 载荷断电即恢复）；连电源键都不响应才拔电池 10 秒。
  · 下次不想要中文：关机拔卡，把 NOVALANG.BIN 删掉或改名，再插卡开机就是英文界面。
  · A:\\GX9SAFE.TXT 存在时零钩子启动（内容随便），删文件即恢复；这是 fail-closed 门。
  · 本卡不写 GX9BOOT.RUN / GX9FAIL.LOG / GX9FUSE.RESET（FUSE=0）。

【没证的】
  · 真机未跑：中文界面的实际像素、字宽、换行只在离线验证（语言包结构 + 字形 + 宽度 +
    英文兜底）；真机请以屏幕和日志为准。
  · 相机页 0/9/2/3 的**行标签和值列表**（如 Color Space / HIGH / Multiple）本轮仍为英文：
    它们不在本次“navv18..navv22 新增文案”清单内，且把这些字的点阵打进 128 KiB 语言包会超限
    （预算见 reports/i18n-navy-2026-12-11.md §7）。新增的 help/toast/标题/AUTO/LUT 已全部中文。
"""


def main() -> int:
    force = "--force" in sys.argv
    if CARD.exists() and not force:
        print("%s exists -- use --force" % CARD)
        return 2
    for p in (BIN, PACK):
        if not p.exists():
            print("missing %s -- build it first" % p)
            return 2
    if sha(BIN) != BIN_SHA:
        print("navv19 BIN sha256 is %s, want %s -- refusing" % (sha(BIN), BIN_SHA))
        return 1
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        print("not a GXLD image")
        return 1

    spec = MC.CARDS[0]                       # 写-最小: the configuration navv19 already verified
    cfg = MC.CFG.format(**spec).encode("utf-8")
    if len(cfg) > 512:
        print("CFG is %d B (payload truncates over 512)" % len(cfg))
        return 1
    missing = [k for k in MC.SIX_KEYS if k.encode() not in cfg]
    if missing:
        print("CFG misses key masks:", missing)
        return 1
    pack = PACK.read_bytes()
    txt = HOWTO.format(bin_sha=sha(BIN), pack_sha=sha(PACK), pack_len=len(pack),
                       bin_len=len(blob), cfg_len=len(cfg)).encode("utf-8")

    CARD.mkdir(parents=True, exist_ok=True)
    (CARD / "GX9LDR.BIN").write_bytes(blob)
    (CARD / "NOVALANG.BIN").write_bytes(pack)
    (CARD / "NOVAHOLD.CFG").write_bytes(cfg)
    (CARD / "怎么用.txt").write_bytes(txt)

    print("card  %s" % CARD)
    print("  GX9LDR.BIN   %8d B sha256=%s" % (len(blob), sha(CARD / "GX9LDR.BIN")))
    print("  NOVALANG.BIN %8d B sha256=%s" % (len(pack), sha(CARD / "NOVALANG.BIN")))
    print("  NOVAHOLD.CFG %8d B %s" % (len(cfg), spec["osd_line"]))
    print("  怎么用.txt   %8d B" % len(txt))

    ok = sha(CARD / "GX9LDR.BIN") == sha(BIN)
    print("  BIN equals out/GX9LDR_NAVV19.BIN: %s" % ("PASS" if ok else "FAIL"))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                        str(CARD / "NOVAHOLD.CFG")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print("  check_card_cfg: %s  %s" % ("PASS" if r.returncode == 0 else "FAIL",
                                       (r.stdout.strip().splitlines() or [""])[-1]))
    return 0 if ok and r.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
