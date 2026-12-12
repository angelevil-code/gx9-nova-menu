#!/usr/bin/env python3
"""test_navv37_kp.py -- the pass-flight KEY SAMPLER of navv37, measured in unicorn.

WHAT THIS PROVES (README 2, reports/navv37-2026-12-12.md 3)
  K1  an AWAY card creates the sampler task at install: T_CTSK = TA_ACT / exinf 0 / priority 120 /
      1 KiB stack, KEYPOLL=5 latched, awaykptask=1; KEYPOLL=0, KEYADDR=0 and AWAY=0 create NO task
  K2  ONE sample costs ONE load of 0x062191A8 and nothing else: no write to the key word, no store
      in the framebuffer window, no file opened, no eglWaitClient, no composition, no state change
  K3  the sampler is EDGE triggered: a 0->1 latches once however long the bit is held, and the next
      press latches again; a nonzero word WITHOUT the toggle bit is not a press
  K4  THE CARD'S CASE (the A/B control): a press that is gone before the swap samples it --
        KEYPOLL=5 -> menu, awaytap=1, awayfed=1, keys=1        (navv37)
        KEYPOLL=0 -> pass, awaytap=0, awayfed=0, keys=0        (navv31, the card's symptom)
  K5  keys= grows with the operator's presses in the PASS state (the core assertion of the delivery)
  K6  nothing is faked: an idle pass flight suppresses NOTHING (suppressed=0, eglw=0) and the
      sampler alone never suppresses an exchange
  K7  the navv31 semantics survive: tap in -> menu, tap again -> pass, 2 s hold -> the ONE release
      path with the notice, 1.9 s is not an exit, a key held at install is not an event
  K8  the WATCHDOG samples on every tick whether acre_tsk() said yes, no or a LIE: a refusal
      (-1), a positive id the kernel's task table does not know (the 2026-12-12 case) and a real TCB
      all leave the fallback working, and two producers still make exactly one edge/tap
  K9  the diagnostic ring keeps the words that were really seen, so a wrong AWAYKEY is correctable

usage: python port/gx9/navv37/test_navv37_kp.py --bin out/navv37.sealed.bin --nm out/navanav.nm.txt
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

import navv37_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ     # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
LOG_PATH = b"a:\\NOVAHOLD.LOG"
BCN_PATH = b"a:\\NAVAWAY.LOG"
FN2 = 0x00000480          # the hardware card's word: Fn2 bit 0x80 + the AF/AE bit 0x400
AFAE = 0x00000400
SET = 0x00001000
UP = 0x00000008
AWAYKEY = 0x00000080      # the toggle bit the card derives (KEY_BACK & ~KEY_AFEA)
FB_WIN = (0x09A00000, 0x0A200000)


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, cut, acre_ret=7, audit=True, plant_tcb=True):
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb)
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


def sample(m, syms, n=1, src=1):
    """navv37: away_kp_sample(src) -- 1 = the sampler TASK, 2 = the WATCHDOG tick."""
    for _ in range(n):
        H.call(m, syms, "away_kp_sample", src)


def down(m, word=FN2):
    T.write_key(m, word)
    m.wrapper()


def up(m):
    T.write_key(m, 0)
    m.wrapper()


def pass_press(m, syms, sampler=True):
    """the card's case: the press exists only BETWEEN two swaps, so the sampler sees it and the
    hook's own per-exchange load is 0 by the time the swap happens.  sampler=False is the A/B
    control: KEYPOLL=0 means no task exists, so nothing samples between the two swaps."""
    T.write_key(m, FN2)
    if sampler:
        sample(m, syms)                   # the sampler task samples it ...
    T.write_key(m, 0)                     # ... the operator releases ...
    m.wrapper()                           # ... and the hook's load is 0


def fb_stores(m):
    return [w for w in (m.audit or []) if FB_WIN[0] <= w[0] < FB_WIN[1]]


def key_writes(m, bucket):
    def cb(uc, access, address, size, value, user):
        bucket.append((address, size, value))

    return m.uc.hook_add(UC_HOOK_MEM_WRITE, cb, begin=T.KEYBLK, end=T.KEYBLK + 3)


def tctsk(m, i):
    return m.acre[i]["words"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv37.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lut) == 2948, "the inverted NOVALUT.BIN is present (2948 B)", len(lut))
    ck("away_kp_sample" in syms and "away_kp_task" in syms and "away_kp_start" in syms,
       "K: the three sampler symbols are in the image")

    # =====================================================================================
    print("\nK1 the sampler task is created at install (and ONLY for an AWAY card with a key)")
    m = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5, EXITWATCH=1), lut)
    ck(tok(m, "verdict") == "HOOKED", "K1: verdict=HOOKED", tok(m, "verdict"))
    ck(tok(m, "awaystate") == "pass", "K1: the flight boots into PASS", tok(m, "awaystate"))
    ck(tok(m, "awaykp") == "5", "K1: KEYPOLL=5 is latched (awaykp=)", tok(m, "awaykp"))
    ck(tok(m, "awaykptask") == "7", "K1: awaykptask= is the RAW acre_tsk return (the mock answers 7)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "K1: awaykpset=1 says the return was a positive id", tok(m, "awaykpset"))
    ck(tok(m, "awayktcb") == "4",
       "K1: awayktcb=4 -- the kernel's own TCB for THIS task (THRD + entry + priority)",
       tok(m, "awayktcb"))
    ck(len(m.acre) == 2, "K1: TWO tasks were created (the sampler and the watchdog)", len(m.acre))
    if len(m.acre) == 2:
        by = {tctsk(m, i)[3]: tctsk(m, i) for i in range(2)}
        # navv37 (defect 1): 210/200 were ACCEPTED by acre_tsk() and never scheduled (the
        # 2026-12-12 card: awayktcb=4 = valid TCB, awayktask=0 = no heartbeat).  Both tasks now use
        # the range upstream's hardware-proven GX9 loader uses: 120 (sampler) and 125 (watchdog).
        ck(sorted(by) == [120, 125],
           "K1: the sampler runs at 120 and the watchdog at 125 (a scheduled range)",
           str(sorted(by)))
        s, w = by.get(120, (0,) * 6), by.get(125, (0,) * 6)
        ck(s[0] == 0x2, "K1: the sampler's T_CTSK is TA_ACT", hex(s[0]))
        ck(s[1] == 0, "K1: exinf is 0")
        ck(s[4] == 1024, "K1: the stack is the 1 KiB kp_stack", s[4])
        ck(s[5] != w[5], "K1: the two tasks do NOT share a stack", "%s/%s" % (hex(s[5]), hex(w[5])))
        ck((s[2] & ~1) == syms["away_kp_task"], "K1: the task entry is away_kp_task()",
           hex(s[2]))
        ck(w[4] == 4096, "K1: the watchdog keeps its 4 KiB stack (it does the file I/O)", w[4])
        ck(w[5] != 0, "K1: and its own wd_stack")
    ck(tok(m, "awaykpri") == "120", "K1: the log says which priority the sampler got (awaykpri=)",
       tok(m, "awaykpri"))
    ck(tok(m, "wdpri") == "125", "K1: and the watchdog's (wdpri=)", tok(m, "wdpri"))
    ck(tok(m, "wdrc") == "7", "K1: wdrc= is the RAW acre_tsk return for the watchdog", tok(m, "wdrc"))
    ck(tok(m, "wdtcb") == "4", "K1: wdtcb=4 -- the watchdog's TCB is verified too", tok(m, "wdtcb"))
    ck(tok(m, "wdruns") == "0", "K1: wdruns= counts real ticks (0: unicorn has no kernel)",
       tok(m, "wdruns"))
    ck(tok(m, "awaypoll") == "0", "K1: no sample has been taken yet (unicorn has no kernel)")
    ck(tok(m, "awayhit") == "0" and tok(m, "awayedge") == "0", "K1: no hit, no edge")
    ck(tok(m, "keyreads") == "0", "K1: and the per-exchange poll has not run yet")
    for f in ("awaykp=", "awaykptask=", "awaypoll=", "awayhit=", "awayedge=", "awayfed=",
              "awaykwn="):
        ck(f in m.logtext(), "K1: the log carries %s" % f)

    m0 = boot(blob, cfg_of(KEYPOLL=0), lut)
    ck(tok(m0, "awaykp") == "0", "K1: KEYPOLL=0 is latched as 0 (off)", tok(m0, "awaykp"))
    ck(tok(m0, "awaykptask") == "0" and tok(m0, "awaykpset") == "0",
       "K1: KEYPOLL=0 -> no sampler task (no acre_tsk call, awaykptask=0)")
    ck(len(m0.acre) == 0, "K1: and no task at all (EXITWATCH=0 on this card)", len(m0.acre))

    m1 = boot(blob, cfg_of(KEYPOLL=5).replace(b"KEYADDR=0x062191A8", b"KEYADDR=0x00000000"),
              lut)
    ck(tok(m1, "awaykptask") == "0" and tok(m1, "awaykpset") == "0",
       "K1: KEYADDR=0 -> no sampler (there is no word to read)")
    ck(len(m1.acre) == 0, "K1: and no task at all", len(m1.acre))

    m2 = boot(blob, cfg_of(KEYPOLL=5, AWAY=0, FRAMES=5), lut)
    ck(len(m2.acre) == 0, "K1: AWAY=0 creates NO task (the baseline's task table is untouched)",
       len(m2.acre))
    ck("away=" not in m2.logtext(), "K1: and prints no away= block at all")
    ck(tok(m2, "verdict") == "HOOKED", "K1: the AWAY=0 flight still works", tok(m2, "verdict"))

    # =====================================================================================
    print("\nK2 ONE sample = ONE load, and nothing else at all")
    m = boot(blob, cfg_of(), lut)
    ck(tok(m, "awaystate") == "pass", "K2: in PASS")
    reads, _h = T.count_reads(m)
    writes = []
    hw = key_writes(m, writes)
    egl0, sub0 = m.egl, m.submit
    fb0 = m.fb_after()
    files0 = {k: bytes(v) for k, v in m.files.items()}
    sample(m, syms, 25)
    untouched = {k: bytes(v) for k, v in m.files.items()} == files0
    live(m, syms)
    ck(reads[0] == 25, "K2: 25 samples = 25 loads of the key word (exactly one each)", reads[0])
    ck(tok(m, "awaypoll") == "25", "K2: awaypoll=25", tok(m, "awaypoll"))
    ck(tok(m, "awayhit") == "0", "K2: awayhit=0 (the word is idle)")
    ck(not writes, "K2: not ONE write to the key word (READ ONLY, as navv19 demands)", len(writes))
    ck(not fb_stores(m), "K2: not one store inside the framebuffer window", len(fb_stores(m)))
    ck(m.fb_after() == fb0, "K2: the framebuffer is byte-identical")
    ck(untouched, "K2: no card file was created or touched by the 25 samples")
    ck(m.egl == egl0 and m.submit == sub0,
       "K2: no eglWaitClient and no driver submit", "egl+%d sub+%d" % (m.egl - egl0, m.submit - sub0))
    ck(tok(m, "suppressed") == "0", "K2: the sampler never suppresses an exchange")
    ck(tok(m, "awaystate") == "pass", "K2: and never changes the state")
    m.uc.hook_del(hw)

    # =====================================================================================
    print("\nK3 the sampler is EDGE triggered, and only on the toggle BIT")
    m = boot(blob, cfg_of(), lut)
    T.write_key(m, FN2)
    sample(m, syms, 1)
    live(m, syms)
    ck(tok(m, "awayhit") == "1" and tok(m, "awayedge") == "1",
       "K3: one high sample = one hit, one edge", "%s/%s" % (tok(m, "awayhit"), tok(m, "awayedge")))
    sample(m, syms, 6)
    live(m, syms)
    ck(tok(m, "awayhit") == "7", "K3: seven high samples = seven hits", tok(m, "awayhit"))
    ck(tok(m, "awayedge") == "1", "K3: still ONE edge (the level is not an event)",
       tok(m, "awayedge"))
    T.write_key(m, 0)
    sample(m, syms, 2)
    live(m, syms)
    ck(tok(m, "awayedge") == "1", "K3: a low sample produces no edge")
    T.write_key(m, FN2)
    sample(m, syms, 1)
    live(m, syms)
    ck(tok(m, "awayedge") == "2", "K3: the NEXT press is a second edge", tok(m, "awayedge"))
    T.write_key(m, 0)
    sample(m, syms, 1)
    # a nonzero word without the toggle bit is not a press
    T.write_key(m, UP)
    sample(m, syms, 3)
    live(m, syms)
    ck(tok(m, "awayedge") == "2", "K3: UP (0x08) is not the toggle bit", tok(m, "awayedge"))
    ck(tok(m, "awayhit") == "8", "K3: and is not a hit (8 high samples so far)", tok(m, "awayhit"))
    T.write_key(m, AFAE)
    sample(m, syms, 2)
    live(m, syms)
    ck(tok(m, "awayedge") == "2", "K3: AF/AE alone (0x400) is not the toggle either")

    # =====================================================================================
    print("\nK4 THE CARD'S CASE: a press the swap MISSES (A/B against KEYPOLL=0)")
    m = boot(blob, cfg_of(KEYPOLL=5), lut)
    for _ in range(5):
        m.wrapper()
    pass_press(m, syms)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu",
       "K4: KEYPOLL=5 -- the sampler saw the press and the menu is UP", tok(m, "awaystate"))
    ck(tok(m, "awaytap") == "1", "K4: awaytap=1", tok(m, "awaytap"))
    ck(tok(m, "awayseen") == "1", "K4: awayseen=1")
    ck(tok(m, "awayfed") == "1", "K4: the hook consumed ONE latch (awayfed=1)", tok(m, "awayfed"))
    ck(tok(m, "keys") == "1", "K4: *** keys=1 -- the pass press is a KEY EVENT now ***",
       tok(m, "keys"))
    ck(int(tok(m, "suppressed")) >= 1, "K4: the menu took the screen for that exchange",
       tok(m, "suppressed"))
    ck(tok(m, "composed") == "1", "K4: and the page was composed")
    ck(tok(m, "awayhit") == "1" and tok(m, "awayedge") == "1", "K4: the evidence is in the log")

    m0 = boot(blob, cfg_of(KEYPOLL=0), lut)          # the navv31 path: no sampler
    for _ in range(5):
        m0.wrapper()
    pass_press(m0, syms, sampler=False)              # the same operator action, NO sampler
    live(m0, syms)
    ck(tok(m0, "awaystate") == "pass",
       "K4: KEYPOLL=0 -- the same press is LOST, the flight stays in PASS", tok(m0, "awaystate"))
    ck(tok(m0, "awaytap") == "0", "K4: awaytap=0 (this is the card's symptom)", tok(m0, "awaytap"))
    ck(tok(m0, "awayfed") == "0", "K4: nothing was fed to the detector")
    ck(tok(m0, "keys") == "0", "K4: and keys=0 -- exactly what the card log said",
       tok(m0, "keys"))
    ck(tok(m0, "suppressed") == "0", "K4: the flight suppressed nothing")
    ck(tok(m0, "awaypoll") == "0", "K4: no sampler ran")

    # =====================================================================================
    print("\nK5 keys= grows with the operator's presses in PASS")
    m = boot(blob, cfg_of(), lut)
    ck(tok(m, "keys") == "0", "K5: keys=0 before any press")
    for _ in range(10):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "keys") == "0", "K5: ten idle exchanges do not invent a key event", tok(m, "keys"))
    down(m, FN2)                                     # press, sampled by the hook itself
    up(m)
    live(m, syms)
    ck(tok(m, "keys") == "1", "K5: press 1 -> keys=1 (and the menu is up)", tok(m, "keys"))
    ck(tok(m, "awaystate") == "menu", "K5: menu", tok(m, "awaystate"))
    down(m, FN2)                                     # the MENU state counts it too
    up(m)
    live(m, syms)
    ck(tok(m, "keys") == "2", "K5: press 2 (in the MENU) -> keys=2", tok(m, "keys"))
    ck(tok(m, "awaystate") == "pass", "K5: back to PASS", tok(m, "awaystate"))
    pass_press(m, syms)                              # the sampler-only press counts as well
    live(m, syms)
    ck(tok(m, "keys") == "3", "K5: press 3 (sampler only) -> keys=3", tok(m, "keys"))
    ck(tok(m, "awaytap") == "3" and tok(m, "awayex") == "1",
       "K5: awaytap=3 awayex=1 (three presses, three decoded events)",
       "%s/%s" % (tok(m, "awaytap"), tok(m, "awayex")))
    ck(tok(m, "keyreads") == "15",
       "K5: the per-exchange poll still runs exactly once per exchange (no double read)",
       tok(m, "keyreads"))

    # =====================================================================================
    print("\nK6 nothing is faked: a pass flight suppresses NOTHING")
    m = boot(blob, cfg_of(FRAMES=1, HOLD=0), lut)     # FRAMES/HOLD are inert on an AWAY card
    for _ in range(200):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "apass") == "200", "K6: 200 exchanges really happened (apass=200)", tok(m, "apass"))
    ck(tok(m, "suppressed") == "0", "K6: suppressed=0", tok(m, "suppressed"))
    ck(tok(m, "asupp") == "0", "K6: asupp=0")
    ck(tok(m, "eglw") == "0", "K6: eglw=0 (no GPU drain, no index rewrite)")
    ck(tok(m, "awaystate") == "pass", "K6: still PASS after 200 exchanges")
    ck(tok(m, "keyreads") == "200", "K6: and 200 key loads (one per exchange)", tok(m, "keyreads"))
    ck(tok(m, "keys") == "0", "K6: keys=0 because nobody pressed anything -- NOT because the poll "
       "is missing")

    # =====================================================================================
    print("\nK7 the navv31 semantics survive: tap in, tap out, 2 s hold")
    m = boot(blob, cfg_of(), lut)
    down(m, FN2)
    up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaysw") == "1", "K7: tap -> menu, awaysw=1")
    down(m, FN2)
    up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaysw") == "2", "K7: tap -> pass, awaysw=2")
    ck(tok(m, "awaytap") == "2" and tok(m, "awayex") == "1", "K7: two taps, one exit")

    m = boot(blob, cfg_of(), lut)
    down(m, FN2)                                      # press: the tap fires
    m.clock += 1900
    T.write_key(m, FN2)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") is None and tok(m, "released") is None, "K7: 1.9 s is not an exit")
    m.clock += 200
    T.write_key(m, FN2)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") == "hard", "K7: 2.1 s held -> exit=hard", tok(m, "exit"))
    ck(tok(m, "released") == "0", "K7: the notice comes first")
    T.write_key(m, 0)
    m.clock += 2100
    m.wrapper()
    ck(tok(m, "released") == "1", "K7: then the ONE release path finishes")
    ck(tok(m, "restore") == "ok", "K7: restore=ok", tok(m, "restore"))

    m = H.Machine(blob, cfg_of())
    m.files[LUT_PATH] = bytearray(lut)
    T.write_key(m, FN2)                               # a key held AT INSTALL
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "pass", "K7: a key held at install is not an event")
    T.write_key(m, 0)
    m.wrapper()                                       # the release arms the detector
    T.write_key(m, FN2)                               # the NEXT press ...
    H.call(m, syms, "away_kp_sample")                 # ... the sampler sees it ...
    T.write_key(m, 0)                                 # ... and it is gone before the swap
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "K7: the next press (sampler-seen) taps", tok(m, "awaystate"))

    # =====================================================================================
    print("\nK8 the WATCHDOG samples whether or not acre_tsk said yes (navv37)")
    m = boot(blob, cfg_of(EXITWATCH=1), lut, acre_ret=-1)
    ck(tok(m, "awaykptask") == "-1", "K8: the refusal is logged as the signed code (-1)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "0", "K8: awaykpset=0 (not created)")
    ck(tok(m, "awayktcb") == "0", "K8: no id -> no TCB check (awayktcb=0)", tok(m, "awayktcb"))
    T.write_key(m, FN2)
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(int(tok(m, "awaypoll").replace("None", "0") or 0) >= 1,
       "K8: nova_wd_tick() takes a sample itself (the fallback)", tok(m, "awaypoll"))
    ck(tok(m, "awaywdpoll") == "1", "K8: the fallback's own counter moves (awaywdpoll=1)",
       tok(m, "awaywdpoll"))
    ck(tok(m, "awayhit") == "1", "K8: and sees the press", tok(m, "awayhit"))
    ck(tok(m, "awayedge") == "1", "K8: exactly ONE press edge was latched", tok(m, "awayedge"))

    # THE HARDWARE CASE: acre_tsk() returns a POSITIVE id and the task never runs (that is what the
    # 2026-12-12 card shows: awaykptask=1, awaypoll=0).  navv34 gated the fallback on "id <= 0" and
    # therefore had no sampler at all here.  navv37 must sample anyway, and the log must say that the
    # created task is a phantom (plant_tcb=False => the kernel's task table has no entry for the id).
    m = boot(blob, cfg_of(EXITWATCH=1), lut, acre_ret=1, plant_tcb=False)
    ck(tok(m, "awaykptask") == "1", "K8: the lying id is logged verbatim (awaykptask=1)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "K8: and it LOOKS created (awaykpset=1) -- that is the trap")
    ck(tok(m, "awayktcb") == "1",
       "K8: awayktcb=1 -- the task table has no entry for that id (the task does not exist)",
       tok(m, "awayktcb"))
    ck(tok(m, "awayktlive") == "0", "K8: asleep/never scheduled -> awayktlive=0", tok(m, "awayktlive"))
    T.write_key(m, FN2)
    H.call(m, syms, "nova_wd_tick")                   # the fallback samples the press ...
    T.write_key(m, 0)                                 # ... and it is gone before the swap
    m.wrapper()                                       # the hook's own load is 0 here
    live(m, syms)
    ck(tok(m, "awaystate") == "menu",
       "K8: THE HARDWARE CASE -- the watchdog's sample still opens the menu", tok(m, "awaystate"))
    ck(tok(m, "awaywdfed") == "1", "K8: and the hook credits the fallback (awaywdfed=1)",
       tok(m, "awaywdfed"))
    ck(tok(m, "awayfed") == "1", "K8: one latch was fed to the detector", tok(m, "awayfed"))
    ck(tok(m, "awaytap") == "1", "K8: one tap, not two", tok(m, "awaytap"))

    # with a REAL task the watchdog still samples on every tick (that is what makes it a fallback),
    # but the shared level means the same press still produces exactly ONE edge.
    m = boot(blob, cfg_of(EXITWATCH=1), lut)
    p0 = int(tok(m, "awaypoll"))
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(int(tok(m, "awaypoll")) == p0 + 1,
       "K8: the watchdog samples on EVERY tick even when the sampler exists (p0+1)",
       "%s -> %s" % (p0, tok(m, "awaypoll")))
    ck(tok(m, "awaywdpoll") == "1", "K8: counted separately (awaywdpoll=1)", tok(m, "awaywdpoll"))
    T.write_key(m, FN2)
    sample(m, syms, 1, 1)                            # the task sees it first ...
    H.call(m, syms, "nova_wd_tick")                   # ... the watchdog then samples the SAME press
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awayedge") == "1", "K8: two producers, ONE edge (no double tap)", tok(m, "awayedge"))
    ck(tok(m, "awaytap") == "1", "K8: one tap", tok(m, "awaytap"))
    ck(tok(m, "awayfed") == "1", "K8: one latch consumed", tok(m, "awayfed"))

    # =====================================================================================
    print("\nK9 the ring keeps the words that were really seen (a wrong AWAYKEY is correctable)")
    m = boot(blob, cfg_of(AWAYKEY="0x00000001"), lut)   # a deliberately WRONG mask
    T.write_key(m, FN2)
    sample(m, syms, 1)
    T.write_key(m, 0)
    sample(m, syms, 1)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaytap") == "0", "K9: the wrong mask does not tap", tok(m, "awaytap"))
    ck(tok(m, "awaykwn") == "1", "K9: one distinct word was recorded", tok(m, "awaykwn"))
    ck(tok(m, "awaykw") == "0x00000480",
       "K9: awaykw=0x00000480 -- the log tells us what Fn2 really sets", tok(m, "awaykw"))
    ck(tok(m, "keys") == "0", "K9: and no key event is invented")

    m = boot(blob, cfg_of(), lut)
    for w in (UP, 0x10, 0x1000, FN2):
        T.write_key(m, w)
        sample(m, syms, 1)
    T.write_key(m, 0)
    sample(m, syms, 1)
    live(m, syms)
    ck(tok(m, "awaykwn") == "4", "K9: four distinct words fill the ring", tok(m, "awaykwn"))
    ck(tok(m, "awaykw") == "0x00000008,0x00000010,0x00001000,0x00000480",
       "K9: in arrival order, with the toggle's word last", tok(m, "awaykw"))
    T.write_key(m, 0x20)
    sample(m, syms, 1)
    live(m, syms)
    ck(tok(m, "awaykwn") == "4", "K9: a fifth distinct word does not overflow the ring")

    # =====================================================================================
    print("\nK10 the sampler does NO file I/O (the render callback's rule, kept by the task)")
    m = boot(blob, cfg_of(), lut)
    files0 = sorted(m.files.keys())
    before = {k: bytes(v) for k, v in m.files.items()}
    sample(m, syms, 500)
    ck(sorted(m.files.keys()) == files0, "K10: 500 samples create no file",
       len(m.files) - len(files0))
    ck({k: bytes(v) for k, v in m.files.items()} == before,
       "K10: and rewrite none (the log file is untouched)")
    ck(not fb_stores(m), "K10: and write no pixel")
    live(m, syms)
    ck(tok(m, "awaypoll") == "500", "K10: awaypoll=500", tok(m, "awaypoll"))
    ck(tok(m, "suppressed") == "0" and tok(m, "eglw") == "0",
       "K10: no suppression, no GPU drain")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: the sampler task is created only for an AWAY card, costs ONE load per "
          "sample and nothing else, latches the press EDGE, opens the menu from a press the swap "
          "never saw (and stays dead with KEYPOLL=0, which is the card's symptom), makes keys= "
          "grow in the pass state, fakes no suppression, keeps the tap/hold semantics and leaves "
          "the file system alone." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
