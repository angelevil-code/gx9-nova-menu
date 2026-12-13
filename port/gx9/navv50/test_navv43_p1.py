#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_navv43_p1.py -- the two P1 items navv43 actually implemented (P1-2 and P1-3).

P1-2  THE FIRST-BOOT CARD SILENCE IS THE UPSTREAM 4 s GATE, NOT 600/1000 ms.
      fw.c:102 (CARD_SETTLE_MS = 4000) forbids NOVA file access for four seconds after a card insert
      because the camera is still remounting.  The payload runs from the mount callback and reads
      at once; its retry windows totalled 600 ms (CFG: 3x200) and 1000 ms (LUT: 10x100), which is
      exactly the shape of "the first boot after inserting the card did nothing, the second worked".
      navv43 keeps the fast path (a ready card is read exactly as before, so AWAY=0 stays navv42's
      log byte for byte) and, on a read that has ALREADY failed, waits out the 4 s gate before the
      retries.  The wait is logged as cardsettle_ms= -- and only when it happened.

P1-3  THE OSD SELF-HEAL BACKS OFF 1 -> 2 -> 4 -> 8 TICKS (capped at 8).
      The resident filter re-asserts "the camera's OSD plane is off" while our menu owns the screen.
      navv42 did that at a flat 100 ms (10 ticks); a camera that keeps rebuilding its plane made it
      hammer the applier every tick.  navv43 heals the FIRST flicker on the next tick and then
      backs off geometrically: fixes at ticks 1, 2, 4, 8, 16, ... with interval 1,2,4,8,8,... ticks.

usage: python -B test_navv43_p1.py --bin out/navv43.sealed.bin --nm out/navanav.nm.txt
       [--luts ../../../out/luts]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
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

PASSES, FAILS = [], []
FN2 = T.M_BACK
CFG0 = b"a:\\NOVAHOLD.CFG"
LUT_PATH = b"a:\\NOVALUT.BIN"
UI_CFG = b"a:\\NOVAUI.CFG"
SYMS = {}


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=0,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=0, AWAYLOG=0,
                KEY_PREV=0x40, KEY_NEXT=0x20)
    base.update(kw)
    return T.keyed_cfg(**base)


def hw_cfg(**kw):
    return cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def flight(blob, cfg, files, fail_reads=None):
    m = H.Machine(blob, cfg)
    if fail_reads:
        m.read_error_paths = set(fail_reads)
        m.read_error_once = True
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def tok(m, key):
    text = bytes(m.files.get(b"a:\\NOVAHOLD.LOG", b"")).decode("latin-1", "replace")
    for line in text.splitlines():
        for t in line.split():
            if t.startswith(key + "="):
                return t.split("=", 1)[1]
    return None


def refresh(m):
    H.call(m, SYMS, "log_periodic")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--luts", default=str(ROOT / "out" / "luts"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    SYMS.update(H.load_syms(a.nm))
    luts = Path(a.luts)
    names = ["portra-400", "portra-160", "ektar-100", "velvia-50", "teal-orange",
             "classic-chrome", "kodak-2383", "eterna", "gold-200", "pro-400h", "acros-100",
             "mono-soft"]
    files = {LUT_PATH: (luts / names[4] / "NOVALUT.BIN").read_bytes()}
    for k, nm in enumerate(names):
        files[("a:\\NOVALU%d.BIN" % k).encode()] = (luts / nm / "NOVALUT.BIN").read_bytes()
    ck(blob[:4] == b"GXLD", "the image is a GXLD payload", "%d B" % len(blob))

    # =====================================================================================
    print("\nP1-2  the 4 s card gate: a first read that FAILS waits, a ready card does not")
    card = (HERE / "cardconf" / "NOVAHOLD.CFG").read_bytes()
    ready = dict(files)
    ready[CFG0] = card

    # a) ready card: no settle, no new log token -- navv42's timing and line, byte for byte
    m0 = flight(blob, hw_cfg(), ready)
    refresh(m0)
    ck(tok(m0, "cardsettle_ms") is None,
       "a card that is ready on the first read prints NO cardsettle_ms= (fast path unchanged)")
    ck(tok(m0, "cfgretry") is None, "and no cfgretry= (one read, exactly as before)")
    ck(tok(m0, "away") == "1", "the card is read whole (away=1)", tok(m0, "away"))

    # b) the same card, whose first fs_read is made to fail ONCE: the flight must wait out 4 s
    m1 = flight(blob, hw_cfg(), ready, fail_reads={CFG0})
    refresh(m1)
    ck(tok(m1, "cardsettle_ms") == "4000",
       "a first read that FAILED waits the upstream CARD_SETTLE_MS=4000", tok(m1, "cardsettle_ms"))
    ck(tok(m1, "cfgretry") == "1", "and then succeeds on the first retry (cfgretry=1)",
       tok(m1, "cfgretry"))
    ck(tok(m1, "cfg") == "47", "the whole card is still parsed after the wait", tok(m1, "cfg"))
    ck(tok(m1, "away") == "1", "AWAY=1 survives the retry", tok(m1, "away"))
    ck(int(tok(m1, "t_entry") or 0) >= 4000,
       "the flight's own entry clock is past 4 s when the config stage runs", tok(m1, "t_entry"))
    ck(tok(m1, "verdict") in ("HOOKED", "HOOKED-THEN-RELEASED"),
       "and it still installs (the wait is not a refusal)", tok(m1, "verdict"))

    # c) the LUT read can lose the same race: it too is behind the 4 s gate
    m2 = flight(blob, hw_cfg(), dict(ready), fail_reads={LUT_PATH})
    refresh(m2)
    ck(tok(m2, "cardsettle_ms") is not None and int(tok(m2, "cardsettle_ms")) > 0,
       "a first LUT read that failed also waits out the 4 s gate (the leftover ~1 s)",
       tok(m2, "cardsettle_ms"))
    ck(int(tok(m2, "lutretry") or 0) >= 1, "the LUT retry is used (lutretry>=1)", tok(m2, "lutretry"))
    ck(tok(m2, "awaylut") == "1", "and the engine is lit anyway (awaylut=1)", tok(m2, "awaylut"))
    ck(tok(m2, "awaylutsrc") in ("0", "1", "2"), "with a logged rung", tok(m2, "awaylutsrc"))

    # =====================================================================================
    print("\nP1-3  the OSD heal backs off 1 -> 2 -> 4 -> 8 ticks")
    mo = O.OsdMachine(blob, hw_cfg(OSDMENU=1))
    for p, d in ready.items():
        mo.files[p] = bytearray(d)
    T.write_key(mo, 0)
    mo.entry()
    if mo.error:
        raise SystemExit("entry faulted: %s" % mo.error)
    ck(H.call(mo, SYMS, "osd_off_menu_state") == 1, "the menu-scoped filter starts idle")
    T.write_key(mo, FN2)
    mo.wrapper()
    T.write_key(mo, 0)
    mo.wrapper()
    H.call(mo, SYMS, "nova_wd_tick")
    H.call(mo, SYMS, "log_periodic")
    ck(tok(mo, "osdon") == "1", "the menu owns the screen (osdon=1)", tok(mo, "osdon"))

    def force_visible():
        o0 = O.block_word(mo, O.REG_OSD0) | 1
        o1 = O.block_word(mo, O.REG_OSD1) | 1
        mo.uc.mem_write(O.BLOCK + O.REG_OSD0, struct.pack("<I", o0))
        mo.uc.mem_write(O.BLOCK + O.REG_OSD1, struct.pack("<I", o1))

    fixes = []
    for i in range(12):
        force_visible()                     # the camera rebuilds its plane: visible again
        mo.clock += 10                      # one 10 ms watchdog tick
        H.call(mo, SYMS, "nova_wd_tick")
        H.call(mo, SYMS, "log_periodic")
        fixes.append(int(tok(mo, "osdfix") or 0))
    ck(fixes[0] == 1, "tick 1: the very first flicker is repaired (osdfix=1)", fixes[:4])
    ck(fixes[1] == 2, "tick 2: repaired again after ONE tick (backoff 1)", fixes[:4])
    ck(fixes[2] == 2, "tick 3: nothing (the 2-tick interval is in force)", fixes[:5])
    ck(fixes[3] == 3, "tick 4: repaired after TWO ticks (backoff 2)", fixes[:6])
    ck(fixes[7] == 4, "tick 8: repaired after FOUR ticks (backoff 4)", fixes[:9])
    ck(fixes[11] == 4, "ticks 9..12: nothing until tick 16 (backoff capped at 8 ticks)", fixes[8:])
    ck(fixes == [1, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 4],
       "the whole sequence is exactly 1,2,4,8 ticks", fixes)

    print()
    total = len(PASSES) + len(FAILS)
    if FAILS:
        print("FAIL -- %d/%d checks failed:" % (len(FAILS), total))
        for w, d in FAILS:
            print("  - %s%s" % (w, ("  (" + d + ")") if d else ""))
        return 1
    print("PASS -- %d checks: the first-boot card silence is the upstream 4 s gate (waited only when "
          "a read already failed), and the OSD heal backs off 1->2->4->8 ticks." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
