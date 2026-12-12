#!/usr/bin/env python3
"""mk_cards_navv35.py -- the TWO navv35 desktop cards (the F4 dot pair).

  GX9卡-navv35-反相        AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 REAL=0.  The delivery card:
                          the swap hook keeps Fn2 alive, the LUT engine is armed ONCE at install,
                          every exchange is passed through, and the 2x2 magenta dot in the
                          top-right corner is the "this payload is running" tracer (F4).
                          a:\\NOVALUT.BIN is the INVERTED table (Y' = 63-Y), so a working LUT is a
                          negative picture -- visible from a metre away.
  GX9卡-navv35-反相-无点   the SAME card with AWAYDOT=0.  Exactly one variable differs, so
                          "dot but no look" (the firmware dropped our write) and "no dot"
                          (the payload never ran) can be told apart from the picture alone.

The new F1/F3 fields the log prints on these cards:
  lutsig=, lutshadow=, lutshadowok=, lutnonce=, lutnstep=, lutunit=, lr0=, t_install_ms=
and, on the card, a:`NAVAWAY.LOG` still gets the navv31 beacon line.

Each card: GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALANG.BIN / 怎么做.txt (8.3-safe names,
no subdirectories -- PAYLOAD-RULES 6).  The CFG of each card is checked by check_cfg_navv35.py with
its profile, the BIN by kit/payload_seal.py, and both cards are booted in unicorn before they are
written.

usage: python port/gx9/navv35/mk_cards_navv35.py [--desktop DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV35.BIN"
PACK = OUT / "NOVALANG_NAVV35.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"
TRAILER = 40
SEC_OFF = 0x14E4
LUT_IMG1 = 0x0739D888
SIG_OFF = 0xB70
AWAY_DOT_WORD = 0xFF00FFFF
SCR_W = 720

CFG = """# navv35 AWAY card (unspelled keys keep the payload default)
HOOK=1
PROBE=0
FRAMES=6000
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
LUTPROBE=0
LUTHOOK=1
LUTSTR=4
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
AWAYDB=0
AWAYBOTH=1
AWAYLOG=1
AWAYDOT={awaydot}
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARDS = [
    dict(name="GX9卡-navv35-反相", profile="lutdot", awaydot=1,
         line="AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 REAL=0（NOVALUT.BIN = 反相表）",
         what="取景画面应当整幅反相（白纸变黑、黑字变白），右上角有一个 2x2 的品红点"),
    dict(name="GX9卡-navv35-反相-无点", profile="lutoff", awaydot=0,
         line="AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=0（对照卡：只少那个点）",
         what="画面和上面那张一样反相，但右上角没有品红点（这一张只用来验证 F4 的点）"),
]

CARD_TAIL = """════ navv35：第一次开机就要看见 LUT（F1/F3/F4）+ AWAY 直通 ════
  本卡：{what}
  CFG：{line}

【这一版修了什么】（reports/navv35-2026-12-12.md）
  F1 每次开机换一次 LUT 签名。固件门闸（0x0403E87E）在"模式表已经是 7"时，
     只有 section 的签名与固件影子（0x06359738[unit*8]）不同才会上传。navv31 之前
     每趟都写同一个固定 serial，一旦固件认为"这张表已经装过"，450 次写入全被丢弃——
     这就是"第一次开机没效果、第二次开机才有"的根因。navv35 在 lut3d_init() 里
     先读影子，再把 serial 低 24 位换成"这一趟的 nonce"，并保证与影子一定不同。
  F3  日志里的 lutflags=/lutmode= 不再是编译期常量，而是 section 的真值；新增
     lutsig=/lutshadow=/lutshadowok=/lutnonce=/lutnstep=/lutunit=/lutlr0=/t_install_ms=。
     另外在读完卡配置后立刻写一行 when=boot 的 boot beacon（同一个 NOVAHOLD.LOG），
     所以"这一趟没跑到 install"也能在卡上看见。
  F4  AWAYDOT=1 时，在取景缓冲右上角画一个 2x2 品红点（每帧）。它是三态判据：
     有点有反相 = 正常；有点没反相 = 载荷在跑但 LUT 被门闸/路径丢弃；没点 = 载荷没装上。

【插卡后应该看到什么】（验收判据）
  1) 开机后取景画面 = 相机自己的实时取景（不是我们的菜单），画面会随镜头实时变化。
  2) NOVALUT.BIN 是"反相表"（Y' = 63 - Y，颜色不动）：取景应当是【整幅负片】。
     本卡的 look 强度 LUTSTR=4 = 100%。
  3) 右上角应当有一个很小的【品红点】（2x2 像素，靠近画面右边缘上方）。
     · 有反相 + 有点 = 这一趟 LUT 被消费了（第一次开机就应该这样）。
     · 有点、没反相 = 载荷在跑，LUT 写入被固件丢弃（把日志三个字段抄下来）。
     · 连点都没有 = 载荷没跑到 install（看重启后 when=boot 那一行）。
  4) 相机自己的 OSD（对焦框/参数/网格）应当照常显示（AWAY 下我们故意不碰 OSD 平面）。
  5) Fn2 点一下 = 进我们的菜单（按下即生效）；再点一下 = 回取景；按住 2 秒 = 退出并还原。

【怎么看日志】（卡根 a:\\NOVAHOLD.LOG）
  正常情况下最后一次写的 when=install / when=final 行里应当有：
      verdict=HOOKED away=1 awaystate=pass awaylut=1 luthook=1 lutcard=1 lutstr=4
      lutf=<增长> apbl=<增长> apfix=<应当是 0>
      lutflags=0x07 lutmode=7 lutunit=<0/1>
      lutsig=0x????????????????    ← 这一趟写进 section 的签名（F1，每趟不同）
      lutshadow=0x????????????????  ← 固件影子（上一趟留下的"已装"签名）
      lutshadowok=1  lutnonce=0x????????  lutnstep=<0/1/2>
      lutlr0=0x0403F322（dispatcher）或 0x0403E07A（fixed-image）
      t_install_ms=<毫秒>
  · lutsig= 与 lutshadow= 一定不同（F1 就靠这一点强制首帧重传）。
  · 如果启动时就崩了/被门拒绝，日志里会只剩一行 when=boot：说明载荷跑到了、但没到 install。
  · 直通期间每 200 次交换重写一次摘要（when=final），每次状态变化还写 a:\\NAVAWAY.LOG。

【不要做的事】
  · 不要用 v1.51 以外的固件（载荷有身份门禁，会直接拒绝，不会写任何东西）。
  · 一张卡只放一套文件；不要放子目录、不要改名。
  · 一张卡只改一个变量（本卡与"无点"卡唯一的区别就是 AWAYDOT）。

【文件清单】
  GX9LDR.BIN   {bin_len} B  载荷本体（sealed GXLD，{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件（上面那些键）
  NOVALUT.BIN  {lut_len} B  3D LUT 表（反相表）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件
"""


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sig_conv_ok(sig: bytes) -> bool:
    """F1: byte3='L', u16@4=0x5800|serial>>24 (inverted card: 0x54/0x58), u16@6='3L'."""
    return (len(sig) == 8 and sig[3] == 0x4C and sig[4] == 0x54 and sig[5] == 0x58
            and sig[6] == 0x33 and sig[7] == 0x4C)


def verify_cards(blob: bytes, lutbin: bytes, cases) -> int:
    """boot every card's CFG in unicorn and assert what the AWAY mode must do."""
    sys.path.insert(0, str(HERE))
    import navv35_harness as H                                     # noqa: E402
    import test_novanav_keys as T                                  # noqa: E402
    from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,   # noqa: E402
                                   UC_ARM_REG_SP)

    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    bad = 0
    for name, cfg, profile, awaydot in cases:
        print("  -- %s (%s, awaydot=%d)" % (name, profile, awaydot))
        checks = []
        try:
            m = H.boot(blob, cfg, files={b"a:\\NOVALUT.BIN": lutbin})
            log = m.logtext()
            tok = lambda k: H.tok(m, k)                              # noqa: E731
            checks.append(("verdict HOOKED", tok("verdict") == "HOOKED"))
            checks.append(("away=1 awaystate=pass",
                           tok("away") == "1" and tok("awaystate") == "pass"))
            checks.append(("composed=0 (nothing painted at boot)", tok("composed") == "0"))
            checks.append(("osdskip=1 (the OSD plane is deliberately untouched)",
                           tok("osdskip") == "1" and tok("osdoff") == "0"))
            checks.append(("awaylut=1 (the engine was armed at install)", tok("awaylut") == "1"))
            checks.append(("luthook=1 lutst=1 lutcard=1 lutstr=4",
                           tok("luthook") == "1" and tok("lutst") == "1"
                           and tok("lutcard") == "1" and tok("lutstr") == "4"))
            checks.append(("lutflags=0x07 lutmode=7 (the section's truth after the auto-arm)",
                           tok("lutflags") == "0x07" and tok("lutmode") == "7"))
            checks.append(("t_install_ms>0", int(tok("t_install_ms") or 0) > 0))
            sec = LUT_IMG1 + SEC_OFF
            raw = bytes(m.uc.mem_read(sec, 0xB78))
            sig = raw[SIG_OFF:SIG_OFF + 8]
            checks.append(("the image section is flags=0x07 mode=7",
                           raw[4] == 0x07 and int.from_bytes(raw[8:12], "little") == 7))
            checks.append(("F1: the signature keeps byte3='L' / 0x54,0x58 / '3L'", sig_conv_ok(sig)))
            checks.append(("F1: the low 24 bits are NOT the card file's 4E5649",
                           sig[0:3] != bytes.fromhex("4e5649")))
            checks.append(("F1: lutsig= equals the section signature",
                           tok("lutsig") == "0x" + sig.hex().upper()))
            checks.append(("F1: lutsig= differs from lutshadow=", tok("lutsig") != tok("lutshadow")))
            checks.append(("F3: lutshadowok=1 lutunit=0 and lutnonce printed",
                           tok("lutshadowok") == "1" and tok("lutunit") == "0"
                           and tok("lutnonce") not in (None, "")))
            frames = H.call(m, syms, "lut3d_relay_frames")
            m.uc.mem_write(0x0403E990, b"\x70\x47")
            m.uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
            m.uc.reg_write(UC_ARM_REG_R0, sec)
            m.uc.reg_write(UC_ARM_REG_LR, 0x0403F322)
            m.uc.emu_start(0x0403F31E | 1, 0x0403F322 & ~1, count=2_000_000)
            checks.append(("firing the real apply site still reaches the relay",
                           H.call(m, syms, "lut3d_relay_frames") == frames + 1))
            H.call(m, syms, "log_periodic")
            checks.append(("F3: lutlr0=0x0403F322 after the dispatcher apply",
                           tok("lutlr0") == "0x0403F322"))
            checks.append(("no suppression machinery ran (eglw=0)", tok("eglw") == "0"))
            # F4: the dot pair is the only difference between the two cards
            for _ in range(3):
                m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("3 exchanges passed through, none suppressed",
                           tok("apass") == "3" and tok("suppressed") == "0"))
            checks.append(("awaydot= is the card's value", tok("awaydot") == str(awaydot)))
            rec = int(tok("rec"), 16)
            stride = m.u16(rec + 0x0C)
            fbm = m.fb_after()
            base = 0x09A00000
            # the dot is painted into st.back (latched at entry), so find it by VALUE, not by
            # guessing which buffer the record names after the swaps
            hits = [i for i in range(0, len(fbm) - 4, 4)
                    if struct.unpack_from("<I", fbm, i)[0] == AWAY_DOT_WORD]
            cols = ((SCR_W - 4) * 4, (SCR_W - 3) * 4)
            placed = None
            for buf in (0x09DB0800 - base, 0x09A2C800 - base):
                rel = [h - buf for h in hits if h >= buf]
                if len(rel) == len(hits) and rel and all(r % stride in cols for r in rel):
                    if sorted(r // stride for r in rel) == [0, 0, 1, 1]:
                        placed = buf
            if awaydot:
                checks.append(("F4: the 2x2 magenta marker is at the back buffer's top-right",
                               placed is not None and len(hits) == 4))
                checks.append(("F4: awaydots= counts the paints", int(tok("awaydots") or 0) > 0))
            else:
                checks.append(("F4: AWAYDOT=0 paints nothing", hits == []))
                checks.append(("F4: awaydots=0", tok("awaydots") == "0"))
            # ONE press opens the menu, a second closes it (navv31's Fn2 rule, unchanged)
            T.write_key(m, 0x480)
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("ONE press sample opens the menu (navv31's press-edge rule)",
                           tok("awaystate") == "menu" and tok("awaytap") == "1"))
            T.write_key(m, 0)
            m.wrapper()
            T.write_key(m, 0x480)
            m.wrapper()
            T.write_key(m, 0)
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("a second tap returns to the live view",
                           tok("awaystate") == "pass" and tok("awaysw") == "2"))
            raw2 = bytes(m.uc.mem_read(sec, 0xB78))
            checks.append(("the LUT section is still ours after the menu cycle",
                           raw2[4] == 0x07 and sig_conv_ok(raw2[SIG_OFF:SIG_OFF + 8])))
            # the hold: 2 s -> EXIT_HARD with navv22's notice, then the restore
            T.write_key(m, 0x480)
            m.wrapper()
            m.clock += 2100
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("holding 2 s requests the hard exit (exit=hard)", tok("exit") == "hard"))
            m.clock += 2100
            m.wrapper()
            checks.append(("after the notice hold the flight is released (restore=ok)",
                           tok("released") == "1" and tok("restore") == "ok"))
            checks.append(("... and the funnel is the camera's again",
                           m.u32(H.FUNNEL) == H.FUNNEL_ORIG))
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
        raise SystemExit("missing %s -- run build_navv35.sh first" % BIN)
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit("not the sealed artefact: %d B, size word %d, trailer %r"
                         % (len(blob), size, blob[size:size + 4]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit("the language pack is %d B %s -- want %d B %s"
                         % (len(pack), sha(PACK), PACK_LEN, PACK_SHA))
    if not LUTSRC.exists():
        raise SystemExit("missing %s (out/lut-jpeg-test/mk_invert_lut.py builds it)" % LUTSRC)
    lutbin = LUTSRC.read_bytes()
    if len(lutbin) != LUT_LEN or sha(LUTSRC) != LUT_SHA:
        raise SystemExit("the inverted LUT is %d B %s -- want %d B %s"
                         % (len(lutbin), sha(LUTSRC), LUT_LEN, LUT_SHA))
    print("artefact %s: %d B (raw %d + %d) sha256=%s" % (BIN.name, len(blob), size, TRAILER,
                                                         sha(BIN)))
    print("pack     %s: %d B sha256=%s" % (PACK.name, len(pack), sha(PACK)))
    print("lut      %s: %d B sha256=%s (inverted Y'=63-Y)\n" % (LUTSRC.name, len(lutbin),
                                                                sha(LUTSRC)))

    bad = 0
    cases = []
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(awaydot=spec["awaydot"]).encode("utf-8")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack), lut_len=len(lutbin),
                               **spec).encode("utf-8")
        print("=== %s" % spec["name"])
        if len(cfg) > 512:
            print("  x the CFG is %d B (the payload truncates over 512)" % len(cfg))
            bad += 1
            continue
        missing = [k for k in SIX_KEYS if k.encode() not in cfg]
        print("  six key masks: %s  (%s)" % ("PASS" if not missing else "FAIL",
                                             ", ".join(SIX_KEYS)))
        if missing:
            bad += 1
        # the two cards may differ ONLY in AWAYDOT (one variable per experiment)
        if cases:
            prev = cases[0][1].decode().splitlines()
            now = cfg.decode().splitlines()
            diff = [(x, y) for x, y in zip(prev, now) if x != y]
            print("  the two cards differ in: %s" % diff)
            if len(diff) != 1 or diff[0] != ("AWAYDOT=1", "AWAYDOT=0"):
                print("  x the cards must differ in exactly AWAYDOT")
                bad += 1
        if d.exists() and not a.force:
            print("  ! %s already exists -- left alone (use --force to replace)" % d)
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALUT.BIN").write_bytes(lutbin)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么做.txt").write_bytes(txt)
        print("  GX9LDR.BIN   %d B  sha256=%s" % (len(blob), sha(d / "GX9LDR.BIN")))
        print("  NOVAHOLD.CFG %d B  %s" % (len(cfg), spec["line"]))
        print("  NOVALUT.BIN  %d B  sha256=%s" % (len(lutbin), sha(d / "NOVALUT.BIN")))
        print("  NOVALANG.BIN %d B  sha256=%s" % (len(pack), sha(d / "NOVALANG.BIN")))
        print("  怎么做.txt    %d B" % len(txt))
        for prof in (spec["profile"], None):
            args = [sys.executable, "-B", str(HERE / "check_cfg_navv35.py"),
                    str(d / "NOVAHOLD.CFG")]
            if prof:
                args += ["--profile", prof]
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env)
            out = [ln for ln in r.stdout.splitlines() if ln.strip()]
            print("  check_cfg_navv35%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                    "PASS" if r.returncode == 0 else "FAIL",
                                                    out[-1] if out else ""))
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV35.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["profile"], spec["awaydot"]))

    print("\nverifying the cards in unicorn (AWAY pass state; dot on/off; LUT armed)")
    bad += verify_cards(blob, lutbin, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards: one pass-through BIN, one LUT table, and AWAYDOT as the only "
          "difference between the two." % len(CARDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
