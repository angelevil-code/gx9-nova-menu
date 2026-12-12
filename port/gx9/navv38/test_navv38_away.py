#!/usr/bin/env python3
"""test_navv38_away.py -- the AWAY suite of navv38: the Fn2 rebuild, the LUT kept alive, the exit.

WHAT THIS PROVES (README 1, reports/navv38-2026-12-12.md 3)
  A1  an AWAY card boots into PASS: nothing composed, nothing suppressed, the LUT armed once
  A1b both known LUT sections carry flags=0x07 / value=0 / mode=7 / our signature / the 729 nodes
  A2  forty exchanges really happen (apass=40, asupp=0, egl+40, submit+40, the record's index
      ADVANCES, the render path is never entered, not one audited store in the framebuffer)
  A3  the two apply branches are still patched and the relay is never entered in PASS
  A4  firing the REAL apply sites in PASS still runs the relay and rewrites the section (the LUT
      keeps working while the frames pass through) -- at BOTH measured return addresses
  A5  ONE press sample opens the menu (the navv38 fix: the action is on the PRESS edge; navv28
      needed the release sample as well and acted only on it)
  A5b a release with no press, and a key that never went high, do NOTHING
  A6  a tap in the MENU hands the screen back: a state latch, the LUT sites and the section
      untouched, and the next exchanges happen for real again
  A7  holding Fn2 for 2 s in PASS releases through the ONE path WITH navv22's notice: the notice is
      painted, held EXIT_HOLD_MS, then the funnel + both LUT sites are restored and the log says
      HOOKED-THEN-RELEASED
  A7b the same hold from the MENU
  A8  THE ROOT-CAUSE REGRESSION: with the scanned buffer holding a LIVE-FRAME-shaped image (alpha
      byte NOT 0x00/0xFF), navv28's pixel heuristic refuses it -- navv38 records the verdict in
      awaypix= and opens the menu anyway
  A9  the bit test, not a word compare: AF/AE (0x400) alone never toggles even though
      KEY_BACK=0x480 makes `press & key_back` true
  A10 a key held at INSTALL is not an event; its release arms the detector and the next press works
  A11 AWAYDB= is a real debounce (0 = the first sample decides, 1 = two agreeing samples)
  A12 AWAYBOTH=1 composes BOTH scan-out buffers (audited stores land in both), 0 only the front
  A13 AWAYLOG=1 makes the PASS branch rewrite the summary on its own (navv28 wrote nothing here);
      AWAYLOG=0 keeps navv28's silence
  A14 the beacon: a state change makes the WATCHDOG write a:\\NAVAWAY.LOG; AWAYLOG=0 writes nothing
  A15 the Exit NOVA row still releases from the AWAY menu (EXIT_MENU, notice, one release path)
  A16 a tap never releases the payload and never restores a site
  A17 the counter bookkeeping is closed (frames == apass + asupp) and awaysw= counts the switches
  A18 the LUT strength is editable from the AWAY menu (Looks row 2) and the section follows it
  A19 after the menu closes the LUT relay still writes the section (the hook is alive)
  A20 UNINSTALL=1 still wins on an AWAY card
  A21 AWAY=1 without a card table writes no section (awaylut=0, lutcardwhy)
  A22 the OSD plane is deliberately untouched (osdskip=1) while the LUT is armed
  A23 a pass flight after a full menu cycle is plain pass-through again

usage: python port/gx9/navv38/test_navv38_away.py --bin out/navv38.sealed.bin \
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
from unicorn import UC_HOOK_CODE                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP)               # noqa: E402

PASSES, FAILS = [], []


def sig_is_ours(sig: bytes) -> bool:
    """the firmware's compare rule (0x0423C628): byte 3 is IGNORED, the fields are low24, u16@4,
    u16@6.  navv38's low 24 bits carry the per-flight nonce, so the fixed navv34 spelling
    "NVILTX3L" is gone by design -- what must survive is the identity the gate compares."""
    return (len(sig) == 8 and sig[3] == ord("L")
            and (sig[4] | (sig[5] << 8)) & 0xFF00 == 0x5800
            and sig[6] == 0x33 and sig[7] == 0x4C)
LUT_PATH = b"a:\\NOVALUT.BIN"
BCN_PATH = b"a:\\NAVAWAY.LOG"
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
LUT_STUB = 0x03E9F0EC
LUT_APPLY = 0x0403E990
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
SIG_OFF = 0xB70
NODES = 729
PACKED_U16 = NODES * 2
FB_WIN = (0x09A00000, 0x0A200000)
BUS_BIT = 0x10000000
EXIT_ROW_PAGE, EXIT_ROW_SEL = 8, 3       # REAL=0: the last page is 8, its last row is Exit NOVA


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def hw_cfg(**kw):
    """the hardware cards' key masks: KEY_BACK=0x480 already CONTAINS the AF/AE bit (0x400)."""
    return cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, files=None, key=0, snap=False):
    """one flight.  snap=True returns the framebuffer as it was BEFORE entry() ran."""
    m = H.Machine(blob, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, key)
    m.start_audit()
    fb = m.fb_after() if snap else None
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return (m, fb) if snap else m


def tok(m, k):
    return H.tok(m, k)


def live(m, syms):
    """rewrite the log with when=periodic (no latch) so the tokens are the LIVE counters."""
    H.call(m, syms, "log_periodic")
    return m


def sec(m, img):
    return bytes(m.uc.mem_read(img + SEC_OFF, 0xB78))


def sec_fields(m, img):
    raw = sec(m, img)
    return {"flags": raw[4],
            "value": struct.unpack_from("<H", raw, 6)[0],
            "mode": struct.unpack_from("<I", raw, 8)[0],
            "sig": raw[SIG_OFF:SIG_OFF + 8],
            "nodes": struct.unpack_from("<%dH" % PACKED_U16, raw, 0x0C)}


def table(m, syms, sel=1):
    addr = syms["g_lut3d_pack"] + sel * PACKED_U16 * 2
    return struct.unpack("<%dH" % PACKED_U16, bytes(m.uc.mem_read(addr, PACKED_U16 * 2)))


def fire(m, site, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(site | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def count_calls(m, syms, names=("compose", "compose_band", "g_band", "g_present")):
    hits = {}
    uc = m.uc
    for name in names:
        if name not in syms:
            continue
        hits[name] = 0
        addr = syms[name]

        def cb(uc_, address, size, user, _n=name):
            hits[_n] += 1

        uc.hook_add(UC_HOOK_CODE, cb, begin=addr, end=addr + 3)
    return hits


def fb_writes(m):
    return [w for w in (m.audit or []) if FB_WIN[0] <= w[0] < FB_WIN[1]]


def rec_pair(m):
    rec = int(tok(m, "rec"), 16)
    idx = m.u16(rec + 0x0E)
    a = m.u32(rec + 0x10) & ~BUS_BIT
    b = m.u32(rec + 0x14) & ~BUS_BIT
    front = a if idx == 1 else b
    back = b if idx == 1 else a
    return rec, idx, a, b, front, back, m.u16(rec + 0x0C)


def paint_live_frame(m, base, stride):
    """a scan-out buffer shaped like a CAMERA FRAME: alpha in the high byte, image data in the low
    byte, so the install-time heuristic (alpha == 0x00/0xFF at 90 % of its samples) refuses it."""
    n = (stride // 4) * 720
    buf = bytearray(4 * n)
    for i in range(n):
        struct.pack_into("<I", buf, 4 * i, 0xFF000000 | ((i * 2654435761) & 0x00FFFFFF))
    m.uc.mem_write(base, bytes(buf))


def tap(m, word=0x480):
    """the operator's tap: one exchange with the key down, one with it up."""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv38.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is present (2948 B)", len(lutbin))

    # =====================================================================================
    print("\nA1 AWAY=1 LUTHOOK=1 LUTSTR=4 boots into PASS, paints NOTHING, arms the LUT")
    m, fb0 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin}, snap=True)
    lg = m.logtext()
    ck(tok(m, "verdict") == "HOOKED", "A1: verdict=HOOKED", tok(m, "verdict"))
    ck(tok(m, "away") == "1" and tok(m, "awaystate") == "pass",
       "A1: away=1 awaystate=pass", tok(m, "awaystate"))
    ck(tok(m, "awaykey") == "0x00000080",
       "A1: the toggle mask is the narrow derived 0x80, not the card's 0x480", tok(m, "awaykey"))
    ck(tok(m, "awaysw") == "0" and tok(m, "awayent") == "0" and tok(m, "awayex") == "0",
       "A1: no switch happened yet")
    ck(tok(m, "awaytap") == "0" and tok(m, "awayseen") == "0",
       "A1: the detector has seen nothing")
    ck(tok(m, "awaylut") == "1" and tok(m, "awaylutw") == "0",
       "A1: the engine was armed ONCE at install (awaylut=1 LUT_OK)",
       "%s/%s" % (tok(m, "awaylut"), tok(m, "awaylutw")))
    ck(tok(m, "luthook") == "1" and tok(m, "lutst") == "1", "A1: the LUT hook is installed")
    ck(tok(m, "composed") == "0" and tok(m, "suppressed") == "0" and tok(m, "eglw") == "0",
       "A1: nothing composed / suppressed / drained at install")
    ck(tok(m, "awaydb") == "0" and tok(m, "awayboth") == "1" and tok(m, "awaylog") == "1",
       "A1: the three navv38 keys are at their defaults (0/1/1)",
       "%s/%s/%s" % (tok(m, "awaydb"), tok(m, "awayboth"), tok(m, "awaylog")))
    ck(m.fb_after() == fb0, "A1: the framebuffer pair is byte-identical to the pre-boot frame")
    ck("ERROR" not in lg and "FAIL" not in lg, "A1: the install log carries no failure token")

    print("\nA1b both known LUT sections carry the card table")
    for img, kind in ((LUT_IMG0, "kind0/slot0"), (LUT_IMG1, "kind1/slot0")):
        f = sec_fields(m, img)
        ck(f["flags"] == 0x07, "A1b: %s flags=0x07" % kind, hex(f["flags"]))
        ck(f["value"] == 0, "A1b: %s value=0" % kind, f["value"])
        ck(f["mode"] == 7, "A1b: %s mode=7" % kind, f["mode"])
        ck(sig_is_ours(f["sig"]), "A1b: %s carries our signature (nonce in low 24 bits)" % kind,
           f["sig"].hex())
        ck(list(f["nodes"]) == list(table(m, syms, 1)),
           "A1b: %s holds the card's 729 nodes" % kind)

    # =====================================================================================
    print("\nA2 forty exchanges in PASS: every one really happens")
    hits = count_calls(m, syms)
    rec = int(tok(m, "rec"), 16)
    idx0 = m.u16(rec + 0x0E)
    egl0, sub0 = m.egl, m.submit
    for _ in range(40):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "apass") == "40", "A2: apass=40", tok(m, "apass"))
    ck(tok(m, "asupp") == "0", "A2: asupp=0 (the pass state suppresses NOTHING)")
    ck(tok(m, "suppressed") == "0" and tok(m, "eglw") == "0",
       "A2: suppressed=0 eglw=0 (no index rewrite, no GPU drain)")
    ck(m.egl - egl0 == 40 and m.submit - sub0 == 40,
       "A2: eglSwapBuffers + the driver submit fired 40 times", "egl+%d sub+%d"
       % (m.egl - egl0, m.submit - sub0))
    ck(m.u16(rec + 0x0E) != idx0, "A2: the record's index ADVANCED (the firmware really swapped)",
       "%d->%d" % (idx0, m.u16(rec + 0x0E)))
    ck(all(v == 0 for v in hits.values()),
       "A2: the render path ran 0 times", str(hits))
    ck(not fb_writes(m), "A2: not one audited store inside the framebuffer window")
    ck(m.fb_after() == fb0, "A2: the framebuffer window is still byte-identical")

    # =====================================================================================
    print("\nA3/A4 the LUT hook is STILL THERE while the frames pass through")
    ck(m.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "A3: both apply branches hold our patch")
    ck(tok(m, "lutf") in ("0", None), "A3: no apply fired yet", tok(m, "lutf"))
    m.uc.mem_write(LUT_APPLY, b"\x70\x47")
    pc = fire(m, LUT_SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "A4: the real site returns to the BL continuation 0x0403F322", hex(pc))
    ck(H.call(m, syms, "lut3d_relay_frames") == 1,
       "A4: the relay was entered although no exchange was suppressed")
    ck(H.call(m, syms, "lut3d_relay_writes") == 1, "A4: and it wrote the section")
    f = sec_fields(m, LUT_IMG1)
    ck(f["flags"] == 0x07 and f["mode"] == 7 and sig_is_ours(f["sig"]),
       "A4: the section is still ours after the fire")
    ck(list(f["nodes"]) == list(table(m, syms, 1)), "A4: with the card's 729 nodes")
    pc = fire(m, LUT_SITE_B, LUT_IMG1 + SEC_OFF, 0x0403E07A)
    ck(pc == 0x0403E07A, "A4: the fixed-image branch returns to 0x0403E07A", hex(pc))
    ck(H.call(m, syms, "lut3d_relay_frames") == 2, "A4: the second branch reached the relay too")

    # =====================================================================================
    print("\nA5 THE FIX: ONE press sample opens the menu (navv28 needed the release as well)")
    m2 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    fb_menu0 = m2.fb_after()
    T.write_key(m2, 0x480)
    m2.wrapper()                                   # the PRESS sample -- nothing else
    live(m2, syms)
    ck(tok(m2, "awaystate") == "menu",
       "A5: after ONE press sample the state is menu", tok(m2, "awaystate"))
    ck(tok(m2, "awaytap") == "1" and tok(m2, "awayseen") == "1",
       "A5: awaytap=1 awayseen=1 (the press edge was the event)",
       "%s/%s" % (tok(m2, "awaytap"), tok(m2, "awayseen")))
    ck(tok(m2, "awayent") == "1" and tok(m2, "awaysw") == "1",
       "A5: awayent=1 awaysw=1 (the screen changed hands)")
    ck(tok(m2, "suppressed") == "1", "A5: the entry exchange is the one the menu holds")
    ck(tok(m2, "composed") == "1", "A5: exactly one composition happened")
    ck(m2.fb_after() != fb_menu0, "A5: the framebuffer is ours now (the page is on screen)")
    ck(fb_writes(m2), "A5: the composition really wrote the framebuffer", len(fb_writes(m2)))
    ck(tok(m2, "released") is None and m2.u32(H.FUNNEL) != H.FUNNEL_ORIG,
       "A5: and the payload is NOT released by the first press")
    T.write_key(m2, 0)
    m2.wrapper()                                   # the release: must not toggle again
    live(m2, syms)
    ck(tok(m2, "awaystate") == "menu" and tok(m2, "awaytap") == "1",
       "A5: the release changes nothing (no second toggle)", tok(m2, "awaystate"))

    print("\nA5b a release with no press, and a key that never goes high, do NOTHING")
    m3 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    for _ in range(5):
        m3.wrapper()
    live(m3, syms)
    ck(tok(m3, "awaystate") == "pass" and tok(m3, "awaytap") == "0",
       "A5b: five pass exchanges with the key idle leave everything alone")
    T.write_key(m3, 0)
    m3.wrapper()
    live(m3, syms)
    ck(tok(m3, "awaytap") == "0" and tok(m3, "awayseen") == "0",
       "A5b: a LOW sample is not an event")
    ck(tok(m3, "awaystate") == "pass", "A5b: still pass")

    # =====================================================================================
    print("\nA6 a tap in the MENU hands the screen back: a latch, the LUT untouched")
    m4 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(m4)
    live(m4, syms)
    ck(tok(m4, "awaystate") == "menu", "A6: the first tap opens the menu")
    site_a, site_b = m4.u32(LUT_SITE_A), m4.u32(LUT_SITE_B)
    nodes0 = tuple(sec_fields(m4, LUT_IMG1)["nodes"])
    tap(m4)
    live(m4, syms)
    ck(tok(m4, "awaystate") == "pass", "A6: the second tap gives the screen back")
    ck(tok(m4, "awaysw") == "2" and tok(m4, "awayex") == "1",
       "A6: awaysw=2 awayex=1", "%s/%s" % (tok(m4, "awaysw"), tok(m4, "awayex")))
    ck(m4.u32(LUT_SITE_A) == site_a and m4.u32(LUT_SITE_B) == site_b,
       "A6: not one LUT site byte changed on the switch")
    ck(m4.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and m4.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "A6: both apply branches are still PATCHED while the menu is up (V4)")
    m4.uc.mem_write(LUT_APPLY, b"\x70\x47")
    lutf0 = H.call(m4, syms, "lut3d_relay_frames")
    pc = fire(m4, LUT_SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "A6: the firmware's push still returns to the same continuation (V4)")
    ck(H.call(m4, syms, "lut3d_relay_frames") == lutf0 + 1,
       "A6: the relay still runs with the menu up, so lutf keeps growing (V4)")
    f = sec_fields(m4, LUT_IMG1)
    ck(f["flags"] == 0x07 and sig_is_ours(f["sig"]),
       "A6: and the section is still ours (V4: the menu is temporary, the LUT is not)")
    ck(tuple(sec_fields(m4, LUT_IMG1)["nodes"]) == nodes0,
       "A6: and the section still holds the same 729 nodes")
    egl0 = m4.egl
    for _ in range(5):
        m4.wrapper()
    live(m4, syms)
    ck(m4.egl == egl0 + 5, "A6: the frames swap for real again (5 real swaps)", m4.egl - egl0)
    ck(int(tok(m4, "frames")) == int(tok(m4, "apass")) + int(tok(m4, "asupp")),
       "A6: frames == apass + asupp", "%s vs %s+%s" % (tok(m4, "frames"), tok(m4, "apass"),
                                                       tok(m4, "asupp")))

    # =====================================================================================
    print("\nA7 hold Fn2 for 2 s in PASS: the ONE release path with navv22's notice")
    m5 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    rr0 = int(tok(m5, "rerenders") or 0)
    T.write_key(m5, 0x480)
    m5.wrapper()                                   # press -> the menu takes the screen
    fb_page = m5.fb_after()
    live(m5, syms)
    ck(tok(m5, "awaystate") == "menu", "A7: the press opened the menu first")
    m5.clock += 2100
    m5.wrapper()                                   # still held -> EXIT_HARD
    live(m5, syms)
    ck(tok(m5, "exit") == "hard", "A7: exit=hard", tok(m5, "exit"))
    ck(tok(m5, "awayfn2") not in (None, "0"), "A7: the press duration was measured (awayfn2=)",
       tok(m5, "awayfn2"))
    ck(tok(m5, "released") == "0",
       "A7: released=0 -- the notice is up, the funnel is still ours", tok(m5, "released"))
    ck(int(tok(m5, "rerenders")) > rr0,
       "A7: the notice is a full composition (rerenders grew)",
       "%s -> %s" % (rr0, tok(m5, "rerenders")))
    ck(m5.fb_after() != fb_page, "A7: the notice really replaced the menu on screen")
    m5.clock += 2100
    m5.wrapper()                                   # the notice deadline -> restore
    ck(tok(m5, "released") == "1", "A7: released=1", tok(m5, "released"))
    ck(tok(m5, "restore") == "ok", "A7: restore=ok", tok(m5, "restore"))
    ck(tok(m5, "verdict") == "HOOKED-THEN-RELEASED", "A7: the log says the flight ended in a release",
       tok(m5, "verdict"))
    ck(m5.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A7: the funnel is back")
    ck(m5.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and m5.u32(LUT_SITE_B) == LUT_SITE_B_ORIG,
       "A7: both LUT sites are back to their original words")
    f = sec_fields(m5, LUT_IMG1)
    ck(f["mode"] == 0 and f["flags"] == 0,
       "A7: the LUT section is back to the captured standard state",
       "0x%02x/%d" % (f["flags"], f["mode"]))
    egl0 = m5.egl
    for _ in range(3):
        m5.wrapper()
    ck(m5.egl == egl0 + 3, "A7: after the release every exchange is the firmware's again")

    print("\nA7b the same hold from the MENU")
    m6 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(m6)
    live(m6, syms)
    ck(tok(m6, "awaystate") == "menu", "A7b: tap opened the menu")
    T.write_key(m6, 0x480)
    m6.wrapper()
    m6.clock += 2100
    m6.wrapper()
    live(m6, syms)
    ck(tok(m6, "exit") == "hard", "A7b: a hold in the menu exits (exit=hard)", tok(m6, "exit"))
    m6.clock += 2100
    m6.wrapper()
    ck(tok(m6, "released") == "1" and tok(m6, "restore") == "ok",
       "A7b: and the release finishes with restore=ok")
    ck(m6.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A7b: the funnel is restored")

    # =====================================================================================
    print("\nA8 ROOT CAUSE: a LIVE-FRAME buffer is refused by the install-time heuristic -- navv38 "
          "records it and opens the menu anyway")
    m7 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    rec, idx, fa, fb, front, back, stride = rec_pair(m7)
    paint_live_frame(m7, front, stride)
    paint_live_frame(m7, back, stride)
    verdict = H.call(m7, syms, "front_looks_like_pixels", front, stride)
    ck(verdict != 0, "A8: the heuristic REFUSES the live-frame buffer (that is navv28's trap)",
       "0x%02X" % verdict)
    tap(m7)
    live(m7, syms)
    ck(tok(m7, "awaystate") == "menu",
       "A8: the tap STILL opens the menu (the verdict is recorded, not obeyed)",
       tok(m7, "awaystate"))
    ck(tok(m7, "awaypix") not in (None, "0x00"),
       "A8: and the log records the heuristic's verdict (awaypix=)", tok(m7, "awaypix"))
    ck(tok(m7, "awaybad") == "0", "A8: awaybad=0 (nothing was swallowed)")
    ck(fb_writes(m7), "A8: the page was really written")

    # =====================================================================================
    print("\nA9 the BIT test, not a word compare: AF/AE alone never toggles")
    m8 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    ck(tok(m8, "m_back") == "0x00000480" and tok(m8, "m_afae") == "0x00000400",
       "A9: the card spells the hardware masks (BACK=0x480 AFAE=0x400)")
    T.write_key(m8, 0x400)                         # AF/AE alone: 0x400 & 0x480 != 0
    m8.wrapper()
    T.write_key(m8, 0)
    m8.wrapper()
    live(m8, syms)
    ck(tok(m8, "awaystate") == "pass", "A9: AF/AE alone does not open the menu")
    ck(tok(m8, "awaytap") == "0" and tok(m8, "awayseen") == "0",
       "A9: the masked bit never went high, so nothing was seen or tapped")
    ck(tok(m8, "awaysw") == "0", "A9: and the screen never changed hands")
    # with the menu UP, an AF/AE-only change is masked out of nav_key() -> no release (v1's bug)
    tap(m8)
    live(m8, syms)
    ck(tok(m8, "awaystate") == "menu", "A9: the tap opened the menu")
    site_a = m8.u32(LUT_SITE_A)
    T.write_key(m8, 0x400)                         # AF/AE while the menu is up
    m8.wrapper()
    T.write_key(m8, 0)
    m8.wrapper()
    live(m8, syms)
    ck(tok(m8, "released") is None, "A9: AF/AE in the menu does NOT release the payload (V3)")
    ck(tok(m8, "awaystate") == "menu", "A9: the menu is still up")
    ck(m8.u32(LUT_SITE_A) == site_a, "A9: and the LUT site is untouched")

    # =====================================================================================
    print("\nA10 a key held at INSTALL is not an event")
    m9 = H.Machine(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4))
    m9.files[LUT_PATH] = bytearray(lutbin)
    T.write_key(m9, 0x480)                         # held during install
    m9.start_audit()
    m9.entry()
    for _ in range(3):
        m9.wrapper()
    live(m9, syms)
    ck(tok(m9, "awaystate") == "pass" and tok(m9, "awaytap") == "0",
       "A10: the held key did not open the menu")
    ck(tok(m9, "awayseen") == "0",
       "A10: no press edge was counted (away_arm started 0)", tok(m9, "awayseen"))
    T.write_key(m9, 0)
    m9.wrapper()                                   # the release arms the detector
    tap(m9)                                        # a real press now
    live(m9, syms)
    ck(tok(m9, "awaystate") == "menu" and tok(m9, "awaytap") == "1",
       "A10: the next real press opens the menu", tok(m9, "awaytap"))

    # =====================================================================================
    print("\nA11 AWAYDB= is a real debounce")
    m10 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYDB=1), {LUT_PATH: lutbin})
    ck(tok(m10, "awaydb") == "1", "A11: the log says awaydb=1", tok(m10, "awaydb"))
    T.write_key(m10, 0x480)
    m10.wrapper()                                  # ONE sample: below the debounce
    live(m10, syms)
    ck(tok(m10, "awaystate") == "pass" and tok(m10, "awaytap") == "0",
       "A11: one sample is not enough at AWAYDB=1")
    m10.wrapper()                                  # the second agreeing sample
    live(m10, syms)
    ck(tok(m10, "awaystate") == "menu" and tok(m10, "awaytap") == "1",
       "A11: the second agreeing sample opens the menu")

    # =====================================================================================
    print("\nA12 AWAYBOTH= paints both scan-out buffers")
    m11 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYBOTH=1), {LUT_PATH: lutbin})
    tap(m11)
    live(m11, syms)
    rec, idx, fa, fb, front, back, stride = rec_pair(m11)
    wrote = set(w[0] for w in fb_writes(m11))
    hit_a = any(fa <= x < fa + stride * 720 for x in wrote)
    hit_b = any(fb <= x < fb + stride * 720 for x in wrote)
    ck(hit_a and hit_b, "A12: the tap composed BOTH buffers of the pair",
       "A=%s B=%s" % (hit_a, hit_b))
    m12 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYBOTH=0), {LUT_PATH: lutbin})
    tap(m12)
    rec2, idx2, fa2, fb2, front2, back2, stride2 = rec_pair(m12)
    wrote2 = set(w[0] for w in fb_writes(m12))
    hit2_a = any(fa2 <= x < fa2 + stride2 * 720 for x in wrote2)
    hit2_b = any(fb2 <= x < fb2 + stride2 * 720 for x in wrote2)
    ck(not (hit2_a and hit2_b), "A12: AWAYBOTH=0 restores navv28's front-only paint",
       "A=%s B=%s" % (hit2_a, hit2_b))
    ck(hit2_a or hit2_b, "A12: but it did paint one of them")

    # =====================================================================================
    print("\nA13 AWAYLOG= makes the PASS branch write the summary itself")
    m13 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYLOG=1), {LUT_PATH: lutbin})
    for _ in range(205):
        m13.wrapper()
    lg = m13.logtext()
    ck("when=final" in lg, "A13: after 205 pass exchanges the payload rewrote the summary",
       lg.splitlines()[0][:60] if lg else "no log")
    ck(tok(m13, "apass") not in (None, "0"), "A13: and it carries the live apass=", tok(m13, "apass"))
    m14 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYLOG=0), {LUT_PATH: lutbin})
    for _ in range(260):
        m14.wrapper()
    lg2 = m14.logtext()
    ck("when=install" in lg2, "A13: AWAYLOG=0 keeps navv28's silence (when=install)")
    ck(tok(m14, "apass") == "0", "A13: and its apass= stays the install-time 0", tok(m14, "apass"))

    # =====================================================================================
    print("\nA14 the beacon: a state change makes the WATCHDOG write a:\\NAVAWAY.LOG")
    m15 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYLOG=1, EXITWATCH=1),
               {LUT_PATH: lutbin})
    T.write_key(m15, 0x480)
    m15.wrapper()
    T.write_key(m15, 0)
    m15.wrapper()
    ck(BCN_PATH not in m15.files or not m15.files[BCN_PATH],
       "A14: no beacon before the watchdog runs (the hook only raises the flag)")
    H.call(m15, syms, "nova_wd_tick")
    btxt = bytes(m15.files.get(BCN_PATH, b"")).decode("latin-1")
    ck(bool(btxt), "A14: the watchdog wrote the beacon")
    ck("state=menu" in btxt and "tap=1" in btxt, "A14: it says state=menu tap=1", btxt.strip())
    ck("pix=" in btxt and "awaykey=0x00000080" in btxt, "A14: and carries pix= + the mask",
       btxt.strip())
    m16 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYLOG=0, EXITWATCH=1),
               {LUT_PATH: lutbin})
    T.write_key(m16, 0x480)
    m16.wrapper()
    T.write_key(m16, 0)
    m16.wrapper()
    H.call(m16, syms, "nova_wd_tick")
    ck(BCN_PATH not in m16.files or not m16.files[BCN_PATH],
       "A14: AWAYLOG=0 writes no beacon at all")

    # =====================================================================================
    print("\nA15 the Exit NOVA row still releases from the AWAY menu")
    m17 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=EXIT_ROW_PAGE, SEL=EXIT_ROW_SEL),
               {LUT_PATH: lutbin})
    ck(H.call(m17, syms, "v11_page_is_exit_row", EXIT_ROW_PAGE, EXIT_ROW_SEL) == 1,
       "A15: the row is the Exit NOVA action row")
    tap(m17)
    live(m17, syms)
    ck(tok(m17, "awaystate") == "menu", "A15: the tap opened the menu")
    T.write_key(m17, T.M_SET)
    m17.wrapper()
    live(m17, syms)
    ck(tok(m17, "exit") == "menu", "A15: SET on the exit row requests EXIT_MENU", tok(m17, "exit"))
    ck(tok(m17, "released") == "0", "A15: the notice hold is still up")
    m17.clock += 2100
    m17.wrapper()
    ck(tok(m17, "released") == "1" and tok(m17, "restore") == "ok",
       "A15: after the hold the release finished")
    ck(m17.u32(H.FUNNEL) == H.FUNNEL_ORIG and m17.u32(LUT_SITE_A) == LUT_SITE_A_ORIG,
       "A15: funnel + LUT site restored")

    # =====================================================================================
    print("\nA16 a tap never releases the payload and never restores a site")
    m18 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    site_a = m18.u32(LUT_SITE_A)
    for _ in range(3):
        tap(m18)
    live(m18, syms)
    ck(tok(m18, "released") is None, "A16: three taps released nothing", tok(m18, "released"))
    ck(m18.u32(H.FUNNEL) != H.FUNNEL_ORIG, "A16: the funnel is still ours")
    ck(m18.u32(LUT_SITE_A) == site_a, "A16: the LUT site is untouched")
    ck(tok(m18, "awaytap") == "3" and tok(m18, "awaysw") == "3",
       "A16: three taps = three switches", "%s/%s" % (tok(m18, "awaytap"), tok(m18, "awaysw")))
    ck(tok(m18, "awaystate") == "menu", "A16: odd number of taps -> the menu is up")

    # =====================================================================================
    print("\nA18 the LUT strength is editable from the AWAY menu (Looks row 2)")
    m19 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=6, SEL=2), {LUT_PATH: lutbin})
    live(m19, syms)
    ck(tok(m19, "lutstr") == "4", "A18: the engine starts at the card's rung 4", tok(m19, "lutstr"))
    nodes_r4 = tuple(sec_fields(m19, LUT_IMG1)["nodes"])
    sig_r4 = sec_fields(m19, LUT_IMG1)["sig"]        # the rung-4 signature (NVILTX3L)
    pack_r4 = tuple(table(m19, syms, 1))          # the effective pack at rung 4
    tap(m19)
    live(m19, syms)
    ck(tok(m19, "awaystate") == "menu", "A18: the menu is up")
    T.write_key(m19, T.M_SET)                       # enter EDIT on the strength row
    m19.wrapper()
    T.write_key(m19, 0)
    m19.wrapper()
    T.write_key(m19, T.M_UP)                        # one step: 4 -> 3 (KEY_UP is nav_step(-1))
    m19.wrapper()
    T.write_key(m19, 0)
    m19.wrapper()
    T.write_key(m19, T.M_SET)                       # confirm  (navv38: AUTOBACK also leaves)
    m19.wrapper()
    T.write_key(m19, 0)
    m19.wrapper()
    live(m19, syms)
    ck(tok(m19, "lutstr") == "3", "A18: the menu really changed the rung to 3", tok(m19, "lutstr"))
    ck(tok(m19, "awaystate") == "pass",
       "A18: navv38 AUTOBACK -- saving the strength row returned to the live view",
       tok(m19, "awaystate"))
    ck(tok(m19, "awayclose") == "1", "A18: awayclose=1 (AUTOBACK took the one way out)",
       tok(m19, "awayclose"))
    nodes_r3 = tuple(sec_fields(m19, LUT_IMG1)["nodes"])
    ck(nodes_r3 != nodes_r4, "A18: the section's 729 nodes changed with the rung")
    ck(list(nodes_r3) == list(table(m19, syms, 1)),
       "A18: and they are the engine's rung-3 pack (g_lut3d_pack[1]) byte for byte")
    ck(list(nodes_r3) != list(pack_r4), "A18: which is not the rung-4 pack")
    f = sec_fields(m19, LUT_IMG1)
    ck(f["flags"] == 0x07 and f["mode"] == 7,
       "A18: the section stays ON (flags=0x07 mode=7) -- the rung changed, the look did not "
       "switch itself off (V5)", "0x%02x/%d" % (f["flags"], f["mode"]))
    ck(sig_is_ours(f["sig"]),
       "A18: and the signature is still one of ours ('L' / 0x58xx / '3L')", f["sig"].hex())
    ck(f["sig"] != sig_r4,
       "A18: the signature itself CHANGED with the rung (the serial is part of it)",
       "%s -> %s" % (sig_r4, f["sig"]))
    ck(tuple(sec_fields(m19, LUT_IMG1)["nodes"]) == nodes_r3,
       "A18: the section still holds the NEW rung after AUTOBACK left the menu")
    # navv38: with AUTOBACK=0 the OLD behaviour is the contract -- the menu stays up after the
    # confirm and a tap is what leaves.  Both are measured, so the knob is not a promise.
    m19b = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=6, SEL=2, AUTOBACK=0),
                {LUT_PATH: lutbin})
    tap(m19b)
    for w in (T.M_SET, T.M_UP, T.M_SET):
        T.write_key(m19b, w)
        m19b.wrapper()
        T.write_key(m19b, 0)
        m19b.wrapper()
    live(m19b, syms)
    ck(tok(m19b, "lutstr") == "3", "A18: AUTOBACK=0 still saves the rung", tok(m19b, "lutstr"))
    ck(tok(m19b, "awaystate") == "menu",
       "A18: AUTOBACK=0 keeps the menu up (navv36's behaviour)", tok(m19b, "awaystate"))
    tap(m19b)
    live(m19b, syms)
    ck(tok(m19b, "awaystate") == "pass", "A18: and a tap is what leaves", tok(m19b, "awaystate"))

    # =====================================================================================
    print("\nA19 after the menu closes the LUT relay still writes the section")
    m20 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(m20)
    tap(m20)
    live(m20, syms)
    ck(tok(m20, "awaystate") == "pass", "A19: back in pass-through")
    m20.uc.mem_write(LUT_APPLY, b"\x70\x47")
    before = H.call(m20, syms, "lut3d_relay_frames")
    pc = fire(m20, LUT_SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "A19: the apply site still returns where the firmware expects")
    ck(H.call(m20, syms, "lut3d_relay_frames") == before + 1,
       "A19: the relay ran on the firmware's push")
    f = sec_fields(m20, LUT_IMG1)
    ck(f["flags"] == 0x07 and sig_is_ours(f["sig"]),
       "A19: and the section is still ours (flags 0x07, our signature)")

    # =====================================================================================
    print("\nA20/A21/A22 the rest of the contract")
    m21 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, UNINSTALL=1), {LUT_PATH: lutbin})
    ck(tok(m21, "verdict") == "UNINSTALL", "A20: UNINSTALL=1 still wins", tok(m21, "verdict"))
    ck(m21.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A20: the funnel was never patched")
    m22 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4), {})
    ck(tok(m22, "awaylut") == "0", "A21: without a:\\NOVALUT.BIN no section is written",
       tok(m22, "awaylut"))
    ck(tok(m22, "lutcard") == "0", "A21: and the card is refused", tok(m22, "lutcard"))
    m23 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDOFF=1), {LUT_PATH: lutbin})
    ck(tok(m23, "osdskip") == "1", "A22: an AWAY card skips the OSD plane (osdskip=1)",
       tok(m23, "osdskip"))
    ck(tok(m23, "awaylut") == "1", "A22: while the LUT is armed")

    print("\nA23 a pass flight after a full menu cycle is plain pass-through again")
    m24 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(m24)
    tap(m24)
    live(m24, syms)
    supp0 = int(tok(m24, "suppressed") or 0)
    egl0 = m24.egl
    for _ in range(10):
        m24.wrapper()
    live(m24, syms)
    ck(m24.egl == egl0 + 10, "A23: ten more real swaps", m24.egl - egl0)
    ck(int(tok(m24, "suppressed")) == supp0,
       "A23: not one suppression after the menu closed", tok(m24, "suppressed"))
    ck(tok(m24, "awaystate") == "pass", "A23: still pass")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        return 1
    print("PASS -- %d checks: the press edge toggles, the pixel guard no longer swallows the tap, "
          "the LUT survives the menu, the hold exits with navv22's notice, and the beacon/log "
          "make the next flight readable." % len(PASSES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
