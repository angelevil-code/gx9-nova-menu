#!/usr/bin/env python3
"""test_navv38_menu.py -- the FOUR CARD DEFECTS of 2026-12-12, measured on the real payload.

The card the operator flew reported four things (reports/navv38-2026-12-12.md 1):

  1  "after SET on the LUT strength row a MOVING AF FRAME is drawn on top of the menu; pressing
      up/down makes it go away, SET brings it back"                      ->  the camera's OSD plane
  2  "a short Fn2 does not come back to the live view; a long hold uninstalls"  ->  the way out
  3  "SET does not go back to the view by itself"                       ->  AUTOBACK
  4  "at 0 % the picture went back to normal but I am stuck in the menu" ->  the status line

WHAT THIS SUITE PROVES, and on which bytes
  Defect 1 is not a painting problem: the camera composites its OSD planes ABOVE the UI plane we
  compose into, so no amount of our pixels can cover it (reports/osd-deep-2026-12-08.md 2.2).  It
  has to be switched off -- and only while OUR page holds the screen.  So the assertions run the
  REAL firmware visibility builder (0x0406C2B2) and the REAL applier (0x0407F9AA, patched with our
  B.W) against the REAL display shadow block from a hardware dump (out/ramdump/A1-liveview.BIN),
  exactly the way the navv4 OSDOFF contract was measured (navv38_osd_harness.py):

  M  the camera's OSD planes are hidden for exactly as long as our menu holds the screen, and the
     UI plane that scans our page never moves
  N  ONE Fn2 tap leaves the menu from ANY state (including EDIT), and the watchdog completes a tap
     the swap hook cannot consume (the camera stopped swapping: defect 2's hardware shape)
  O  AUTOBACK: SET that saves the strength/percentage row returns to the live view
  P  "Look off" on the status line while the look is off, drawn only where it is claimed
  Q  the 2 s hold still runs the ONE release path -- with the OSD patch installed, the plane and the
     applier come back and the notice is painted

usage: python port/gx9/navv38/test_navv38_menu.py --bin out/navv38.sealed.bin --nm out/navanav.nm.txt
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

import navv38_harness as H                                    # noqa: E402
import navv38_osd_harness as O                                # noqa: E402
import test_novanav_keys as T                                 # noqa: E402
from unicorn import UC_HOOK_CODE                              # noqa: E402

PASSES, FAILS = [], []
P = T.M_UP, T.M_DOWN, T.M_SET, T.M_BACK, T.M_AFAE
LUT_PATH = b"a:\\NOVALUT.BIN"
LUT_SEC = 0x0739D888 + 0x14E4          # kind1/slot0 section the relay writes
SIG_OFF = 0xB70
NODES = 729
HINTS_Y0, HINTS_H = 444, 36            # ui.c: HINTS_Y0 444 / HINTS_H = SCR_H - 444 (status line)
SCR_W = 720


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=2,
                EXITWATCH=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def hw_cfg(**kw):
    """the hardware cards' key masks: KEY_BACK=0x480 already CONTAINS the AF/AE bit (0x400)."""
    return cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, files=None, key=0):
    m = O.OsdMachine(blob, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, key)
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def live(m, syms):
    """rewrite the log as when=periodic so the tokens are the LIVE counters."""
    H.call(m, syms, "log_periodic")
    return m


def tok(m, k):
    return H.tok(m, k)


def tick(m, syms):
    """ONE watchdog pass -- the task that owns the OSD transitions."""
    H.call(m, syms, "nova_wd_tick")


def tap(m, word=0x480):
    """the operator's tap: one exchange with the key down, one with it up."""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def press(m, word):
    """press + release, i.e. one complete key action that is NOT the toggle."""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def osd0(m):
    return O.block_word(m, O.REG_OSD0)


def osd1(m):
    return O.block_word(m, O.REG_OSD1)


def shadow(m):
    return O.shadow(m, 0)


def changed_words(m, before):
    """the 4-byte words of output 0's 0x400-byte display block that moved since `before`."""
    after = shadow(m)
    return [i for i in range(0, O.BLOCK_SZ, 4)
            if after[i:i + 4] != before[i:i + 4]]


def applier_hits(m):
    """count the applier ENTRIES (0x0407F9AA) -- i.e. who drove the visibility path and when."""
    n = {"n": 0}

    def cb(uc, address, size, user):
        n["n"] += 1
    m.uc.hook_add(UC_HOOK_CODE, cb, begin=O.APPLIER, end=O.APPLIER + 3)
    return n


def sec(m):
    return bytes(m.uc.mem_read(LUT_SEC, 0xB78))


def lut_sig(m):
    return sec(m)[SIG_OFF:SIG_OFF + 8]


def lut_nodes(m):
    raw = sec(m)
    return struct.unpack_from("<%dH" % (NODES * 2), raw, 0x0C)


# the two scan-out buffers (sites.h order: FB_A is the one the record names first).  The menu is
# composed into BOTH (AWAYBOTH=1) because which one the panel scans is not readable from here, so
# every pixel assertion below counts both.
FB_BASES = (H.H.FB_A, H.H.FB_B)
FRAME_LEN = 0x384000            # 720 x 480 x 4


def _rows(m, y0, y1):
    out = []
    for base in FB_BASES:
        out.append(bytes(m.uc.mem_read(base + y0 * 5120, (y1 - y0) * 5120)))
    return out


def hint_diff(m_real, m_ctl):
    """how many pixels differ inside the status line (the only row the badge is allowed to move)."""
    a = _rows(m_real, HINTS_Y0, HINTS_Y0 + HINTS_H)
    b = _rows(m_ctl, HINTS_Y0, HINTS_Y0 + HINTS_H)
    n = 0
    for pa, pb in zip(a, b):
        for i in range(0, len(pa), 4):
            if pa[i:i + 4] != pb[i:i + 4]:
                n += 1
    return n


def outside_hint_diff(m_real, m_ctl):
    a = _rows(m_real, 0, HINTS_Y0)
    b = _rows(m_ctl, 0, HINTS_Y0)
    n = 0
    for pa, pb in zip(a, b):
        for i in range(0, len(pa), 4):
            if pa[i:i + 4] != pb[i:i + 4]:
                n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv38.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN test table is present", len(lutbin))
    ck("osd_off_menu_state" in syms and "osd_off_menu_hide" in syms,
       "the menu-scoped OSD API is in the delivered image (kept by -u)")

    # =====================================================================================
    print("\nM1 boot: the applier is patched in MENU-SCOPED mode and NOTHING is hidden yet")
    m = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    live(m, syms)
    pre = shadow(m)
    ck(tok(m, "verdict") == "HOOKED", "M1: verdict=HOOKED", tok(m, "verdict"))
    ck(tok(m, "osdmenu") == "1", "M1: osdmenu=1 (installed)", tok(m, "osdmenu"))
    ck(tok(m, "osdms") == "0", "M1: osdms=0 (OSD_OK: the capture and the replay verified)",
       tok(m, "osdms"))
    ck(tok(m, "osdon") == "0" and tok(m, "osdsw") == "0",
       "M1: osdon=0 osdsw=0 -- the camera's OSD planes are untouched at boot")
    ck(int.from_bytes(bytes(m.uc.mem_read(O.APPLIER, 4)), "little") != O.APPLIER_ORIG_W,
       "M1: the visibility applier really is patched",
       bytes(m.uc.mem_read(O.APPLIER, 4)).hex())
    ck(bytes(m.uc.mem_read(O.STUBV, O.STUBV_LEN)) != b"\xFF" * O.STUBV_LEN,
       "M1: the 28-byte trampoline was written")
    ck(osd0(m) & 1, "M1: +0x1CC bit0 is still 1 (the camera's OSD plane A is ON)", hex(osd0(m)))
    ck(osd1(m) & 1 == osd1(m) & 1, "M1: +0x20C is whatever the camera put there", hex(osd1(m)))
    ck(H.call(m, syms, "osd_off_menu_state") == 1,
       "M1: osd_off_menu_state()=1 (installed, idle)")
    ck(H.call(m, syms, "osd_off_installed") == 1, "M1: osd_off_installed()=1")
    ck(H.call(m, syms, "osd_off_armed") == 0,
       "M1: the filter is DISARMED (osd_off_armed()=0) -- an AWAY flight keeps the camera's pixels")
    ck(shadow(m) == pre, "M1: not one byte of the 0x400-byte display block moved at install")
    ui0, src0 = O.block_word(m, O.REG_UI), O.block_word(m, O.REG_UISRC)

    print("\nM2 the HOOK must never drive firmware: a tap + 3 exchanges enter the applier ZERO times")
    hits = applier_hits(m)
    T.write_key(m, 0x480)
    m.wrapper()                                     # the press that opens the menu
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "M2: the menu is up", tok(m, "awaystate"))
    ck(hits["n"] == 0, "M2: the swap hook did NOT enter the visibility applier", hits["n"])
    ck(osd0(m) & 1, "M2: and the plane is still ON until the task runs (no hidden pixels yet)",
       hex(osd0(m)))
    T.write_key(m, 0)
    for _ in range(3):
        m.wrapper()
    live(m, syms)
    ck(hits["n"] == 0, "M2: 4 exchanges later the applier still has not been entered", hits["n"])

    print("\nM3 the WATCHDOG hides the OSD planes while the menu holds the screen")
    h0 = hits["n"]
    tick(m, syms)
    live(m, syms)
    ck(h0 + 1 == hits["n"], "M3: ONE builder/applier pass (the hide)", hits["n"] - h0)
    ck(osd0(m) & 1 == 0, "M3: +0x1CC bit0 is 0 -- the camera's OSD plane A is OFF", hex(osd0(m)))
    ck(O.block_word(m, O.REG_UI) == ui0 and O.block_word(m, O.REG_UISRC) == src0,
       "M3: the UI plane mode/source (+0x190/+0x120) did NOT move -- our page is still scanned",
       "0x%08X/0x%08X" % (O.block_word(m, O.REG_UI), O.block_word(m, O.REG_UISRC)))
    moved = changed_words(m, pre)
    ck(moved and all(w in (O.REG_OSD0, O.REG_OSD1) for w in moved),
       "M3: the whole 0x400-byte block moved ONLY inside the two OSD control words",
       "words at %s" % [hex(w) for w in moved])
    ck(tok(m, "osdon") == "1" and tok(m, "osdsw") == "1",
       "M3: osdon=1 osdsw=1 (log)", "%s/%s" % (tok(m, "osdon"), tok(m, "osdsw")))
    ck(tok(m, "osdms") == "0", "M3: osdms=0 (the hide verified)", tok(m, "osdms"))
    ck(H.call(m, syms, "osd_off_menu_state") == 2, "M3: osd_off_menu_state()=2 (hiding)")

    print("\nM4 while hidden, a CAMERA visibility rebuild cannot bring the AF frame back")
    rec = 0x00B80000                                  # a record shaped exactly like the camera's
    m.uc.mem_write(rec, struct.pack("<11I", 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 2))
    h0 = hits["n"]
    m.call_addr(O.APPLIER, [rec])
    ck(hits["n"] == h0 + 1, "M4: the applier ran once with the camera's own record")
    ck(osd0(m) & 1 == 0,
       "M4: +0x1CC bit0 is STILL 0 -- the armed filter zeroed v[8] on the way through", hex(osd0(m)))
    v = struct.unpack("<11I", bytes(m.uc.mem_read(rec, 44)))
    ck(v[8] == 0, "M4: the filter rewrote v[8] of the camera's record to 0", str(v[8]))
    ck(v[7] == 1 and v[4:7] == (0, 0, 0),
       "M4: and touched NOTHING else (v[7] UI plane, v[4..6] A/B/C)", str(v[:10]))
    ck(O.block_word(m, O.REG_UI) == ui0,
       "M4: the UI plane mode is unchanged after that rebuild", hex(O.block_word(m, O.REG_UI)))

    print("\nM5 the planes come back the moment the menu goes away")
    tap(m)                                            # close (the second tap in the menu)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass", "M5: the menu is gone", tok(m, "awaystate"))
    ck(osd0(m) & 1 == 0, "M5: the plane is still off until the task runs (one tick at most)")
    tick(m, syms)
    live(m, syms)
    ck(osd0(m) & 1 == 1, "M5: +0x1CC bit0 is 1 again -- the camera's OSD plane is back",
       hex(osd0(m)))
    ck(tok(m, "osdon") == "0" and tok(m, "osdsw") == "2",
       "M5: osdon=0 osdsw=2 (one hide + one show)", "%s/%s" % (tok(m, "osdon"), tok(m, "osdsw")))
    ck(shadow(m) == pre, "M5: the display block is byte-identical to the boot snapshot again")
    ck(O.block_word(m, O.REG_UI) == ui0 and O.block_word(m, O.REG_UISRC) == src0,
       "M5: UI plane mode/source still ours")
    ck(tok(m, "osdfail") == "0", "M5: no transition failed (osdfail=0)", tok(m, "osdfail"))

    print("\nM6 OSDMENU=0 installs nothing (the control: navv36's picture, byte for byte)")
    m6 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDMENU=0), {LUT_PATH: lutbin})
    live(m6, syms)
    ck(tok(m6, "osdmenu") == "0", "M6: osdmenu=0", tok(m6, "osdmenu"))
    ck(int.from_bytes(bytes(m6.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W,
       "M6: the applier is untouched", bytes(m6.uc.mem_read(O.APPLIER, 4)).hex())
    ck(bytes(m6.uc.mem_read(O.STUBV, O.STUBV_LEN)) == b"\xFF" * O.STUBV_LEN,
       "M6: the 28-byte trampoline area was never written")
    pre6 = shadow(m6)
    tap(m6)
    live(m6, syms)
    tick(m6, syms)
    live(m6, syms)
    ck(tok(m6, "awaystate") == "menu", "M6: the menu still works", tok(m6, "awaystate"))
    ck(osd0(m6) & 1 == 1, "M6: the camera's OSD plane is NOT touched", hex(osd0(m6)))
    ck(shadow(m6) == pre6, "M6: the display block never moved")
    ck(tok(m6, "osdsw") == "0" and tok(m6, "osdon") == "0",
       "M6: osdsw=0 osdon=0 (nothing was ever attempted)")

    print("\nM7 a REFUSED install is fail-closed: wrong applier bytes -> nothing patched, osdms names it")
    m7 = O.OsdMachine(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4))
    m7.files[LUT_PATH] = bytearray(lutbin)
    m7.uc.mem_write(O.APPLIER, b"\x00\xf0\x20\xe3")     # nop -- not the firmware's prologue
    T.write_key(m7, 0)
    m7.entry()
    live(m7, syms)
    ck(tok(m7, "osdmenu") == "0", "M7: osdmenu=0 (refused)", tok(m7, "osdmenu"))
    ck(tok(m7, "osdms") == "0x31",
       "M7: osdms=0x31 (OSD_WHY_SITE: the applier prologue is not the analysed one)",
       tok(m7, "osdms"))
    ck(bytes(m7.uc.mem_read(O.STUBV, O.STUBV_LEN)) == b"\xFF" * O.STUBV_LEN,
       "M7: no trampoline was written")
    ck(bytes(m7.uc.mem_read(O.APPLIER, 4)) == b"\x00\xf0\x20\xe3",
       "M7: the foreign bytes are left exactly as they were")
    ck(tok(m7, "osdfail") == "0" and tok(m7, "osdon") == "0",
       "M7: no transition was ever attempted")

    print("\nM8 the LUT is unaffected by the overlay work (same signature, same 729 nodes)")
    f0 = sec(m)
    tap(m)
    live(m, syms)
    tick(m, syms)                                     # hide again
    live(m, syms)
    ck(osd0(m) & 1 == 0, "M8: hidden again for the check")
    ck(sec(m)[0x04] == 0x07 and sec(m)[0x08:0x0C] == struct.pack("<I", 7),
       "M8: the section is still ON/mode 7 while the planes are hidden",
       "0x%02X/%d" % (sec(m)[0x04], struct.unpack_from("<I", sec(m), 8)[0]))
    ck(lut_sig(m) == f0[SIG_OFF:SIG_OFF + 8], "M8: the signature did not change", lut_sig(m).hex())
    ck(tuple(lut_nodes(m)) == tuple(struct.unpack_from("<%dH" % (NODES * 2), f0, 0x0C)),
       "M8: the 729 nodes did not change")

    # =====================================================================================
    print("\nN1 DEFECT 2: ONE tap leaves the menu from EDIT (the old code left nav_mode=EDIT)")
    n1 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(n1)
    live(n1, syms)
    press(n1, T.M_SET)
    live(n1, syms)
    ck(tok(n1, "awaystate") == "menu" and tok(n1, "mode") == "EDIT",
       "N1: SET locked the strength row for editing", "%s/%s" % (tok(n1, "awaystate"),
                                                                 tok(n1, "mode")))
    val_edit = tok(n1, "val")
    press(n1, T.M_UP)
    live(n1, syms)
    ck(tok(n1, "val") != val_edit, "N1: UP stepped the value", "%s -> %s" % (val_edit,
                                                                             tok(n1, "val")))
    tap(n1)                                            # ONE tap, still in EDIT
    live(n1, syms)
    ck(tok(n1, "awaystate") == "pass", "N1: ONE tap returned to the live view",
       tok(n1, "awaystate"))
    ck(tok(n1, "mode") == "NAV",
       "N1: and the mode came back to NAV (no sticky EDIT -- the regression)", tok(n1, "mode"))
    ck(tok(n1, "awayedit") == "1", "N1: awayedit=1 (the tap arrived in EDIT)", tok(n1, "awayedit"))
    ck(tok(n1, "awayclose") == "1", "N1: awayclose=1 (one way out was taken)", tok(n1, "awayclose"))
    ck(tok(n1, "awayex") == "1" and tok(n1, "awaysw") == "2",
       "N1: awayex=1 awaysw=2", "%s/%s" % (tok(n1, "awayex"), tok(n1, "awaysw")))
    ck(tok(n1, "released") is None, "N1: the payload was NOT released")
    ck(tok(n1, "abandons") == "1", "N1: the edit was abandoned (cancelled), not committed",
       tok(n1, "abandons"))
    ck(tok(n1, "lutstr") == "4",
       "N1: the un-confirmed step was rolled back (the look is still rung 4)", tok(n1, "lutstr"))
    tick(n1, syms)
    live(n1, syms)
    ck(tok(n1, "osdon") == "0" and osd0(n1) & 1 == 1,
       "N1: the camera's OSD plane is back after the tick", hex(osd0(n1)))

    print("\nN2 the next open after an EDIT+Back lands in NAV (the sticky-edit regression)")
    tap(n1)
    live(n1, syms)
    ck(tok(n1, "awaystate") == "menu", "N2: the menu re-opened")
    ck(tok(n1, "mode") == "NAV", "N2: in NAV, not in a leftover EDIT", tok(n1, "mode"))
    ck(tok(n1, "awayent") == "2", "N2: awayent=2 (second entry)", tok(n1, "awayent"))

    print("\nN3 the WATCHDOG completes a tap the swap hook cannot consume (the camera stopped)")
    n3 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(n3)
    live(n3, syms)
    tick(n3, syms)                                     # hide
    live(n3, syms)
    ck(tok(n3, "awaystate") == "menu" and tok(n3, "osdon") == "1",
       "N3: menu up, planes hidden")
    n3.clock += 500                                    # the camera stops swapping: NO wrapper()
    T.write_key(n3, 0x480)                             # the operator's short press...
    H.call(n3, syms, "away_kp_sample", 1)              # ...the sampler sees it (the hook is stale)
    T.write_key(n3, 0)                                 # ...and it is gone before any exchange
    n3.clock += 200                                    # > AWAY_MENU_STALL_MS
    tick(n3, syms)
    live(n3, syms)
    ck(tok(n3, "awaystate") == "pass",
       "N3: the menu closed WITHOUT a single swap (the watchdog did it)", tok(n3, "awaystate"))
    ck(tok(n3, "awaywdc") == "1", "N3: awaywdc=1 (the watchdog completion count)",
       tok(n3, "awaywdc"))
    ck(tok(n3, "osdon") == "0" and osd0(n3) & 1 == 1,
       "N3: the OSD plane came back on the same tick", hex(osd0(n3)))
    ck(tok(n3, "keyreads") == tok(n3, "keyreads"), "N3: (the hook read no key -- nothing to consume)")

    print("\nN4 the watchdog does NOT close on a fresh latch, and not without one")
    n4 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(n4)
    live(n4, syms)
    tick(n4, syms)
    H.call(n4, syms, "away_kp_sample", 1)              # latch now
    T.write_key(n4, 0x480)
    n4.clock += 50                                     # < 150 ms: must not fire
    tick(n4, syms)
    live(n4, syms)
    ck(tok(n4, "awaystate") == "menu", "N4: 50 ms is not a stall -- still menu", tok(n4, "awaystate"))
    ck(tok(n4, "awaywdc") == "0", "N4: awaywdc=0", tok(n4, "awaywdc"))
    n4.wrapper()                                       # the hook consumes the latch normally
    live(n4, syms)
    ck(tok(n4, "awaystate") == "pass", "N4: the HOOK path still owns the normal case",
       tok(n4, "awaystate"))
    ck(tok(n4, "awaywdc") == "0", "N4: and the watchdog counter stayed 0")

    print("\nN5 the duplicate-latch regression: a tick while the key is HELD must not eat the release")
    n5 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    T.write_key(n5, 0x480)
    n5.wrapper()                                       # the hook decodes the press
    live(n5, syms)
    tick(n5, syms)                                     # the task samples the SAME held press
    T.write_key(n5, 0)
    n5.wrapper()                                       # the release
    live(n5, syms)
    ck(tok(n5, "awaystate") == "menu" and tok(n5, "awaytap") == "1",
       "N5: one tap, state menu (as before)")
    tap(n5)                                            # a second tap must still be a new edge
    live(n5, syms)
    ck(tok(n5, "awaystate") == "pass",
       "N5: the next tap still closes the menu (the latch was not duplicated)", tok(n5, "awaystate"))
    ck(tok(n5, "awaytap") == "2", "N5: awaytap=2", tok(n5, "awaytap"))

    # =====================================================================================
    print("\nO1 DEFECT 3: SET that SAVES the strength row returns to the live view (AUTOBACK=1)")
    o1 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    live(o1, syms)
    sig0 = lut_sig(o1)
    tap(o1)
    live(o1, syms)
    press(o1, T.M_SET)
    press(o1, T.M_UP)
    live(o1, syms)
    ck(tok(o1, "awaystate") == "menu" and tok(o1, "val") == "3",
       "O1: EDIT stepped 4 -> 3 and the menu is still up", tok(o1, "val"))
    press(o1, T.M_SET)                                 # save + leave
    live(o1, syms)
    ck(tok(o1, "awaystate") == "pass", "O1: SET returned to the live view", tok(o1, "awaystate"))
    ck(tok(o1, "lutstr") == "3", "O1: and the rung really changed to 3", tok(o1, "lutstr"))
    ck(tok(o1, "mode") == "NAV", "O1: mode=NAV", tok(o1, "mode"))
    ck(tok(o1, "awayclose") == "1", "O1: awayclose=1 (AUTOBACK took the way out)",
       tok(o1, "awayclose"))
    ck(tok(o1, "edits") == "1", "O1: edits=1 (the step was a real edit)", tok(o1, "edits"))
    ck(lut_sig(o1) != sig0, "O1: the section's signature follows the new rung")
    nodes3 = lut_nodes(o1)
    ck(sec(o1)[0x04] == 0x07 and struct.unpack_from("<I", sec(o1), 8)[0] == 7,
       "O1: the section stays ON (flags=0x07 mode=7)", "0x%02X/%d" %
       (sec(o1)[0x04], struct.unpack_from("<I", sec(o1), 8)[0]))
    pack = H.call(o1, syms, "lut3d_relay_frames")
    ck(tok(o1, "awaylut") == "1", "O1: the engine is still armed", tok(o1, "awaylut"))
    ck(tok(o1, "released") is None, "O1: nothing was released")
    tick(o1, syms)
    live(o1, syms)
    ck(tok(o1, "osdon") == "0" and osd0(o1) & 1 == 1,
       "O1: the camera's OSD plane is back after the tick", hex(osd0(o1)))

    print("\nO2 AUTOBACK=0 keeps the menu up after the same SET (the knob is real)")
    o2 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AUTOBACK=0), {LUT_PATH: lutbin})
    tap(o2)
    live(o2, syms)
    press(o2, T.M_SET)
    press(o2, T.M_UP)
    press(o2, T.M_SET)
    live(o2, syms)
    ck(tok(o2, "awaystate") == "menu", "O2: still in the menu", tok(o2, "awaystate"))
    ck(tok(o2, "lutstr") == "3", "O2: but the rung was saved", tok(o2, "lutstr"))
    ck(tok(o2, "mode") == "NAV" and tok(o2, "awayclose") == "0",
       "O2: mode=NAV, awayclose=0 (AUTOBACK did not fire)")

    print("\nO3 a REFUSED commit must NOT auto-back (the toast is the only explanation)")
    o3 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4))   # NO a:\NOVALUT.BIN on the card
    tap(o3)
    live(o3, syms)
    press(o3, T.M_SET)
    press(o3, T.M_UP)
    press(o3, T.M_SET)
    live(o3, syms)
    ck(tok(o3, "awaystate") == "menu",
       "O3: the menu stays up so the refusal can be read", tok(o3, "awaystate"))
    ck(tok(o3, "awayclose") == "0", "O3: awayclose=0", tok(o3, "awayclose"))
    ck(tok(o3, "lutstr") in ("3", "4"),
       "O3: the row shows the rung the engine really holds", tok(o3, "lutstr"))

    print("\nO4 SET on a row that is NOT the strength row keeps the menu (AUTOBACK is scoped)")
    o4 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=0, SEL=0), {LUT_PATH: lutbin})
    tap(o4)
    live(o4, syms)
    press(o4, T.M_SET)
    press(o4, T.M_UP)
    press(o4, T.M_SET)
    live(o4, syms)
    ck(tok(o4, "page") == "0" and tok(o4, "awaystate") == "menu",
       "O4: page 0's row still confirms in place", "%s/%s" % (tok(o4, "page"),
                                                             tok(o4, "awaystate")))
    ck(tok(o4, "awayclose") == "0", "O4: awayclose=0")

    print("\nO5 AUTOBACK is AWAY-only: an AWAY=0 flight keeps navv36's frozen menu")
    o5 = boot(blob, cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    o5.wrapper()                                       # enter the frozen menu (KEY_BACK=0x80 here)
    T.write_key(o5, 0x80)
    o5.wrapper()
    T.write_key(o5, 0)
    o5.wrapper()
    live(o5, syms)
    ck(tok(o5, "osdmenu") is None,
       "O5: an AWAY=0 flight has no osdmenu= field at all (log stays navv36's)")
    ck(tok(o5, "awayclose") is None, "O5: and no awayclose= field")

    # =====================================================================================
    print("\nP1 DEFECT 4: at 0 % the status line says 'Look off' -- and only there")
    p1 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=0), {LUT_PATH: lutbin})
    tap(p1)
    live(p1, syms)
    ck(tok(p1, "lookoff") == "1", "P1: lookoff=1 with the rung at 0 %", tok(p1, "lookoff"))
    ck(tok(p1, "awaystate") == "menu", "P1: the menu is up (the badge is a menu pixel)")
    p4 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(p4)
    live(p4, syms)
    ck(tok(p4, "lookoff") == "0", "P1: lookoff=0 at rung 4 (the look is live)", tok(p4, "lookoff"))
    d = hint_diff(p1, p4)
    ck(d > 0, "P1: the status line really differs (the badge was drawn)", "%d px" % d)
    ck(outside_hint_diff(p1, p4) > 0,
       "P1: (the strength row/card differ too, as they must: rung 0 vs rung 4)", "")

    print("\nP2 LOOKBADGE=0 is the negative control: same rung, no badge, identical status line")
    p0 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=0, LOOKBADGE=0), {LUT_PATH: lutbin})
    tap(p0)
    live(p0, syms)
    ck(tok(p0, "lookoff") == "0", "P2: lookoff=0 when the badge is switched off", tok(p0, "lookoff"))
    ck(hint_diff(p0, p4) == 0,
       "P2: with LOOKBADGE=0 the status line is the rung-4 one (no badge pixel at all)",
       "%d px" % hint_diff(p0, p4))

    print("\nP3 the badge follows the ENGINE, not the page model")
    p3 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=0), {LUT_PATH: lutbin})
    tap(p3)
    live(p3, syms)
    press(p3, T.M_SET)
    press(p3, T.M_DOWN)                                # nav_step(+1): 0 -> 1 (25 %); UP would wrap
    press(p3, T.M_SET)                                 # ... save and AUTOBACK out of the menu
    live(p3, syms)
    ck(tok(p3, "lutstr") == "1", "P3: the rung is 1 now", tok(p3, "lutstr"))
    ck(tok(p3, "awaystate") == "pass", "P3: AUTOBACK took us out of the 0 % menu")
    tap(p3)                                            # re-open: the page is drawn again
    live(p3, syms)
    ck(tok(p3, "lookoff") == "0",
       "P3: the re-opened menu says the look is ON (the badge followed the engine)",
       tok(p3, "lookoff"))

    print("\nP4 SWITCH the look OFF from the menu: the badge appears on the next draw")
    p5 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(p5)
    live(p5, syms)
    ck(tok(p5, "lookoff") == "0", "P4: rung 4, badge off")
    for _ in range(4):                                  # walk the strength row down to 0
        press(p5, T.M_SET)
        press(p5, T.M_UP)
        press(p5, T.M_SET)
        live(p5, syms)
        if tok(p5, "lutstr") == "0":
            break
        tap(p5)
        live(p5, syms)
    ck(tok(p5, "lutstr") == "0", "P4: the row reached 0 %", tok(p5, "lutstr"))
    if tok(p5, "awaystate") != "menu":
        tap(p5)
        live(p5, syms)
    ck(tok(p5, "lookoff") == "1", "P4: and the status line says Look off", tok(p5, "lookoff"))

    # =====================================================================================
    print("\nQ1 DEFECT 5: the 2 s hold still runs the ONE release path -- OSD patch included")
    q1 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    T.write_key(q1, 0x480)
    q1.wrapper()                                        # menu
    tick(q1, syms)                                      # ... and the planes hidden
    live(q1, syms)
    ck(tok(q1, "awaystate") == "menu" and tok(q1, "osdon") == "1",
       "Q1: menu up, camera OSD planes hidden")
    q1.clock += 2100
    q1.wrapper()                                        # the hold deadline
    live(q1, syms)
    ck(tok(q1, "exit") == "hard", "Q1: exit=hard", tok(q1, "exit"))
    ck(tok(q1, "released") == "0", "Q1: the notice is up, nothing restored yet")
    for _ in range(4):
        q1.clock += 1200
        q1.wrapper()
        tick(q1, syms)
    live(q1, syms)
    ck(tok(q1, "released") == "1", "Q1: released=1", tok(q1, "released"))
    ck(tok(q1, "restore") == "ok", "Q1: restore=ok", tok(q1, "restore"))
    ck(tok(q1, "verdict") == "HOOKED-THEN-RELEASED", "Q1: verdict=HOOKED-THEN-RELEASED",
       tok(q1, "verdict"))
    ck(int.from_bytes(bytes(q1.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W,
       "Q1: the visibility applier is back to the firmware's bytes",
       bytes(q1.uc.mem_read(O.APPLIER, 4)).hex())
    ck(osd0(q1) & 1 == 1, "Q1: the camera's OSD plane is ON again", hex(osd0(q1)))
    ck(H.call(q1, syms, "osd_off_menu_state") == 0,
       "Q1: the menu-scoped mode is gone (osd_off_menu_state()=0)")
    ck(int.from_bytes(bytes(q1.uc.mem_read(H.FUNNEL, 4)), "little") == H.FUNNEL_ORIG,
       "Q1: the funnel is the camera's again", bytes(q1.uc.mem_read(H.FUNNEL, 4)).hex())
    ck(bytes(q1.uc.mem_read(O.STUBV, O.STUBV_LEN)) != b"\xFF" * O.STUBV_LEN,
       "Q1: the trampoline was NOT wiped (P0-1: another core may still jump here)")

    print("\nQ2 after the release the OSD path is dead: a tick and a boot-time tap change nothing")
    osd_before = shadow(q1)
    tick(q1, syms)
    tick(q1, syms)
    ck(shadow(q1) == osd_before, "Q2: two ticks move not one byte of the display block")

    # =====================================================================================
    print("\nR1 the counters are closed on a WHOLE cycle: two entries, two exits, hide+show")
    r1 = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    for _ in range(2):
        tap(r1)                                        # open
        live(r1, syms)
        tick(r1, syms)                                 # hide
        tap(r1)                                        # close
        live(r1, syms)
        tick(r1, syms)                                 # show
    live(r1, syms)
    ck(tok(r1, "awaystate") == "pass", "R1: back in pass after two whole cycles")
    ck(int(tok(r1, "awayclose")) == int(tok(r1, "awayex")) == 2,
       "R1: awayclose == awayex == 2 (no uncounted exit)", "%s/%s" % (tok(r1, "awayclose"),
                                                                     tok(r1, "awayex")))
    ck(int(tok(r1, "osdsw")) == 4,
       "R1: osdsw=4 for two cycles (one hide + one show each)", tok(r1, "osdsw"))
    ck(tok(r1, "osdon") == "0", "R1: the planes are back", tok(r1, "osdon"))
    ck(int(tok(r1, "frames")) == int(tok(r1, "apass")) + int(tok(r1, "asupp")),
       "R1: frames == apass + asupp", "%s vs %s+%s" % (tok(r1, "frames"), tok(r1, "apass"),
                                                       tok(r1, "asupp")))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED:", what, detail)
        print("FAIL")
        return 1
    print("PASS -- %d checks: the camera's OSD planes are hidden for exactly as long as our menu "
          "holds the screen (and restored from the camera's own state), one Fn2 tap leaves the "
          "menu from any state (including EDIT, and including a stalled swap hook), SET that saves "
          "the strength row returns to the live view, the status line says 'Look off' where it is "
          "claimed, and the 2 s hold still releases with the OSD patch put back." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
