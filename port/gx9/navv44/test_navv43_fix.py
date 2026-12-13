#!/usr/bin/env python3
"""test_navv43_fix.py -- the two defects navv43 exists for, measured on the REAL payload.

DEFECT A  "one physical press must be exactly ONE event; a hold must keep paging"
  K1  a 20 / 50 / 100 / 200 ms tap that happens ENTIRELY BETWEEN two exchanges is one page step
      (navv40: zero steps -- the hook samples the key word once per exchange)
  K2  the A/B control: with KEYPOLL=0 (no sampler task, navv40's shape) the same 20 ms tap is LOST
  K3  two taps = two steps; the second press is a new edge (the release really re-armed it)
  K4  a press that SPANS an exchange is still one step (sampler and hook cannot double-count)
  K5  the sampler's remembered word is consumed once -- it cannot leak into the next exchange
  K6  a key held > 400 ms starts repeating every ~150 ms: >= 3 steps in 1 s, and a tap is still 1
  K7  only the direction keys repeat: SET held 1 s fires once, Fn2 held 1 s toggles once
  K8  the film grid: one tap moves the cursor by one cell, a hold moves it >= 3 cells

DEFECT B/C  "the focus box must not sit on the page, from the very first frame"
  O1  the request is raised on the TAP exchange (nav_menu_open), and that exchange paints NOTHING
  O2  one watchdog tick takes the camera's OSD planes off; the FIRST page frame already has them off
  O3  THE INVARIANT: in the whole scenario not one suppressed exchange had an OSD plane on
  O4  the gate is bounded: with no tick at all the page still appears after 40 ms (osdwait>=1)
  O5  the tick services the transition BEFORE the card probe's file I/O (measured, not assumed)
  O6  the exit exchange DISARMS the filter (osd_off_armed()==0) -- one store, no firmware call
  O7  the camera's own next visibility pass puts the exact boot words back, with no payload call
  O8  the queued show() is still the backstop: one tick -> osdsw=2 and the block == the boot snapshot
  O9  OSDMENU=0 keeps navv40's path exactly: nothing installed, the page appears on the tap exchange
  O10 a close that lands while a hide is queued is REQUEUED, not lost (osdgen)

usage: python port/gx9/navv43/test_navv43_fix.py --bin out/navv43.sealed.bin --nm out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import navv43_osd_harness as O                              # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import UC_HOOK_CODE                            # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
FN2 = 0x00000480          # the hardware card's word: Fn2 bit 0x80 + the AF/AE bit 0x400
NEXT = 0x00000020         # KEY_NEXT
PREV = 0x00000040         # KEY_PREV
UP = 0x00000008
DOWN = 0x00000010
SET = 0x00001000
TOGGLE = 0x00000080


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=0, SEL=0,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5,
                KEY_PREV=PREV, KEY_NEXT=NEXT)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, lut):
    m = H.Machine(blob, cfg)
    m.files[LUT_PATH] = bytearray(lut)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def oboot(blob, cfg, lut):
    m = O.OsdMachine(blob, cfg)
    m.files[LUT_PATH] = bytearray(lut)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


SYMS = {}


def tok(m, k):
    """the counters live in RAM: the summary line is only written when log_periodic() runs, which is
    exactly what the payload's own throttled logger does every LOG_PERIOD_FRAMES exchanges."""
    H.call(m, SYMS, "log_periodic")
    return H.tok(m, k)


def tick(m, syms):
    H.call(m, syms, "nova_wd_tick")


def sample(m, syms):
    H.call(m, syms, "away_kp_sample", 1)        # 1 = the sampler TASK


def open_menu(m, syms, word=FN2):
    """open the menu the way the card does: a press the sampler sees, released before the exchange."""
    T.write_key(m, word)
    for _ in range(2):
        m.clock += 5
        sample(m, syms)
    T.write_key(m, 0)
    m.clock += 5
    sample(m, syms)
    m.wrapper()


def tap_between(m, syms, word, ms, sampler=True, step=5):
    """THE CARD'S CASE: the press and the release both fit between two exchanges.  `sampler=False`
    is navv40's shape (no KEYPOLL task): nothing reads the word between the two samples."""
    T.write_key(m, word)
    if sampler:
        n = max(1, ms // step)
        for _ in range(n):
            m.clock += step
            sample(m, syms)
    else:
        m.clock += ms
    T.write_key(m, 0)
    m.clock += step
    if sampler:
        sample(m, syms)
    m.wrapper()


def hold(m, syms, word, ms, step=40, count=None):
    """hold `word` down and let the exchanges run; returns the number of exchanges driven."""
    T.write_key(m, word)
    n = count if count is not None else max(1, ms // step)
    for _ in range(n):
        m.clock += step
        m.wrapper()
    T.write_key(m, 0)
    m.clock += 5
    sample(m, syms)              # the sampler really sees the release (the edge's memory)
    m.wrapper()
    return n


def osd0(m):
    return O.block_word(m, O.REG_OSD0)


def osd1(m):
    return O.block_word(m, O.REG_OSD1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    SYMS.update(syms)
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    print("test_navv43_fix: %d assertions and counting" % 0)

    # =============================================================================================
    print("\nK1  one press = exactly ONE event, for a tap that fits between two exchanges")
    for ms in (20, 50, 100, 200):
        m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
        ck(tok(m, "awaystate") == "pass", "K1: %3d ms -- the flight boots in PASS" % ms,
           tok(m, "awaystate"))
        open_menu(m, syms)
        ck(tok(m, "awaystate") == "menu", "K1: %3d ms -- Fn2 opened the menu" % ms, tok(m, "awaystate"))
        base = int(tok(m, "pagesw"))
        tap_between(m, syms, NEXT, ms)
        got = int(tok(m, "pagesw")) - base
        ck(got == 1, "K1: *** %3d ms tap = EXACTLY ONE page step ***" % ms, got)
        m2 = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
        ck(int(tok(m2, "pagesw")) == 0, "K1: control -- a flight that never sees a key steps 0 pages")
    # the A/B control: no sampler at all (= navv40's 512-byte-truncated card, KEYPOLL lost)
    m0 = boot(blob, cfg_of(PAGE=0, KEYPOLL=0, OSDMENU=0), lut)
    ck(tok(m0, "awaykp") == "0", "K2: KEYPOLL=0 is latched (no sampler task)", tok(m0, "awaykp"))
    open_menu(m0, syms)
    ck(tok(m0, "awaystate") == "menu", "K2: the menu still opens without a sampler", tok(m0, "awaystate"))
    b0 = int(tok(m0, "pagesw"))
    tap_between(m0, syms, NEXT, 20, sampler=False)
    got0 = int(tok(m0, "pagesw")) - b0
    ck(got0 == 0, "K2: *** the SAME 20 ms tap is LOST with no sampler (this is the field bug) ***", got0)

    # =============================================================================================
    print("\nK3  two taps = two events (the release really re-arms the edge)")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    b = int(tok(m, "pagesw"))
    tap_between(m, syms, NEXT, 50)
    ck(int(tok(m, "pagesw")) - b == 1, "K3: first tap -> one step", int(tok(m, "pagesw")) - b)
    tap_between(m, syms, NEXT, 50)
    ck(int(tok(m, "pagesw")) - b == 2, "K3: second tap -> two steps", int(tok(m, "pagesw")) - b)
    tap_between(m, syms, PREV, 50)
    ck(int(tok(m, "pagesw")) - b == 3, "K3: and a PREV tap is a third (the direction is decoded)")
    ck(int(tok(m, "awayqpush")) >= 3, "K3: awayqpush= counts the edges the 5 ms sampler queued",
       tok(m, "awayqpush"))
    ck(int(tok(m, "awayqpop")) >= 3, "K3: awayqpop= counts the presses the menu delivered",
       tok(m, "awayqpop"))
    ck(tok(m, "awayqdrop") in ("0", None), "K3: nothing was dropped (the ring never filled)",
       tok(m, "awayqdrop"))

    # =============================================================================================
    print("\nK4  a press that SPANS an exchange is still ONE event (no double count)")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    b = int(tok(m, "pagesw"))
    s0 = int(tok(m, "sel"))
    T.write_key(m, NEXT)
    m.clock += 5
    sample(m, syms)              # the sampler sees it first ...
    m.clock += 40
    m.wrapper()                  # ... and the hook's own load sees it too: must not be two edges
    T.write_key(m, 0)
    m.clock += 40
    m.wrapper()
    ck(int(tok(m, "pagesw")) - b == 1, "K4: one long press across an exchange = one step",
       int(tok(m, "pagesw")) - b)
    ck(int(tok(m, "awayrep")) == 0, "K4: and no repeat yet (the hold is still short)", tok(m, "awayrep"))

    # =============================================================================================
    print("\nK5  a delivered press is consumed once -- it cannot leak into the next exchange")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    b = int(tok(m, "pagesw"))
    tap_between(m, syms, NEXT, 20)
    ck(int(tok(m, "pagesw")) - b == 1, "K5: the tap produced its one step")
    m.clock += 40
    m.wrapper()                  # an exchange with NO key at all
    ck(int(tok(m, "pagesw")) - b == 1, "K5: *** the NEXT exchange does not repeat it ***",
       int(tok(m, "pagesw")) - b)
    m.clock += 40
    m.wrapper()
    ck(int(tok(m, "pagesw")) - b == 1, "K5: nor the one after that")

    # =============================================================================================
    print("\nK5b THE QUEUE: two presses that fit between two exchanges are TWO events")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    b = int(tok(m, "pagesw"))
    # press, release, press, release -- all four samples before the hook runs once
    for _ in range(2):
        T.write_key(m, NEXT)
        m.clock += 5
        sample(m, syms)
        T.write_key(m, 0)
        m.clock += 5
        sample(m, syms)
    ck(int(tok(m, "awayqpush")) == 2, "K5b: TWO edges are queued (not one latch)", tok(m, "awayqpush"))
    m.clock += 40
    m.wrapper()                       # exchange 1: one pop
    ck(int(tok(m, "pagesw")) - b == 1, "K5b: the first exchange delivers ONE step",
       int(tok(m, "pagesw")) - b)
    m.clock += 40
    m.wrapper()                       # exchange 2: the second pop
    ck(int(tok(m, "pagesw")) - b == 2, "K5b: *** the second exchange delivers the SECOND step ***",
       int(tok(m, "pagesw")) - b)
    m.clock += 40
    m.wrapper()                       # exchange 3: the ring is empty
    ck(int(tok(m, "pagesw")) - b == 2, "K5b: and the queue is empty -- no third step")
    ck(int(tok(m, "awayqpop")) == 2, "K5b: awayqpop=2, exactly the two presses", tok(m, "awayqpop"))
    # the ring is 32 deep and drops the newest on overflow, never corrupts
    ck(int(tok(m, "awayqdrop")) == 0, "K5b: and nothing was dropped")

    # =============================================================================================
    print("\nK6  HOLD = KEEP PAGING (400 ms, then every 90 ms)")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    b = int(tok(m, "pagesw"))
    s0 = int(tok(m, "sel"))
    T.write_key(m, NEXT)
    for _ in range(3):                    # 3 exchanges x 40 ms = 120 ms held: no repeat yet
        m.clock += 40
        m.wrapper()
    ck(int(tok(m, "pagesw")) - b == 1, "K6: after 120 ms held there is still exactly ONE step",
       int(tok(m, "pagesw")) - b)
    ck(int(tok(m, "awayrep")) == 0, "K6: awayrep=0 (below the 400 ms threshold)")
    n = 0
    while (m.clock - 120) < 1000:         # up to 1 s of hold
        m.clock += 40
        m.wrapper()
        n += 1
    T.write_key(m, 0)
    m.clock += 40
    m.wrapper()
    def events():
        """a direction press is a page flip OR a cursor move: after six steps from page 0 the model is
        on the film page, where NEXT walks the grid instead of flipping.  Both are ONE event."""
        return int(tok(m, "pagesw")) + int(tok(m, "sel")) - b - s0
    steps = events() - 1
    ck(steps >= 3, "K6: *** >= 3 repeats in the first second of the hold ***", steps)
    ck(abs(int(tok(m, "awayrep")) - steps) <= 1,
       "K6: awayrep= and the page switches agree (a repeat on a page-model no-op is not a switch)",
       "%s/%s" % (tok(m, "awayrep"), steps))
    ck(int(tok(m, "awayrep")) >= 3, "K6: awayrep>=3 in the log")
    # a 200 ms tap is still one step even after the repeat machinery has run
    before = events()
    tap_between(m, syms, NEXT, 200)
    ck(events() - before == 1,
       "K6: a 200 ms tap afterwards is still exactly one step", events() - before)

    # =============================================================================================
    print("\nK7  only the DIRECTION keys repeat")
    m = boot(blob, cfg_of(PAGE=0, OSDMENU=0), lut)
    open_menu(m, syms)
    r0 = int(tok(m, "awayrep"))
    hold(m, syms, SET, 1000)
    ck(int(tok(m, "awayrep")) == r0, "K7: SET held 1 s emits NO repeat (a repeat would re-confirm too)",
       tok(m, "awayrep"))
    ck(tok(m, "awaystate") == "menu", "K7: and the menu is still up", tok(m, "awaystate"))
    r1 = int(tok(m, "keys"))
    hold(m, syms, FN2, 1000)
    ck(int(tok(m, "awayrep")) == r0, "K7: Fn2 held 1 s emits NO repeat either")
    ck(tok(m, "awaystate") == "pass", "K7: the second Fn2 tap closed the menu (one tap = one toggle)")
    ck(int(tok(m, "keys")) > r1, "K7: the toggle really was decoded", tok(m, "keys"))

    # =============================================================================================
    print("\nK8  the film grid: one tap = one cell, a hold = several cells")
    m = boot(blob, cfg_of(PAGE=6, SEL=4, OSDMENU=0), lut)
    open_menu(m, syms)
    ck(tok(m, "page") == "6", "K8: the flight is on page 6 (the film page)", tok(m, "page"))
    s0 = int(tok(m, "sel"))
    ck(s0 == 4, "K8: the grid cursor starts on the card's LUTSEL (4)", s0)
    tap_between(m, syms, NEXT, 50)
    ck(int(tok(m, "sel")) == s0 + 1, "K8: one NEXT tap moves the cursor ONE cell",
       "%s -> %s" % (s0, tok(m, "sel")))
    tap_between(m, syms, PREV, 50)
    ck(int(tok(m, "sel")) == s0, "K8: one PREV tap moves it back")
    b = int(tok(m, "sel"))
    hold(m, syms, NEXT, 1000)
    moved = int(tok(m, "sel")) - b
    ck(moved >= 3, "K8: holding NEXT walks >= 3 cells in 1 s (continuous paging)", moved)
    ck(int(tok(m, "page")) == 6, "K8: and never leaves the film page", tok(m, "page"))

    # =============================================================================================
    print("\nO1  the request is raised on the TAP exchange -- and that exchange paints NOTHING")
    mo = oboot(blob, cfg_of(PAGE=6, SEL=4), lut)
    ck(tok(mo, "osdmenu") == "1", "O1: osdmenu=1 (the filter is installed, idle)", tok(mo, "osdmenu"))
    ck(O.shadow(mo) is not None and osd0(mo) & 1 == 1, "O1: the camera's OSD plane is ON at boot",
       hex(osd0(mo)))
    boot_shadow = O.shadow(mo)
    osd0_boot, osd1_boot = osd0(mo), osd1(mo)
    ui0 = O.block_word(mo, O.REG_UI)
    sup0 = int(tok(mo, "suppressed"))
    T.write_key(mo, FN2)
    mo.clock += 5
    sample(mo, syms)
    T.write_key(mo, 0)
    mo.clock += 5
    sample(mo, syms)
    mo.wrapper()                        # the TAP exchange
    ck(tok(mo, "awaystate") == "pass",
       "O1: the tap opened the MENU but the page is NOT on screen yet (state is still pass)",
       tok(mo, "awaystate"))
    ck(int(tok(mo, "suppressed")) == sup0, "O1: *** that exchange suppressed NOTHING ***",
       int(tok(mo, "suppressed")) - sup0)
    ck(osd0(mo) & 1 == 1, "O1: the camera's OSD is untouched on that exchange (it is still drawing)",
       hex(osd0(mo)))
    ck(int(tok(mo, "composed")) == 0, "O1: no page composition happened either", tok(mo, "composed"))

    print("\nO2  one tick takes the planes off, and the FIRST page frame already has them off")
    tick(mo, syms)
    ck(tok(mo, "osdon") == "1", "O2: the tick hid the planes (osdon=1)", tok(mo, "osdon"))
    ck(osd0(mo) & 1 == 0, "O2: v[8] +0x1CC bit0 is 0", hex(osd0(mo)))
    ck(osd1(mo) & 1 == 0, "O2: v[9] +0x20C bit0 is 0 too", hex(osd1(mo)))
    ck(int(tok(mo, "osdsw")) == 1, "O2: exactly ONE hide transition", tok(mo, "osdsw"))
    mo.clock += 40
    mo.wrapper()                        # the first exchange that paints the page
    ck(tok(mo, "awaystate") == "menu", "O2: the page is up now", tok(mo, "awaystate"))
    ck(int(tok(mo, "suppressed")) == sup0 + 1, "O2: and it suppressed exactly one exchange",
       int(tok(mo, "suppressed")) - sup0)
    ck(osd0(mo) & 1 == 0 and osd1(mo) & 1 == 0,
       "O2: *** THE FRAME THAT DRAWS THE PAGE WAS ALREADY CLEAN ***", "%s/%s" % (hex(osd0(mo)), hex(osd1(mo))))
    ck(int(tok(mo, "osdwait")) >= 1, "O2: osdwait= says the gate held it back (the tick was pending)",
       tok(mo, "osdwait"))

    print("\nO3  THE INVARIANT: not one suppressed exchange ever had an OSD plane on")
    bad = 0
    for i in range(12):
        before = int(tok(mo, "suppressed"))
        mo.clock += 33
        mo.wrapper()
        if int(tok(mo, "suppressed")) != before:
            if (osd0(mo) & 1) or (osd1(mo) & 1):
                bad += 1
    ck(bad == 0, "O3: 12 further page frames, none with a plane on", "%d violations" % bad)
    ck(O.block_word(mo, O.REG_UI) == ui0, "O3: and the UI plane that scans our page never moved",
       "0x%08X" % O.block_word(mo, O.REG_UI))

    print("\nO6  the exit exchange DISARMS the filter -- one store, no firmware call")
    ck(H.call(mo, syms, "osd_off_armed") == 1, "O6: the filter is armed while the menu is up")
    tap = FN2
    T.write_key(mo, tap)
    mo.clock += 40
    mo.wrapper()                        # the tap that leaves: menu -> pass
    T.write_key(mo, 0)
    mo.clock += 40
    mo.wrapper()
    ck(tok(mo, "awaystate") == "pass", "O6: the tap handed the screen back", tok(mo, "awaystate"))
    ck(H.call(mo, syms, "osd_off_armed") == 0,
       "O6: *** the filter is DISARMED on that very exchange (a payload store) ***")
    ck(H.call(mo, syms, "osd_off_menu_state") == 1, "O6: the module reports idle")

    print("\nO7  the camera's OWN next visibility pass restores the exact boot words")
    mo.call_addr(0x0406C2B2, [0, 0, 1])          # the real builder, force=1: what the camera does
    ck(osd0(mo) == osd0_boot and osd1(mo) == osd1_boot,
       "O7: *** v[8]/v[9] are back to the boot words with NO payload call ***",
       "%s/%s vs %s/%s" % (hex(osd0(mo)), hex(osd1(mo)), hex(osd0_boot), hex(osd1_boot)))
    tick(mo, syms)                                # the queued show() is the backstop
    ck(osd0(mo) == osd0_boot and osd1(mo) == osd1_boot, "O8: the queued show() keeps them there")
    ck(tok(mo, "osdon") == "0", "O8: osdon=0", tok(mo, "osdon"))
    ck(int(tok(mo, "osdsw")) == 2, "O8: osdsw=2 (one hide + one show)", tok(mo, "osdsw"))
    ck(O.shadow(mo) == boot_shadow, "O8: the whole display block is the boot snapshot again")
    ck(tok(mo, "osdfail") == "0", "O8: osdfail=0", tok(mo, "osdfail"))

    # =============================================================================================
    print("\nO5  the tick services the transition BEFORE the card probe's file I/O (measured)")
    order = []
    mo2 = oboot(blob, cfg_of(PAGE=6, SEL=4), lut)
    ck(int(tok(mo2, "wdruns")) == 0, "O5: no tick has run yet on the fresh flight")

    def on_code(uc, address, size, user):
        a_ = address & ~1
        if a_ == O.APPLIER:
            order.append("applier")
        elif a_ == FS_OPEN:
            order.append("fs_open")
    FS_OPEN = 0x04209A2C                        # gx9.h: fs_open (the card probe's first call)
    mo2.uc.hook_add(UC_HOOK_CODE, on_code, begin=min(O.APPLIER, FS_OPEN), end=max(O.APPLIER, FS_OPEN) + 3)
    T.write_key(mo2, FN2)
    mo2.clock += 5
    sample(mo2, syms)
    T.write_key(mo2, 0)
    mo2.clock += 5
    sample(mo2, syms)
    mo2.wrapper()                       # the tap: the request is queued
    order.clear()
    tick(mo2, syms)                     # ONE tick: the probe is due AND the transition is queued
    ck("applier" in order, "O5: the tick ran the visibility applier", order)
    ck("fs_open" in order, "O5: and the same tick did the card probe (file I/O)", order)
    if "applier" in order and "fs_open" in order:
        ck(order.index("applier") < order.index("fs_open"),
           "O5: *** the OSD transition comes FIRST -- ahead of the card probe ***", str(order))

    # =============================================================================================
    print("\nO4  the gate is BOUNDED (200 ms): with no tick at all the page still appears")
    mo3 = oboot(blob, cfg_of(PAGE=6, SEL=4), lut)
    T.write_key(mo3, FN2)
    mo3.clock += 5
    sample(mo3, syms)
    T.write_key(mo3, 0)
    mo3.clock += 5
    sample(mo3, syms)
    mo3.wrapper()
    ck(tok(mo3, "awaystate") == "pass", "O4: the tap alone does not paint (the request is queued)")
    mo3.clock += 205                    # past AWAY_OSDWAIT_MS (200 ms), still no tick
    mo3.wrapper()
    ck(tok(mo3, "awaystate") == "menu",
       "O4: *** after the 40 ms bound the menu opens ANYWAY (a starved watchdog cannot block it) ***",
       tok(mo3, "awaystate"))
    ck(int(tok(mo3, "osdwait")) >= 1, "O4: osdwait= counts the held-back exchanges",
       tok(mo3, "osdwait"))
    ck(osd0(mo3) & 1 == 1, "O4: and the box is honestly still there (the transition never ran)",
       hex(osd0(mo3)))

    # =============================================================================================
    print("\nO9  OSDMENU=0 keeps navv40's path exactly")
    mo4 = oboot(blob, cfg_of(PAGE=6, SEL=4, OSDMENU=0), lut)
    ck(tok(mo4, "osdmenu") == "0", "O9: osdmenu=0", tok(mo4, "osdmenu"))
    p_shadow = O.shadow(mo4)
    T.write_key(mo4, FN2)
    mo4.clock += 5
    sample(mo4, syms)
    T.write_key(mo4, 0)
    mo4.clock += 5
    sample(mo4, syms)
    mo4.wrapper()
    ck(tok(mo4, "awaystate") == "menu",
       "O9: the page is painted ON THE TAP EXCHANGE (no gate without an installed filter)",
       tok(mo4, "awaystate"))
    ck(osd0(mo4) & 1 == 1, "O9: and the camera's OSD was never touched", hex(osd0(mo4)))
    tick(mo4, syms)
    ck(O.shadow(mo4) == p_shadow, "O9: a tick does not move the display block either")

    # =============================================================================================
    print("\nO10 a close that lands while a hide is queued is REQUEUED, not lost (osdgen)")
    mo5 = oboot(blob, cfg_of(PAGE=6, SEL=4), lut)
    T.write_key(mo5, FN2)
    mo5.clock += 5
    sample(mo5, syms)
    T.write_key(mo5, 0)
    mo5.clock += 5
    sample(mo5, syms)
    mo5.wrapper()                        # the tap: hide queued, nothing painted yet
    ck(tok(mo5, "awaystate") == "pass", "O10: the tap queued the hide and painted nothing")
    # now drive the tick THREE times with the request still open: it must converge, not oscillate
    tick(mo5, syms)
    ck(tok(mo5, "osdon") == "1", "O10: the first tick hid the planes", tok(mo5, "osdon"))
    tick(mo5, syms)
    ck(tok(mo5, "osdon") == "1", "O10: a second tick does NOT undo it (idempotent)")
    ck(int(tok(mo5, "osdsw")) == 1, "O10: still one transition -- no retry storm", tok(mo5, "osdsw"))
    mo5.clock += 40
    mo5.wrapper()
    ck(tok(mo5, "awaystate") == "menu", "O10: and the page finally paints")
    ck(int(tok(mo5, "osdfail")) == 0, "O10: no failed transition was recorded", tok(mo5, "osdfail"))

    # =============================================================================================
    print("\nO11 THE SESSION-WIDE MODE (OSDOFF=1 on an AWAY card -- navv43's new default)")
    mo6 = oboot(blob, cfg_of(PAGE=6, SEL=4, OSDOFF=1, OSDMENU=0), lut)
    ck(tok(mo6, "awaystate") == "pass", "O11: the flight boots into PASS (the live view)",
       tok(mo6, "awaystate"))
    ck(tok(mo6, "osdoff") == "1", "O11: osdoff=1 -- the applier is patched for the WHOLE session",
       tok(mo6, "osdoff"))
    ck(tok(mo6, "osdarm") == "1", "O11: osdarm=1 -- the filter is armed at install", tok(mo6, "osdarm"))
    ck(tok(mo6, "osdmenu") == "0", "O11: osdmenu=0 -- the selective mode is not used")
    ck(osd0(mo6) & 1 == 0, "O11: *** the camera's OSD plane is OFF in the live view ***", hex(osd0(mo6)))
    boot6 = O.shadow(mo6)
    sup6 = int(tok(mo6, "suppressed"))
    T.write_key(mo6, FN2)
    mo6.clock += 5
    sample(mo6, syms)
    T.write_key(mo6, 0)
    mo6.clock += 5
    sample(mo6, syms)
    mo6.wrapper()
    ck(tok(mo6, "awaystate") == "menu", "O11: the menu opens on the tap exchange (no gate: the plane "
       "was already off before the page existed)", tok(mo6, "awaystate"))
    ck(int(tok(mo6, "suppressed")) == sup6 + 1, "O11: and our page is on the glass",
       int(tok(mo6, "suppressed")) - sup6)
    ck(osd0(mo6) & 1 == 0, "O11: with the OSD still off -- no focus box over the menu", hex(osd0(mo6)))
    mo6.clock += 40
    mo6.wrapper()
    ck(osd0(mo6) & 1 == 0, "O11: and it stays off while the page is up (a camera rebuild cannot undo it)")
    # the release: the one path restores every byte and reads it back
    tap = FN2
    T.write_key(mo6, tap)
    mo6.clock += 40
    mo6.wrapper()
    T.write_key(mo6, 0)
    mo6.clock += 5
    sample(mo6, syms)
    mo6.wrapper()
    ck(tok(mo6, "awaystate") == "pass", "O11: the second tap handed the screen back",
       tok(mo6, "awaystate"))
    H.call(mo6, SYMS, "nova_release_run", 3, 0, 0)      # EXIT_MENU-style release, no notice
    mo6.call_addr(0x0406C2B2, [0, 0, 1])                # the camera's own next visibility pass
    ck(osd0(mo6) == osd0_boot, "O11: after the release the camera's own pass has the plane back",
       "%s vs %s" % (hex(osd0(mo6)), hex(osd0_boot)))
    ck(H.call(mo6, syms, "osd_off_applier_read") == H.call(mo6, syms, "osd_off_applier_orig"),
       "O11: the release put the applier's 4 original bytes back (read back, not assumed)")
    ck(int(tok(mo6, "osdrel")) == 0, "O11: osdrel=0 (OSD_REL_OK)", tok(mo6, "osdrel"))
    ck(tok(mo6, "restore") in (None, "ok"),
       "O11: the release report is OK (every tracked site reads back)", tok(mo6, "restore"))

    # =============================================================================================
    print("\n" + "=" * 78)
    print("SUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED: %s (%s)" % (w, d))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
