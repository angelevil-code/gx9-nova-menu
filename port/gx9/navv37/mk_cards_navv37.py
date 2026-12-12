#!/usr/bin/env python3
"""mk_cards_navv37.py -- the TWO navv37 desktop cards (the inverted LUT pass-through + its control).

  GX9卡-navv37-反相     AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 REAL=0.  The card this delivery exists
                        for:
                        the swap hook keeps a hook installed (Fn2), the LUT engine is armed ONCE
                        at install, and every exchange is passed through -- the camera's own live
                        frame, with the LUT applied by the firmware, is what the LCD scans.
                        a:\\NOVALUT.BIN is the INVERTED table (Y' = 63-Y, Cb/Cr unchanged), so a
                        correct picture is a NEGATIVE: white paper turns black.  That is visible
                        from a metre away, which is the point (reports/lut-jpeg-test 1).
  GX9卡-navv37-反相-无LUT  AWAY=1 LUTHOOK=0.  The control: the SAME firmware path (same hook site,
                        same pass-through, same Fn2 toggle) with no LUT engine.  No section byte is
                        written, a:\\NOVALUT.BIN is never opened, and the picture must be the
                        factory picture -- normal, not inverted.  Comparing the two cards isolates
                        "the LUT reached the live view" from "something else changed the picture".

Each card: GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALANG.BIN / 怎么做.txt (8.3-safe names,
no subdirectories -- PAYLOAD-RULES 6).  The CFG of each card is checked by check_cfg_navv37.py with
its profile, the BIN by kit/payload_seal.py, and both cards are booted in unicorn (AWAY=1, pass
state, LUT armed vs not) before they are written.

usage: python port/gx9/navv37/mk_cards_navv37.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV37.BIN"
PACK = OUT / "NOVALANG_NAVV37.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"
TRAILER = 40

CFG = """# navv37 AWAY card (unspelled keys keep the payload default)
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
LUTHOOK={luthook}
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
AWAYDOT=1
KEYPOLL=5
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARDS = [
    dict(name="GX9卡-navv37-反相", profile="lut", luthook=1,
         line="AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 REAL=0 AWAYBOTH=1 AWAYLOG=1（NOVALUT.BIN = 反相表）",
         what="看到的就是 LUT：取景画面应当整幅反相（白纸变黑、黑字变白），菜单不占屏；"
              "Fn2 点一下进菜单、再点一下回取景、按住 2 秒退出"),
    dict(name="GX9卡-navv37-反相-无LUT", profile="lutoff", luthook=0,
         line="AWAY=1 LUTHOOK=0（对照卡：同样的直通路径，不装 LUT 引擎）",
         what="取景画面应当完全正常（不反相），这是“画面变了”到底是不是 LUT 造成的唯一对照"),
]

CARD_TAIL = """════ navv37：LUT 直通（AWAY）—— 这次 LUT 是在取景画面里看见的 ════
  本卡：{what}
  CFG：{line}

【AWAY 是什么】
  以前每一版载荷都会“抢屏”：把相机要显示的那一帧按住不换，改成画我们的菜单。
  于是固件自己画的那一帧根本不上屏 —— LUT 明明写进了显示链的 section，用户却在取景画面里
  永远看不到它（reports/lut-jpeg-test-2026-12-12.md §0 第 1 条）。
  AWAY=1 就是反过来：钩子照样装着（Fn2 要用它，LUT 的两个 apply 站点也要它），
  但每一帧都放行 —— 相机自己的取景画面正常上屏，固件按 section 里的表算出来的 LUT 就在画面上。
  我们一个像素都不画、一帧都不冻、索引也不改写。

【插卡后应该看到什么】（这是验收判据）
  1) 开机后取景画面 = 相机自己的实时取景（不是我们的菜单，也不是冻结的一帧）。
     屏幕上不该出现我们的界面；画面应当会随镜头移动而实时变化。
  2) 本卡的 NOVALUT.BIN 是“反相表”（Y' = 63 - Y，颜色不动）：
     · 直通卡（GX9卡-navv37-反相）：取景应当是【整幅负片】—— 白纸变黑、黑字变白；
     · 无 LUT 对照卡（GX9卡-navv37-反相-无LUT）：取景应当【完全正常】。
     两张卡必须是“明显不同”的两种画面。若两张一样正常 → LUT 没有作用到取景链（见第 5 节）。
  3) 相机自己的 OSD（对焦框/参数/网格）应当照常显示 —— 本卡虽然写了 OSDOFF=1，
     但 AWAY 下我们故意不碰 OSD 平面（日志 osdskip=1），这一条同时也在回答
     “LUT 会不会依赖关掉 OSD 才生效”。
  4) **Fn2 点一下（按下即生效，不用等松开）= 切到我们的菜单**（这时才抢屏）；
     **再点一下 = 回到取景**（菜单里 LUT 照常生效，退出菜单 LUT 继续）。
  5) 菜单里第 6 页（Looks）可以改 LUT 强度：改完确认，回到取景立刻能看到变化。

【怎么操作】
  · 插卡 -> 开机（约 3 秒 settle）-> 看取景画面。
  · **点一下 Fn2**：进菜单（按下就切；navv37 起，直通里按键由 5 ms 的采样任务抓，
    **不再依赖“恰好被某一帧看到”**——上一版就是在这里漏掉的）。菜单里可以照常用上下/确认；
    **再点一下 Fn2** 回到取景。
  · **按住 Fn2 约 2 秒**：退出载荷，屏幕显示 Restored: OK，然后回到相机标准状态。
  · 也可以直接拔卡：看门狗会在两秒左右把一切还原。
  · 完全清空 RAM：拔电池 >= 2 分钟（GX9 关机并不清 RAM）。

【日志怎么看】（卡根目录 a:\\NOVAHOLD.LOG）
  装好（when=install）之后应当有：
      away=1 awaystate=pass awaylut=1 awaykey=0x00000080 osdskip=1
      luthook=1 lutst=1 lutcard=1 lutstr=4 lutf=<会增长> apbl=<会增长>
      awaytap=0 awayseen=0 awaypix=0x00 awaydb=0 awayboth=1 awaylog=1
      awaykp=5 awaykptask=1 awaypoll=<会增长> awayhit=<按一下会增长> awayedge=<按下沿数>
      awayfed=<被钩子用掉的按下沿数> awaykwn=1 awaykw=0x00000480
  · lutf/apbl 是固件每调用一次 LUT apply 就 +1 的计数；只要它在长，
    就证明我们的钩子在“不抢屏”的前提下仍然被固件调用（这是本卡最关键的一行）。
  · 直通期间每隔 200 次交换，载荷会自己把摘要重写一次（when=final）——
    navv28 在直通里一行都不写，所以“按了没反应”和“钩子没跑”在卡上分不出来。
  · **keys=**：navv37 起，直通里按下 Fn2 也会让 keys= 增长（上一版 AWAY 路径从不加这个计数，
    所以卡上永远 keys=0 —— 那不代表没收到键，只代表没人统计）。**这是本卡最该看的一行。**
  · **awaykp / awaykptask / awaypoll / awayhit / awayedge / awayfed / awaykw** 是 navv37 新增的
    证据，专门回答“Fn2 到底有没有被看见、看见的是什么字”：
        awaykp    = KEYPOLL 的值（5 = 每 5 ms 采一次键字；0 = 关掉采样，退回上一版行为）
        awaykptask= 1 表示内核真的把采样任务建起来了（0 = 没建成，改由看门狗 250 ms 采）
        awaypoll  = 采样次数（飞行期间应当一直在长）
        awayhit   = 其中“按键位真的置起来”的次数（0 = 那个键字里根本没有 Fn2 这一位）
        awayedge  = 按下沿的个数（按一下 +1，按住不重复）
        awayfed   = 被交换钩子用掉的按下沿个数
        awaykw    = 采样任务真正读到的非零键字（最多 4 个）—— 若 awayhit=0，看这里就知道
                    Fn2 按下去时键字到底是什么值，下一版用 AWAYKEY= 直接指定
  · **awaytap / awayseen / awayfn2 / awaypix** 是 navv31 起就有的四个数：
        seen=按下沿被看见的次数（含安装时就按住的，那种不算事件）
        tap =真正变成“切菜单”的次数
        fn2 =上一次按住的毫秒数（<2000 = 点按，>=2000 = 长按退出）
        pix =切换那一帧，安装期像素体检对它给出的判决（0x00 = 会通过；
              非 0 = navv28 会因此拒绝画菜单、把这次点按吞掉，navv37 只记录、照样画）
  · 每次状态变化，看门狗任务还会把一行写进卡根目录的 **a:\\NAVAWAY.LOG**（AWAYLOG=1 时），
    例如 `NAVV37 away=1 state=menu tap=1 seen=1 ent=1 ex=0 bad=0 fn2ms=0 pix=0x00 keyreads=1 poll=1 hit=1 ...`。
    拔卡前最后一件事是什么，这个文件一定记得住。
  · awaystate=menu 表示现在菜单占着屏（点过 Fn2）；回到取景会变回 pass；退出后是 off。
  · 退出后：exit=hard（或 menu/card）、released=1、restore=ok、两个 LUT 站点字回到原值。

【不要做的事】
  · 不要用 v1.51 以外的固件（载荷有身份门禁，会直接拒绝，不会写任何东西）。
  · 不要同时拷两张卡的文件到同一张卡：一张卡只放一套。
  · 一张卡只改一个变量（实验纪律）。

【文件清单】
  GX9LDR.BIN   {bin_len} B  载荷本体（sealed GXLD，{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件（上面那些键）
  NOVALUT.BIN  {lut_len} B  3D LUT 表（本卡是反相表）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件
"""


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify_cards(blob: bytes, lutbin: bytes, cases) -> int:
    """boot every card's CFG in unicorn and assert what the AWAY mode must do."""
    sys.path.insert(0, str(HERE))
    import navv37_harness as H                                     # noqa: E402
    import test_novanav_keys as T                                  # noqa: E402

    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    bad = 0
    for name, cfg, profile in cases:
        print("  -- %s (%s)" % (name, profile))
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
            checks.append(("awaykey=0x80 (a tap on Fn2, not the 0x480 hold word)",
                           tok("awaykey") == "0x00000080"))
            checks.append(("the card spells AWAYBOTH=1 AWAYLOG=1 AWAYDB=0",
                           tok("awayboth") == "1" and tok("awaylog") == "1"
                           and tok("awaydb") == "0"))
            checks.append(("navv37: the card spells KEYPOLL=5 and acre_tsk returned an id",
                           tok("awaykp") == "5" and tok("awaykpset") == "1"))
            checks.append(("navv37: the TCB check found the kernel's own record (awayktcb=4)",
                           tok("awayktcb") == "4"))
            checks.append(("the detector starts idle (awaytap=0 awayseen=0 keys=0)",
                           tok("awaytap") == "0" and tok("awayseen") == "0"
                           and tok("keys") == "0"))
            for _ in range(5):
                m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("5 exchanges passed through, none suppressed",
                           tok("apass") == "5" and tok("suppressed") == "0"))
            checks.append(("they were real swaps (eglSwapBuffers x5)", m.egl == 5))
            if profile == "lut":
                checks.append(("awaylut=1 (the engine was armed at install)",
                               tok("awaylut") == "1"))
                checks.append(("luthook=1 lutst=1 lutcard=1 lutstr=4",
                               tok("luthook") == "1" and tok("lutst") == "1"
                               and tok("lutcard") == "1" and tok("lutstr") == "4"))
                sec = 0x0739D888 + 0x14E4
                raw = bytes(m.uc.mem_read(sec, 0xB78))
                checks.append(("the image section is flags=0x07 mode=7",
                               raw[4] == 0x07 and int.from_bytes(raw[8:12], "little") == 7))
                sg = raw[0xB70:0xB78]
                checks.append(("... and carries our signature (nonce in the low 24 bits)",
                               sg[3:4] == b"L" and (sg[4] | (sg[5] << 8)) & 0xFF00 == 0x5800
                               and sg[6:] == b"3L"))
                frames = H.call(m, syms, "lut3d_relay_frames")
                m.uc.mem_write(0x0403E990, b"\x70\x47")
                from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,   # noqa: E402
                                               UC_ARM_REG_SP)
                m.uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
                m.uc.reg_write(UC_ARM_REG_R0, sec)
                m.uc.reg_write(UC_ARM_REG_LR, 0x0403F322)
                m.uc.emu_start(0x0403F31E | 1, 0x0403F322 & ~1, count=2_000_000)
                checks.append(("firing the real apply site still reaches the relay",
                               H.call(m, syms, "lut3d_relay_frames") == frames + 1))
            else:
                checks.append(("awaylut=0 (no engine, nothing armed)", tok("awaylut") == "0"))
                checks.append(("no LUT log field", "luthook=" not in log and "lutst=" not in log))
                checks.append(("NOVALUT.BIN was never opened", m._io(b"a:\\NOVALUT.BIN",
                                                                     "open") == 0))
                sec = 0x0739D888 + 0x14E4
                raw = bytes(m.uc.mem_read(sec, 0xB78))
                checks.append(("the image section was not written",
                               raw[4] == 0 and int.from_bytes(raw[8:12], "little") == 0))
                checks.append(("neither apply site was patched",
                               m.u32(0x0403F31E) == 0xFB37F7FF
                               and m.u32(0x0403F7B6) == 0xB8EBF7FF))
            checks.append(("no suppression machinery ran (eglw=0)", tok("eglw") == "0"))
            # THE CARD'S CASE, on the card's own CFG: the operator's press is gone before the swap
            # samples it (that is what the navv31 card log showed).  The 5 ms sampler must still
            # turn it into a tap, and keys= must count it.
            T.write_key(m, 0x480)
            H.call(m, syms, "away_kp_sample", 1)            # the sampler sees the press
            T.write_key(m, 0)                               # ... gone before the swap
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("a press the swap MISSED still opens the menu (the navv37 fix)",
                           tok("awaystate") == "menu" and tok("awaytap") == "1"))
            checks.append(("... and keys= counts it (the counter that read 0 on the navv31 card)",
                           tok("keys") == "1"))
            checks.append(("... awaypoll/awayhit/awayedge/awayfed record the evidence",
                           int(tok("awaypoll")) >= 1 and tok("awayhit") == "1"
                           and tok("awayedge") == "1" and tok("awayfed") == "1"))
            # ONE more exchange with the key released re-arms the detector (this is the operator's
            # release reaching the swap -- a sampler-generated tap cannot also observe the release in
            # the same exchange), then the second tap hands the screen back.
            m.wrapper()
            T.write_key(m, 0x480)
            m.wrapper()
            T.write_key(m, 0)
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("a second tap returns to the live view",
                           tok("awaystate") == "pass" and tok("awaysw") == "2"))
            # THE PRODUCT RULE, on the card's OWN masks (KEY_BACK=0x480 contains the AF/AE bit):
            # ONE PRESS opens the menu (navv37's fix -- navv28 waited for the release sample),
            # and the release must not release the payload.
            T.write_key(m, 0x480)
            m.wrapper()                                    # the PRESS sample only
            H.call(m, syms, "log_periodic")
            checks.append(("ONE press sample opens the menu (the press is the event)",
                           tok("awaystate") == "menu" and tok("awaytap") == "3"
                           and tok("released") is None))
            T.write_key(m, 0)
            m.wrapper()                                    # the release
            H.call(m, syms, "log_periodic")
            checks.append(("the release changes nothing (still menu, still one tap)",
                           tok("awaystate") == "menu" and tok("awaytap") == "3"))
            T.write_key(m, 0x480)
            m.wrapper()
            T.write_key(m, 0)
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("a second tap returns to the live view",
                           tok("awaystate") == "pass" and tok("awaysw") == "4"))
            if profile == "lut":
                raw2 = bytes(m.uc.mem_read(sec, 0xB78))
                sg2 = raw2[0xB70:0xB78]
                checks.append(("the LUT section is still ours after the menu cycle (same signature)",
                               raw2[4] == 0x07
                               and sg2[3:4] == b"L" and sg2[6:] == b"3L"
                               and sg2 == sg))
            # the hold: 2 s -> EXIT_HARD with navv22's notice, then the restore
            T.write_key(m, 0x480)
            m.wrapper()
            m.clock += 2100
            m.wrapper()
            H.call(m, syms, "log_periodic")
            checks.append(("holding 2 s requests the hard exit (exit=hard)",
                           tok("exit") == "hard"))
            checks.append(("... and the notice is up first (released=0)",
                           tok("released") == "0"))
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
        raise SystemExit("missing %s -- run build_navv37.sh first" % BIN)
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
        cfg = CFG.format(**spec).encode("utf-8")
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
        # the two cards may differ ONLY in LUTHOOK (one variable per experiment)
        if cases:
            prev = cases[0][1].decode().splitlines()
            now = cfg.decode().splitlines()
            diff = [(x, y) for x, y in zip(prev, now) if x != y]
            print("  the two cards differ in: %s" % diff)
            if len(diff) != 1 or diff[0] != ("LUTHOOK=1", "LUTHOOK=0"):
                print("  x the cards must differ in exactly LUTHOOK")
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
            args = [sys.executable, "-B", str(HERE / "check_cfg_navv37.py"),
                    str(d / "NOVAHOLD.CFG")]
            if prof:
                args += ["--profile", prof]
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env)
            out = [ln for ln in r.stdout.splitlines() if ln.strip()]
            print("  check_cfg_navv37%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                    "PASS" if r.returncode == 0 else "FAIL",
                                                    out[-1] if out else ""))
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV37.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["profile"]))

    print("\nverifying the cards in unicorn (AWAY pass state; LUT armed vs not)")
    bad += verify_cards(blob, lutbin, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards: one pass-through BIN, one LUT table, and LUTHOOK as the only "
          "difference between the two." % len(CARDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
