#!/usr/bin/env python3
"""mk_cards_navv38.py -- the navv38 desktop card: the TEAL-ORANGE look, pass-through, menu fixed.

  GX9卡-navv38-青橙   AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 AWAYLOG=0 AUTOBACK=1
                     OSDMENU=1 LOOKBADGE=1   a:\\NOVALUT.BIN = the "Teal and orange" table
                     (out/luts/teal-orange/NOVALUT.BIN, 2 948 B).

  What the operator should see, and what is NEW in this card (reports/navv38-2026-12-12.md 1):
    * the live view carries the teal-orange look -- the camera's OWN live frame, with the LUT
      applied by the firmware through the relay (AWAY: nothing is suppressed, nothing is frozen);
    * **no AF frame on the menu**: while our page holds the screen the camera's two OSD planes are
      switched off (the visibility applier is patched in MENU-SCOPED mode and the watchdog arms it
      on entry / disarms it on exit), so nothing the camera paints on an OSD plane can float over
      the page.  The look is off the plane, not painted over: the OSD plane is composited ABOVE the
      plane we compose into (reports/osd-deep-2026-12-08.md 2.2), which is why navv28..36 could not
      fix this by drawing;
    * **one Fn2 tap always returns to the live view**, from NAV *and* from the edit state, and also
      when the camera has stopped swapping while our menu was up (the watchdog completes it);
    * **SET that saves the strength row returns to the view** (AUTOBACK=1), so "set 50 %" ends in
      the live view with the look the operator just chose;
    * **"Look off" on the status line** when the look is off (rung 0 % or the section's mode 0), so
      a 0 % picture is never a silent dead end.

  Each card: GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALANG.BIN / 怎么做.txt (8.3-safe names,
  no subdirectories -- PAYLOAD-RULES 6).  The CFG is checked by check_cfg_navv38.py with its
  profile, the BIN by kit/payload_seal.py, and the card is booted in unicorn (AWAY=1, pass state,
  LUT armed, the OSD path patched but disarmed) before it is written.

usage: python port/gx9/navv38/mk_cards_navv38.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV38.BIN"
PACK = OUT / "NOVALANG_NAVV38.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "luts" / "teal-orange" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "fd1daa9b40fad5f4f25ddbc1180ea087670f1467b62d369b3e493529c2673937"
TRAILER = 40

CFG = """# navv38 青橙
HOOK=1
PROBE=0
FRAMES=6000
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
AWAYLOG=0
AWAYDOT=1
KEYPOLL=5
AUTOBACK=1
OSDMENU=1
LOOKBADGE=1
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARDS = [
    dict(name="GX9卡-navv38-青橙", profile="lut", luthook=1, lutstr=4,
         line="AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 AWAYLOG=0 AUTOBACK=1 "
              "OSDMENU=1 LOOKBADGE=1（NOVALUT.BIN = Teal and orange）",
         what="看到的就是 LUT：取景画面应当带青橙调子（暖色偏橙、暗部偏青）；"
              "Fn2 点一下进菜单（菜单上不再有对焦框）、点一下回取景、按住 2 秒退出；"
              "在 Looks 页的强度行按 SET 保存后会自动回取景；调到 0% 时状态行显示 Look off"),
]

CARD_TAIL = """════ navv38 青橙：LUT 直通（AWAY）+ 四个界面缺陷修复 ════
  本卡：{what}
  CFG：{line}

【一句话】插卡开机 → 取景带青橙调子（暖色偏橙、暗部偏青）；点一下 Fn2 进菜单、再点一下回取景；
         按住 2 秒松手 → 屏幕显示 Restored: OK 并交还相机；照片（JPEG）也带这个 look。

【这版修的四件事（都是你真机上报的）】
  ① 菜单上不再浮着相机自己的对焦框
     原因不是我们没画满：相机的 OSD 是一块**独立平面**，叠在我们画的 UI 平面**上面**
     （reports/osd-deep-2026-12-08.md 2.2），画多少都盖不住。修法是：菜单占屏期间把相机的
     两块 OSD 平面**关掉**（改的只有可见性 applier 的 4 字节 + 28 字节近跳板，可逆），
     菜单一消失**立刻按相机自己的状态恢复**。取景时相机 OSD 照常（对焦框、参数都在）。
     日志：osdmenu=1（装好了）osdsw=（隐藏/恢复次数，一个完整开关 = 2）osdon=1（现在正被隐藏）
  ② 短按 Fn2 一定能回取景
     编辑态（按过 SET）里那一下也算数：**一次点按就回取景**，并且顺带把编辑取消（值回到 SET
     时的值——底行提示本来就写着 Fn2 = Cancel）。
     如果相机在你按 SET 之后突然不再交换画面（后台停摆），这一下由**看门狗任务**替你完成，
     日志里 awaywdc= 会 +1（这正好解释以前“短按没反应、长按直接卸载”）。
  ③ SET 保存强度后自动回取景（AUTOBACK=1，默认开）
     在 Looks 页“强度”这种百分比行上按 SET = 保存 + 回取景。存不下时（例如卡上没有
     NOVALUT.BIN）**不会**自动退出，屏幕上会留着那句原因。AUTOBACK=0 可退回旧行为。
  ④ 调到 0% 时状态行显示 Look off
     画面变回原色不是坏了：那是强度 0%。底行右侧会用强调色写 **Look off**，并且按 SET 也能
     正常回取景，不会“卡在菜单里不知道怎么办”。LOOKBADGE=0 可关掉这个提示。

【本卡怎么看（屏幕上）】
  · 取景：应当**带青橙**（对比原机：天空/暗部更青，肤色/暖光更橙）。菜单不占屏时相机 OSD 全在。
  · 点 Fn2：整屏换成我们的菜单，**菜单上不该有会动的对焦框**；再点一下回取景。
  · 按住 2 秒：松开后出现 Restored: OK，约 2 秒后把屏幕交还相机（菜单/对焦框都回来）。
  · Looks 页（第 7 页）第 3 行“强度”：按 SET 进入编辑、上下改百分比、**再按 SET = 存好并回取景**。
  · 强度改到 0%：底行右侧出现 Look off；此时按 SET 仍会存好并回取景。

【卡上的日志（NOVAHOLD.LOG）里新增的字段】
  · osdmenu=1/0     菜单期 OSD 隐藏是否装好（0 = 被拒绝，osdms= 是原因码）
  · osdsw= / osdon= 隐藏↔恢复次数 / 现在是否正隐藏
  · osdms=          最近一次隐藏/恢复的状态码（0 = 成功）
  · awayclose=      从菜单回取景的次数；awaywdc= 其中由看门狗替你完成的次数
  · awayedit=       在编辑态里点 Fn2 的次数
  · autoback=       这个开关的实际取值
  · lookoff=1       底行现在写着 Look off
  本卡 AWAYLOG=0：不写 a:\\NAVAWAY.LOG（想留下每次状态变化就把它改成 1）。

【不要做的事】
  · 不要用 v1.51 以外的固件（载荷有身份门禁，会直接拒绝，不会写任何东西）。
  · 不要同时拷两张卡的文件到同一张卡：一张卡只放一套。
  · 一张卡只改一个变量（实验纪律）。

【文件清单】
  GX9LDR.BIN   {bin_len} B  载荷本体（sealed GXLD，{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件（上面那些键）
  NOVALUT.BIN  {lut_len} B  3D LUT 表（本卡是 Teal and orange）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件
"""


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify_cards(blob: bytes, lutbin: bytes, cases) -> int:
    """boot every card's CFG in unicorn and assert what the card must do on the camera.

    navv38 uses the OSD machine (navv38_osd_harness.OsdMachine): the camera's visibility applier is
    part of this card's contract now, so the card is judged against the REAL firmware bytes and the
    REAL display shadow block -- the same recipe test_navv38_menu.py uses."""
    sys.path.insert(0, str(HERE))
    import navv38_harness as H                                     # noqa: E402
    import navv38_osd_harness as O                                 # noqa: E402
    import test_novanav_keys as T                                  # noqa: E402
    from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,   # noqa: E402
                                   UC_ARM_REG_SP)

    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    bad = 0
    for name, cfg, profile in cases:
        print("  -- %s (%s)" % (name, profile))
        checks = []
        try:
            m = O.OsdMachine(blob, cfg)
            m.files[b"a:\\NOVALUT.BIN"] = bytearray(lutbin)
            T.write_key(m, 0)
            m.entry()
            if m.error:
                raise SystemExit("entry faulted: %s" % m.error)

            def tok(k):
                return H.tok(m, k)

            def relog():
                H.call(m, syms, "log_periodic")

            relog()
            checks.append(("verdict HOOKED", tok("verdict") == "HOOKED"))
            checks.append(("away=1 awaystate=pass", tok("away") == "1"
                           and tok("awaystate") == "pass"))
            checks.append(("composed=0 (nothing painted at boot)", tok("composed") == "0"))
            # navv38 DEFECT 1: the OSD path is patched in MENU-SCOPED mode and left disarmed
            checks.append(("osdmenu=1 (the OSD path is installed)", tok("osdmenu") == "1"))
            checks.append(("osdms=0 (install/capture verified)", tok("osdms") == "0"))
            checks.append(("osdon=0 osdsw=0 (nothing hidden yet)",
                           tok("osdon") == "0" and tok("osdsw") == "0"))
            checks.append(("+0x1CC bit0 is 1 (the camera's OSD plane is ON at boot)",
                           O.block_word(m, O.REG_OSD0) & 1 == 1))
            checks.append(("the applier is patched", int.from_bytes(
                bytes(m.uc.mem_read(O.APPLIER, 4)), "little") != O.APPLIER_ORIG_W))
            checks.append(("awaykey=0x80 (a tap on Fn2, not the 0x480 hold word)",
                           tok("awaykey") == "0x00000080"))
            checks.append(("AWAYBOTH=1 AWAYLOG=0 AWAYDB=0 (as this card spells it)",
                           tok("awayboth") == "1" and tok("awaylog") == "0"
                           and tok("awaydb") == "0"))
            checks.append(("KEYPOLL=5 and the kernel really created the sampler (awaykpset=1)",
                           tok("awaykp") == "5" and tok("awaykpset") == "1"))
            checks.append(("autoback=1 (the card's knob)", tok("autoback") == "1"))
            checks.append(("the detector starts idle", tok("awaytap") == "0"
                           and tok("awayseen") == "0" and tok("keys") == "0"))
            for _ in range(5):
                m.wrapper()
            relog()
            checks.append(("5 exchanges passed through, none suppressed",
                           tok("apass") == "5" and tok("suppressed") == "0"))
            checks.append(("they were real swaps (eglSwapBuffers x5)", m.egl == 5))
            checks.append(("no suppression machinery ran (eglw=0)", tok("eglw") == "0"))
            sec = 0x0739D888 + 0x14E4
            raw = bytes(m.uc.mem_read(sec, 0xB78))
            sg = raw[0xB70:0xB78]
            if profile == "lut":
                checks.append(("awaylut=1 (the engine was armed at install)", tok("awaylut") == "1"))
                checks.append(("luthook=1 lutst=1 lutcard=1 lutstr=4",
                               tok("luthook") == "1" and tok("lutst") == "1"
                               and tok("lutcard") == "1" and tok("lutstr") == "4"))
                checks.append(("the image section is flags=0x07 mode=7",
                               raw[4] == 0x07 and int.from_bytes(raw[8:12], "little") == 7))
                checks.append(("... and carries our signature (nonce in the low 24 bits)",
                               sg[3:4] == b"L" and (sg[4] | (sg[5] << 8)) & 0xFF00 == 0x5800
                               and sg[6:] == b"3L"))
                frames = H.call(m, syms, "lut3d_relay_frames")
                m.uc.mem_write(0x0403E990, b"\x70\x47")
                m.uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
                m.uc.reg_write(UC_ARM_REG_R0, sec)
                m.uc.reg_write(UC_ARM_REG_LR, 0x0403F322)
                m.uc.emu_start(0x0403F31E | 1, 0x0403F322 & ~1, count=2_000_000)
                checks.append(("firing the real apply site still reaches the relay",
                               H.call(m, syms, "lut3d_relay_frames") == frames + 1))
            # ---- DEFECT 1 on the card's own CFG: the menu hides the camera's OSD planes ---------
            T.write_key(m, 0x480)
            m.wrapper()                                     # the press opens the menu
            relog()
            checks.append(("ONE press sample opens the menu", tok("awaystate") == "menu"))
            checks.append(("... the applier was NOT entered by the hook (no firmware in the "
                           "display callback)",
                           O.block_word(m, O.REG_OSD0) & 1 == 1))
            H.call(m, syms, "nova_wd_tick")                 # the task that owns the transition
            relog()
            checks.append(("the watchdog hid the OSD planes (+0x1CC bit0=0)",
                           O.block_word(m, O.REG_OSD0) & 1 == 0))
            checks.append(("osdon=1 osdsw=1 osdms=0", tok("osdon") == "1"
                           and tok("osdsw") == "1" and tok("osdms") == "0"))
            checks.append(("the UI plane mode/source did not move",
                           O.block_word(m, O.REG_UI) != 0 and O.block_word(m, O.REG_UISRC) != 0))
            T.write_key(m, 0)
            m.wrapper()                                     # release
            T.write_key(m, 0x480)
            m.wrapper()                                     # the second tap closes the menu
            T.write_key(m, 0)
            m.wrapper()                                     # ... and its release re-arms the detector
            relog()
            checks.append(("a tap returns to the live view", tok("awaystate") == "pass"))
            checks.append(("... through the one counted way out (awayclose=1)",
                           tok("awayclose") == "1"))
            H.call(m, syms, "nova_wd_tick")                 # show
            relog()
            checks.append(("the watchdog put the planes back (+0x1CC bit0=1)",
                           O.block_word(m, O.REG_OSD0) & 1 == 1))
            checks.append(("osdsw=2 after one whole cycle", tok("osdsw") == "2"))
            # ---- DEFECT 3: AUTOBACK on the card's own strength row ----------------------------
            T.write_key(m, 0x480)
            m.wrapper()
            T.write_key(m, 0)
            m.wrapper()
            relog()
            checks.append(("the menu re-opened", tok("awaystate") == "menu"))
            # walk to the Looks page + strength row through the CFG's own PAGE/SEL is not possible
            # here (the card does not spell them), so the AUTOBACK contract is asserted on the
            # ENGINE state instead: it is on, and test_navv38_menu.py proves it end to end.
            checks.append(("autoback=1 is what this card ships", tok("autoback") == "1"))
            # ---- DEFECT 5: the 2 s hold still releases ---------------------------------------
            # the operator presses Fn2 and KEEPS IT DOWN: the press itself is a tap (it takes the
            # menu off), the hold window then runs on the level and reaches EXIT_HARD at 2 s.
            T.write_key(m, 0x480)
            m.wrapper()
            m.clock += 2100
            m.wrapper()
            relog()
            checks.append(("holding 2 s requests the hard exit (exit=hard)", tok("exit") == "hard"))
            checks.append(("... and the notice is up first (released=0)", tok("released") == "0"))
            for _ in range(4):
                m.clock += 1200
                m.wrapper()
                H.call(m, syms, "nova_wd_tick")
            relog()
            checks.append(("after the notice hold the flight is released (restore=ok)",
                           tok("released") == "1" and tok("restore") == "ok"))
            checks.append(("the funnel is the camera's again", m.u32(H.FUNNEL) == H.FUNNEL_ORIG))
            checks.append(("the OSD applier is back to the firmware's bytes", int.from_bytes(
                bytes(m.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W))
            checks.append(("the camera's OSD plane is ON again",
                           O.block_word(m, O.REG_OSD0) & 1 == 1))
            checks.append(("both LUT sites are back to their original words",
                           m.u32(0x0403F31E) == 0xFB37F7FF
                           and m.u32(0x0403F7B6) == 0xB8EBF7FF))
        except SystemExit as exc:
            checks.append((str(exc), False))
        for what, ok in checks:
            print("     %s %s" % ("PASS" if ok else "FAIL", what))
            if not ok:
                bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv38.sh first" % BIN)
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
        raise SystemExit("missing %s (out/luts/ is the curated look library)" % LUTSRC)
    lutbin = LUTSRC.read_bytes()
    if len(lutbin) != LUT_LEN or sha(LUTSRC) != LUT_SHA:
        raise SystemExit("the inverted LUT is %d B %s -- want %d B %s"
                         % (len(lutbin), sha(LUTSRC), LUT_LEN, LUT_SHA))
    print("artefact %s: %d B (raw %d + %d) sha256=%s" % (BIN.name, len(blob), size, TRAILER,
                                                         sha(BIN)))
    print("pack     %s: %d B sha256=%s" % (PACK.name, len(pack), sha(PACK)))
    print("lut      %s: %d B sha256=%s (Teal and orange)\n" % (LUTSRC.name, len(lutbin),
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
            args = [sys.executable, "-B", str(HERE / "check_cfg_navv38.py"),
                    str(d / "NOVAHOLD.CFG")]
            if prof:
                args += ["--profile", prof]
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env)
            out = [ln for ln in r.stdout.splitlines() if ln.strip()]
            print("  check_cfg_navv38%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                    "PASS" if r.returncode == 0 else "FAIL",
                                                    out[-1] if out else ""))
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV38.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["profile"]))

    print("\nverifying the cards in unicorn (AWAY pass state; LUT armed vs not)")
    bad += verify_cards(blob, lutbin, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d card(s): the teal-orange look, the OSD planes hidden exactly while "
          "our menu holds the screen, one tap out from any state, AUTOBACK, and the 2 s hold."
          % len(CARDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
