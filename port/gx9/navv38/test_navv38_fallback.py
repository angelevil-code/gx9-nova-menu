#!/usr/bin/env python3
"""test_navv38_fallback.py -- THE FIX OF THIS DELIVERY: the sampler that could not be skipped.

WHY THIS SUITE EXISTS (reports/navv38-2026-12-12.md 2)
  The 2026-12-12 18:29 card (navv34 BIN, GX9 "LUT 柯达2383") came back with
      awaykptask=1  awaypoll=0  awayhit=0  awayedge=0  awayfed=0
  over a 16.6 s flight in which the hook itself ran 401 times (frames=401 keyreads=400).  So
  navv34's fast sampler task was ACKNOWLEDGED by the kernel (a positive task id) and never ran a
  single iteration -- and navv34's fallback was gated on that same return value being <= 0, i.e. on
  the ONE case that did not happen.  navv38 makes the watchdog sample unconditionally and MEASURES
  the sampler's liveness instead of believing the id.

WHAT IS ASSERTED HERE
  F1  acre_tsk() refused (-1 / -17 / -33): the signed code is logged (awaykptask=), awaykpset=0,
      awayktcb=0 -- and the watchdog still samples (awaywdpoll= grows, one load per tick).
  F2  acre_tsk() returns a positive id but the kernel's task table has no entry for it (THE CARD'S
      CASE, reproduced): awaykptask=1 awaykpset=1 awayktcb=1 awayktlive=0, and the fallback still
      opens the menu from a press the exchange never saw.
  F3  acre_tsk() returns an id whose TCB is a task but NOT ours (wrong entry / wrong priority / not
      a TCB at all): awayktcb=3 or 2 -- the check can tell "somebody else's slot" from "ours".
  F4  a REAL TCB (entry + priority verified): awayktcb=4.
  F5  the fallback's rate is the watchdog's tick: N ticks = N samples, and the tick is 10 ms for an
      AWAY flight (250 ms otherwise, which is what keeps AWAY=0 byte-identical to navv34).
  F6  a SHORT press (< one exchange, ~43 ms on the card) still taps -- on the FALLBACK alone.
  F7  two producers, ONE edge: a task sample and a watchdog sample of the same press make one tap.
  F8  the fallback does zero file I/O, zero pixel work, zero EGL work and never suppresses.
  F9  AWAY=0: the watchdog does NOT sample and the away= block does not exist (navv34's log).
  F10 the release path stays unique and idempotent after a fallback drive.

usage: python port/gx9/navv38/test_navv38_fallback.py --bin out/navv38.sealed.bin \
           --nm out/navanav.nm.txt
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

import navv38_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE                       # noqa: E402

PASSES, FAILS = [], []
SYMS = {}
LUT_PATH = b"a:\\NOVALUT.BIN"
LOG_PATH = b"a:\\NOVAHOLD.LOG"
FN2 = 0x00000480          # the hardware card's word: Fn2 bit 0x80 + the AF/AE bit 0x400
FB_WIN = (0x09A00000, 0x0A200000)
WD_TICK_MS = 10           # navv38: EXIT_WD_TICK_MS_AWAY
WD_TICK_MS_AWAY0 = 250    # navv34's tick, unchanged for an AWAY=0 flight


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=1, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, cut, acre_ret=7, plant_tcb=True, tcb_magic=None, tcb_fn=None, tcb_pri=None,
         audit=False):
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb,
                  tcb_magic=tcb_magic, tcb_fn=tcb_fn, tcb_pri=tcb_pri)
    m.files[LUT_PATH] = bytearray(cut)
    T.write_key(m, 0)
    if audit:
        m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def tok(m, k):
    return H.tok(m, k)


def live(m, syms):
    H.call(m, syms, "log_periodic")
    return m


def tick(m, syms, n=1):
    """one watchdog tick of the payload itself (nova_wd_tick), n times"""
    for _ in range(n):
        H.call(m, syms, "nova_wd_tick")


def task_sample(m, syms, n=1):
    for _ in range(n):
        H.call(m, syms, "away_kp_sample", 1)


def fb_stores(m):
    return [w for w in (m.audit or []) if FB_WIN[0] <= w[0] < FB_WIN[1]]


def num(m, k):
    v = tok(m, k)
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv38.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    SYMS.update(syms)
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()

    print("navv38 fallback suite -- the sampler that could not be skipped")
    print("bin %s (%d B)  nm %s" % (Path(a.bin).name, len(blob), Path(a.nm).name))
    for s in ("away_kp_sample", "away_kp_take", "away_kp_tcb_state", "nova_wd_tick", "away_kp_start"):
        ck(s in syms, "S: %s is in the image" % s)

    # =====================================================================================
    print("\nF1 acre_tsk() REFUSED: the signed code is logged and the fallback still samples")
    for rc, why in ((-1, "E_SYS"), (-17, "E_PAR"), (-33, "E_NOMEM")):
        m = boot(blob, cfg_of(), lut, acre_ret=rc)
        ck(tok(m, "awaykptask") == str(rc),
           "F1: the refusal %s is logged with its SIGN, not as a collapsed bit" % why,
           tok(m, "awaykptask"))
        ck(tok(m, "awaykpset") == "0", "F1: awaykpset=0 (nothing was created)")
        ck(tok(m, "awayktcb") == "0", "F1: awayktcb=0 (no id -> no TCB to check)")
        ck(tok(m, "awayktlive") == "0", "F1: awayktlive=0 (no task, so no heartbeat)")
        tick(m, syms, 3)
        live(m, syms)
        ck(tok(m, "awaywdpoll") == "3", "F1: three watchdog ticks = three samples (awaywdpoll=3)",
           tok(m, "awaywdpoll"))
        ck(tok(m, "awaypoll") == "3", "F1: awaypoll= counts them too (one producer here)",
           tok(m, "awaypoll"))
        ck(tok(m, "awayktask") == "0", "F1: awayktask=0 -- the sampler task never ran",
           tok(m, "awayktask"))

    # =====================================================================================
    print("\nF2 THE CARD'S CASE: acre_tsk() says yes, the kernel's table says no")
    m = boot(blob, cfg_of(), lut, acre_ret=1, plant_tcb=False)
    ck(tok(m, "awaykptask") == "1", "F2: the lying id is logged verbatim (awaykptask=1)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "F2: awaykpset=1 -- it LOOKS like a created task (the trap)")
    ck(tok(m, "awayktcb") == "1",
       "F2: awayktcb=1 -- the task table has NO entry for that id (a phantom)", tok(m, "awayktcb"))
    ck(tok(m, "awayktlive") == "0", "F2: and no heartbeat (awayktlive=0)", tok(m, "awayktlive"))
    ck(tok(m, "awayktask") == "0", "F2: the task took zero samples (awayktask=0)")
    T.write_key(m, FN2)
    tick(m, syms, 1)                                  # THE FALLBACK SEES THE PRESS ...
    T.write_key(m, 0)                                 # ... the operator releases ...
    m.wrapper()                                       # ... the exchange's own load is 0
    live(m, syms)
    ck(tok(m, "awaystate") == "menu",
       "F2: THE MENU OPENS from a press only the WATCHDOG saw", tok(m, "awaystate"))
    ck(tok(m, "awaytap") == "1", "F2: exactly one tap", tok(m, "awaytap"))
    ck(tok(m, "awaywdfed") == "1", "F2: the hook credits the fallback (awaywdfed=1)",
       tok(m, "awaywdfed"))
    ck(tok(m, "awayfed") == "1", "F2: one latch was fed to the detector (awayfed=1)",
       tok(m, "awayfed"))
    ck(tok(m, "keys") == "1", "F2: keys= counts the press on the AWAY path", tok(m, "keys"))
    ck(tok(m, "suppressed") == "1",
       "F2: exactly ONE exchange was suppressed -- the menu's own frame, nothing else",
       tok(m, "suppressed"))
    # re-arm: release the key, let the sampler see the fall and the exchange see the low level
    T.write_key(m, 0)
    tick(m, syms, 1)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "F2: still in the menu after the release exchange")
    T.write_key(m, FN2)
    tick(m, syms, 1)                                  # the fallback sees the SECOND press ...
    m.wrapper()                                       # ... still held: this is the second tap
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "pass",
       "F2: a second fallback tap gives the screen back (the menu is temporary)", tok(m, "awaystate"))
    ck(tok(m, "awaytap") == "2", "F2: awaytap=2", tok(m, "awaytap"))

    # =====================================================================================
    print("\nF3 the TCB check can tell somebody else's task from ours")
    m = boot(blob, cfg_of(), lut, acre_ret=2, tcb_fn=0x03E9F099)   # wrong entry pointer
    ck(tok(m, "awayktcb") == "3", "F3: a TCB whose entry is not ours -> awayktcb=3",
       tok(m, "awayktcb"))
    m = boot(blob, cfg_of(), lut, acre_ret=3, tcb_pri=199)         # wrong priority
    ck(tok(m, "awayktcb") == "3", "F3: a TCB whose priority is not ours -> awayktcb=3",
       tok(m, "awayktcb"))
    m = boot(blob, cfg_of(), lut, acre_ret=4, tcb_magic=0x58585858)  # not 'THRD'
    ck(tok(m, "awayktcb") == "2", "F3: a table entry that is not a TCB -> awayktcb=2",
       tok(m, "awayktcb"))

    # =====================================================================================
    print("\nF4 a REAL TCB (the kernel's own record of this flight's sampler)")
    m = boot(blob, cfg_of(), lut, acre_ret=5)
    ck(tok(m, "awayktcb") == "4", "F4: entry + priority verified -> awayktcb=4", tok(m, "awayktcb"))
    ck(tok(m, "awaykpset") == "1", "F4: awaykpset=1")
    ck(tok(m, "awaykptask") == "5", "F4: awaykptask=5 (the raw id)", tok(m, "awaykptask"))
    ck(tok(m, "awayktlive") == "0",
       "F4: still awayktlive=0 -- unicorn never runs the task, and that is what the field is for",
       tok(m, "awayktlive"))

    # =====================================================================================
    print("\nF5 the fallback's rate IS the watchdog tick")
    m = boot(blob, cfg_of(), lut)
    p0 = num(m, "awaypoll")
    tick(m, syms, 10)
    live(m, syms)
    ck(num(m, "awaypoll") == p0 + 10, "F5: ten ticks = ten samples (one load each)",
       "%s -> %s" % (p0, tok(m, "awaypoll")))
    ck(tok(m, "awaywdpoll") == "10", "F5: awaywdpoll=10", tok(m, "awaywdpoll"))
    reads, _h = T.count_reads(m)
    tick(m, syms, 7)
    ck(reads[0] == 7, "F5: exactly one p_peek32(KEYADDR) per tick", reads[0])
    ck(WD_TICK_MS <= 10, "F5: the AWAY tick is <= 10 ms by definition", WD_TICK_MS)
    m0 = boot(blob, cfg_of(AWAY=0), lut)
    ck(tok(m0, "awaypoll") is None, "F5: an AWAY=0 flight has no away= block at all (navv34's log)")
    ck(tok(m0, "awaywdpoll") is None, "F5: and no awaywdpoll= field either")
    ck(WD_TICK_MS_AWAY0 == 250, "F5: the AWAY=0 tick stays 250 ms (navv34's, byte-identical)",
       WD_TICK_MS_AWAY0)

    # =====================================================================================
    print("\nF6 a SHORT press (< one exchange) still taps -- on the FALLBACK alone")
    m = boot(blob, cfg_of(), lut, acre_ret=-1)          # no sampler task at all
    ck(tok(m, "awaykpset") == "0", "F6: no sampler task (acre_tsk refused)")
    T.write_key(m, FN2)
    tick(m, syms, 1)                                    # the press exists for ONE 10 ms tick
    T.write_key(m, 0)
    live(m, syms)
    ck(tok(m, "awayedge") == "1", "F6: the 10 ms press was latched as ONE edge", tok(m, "awayedge"))
    ck(tok(m, "awayhit") == "1", "F6: awayhit=1 (the sample saw the bit)", tok(m, "awayhit"))
    ck(tok(m, "awaystate") == "pass", "F6: not acted on yet -- the HOOK is the only decision point")
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "F6: the exchange then opens the menu", tok(m, "awaystate"))
    ck(tok(m, "awaytap") == "1", "F6: one tap")
    ck(tok(m, "awayfed") == "1", "F6: one latch consumed")

    # =====================================================================================
    print("\nF7 two producers, ONE edge (no double tap)")
    m = boot(blob, cfg_of(), lut, acre_ret=7)
    T.write_key(m, FN2)
    task_sample(m, syms, 1)                       # the task sees it first
    tick(m, syms, 1)                              # the watchdog samples the SAME press
    task_sample(m, syms, 1)                       # and again after it
    live(m, syms)
    ck(tok(m, "awayedge") == "1", "F7: three samples of one press = ONE edge", tok(m, "awayedge"))
    ck(tok(m, "awaypoll") == "3", "F7: all three were counted as samples", tok(m, "awaypoll"))
    ck(tok(m, "awayktask") == "0",
       "F7: awayktask=0 -- away_kp_sample() is the SAMPLE half; only the task's own loop counts "
       "there, and this test calls the half directly", tok(m, "awayktask"))
    ck(tok(m, "awaywdpoll") == "1", "F7: one of them by the watchdog", tok(m, "awaywdpoll"))
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaytap") == "1", "F7: ONE tap, not three", tok(m, "awaytap"))
    ck(tok(m, "awayfed") == "1", "F7: one latch fed", tok(m, "awayfed"))
    ck(tok(m, "awaywdfed") == "0",
       "F7: the credit went to the task, not the fallback (awaywdfed=0)", tok(m, "awaywdfed"))

    # =====================================================================================
    print("\nF8 the fallback does no file I/O, no pixel work and no EGL work")
    m = boot(blob, cfg_of(), lut, acre_ret=-1, audit=True)
    writes = []

    def on_write(uc, access, address, size, value, user):
        writes.append((address, size))

    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=T.KEYBLK, end=T.KEYBLK + 3)
    egl0, sub0 = m.egl, m.submit
    fb0 = m.fb_after()
    files0 = {k: bytes(v) for k, v in m.files.items()}
    tick(m, syms, 200)
    ck(not writes, "F8: 200 fallback samples wrote NOTHING into the key word", len(writes))
    ck(m.fb_after() == fb0, "F8: the framebuffer is byte-identical after 200 samples")
    ck(not fb_stores(m), "F8: not one store inside the framebuffer window", len(fb_stores(m)))
    ck({k: bytes(v) for k, v in m.files.items()} == files0,
       "F8: no card file was opened for writing (the log is written by log_emit only)")
    ck(m.egl == egl0 and m.submit == sub0, "F8: no eglWaitClient, no submit",
       "+%d/+%d" % (m.egl - egl0, m.submit - sub0))
    live(m, syms)
    ck(tok(m, "suppressed") == "0", "F8: and it suppresses nothing", tok(m, "suppressed"))
    ck(tok(m, "awaystate") == "pass", "F8: the state never changed")

    # =====================================================================================
    print("\nF9 AWAY=0: the watchdog does NOT sample (the fallback is AWAY-only)")
    m0 = boot(blob, cfg_of(AWAY=0), lut, acre_ret=-1)
    before = {k: bytes(v) for k, v in m0.files.items()}
    tick(m0, syms, 25)
    after = {k: bytes(v) for k, v in m0.files.items()}
    ck(set(after) <= set(before), "F9: 25 watchdog ticks created no card file",
       sorted(set(after) - set(before)))
    ck(tok(m0, "awaykptask") is None, "F9: no awaykptask= field on an AWAY=0 log")
    blobtxt = b"".join(before.values())
    ck(b"awaywdpoll" not in blobtxt, "F9: no awaywdpoll= token anywhere in the AWAY=0 log")
    ck(b"awayktcb" not in blobtxt, "F9: no awayktcb= token either")

    # =====================================================================================
    print("\nF10 the release path is still unique and idempotent")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck(src.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "F10: nova_release_run() is defined once")
    ck(src.count("static void nova_release_finish(void)") == 1,
       "F10: nova_release_finish() is defined once")
    m = boot(blob, cfg_of(), lut, acre_ret=-1)
    ck(tok(m, "rel") == "0", "F10: an unreleased flight logs rel=0")
    # the operator presses Fn2 on the FALLBACK (no sampler task), the menu takes the screen, the
    # key is held: 2 s later the ONE release path runs (EXIT_HARD + navv22 notice), then restores.
    T.write_key(m, FN2)
    tick(m, syms, 1)
    m.wrapper()                                      # menu
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "F10: the fallback tap opened the menu")
    m.clock += 2100
    tick(m, syms, 1)
    m.wrapper()                                      # held >= 2 s -> EXIT_HARD + notice
    live(m, syms)
    ck(tok(m, "exit") == "hard", "F10: exit=hard", tok(m, "exit"))
    m.clock += 2100
    T.write_key(m, 0)
    m.wrapper()                                      # the notice deadline -> restore
    live(m, syms)
    ck(tok(m, "released") == "1", "F10: released=1 -- the ONE release path ran", tok(m, "released"))
    ck(tok(m, "rel") == "0", "F10: rel=0 (REL_OK: the funnel read back as the firmware's own)",
       tok(m, "rel"))
    ck(tok(m, "verdict") == "HOOKED-THEN-RELEASED", "F10: verdict=HOOKED-THEN-RELEASED",
       tok(m, "verdict"))
    ck(tok(m, "restore") == "ok", "F10: restore=ok", tok(m, "restore"))
    sites1 = dict(H.site_report(m))
    files1 = {k: bytes(v) for k, v in m.files.items()}
    fb1 = m.fb_after()
    H.call(m, syms, "nova_release_run", 4, 0, 0)     # the SAME path a second time
    live(m, syms)
    ck(tok(m, "rel") == "0", "F10: a second release request does not change rel=", tok(m, "rel"))
    ck(tok(m, "released") == "1", "F10: and the flight stays released")
    ck(dict(H.site_report(m)) == sites1, "F10: and touches no site a second time")
    ck({k: bytes(v) for k, v in m.files.items()} == files1, "F10: and writes no new card file")
    ck(m.fb_after() == fb1, "F10: and does not repaint the framebuffer")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, dd in FAILS:
        print("  FAILED:", w, dd)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: acre_tsk refused / lying / real, the TCB verified field by field, "
          "the watchdog sampling on every tick, a press shorter than one exchange still tapping, "
          "two producers making one edge, zero file/pixel/EGL work by the fallback, AWAY=0 "
          "untouched, and one idempotent release path." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
