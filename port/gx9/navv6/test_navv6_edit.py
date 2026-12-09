#!/usr/bin/env python3
"""test_navv6_edit.py -- the navv6 EDIT contract: SET/UP/DOWN/BACK on the real payload, plus the
read-only Language row navv6 introduced.

navv6 provenance: this is a rewrite of navv4's test_navv4_edit.py against navv6's page model, not a
copy.  navv4's suite assumed page 0 row 0 was a 20-value Language row and used it for every EDIT
scenario; navv6 makes that row read-only (one value, SET is a no-op), so those scenarios now use
row 1 (Menu style, 2 values) and the old row-0 cases became explicit read-only assertions.  The
generic navanav key contract (K1-K3) is still imported from the shared harness and runs unchanged;
K4 is re-based because navv6 page 0 deliberately differs from novahold's by one row.

  K1..K3  novanav's navigation contract on this payload: moves, no redraw when nothing changes,
          two-row repaint rectangles (the shared suite, unchanged).
  K4      KEYADDR=0: novahold's pixels and counters, except inside the Language row / preview card;
          no key-word read; band hashes differ only for the bands that cover those rectangles.
  E0      an empty card starts in NAV with the model's defaults {Language=0, style=0, guide=1, accent=0}.
  E1      the Language row is READ-ONLY: SET changes no mode, no value, no pixel, and writes no card
          file; BACK still exits through novahold's release path.
  E2      SET on row 1 enters EDIT (locks row 1, paints nothing); DOWN changes the value and repaints
          ONLY row(1) + the preview card; the frame is the full-page oracle with style=1.
  E3      BACK in EDIT cancels: the value read at SET comes back, frame restored, the hold stays.
  E4      KEY_PREV/KEY_NEXT are ignored in EDIT (page, pixels and both repaint paths unchanged;
          pageblocked=2) but flip the page in NAV (pagesw=1); the model is nine pages.
  E5      every editable row cycles and wraps at both ends (row 1: 2, row 2: 2, row 3: 4); row 0
          cannot be edited at all.
  E6      KEY_SET=0 switches SET off: no EDIT ever starts, DOWN still moves the selection.
  E7      the key word is READ ONLY for a whole session of edits (memory-write hook: 0 writes), and
          the final log carries mode= / val= / edits= / editbands=.
  E8      editing a CONTENT page (Looks, page 6) is memory-only: the value changes, the row+card
          repaint, and NO a:\\NOVAUI.CFG is written (the store owns page 0 only).

usage: python port/gx9/navv6/test_navv6_edit.py [--bin out/GX9LDR_NAVV6.BIN]
                                               [--readelf port/gx9/navv6/out/navanav.readelf.txt]
                                               [--novahold out/GX9LDR_NOVAHOLD.BIN]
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

PREVIEW_X, PREVIEW_Y, PREVIEW_W, PREVIEW_H = 492, 86, 216, 352
CARD = {"x": (PREVIEW_X, PREVIEW_X + PREVIEW_W), "y": (PREVIEW_Y, PREVIEW_Y + PREVIEW_H)}

PAYLOAD = b""
NOVAHOLD = b""
ORACLE: dict[tuple, bytes] = {}

VAL_SYMS = ("v_lang", "v_style", "v_guide", "v_accent")
STATE_SYMS = ("nav_mode", "nav_edit_row", "nav_edits", "nav_fullval")

# navv6 defaults: the Language row is read-only, its only value is 0.
DEF = [0, 0, 1, 0]
NPAGES = 9
STORE_PATH = b"a:" + b"\\" + b"NOVAUI.CFG"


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


def store(m) -> bytes:
    b = m.files.get(STORE_PATH)
    return bytes(b) if b else b""


def page(sel: int, v) -> bytes:
    """a FULL page composed with sel and the four values -- the payload's own renderer is the oracle."""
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
    print("E0: an empty card starts in NAV on the model's values {0,0,1,0}")
    m = machine(T.cfgtxt(FRAMES=40))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1,
       "mode=NAV (nav_mode 0) and no row locked (nav_edit_row -1)",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    ck(vals(m) == DEF, "the four values are the model's defaults {0,0,1,0}", str(vals(m)))
    log = m.log()
    ck(kv(log, "mode") == "NAV", "install log mode=NAV", str(kv(log, "mode")))
    ck(kv(log, "val") == "0", "install log val=0 (the selected row's only value)", str(kv(log, "val")))
    ck(kv(log, "rows") == "4" and kv(log, "pages") == str(NPAGES),
       "the log names the page model (rows=4 pages=9)", f"{kv(log, 'rows')}/{kv(log, 'pages')}")
    ck(kv(log, "edits") == "0" and kv(log, "editbands") == "0", "edits=0 editbands=0",
       f"{kv(log, 'edits')}/{kv(log, 'editbands')}")
    ck(frame(m) == page(0, DEF), "the frame is the SEL=0 page with those values")


def e1_language_readonly(payload: bytes) -> None:
    print("E1: the Language row is read-only -- SET changes nothing and writes no file")
    m = machine(T.cfgtxt(FRAMES=100))
    T.write_key(m, 0)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    before = frame(m)
    press(m, T.M_SET)
    ck(m.error is None, "the SET exchange finished without fault", m.error or "")
    ck(mode(m) == 0, "nav_mode stays NAV (SET does not enter EDIT on a one-value row)", str(mode(m)))
    ck(ival(m, "nav_edit_row") == -1, "no row was locked", str(ival(m, "nav_edit_row")))
    ck(vals(m) == DEF, "no value changed", str(vals(m)))
    ck(ival(m, "nav_edits") == 0 and nedit[0] == 0, "the edit repaint path was never entered",
       f"{ival(m, 'nav_edits')}/{nedit[0]}")
    ck(frame(m) == before, "not one framebuffer byte changed")
    ck(patched(m), "the hold is still armed (funnel patched)")
    ck(b"when=final" not in m.log(), "no final log yet: the exchange was suppressed")
    press(m, T.M_BACK)
    ck(m.error is None, "the exit exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "BACK in NAV released the hold and really swapped",
       f"egl={m.egl} submit={m.submit}")
    ck(not patched(m), "the funnel's original bytes are back")
    ck(store(m) == b"", "an empty card with no confirm wrote no NOVAUI.CFG", repr(store(m))[:40])
    ck(kv(m.log(), "keys") == "2", "final log keys=2 (the no-op SET is still a key event; BACK exits)",
       str(kv(m.log(), "keys")))


def e2_edit_step(payload: bytes) -> None:
    print("E2: SET on row 1 enters EDIT; DOWN changes the value and repaints ONLY row(1) + the card")
    m = machine(T.cfgtxt(FRAMES=100, SEL=1))
    T.write_key(m, 0)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    f0 = frame(m)
    ck(f0 == page(1, DEF), "the start frame is the SEL=1 page")
    press(m, T.M_SET)                                 # NAV -> EDIT row 1
    ck(mode(m) == 1, "nav_mode == EDIT after SET", str(mode(m)))
    ck(ival(m, "nav_edit_row") == 1, "the selected row (1) is locked", str(ival(m, "nav_edit_row")))
    ck(T.sel_of(m) == 1, "the selection did not move", str(T.sel_of(m)))
    ck(vals(m) == DEF, "SET alone changes no value", str(vals(m)))
    ck(nedit[0] == 0 and frame(m) == f0, "entering EDIT wrote not one framebuffer byte")

    press(m, T.M_DOWN)                                # value 0 -> 1 (Menu style NOVA -> Lumix S9)
    ck(m.error is None, "the value exchange finished without fault", m.error or "")
    ck(vals(m) == [0, 1, 1, 0], "Menu style 0 -> 1", str(vals(m)))
    ck(mode(m) == 1 and ival(m, "nav_edit_row") == 1, "still EDIT on the locked row 1")
    ck(T.sel_of(m) == 1, "the selection did NOT move (UP/DOWN change the value in EDIT)",
       str(T.sel_of(m)))
    ck(ival(m, "nav_edits") == 1, "nav_edits == 1", str(ival(m, "nav_edits")))
    ck(nedit[0] == 1, "the value step entered nav_redraw_edit exactly once", str(nedit[0]))

    f1 = frame(m)
    ck(f1 == page(1, [0, 1, 1, 0]),
       "the WHOLE frame == a full page composed with Menu style=1 (pixel for pixel)")
    d = T.diff_px(f0, f1)
    ck(bool(d), f"the value change changed pixels ({len(d)} of {H.SCR_W * H.SCR_H})")
    outside = changed_outside(f0, f1, value_rects(1))
    ck(not outside, "every changed pixel lies inside row(1) or the preview card",
       f"{len(outside)} outside, first {outside[:4]}")
    ck(without_rects(f0, value_rects(1)) == without_rects(f1, value_rects(1)),
       "not one byte outside row(1) + the card changed (rail, top bar, other rows, hint row, gap)")
    in_row = sum(1 for (x, y, _, _) in d if 12 <= x < 480)
    in_card = sum(1 for (x, y, _, _) in d if 492 <= x < 708)
    ck(in_row > 0 and in_card > 0, "the row's value text AND the card both changed",
       f"row={in_row} card={in_card}")

    press(m, T.M_SET)                                 # confirm (value 1 stays)
    ck(mode(m) == 0 and ival(m, "nav_edit_row") == -1, "a second SET confirms and leaves EDIT")
    ck(vals(m)[1] == 1 and frame(m) == f1, "the confirmed value stays and confirming paints nothing")

    press(m, T.M_BACK)                                # BACK in NAV = exit
    log = m.log()
    ck(m.egl == 1 and not patched(m), "the final NAV BACK released the hold", f"egl={m.egl}")
    ck(kv(log, "edits") == "1", "final log edits=1", str(kv(log, "edits")))
    ck(kv(log, "editbands") == str(9), "final log editbands=9 (one repaint x 9 bands)",
       str(kv(log, "editbands")))
    ck(kv(log, "val") == "1" and kv(log, "mode") == "NAV",
       "final log val=1 mode=NAV", f"{kv(log, 'val')}/{kv(log, 'mode')}")


def e3_back_cancels(payload: bytes) -> None:
    print("E3: BACK in EDIT cancels: the value read at SET comes back, and the exchange stays held")
    m = machine(T.cfgtxt(FRAMES=100, SEL=1))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    f_orig = frame(m)
    ck(f_orig == page(1, DEF), "the frame is the SEL=1 page")
    press(m, T.M_SET)
    ck(mode(m) == 1 and ival(m, "nav_edit_row") == 1, "EDIT locks row 1",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    press(m, T.M_DOWN)
    ck(vals(m)[1] == 1, "Menu style NOVA -> Lumix S9", str(vals(m)[1]))
    ck(frame(m) == page(1, [0, 1, 1, 0]), "the frame is the full-page oracle for Lumix S9")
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

    press(m, T.M_BACK)                                # BACK in NAV = exit
    ck(m.error is None, "the exit exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "BACK in NAV really swapped", f"egl={m.egl}")
    ck(not patched(m), "the funnel is back to its original bytes")
    log = m.log()
    ck(b"when=final verdict=HOOKED" in log, "final log written")
    ck(kv(log, "mode") == "NAV" and kv(log, "val") == "0" and kv(log, "edits") == "1",
       "final log mode=NAV val=0 edits=1", f"{kv(log, 'mode')}/{kv(log, 'val')}/{kv(log, 'edits')}")
    ck(kv(log, "editbands") == str(2 * 9), "two repaints (the step and the revert) = 18 bands",
       str(kv(log, "editbands")))
    ck(store(m) == b"", "a cancelled edit writes no card file", repr(store(m))[:40])


def e4_page_keys_only_in_nav(payload: bytes) -> None:
    print("E4: KEY_PREV/KEY_NEXT in EDIT are IGNORED (no page, no pixels); the same masks flip in NAV")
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

    press(m, T.M_DOWN)                                 # NAV: select row 1 (editable)
    ck(T.sel_of(m) == 1, "NAV move selects row 1", str(T.sel_of(m)))
    f_sel = frame(m)
    press(m, T.M_SET)                                  # NAV -> EDIT on row 1
    ck(mode(m) == 1, "SET entered EDIT", str(mode(m)))
    ck(page_of(m) == 0, "and did not change the page", str(page_of(m)))
    ck(frame(m) == f_sel, "entering EDIT painted nothing")
    c1, r1 = ncomp[0], nrow[0]

    press(m, 0x20)                                     # NEXT in EDIT: must be ignored
    ck(page_of(m) == 0, "KEY_NEXT in EDIT: ui_page stays 0", str(page_of(m)))
    ck(mode(m) == 1, "KEY_NEXT in EDIT: the mode stays EDIT", str(mode(m)))
    ck(frame(m) == f_sel, "KEY_NEXT in EDIT: not one framebuffer byte changed")
    press(m, 0x40)                                     # PREV in EDIT: must be ignored too
    ck(page_of(m) == 0, "KEY_PREV in EDIT: ui_page stays 0", str(page_of(m)))
    ck(mode(m) == 1, "KEY_PREV in EDIT: the mode stays EDIT", str(mode(m)))
    ck(frame(m) == f_sel, "KEY_PREV in EDIT: not one framebuffer byte changed")
    ck(ncomp[0] == c1 and nrow[0] == r1,
       "neither compose() nor nav_redraw_rows() ran for the two blocked keys",
       f"compose {ncomp[0]}-{c1}, rows {nrow[0]}-{r1}")

    press(m, T.M_UP)                                   # the locked row still edits (0 wraps to 1)
    ck(ival(m, "v_style") == 1, "UP in EDIT changes the locked row (0 wraps to 1)",
       str(ival(m, "v_style")))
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
    ck(kv(log, "page") == "1" and kv(log, "pages") == str(NPAGES),
       "final log page=1 pages=%d" % NPAGES, f"{kv(log, 'page')}/{kv(log, 'pages')}")
    ck(kv(log, "m_prev") == "0x00000040" and kv(log, "m_next") == "0x00000020",
       "final log names the configured masks", f"{kv(log, 'm_prev')}/{kv(log, 'm_next')}")


def e5_every_row(payload: bytes) -> None:
    print("E5: every editable row cycles and wraps at both ends (2 / 2 / 4); row 0 cannot be edited")
    for r, n in ((1, 2), (2, 2), (3, 4)):
        # VAL0..VAL3 set all four rows to 0 explicitly (row 2's model default is 1); the expected
        # frame is then the payload's own full composition with that same vector.
        start = list(DEF)
        start[r] = 0                       # the one VALn the CFG overrides
        cfg = T.cfgtxt(FRAMES=200, SEL=r) + ("VAL%d=0\n" % r).encode()
        m = machine(cfg)
        T.write_key(m, 0)
        m.entry()
        ck(m.error is None, f"row {r}: entry finished without fault", m.error or "")
        ck(vals(m)[r] == 0, f"row {r}: starts on value 0", str(vals(m)[r]))
        ck(frame(m) == page(r, start), f"row {r}: frame is the SEL={r} page")
        press(m, T.M_SET)
        ck(mode(m) == 1 and ival(m, "nav_edit_row") == r, f"row {r}: EDIT locks row {r}",
           f"{mode(m)}/{ival(m, 'nav_edit_row')}")
        press(m, T.M_UP)                              # UP at the first entry wraps to the last
        want = list(start)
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

    # row 0: SET never enters EDIT, so there is no value to cycle
    m = machine(T.cfgtxt(FRAMES=60, SEL=0))
    T.write_key(m, 0)
    m.entry()
    f0 = frame(m)
    press(m, T.M_SET)                                 # no-op on the read-only row
    press(m, T.M_DOWN)                                # NAV move to row 1 (UP at 0 is clamped)
    press(m, T.M_UP)                                  # and back to row 0
    ck(mode(m) == 0 and ival(m, "nav_edits") == 0, "row 0: no EDIT and no edit ever happened",
       f"{mode(m)}/{ival(m, 'nav_edits')}")
    ck(vals(m) == DEF and frame(m) == f0, "row 0: no value and no pixel changed", str(vals(m)))
    press(m, T.M_BACK)
    ck(m.egl == 1, "row 0: BACK still exits", f"egl={m.egl}")


def e6_set_mask_zero(payload: bytes) -> None:
    print("E6: KEY_SET=0 switches SET off (no EDIT ever starts)")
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
    ck(vals(m) == DEF, "and changes no value", str(vals(m)))
    ck(kv(m.log(), "m_set") == "0x00000000", "the log prints the overridden mask", kv(m.log(), "m_set"))


def e7_key_read_only(payload: bytes) -> None:
    print("E7: the key word is READ, never written, across a session full of edits")
    m = machine(T.cfgtxt(FRAMES=100, SEL=1))
    nwrite = [0]

    def on_write(uc, access, address, size, value, user):
        nwrite[0] += 1

    m.uc.hook_add(T.UC_HOOK_MEM_WRITE, on_write, begin=T.KEYPAGE, end=T.KEYPAGE + 0xFFF)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    press(m, T.M_SET)                                 # EDIT row 1
    press(m, T.M_DOWN)                                # 0 -> 1
    press(m, T.M_SET)                                 # confirm
    press(m, T.M_SET)                                 # EDIT again (same row)
    press(m, T.M_DOWN)                                # 1 -> 0
    press(m, T.M_BACK)                                # cancel -> 1
    press(m, T.M_BACK)                                # exit
    ck(m.error is None, "the whole session finished without fault", m.error or "")
    ck(nwrite[0] == 0, "not one write to the key word (or its page)", f"writes={nwrite[0]}")
    log = m.log()
    ck(kv(log, "keys") == "7", "keys=7 (SET,DOWN,SET,SET,DOWN,BACK,BACK)", str(kv(log, "keys")))
    ck(kv(log, "mode") == "NAV", "final log mode=NAV", str(kv(log, "mode")))
    ck(kv(log, "val") == "1", "final log val=1 (the cancelled step was reverted)", str(kv(log, "val")))
    ck(kv(log, "edits") == "2", "final log edits=2", str(kv(log, "edits")))
    ck(kv(log, "editbands") == str(3 * 9), "final log editbands=27 (two steps + the revert)",
       str(kv(log, "editbands")))
    ck(kv(log, "m_set") == "0x00001000" and kv(log, "m_back") == "0x00000080",
       "the measured SET/BACK masks are in force", f"{kv(log, 'm_set')}/{kv(log, 'm_back')}")
    ck(m.egl == 1 and not patched(m), "the final BACK exited normally")


def e8_content_page_edit(payload: bytes) -> None:
    print("E8: editing a CONTENT page (Looks, page 6) is memory-only -- no card file is written")
    # page 6 row 1 is a two-value toggle (L.Monochrome D): a real EDIT cycle with no store behind it
    m = machine(T.cfgtxt(FRAMES=200, HOLD=60000, PAGE=6, SEL=0))
    T.write_key(m, 0)
    nedit, _ = T.count_calls(m, "nav_redraw_edit")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(page_of(m) == 6, "the payload opens on page 6", str(page_of(m)))
    f0 = frame(m)
    press(m, T.M_SET)
    ck(mode(m) == 1 and ival(m, "nav_edit_row") == 0, "EDIT locks row 0 of the Looks page",
       f"{mode(m)}/{ival(m, 'nav_edit_row')}")
    press(m, T.M_DOWN)
    ck(ival(m, "nav_edits") == 1 and nedit[0] == 1, "the value step repainted the row + card",
       f"{ival(m, 'nav_edits')}/{nedit[0]}")
    d = T.diff_px(f0, frame(m))
    ck(not changed_outside(f0, frame(m), value_rects(0)),
       "every changed pixel is inside row(0) or the card", str(len(d)))
    press(m, T.M_SET)                                 # confirm in memory
    press(m, T.M_BACK)                                # exit
    ck(m.egl == 1 and not patched(m), "the hold was released", f"egl={m.egl}")
    ck(store(m) == b"", "a content-page confirm writes NOVAUI.CFG (the store owns page 0 only)",
       repr(store(m))[:40])
    log = m.log()
    ck(kv(log, "page") == "6" and kv(log, "edits") == "1",
       "final log page=6 edits=1", f"{kv(log, 'page')}/{kv(log, 'edits')}")


# --------------------------------------------------------------------------- K4 (rebased)
def k4_keyaddr_zero_navv6(payload: bytes, novahold: bytes) -> None:
    print("K4: KEYADDR=0 == novahold except inside the Language row / card; no key-word read")
    cfg = T.cfgtxt(FRAMES=5, INTACT=1, KEYADDR=0)
    m = machine(cfg)
    T.write_key(m, T.M_SET)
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
    ck(vals(m) == DEF, "no value changed", str(vals(m)))
    ck(nedit[0] == 0, "the edit repaint path was never entered", str(nedit[0]))
    ck(frame(m) == f0, "not one framebuffer byte changed")

    base = T.machine(novahold, cfg)
    base.entry()
    for _ in range(10):
        base.wrapper()
    ck(base.error is None, "novahold baseline finished without fault", base.error or "")
    d = T.diff_px(m.rd(H.FB_A, T.FRAME), base.rd(H.FB_A, T.FRAME))
    row0 = {"x": (12, 480), "y": (86, 172)}
    ck(not changed_outside(m.rd(H.FB_A, T.FRAME), base.rd(H.FB_A, T.FRAME), [row0, CARD]),
       "the frozen frame equals novahold's outside the Language row / the card", f"{len(d)} px")
    ck(m.rd(H.FB_B, T.FRAME) == base.rd(H.FB_B, T.FRAME), "the back buffer too (no copy either way)")
    log = m.log()
    ck(kv(log, "keyaddr") == "0x00000000" and kv(log, "keyreads") == "0", "log keyaddr=0 keyreads=0",
       f"{kv(log, 'keyaddr')}/{kv(log, 'keyreads')}")
    ck(kv(log, "mode") == "NAV" and kv(log, "edits") == "0", "log mode=NAV edits=0")
    # shared log fields: only the text-width sum and the band hashes covering the changed row differ
    b = base.log()
    shared = [k for k in ("ui", "rows", "sel", "front", "back", "stride", "w", "h", "composed",
                          "panelw", "suppressed", "frames")
              if kv(b, k) is not None and kv(log, k) is not None]
    diff = [(k, kv(log, k), kv(b, k)) for k in shared if kv(log, k) != kv(b, k)]
    ck(not diff, "every shared log field except tw=/band hashes equals novahold's", str(diff[:3]))
    ck(kv(log, "tw") != kv(b, "tw"), "tw= differs (the Language row's value/help changed)",
       f"{kv(log, 'tw')}/{kv(b, 'tw')}")
    bands = [k for k in ("h%d" % i for i in range(10)) if kv(log, k) != kv(b, k)]
    ck(set(bands) <= {"h2", "h3", "h4", "h5", "h6", "h7"},
       "only the band hashes covering row 0 / the card differ", str(bands))
    ck(kv(log, "mode") == "NAV", "verdict/NAV intact")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD, NOVAHOLD
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV6.BIN"))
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
          f"nav_edits=0x{T.SYMS['nav_edits'][0]:08X}  key block 0x{T.KEYBLK:08X}\n")

    t0 = time.time()
    # novanav's interaction contract, unchanged: the EDIT mode must not disturb NAV
    for fn in (T.k1_navigate, T.k2_no_redraw, T.k3_two_rows):
        fn(PAYLOAD)
        print()
    k4_keyaddr_zero_navv6(PAYLOAD, NOVAHOLD)
    print()

    e0_install(PAYLOAD)
    print()
    e1_language_readonly(PAYLOAD)
    print()
    e2_edit_step(PAYLOAD)
    print()
    e3_back_cancels(PAYLOAD)
    print()
    e4_page_keys_only_in_nav(PAYLOAD)
    print()
    e5_every_row(PAYLOAD)
    print()
    e6_set_mask_zero(PAYLOAD)
    print()
    e7_key_read_only(PAYLOAD)
    print()
    e8_content_page_edit(PAYLOAD)
    print()

    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
