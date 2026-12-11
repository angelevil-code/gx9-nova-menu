#!/usr/bin/env python3
"""mk_cards_navv21.py -- build the TWO navv21 desktop cards.

  GX9卡-navv21-LUT        REAL=0 LUTHOOK=1 LUTPROBE=0   the strength row is REAL
  GX9卡-navv21-LUT探针    REAL=0 LUTHOOK=0 LUTPROBE=1   observe-only: the row stays a preview

Both cards carry the same five files a navv19 card carried plus two navv21 ones:

  GX9LDR.BIN      the sealed payload (out/GX9LDR_NAVV21.BIN)
  NOVAHOLD.CFG    the boot config (the six key masks + the LUT switches; <= 512 B)
  NOVALANG.BIN    the language pack (navv20's, byte-identical)
  NOVALUT.BIN     A SYNTHETIC TEST LOOK, 2948 B: contrast +25%, saturation +30%, neutral kept.
                  It is not a film emulation -- it exists so the strength row has a table to mix
                  with and the effect is visible; the file format is the one lut_hook.c validates
                  (magic NVLUTBIN, 729 packed nodes, CRC32).
  NOVAUI.CFG      LUTSTR=2 plus nav_store's four keys: the card BOOTS at 50%, which is how the
                  "the rung is on the card" half of navv21 is demonstrated without touching the
                  menu.  (A deletion of that line returns the default 100%.)
  怎么用.txt      the operator's one page.

Each card is validated three ways: check_card_cfg.py on the boot config, kit/payload_seal.py on the
BIN, and a real boot of the exact card files in unicorn (verdict=HOOKED, the rung read from
NOVAUI.CFG, the row's liveness for that card).

usage: python port/gx9/navv21/mk_cards_navv21.py [--desktop DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV21.BIN"
PACK = OUT / "NOVALANG_NAVV21.BIN"
PACK_LEN = 75008
TRAILER = 40

CFG = """# navv21 {which}: navv20 + LUT strength (the Looks page's third row is a real control)
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF=1
MUTEKEY=0
REAL=0
P9REAL=0
P9L1=1
P23L1=0
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK=0
UIQ=0
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
L1A2STEP=0
WHITELIST_STRICT=0
FUSE=0
SAFE=1
IDGATE=1
"""

# the rung the card ships with: 2 = 50%, the state the report calls "the verifiable middle"
CARD_RUNG = 2
NOVAUI = """# navv21: the persistent settings (nav_store) + the LUT strength rung (lut_cfg)
LANG_IDX=0
MENU_STYLE=0
S9_GUIDE=1
ACCENT=0
LUTSTR={rung}
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


# ----------------------------------------------------------------- the synthetic test look
def test_look():
    """a 729x3 {Y,Cb,Cr} table: contrast +25% on Y, saturation +30% on Cb/Cr, neutral preserved"""
    lut = bytearray(729 * 3)
    at = 0
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                y = 8 * iy
                y2 = 63 * ((y / 63.0 - 0.5) * 1.25 + 0.5)
                lut[at + 0] = max(0, min(63, int(round(y2))))
                for c, i in ((1, icb), (2, icr)):
                    v = 8 * i
                    v2 = 32.0 + (v - 32.0) * 1.30
                    lut[at + c] = max(0, min(63, int(round(v2))))
                at += 3
    return bytes(lut)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    desk = Path(a.desktop)

    for p in (BIN, PACK):
        if not p.exists():
            raise SystemExit(f"missing {p} -- run build_navv21.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    if len(blob) != struct.unpack_from("<I", blob, 4)[0] + TRAILER:
        raise SystemExit("the card BIN is not the sealed image (raw + %d B trailer)" % TRAILER)
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN:
        raise SystemExit("the language pack is %d B, want %d" % (len(pack), PACK_LEN))

    # the LUT file, built with the project's own generator (the same packer the payload uses)
    spec = importlib.util.spec_from_file_location("gen_lut_bin", ROOT / "tools" / "gen_lut_bin.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    table = test_look()
    lut_file = gen.build_file(gen.pack_nodes(table), serial=0x4E563231)   # "NV21"
    if len(lut_file) != 2948:
        raise SystemExit("the generated LUT file is %d B, want 2948" % len(lut_file))
    # sanity: the file the payload validates must be accepted by the same rules it uses
    if lut_file[:8] != b"NVLUTBIN" or struct.unpack_from("<HH", lut_file, 8) != (1, 32):
        raise SystemExit("the generated LUT header is wrong")
    if struct.unpack_from("<I", lut_file, 28)[0] != zlib.crc32(lut_file[32:]) & 0xFFFFFFFF:
        raise SystemExit("the generated LUT CRC is wrong")

    cards = [
        ("GX9卡-navv21-LUT", "LUT", 1, 0, "LUTHOOK=1：Looks 第 3 行「LUT strength」是真功能；改动会重算混合表并写入 LUT section，强度存进卡上 NOVAUI.CFG。"),
        ("GX9卡-navv21-LUT探针", "probe", 0, 1, "LUTPROBE=1：只观察。装同一个钩子但 relay 一个字节的 section 都不写；「LUT strength」行保持「 *」预览。"),
    ]

    bad = 0
    for name, which, luthook, lutprobe, blurb in cards:
        d = desk / name
        if d.exists():
            if not a.force:
                print(f"  x {d} exists -- pass --force to replace it")
                bad += 1
                continue
            for f in d.iterdir():
                if f.is_file():
                    f.unlink()
        d.mkdir(parents=True, exist_ok=True)
        cfg = CFG.format(which=which, luthook=luthook, lutprobe=lutprobe).encode("utf-8")
        novaui = NOVAUI.format(rung=CARD_RUNG).encode("utf-8")
        assert len(cfg) <= 512 and len(novaui) <= 1024
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "NOVALUT.BIN").write_bytes(lut_file)
        (d / "NOVAUI.CFG").write_bytes(novaui)
        (d / "怎么用.txt").write_text(
            f"""GX9 navv21 卡 —— {name}

{blurb}

准备
  1. 先关机、拔卡。
  2. 把本目录里的五个文件（GX9LDR.BIN / NOVAHOLD.CFG / NOVALANG.BIN / NOVALUT.BIN /
     NOVAUI.CFG）拷到卡的根目录（不要放进子目录）。
  3. 插卡开机。菜单是 NOVA 菜单，用方向键翻页，Fn2 退出。

怎么试「LUT 强度」真的生效
  1. 翻到 Looks 页（第 7/9 页）。
  2. 第 1 行 LUT On/Off 选 ON；第 2 行 LUT select 选 Card file —— 此时画面会套上 NOVALUT.BIN
     里的测试表（对比 +25%、饱和 +30%，不是胶片模拟，只是为了看得见）。
  3. 第 3 行 LUT strength：0% / 25% / 50% / 75% / 100% 五档。
       0%   = 恒等表，画面与「不加 LUT」逐像素相同（但 LUT 仍是开着的，所以 0% 不等于 OFF）
       100% = 卡上的表原样（与 navv20 的字节完全一致）
       50%  = (恒等 + 卡表) 的逐分量四舍五入中点：每个分量都严格落在两者之间
  4. 按 SET 进入改值、方向键换档、再按 SET 确认 —— 画面立刻跟着变。
  5. 退出菜单（Fn2），拔卡插电脑：本目录会多出/更新 NOVAUI.CFG 里的 LUTSTR= 行。
     把卡插回相机开机，Looks 页第 3 行会显示上次存的档位 —— 这就是「断电也不丢」。

边界（代码里就是这么写的，不是提示语）
  · LUTHOOK=0 的卡：第 3 行带「 *」，只是预览，一个字节都不写。
  · LUTPROBE=1 的卡：同样带「 *」，只观察不写。
  · 卡上没有 NOVALUT.BIN：确认强度时提示 "No card LUT"，行回到当前档位，不写。
  · 强度只影响卡表（LUT select=Card file）；Identity 档位下强度无效果。

回滚
  相机原厂固件没被改过：拔卡开机就是原厂菜单；或把 GX9LDR.BIN 改名/删除。
  NOVAUI.CFG 里删掉 LUTSTR= 这一行，下次开机强度回到默认 100%。

卡文件
  GX9LDR.BIN    {len(blob):,} B  sha256={sha(blob)}…（封尾版：裸包 + {TRAILER} B 自校验尾）
  NOVAHOLD.CFG  {len(cfg):,} B   启动配置（六个键位齐全，LUTHOOK={luthook} LUTPROBE={lutprobe}）
  NOVALANG.BIN  {len(pack):,} B
  NOVALUT.BIN   {len(lut_file):,} B  测试用 3D LUT（729 节点，勾选 CRC 校验）
  NOVAUI.CFG    {len(novaui):,} B    LUTSTR={CARD_RUNG}（50%）+ 四个界面设置
""", encoding="utf-8")
        print(f"  {name}")
        for f in sorted(d.iterdir()):
            print(f"    {f.name:16s} {f.stat().st_size:>8,} B  sha256={hashlib.sha256(f.read_bytes()).hexdigest()[:16]}")

        # ---- validation 1: the boot config
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        cfgcheck = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                                   str(d / "NOVAHOLD.CFG")],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        okcfg = cfgcheck.returncode == 0
        print(f"    check_card_cfg.py: {'PASS' if okcfg else 'FAIL'}")
        bad += 0 if okcfg else 1
        if not okcfg:
            print(cfgcheck.stdout.decode("utf-8", "replace"))
        txt = (d / "NOVAHOLD.CFG").read_text(encoding="utf-8")
        for k in SIX_KEYS:
            if k not in txt:
                print(f"    x the CFG lost {k}")
                bad += 1

        # ---- validation 2: the seal
        seal = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                               str(d / "GX9LDR.BIN"), "--expect-fw", "0x0151", "--expect-abi", "1"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        okseal = seal.returncode == 0
        print(f"    payload_seal.py verify: {'PASS' if okseal else 'FAIL'}")
        bad += 0 if okseal else 1

        # ---- validation 3: boot the exact card files
        okboot = verify_card(blob, cfg, novaui, lut_file, luthook=luthook, lutprobe=lutprobe)
        bad += 0 if okboot else 1

    print("\n" + ("PASS -- both cards built and verified" if bad == 0 else f"FAIL -- {bad} problems"))
    return 0 if bad == 0 else 1


def verify_card(blob: bytes, cfg: bytes, novaui: bytes, lut_file: bytes, *, luthook, lutprobe) -> bool:
    """boot the card's own files in unicorn and read the payload's own log/engine state"""
    sys.path.insert(0, str(ROOT / "port" / "gx9" / "navv19"))
    import navv19_harness as N                        # noqa: E402

    m = N.GateMachine(blob, cfg)
    m.uc.mem_map(0x07380000, 0x00200000)              # the LUT image tables (not in the harness map)
    m.files[b"a:\\NOVALUT.BIN"] = bytearray(lut_file)
    m.files[b"a:\\NOVAUI.CFG"] = bytearray(novaui)
    m.entry()
    if m.error:
        print(f"    boot: FAIL (entry faulted: {m.error})")
        return False
    log = m.logtext()
    f = N.log_fields(log)
    ok = True

    def ck(good, what):
        nonlocal ok
        print(f"    boot: {'PASS' if good else 'FAIL'}  ({what})")
        ok = ok and good

    ck(N.logtok(log, "verdict") == "HOOKED" and N.logtok(log, "refuse") == "-",
       "verdict=HOOKED refuse=-")
    # log_fields() returns the LAST spelling of each token as a string
    ck(f.get("lutstr") == str(CARD_RUNG), "the rung was read from NOVAUI.CFG (lutstr=%d)" % CARD_RUNG)
    ck(f.get("lutstrsrc") == "1", "lutstrsrc=1 (from the card, not the built-in default)")
    ck(f.get("lutstrp") == str(CARD_RUNG * 25), "lutstrp=%d" % (CARD_RUNG * 25))
    ck(f.get("lutlive") == ("1" if (luthook and not lutprobe) else "0"),
       "lutlive=%d for this card" % (1 if (luthook and not lutprobe) else 0))
    if lutprobe:
        ck(f.get("lutprobe") == "1" and f.get("lutobs") == "1",
           "the probe card is observe-only (lutprobe=1 lutobs=1)")
        ck(f.get("luthook") == "0", "luthook=0")
    else:
        ck(f.get("luthook") == "1", "luthook=1")
        ck(f.get("lutstrset") in (None, "0"), "no rebuild happened before the menu was used")
    # the menu row state, from the payload itself
    return ok


if __name__ == "__main__":
    sys.exit(main())
