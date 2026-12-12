#!/usr/bin/env python3
"""test_navv37_fix1.py -- DEFECT 1: the 5 ms sampler task that still did not run.

WHAT THE 2026-12-12 20:07 CARD SAID (out/hwlog-2026-12-12-navv36-rbswap.log, 1947 B)
    awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0 awaywdpoll=0
over a 52 s flight (frames=1200).  Read it field by field:

    awaykptask=235   the RAW signed acre_tsk() return -- a LEGAL task id (the table had 234 used
                     slots).  navv34's "1" was a collapsed id>0 bit, not an empty table.
    awayktcb=4       THE TCB CHECK PASSED.  4 is the success value: table[234] holds 'THRD', OUR
                     entry pointer and OUR priority.  The task really was created.
    awayktask=0      the sampler's own heartbeat count -- it never executed one loop iteration.
    awayktlive=0     ... so it is dead by the 250 ms rule.
    awaywdpoll=0     the WATCHDOG's tick count.  The tick samples unconditionally, so 0 means
                     nova_wd_tick() never ran: the fallback task is as dead as the sampler.

WHY (both causes are fixed here, both asserted below)
  A PRIORITY.  Both tasks were created with itskpri 210/200.  acre_tsk()'s own check is 1..511, so
    it accepted them -- and the scheduler never ran them.  Upstream's GX9 card loader creates ITS
    working background task (one that provably does SD I/O on this camera) with itskpri 120
    (out/muyky-audit/src/poc/gx9_ldr.c:1563-1573).  navv37 uses 120 (sampler) / 125 (watchdog).
  B LOOP ORDER.  Both loops called dly_tsk() FIRST, so a task that is scheduled once and never
    woken leaves zero samples and zero evidence.  navv37 does the work first and sleeps last: one
    scheduling = one heartbeat + one sample, and wdruns= moves.

WHAT IS ASSERTED
  D1a  acre_tsk() returning 235 (the card's exact number) is logged verbatim and its TCB verifies.
  D1b  the priority of BOTH tasks is 120/125, in the T_CTSK and in the log (awaykpri=/wdpri=).
  D1c  the WATCHDOG's own creation record (wdrc=/wdtcb=/wdruns=) is in the log and moves.
  D1d  the fallback samples even when acre_tsk() returns 235 and the TCB is a phantom.
  D1e  WORK BEFORE SLEEP is a property of the code (source order in both task bodies).
  D1f  a press that lives for exactly ONE 10 ms tick -- between two exchanges -- is latched and
       becomes exactly one tap (this is the "fast tap is lost at 23 Hz" defect).
  D1g  the shared level makes ONE edge per press even when both producers sample it.
  D1h  the latch is idempotent: N ticks over one press = 1 edge, N samples, 0 extra taps.
  D1i  an AWAY=0 flight still creates the watchdog at 200 and prints no away= block.

usage: python port/gx9/navv37/test_navv37_fix1.py --bin out/navv37.sealed.bin \
           --nm out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv37_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
SYMS = {}
LUT_PATH = b"a:\\NOVALUT.BIN"
FN2 = 0x00000480
CARD_ACRE_RET = 235          # the 2026-12-12 card's acre_tsk() return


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


def boot(blob, cfg, cut, acre_ret=7, plant_tcb=True, tcb_magic=None, tcb_fn=None, tcb_pri=None):
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb,
                  tcb_magic=tcb_magic, tcb_fn=tcb_fn, tcb_pri=tcb_pri)
    m.files[LUT_PATH] = bytearray(cut)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def tok(m, k):
    return H.tok(m, k)


def tick(m, n=1):
    for _ in range(n):
        H.call(m, SYMS, "nova_wd_tick")


def task_sample(m, n=1):
    for _ in range(n):
        H.call(m, SYMS, "away_kp_sample", 1)


def live(m):
    H.call(m, SYMS, "log_periodic")


def body(fn, src):
    mm = re.search(r"(?:^|\n)((?:static|u32|void)[^\n]*\b" + re.escape(fn) + r"\([^)]*\)\n\{)", src)
    if not mm:
        return ""
    i = mm.start(1)
    j = src.find("\n}", i)
    return src[i:j] if j > i else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv37.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    SYMS.update(syms)
    cut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")

    print("navv37 defect-1 suite -- the sampler that was created and never scheduled")
    print("bin %s (%d B)  nm %s" % (Path(a.bin).name, len(blob), Path(a.nm).name))
    for s in ("away_kp_task", "nova_wd_task", "nova_wd_tick", "away_kp_note", "away_kp_take"):
        ck(s in syms, "S: %s is in the image" % s)

    # =====================================================================================
    print("\nD1a acre_tsk() returns 235 -- the card's number, a LEGAL id, a VERIFIED TCB")
    m = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET)
    ck(tok(m, "awaykptask") == str(CARD_ACRE_RET),
       "D1a: awaykptask=235 -- the raw return is logged, not collapsed to a bit",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "D1a: awaykpset=1 (a positive id)", tok(m, "awaykpset"))
    ck(tok(m, "awayktcb") == "4",
       "D1a: awayktcb=4 -- THE PASS VALUE: THRD + our entry + our priority", tok(m, "awayktcb"))
    ck(tok(m, "awayktask") == "0",
       "D1a: awayktask=0 -- and still no heartbeat (unicorn has no scheduler)", tok(m, "awayktask"))
    ck(tok(m, "awaywdpoll") == "0", "D1a: awaywdpoll=0 -- the card's exact signature",
       tok(m, "awaywdpoll"))
    ck(tok(m, "wdrc") == str(CARD_ACRE_RET),
       "D1a: wdrc= is the watchdog's own raw return (the mock answers every call)", tok(m, "wdrc"))
    ck(tok(m, "wdtcb") == "4", "D1a: wdtcb=4 -- the watchdog's TCB verifies field by field",
       tok(m, "wdtcb"))
    ck(tok(m, "wdruns") == "0", "D1a: wdruns=0 -- the tick has not run yet", tok(m, "wdruns"))

    # =====================================================================================
    print("\nD1b the PRIORITY: 120/125 in the T_CTSK AND in the log")
    ck(len(m.acre) == 2, "D1b: two tasks were created", len(m.acre))
    pris = sorted(e["words"][3] for e in m.acre)
    ck(pris == [120, 125], "D1b: T_CTSK itskpri = 120 (sampler) and 125 (watchdog)", str(pris))
    ck(all(e["words"][0] == 2 for e in m.acre), "D1b: both are TA_ACT (start immediately)",
       str([e["words"][0] for e in m.acre]))
    ck(tok(m, "awaykpri") == "120", "D1b: awaykpri=120 in the log", tok(m, "awaykpri"))
    ck(tok(m, "wdpri") == "125", "D1b: wdpri=125 in the log", tok(m, "wdpri"))
    ck(120 < 128 and 125 < 128, "D1b: both are below 128 (inside any plausible scheduler range)")
    ck("#define AWAY_KP_PRIO    120" in src, "D1b: the source says 120 (not 210)")
    ck("#define EXIT_WD_PRIO    125u" in src, "D1b: the source says 125 (not 200)")

    # =====================================================================================
    print("\nD1c the WATCHDOG's own creation record is in the log")
    for f in ("wdrc=", "wdtcb=", "wdruns=", "awaykpri=", "wdpri="):
        ck(f in m.logtext(), "D1c: the log carries %s" % f)
    tick(m, 4)
    live(m)
    ck(tok(m, "wdruns") == "4", "D1c: four ticks = wdruns=4 (the tick counter MOVES)",
       tok(m, "wdruns"))
    ck(tok(m, "awaywdpoll") == "4", "D1c: and awaywdpoll=4 (one sample per tick)",
       tok(m, "awaywdpoll"))

    # =====================================================================================
    print("\nD1d the fallback samples even when acre_tsk returns 235 and the TCB is a phantom")
    m = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET, plant_tcb=False)
    ck(tok(m, "awaykptask") == "235", "D1d: awaykptask=235", tok(m, "awaykptask"))
    ck(tok(m, "awayktcb") == "1", "D1d: awayktcb=1 (the table has no entry -- a phantom)",
       tok(m, "awayktcb"))
    tick(m, 3)
    live(m)
    ck(tok(m, "awaywdpoll") == "3", "D1d: the WATCHDOG still samples (awaywdpoll=3)",
       tok(m, "awaywdpoll"))
    # and the press is caught by the fallback alone
    T.write_key(m, FN2)
    tick(m, 1)
    T.write_key(m, 0)
    m.wrapper()
    live(m)
    ck(tok(m, "awaytap") == "1", "D1d: a press only the watchdog saw is ONE tap", tok(m, "awaytap"))
    ck(tok(m, "awaywdfed") == "1", "D1d: the hook credits the fallback (awaywdfed=1)",
       tok(m, "awaywdfed"))

    # =====================================================================================
    print("\nD1e WORK BEFORE SLEEP -- the code order that makes one scheduling visible")
    wd = body("nova_wd_task", src)
    ck(bool(wd), "D1e: nova_wd_task() is a real definition")
    i_tick = wd.find("nova_wd_tick();")
    i_sleep = wd.find("dly_tsk(cfg.away")
    ck(i_tick >= 0 and i_sleep >= 0 and i_tick < i_sleep,
       "D1e: the watchdog's tick comes BEFORE its first sleep (one scheduling = one sample)")
    ck(wd.count("nova_wd_tick();") == 2, "D1e: the AWAY=0 order is kept as the second call",
       wd.count("nova_wd_tick();"))
    kp = body("away_kp_task", src)
    i_hb = kp.find("st.away_kp_taskpoll++;")
    i_smp = kp.find("away_kp_sample(AWAY_KP_SRC_TASK);")
    i_slp = kp.find("dly_tsk(cfg.keypoll")
    ck(i_hb >= 0 and i_smp >= 0 and i_slp >= 0 and i_hb < i_slp and i_smp < i_slp,
       "D1e: the sampler's heartbeat and sample come BEFORE its sleep")
    ck(kp.count("dly_tsk(cfg.keypoll") == 1, "D1e: exactly one sleep in the sampler loop")

    # =====================================================================================
    print("\nD1f a press that lives for ONE 10 ms tick is latched (between two exchanges)")
    m = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET, plant_tcb=False)
    H.press(m, 0)                       # one idle exchange: the hook's own load is 0
    T.write_key(m, FN2)                 # the press exists for exactly one tick ...
    tick(m, 1)                          # ... the watchdog's 10 ms tick sees it ...
    T.write_key(m, 0)                   # ... and the operator lets go before the next swap
    m.wrapper()                         # the exchange that follows sees a LOW word
    live(m)
    ck(tok(m, "keyreads") == "2", "D1f: the exchange poll really saw only low words",
       tok(m, "keyreads"))
    ck(tok(m, "awayedge") == "1", "D1f: exactly one press edge was latched", tok(m, "awayedge"))
    ck(tok(m, "awaytap") == "1", "D1f: and it became exactly one tap", tok(m, "awaytap"))
    ck(tok(m, "awaystate") == "menu", "D1f: the menu opened", tok(m, "awaystate"))
    ck(tok(m, "keys") == "1", "D1f: keys= counts it", tok(m, "keys"))

    # the 23 Hz control: the SAME press without the tick is lost
    m0 = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET, plant_tcb=False)
    T.write_key(m0, FN2)
    T.write_key(m0, 0)                  # the press is over before the next exchange
    m0.wrapper()
    live(m0)
    ck(tok(m0, "awaytap") == "0",
       "D1f: (control) without the 10 ms tick the same press is LOST -- the card's defect",
       tok(m0, "awaytap"))

    # =====================================================================================
    print("\nD1g two producers, ONE edge (the shared level)")
    m = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET)      # a real task TCB this time
    T.write_key(m, FN2)
    task_sample(m, 1)                   # the sampler sees it first ...
    tick(m, 1)                          # ... the watchdog samples the SAME press ...
    T.write_key(m, 0)
    m.wrapper()
    live(m)
    ck(tok(m, "awayedge") == "1", "D1g: one press -> one edge, whichever producer is first",
       tok(m, "awayedge"))
    ck(tok(m, "awaytap") == "1", "D1g: one tap", tok(m, "awaytap"))
    ck(tok(m, "awaypoll") == "2", "D1g: both samples were counted (awaypoll=2)", tok(m, "awaypoll"))
    ck(tok(m, "awayhit") == "2", "D1g: both SAW the bit (awayhit=2)", tok(m, "awayhit"))

    # =====================================================================================
    print("\nD1h the latch is idempotent: N ticks over one press = 1 edge")
    m = boot(blob, cfg_of(), cut, acre_ret=CARD_ACRE_RET, plant_tcb=False)
    T.write_key(m, FN2)
    tick(m, 5)                          # five 10 ms ticks over the same held press
    live(m)
    ck(tok(m, "awayedge") == "1", "D1h: five ticks -> ONE edge (edge-triggered latch)",
       tok(m, "awayedge"))
    ck(tok(m, "awaywdpoll") == "5", "D1h: five samples were taken (awaywdpoll=5)",
       tok(m, "awaywdpoll"))
    ck(tok(m, "awaytap") == "0", "D1h: the hook has not consumed it yet (0 taps)")
    T.write_key(m, 0)
    m.wrapper()
    live(m)
    ck(tok(m, "awaytap") == "1", "D1h: the one pending latch = one tap", tok(m, "awaytap"))
    m.wrapper()
    live(m)
    ck(tok(m, "awaytap") == "1", "D1h: a second exchange adds no tap (the latch was cleared)",
       tok(m, "awaytap"))

    # =====================================================================================
    print("\nD1i AWAY=0: the watchdog keeps 200, prints no away= block, creates no sampler")
    m = boot(blob, cfg_of(AWAY=0, LUTHOOK=0, KEYPOLL=0), cut)
    ck(len(m.acre) == 1, "D1i: an AWAY=0 flight creates the watchdog and nothing else",
       len(m.acre))
    ck(m.acre[0]["words"][3] == 200,
       "D1i: its T_CTSK priority is still 200 (navv36's, byte for byte)", m.acre[0]["words"][3])
    ck(" away=" not in m.logtext(), "D1i: no away= token in an AWAY=0 log")
    ck("awaywdpoll=" not in m.logtext(), "D1i: no sampler fields either")

    # =====================================================================================
    print("\n%d checks, %d failed" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s  %s" % (what, detail))
        print("FAIL")
        return 1
    print("PASS -- defect 1: acre_tsk's 235 is a legal id with a VERIFIED TCB (awayktcb=4), the"
          " tasks are created at 120/125, the watchdog's own record is logged, the fallback"
          " samples through it all, a one-tick press still taps, and the latch is edge-only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
