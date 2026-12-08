#!/usr/bin/env python3
"""test_navv4_edit.py -- run the REAL editable navv4 payload (out/GX9LDR_NAVV4.BIN) under unicorn
and prove the EDIT contract, on top of novanav's interaction contract.

navv4 provenance: this file is navv3's test_navv3_edit.py plus E13 (the defect-A regression: page
keys are NAV-only).  E0..E12 and K1..K10 run unchanged, so "v3 behaviour still holds" is measured,
not promised.

How this reuses the skeleton
----------------------------
port/gx9/novanav/test_novanav_keys.py is imported (read-only) as module `T`: its Machine setup, the
measured key page, the CFG builders, the pixel helpers and its SCENARIO functions are the same code
that novanav ships.  This file
  * runs T.k1..T.k8 and T.k10 UNCHANGED against this binary (selection move, no-change cost, two-row
    bytes, KEYADDR=0 == novahold, BACK release, HOLD release, fail-closed KEYADDR, masks 0, CFG
    overrides) -- they hold because the EDIT mode only changes what SET and UP/DOWN do INSIDE EDIT;
  * replaces T.k9 (whose fixed key sequence ends with a BACK that is now a CANCEL) with E9 below,
    which proves the same property (the key word is read, never written) over a session full of edits;
  * adds the EDIT contract E0..E13.

The EDIT contract (what the task asks for, and the scenario that measures it)
---------------------------------------------------------------------------
  E0  an empty card starts in NAV on pages.c's values: mode=NAV val=1 edits=0 in the log.
  E1  SET in NAV enters EDIT, locks the selected row and paints NOTHING (0 framebuffer bytes, 0
      calls into either repaint path); the hold is still held.
  E2  in EDIT, DOWN changes the row's value index 1 -> 2, and the frame becomes PIXEL-IDENTICAL to a
      full page composed with that value (a second Machine with VAL0=2 is the oracle); every changed
      pixel is inside row(0) or the preview card, and everything outside those two rectangles is
      byte-identical.  The card really changed (it shows the value list).  An unchanged key word
      still costs nothing.
  E3  BACK in EDIT CANCELS: the value read at SET is put back, the card is repainted to it, the
      exchange was still suppressed (no release), and BACK in NAV then releases normally.
  E4  BACK in NAV exits through novahold's release path (the exchange really swaps) and touches no
      value.
  E5  a value step on EVERY row repaints only that row and the card, and lands on the full-page
      oracle for that row/value -- the four value lists (20 / 2 / 2 / 4) all cycle.
  E6  KEYADDR=0 is the static page: the key word is never read, SET/UP/DOWN change nothing, the
      mode stays NAV, and the framebuffer is byte-identical to novahold's.
  E7  SET in EDIT CONFIRMS: the value stays, the mode goes back to NAV and confirming paints nothing;
      UP/DOWN in NAV move the selection again.
  E8  KEY_SET=0 switches SET off: the key is never decoded, so no EDIT starts.
  E9  the key word is READ ONLY for a whole session of edits (memory-write hook: 0 writes), and the
      final log carries mode= / val= / edits= / editbands=.
  E10 a value step does not fake third-party damage: with INTACT=1 the sampler reports
      repairs=0 rep_bands=0 after an edit (our own repaint refreshed hb_osd).
  E11 every row cycles and wraps at both ends (the lists are 20 / 2 / 2 / 4 long).
  E12 the value sweep: row 0's long/short values and row 3's four themes all land on the full-page
      oracle and never write outside the two rectangles (i.e. no card text overflows its box).
  E13 navv4 defect A: with KEY_PREV/KEY_NEXT configured, a press in EDIT changes neither ui_page nor
      the framebuffer and calls neither compose() nor nav_redraw_rows(); the log reports
      pageblocked=2 and pagesw=0.  The same masks DO flip the page in NAV (pagesw=1), so the gate
      is a mode gate, not a decode failure.

usage: python port/gx9/navv4/test_navv4_edit.py [--bin out/GX9LDR_NAVV4.BIN]
                                                    [--readelf out/navanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))          # the proven skeleton (read-only import)
import test_novanav_keys as T                             # noqa: E402

H = T.H
ck = T.ck
kv = T.kv

# --- the two rectangles a value step may write (port/gx9/navanav/ui.c: ui_row_box / ui_preview_box)
PREVIEW_X, PREVIEW_Y, PREVIEW_W, PREVIEW_H = 492, 86, 216, 352
CARD = {"x": (PREVIEW_X, PREVIEW_X + PREVIEW_W), "y": (PREVIEW_Y, PREVIEW_Y + PREVIEW_H)}

PAYLOAD = b""
NOVAHOLD = b""
ORACLE: dict[tuple, bytes] = {}

VAL_SYMS = ("v_lang", "v_style", "v_guide", "v_accent")
STATE_SYMS = ("nav_mode", "nav_edit_row", "nav_edits", "nav_fullval")


# --------------------------------------------------------------------------- helpers
def machine(cfg: bytes, **kw):
    return T.machine(PAYLOAD, cfg, **kw)


def press(m, mask: int) -> None:
    """one physical press: release the word (no event), then set the mask (the 0->1 edge)."""
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, mask)
    m.wrapper()


def idle(m, n: int = 1) -> None:
    for _ in range(n):
        m.wrapper()


def ival(m, name: str) -> int:
    return struct.unpack("<i", m.rd(T.SYMS[name][0], 4))[0]


def vals(m) -> list[int]:
    return [ival(m, s) for s in VAL_SYMS]


def mode(m) -> int:
    return ival(m, "nav_mode")


def page_of(m) -> int:
    return struct.unpack("<I", m.rd(T.SYMS["ui_page"][0], 4))[0]


def frame(m) -> bytes:
    return m.rd(H.FB_A, T.FRAME)


def page(sel: int, v) -> bytes:
    """a FULL page composed with sel and the four values -- the independent pixel oracle.

    SEL= and (navanav) VAL0..VAL3 are CFG keys of the payload itself, so this is the page's own
    renderer, not a re-implementation: the oracle is "what a full repaint would have drawn"."""
    key = (sel, tuple(v))
    if key not in ORACLE:
        cfg = T.cfgtxt(FRAMES=1, SEL=sel, VAL0=v[0], VAL1=v[1], VAL2=v[2], VAL3=v[3])
        m = machine(cfg)
        m.entry()
        if m.error:
            raise SystemExit(f"oracle SEL={sel} VAL={v} faulted: {m.error}")
        if kv(m.log(), "sel") != str(sel):
            raise SystemExit(f"oracle SEL={sel}: log says sel={kv(m.log(), 'sel')}")
        ORACLE[key] = frame(m)
    return ORACLE[key]


def without_rects(buf: bytes, rects) -> bytes:
    """the frame with the named rectangles zeroed: equality of two of these == 'nothing else moved'."""
    b = bytearray(buf)
    for r in rects:
        x0, x1 = r["x"]
        y0, y1 = r["y"]
        pad = b"\0" * (4 * (x1 - x0))
        for y in range(y0, y1):
            off = y * 5120 + x0 * 4
            b[off:off + 4 * (x1 - x0)] = pad
    return bytes(b)


def changed_outside(before: bytes, after: bytes, rects):
    """every changed pixel that is NOT inside one of the rectangles"""
    out = []
    for (x, y, _, _) in T.diff_px(before, after):
        if not T.inside_any(x, y, rects):
            out.append((x, y))
    return out


def value_rects(r: int):
    return T.row_rects(r) + [CARD]


def patched(m) -> bool:
    return m.site() != H.FUNNEL_ORIG


# --------------------------------------------------------------------------- EDIT scenarios
def e0_install(payload: bytes) -> None:
    print("E0: an empty card starts in NAV on pages.c's values")
    m = machine(T.cfgtxt(FRAMES=40))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1,
       "mode=NAV (nav_mode 0) and no row locked (nav_edit_row -1)",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    ck(vals(m) == [1, 0, 1, 0], "the four values are pages.c's defaults {1,0,1,0}", str(vals(m)))
    log = m.log()
    ck(kv(log, "mode") == "NAV", "install log mode=NAV", str(kv(log, "mode")))
    ck(kv(log, "val") == "1", "install log val=1 (the selected row's value)", str(kv(log, "val")))
    ck(kv(log, "edits") == "0" and kv(log, "editbands") == "0", "edits=0 editbands=0",
       f"{kv(log, 'edits')}/{kv(log, 'editbands')}")
    ck(frame(m) == page(0, [1, 0, 1, 0]), "the frame is the SEL=0 page with those values")


def e1_set_enters_edit(payload: bytes) -> None:
    print("E1: SET in NAV enters EDIT, locks the row and paints nothing")
    m = machine(T.cfgtxt(FRAMES=40))
    T.write_key(m, 0)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    nrows, _ = T.count_calls(m, "nav_redraw_rows")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    before = frame(m)
    press(m, T.M_SET)
    ck(m.error is None, "the SET exchange finished without fault", m.error or "")
    ck(mode(m) == 1, "nav_mode == EDIT after SET", str(mode(m)))
    ck(ival(m, "nav_edit_row") == 0, "the selected row (0) is locked", str(ival(m, "nav_edit_row")))
    ck(T.sel_of(m) == 0, "the selection did not move", str(T.sel_of(m)))
    ck(vals(m) == [1, 0, 1, 0], "SET alone changes no value", str(vals(m)))
    ck(ival(m, "nav_edits") == 0, "nav_edits == 0", str(ival(m, "nav_edits")))
    ck(frame(m) == before, "entering EDIT wrote not one framebuffer byte")
    ck(nedit[0] == 0 and nrows[0] == 0, "neither repaint path was entered",
       f"{nedit[0]}/{nrows[0]}")
    ck(patched(m), "the hold is still armed (funnel patched)")
    ck(b"when=final" not in m.log(), "no final log yet: the exchange was suppressed")
    press(m, T.M_SET)                                 # confirm (still EDIT -> NAV)
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "a second SET confirms and leaves EDIT")


def e2_edit_step(payload: bytes) -> None:
    print("E2: in EDIT, DOWN changes the value and repaints ONLY the row + the preview card")
    m = machine(T.cfgtxt(FRAMES=40))
    T.write_key(m, 0)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    nread, _ = T.count_reads(m)                       # memory hooks must exist BEFORE the first run
    m.entry()
    f0 = frame(m)
    ck(f0 == page(0, [1, 0, 1, 0]), "the frame before the step is the SEL=0 page")
    press(m, T.M_SET)                                 # NAV -> EDIT row 0
    ck(mode(m) == 1 and nedit[0] == 0, "EDIT entered, still nothing painted")
    write_reads = nread[0]

    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, T.M_DOWN)
    m.wrapper()
    ck(m.error is None, "the value exchange finished without fault", m.error or "")
    ck(vals(m)[0] == 2, "Language 1 -> 2", str(vals(m)[0]))
    ck(mode(m) == 1 and ival(m, "nav_edit_row") == 0, "still EDIT on the locked row 0")
    ck(T.sel_of(m) == 0, "the selection did NOT move (UP/DOWN change the value in EDIT)",
       str(T.sel_of(m)))
    ck(ival(m, "nav_edits") == 1, "nav_edits == 1", str(ival(m, "nav_edits")))
    ck(nedit[0] == 1, "the value step entered nav_redraw_edit exactly once", str(nedit[0]))

    f1 = frame(m)
    ck(f1 == page(0, [2, 0, 1, 0]),
       "the WHOLE frame == a full page composed with Language=2 (pixel for pixel)")
    d = T.diff_px(f0, f1)
    ck(bool(d), f"the value change changed pixels ({len(d)} of {H.SCR_W * H.SCR_H})")
    outside = changed_outside(f0, f1, value_rects(0))
    ck(not outside, "every changed pixel lies inside row(0) or the preview card",
       f"{len(outside)} outside, first {outside[:4]}")
    ck(without_rects(f0, value_rects(0)) == without_rects(f1, value_rects(0)),
       "not one byte outside row(0) + the card changed (rail, top bar, other rows, hint row, gap)")
    in_row = sum(1 for (x, y, _, _) in d if 12 <= x < 480)
    in_card = sum(1 for (x, y, _, _) in d if 492 <= x < 708)
    ck(in_row > 0 and in_card > 0, "the row's value text AND the card both changed",
       f"row={in_row} card={in_card}")

    # the card really is what a full page draws there, and the row too
    ck(T.rect_slice(f1, 492, 708, 86, 438) == T.rect_slice(page(0, [2, 0, 1, 0]), 492, 708, 86, 438),
       "the card rectangle equals the full-page composition")
    ck(T.rect_slice(f1, 12, 480, 86, 172) == T.rect_slice(page(0, [2, 0, 1, 0]), 12, 480, 86, 172),
       "the row(0) rectangle equals the full-page composition")

    # an exchange whose key word does not change enters no repaint path
    idle(m, 4)
    ck(nedit[0] == 1, "four idle exchanges repainted nothing", str(nedit[0]))
    ck(frame(m) == f1, "and the frame did not change")
    ck(nread[0] == write_reads + 6, "the word is still read once per suppressed exchange "
       "(the DOWN press + 4 idle)", f"{nread[0] - write_reads}")

    # a second step in the same EDIT session
    press(m, T.M_DOWN)
    ck(vals(m)[0] == 3 and ival(m, "nav_edits") == 2, "a second DOWN: 2 -> 3 (edits=2)",
       f"{vals(m)[0]}/{ival(m, 'nav_edits')}")
    ck(frame(m) == page(0, [3, 0, 1, 0]), "still the full-page oracle for the new value")

    press(m, T.M_SET)                                 # confirm (value 3 stays)
    press(m, T.M_BACK)                                # BACK in NAV = exit
    log = m.log()
    ck(m.egl == 1 and not patched(m), "the final NAV BACK released the hold", f"egl={m.egl}")
    ck(kv(log, "edits") == "2", "final log edits=2", str(kv(log, "edits")))
    ck(kv(log, "editbands") == str(2 * 9), "final log editbands=18 (two repaints x 9 bands)",
       str(kv(log, "editbands")))
    ck(kv(log, "val") == "3" and kv(log, "mode") == "NAV",
       "final log val=3 mode=NAV", f"{kv(log, 'val')}/{kv(log, 'mode')}")


def e3_back_cancels(payload: bytes) -> None:
    print("E3: BACK in EDIT cancels: the value read at SET comes back, and the exchange stays held")
    m = machine(T.cfgtxt(FRAMES=100, SEL=1))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(T.sel_of(m) == 1, "the page starts on row 1 (Menu style)", str(T.sel_of(m)))
    f_orig = frame(m)
    ck(f_orig == page(1, [1, 0, 1, 0]), "the frame is the SEL=1 page with Menu style=NOVA")
    press(m, T.M_SET)                                 # EDIT row 1
    ck(mode(m) == 1 and ival(m, "nav_edit_row") == 1, "EDIT locks row 1",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    press(m, T.M_DOWN)                                # value 0 -> 1 (Lumix S9)
    ck(vals(m)[1] == 1, "Menu style NOVA -> Lumix S9", str(vals(m)[1]))
    ck(frame(m) == page(1, [1, 1, 1, 0]), "the frame is the full-page oracle for Lumix S9")
    ck(without_rects(f_orig, value_rects(1)) == without_rects(frame(m), value_rects(1)),
       "the step wrote nothing outside row(1) + the card")

    press(m, T.M_BACK)                                # CANCEL
    ck(m.error is None, "the cancelling exchange finished without fault", m.error or "")
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "BACK leaves EDIT without releasing",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    ck(vals(m)[1] == 0, "the value is back to the one read at SET", str(vals(m)[1]))
    ck(frame(m) == f_orig, "the frame is byte-identical to the pre-EDIT frame")
    ck(ival(m, "nav_edits") == 1, "nav_edits counts the step, not the revert", str(ival(m, "nav_edits")))
    ck(m.egl == 0 and patched(m), "the cancelling exchange was still suppressed",
       f"egl={m.egl}")
    ck(T.sel_of(m) == 1, "the selection is still on row 1", str(T.sel_of(m)))

    press(m, T.M_BACK)                                # BACK in NAV = exit
    ck(m.error is None, "the exit exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "BACK in NAV really swapped", f"egl={m.egl}")
    ck(not patched(m), "the funnel is back to its original bytes")
    log = m.log()
    ck(b"when=final verdict=HOOKED-THEN-RELEASED" in log, "final log written")
    ck(kv(log, "mode") == "NAV" and kv(log, "val") == "0" and kv(log, "edits") == "1",
       "final log mode=NAV val=0 edits=1", f"{kv(log, 'mode')}/{kv(log, 'val')}/{kv(log, 'edits')}")
    ck(kv(log, "editbands") == str(2 * 9), "two repaints (the step and the revert) = 18 bands",
       str(kv(log, "editbands")))


def e4_nav_back_exits(payload: bytes) -> None:
    print("E4: BACK in NAV exits through novahold's release path and touches no value")
    m = machine(T.cfgtxt(FRAMES=1000))
    T.write_key(m, 0)
    m.entry()
    before = vals(m)
    press(m, T.M_BACK)
    ck(m.error is None, "the exit exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "the exchange that saw BACK really swapped",
       f"egl={m.egl} submit={m.submit}")
    ck(not patched(m), "the funnel's 4 original bytes are back")
    ck(vals(m) == before, "no value changed", str(vals(m)))
    ck(mode(m) == 0, "the mode stayed NAV")
    log = m.log()
    ck(kv(log, "frames") == "2" and kv(log, "suppressed") == "1", "frames=2 suppressed=1",
       f"{kv(log, 'frames')}/{kv(log, 'suppressed')}")
    ck(kv(log, "keys") == "1", "keys=1 (only BACK)", str(kv(log, "keys")))


def e5_every_row(payload: bytes) -> None:
    print("E5: a value step on every row repaints only that row + the card (the oracle for each value)")
    for r in range(4):
        cfg = T.cfgtxt(FRAMES=20, SEL=r)
        m = machine(cfg)
        T.write_key(m, 0)
        m.entry()
        f0 = frame(m)
        ck(m.error is None, f"row {r}: entry finished without fault", m.error or "")
        ck(frame(m) == page(r, [1, 0, 1, 0]), f"row {r}: frame is the SEL={r} page")
        press(m, T.M_SET)
        ck(mode(m) == 1 and ival(m, "nav_edit_row") == r, f"row {r}: EDIT locks row {r}",
           f"{mode(m)}/{ival(m, 'nav_edit_row')}")
        press(m, T.M_DOWN)
        want = [1, 0, 1, 0]
        want[r] = (want[r] + 1) % (20 if r == 0 else 2 if r in (1, 2) else 4)
        ck(vals(m) == want, f"row {r}: value {r} cycled 1 -> {want[r]}", str(vals(m)))
        ck(frame(m) == page(r, want), f"row {r}: whole frame == the full-page oracle for {want}")
        d = T.diff_px(f0, frame(m))
        out = changed_outside(f0, frame(m), value_rects(r))
        ck(not out, f"row {r}: every changed pixel is inside row({r}) or the card",
           f"{len(out)} outside")
        ck(without_rects(f0, value_rects(r)) == without_rects(frame(m), value_rects(r)),
           f"row {r}: nothing else in the raster moved")
        for other in range(4):
            if other == r:
                continue
            a = T.rect_slice(f0, 12, 480, 86 + other * 86, 86 + (other + 1) * 86)
            b = T.rect_slice(frame(m), 12, 480, 86 + other * 86, 86 + (other + 1) * 86)
            ck(a == b, f"row {r}: row {other} is byte-identical")
        ck(len(d) > 0, f"row {r}: the step changed pixels", str(len(d)))
        press(m, T.M_BACK)                            # cancel, then exit
        press(m, T.M_BACK)


def e6_keyaddr_zero(payload: bytes) -> None:
    print("E6: KEYADDR=0 is the static page (no key read, no mode change, novahold's pixels)")
    cfg = T.cfgtxt(FRAMES=5, INTACT=1, KEYADDR=0)
    m = machine(cfg)
    T.write_key(m, T.M_SET)                           # a key exists, but KEYADDR=0 must not read it
    nread, _ = T.count_reads(m)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    f0 = frame(m)
    for mask in (T.M_SET, T.M_DOWN, T.M_UP, T.M_SET, T.M_BACK):
        T.write_key(m, 0)
        m.wrapper()
        T.write_key(m, mask)
        m.wrapper()
    ck(m.error is None, "the whole session finished without fault", m.error or "")
    ck(nread[0] == 0, "not one read of the key word", str(nread[0]))
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "the mode never left NAV")
    ck(vals(m) == [1, 0, 1, 0], "no value changed", str(vals(m)))
    ck(nedit[0] == 0, "the edit repaint path was never entered", str(nedit[0]))
    ck(frame(m) == f0, "not one framebuffer byte changed")

    base = T.machine(NOVAHOLD, cfg)                   # novahold's own binary, same CFG
    base.entry()
    for _ in range(10):
        base.wrapper()
    ck(base.error is None, "novahold baseline finished without fault", base.error or "")
    ck(frame(m) == base.rd(H.FB_A, T.FRAME), "the frozen frame is byte-identical to novahold's")
    ck(m.rd(H.FB_B, T.FRAME) == base.rd(H.FB_B, T.FRAME), "the back buffer too (no copy either way)")
    log = m.log()
    ck(kv(log, "keyaddr") == "0x00000000" and kv(log, "keyreads") == "0", "log keyaddr=0 keyreads=0",
       f"{kv(log, 'keyaddr')}/{kv(log, 'keyreads')}")
    ck(kv(log, "mode") == "NAV" and kv(log, "edits") == "0", "log mode=NAV edits=0")
    bands = [kv(log, "h%d" % i) for i in range(10)]
    ck(bands == [kv(base.log(), "h%d" % i) for i in range(10)],
       "all ten per-band hashes equal novahold's", str(bands[:2]))


def e7_set_confirms(payload: bytes) -> None:
    print("E7: SET in EDIT confirms (value stays, mode returns, confirming paints nothing)")
    m = machine(T.cfgtxt(FRAMES=100))
    T.write_key(m, 0)
    m.entry()
    # a cancel with nothing changed must not repaint and must not release
    f_pre = frame(m)
    press(m, T.M_SET)
    press(m, T.M_BACK)
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "SET then BACK leaves EDIT")
    ck(frame(m) == f_pre, "nothing changed, so the cancel repainted nothing")
    ck(ival(m, "nav_edits") == 0 and m.egl == 0, "no edit, no release",
       f"edits={ival(m, 'nav_edits')} egl={m.egl}")
    press(m, T.M_SET)
    press(m, T.M_DOWN)
    f = frame(m)
    ck(vals(m)[0] == 2, "value is 2 before confirming", str(vals(m)[0]))
    press(m, T.M_SET)
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "SET leaves EDIT", str(mode(m)))
    ck(vals(m)[0] == 2, "the confirmed value stays", str(vals(m)[0]))
    ck(frame(m) == f, "confirming painted nothing")
    press(m, T.M_DOWN)                                # NAV move again
    ck(T.sel_of(m) == 1, "UP/DOWN move the selection again after confirming", str(T.sel_of(m)))
    ck(vals(m)[0] == 2, "the selection move changed no value", str(vals(m)))
    # a NAV move repaints the two rows only (the card follows the SELECTION on the next value step,
    # which is novanav's documented two-row contract -- see reports/novanav.md 6.1)
    ck(T.rows_equal(frame(m), page(1, [2, 0, 1, 0]), [0, 1]),
       "the moved rows (0 and 1) are pixel-identical to the full-page oracle")
    ck(without_rects(f, T.row_rects(0, 1)) == without_rects(frame(m), T.row_rects(0, 1)),
       "nothing outside the two moved rows was rewritten")
    press(m, T.M_BACK)
    ck(m.egl == 1 and not patched(m), "BACK in NAV exits", f"egl={m.egl}")
    log = m.log()
    ck(kv(log, "edits") == "1" and kv(log, "val") == "0",
       "log edits=1 val=0 (row 1's value after the move)", f"{kv(log, 'edits')}/{kv(log, 'val')}")


def e8_set_mask_zero(payload: bytes) -> None:
    print("E8: KEY_SET=0 switches SET off (no EDIT ever starts)")
    m = machine(T.cfgtxt(FRAMES=20, KEY_SET=0))
    T.write_key(m, 0)
    nred, _ = T.count_calls(m, "nav_redraw_edit")
    m.entry()
    f0 = frame(m)
    press(m, T.M_SET)
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "SET with mask 0 does not enter EDIT")
    ck(frame(m) == f0, "and paints nothing")
    ck(nred[0] == 0, "the edit repaint path was not entered", str(nred[0]))
    press(m, T.M_DOWN)
    ck(T.sel_of(m) == 1, "DOWN still moves the selection (NAV unaffected)", str(T.sel_of(m)))
    ck(vals(m) == [1, 0, 1, 0], "and changes no value", str(vals(m)))
    log = m.log()
    ck(kv(log, "m_set") == "0x00000000", "the log prints the overridden mask", kv(log, "m_set"))


def e9_key_read_only(payload: bytes) -> None:
    print("E9: the key word is READ, never written, across a session full of edits")
    m = machine(T.cfgtxt(FRAMES=100))
    nwrite = [0]

    def on_write(uc, access, address, size, value, user):
        nwrite[0] += 1

    m.uc.hook_add(T.UC_HOOK_MEM_WRITE, on_write, begin=T.KEYPAGE, end=T.KEYPAGE + 0xFFF)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    press(m, T.M_SET)                                 # EDIT
    press(m, T.M_DOWN)                                # 1 -> 2
    press(m, T.M_SET)                                 # confirm
    press(m, T.M_SET)                                 # EDIT again (same row)
    press(m, T.M_DOWN)                                # 2 -> 3
    press(m, T.M_BACK)                                # cancel -> 2
    press(m, T.M_BACK)                                # exit
    ck(m.error is None, "the whole session finished without fault", m.error or "")
    ck(nwrite[0] == 0, "not one write to the key word (or its page)", f"writes={nwrite[0]}")
    log = m.log()
    ck(kv(log, "keys") == "7", "keys=7 (SET,DOWN,SET,SET,DOWN,BACK,BACK)", str(kv(log, "keys")))
    ck(kv(log, "mode") == "NAV", "final log mode=NAV", str(kv(log, "mode")))
    ck(kv(log, "val") == "2", "final log val=2 (the cancelled step was reverted)", str(kv(log, "val")))
    ck(kv(log, "edits") == "2", "final log edits=2", str(kv(log, "edits")))
    ck(kv(log, "editbands") == str(3 * 9), "final log editbands=27 (two steps + the revert)",
       str(kv(log, "editbands")))
    ck(kv(log, "m_set") == "0x00001000" and kv(log, "m_back") == "0x00000080",
       "the measured SET/BACK masks are in force", f"{kv(log, 'm_set')}/{kv(log, 'm_back')}")
    ck(m.egl == 1 and not patched(m), "the final BACK exited normally")


def e10_intact_after_edit(payload: bytes) -> None:
    print("E10: a value step does not fake third-party damage (INTACT stays clean)")
    m = machine(T.cfgtxt(FRAMES=40, INTACT=1))
    T.write_key(m, 0)
    m.entry()
    press(m, T.M_SET)
    press(m, T.M_DOWN)                                # one repaint of 9 bands
    idle(m, 9)                                        # the INTACT sampler runs every 8th exchange
    press(m, T.M_BACK)                                # cancel
    press(m, T.M_BACK)                                # exit
    ck(m.error is None, "the session finished without fault", m.error or "")
    log = m.log()
    ck(kv(log, "repairs") == "0", "repairs=0 (no band was re-composed as damage)", str(kv(log, "repairs")))
    ck(kv(log, "rep_bands") == "0", "rep_bands=0", str(kv(log, "rep_bands")))
    intact, total = kv(log, "intact").split("/")
    ck(intact == total and int(total) > 0, "every INTACT sample found the frame whole",
       f"{intact}/{total}")


def e11_cycles(payload: bytes) -> None:
    print("E11: every list cycles and wraps at both ends (20 / 2 / 2 / 4)")
    cases = [(0, 20), (1, 2), (2, 2), (3, 4)]
    for r, n in cases:
        cfg = T.cfgtxt(FRAMES=200, SEL=r) + ("VAL%d=0\n" % r).encode()
        m = machine(cfg)
        T.write_key(m, 0)
        m.entry()
        ck(m.error is None, f"row {r}: entry finished without fault", m.error or "")
        ck(vals(m)[r] == 0, f"row {r}: starts on value 0", str(vals(m)[r]))
        press(m, T.M_SET)
        press(m, T.M_UP)                              # UP at the first entry wraps to the last
        want = [1, 0, 1, 0]
        want[r] = n - 1
        ck(vals(m) == want, f"row {r}: UP from 0 wraps to {n - 1}", str(vals(m)))
        ck(frame(m) == page(r, want), f"row {r}: the wrapped value is the full-page oracle")
        press(m, T.M_DOWN)                            # DOWN at the last entry wraps to 0
        want[r] = 0
        ck(vals(m) == want, f"row {r}: DOWN from {n - 1} wraps to 0", str(vals(m)))
        ck(frame(m) == page(r, want), f"row {r}: the wrap back is the full-page oracle again")
        press(m, T.M_DOWN)
        want[r] = 1
        ck(vals(m) == want, f"row {r}: DOWN from 0 goes to 1", str(vals(m)))
        press(m, T.M_BACK)                            # cancel (restores 0)
        ck(vals(m)[r] == 0, f"row {r}: the cancel puts the first value back", str(vals(m)[r]))
        press(m, T.M_BACK)                            # exit
        ck(m.egl == 1 and not patched(m), f"row {r}: the hold was released", f"egl={m.egl}")


def e12_value_sweep(payload: bytes) -> None:
    print("E12: every value of row 0 and row 3 lands on the full-page oracle (no card overflow)")
    plans = [(0, [0, 1, 2, 5, 6, 10, 17, 19], 20), (3, [0, 1, 2, 3], 4)]
    for r, targets, n in plans:
        for v in targets:
            start = (v - 1) % n
            cfg = T.cfgtxt(FRAMES=20, SEL=r) + ("VAL%d=%d\n" % (r, start)).encode()
            m = machine(cfg)
            T.write_key(m, 0)
            m.entry()
            f0 = frame(m)
            ck(m.error is None, f"row {r} val {v}: entry finished without fault", m.error or "")
            press(m, T.M_SET)
            press(m, T.M_DOWN)
            want = [1, 0, 1, 0]
            want[r] = v
            ck(vals(m) == want, f"row {r} val {v}: the step landed on {v}", str(vals(m)))
            ck(frame(m) == page(r, want),
               f"row {r} val {v}: whole frame == the full-page oracle")
            out = changed_outside(f0, frame(m), value_rects(r))
            ck(not out, f"row {r} val {v}: nothing outside the row/card rectangles changed",
               f"{len(out)} outside")
            press(m, T.M_BACK)
            press(m, T.M_BACK)


# --------------------------------------------------------------------------- E13
def e13_page_keys_only_in_nav(payload: bytes) -> None:
    print("E13: KEY_PREV/KEY_NEXT in EDIT are IGNORED (no page, no pixels); the same masks flip in NAV")
    cfg = T.cfgtxt(FRAMES=200, HOLD=60000, KEY_PREV="0x40", KEY_NEXT="0x20")
    m = machine(cfg)
    T.write_key(m, 0)
    ncomp, _ = T.count_calls(m, "compose")
    nrow, _ = T.count_calls(m, "nav_redraw_rows")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(page_of(m) == 0 and mode(m) == 0, "starts on page 0 in NAV", f"{page_of(m)}/{mode(m)}")
    f0 = frame(m)
    c0, r0 = ncomp[0], nrow[0]

    press(m, T.M_SET)                                  # NAV -> EDIT on row 0
    ck(mode(m) == 1, "SET entered EDIT", str(mode(m)))
    ck(page_of(m) == 0, "and did not change the page", str(page_of(m)))
    ck(frame(m) == f0, "entering EDIT painted nothing")

    press(m, 0x20)                                     # NEXT in EDIT: must be ignored
    ck(page_of(m) == 0, "KEY_NEXT in EDIT: ui_page stays 0", str(page_of(m)))
    ck(mode(m) == 1, "KEY_NEXT in EDIT: the mode stays EDIT", str(mode(m)))
    ck(frame(m) == f0, "KEY_NEXT in EDIT: not one framebuffer byte changed")
    press(m, 0x40)                                     # PREV in EDIT: must be ignored too
    ck(page_of(m) == 0, "KEY_PREV in EDIT: ui_page stays 0", str(page_of(m)))
    ck(mode(m) == 1, "KEY_PREV in EDIT: the mode stays EDIT", str(mode(m)))
    ck(frame(m) == f0, "KEY_PREV in EDIT: not one framebuffer byte changed")
    ck(ncomp[0] == c0 and nrow[0] == r0,
       "neither compose() nor nav_redraw_rows() ran for the two blocked keys",
       f"compose {ncomp[0]}-{c0}, rows {nrow[0]}-{r0}")

    press(m, T.M_UP)                                   # the locked row still edits
    ck(ival(m, "v_lang") == 0, "UP in EDIT still changes the locked row (1 -> 0)",
       str(ival(m, "v_lang")))
    press(m, T.M_SET)                                  # confirm
    ck(mode(m) == 0, "SET confirmed: back to NAV", str(mode(m)))

    press(m, 0x20)                                     # the SAME mask now really flips
    ck(page_of(m) == 1, "the same KEY_NEXT mask flips the page in NAV (the gate is the mode)",
       str(page_of(m)))
    ck(ncomp[0] == c0 + 1, "the NAV flip recomposed the page exactly once",
       f"{ncomp[0]} vs {c0}")
    press(m, T.M_BACK)                                 # release
    log = m.log()
    ck(m.egl == 1, "BACK released the hold", f"egl={m.egl}")
    ck(kv(log, "pageblocked") == "2", "final log pageblocked=2 (both EDIT presses were seen and blocked)",
       str(kv(log, "pageblocked")))
    ck(kv(log, "pagesw") == "1", "final log pagesw=1 (only the NAV flip counted)", str(kv(log, "pagesw")))
    ck(kv(log, "page") == "1" and kv(log, "pages") == "6",
       "final log page=1 pages=6", f"{kv(log, 'page')}/{kv(log, 'pages')}")
    ck(kv(log, "m_prev") == "0x00000040" and kv(log, "m_next") == "0x00000020",
       "final log names the configured masks", f"{kv(log, 'm_prev')}/{kv(log, 'm_next')}")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD, NOVAHOLD
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    ap.add_argument("--novahold", default=str(T.NOVAHOLD_BIN))
    args = ap.parse_args()

    PAYLOAD = Path(args.bin).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    NOVAHOLD = Path(args.novahold).read_bytes()
    if NOVAHOLD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.novahold)

    T.SYMS = T.load_syms(Path(args.readelf))
    for need in ("ui_nav_sel", "nav_redraw_rows", "ui_draw_row", "ui_set_selected_row",
                 "nav_redraw_edit", "nav_key", "ui_draw_preview", "ui_value_set", "ui_value_count"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}: the build did not produce it")
    for need in STATE_SYMS + VAL_SYMS:
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}")

    print(f"payload  {args.bin} ({len(PAYLOAD)} B)")
    print(f"baseline {args.novahold} ({len(NOVAHOLD)} B)")
    print(f"nav_mode=0x{T.SYMS['nav_mode'][0]:08X}  nav_edit_row=0x{T.SYMS['nav_edit_row'][0]:08X}  "
          f"nav_edits=0x{T.SYMS['nav_edits'][0]:08X}  nav_redraw_edit=0x{T.SYMS['nav_redraw_edit'][0] & ~1:08X}"
          f"(+{T.SYMS['nav_redraw_edit'][1]})  key block 0x{T.KEYBLK:08X}\n")

    t0 = time.time()
    # novanav's interaction contract, unchanged: the EDIT mode must not disturb NAV
    for fn in (T.k1_navigate, T.k2_no_redraw, T.k3_two_rows):
        fn(PAYLOAD)
        print()
    T.k4_keyaddr_zero(PAYLOAD, NOVAHOLD)
    print()
    for fn in (T.k5_back_releases, T.k6_hold_releases, T.k7_bad_keyaddr, T.k8_masks_zero):
        fn(PAYLOAD)
        print()
    T.k10_cfg_overrides(PAYLOAD)
    print()
    # the EDIT contract (E9 replaces k9: its fixed sequence ends in a BACK that is now a cancel)
    for fn in (e0_install, e1_set_enters_edit, e2_edit_step, e3_back_cancels, e4_nav_back_exits,
               e5_every_row, e6_keyaddr_zero, e7_set_confirms, e8_set_mask_zero, e9_key_read_only,
               e10_intact_after_edit, e11_cycles, e12_value_sweep, e13_page_keys_only_in_nav):
        fn(PAYLOAD)
        print()

    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
