#!/usr/bin/env python3
"""mk_cards_navv30.py -- the TWO navv30 desktop cards (the PHOTO look + its CAPLUT=0 control).

  GX9卡-拍照LUT        AWAY=1 LUTHOOK=1 LUTSTR=4 CAPLUT=1 REAL=0, with the INVERTED NOVALUT.BIN.
                       Live view: the LUT pass-through (navv28) -- the frame on the LCD is the
                       camera's own, with the firmware's LUT applied, so the picture is a NEGATIVE.
                       Photo:    CAPLUT hands the same 2916-node table to the stills develop record,
                       so the JPEG the camera writes ALSO carries the negative.
                       => 取景反相 + 照片也反相 is the whole point of navv30.
  GX9卡-拍照LUT-对照    the SAME CFG with CAPLUT=0 (byte-identical apart from that one value).
                       Live view must still be the NEGATIVE (navv28's pass-through); the photo must
                       be NORMAL.  Comparing the two cards isolates "the look reached the JPEG"
                       from "the live view was already inverted".

Each card: GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALANG.BIN / 怎么做.txt (8.3-safe names, no
subdirectories -- PAYLOAD-RULES 6).  The CFG of each card is checked by check_cfg_navv30.py with its
profile, the BIN by kit/payload_seal.py, and both cards are booted in unicorn (CAPLUT armed vs not,
the three site words, the near stub page) before they are written.

usage: python port/gx9/navv30/mk_cards_navv30.py [--desktop DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV30.BIN"
PACK = OUT / "NOVALANG_NAVV30.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"
TRAILER = 40

CFG = """# navv30: AWAY (LUT pass-through) + CAPLUT (the same table in the PHOTO record).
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
P23L1=1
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
LUTPROBE=0
LUTHOOK=1
LUTSTR=4
CAPLUT={caplut}
CAPLUT_SCOPE=0
L1A2STEP=0
WHITELIST_STRICT=0
SUBMIT_GUARD=0
GUARD_WIN=1
GUARD_MEASURE=0
PSTYLE_PROBE=0
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
UNINSTALL=0
FUSE=0
SAFE=1
IDGATE=1
AWAY=1
"""

CARDS = [
    dict(name="GX9卡-拍照LUT", profile="caplut", caplut=1,
         line="AWAY=1 LUTHOOK=1 CAPLUT=1 LUTSTR=4 REAL=0（NOVALUT.BIN = 反相表）",
         what="取景应当整幅反相，**拍出来的照片也应当反相** —— 这就是 navv30 的全部目的"),
    dict(name="GX9卡-拍照LUT-对照", profile="caplutoff", caplut=0,
         line="AWAY=1 LUTHOOK=1 CAPLUT=0 LUTSTR=4 REAL=0（除了 CAPLUT=0 其余逐字节相同）",
         what="取景仍然整幅反相（navv28 的直通），但**照片应当正常** —— 唯一能把"
              "“照片带 look”和“取景本来就反了”分开的对照"),
]

CARD_TAIL = """════ navv30：LUT 进 JPEG（CAPLUT）—— 取景可见 + 照片也带 look ════
  本卡：{what}
  CFG：{line}

【这一版做了什么】
  navv26/navv28 把 LUT 写进**显示链的 section**，所以固件自己画的实时取景带着 look（AWAY=1 让
  相机自己那一帧正常上屏，于是 look 第一次能被看见）。但**拍照是另一条链**：相机为每张照片
  在栈上现建一个 develop record（0x040513BC），再交给 0x041D09C0 -> 0x041C7E80 去生成 section。
  那条链不读我们的显示 section，所以 JPEG 一直是出厂画面。
  CAPLUT 就是在那个 record 上补字段：让固件自己把同一张 729 节点表搬进照片的 section。
  我们不写 EEP、不写设置、不改固件代码里的 0x041C7E80，只改栈上的临时 record（每张照片一次）。

【插卡后应该看到什么】（这是验收判据）
  1) 开机后取景画面 = 相机自己的实时取景（不是我们的菜单、不是冻结的一帧），而且
     **整幅反相**（白纸变黑、黑字变白，颜色大体不动）—— 与 navv28 的直通卡一致。
  2) **拍一张照片，回放看：照片也应当是反相的**（与取景同样的负片观感）。
     · 本卡（CAPLUT=1）：取景反相 + 照片反相。
     · 对照卡（CAPLUT=0）：取景反相 + **照片正常**。
     两张卡必须在这条上明显不同；如果两张照片都正常 → CAPLUT 没生效（看下面的日志）；
     如果两张照片都反相 → 说明照片的 look 不是 CAPLUT 给的，需要查（见第 5 节）。
  3) 相机自己的 OSD（对焦框/参数/网格）照常显示（AWAY 下我们故意不碰 OSD 平面）。
  4) 点一下 Fn2 = 进我们的菜单（这时才占屏）；再点一下 = 回取景。
     按住 Fn2 约 2 秒 = 退出载荷。

【日志怎么看】（卡根目录 a:\\NOVAHOLD.LOG）
  CAPLUT 卡应当有：
      caplut=1 caplutn=2 caplutsel=1 caplutd=0x........ caplutnodes=0x........
      caplutfA=<拍一张 +1> caplutfB=<应当与 A 相等> caplutrel=0
  对照卡应当【完全没有】caplut= 这一行（CAPLUT=0 时一个字节都不读、不写）。
  · caplutfA 每拍一张 +1：我们的注入点真的被走到；
  · caplutfB 与 caplutfA 相等：同一次 develop 里 sec[4] 也被改成 0x07；
  · 若 caplut=skip nolut → 卡上 LUTHOOK 不是 1（没有表可注，属于预期拒绝）。

【如果照片异常，第一时间这样做】
  我们写进 record 的两个字 record+0x190 / record+0x194 的语义**没有证明**（C 级）。固件只在
  “命中自定义 LUT 分支”时把它们搬到 image+0x2054/0x2058，全镜像找不到读点。若照片出现异常
  （花屏、偏色、尺寸/元数据异常），**第一时间把这两处改回固件原值再试** ——
  在本版里就是把 caplut.c 的 build_desc 之后那两条 `record+0x190/0x194 = 0` 改回“不写”
  （或把 CAPLUT 设回 0），确认异常是否消失，再决定下一步。报告 §6 有完整说明。

【怎么操作】
  · 插卡 -> 开机（约 3 秒 settle）-> 看取景（应当反相）-> 拍一张 -> 回放看照片（CAPLUT 卡应当反相）。
  · 点 Fn2 进菜单 / 再点回取景；按住 2 秒退出（屏幕显示 Restored: OK）；或直接拔卡（看门狗）。
  · 完全清空 RAM：拔电池 >= 2 分钟（GX9 关机并不清 RAM）。

【不要做的事】
  · 不要用 v1.51 以外的固件（身份门禁会拒绝，不会写任何东西）。
  · 不要把两张卡的文件混在同一张卡上。
  · 一次只改一个变量（实验纪律）。

【文件清单】
  GX9LDR.BIN   {bin_len} B  载荷本体（sealed GXLD，{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件（上面那些键）
  NOVALUT.BIN  {lut_len} B  3D LUT 表（反相表；取景与照片共用同一张）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件
"""


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify_cards(blob: bytes, lutbin: bytes, cases) -> int:
    """boot every card's CFG in unicorn and assert what CAPLUT must do."""
    sys.path.insert(0, str(HERE))
    import navv30_harness as H                                     # noqa: E402

    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    bad = 0
    for name, cfg, profile in cases:
        print("  -- %s (%s)" % (name, profile))
        checks = []
        try:
            m = H.boot_caplut(blob, cfg, files={b"a:\\NOVALUT.BIN": lutbin})
            log = m.logtext()
            tok = lambda k: H.tok(m, k)                              # noqa: E731
            checks.append(("verdict HOOKED", tok("verdict") == "HOOKED"))
            checks.append(("away=1 awaystate=pass (the live view is the camera's own)",
                           tok("away") == "1" and tok("awaystate") == "pass"))
            checks.append(("awaylut=1 (navv28's pass-through still arms the display LUT)",
                           tok("awaylut") == "1"))
            if profile == "caplut":
                checks.append(("caplut=1 caplutn=2 caplutsel=1",
                               tok("caplut") == "1" and tok("caplutn") == "2"
                               and tok("caplutsel") == "1"))
                checks.append(("the site words are patched",
                               m.u32(H.CAPLUT_SITE_A) != H.CAPLUT_SITE_A_ORIG
                               and m.u32(H.CAPLUT_SITE_B) != H.CAPLUT_SITE_B_ORIG))
                checks.append(("the site C is NOT patched (CAPLUT_SCOPE=0)",
                               m.u32(H.CAPLUT_SITE_C) == H.CAPLUT_SITE_C_ORIG))
                st = m.rd(H.CAPLUT_STUB_A, 0x34)
                checks.append(("stub A carries D and the continuation",
                               int.from_bytes(st[0x2C:0x30], "little")
                               == int(tok("caplutd"), 16)
                               and int.from_bytes(st[0x30:0x34], "little") == 0x04051C87))
                checks.append(("the style byte store is in stub A",
                               bytes.fromhex("8df82a20") in st))
                checks.append(("the display section still carries flags 0x07 / mode 7",
                               bytes(m.uc.mem_read(0x0739D888 + 0x14E4 + 4, 1))[0] == 0x07))
            else:
                checks.append(("no caplut= token at all (CAPLUT=0 reads nothing)",
                               "caplut=" not in log))
                checks.append(("the three site words are the analysed originals",
                               m.u32(H.CAPLUT_SITE_A) == H.CAPLUT_SITE_A_ORIG
                               and m.u32(H.CAPLUT_SITE_B) == H.CAPLUT_SITE_B_ORIG
                               and m.u32(H.CAPLUT_SITE_C) == H.CAPLUT_SITE_C_ORIG))
                checks.append(("the near stub page is untouched 0xFF",
                               m.rd(H.CAPLUT_SLOT, 0x100) == b"\xff" * 0x100))
                checks.append(("the live view is still the navv28 pass-through",
                               tok("awaylut") == "1" and tok("luthook") == "1"))
        except (SystemExit, Exception) as exc:                        # noqa: BLE001
            checks.append(("boots", False))
            print("     x %s: %s" % (type(exc).__name__, exc))
        for what, ok in checks:
            print("     %s %s" % ("PASS" if ok else "FAIL", what))
        if not all(ok for _, ok in checks):
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv30.sh first" % BIN)
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit("not the sealed artefact: %d B, size word %d, trailer %r"
                         % (len(blob), size, blob[size:size + 4]))
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit("the language pack is not navv19's (%d B)" % len(pack))
    lutbin = LUTSRC.read_bytes()
    if len(lutbin) != LUT_LEN or sha(LUTSRC) != LUT_SHA:
        raise SystemExit("the inverted NOVALUT.BIN is not the pinned table")
    print("mk_cards_navv30: BIN %d B  sha256 %s" % (len(blob), sha(BIN)[:16]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN), "--expect-fw", "0x0151", "--expect-abi", "1"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("payload_seal verify refused the card BIN:\n" + (r.stdout or ""))

    cases = []
    for c in CARDS:
        cfg = CFG.format(caplut=c["caplut"]).encode("utf-8")
        cases.append((c["name"], cfg, c["profile"]))
    print("mk_cards_navv30: verifying the two cards in unicorn")
    bad = verify_cards(blob, lutbin, cases)
    if bad:
        raise SystemExit("%d card(s) failed verification -- nothing written" % bad)

    for c in CARDS:
        d = desk / c["name"]
        if d.exists() and not a.force:
            raise SystemExit("%s exists -- use --force" % d)
        d.mkdir(parents=True, exist_ok=True)
        cfg = CFG.format(caplut=c["caplut"]).encode("utf-8")
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALUT.BIN").write_bytes(lutbin)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么做.txt").write_text(
            CARD_TAIL.format(what=c["what"], line=c["line"], bin_len=len(blob), raw_len=size,
                             trailer=TRAILER, cfg_len=len(cfg), lut_len=len(lutbin),
                             pack_len=len(pack)), encoding="utf-8")
        print("mk_cards_navv30: %s  (%d B CFG, %d files)" % (d, len(cfg), len(os.listdir(d))))
        # the CFG is judged by THIS version's checker, with its profile
        chk = subprocess.run([sys.executable, "-B", str(HERE / "check_cfg_navv30.py"),
                              str(d / "NOVAHOLD.CFG"), "--profile", c["profile"]],
                             capture_output=True, text=True)
        tail = (chk.stdout or "").strip().splitlines()[-1:]
        if chk.returncode != 0:
            raise SystemExit("check_cfg_navv30 refused %s: %s" % (d, tail))
        print("   cfg: %s" % (tail[0] if tail else "ok"))
    print("mk_cards_navv30: PASS -- both cards written to %s" % desk)
    return 0


if __name__ == "__main__":
    sys.exit(main())
