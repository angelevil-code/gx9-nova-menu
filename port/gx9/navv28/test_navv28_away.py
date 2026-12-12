#!/usr/bin/env python3
"""test_navv28_away.py -- AWAY: the LUT pass-through mode, measured in unicorn.

WHAT AWAY MUST DO (README 1, reports/navv28-2026-12-12.md 2)
  A1  boot with AWAY=1 stays in the PASS state: no composition, no frozen frame, no index rewrite
  A2  every exchange really happens: apass= grows, suppressed= stays 0, eglWaitClient= stays 0,
      eglSwapBuffers/EGL submit really fire, and the scan-out record's index ADVANCES
  A3  the LUT is armed once at install: both known slots get flags=0x07 / value=0 / mode=7 / the
      card's 729 nodes / our signature -- and the hook is still INSTALLED
  A4  THE QUARREL OF THE DELIVERY: with the flight in PASS (frames really reaching the screen) the
      patched apply branch is still taken -- firing the real site 0x0403F31E runs the relay
      (lutf=1, lutr/apbl=1) and writes the section; the fixed-image branch (site B) does too
  A5  hook_swap() returns 0 and writes no index in PASS; returns 1 and freezes the index in MENU
  A6  Fn2 is a TAP TOGGLE: pass->menu = ONE record read + ONE composition (render calls > 0, the
      framebuffer becomes ours, exchanges stop swapping); menu->pass = a state latch only, the next
      exchange is real again; awaysw= counts the switches and frames == apass + suppressed
  A7  holding Fn2 >= 2 s releases through the ONE release path: exit=hard, restore=ok, both LUT
      sites and the funnel back to their original words, the sections back to the captured mode
  A8  the Exit NOVA row releases from the AWAY menu (exit=menu) through the same function
  A9  AWAY=1 LUTHOOK=0 is factory pass-through: no LUT site patch, no section byte, a:\\NOVALUT.BIN
      never opened, no LUT log field -- but the frame still really swaps
  A10 AWAY=1 LUTHOOK=1 without a:\\NOVALUT.BIN writes NO section (awaylut=0, lutcardwhy=0x67)
  A11 AWAY skips the OSD plane on purpose (osdskip=1): the applier word is untouched while the LUT
      is still armed -- the code-side answer to "is the LUT coupled to the OSD plane?"
  A12 AWAYDOT=1 paints the 2x2 marker into the buffer the next swap scans, and nothing else
  A13 the rest of navv26 keeps working: REAL=1 + SUBMIT_GUARD=1 commit, MUTEKEY=1, UIHOOK=1
  A14 AWAYKEY= replaces the toggle mask; AF/AE alone never opens the menu; a key HELD at install
      is not a press
  A15 FRAMES/HOLD and the 30 s first-frame deadline are inert on an AWAY card (the LUT must not
      switch itself off)
  A16 UNINSTALL=1 still wins (restore-only card) and the log says so

usage: python port/gx9/navv28/test_navv28_away.py --bin port/gx9/navv28/out/navv28.sealed.bin \
           --nm port/gx9/navv28/out/navanav.nm.txt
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

import navv28_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import UC_HOOK_CODE                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP)               # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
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
NODES = 729            # 729 nodes, each packed as TWO u16 words
PACKED_U16 = NODES * 2  # 1458 u16 = 2916 B of node data at section +0x0C
FB_WIN = (0x09A00000, 0x0A200000)
AWAY_DOT_WORD = 0xFF00FFFF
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
    """the hardware cards' key masks: KEY_BACK=0x480 already CONTAINS the AF/AE bit (0x400).
    keyed_cfg() pins KEY_BACK=0x80, so the line is rewritten exactly as the real card does it."""
    return cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def new_machine(blob, cfg, files=None, snap_fb=False):
    m = H.Machine(blob, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    before = m.fb_after() if snap_fb else None
    T.write_key(m, 0)
    m.start_audit()
    return m, before


def boot(blob, cfg, files=None, snap_fb=False):
    m, before = new_machine(blob, cfg, files, snap_fb)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m, before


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
            "nodes": struct.unpack_from("<%dH" % PACKED_U16, raw, 0x0C),
            "unit": struct.unpack_from("<I", raw, 0)[0]}


def table(m, syms, sel=1):
    addr = syms["g_lut3d_pack"] + sel * PACKED_U16 * 2
    return struct.unpack("<%dH" % PACKED_U16, bytes(m.uc.mem_read(addr, PACKED_U16 * 2)))


def fire(m, site, sec_addr, lr_ret):
    """jump through the INSTALLED site exactly like the patched firmware branch does."""
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(site | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def count_calls(m, syms):
    """how many times the render path (the ONLY code that paints our page) is entered."""
    hits = {}
    uc = m.uc
    for name in ("compose", "compose_band", "g_band", "g_present"):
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv28.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is present (2948 B)", len(lutbin))

    # =====================================================================================
    print("\nA1 AWAY=1 LUTHOOK=1 LUTSTR=4: boots into PASS, paints NOTHING, arms the LUT")
    m, fb0 = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin}, snap_fb=True)
    lg = m.logtext()
    ck(tok(m, "verdict") == "HOOKED", "A1: verdict=HOOKED", tok(m, "verdict"))
    ck(tok(m, "away") == "1", "A1: the log says away=1", tok(m, "away"))
    ck(tok(m, "awaystate") == "pass", "A1: the live state is pass", tok(m, "awaystate"))
    ck(tok(m, "awaykey") == "0x00000080",
       "A1: the toggle mask is derived from the measured masks (0x80, not 0x480)", tok(m, "awaykey"))
    ck(tok(m, "awaysw") == "0" and tok(m, "awayent") == "0" and tok(m, "awayex") == "0",
       "A1: no switch happened yet")
    ck(tok(m, "awaylut") == "1" and tok(m, "awaylutw") == "0",
       "A1: the engine was armed ONCE at install (awaylut=1, LUT_OK)",
       "%s/%s" % (tok(m, "awaylut"), tok(m, "awaylutw")))
    ck(tok(m, "luthook") == "1" and tok(m, "lutst") == "1",
       "A1: the hook itself is installed (luthook=1 lutst=1)")
    ck(tok(m, "lutcard") == "1" and tok(m, "lutstr") == "4" and tok(m, "lutstrp") == "100",
       "A1: the card table is accepted at 100% strength")
    ck(tok(m, "composed") == "0", "A1: nothing was composed (composed=0)", tok(m, "composed"))
    ck(tok(m, "suppressed") == "0" and tok(m, "eglw") == "0",
       "A1: no suppression, no eglWaitClient at install")
    ck(m.fb_after() == fb0, "A1: the framebuffer is byte-identical to the pre-boot frame")
    ck("ERROR" not in lg and "FAIL" not in lg, "A1: the install log carries no failure token")

    print("\nA1b the section the firmware will read (both known slots)")
    for img, kind in ((LUT_IMG0, "kind0/slot0"), (LUT_IMG1, "kind1/slot0")):
        f = sec_fields(m, img)
        ck(f["flags"] == 0x07, "A1b: %s flags=0x07" % kind, hex(f["flags"]))
        ck(f["value"] == 0, "A1b: %s value=0" % kind, f["value"])
        ck(f["mode"] == 7, "A1b: %s mode=7 (custom table)" % kind, f["mode"])
        ck(f["sig"] == b"NVILTX3L", "A1b: %s carries our 8-byte signature" % kind, f["sig"])
        ck(list(f["nodes"]) == list(table(m, syms, 1)),
           "A1b: %s holds the card's 729 nodes (strength 100%%)" % kind)

    # =====================================================================================
    print("\nA2 forty exchanges in PASS: every one really happens")
    hits = count_calls(m, syms)
    rec = int(tok(m, "rec"), 16)
    idx0 = m.u16(rec + 0x0E)
    st0 = (m.egl, m.submit, m.eglw)
    for _ in range(40):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "apass") == "40", "A2: apass=40 (every exchange was let through)", tok(m, "apass"))
    ck(tok(m, "asupp") == "0", "A2: asupp=0 (the pass state suppresses NOTHING)")
    ck(tok(m, "suppressed") == "0" and tok(m, "eglw") == "0",
       "A2: suppressed=0 and eglw=0 -- no index rewrite, no GPU drain")
    ck(m.egl - st0[0] == 40 and m.submit - st0[1] == 40,
       "A2: eglSwapBuffers and the driver submit fired 40 times (real swaps)",
       "egl +%d submit +%d" % (m.egl - st0[0], m.submit - st0[1]))
    ck(m.u16(rec + 0x0E) != idx0,
       "A2: the scan-out record's index ADVANCED (the firmware really swapped)",
       "%d -> %d" % (idx0, m.u16(rec + 0x0E)))
    ck(all(v == 0 for v in hits.values()),
       "A2: the render path ran 0 times (compose/compose_band/g_band/g_present)", str(hits))
    ck(not fb_writes(m), "A2: not one audited store inside the framebuffer window",
       len(fb_writes(m)))
    ck(m.fb_after() == fb0, "A2: the framebuffer window is still byte-identical")

    # =====================================================================================
    print("\nA3/A4 the LUT hook is STILL THERE while the flight passes frames through")
    ck(m.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "A3: both apply branches hold our patch (the engine is installed)",
       "%s/%s" % (hex(m.u32(LUT_SITE_A)), hex(m.u32(LUT_SITE_B))))
    ck(tok(m, "lutf") in ("0", None), "A3: no apply has been fired yet", tok(m, "lutf"))
    m.uc.mem_write(LUT_APPLY, b"\x70\x47")            # the firmware apply stands in as 'bx lr'
    pc = fire(m, LUT_SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "A4: firing the REAL site returns to 0x0403F322 (the BL continuation)",
       hex(pc))
    ck(H.call(m, syms, "lut3d_relay_frames") == 1,
       "A4: the relay was entered (lutf=1) although NO exchange was suppressed",
       H.call(m, syms, "lut3d_relay_frames"))
    ck(H.call(m, syms, "lut3d_relay_writes") == 1,
       "A4: and it WROTE the section (apbl/lutr=1)", H.call(m, syms, "lut3d_relay_writes"))
    f = sec_fields(m, LUT_IMG1)
    ck(f["flags"] == 0x07 and f["mode"] == 7 and f["sig"] == b"NVILTX3L",
       "A4: after the fire the section is still flags=0x07 mode=7 with our signature",
       "0x%02x/%d/%s" % (f["flags"], f["mode"], f["sig"]))
    ck(list(f["nodes"]) == list(table(m, syms, 1)),
       "A4: the section still carries the card table's 729 nodes")
    pc = fire(m, LUT_SITE_B, LUT_IMG1 + SEC_OFF, 0x0403E07A)
    ck(pc == 0x0403E07A, "A4: the fixed-image branch returns to 0x0403E07A", hex(pc))
    ck(H.call(m, syms, "lut3d_relay_frames") == 2,
       "A4: the second apply branch also reached the relay (lutf=2)")
    ck(H.call(m, syms, "lut3d_relay_apfix") == 1,
       "A4: and it reset the fixed-image sections (apfix=1)")
    live(m, syms)
    ck(tok(m, "lutf") == "2" and tok(m, "apbl") == "1" and tok(m, "apfix") == "1",
       "A4: the card log carries lutf=2, one section write (apbl=1) and the fixed-image reset "
       "(apfix=1)", "%s/%s/%s" % (tok(m, "lutf"), tok(m, "apbl"), tok(m, "apfix")))

    # =====================================================================================
    print("\nA5 hook_swap() directly: 0 + no index write in PASS, 1 + freeze in MENU")
    rec = int(tok(m, "rec"), 16)
    surf = m.u32(rec + 0x04)
    scratch = H.H.STACK_TOP - 0x100
    m.uc.mem_write(scratch, struct.pack("<I", 0x5A5A5A5A))
    r0 = H.call(m, syms, "hook_swap", surf, scratch)
    got = struct.unpack("<I", bytes(m.uc.mem_read(scratch, 4)))[0]
    ck(r0 == 0, "A5: in PASS hook_swap() returns 0 (let the funnel run)", r0)
    ck(got == 0x5A5A5A5A, "A5: and it did not write the index word", hex(got))

    # =====================================================================================
    print("\nA6 Fn2 is a TAP TOGGLE: pass -> menu -> pass")
    m.uc.mem_write(scratch, struct.pack("<I", 0x5A5A5A5A))
    T.write_key(m, 0x480)                              # the hardware card's Fn2 word
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaysw") == "0",
       "A6: a PRESS alone changes nothing (the action happens on release)")
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "A6: the release is the tap -> the menu takes the screen")
    ck(tok(m, "awaysw") == "1" and tok(m, "awayent") == "1",
       "A6: awaysw=1 awayent=1", "%s/%s" % (tok(m, "awaysw"), tok(m, "awayent")))
    ck(tok(m, "composed") == "1", "A6: exactly one composition happened (composed=1)")
    ck(tok(m, "suppressed") == "1", "A6: the entry exchange is the one the menu holds")
    ck(m.fb_after() != fb0, "A6: the framebuffer is ours now (the page is on screen)")
    ck(fb_writes(m), "A6: the composition really wrote the framebuffer", len(fb_writes(m)))
    r0 = H.call(m, syms, "hook_swap", surf, scratch)
    got = struct.unpack("<I", bytes(m.uc.mem_read(scratch, 4)))[0]
    ck(r0 == 1, "A5: in MENU hook_swap() returns 1 (suppress)", r0)
    ck((got & 0xFFFF) == m.u16(rec + 0x0E),
       "A5: and writes the record's own index back (the freeze)", "0x%08X" % got)
    live(m, syms)                       # the direct call took the normal suppress tail
    egl_before, supp_before = m.egl, int(tok(m, "suppressed"))
    for _ in range(3):
        m.wrapper()
    live(m, syms)
    ck(int(tok(m, "suppressed")) == supp_before + 3,
       "A6: three more menu exchanges are suppressed", tok(m, "suppressed"))
    ck(m.egl == egl_before, "A6: and not one of them swaps (eglSwapBuffers frozen)")
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "pass", "A6: the second tap gives the screen back")
    ck(tok(m, "awaysw") == "2" and tok(m, "awayex") == "1",
       "A6: awaysw=2 awayex=1", "%s/%s" % (tok(m, "awaysw"), tok(m, "awayex")))
    egl_now = m.egl
    for _ in range(5):
        m.wrapper()
    ck(m.egl == egl_now + 5, "A6: the frames really swap again (5 real swaps)",
       m.egl - egl_now)
    live(m, syms)
    ck(int(tok(m, "frames")) == int(tok(m, "apass")) + int(tok(m, "asupp")),
       "A6: frames == apass + asupp (the counter bookkeeping is closed)",
       "%s vs %s+%s" % (tok(m, "frames"), tok(m, "apass"), tok(m, "asupp")))

    # =====================================================================================
    print("\nA6b THE HARDWARE CARD'S MASKS (KEY_BACK=0x480 contains the AF/AE bit): a tap must "
          "NOT release")
    mh, _ = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    ck(tok(mh, "m_back") == "0x00000480" and tok(mh, "m_afae") == "0x00000400",
       "A6b: the card's masks are the hardware ones (BACK=0x480 AFAE=0x400)",
       "%s/%s" % (tok(mh, "m_back"), tok(mh, "m_afae")))
    ck(tok(mh, "awaykey") == "0x00000080",
       "A6b: the derived toggle is still the narrow 0x80", tok(mh, "awaykey"))
    T.write_key(mh, 0x480)
    mh.wrapper()
    T.write_key(mh, 0)
    mh.wrapper()
    live(mh, syms)
    ck(tok(mh, "awaystate") == "menu" and tok(mh, "awaysw") == "1",
       "A6b: ONE tap opens the menu (it does not release the payload)",
       "%s/%s" % (tok(mh, "awaystate"), tok(mh, "awaysw")))
    ck(tok(mh, "released") is None and tok(mh, "exit") is None,
       "A6b: and nothing was released", tok(mh, "released"))
    T.write_key(mh, 0x480)
    mh.wrapper()
    T.write_key(mh, 0)
    mh.wrapper()
    live(mh, syms)
    ck(tok(mh, "awaystate") == "pass" and tok(mh, "awaysw") == "2",
       "A6b: the second tap goes back to pass (still no release)",
       "%s/%s" % (tok(mh, "awaystate"), tok(mh, "awaysw")))
    T.write_key(mh, 0x480)
    mh.wrapper()
    mh.clock += 2100
    mh.wrapper()
    ck(tok(mh, "exit") == "hard" and tok(mh, "released") == "1",
       "A6b: only a HOLD releases (exit=hard)", "%s/%s" % (tok(mh, "exit"), tok(mh, "released")))

    # =====================================================================================
    print("\nA7 hold Fn2 for 2.1 s in PASS: the ONE release path")
    T.write_key(m, 0x480)
    m.wrapper()
    m.clock += 2100
    m.wrapper()
    lg = m.logtext()
    ck(tok(m, "exit") == "hard", "A7: exit=hard", tok(m, "exit"))
    ck(tok(m, "released") == "1", "A7: released=1", tok(m, "released"))
    ck(tok(m, "restore") == "ok", "A7: restore=ok (every tracked fact read back)",
       tok(m, "restore"))
    ck(m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG, "A7: apply site A is back to its original word",
       hex(m.u32(LUT_SITE_A)))
    ck(m.u32(LUT_SITE_B) == LUT_SITE_B_ORIG, "A7: apply site B is back to its original word",
       hex(m.u32(LUT_SITE_B)))
    ck(m.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A7: the funnel is back (the camera has its screen)",
       hex(m.u32(H.FUNNEL)))
    f = sec_fields(m, LUT_IMG1)
    ck(f["mode"] == 0 and f["flags"] == 0,
       "A7: the LUT section is back to the captured standard state (flags 0 / mode 0)",
       "0x%02x/%d" % (f["flags"], f["mode"]))
    egl_now = m.egl
    for _ in range(3):
        m.wrapper()
    ck(m.egl == egl_now + 3, "A7: after the release every exchange is the firmware's again",
       m.egl - egl_now)
    live(m, syms)
    ck(tok(m, "verdict") == "HOOKED-THEN-RELEASED",
       "A7: the log says the flight ended in a release", tok(m, "verdict"))

    # =====================================================================================
    print("\nA8 the Exit NOVA row releases from the AWAY menu (same one release path)")
    m, _ = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=EXIT_ROW_PAGE, SEL=EXIT_ROW_SEL),
                {LUT_PATH: lutbin})
    ck(H.call(m, syms, "v11_page_is_exit_row", EXIT_ROW_PAGE, EXIT_ROW_SEL) == 1,
       "A8: the row is the Exit NOVA action row")
    T.write_key(m, 0x80)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "A8: the tap opened the menu")
    T.write_key(m, T.M_SET)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") == "menu", "A8: SET on the exit row requested EXIT_MENU", tok(m, "exit"))
    ck(tok(m, "released") == "0", "A8: the notice hold is still up (released=0)")
    m.clock += 2100
    m.wrapper()
    ck(tok(m, "released") == "1" and tok(m, "restore") == "ok",
       "A8: after the hold the release finished (released=1 restore=ok)")
    ck(m.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A8: the funnel is restored")
    ck(m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG, "A8: the LUT site is restored")

    # =====================================================================================
    print("\nA9 AWAY=1 LUTHOOK=0: factory pass-through, not one LUT byte")
    m, fb0 = boot(blob, cfg_of(AWAY=1, LUTHOOK=0), {LUT_PATH: lutbin}, snap_fb=True)
    ck(tok(m, "away") == "1" and tok(m, "awaystate") == "pass",
       "A9: the flight is in AWAY pass-through")
    ck(tok(m, "awaylut") == "0", "A9: awaylut=0 (nothing was armed)")
    ck(tok(m, "luthook") is None and tok(m, "lutprobe") is None,
       "A9: no LUT log field at all (both switches are off)")
    ck(m._io(LUT_PATH, "open") == 0, "A9: a:\\\\NOVALUT.BIN was never opened")
    ck(m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) == LUT_SITE_B_ORIG,
       "A9: neither apply branch was touched")
    f0, f1 = sec_fields(m, LUT_IMG0), sec_fields(m, LUT_IMG1)
    ck(f0["flags"] == f0["mode"] == 0 and f1["flags"] == f1["mode"] == 0 and f1["sig"] == bytes(8),
       "A9: both sections are untouched (flags 0 / mode 0 / no signature)",
       "%d/%d %d/%d" % (f0["flags"], f0["mode"], f1["flags"], f1["mode"]))
    hits = count_calls(m, syms)
    for _ in range(5):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "apass") == "5" and tok(m, "suppressed") == "0",
       "A9: five real exchanges, not one suppression")
    ck(m.egl == 5, "A9: five real swaps", m.egl)
    ck(all(v == 0 for v in hits.values()), "A9: the render path ran 0 times", str(hits))
    ck(m.fb_after() == fb0, "A9: the framebuffer is untouched")

    # =====================================================================================
    print("\nA10 AWAY=1 LUTHOOK=1 with NO a:\\NOVALUT.BIN: no section is written")
    m, _ = boot(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4))
    ck(tok(m, "lutcard") == "0" and tok(m, "lutcardwhy") == "0x67",
       "A10: the card table is refused (lutcard=0 why=0x67 = file)", tok(m, "lutcardwhy"))
    ck(tok(m, "awaylut") == "0" and tok(m, "awaylutw") == "0",
       "A10: the auto-arm did NOT happen (awaylut=0)")
    f = sec_fields(m, LUT_IMG1)
    ck(f["flags"] == 0 and f["mode"] == 0 and f["sig"] == bytes(8),
       "A10: the section was not written (only an identity table exists, so none is pushed)")

    # =====================================================================================
    print("\nA11 AWAY=1 OSDOFF=1: the OSD plane is deliberately NOT patched (osdskip=1)")
    m, before = new_machine(blob, cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDOFF=1),
                            {LUT_PATH: lutbin}, snap_fb=True)
    osd_word0 = m.u32(H.OSDOFF_SITE)
    plane0 = m.u32(0x05EE5DE4 + 0x1CC) if False else None
    m.entry()
    ck(tok(m, "osdreq") == "1", "A11: the card asked for OSDOFF (osdreq=1)", tok(m, "osdreq"))
    ck(tok(m, "osdoff") == "0", "A11: but nothing was installed (osdoff=0)")
    ck(tok(m, "osdskip") == "1", "A11: and the log says why (osdskip=1)", tok(m, "osdskip"))
    ck(tok(m, "osdst") == "0", "A11: no OSD status code")
    ck(m.u32(H.OSDOFF_SITE) == osd_word0,
       "A11: the visibility applier word is byte-identical to the pre-boot value",
       "%s/%s" % (hex(osd_word0), hex(m.u32(H.OSDOFF_SITE))))
    ck(tok(m, "osd0") == "0x00000000", "A11: the plane shadow word was never even read",
       tok(m, "osd0"))
    ck(tok(m, "awaylut") == "1", "A11: the LUT is armed anyway (awaylut=1)")
    ck(sec_fields(m, LUT_IMG1)["mode"] == 7,
       "A11: and the section is written (mode=7) -- the two are not coupled in our code")

    # =====================================================================================
    print("\nA12 AWAYDOT: a 2x2 marker, and nothing else")
    m, fb0 = boot(blob, cfg_of(AWAY=1, AWAYDOT=1), snap_fb=True)
    hits = count_calls(m, syms)
    for _ in range(3):
        m.wrapper()
    live(m, syms)
    fb1 = m.fb_after()
    ck(tok(m, "awaydot") == "1" and tok(m, "awaydots") == "3",
       "A12: three markers were painted (awaydots=3)", tok(m, "awaydots"))
    front = int(tok(m, "front"), 16)
    back = int(tok(m, "back"), 16)
    stride = int(tok(m, "stride"))
    base = back - FB_WIN[0] + (T and 0)
    off = back - FB_WIN[0] + (720 - 4) * 4
    words = [struct.unpack_from("<I", fb1, off + k)[0] for k in (0, 4, stride, stride + 4)]
    ck(words == [AWAY_DOT_WORD] * 4,
       "A12: the four words at the top-right of the swept buffer are the magenta marker",
       [hex(w) for w in words])
    inside = set()
    for a0 in (off, off + 4, off + stride, off + stride + 4):
        inside.update(range(a0, a0 + 4))
    diff = [i for i in range(len(fb0)) if fb0[i] != fb1[i]]
    ck(diff and set(diff) <= inside,
       "A12: every byte that changed lies inside those four words (%d B)" % len(diff),
       len(diff))
    ck(all(v == 0 for v in hits.values()), "A12: still no composition (the marker is 4 stores)",
       str(hits))
    m2, fb0b = boot(blob, cfg_of(AWAY=1), snap_fb=True)
    for _ in range(3):
        m2.wrapper()
    ck(m2.fb_after() == fb0b, "A12: with AWAYDOT=0 (the default) not one byte changes")

    # =====================================================================================
    print("\nA13 the rest of navv26 keeps working inside AWAY")
    c = cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4, REAL=1, P9REAL=1, PAGE=9, SEL=6,
               SUBMIT_GUARD=1, GUARD_WIN=1)
    m, _ = boot(blob, c, {LUT_PATH: lutbin})
    ck(tok(m, "awaystate") == "pass", "A13: the commit card is in AWAY pass-through")
    ck(tok(m, "guard") == "1" and tok(m, "win") == "1",
       "A13: SUBMIT_GUARD is armed (guard=1 win=1)",
       "%s/%s" % (tok(m, "guard"), tok(m, "win")))
    # THE PRODUCT RULE: in PASS-through the physical keys belong to the CAMERA (the menu is not on
    # screen), so a SET press does nothing at all -- it must not silently edit an invisible row.
    before_apass = int(tok(m, "apass") or 0)
    H.press(m, T.M_SET)
    H.release_key(m)
    live(m, syms)
    ck(tok(m, "mode") == "NAV" and int(tok(m, "apass")) == before_apass + 2,
       "A13: a SET in PASS-through is NOT decoded as a menu key (mode stays NAV)",
       "%s apass %s->%s" % (tok(m, "mode"), before_apass, tok(m, "apass")))
    # ... and once the menu is up, the same keys are the menu's again
    T.write_key(m, 0x80)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "A13: Fn2 opened the menu", tok(m, "awaystate"))
    H.press(m, T.M_SET)
    H.release_key(m)
    H.press(m, T.M_DOWN)
    H.release_key(m)
    H.press(m, T.M_SET)
    H.release_key(m)
    live(m, syms)
    ck(len(m.disp) >= 1, "A13: the real dispatcher was reached (%d calls)" % len(m.disp),
       str(m.disp[:2]))
    ck(m.disp and m.disp[0][0] == 2, "A13: it was a level-2 commit",
       str(m.disp[:1]))
    ck(tok(m, "guard") == "ok", "A13: the submit guard accepted the commit (guard=ok)",
       tok(m, "guard"))
    ck(m.u32(LUT_SITE_A) != LUT_SITE_A_ORIG,
       "A13: and the LUT hook is still installed after the commit")
    m3, _ = boot(blob, cfg_of(AWAY=1, MUTEKEY=1, UIHOOK=1))
    ck(tok(m3, "mute") == "1" and tok(m3, "muteq") == "1",
       "A13: MUTEKEY=1 still patches the key publisher (mute=1 muteq=1)",
       "%s/%s" % (tok(m3, "mute"), tok(m3, "muteq")))
    ck(tok(m3, "uihook") == "1", "A13: UIHOOK=1 still arms the UI recv hook",
       tok(m3, "uihook"))
    ck(tok(m3, "awaystate") == "pass", "A13: and the flight is still in AWAY")

    # =====================================================================================
    print("\nA14 the toggle mask: AWAYKEY= override, AF/AE never, a held key is not a press")
    m, _ = boot(blob, cfg_of(AWAY=1, AWAYKEY=0x1000))
    ck(tok(m, "awaykey") == "0x00001000", "A14: the card's AWAYKEY is latched", tok(m, "awaykey"))
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaysw") == "0",
       "A14: Fn2 is NOT the toggle on this card")
    T.write_key(m, 0x1000)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaysw") == "1",
       "A14: SET is the toggle on this card")
    m, _ = boot(blob, cfg_of(AWAY=1))
    T.write_key(m, 0x400)                                # AF/AE alone
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "pass",
       "A14: an AF/AE press alone never opens the menu (the AF/AE bit is removed from the mask)")
    m, _ = new_machine(blob, cfg_of(AWAY=1))
    T.write_key(m, 0x80)                                 # held at install
    m.entry()
    ck(tok(m, "awaystate") == "pass", "A14: a key held at install does not open the menu")
    T.write_key(m, 0)
    m.wrapper()
    ck(tok(m, "awaysw") == "0",
       "A14: and its release is not a tap either (the idle word was never seen)")
    T.write_key(m, 0x80)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "A14: the next real tap works", tok(m, "awaystate"))

    # =====================================================================================
    print("\nA15 FRAMES/HOLD and the 30 s deadline are inert on an AWAY card")
    m, _ = boot(blob, cfg_of(AWAY=1, FRAMES=3, HOLD=1000))
    for _ in range(30):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "released") is None and tok(m, "exit") is None,
       "A15: 30 exchanges with FRAMES=3/HOLD=1000 did NOT release the flight")
    ck(tok(m, "apass") == "30", "A15: all 30 were let through", tok(m, "apass"))
    ck(m.u32(H.FUNNEL) != H.FUNNEL_ORIG, "A15: the hook is still armed")
    m, _ = boot(blob, cfg_of(AWAY=1))
    m.clock += 31000
    m.wrapper()
    ck(tok(m, "released") is None,
       "A15: a first exchange 31 s after install does not trip the first-frame deadline")

    # =====================================================================================
    print("\nA16 UNINSTALL=1 still wins (restore-only card)")
    m, _ = boot(blob, cfg_of(AWAY=1, UNINSTALL=1, PAGE=EXIT_ROW_PAGE, SEL=EXIT_ROW_SEL))
    ck(tok(m, "verdict") == "UNINSTALL", "A16: verdict=UNINSTALL", tok(m, "verdict"))
    ck(m.u32(H.FUNNEL) == H.FUNNEL_ORIG, "A16: the funnel was never patched")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: AWAY passes every exchange through untouched (no suppression, no "
          "composition, no index rewrite), arms the LUT once, keeps the apply hook live while the "
          "frames really swap, toggles the menu on a tap, and releases through the one path."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
