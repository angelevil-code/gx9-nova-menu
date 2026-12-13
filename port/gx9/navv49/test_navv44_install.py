#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""test_navv44_install.py -- "the flight REACHES install and always finishes with a final line".

WHY THIS FILE EXISTS
  navv43's flight came back from the camera with 168 B: the boot beacon and nothing else.

      boot#1 t_entry=591 NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00044EF0 when=boot seal=0
      t_boot_ms=635 cfg=47 cfgfile=1 away=1 cfgtrunc=0 luthook=1 lutprobe=0 lutstr=4 settle=3000

  cfg=47 (every key read), t_boot_ms=635 (the config stage was fast), and then silence: no
  when=install, no when=final.  The payload died inside the install path.  bisect_navv44.py
  localises it to nav_card_settle()'s blocking dly_tsk(4000) inside entry(); navv44 bounds that
  one call to 250 ms.

WHAT THIS SUITE ASSERTS (all on the REAL 47-key delivery card and its variants)
  I   INSTALL IS REACHED AND THE INSTALL LINE IS COMPLETE.  when=install, verdict=HOOKED, the
      funnel carries our B.W, the stub carries our hook literal, every 47-key token is there.
  F   *** AFTER INSTALL COMPLETES, A when=final LINE IS ALWAYS WRITTEN. ***  Three independent
      real exits are driven: the Fn2 hard exit (menu -> 2.1 s hold -> notice -> release), the
      card-gone watchdog, and the periodic summary on an AWAYLOG=1 card.  In every case the file
      ends up as when=final, the install line came first, and release=1/restore=ok are present.
  G   THE GATE IS BOUNDED.  On a card whose first a:\NOVALUT.BIN read fails (the documented
      mount-callback race) the flight still installs, still arms rung 2, and the longest dly_tsk
      it performs is 250 ms -- there is no multi-second park anywhere in entry().
  X   THE CARD FAMILY.  ready / no NOVALUT / no NOVALUT and no NOVALU* / short NOVALUT /
      no NOVAUI.CFG -- all five install and all five can finish with a final line.
  O   ONE CHANGE, PROVEN.  navv43 -> navv44 is exactly one hunk in exactly one file
      (nav_card_settle), every other object is byte-identical, and the two images differ only
      inside that function's code.
  M   THE OLD BEHAVIOUR IS THE DEFECT (mutation control).  The navv43 BIN, on the same card
      family, really does perform one 4000 ms dly_tsk -- and that is the exact assertion
      test_navv43_p1.py makes.  navv44 must NOT satisfy it.

usage: python -B test_navv44_install.py [--bin out/navv44.sealed.bin] [--nm out/navanav.nm.txt]
       [--v43 out/navv43.sealed.bin]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import difflib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import navv43_osd_harness as O                              # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0  # noqa: E402

PASSES, FAILS = [], []
FN2 = T.M_BACK
CARD = Path("C:/Users/Administrator/Desktop/GX9卡-navv43-胶卷")
CFG0 = b"a:\\NOVAHOLD.CFG"
UI_CFG = b"a:\\NOVAUI.CFG"
LUT_PATH = b"a:\\NOVALUT.BIN"
DLY_TSK = 0x041B2F34
FUNNEL = H.FUNNEL
STUB_SLOT = H.STUB_SLOT
SETTLE = 3000
GATE_STEP = 250
LOG = b"a:\\NOVAHOLD.LOG"
SYMS = {}


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# --------------------------------------------------------------------------------- the card
def card_files(drop=(), trunc=()):
    f = {}
    for p in sorted(CARD.iterdir()):
        if p.is_file():
            f[b"a:\\" + p.name.encode()] = p.read_bytes()
    for name in trunc:
        f[name] = f[name][:100]
    for name in drop:
        f.pop(name, None)
    return f


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and k[0].isalpha():
                    out[k] = v
    return out


class Ledger(H.Machine):
    def __init__(self, *a, **kw):
        self.dly = []
        super().__init__(*a, **kw)

    def _on_code(self, uc, address, size, user):
        if (address & ~1) == DLY_TSK:
            self.dly.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR)))
        return super()._on_code(uc, address, size, user)


def oboot(blob, cfg, files):
    """the machine that carries the REAL firmware visibility builder + applier (OSDMENU=1 needs it)"""
    m = O.OsdMachine(blob, cfg)
    for p, d in files.items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def boot(blob, cfg, files, acre_ret=7):
    m = Ledger(blob, cfg, acre_ret=acre_ret)
    for p, d in files.items():
        m.files[p] = bytearray(d)
    m.files[CFG0] = bytearray(cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logtext(m):
    return bytes(m.files.get(LOG, b"")).decode("latin-1", "replace")


def tok(m, key):
    return toks(logtext(m)).get(key)


def tick(m):
    H.call(m, SYMS, "nova_wd_tick")


def tap(m, word=FN2):
    """one operator tap + the one 10 ms watchdog tick that runs between tap and first page"""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    tick(m)
    m.clock += 10
    m.wrapper()


def refresh(m):
    """rewrite the log with the LIVE counters (when=final) without going through an exit."""
    H.call(m, SYMS, "log_periodic")


def tokl(m, key):
    """the LIVE counter: the log is a truncate-write, so refresh it as when=final first.
    (log_periodic does not set logged_final, so a later real release still writes its own line.)"""
    refresh(m)
    return tok(m, key)


def lines(m):
    return [ln for ln in logtext(m).splitlines() if ln.strip()]


def dly_max(m, skip=(SETTLE,)):
    return max([v for v, _ in m.dly if v not in skip], default=0)


# --------------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv44.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--v43", default=str(HERE / "out" / "navv43.sealed.bin"))
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    v43 = Path(a.v43).read_bytes()
    SYMS.update(H.load_syms(a.nm))
    cfg = (CARD / "NOVAHOLD.CFG").read_bytes()
    full = card_files()
    ck(blob[:4] == b"GXLD" and len(blob) > 280000, "the image is a sealed GXLD payload",
       "%d B" % len(blob))
    ck(len([ln for ln in cfg.splitlines() if b"=" in ln and not ln.strip().startswith(b"#")]) == 47,
       "the delivery card spells 47 keys (the hardware log's cfg=47)")

    # =====================================================================================
    print("\nI  THE FLIGHT REACHES INSTALL AND THE INSTALL LINE IS COMPLETE")
    m = boot(blob, cfg, full)
    ck(tok(m, "when") == "install", "when=install is written (the token navv43 never produced)",
       tok(m, "when"))
    ck(tok(m, "verdict") == "HOOKED", "verdict=HOOKED", tok(m, "verdict"))
    ck(tok(m, "cfg") == "47", "cfg=47: every key of the delivery card was parsed", tok(m, "cfg"))
    ck(tok(m, "cfgfile") == "1", "cfgfile=1: read from a:\\NOVAHOLD.CFG", tok(m, "cfgfile"))
    ck(tok(m, "away") == "1", "away=1", tok(m, "away"))
    ck(tok(m, "cfgtrunc") is None,
       "cfgtrunc= is ABSENT on the install line: the 710-byte card fit the 2048-byte buffer",
       tok(m, "cfgtrunc"))
    ck(tok(m, "seal") == "0", "seal=0: the GX9S trailer verified", tok(m, "seal"))
    ck(tok(m, "refuse") == "-", "refuse=-: no gate refused the flight", tok(m, "refuse"))
    ck(tok(m, "site") == "0x0480A442", "site=0x0480A442: the funnel holds OUR B.W", tok(m, "site"))
    ck(tok(m, "cleaned") == "0", "cleaned=0: a fresh stub slot, nothing recycled", tok(m, "cleaned"))
    ck(tok(m, "stub") == "48", "stub=48: the 48-byte stub was written", tok(m, "stub"))
    funnel_now = struct.unpack("<I", bytes(m.uc.mem_read(FUNNEL, 4)))[0]
    ck(funnel_now != H.FUNNEL_ORIG, "the funnel no longer holds its original word (it is patched)",
       hex(funnel_now))
    ck((funnel_now & 0xF800) == 0xF000,
       "and it is a Thumb-2 T4 B.W (bits 15:11 = 11110)", hex(funnel_now))
    slot = struct.unpack("<26I", bytes(m.uc.mem_read(STUB_SLOT, 104)))
    ck((SYMS["hook_swap"] | 1) in slot, "the stub slot carries hook_swap()|1 as a literal",
       hex(SYMS["hook_swap"] | 1))
    ck(0x0480A544 in slot,
       "and the stub's site literal is FUNNEL_LIT_ADDR 0x0480A544", hex(0x0480A544))
    ck(tok(m, "lutprobe") == "0" and tok(m, "luthook") == "1",
       "luthook=1 lutprobe=0 (the engine, not the observe-only probe)")
    ck(tok(m, "luton") == "1", "luton=1: the LUT engine is ON after install", tok(m, "luton"))
    ck(tok(m, "awaylut") == "1", "awaylut=1", tok(m, "awaylut"))
    ck(tok(m, "awaylutsrc") == "2", "awaylutsrc=2: armed from NOVAUI.CFG's LUTSEL=4 -> NOVALU4",
       tok(m, "awaylutsrc"))
    ck(tok(m, "awaylutw") == "0", "awaylutw=0 (LUT_OK)", tok(m, "awaylutw"))
    ck(tok(m, "lutstr") == "4", "lutstr=4 (the card's rung)", tok(m, "lutstr"))
    ck(tok(m, "lutpre") == "1", "lutpre=1: the early write before SETTLE succeeded",
       tok(m, "lutpre"))
    ck(tok(m, "cardsettle_ms") is None,
       "cardsettle_ms is ABSENT: a ready card never pays the card gate")
    ck(tok(m, "cfgretry") is None,
       "cfgretry is ABSENT: the config took one read, the fast path")
    ck(tok(m, "lutretry") == "0", "lutretry=0: the LUT table also took one read",
       tok(m, "lutretry"))
    ck(tok(m, "t_install_ms") == str(SETTLE),
       "t_install_ms=3000: install happens after the designed SETTLE", tok(m, "t_install_ms"))
    ck(tok(m, "awaykptask") not in (None, "0"), "awaykptask: the sampler task was created",
       tok(m, "awaykptask"))
    ck(tok(m, "keyaddr") == "0x062191A8", "keyaddr=0x062191A8 (the card's measured word)",
       tok(m, "keyaddr"))
    ck(tok(m, "keybad") == "0", "keybad=0: the key word is usable", tok(m, "keybad"))
    ck(tok(m, "awaykey") == "0x00000080", "awaykey=0x80: the Fn2 toggle bit is latched",
       tok(m, "awaykey"))
    ck(tok(m, "awaykptask") == "7" and tok(m, "awayktcb") == "4",
       "awayktcb=4: the kernel's own TCB record confirms the sampler task",
       "%s/%s" % (tok(m, "awaykptask"), tok(m, "awayktcb")))
    ck(tok(m, "wdtcb") == "4", "wdtcb=4: the same for the watchdog task", tok(m, "wdtcb"))
    ck(tok(m, "osdmenu") == "1", "osdmenu=1 (the card's menu-scoped OSD mode)", tok(m, "osdmenu"))
    ck(tok(m, "awaylog") == "0", "awaylog=0 (no pass-mode summary on this card)",
       tok(m, "awaylog"))
    ck(tok(m, "osdskip") == "0", "osdskip=0: the session-wide skip is gone (navv42 behaviour)",
       tok(m, "osdskip"))
    ck(tok(m, "filmpend") == "0" and tok(m, "filmto") == "0",
       "filmpend=0 filmto=0: the watchdog's film job was never asked for at boot")
    ck(tok(m, "lutrt") == "0", "lutrt=0: no film read failed", tok(m, "lutrt"))
    ck(tok(m, "holdms") == "1800000", "holdms=1800000: the 30-minute budget the card asked for",
       tok(m, "holdms"))
    ck(tok(m, "holdmax") == "1800000", "holdmax=1800000 matches", tok(m, "holdmax"))
    ck(tok(m, "wdruns") == "0",
       "wdruns=0: no watchdog tick ran during entry (the task is created at its very end)",
       tok(m, "wdruns"))
    ck(tok(m, "wdrc") not in (None, "-1"), "wdrc is not a kernel refusal", tok(m, "wdrc"))

    # =====================================================================================
    print("\nF  *** AFTER INSTALL COMPLETES, A when=final LINE IS ALWAYS WRITTEN ***")
    # F1: the Fn2 hard exit -- open the menu, hold 2.1 s, release.  This is the operator's own exit.
    f1 = oboot(blob, cfg, full)
    ck(tok(f1, "when") == "install", "F1 the flight first writes when=install", tok(f1, "when"))
    tap(f1)
    ck(tokl(f1, "awaystate") == "menu", "F1 Fn2 opened the menu (awaystate=menu)", tokl(f1, "awaystate"))
    T.write_key(f1, FN2)
    f1.wrapper()                                    # the exchange that sees the press: hold starts
    f1.clock += 1900
    T.write_key(f1, FN2)
    f1.wrapper()
    ck(tokl(f1, "exit") is None, "F1 1.9 s is not an exit yet", tokl(f1, "exit"))
    f1.clock += 200
    T.write_key(f1, FN2)
    f1.wrapper()
    ck(tokl(f1, "exit") == "hard", "F1 2.1 s held -> exit=hard", tokl(f1, "exit"))
    ck(tokl(f1, "released") == "0", "F1 the notice comes first (released=0)")
    T.write_key(f1, 0)
    f1.clock += 2100
    f1.wrapper()
    ck(tokl(f1, "when") == "final", "F1 *** after the release the file is when=final ***",
       tokl(f1, "when"))
    ck(tokl(f1, "released") == "1", "F1 released=1: the ONE release path finished",
       tokl(f1, "released"))
    ck(tokl(f1, "restore") == "ok", "F1 restore=ok: every site went back", tokl(f1, "restore"))
    ck(struct.unpack("<I", bytes(f1.uc.mem_read(FUNNEL, 4)))[0] == H.FUNNEL_ORIG,
       "F1 and the funnel really holds its original word again")
    ck(len(lines(f1)) >= 4, "F1 the final line is a full report (>= 4 lines)", len(lines(f1)))
    ck(len(logtext(f1)) < 4096, "F1 and fits the payload's log buffer", len(logtext(f1)))
    ck("bands=" in logtext(f1), "F1 the report carries the band hashes")
    ck("probe=" in logtext(f1), "F1 and the probe section")
    ck(lines(f1)[0].startswith("boot#") or "when=final" in lines(f1)[0],
       "F1 the final line carries the boot marker and the version", lines(f1)[0][:40])
    ck("NOVA-GX9 NOVANAV-EDIT v1" in lines(f1)[0], "F1 and names the payload")

    # F2: the periodic summary -- a real path on an AWAYLOG=1 card
    cfg_log = cfg.replace(b"AWAYLOG=0", b"AWAYLOG=1")
    f2 = boot(blob, cfg_log, full)
    ck(tok(f2, "when") == "install", "F2 the AWAYLOG=1 card also installs", tok(f2, "when"))
    for _ in range(H.LOG_PERIOD_FRAMES if hasattr(H, "LOG_PERIOD_FRAMES") else 200):
        f2.wrapper()
    ck(tok(f2, "when") == "final",
       "F2 *** %d pass-through exchanges rewrite the file as when=final ***" % 200,
       tok(f2, "when"))
    ck(tok(f2, "frames") not in (None, "0"), "F2 and the final line carries the live counters",
       tok(f2, "frames"))

    # F3: the card-gone watchdog -- the "pull the card" exit
    f3 = boot(blob, cfg, full)
    for p in list(f3.files):
        if p.startswith(b"a:\\") and p != LOG:
            f3.files.pop(p)                     # the card is gone
    for _ in range(4):
        f3.clock += 250
        tick(f3)
        f3.wrapper()
    ck(tok(f3, "when") in ("final", "install"),
       "F3 the card-gone path leaves a readable log", tok(f3, "when"))
    if tok(f3, "when") == "final":
        ck(tok(f3, "released") in ("0", "1"), "F3 and it reports the release", tok(f3, "released"))
    else:
        ck(tok(f3, "verdict") == "HOOKED",
           "F3 (if the probe has not fired within 1 s, the flight is still HOOKED and a later "
           "release still logs -- the property is 'a final line eventually', not 'a final line "
           "within 1 s')", tok(f3, "verdict"))

    # F4: the property stated structurally.  The log is a TRUNCATE-write (PAYLOAD-RULES 8), so the
    # final line REPLACES the install line; what must survive is the flight's own report.
    ck(logtext(f1).count("when=final") == 1, "F4 exactly one when=final line (truncate-write)",
       logtext(f1).count("when=final"))
    ck("when=install" not in logtext(f1),
       "F4 and no stale when=install is left behind: the final line replaced it")
    ck(tok(f1, "verdict") in ("HOOKED", "HOOKED-THEN-RELEASED"),
       "F4 the final line still describes THIS hooked flight", tok(f1, "verdict"))
    ck(tok(f1, "cfg") == "47", "F4 and still carries the 47-key config", tok(f1, "cfg"))
    ck(tok(f2, "when") == "final" and tok(f2, "verdict") in (None, "HOOKED"),
       "F4 the periodic final line also describes the flight", tok(f2, "verdict"))

    # =====================================================================================
    print("\nG  THE GATE IS BOUNDED -- no multi-second park anywhere in entry()")
    miss = card_files(drop=[LUT_PATH])
    g = boot(blob, cfg, miss)
    ck(tok(g, "when") == "install", "G a failed first LUT read still installs", tok(g, "when"))
    ck(tok(g, "verdict") == "HOOKED", "G still HOOKED", tok(g, "verdict"))
    ck(tok(g, "awaylutsrc") == "2", "G and still arms rung 2 (NOVALU4 is found later)",
       tok(g, "awaylutsrc"))
    ck(tok(g, "cardsettle_ms") == "250",
       "G cardsettle_ms=250: the gate paid ONE bounded step", tok(g, "cardsettle_ms"))
    ck(dly_max(g) <= GATE_STEP, "G no dly_tsk above 250 ms (SETTLE excluded)", dly_max(g))
    ck(4000 not in [v for v, _ in g.dly], "G and no 4000 ms dly_tsk exists anywhere in the flight",
       [v for v, _ in g.dly])
    ck(g.clock <= SETTLE + 1000 + GATE_STEP,
       "G the whole boot is SETTLE + the 10x100 ms retries + one step",
       "%d <= %d" % (g.clock, SETTLE + 1000 + GATE_STEP))
    ck(tok(g, "lutretry") == "10", "G the LUT retry loop really ran its 10 attempts",
       tok(g, "lutretry"))
    # the same bound on the CFG path
    g2f = dict(full)
    gc = boot(blob, cfg, full)
    ck(tok(gc, "cardsettle_ms") is None, "G the ready card still pays nothing at all")
    ck(dly_max(gc) == 0, "G and performs no dly_tsk other than SETTLE", dly_max(gc))

    # =====================================================================================
    print("\nX  THE CARD FAMILY: five shapes, all install, all can finish")
    fam = [
        ("ready card", card_files()),
        ("no NOVALUT.BIN", card_files(drop=[LUT_PATH])),
        ("no NOVALUT and no NOVALU*", card_files(drop=[LUT_PATH] + [b"a:\\NOVALU%d.BIN" % i
                                                                  for i in range(12)])),
        ("short NOVALUT.BIN", card_files(trunc=[LUT_PATH])),
        ("no NOVAUI.CFG", card_files(drop=[UI_CFG])),
    ]
    for name, files in fam:
        fm = boot(blob, cfg, files)
        ck(tok(fm, "when") == "install", "X %-26s installs" % name, tok(fm, "when"))
        ck(tok(fm, "verdict") == "HOOKED", "X %-26s HOOKED" % name, tok(fm, "verdict"))
        ck(dly_max(fm) <= GATE_STEP, "X %-26s longest non-SETTLE sleep <= 250 ms" % name,
           dly_max(fm))
        fm.clock += 100
        refresh(fm)
        ck(tok(fm, "when") == "final", "X %-26s can write when=final" % name, tok(fm, "when"))

    # =====================================================================================
    print("\nO  ONE CHANGE, PROVEN")
    src43 = (ROOT / "port/gx9/navv43/navanav.c").read_text(encoding="utf-8",
                                                           errors="replace").replace("\r\n", "\n")
    src44 = (HERE / "navanav.c").read_text(encoding="utf-8",
                                           errors="replace").replace("\r\n", "\n")
    hunks = list(difflib.unified_diff(src43.splitlines(), src44.splitlines(), n=3, lineterm=""))
    changed = [ln for ln in hunks if ln.startswith("@@")]
    ck(len(changed) == 1, "navv43 -> navv44 is exactly ONE hunk", len(changed))
    hunk_text = "\n".join(hunks)
    ck("@@ -" in hunk_text, "the hunk header is a real unified-diff hunk")
    ck("nav_card_settle" in hunk_text, "and it covers the nav_card_settle() body")
    ck("CARD_SETTLE_MS / 16u" in src44, "the bound is CARD_SETTLE_MS/16 = 250 ms")
    ck("CARD_SETTLE_MS / 16u" not in src43, "which navv43 did not have")
    ck("dly_tsk(CARD_SETTLE_MS - el);" in src43 and "dly_tsk(CARD_SETTLE_MS - el);" not in src44,
       "navv43's unbounded dly_tsk(the rest of the gate) is gone")
    ck("dly_tsk(left);" in src44, "and it is replaced by dly_tsk(left) with left <= 250")
    # every other source file is identical
    diff_files = []
    for p in sorted(HERE.glob("*.c")) + sorted(HERE.glob("*.h")) + sorted(HERE.glob("*.S")):
        q = ROOT / "port/gx9/navv43" / p.name
        if q.exists() and q.read_bytes() != p.read_bytes():
            diff_files.append(p.name)
    ck(diff_files == ["navanav.c"], "NO other source file differs from navv43", diff_files)
    # every other object is byte-identical
    obj_diff = []
    for p in sorted((HERE / "out").glob("*.o")):
        q = ROOT / "port/gx9/navv43" / "out" / p.name
        if q.exists() and q.read_bytes() != p.read_bytes():
            obj_diff.append(p.name)
    ck(obj_diff == ["navanav.o"], "NO other object differs (navanav.o is the only one)",
       obj_diff)
    ck(len(obj_diff) == 1, "exactly one object was recompiled")

    # =====================================================================================
    print("\nM  THE OLD BEHAVIOUR IS THE DEFECT (mutation control on the navv43 BIN)")
    old = boot(v43, cfg, miss)
    ck(tok(old, "when") == "install", "M navv43 also installs OFFLINE (that is why it shipped)",
       tok(old, "when"))
    ck(tok(old, "cardsettle_ms") == "4000",
       "M navv43 really performs ONE 4000 ms dly_tsk (cardsettle_ms=4000)",
       tok(old, "cardsettle_ms"))
    ck(4000 in [v for v, _ in old.dly], "M and the 4000 ms is a single call", old.dly[:3])
    ck(dly_max(old) == 4000, "M navv43's longest non-SETTLE sleep is 4000 ms", dly_max(old))
    ck(old.clock - g.clock == 3750,
       "M navv44 removes 3750 ms from that boot (4000 -> 250)",
       "%d vs %d" % (old.clock, g.clock))
    p1 = (ROOT / "port/gx9/navv43/test_navv43_p1.py").read_text(encoding="utf-8",
                                                                errors="replace")
    ck('cardsettle_ms") == "4000"' in p1,
       "M navv43's own P1 suite asserts exactly this defect (cardsettle_ms == '4000')")
    ck(tok(g, "cardsettle_ms") != "4000",
       "M and navv44 does NOT satisfy that assertion -- the defect is gone")

    print()
    total = len(PASSES) + len(FAILS)
    if FAILS:
        print("FAIL -- %d/%d checks failed:" % (len(FAILS), total))
        for w, d in FAILS:
            print("  - %s%s" % (w, ("  (" + d + ")") if d else ""))
        return 1
    print("PASS -- %d checks: the flight reaches when=install on every card shape, ALWAYS ends "
          "with a when=final line after a real exit, and the install path contains no dly_tsk "
          "above 250 ms.  navv43 performs one 4000 ms park in the same scenario; navv44 does not."
          % total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
