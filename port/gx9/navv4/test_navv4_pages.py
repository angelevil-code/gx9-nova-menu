#!/usr/bin/env python3
"""test_navv4_pages.py -- the navv4 contract of out/GX9LDR_NAVV4.BIN under unicorn: the six-page
model (navv3's four + navv4 Video/Overlays) and the accent colour that really colours the page.

navv4 provenance: this is navv3's test_navv3_pages.py extended to six pages and retargeted at navv4.
P1 still compares page 0 with the released navv2 image pixel for pixel, so the old behaviour is
measured, not assumed.

  P1  KEY_PREV / KEY_NEXT unset (both default 0) IS navv2: the same CFG fed to out/GX9LDR_NAVV2.BIN
      and to this binary produces byte-identical frames through a whole interaction sequence
      (selection moves, an EDIT value change, a cancel), identical band hashes and identical
      tw=/ui=/rows=/sel= log fields.  KEY_PREV=0 KEY_NEXT=0 in the CFG changes nothing.
  P2  KEY_NEXT=<mask> flips to page 1: ui_page reads 1 from RAM, the frame is byte-identical to the
      payload's own full-page composition of page 1 (CFG PAGE=1), compose ran exactly once more,
      the two-row repaint never ran, the top bar / list / card all changed, and the release log
      says page=1 pages=6 ui=Image Quality rows=5 fullpage=1 pagesw=1.
  P3  SIX pages forward and back: every page lands on its PAGE=n oracle, NEXT on the last page
      wraps to 0, and after twelve flips the frame is byte-identical to the first one.  The
      selection is remembered per page.  PAGE 1's fifth row scrolls the list window (recompose,
      not the two-row path) and still lands on the oracle.
  P4  the ACCENT row recolours the page: a real SET/DOWN edit of row 3 (Lumix yellow -> Leica red)
      produces exactly the frame a full composition with VAL3=1 draws; every changed pixel is
      inside row(3) or the preview card; the 3x60 px accent rail is a solid old-colour rectangle
      before and a solid new-colour rectangle after; the other three accents are three more
      distinct pictures; the accent applies to pages 1..5 as well.
  P5  pages 1..5 use the card language pack: the pack carries a translation for all six page titles
      and all 28 row labels (FNV of nav_pages_v4.c's exact upstream English strings) AND a glyph
      for every code point of every translation in every font those strings are drawn with
      (F_LG titles, F_ROW list labels, F_XS captions) -- i.e. the '?' fallback cannot happen -- and
      the payload actually draws it: with the pack on the card the frames of pages 1..5 differ from
      the pack-less ones inside the title band and inside every visible row's label band.
  P6  navv4 adds pages 4 Video (8 rows) and 5 Overlays (3 rows): reachable by PAGE= and by flipping,
      they report their upstream titles and row counts, draw a different picture from their
      neighbours, and a NEXT from the last page wraps to page 0 with no fault (the model is never
      indexed past its end).

usage: python port/gx9/navv4/test_navv4_pages.py [--bin out/GX9LDR_NAVV4.BIN]
                                                 [--readelf port/gx9/navv4/out/navanav.readelf.txt]
                                                 [--navv2 out/GX9LDR_NAVV2.BIN]
                                                 [--pack port/gx9/navv4/out/NOVALANG.BIN]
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
sys.path.insert(0, str(HERE.parent / "nova_ui"))          # the independent oracles (read-only)
import test_novanav_keys as T                             # noqa: E402

H = T.H
ck = T.ck
kv = T.kv

FRAME = T.FRAME
FB_A = H.FB_A

PAYLOAD = b""
NAVV2 = b""
PACK_PATH = ROOT / "out" / "cjk" / "NOVALANG.BIN"

# --- the two page-key masks the tests configure.  The payload's defaults are 0 (the GX9's
# --- LEFT/RIGHT bits are NOT measured), so the test picks two bits that no measured mask uses:
# --- UP 0x08, DOWN 0x10, SET 0x1000, BACK 0x80, AF/AE 0x400.
M_PREV, M_NEXT = 0x40, 0x20

# --- page geometry, from port/gx9/navv3/ui.c (LIST_X/LIST_Y/LIST_W/ROW_H, PV_X/PV_Y/PV_W/PV_H)
LIST_X, LIST_Y, LIST_W, ROW_H = 12, 86, 468, 86
CARD = {"x": (492, 492 + 216), "y": (86, 86 + 352)}

# --- the page model, port/gx9/navv4/nav_pages_v4.c: pages 0..3 are navv3's, pages 4..5 are navv4's
# --- Video / Overlays (pages.c:185-204,270,273).  The static checker asserts every one of these
# --- strings is in the payload image (it can only come from nav_pages_v4.c), so this table cannot
# --- drift from the model silently. ---
PAGE_TITLES = {0: "Interface", 1: "Image Quality", 2: "Exposure", 3: "Focus",
               4: "Video", 5: "Overlays"}
PAGE_LABELS = {
    0: ["Language", "Menu style", "S9 menu guide line", "Accent colour"],
    1: ["Aspect Ratio", "Picture Quality", "i.Dynamic Range", "Long Shtr NR", "Texture (video / live)"],
    2: ["Exposure Mode", "Metering Mode", "Shutter Type", "Bracketing"],
    3: ["Focus Mode", "AF/AE Lock", "Focus/Shutter Priority", "Pinpoint AF Setting"],
    4: ["Remove 29:59 limit", "Hidden quality", "4K bitrate (experimental)", "Open gate",
        "4K 24p", "Ultraviolet", "Synchro Scan", "Auto level control off"],
    5: ["Frame guide", "Outside the frame", "Safe area"],
}
PAGE_ROWS = {0: 4, 1: 5, 2: 4, 3: 4, 4: 8, 5: 3}
NPAGES = 6

# --- pages.c:254-255 acc[] through g_present's OSD conversion ((c<<8)|a): 0xRRGGBBAA ---
ACC_OSD = [(0xFF, 0xC4, 0x00), (0xE2, 0x24, 0x2C), (0x28, 0xC8, 0xBE), (0xEC, 0xEC, 0xF0)]

ORACLE: dict[tuple, bytes] = {}
SFORCE: dict[str, int] = {}


# --------------------------------------------------------------------------- helpers
def osd(rgb) -> int:
    r, g, b = rgb
    return (r << 24) | (g << 16) | (b << 8) | 0xFF


ACC_WORD = [osd(c) for c in ACC_OSD]


def machine(cfg: bytes, payload: bytes | None = None):
    return T.machine(PAYLOAD if payload is None else payload, cfg)


def press(m, mask: int) -> None:
    """one physical press: release the word (no event), then set the mask (the 0->1 edge)."""
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, mask)
    m.wrapper()


def frame(m) -> bytes:
    return m.rd(FB_A, FRAME)


def page_of(m) -> int:
    return struct.unpack("<I", m.rd(T.SYMS["ui_page"][0], 4))[0]


def ival(m, name: str) -> int:
    return struct.unpack("<i", m.rd(T.SYMS[name][0], 4))[0]


def cfg_page(page: int, sel: int = 0, vals=(1, 0, 1, 0), **kw) -> bytes:
    """the payload's own full-page oracle knobs: PAGE= / SEL= / VAL0..VAL3 (navv3/navanav.c)"""
    return T.cfgtxt(PAGE=page, SEL=sel, VAL0=vals[0], VAL1=vals[1], VAL2=vals[2], VAL3=vals[3], **kw)


def oracle(page: int, sel: int = 0, vals=(1, 0, 1, 0)) -> bytes:
    """what a FULL composition of `page` with that selection/values draws -- the payload renders it,
    the test only names it, exactly like T.full_page() does for sel."""
    key = (page, sel, tuple(vals))
    if key not in ORACLE:
        m = machine(cfg_page(page, sel, vals, FRAMES=1))
        T.write_key(m, 0)
        m.entry()
        if m.error:
            raise SystemExit(f"oracle PAGE={page} SEL={sel} VAL={vals} faulted: {m.error}")
        got = kv(m.log(), "page")
        if got != str(page):
            raise SystemExit(f"oracle PAGE={page}: the payload says page={got}")
        if kv(m.log(), "rows") != str(PAGE_ROWS[page]):
            raise SystemExit(f"oracle PAGE={page}: rows={kv(m.log(), 'rows')} != {PAGE_ROWS[page]}")
        ORACLE[key] = m.rd(FB_A, FRAME)
    return ORACLE[key]


def changed(before: bytes, after: bytes):
    return T.diff_px(before, after)


def changed_in(before: bytes, after: bytes, x0, x1, y0, y1):
    n = 0
    for (x, y, _, _) in T.diff_px(before, after):
        if x0 <= x < x1 and y0 <= y < y1:
            n += 1
    return n


def outside(before: bytes, after: bytes, rects):
    return [(x, y) for (x, y, _, _) in T.diff_px(before, after) if not T.inside_any(x, y, rects)]


def rail(x0=LIST_X, y0=0):
    """the selected row's accent rail: g_rrect(LIST_X, y+12, 3, ROW_H-24, 1, accent) with r=1 leaves
    the first and last of the 62 rows partial, so the SOLID block is x 12..14, y y0+13..y0+72."""
    return (x0, x0 + 3, y0 + 13, y0 + 73)


def rail_words(m, y0):
    x0, x1, ya, yb = rail(y0=y0)
    return [struct.unpack("<I", m.rd(FB_A + y * 5120 + x * 4, 4))[0]
            for y in range(ya, yb) for x in range(x0, x1)]


# --------------------------------------------------------------------------- P1
def p1_is_navv2(payload: bytes, navv2: bytes) -> None:
    print("P1: KEY_PREV/KEY_NEXT unset (=0, the default) is navv2 -- pixel for pixel")
    cfg = T.cfgtxt(FRAMES=120)
    a = machine(cfg)
    b = machine(cfg, navv2)
    T.write_key(a, 0)
    T.write_key(b, 0)
    a.entry()
    b.entry()
    ck(a.error is None and b.error is None, "both entries finished without fault",
       f"{a.error or ''} / {b.error or ''}")
    ck(page_of(a) == 0, "this payload opens on page 0", str(page_of(a)))
    ck(frame(a) == frame(b), "the composed page is byte-identical to navv2's")
    ck(a.rd(H.FB_B, FRAME) == b.rd(H.FB_B, FRAME), "the back buffer is byte-identical too")

    tokens = ["ui", "rows", "sel", "tw", "front", "back", "stride", "w", "h", "composed",
              "panelw", "band0"] + ["h%d" % i for i in range(H.BANDS)]
    diff = [(t, kv(a.log(), t), kv(b.log(), t)) for t in tokens if kv(a.log(), t) != kv(b.log(), t)]
    ck(not diff, "every shared log field equals navv2's (incl. tw= and the ten band hashes)",
       str(diff[:3]))

    # a whole interaction sequence, frame compared after every single exchange
    steps = [(T.M_DOWN, "sel 0->1"), (T.M_DOWN, "sel 1->2"), (T.M_UP, "sel 2->1"),
             (T.M_SET, "SET enters EDIT"), (T.M_DOWN, "value 0->1 in EDIT"), (T.M_SET, "SET confirms"),
             (T.M_UP, "sel 1->0 in NAV")]
    for mask, what in steps:
        press(a, mask)
        press(b, mask)
        if not ck(frame(a) == frame(b), f"after {what}: still byte-identical to navv2"):
            break
    ck(a.error is None and b.error is None, "the sequence ran without fault",
       f"{a.error or ''} / {b.error or ''}")
    press(a, T.M_BACK)
    press(b, T.M_BACK)
    ck(a.egl == 1 and b.egl == 1, "BACK released both holds the same way", f"{a.egl}/{b.egl}")
    ck(frame(a) == frame(b), "the released frame is byte-identical to navv2's")
    ck(kv(a.log(), "keys") == kv(b.log(), "keys") and kv(a.log(), "edits") == kv(b.log(), "edits"),
       "keys=/edits= equal navv2's",
       f"{kv(a.log(), 'keys')}/{kv(a.log(), 'edits')} vs {kv(b.log(), 'keys')}/{kv(b.log(), 'edits')}")

    # the same, with the two keys explicitly switched off in the CFG
    cfg0 = T.cfgtxt(FRAMES=40, KEY_PREV=0, KEY_NEXT=0)
    c = machine(cfg0)
    d = machine(cfg0, navv2)
    T.write_key(c, 0)
    T.write_key(d, 0)
    c.entry()
    d.entry()
    ck(c.error is None and d.error is None, "KEY_PREV=0 KEY_NEXT=0 entries ran", f"{c.error or ''}")
    ck(frame(c) == frame(d), "KEY_PREV=0 KEY_NEXT=0: the frame is navv2's")
    press(c, M_NEXT)
    press(c, M_PREV)
    ck(page_of(c) == 0, "with both masks 0 a NEXT/PREV bit does nothing (page stays 0)")
    ck(frame(c) == oracle(0), "and the frame is the PAGE=0 oracle")

    # KEYADDR=0: the static page, still exactly navv2's
    cfgk = T.cfgtxt(FRAMES=2, KEYADDR=0)
    e = machine(cfgk)
    f = machine(cfgk, navv2)
    e.entry()
    f.entry()
    ck(frame(e) == frame(f), "KEYADDR=0: the static page is byte-identical to navv2's")
    ck(kv(e.log(), "page") == "0" and kv(e.log(), "pages") == "6",
       "even with keys off the log names the page model (page=0 pages=6)",
       f"{kv(e.log(), 'page')}/{kv(e.log(), 'pages')}")


# --------------------------------------------------------------------------- P2
def p2_next_flips(payload: bytes) -> None:
    print("P2: KEY_NEXT -> page 1 (Image Quality, 5 rows), by a whole-page recompose")
    cfg = T.cfgtxt(FRAMES=120, KEY_PREV="0x%X" % M_PREV, KEY_NEXT="0x%X" % M_NEXT)
    m = machine(cfg)
    T.write_key(m, 0)
    ncomp, _ = T.count_calls(m, "compose")
    nrow, _ = T.count_calls(m, "nav_redraw_rows")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(page_of(m) == 0, "opened on page 0", str(page_of(m)))
    ck(frame(m) == oracle(0), "page 0 == the PAGE=0 oracle")
    before = frame(m)
    comp0, row0 = ncomp[0], nrow[0]

    press(m, M_NEXT)
    ck(m.error is None, "the flip exchange finished without fault", m.error or "")
    ck(page_of(m) == 1, "ui_page reads 1 straight out of RAM", str(page_of(m)))
    ck(ncomp[0] == comp0 + 1, "the flip recomposed the page exactly once", f"{ncomp[0]} vs {comp0}")
    ck(nrow[0] == row0, "the two-row repaint path was NOT used", f"{nrow[0]} vs {row0}")
    after = frame(m)
    ck(after == oracle(1), "the WHOLE frame == the payload's own PAGE=1 composition")
    d = changed(before, after)
    ck(bool(d), f"the flip changed pixels ({len(d)})")
    ck(changed_in(before, after, 0, 480, 0, 86) > 0, "the top bar (the title) changed")
    ck(changed_in(before, after, LIST_X, LIST_X + LIST_W, LIST_Y, LIST_Y + 4 * ROW_H) > 0,
       "the list rows changed")
    ck(changed_in(before, after, CARD["x"][0], CARD["x"][1], CARD["y"][0], CARD["y"][1]) > 0,
       "the preview card changed")

    press(m, T.M_BACK)
    log = m.log()
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG, "the hold was released through the normal path",
       f"egl={m.egl}")
    ck(kv(log, "page") == "1", "final log page=1", str(kv(log, "page")))
    ck(kv(log, "pages") == "6", "final log pages=6", str(kv(log, "pages")))
    ck(b"ui=Image Quality rows=5" in log, "final log says ui=Image Quality rows=5",
       log[:120].decode("latin-1", "replace"))
    ck(kv(log, "rows") == "5", "final log rows=5 (the page has five rows)", str(kv(log, "rows")))
    ck(kv(log, "fullpage") == "1", "final log fullpage=1 (the band hashes describe page 1)",
       str(kv(log, "fullpage")))
    ck(kv(log, "pagesw") == "1", "final log pagesw=1", str(kv(log, "pagesw")))
    ck(kv(log, "m_next") == "0x%08X" % M_NEXT, "final log m_next= names the configured mask",
       str(kv(log, "m_next")))
    ck(kv(log, "m_prev") == "0x%08X" % M_PREV, "final log m_prev= names the configured mask",
       str(kv(log, "m_prev")))

    # the five rows are real: the model's own labels all appear on pages 0..3 via PAGE= (the static
    # half of this lives in check_navanav.py; here the payload just has to say rows=5)
    for p in (2, 3):
        m2 = machine(T.cfgtxt(FRAMES=2, PAGE=p))
        T.write_key(m2, 0)
        m2.entry()
        want = ("ui=%s rows=%d" % (PAGE_TITLES[p], PAGE_ROWS[p])).encode()
        ck(want in m2.log(), f"PAGE={p}: the payload reports ui={PAGE_TITLES[p]} rows={PAGE_ROWS[p]}",
           want.decode())


# --------------------------------------------------------------------------- P3
def p3_round_trip(payload: bytes) -> None:
    print("P3: SIX pages forward/back -- every page is its oracle, and page 0 comes back unchanged")
    cfg = T.cfgtxt(FRAMES=800, KEY_PREV="0x%X" % M_PREV, KEY_NEXT="0x%X" % M_NEXT)
    m = machine(cfg)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    f0 = frame(m)
    ck(f0 == oracle(0), "starts on the PAGE=0 oracle")

    for p in (1, 2, 3, 4, 5):
        press(m, M_NEXT)
        ck(page_of(m) == p, f"NEXT -> page {p}", str(page_of(m)))
        ck(frame(m) == oracle(p), f"page {p} == the PAGE={p} oracle ({PAGE_TITLES[p]})")
    press(m, M_NEXT)
    ck(page_of(m) == 0, "NEXT on the last page wraps to page 0", str(page_of(m)))
    ck(frame(m) == f0, "back on page 0 the frame is BYTE-IDENTICAL to the first one")

    press(m, M_PREV)
    ck(page_of(m) == 5 and frame(m) == oracle(5), "PREV on page 0 wraps to page 5")
    for p in (4, 3, 2, 1, 0):
        press(m, M_PREV)
        ck(page_of(m) == p and frame(m) == oracle(p), f"PREV -> page {p}")
    ck(frame(m) == f0, "after twelve flips the frame is still the first one, byte for byte")

    # the selection is per page (menu.c:72 keeps frame.sel per screen)
    m2 = machine(cfg)
    T.write_key(m2, 0)
    m2.entry()
    f_sel0 = frame(m2)
    press(m2, T.M_DOWN)
    ck(T.sel_of(m2) == 1, "page 0: sel 0 -> 1", str(T.sel_of(m2)))
    f_sel1 = frame(m2)
    ck(T.rows_equal(f_sel1, oracle(0, sel=1), [0, 1]),
       "sel=1 page 0: rows 0/1 == a FULL page composed with sel=1 (pixel for pixel)")
    ck(T.without_rows(f_sel1, [0, 1]) == T.without_rows(f_sel0, [0, 1]),
       "and not one pixel outside those two rows moved (the card keeps the old preview, as in navv2)")
    press(m2, M_NEXT)
    ck(page_of(m2) == 1 and T.sel_of(m2) == 0, "page 1 starts on its own row 0",
       f"page={page_of(m2)} sel={T.sel_of(m2)}")
    press(m2, M_PREV)
    ck(page_of(m2) == 0 and T.sel_of(m2) == 1, "page 0 came back with sel=1", str(T.sel_of(m2)))
    ck(frame(m2) == oracle(0, sel=1),
       "and the flip's recompose draws the WHOLE sel=1 page, card included, byte for byte")

    # page 1 has five rows and the window shows four: the fifth row must scroll, and a scrolled
    # window is a recompose (every row changes screen position), not two rectangles
    m3 = machine(cfg + ("PAGE=1\nSEL=3\n").encode())
    T.write_key(m3, 0)
    ncomp, _ = T.count_calls(m3, "compose")
    nrow, _ = T.count_calls(m3, "nav_redraw_rows")
    m3.entry()
    ck(m3.error is None, "page 1 (sel 3) entry finished without fault", m3.error or "")
    ck(frame(m3) == oracle(1, sel=3), "page 1 sel=3 == the oracle (rows 0..3 visible)")
    c0, r0 = ncomp[0], nrow[0]
    press(m3, T.M_DOWN)                                    # sel 3 -> 4: the window scrolls
    ck(T.sel_of(m3) == 4, "page 1: sel 3 -> 4", str(T.sel_of(m3)))
    ck(ncomp[0] == c0 + 1, "the scrolled window recomposed the page", f"{ncomp[0]} vs {c0}")
    ck(nrow[0] == r0, "the two-row path was not used for a scroll", f"{nrow[0]} vs {r0}")
    ck(frame(m3) == oracle(1, sel=4), "row 4 (the fifth row) is drawn: frame == the SEL=4 oracle")
    press(m3, T.M_BACK)                                    # BACK in NAV releases
    log = m3.log()
    ck(kv(log, "scrolls") == "1", "final log scrolls=1", str(kv(log, "scrolls")))
    ck(kv(log, "sel") == "4" and kv(log, "fullsel") == "4" and kv(log, "fullpage") == "1",
       "sel=4 and fullsel=4 (the scroll's own compose), fullpage=1",
       f"{kv(log, 'sel')}/{kv(log, 'fullsel')}/{kv(log, 'fullpage')}")


# --------------------------------------------------------------------------- P4
def p4_accent(payload: bytes) -> None:
    print("P4: the ACCENT row really recolours the page (and nothing outside the accent rectangles)")
    # --- a real key edit: row 3 (Accent colour), SET, DOWN: Lumix yellow -> Leica red
    m = machine(T.cfgtxt(FRAMES=60, SEL=3, VAL3=0))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    before = frame(m)
    ck(before == oracle(0, sel=3, vals=(1, 0, 1, 0)), "the start frame == the VAL3=0 oracle")
    press(m, T.M_SET)
    press(m, T.M_DOWN)
    ck(m.error is None, "the EDIT steps finished without fault", m.error or "")
    ck(ival(m, "v_accent") == 1, "v_accent 0 -> 1", str(ival(m, "v_accent")))
    after = frame(m)
    ck(after == oracle(0, sel=3, vals=(1, 0, 1, 1)),
       "the edited frame == the payload's own full composition with ACCENT=1")
    d = changed(before, after)
    rects = T.row_rects(3) + [CARD]
    out = outside(before, after, rects)
    ck(bool(d), f"the accent change moved pixels ({len(d)})")
    ck(not out, "every changed pixel is inside row(3) or the preview card",
       f"{len(out)} outside, first {out[:3]}")

    # the 3 px rail: a solid rectangle of the old accent before, of the new one after
    y0 = LIST_Y + 3 * ROW_H
    # rail_words reads a machine's framebuffer, so the two accents come from two fresh flights
    m0 = machine(T.cfgtxt(FRAMES=2, SEL=3, VAL3=0))
    T.write_key(m0, 0)
    m0.entry()
    m1 = machine(T.cfgtxt(FRAMES=2, SEL=3, VAL3=1))
    T.write_key(m1, 0)
    m1.entry()
    ck(m0.error is None and m1.error is None, "the two accent flights ran", f"{m0.error or ''}")
    rail0 = rail_words(m0, y0)
    rail1 = rail_words(m1, y0)
    ck(len(rail0) == 3 * 60, "the rail block is 3 x 60 px", str(len(rail0)))
    ck(all(w == ACC_WORD[0] for w in rail0),
       f"accent 0: the whole rail block is 0x{ACC_WORD[0]:08X} (Lumix yellow)")
    ck(all(w == ACC_WORD[1] for w in rail1),
       f"accent 1: the whole rail block is 0x{ACC_WORD[1]:08X} (Leica red)")
    ck(ACC_WORD[0] != ACC_WORD[1], "the two accent words differ")
    d01 = changed(frame(m0), frame(m1))
    ck(d01 and not outside(frame(m0), frame(m1), T.row_rects(3) + [CARD]),
       f"VAL3 0 vs 1: all {len(d01)} changed pixels are inside row(3)/the card")

    # --- the other two accents are two more distinct pictures, still inside the same rectangles
    fr = [frame(m0), frame(m1)]
    for v in (2, 3):
        mv = machine(T.cfgtxt(FRAMES=2, SEL=3, VAL3=v))
        T.write_key(mv, 0)
        mv.entry()
        fv = frame(mv)
        ck(fv == oracle(0, sel=3, vals=(1, 0, 1, v)),
           f"VAL3={v} == the full-page oracle for accent {v}")
        ck(fv not in fr, f"accent {v} is a picture the previous accents did not draw")
        ck(not outside(fr[0], fv, T.row_rects(3) + [CARD]),
           f"accent {v}: every changed pixel is inside row(3)/the card")
        fr.append(fv)

    # --- the accent is not page-0-only: page 1 paints with it too
    for v in (0, 1):
        mp = machine(T.cfgtxt(FRAMES=2, PAGE=1, SEL=0, VAL3=v))
        T.write_key(mp, 0)
        mp.entry()
        words = rail_words(mp, LIST_Y)                     # page 1 row 0 is the first slot
        ck(words and all(w == ACC_WORD[v] for w in words),
           f"page 1 draws its rail in accent {v} (0x{ACC_WORD[v]:08X})")

    # --- and a confirm keeps it: SET again, then the same frame (nothing repaints)
    press(m, T.M_SET)
    ck(frame(m) == after, "confirming the accent paints nothing new")


# --------------------------------------------------------------------------- P5
def p5_chinese_pages(payload: bytes) -> None:
    print("P5: pages 1..5 draw the card language pack -- titles, row labels, no '?'")
    import ui_oracle as O
    import ui_oracle_zh as Z

    pack_path = str(PACK_PATH)
    if not PACK_PATH.exists():
        ck(False, f"language pack exists: {PACK_PATH}")
        return
    pack = Z.load_pack(pack_path)
    tr = Z.make_tr(pack)
    data = O.load_data()
    data, added = Z.merge_packs(data, pack)
    ck(sum(added.values()) > 0, "the pack carries glyphs", str(added))

    font_of = {"title": "F_LG", "label": "F_ROW", "caption": "F_XS"}

    def covered(font_name: str, s: str) -> bool:
        f = data["fonts"][font_name]
        return all(f.find(ord(ch)) >= 0 for ch in s)

    # (a) every title and every row label of pages 1..5 has a translation AND a glyph where it is
    # drawn -- so the '?' fallback (gfx.c qmark) cannot be reached for these strings
    for p in range(1, NPAGES):
        t = PAGE_TITLES[p]
        tt = tr(t)
        ck(tt != t, f"page {p} title {t!r} is translated", repr(tt))
        ck(covered(font_of["title"], tt), f"page {p} title glyphs exist in F_LG (no '?')", repr(tt))
        for lab in PAGE_LABELS[p]:
            lt = tr(lab)
            ck(lt != lab, f"page {p} row {lab!r} is translated", repr(lt))
            ck(covered("F_ROW", lt), f"  its F_ROW glyphs exist (no '?')", repr(lt))
            ck(covered("F_XS", lt), f"  its F_XS caption glyphs exist (no '?')", repr(lt))

    # (b) the payload really draws it: same CFG, pack on the card vs no pack
    pack_bytes = PACK_PATH.read_bytes()

    def run(page: int, sel: int = 0, with_pack: bool = True):
        m = machine(cfg_page(page, sel=sel, FRAMES=3))
        if with_pack:
            m.files[b"a:\\NOVALANG.BIN"] = bytearray(pack_bytes)
        T.write_key(m, 0)
        m.entry()
        if m.error:
            raise SystemExit(f"P5 run PAGE={page} pack={with_pack} faulted: {m.error}")
        return m

    for p in range(1, NPAGES):
        en = run(p, 0, False)
        zh = run(p, 0, True)
        ck(frame(en) != frame(zh), f"page {p}: the pack changes the picture")
        ntitle = changed_in(frame(en), frame(zh), 30, 470, 12, 52)
        ck(ntitle > 20, f"page {p}: the title band was redrawn in the pack's language", str(ntitle))
        vis = min(PAGE_ROWS[p], 4)                          # the window shows four rows
        for slot in range(vis):
            y0 = LIST_Y + slot * ROW_H
            n = changed_in(frame(en), frame(zh), 28, 470, y0 + 20, y0 + 60)
            ck(n > 10, f"page {p} row {slot} ({PAGE_LABELS[p][slot]!r}) label band redrawn",
               str(n))
        ck(kv(zh.log(), "tw") != kv(en.log(), "tw"),
           f"page {p}: the logged text-width sum changed with the pack",
           f"{kv(zh.log(), 'tw')} vs {kv(en.log(), 'tw')}")
        ck(kv(zh.log(), "page") == str(p) and kv(zh.log(), "pages") == "6",
           f"page {p}: the log still names the page model", f"{kv(zh.log(), 'page')}")

    # (c) page 1's fifth row (only visible after a scroll) is translated too
    en = run(1, 4, False)
    zh = run(1, 4, True)
    y0 = LIST_Y + 3 * ROW_H                                 # slot 3 shows row 4 after the scroll
    n = changed_in(frame(en), frame(zh), 28, 470, y0 + 20, y0 + 60)
    ck(n > 10, "page 1 row 4 (Texture) label band redrawn once scrolled into view", str(n))

    # (d) page 0 keeps working exactly as before with the pack on the card
    en = run(0, 0, False)
    zh = run(0, 0, True)
    ck(frame(en) != frame(zh), "page 0 is translated by the same pack (nothing regressed)")
    # the log prints the model's English title (log_emit does not translate), so this must NOT move
    ck(kv(zh.log(), "ui") == PAGE_TITLES[0], "the log's ui= stays the model's English title",
       repr(kv(zh.log(), "ui")))


# --------------------------------------------------------------------------- P6
def p6_new_pages(payload: bytes) -> None:
    print("P6: navv4 pages 4 Video (8 rows) / 5 Overlays (3) -- reachable, bounded, their own pictures")
    # (a) the payload's own PAGE= knob reaches both pages, and reports upstream title/rows
    for p in (4, 5):
        m = machine(T.cfgtxt(FRAMES=2, PAGE=p))
        T.write_key(m, 0)
        m.entry()
        ck(m.error is None, f"PAGE={p}: entry finished without fault", m.error or "")
        ck(page_of(m) == p, f"PAGE={p}: ui_page reads {p} from RAM", str(page_of(m)))
        ck(kv(m.log(), "ui") == PAGE_TITLES[p], f"PAGE={p}: ui={PAGE_TITLES[p]}",
           repr(kv(m.log(), "ui")))
        ck(kv(m.log(), "rows") == str(PAGE_ROWS[p]),
           f"PAGE={p}: rows={PAGE_ROWS[p]} (the model's real row count)",
           str(kv(m.log(), "rows")))
        ck(kv(m.log(), "pages") == "6", f"PAGE={p}: pages=6", str(kv(m.log(), "pages")))
        ck(frame(m) == oracle(p), f"PAGE={p}: frame == the payload's own full composition")

    # (b) flipping 3 -> 4 -> 5 -> wrap: each frame is that page's oracle, and no two are equal
    cfg = T.cfgtxt(FRAMES=200, PAGE=3, KEY_PREV="0x%X" % M_PREV, KEY_NEXT="0x%X" % M_NEXT)
    m = machine(cfg)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "flip run: entry finished without fault", m.error or "")
    ck(page_of(m) == 3 and frame(m) == oracle(3), "flip run starts on page 3")
    frames = {3: frame(m)}
    for p in (4, 5, 0):
        press(m, M_NEXT)
        ck(m.error is None, f"NEXT to page {p}: no fault", m.error or "")
        ck(page_of(m) == p, f"NEXT -> page {p}", str(page_of(m)))
        ck(frame(m) == oracle(p), f"page {p} == its own full-page oracle")
        frames[p] = frame(m)
    ck(frames[3] != frames[4] and frames[4] != frames[5],
       "Video and Overlays draw different pictures from page 3 and from each other")
    press(m, T.M_BACK)
    log = m.log()
    ck(kv(log, "pagesw") == "3", "final log pagesw=3 (the three flips)", str(kv(log, "pagesw")))
    ck(kv(log, "page") == "0" and kv(log, "pages") == "6",
       "final log wrapped to page 0 of 6", f"{kv(log, 'page')}/{kv(log, 'pages')}")

    # (c) the 8-row page clamps at its last row and the 3-row page at its last row: a move past the
    # end is a no-op (no repaint, no fault), so the model is never indexed past nav_page_rows()
    m4 = machine(T.cfgtxt(FRAMES=20, PAGE=4, SEL=7))
    T.write_key(m4, 0)
    m4.entry()
    ck(m4.error is None, "page 4 SEL=7: entry finished without fault", m4.error or "")
    ck(T.sel_of(m4) == 7, "page 4 SEL=7: the last row is selectable", str(T.sel_of(m4)))
    f7 = frame(m4)
    ck(f7 == oracle(4, sel=7), "page 4 row 7 == the SEL=7 oracle")
    press(m4, T.M_DOWN)
    ck(T.sel_of(m4) == 7, "DOWN on the last row is clamped (no row 8)", str(T.sel_of(m4)))
    ck(frame(m4) == f7, "and a clamped move repaints nothing")
    before_up = frame(m4)
    press(m4, T.M_UP)
    ck(T.sel_of(m4) == 6, "UP moves to row 6", str(T.sel_of(m4)))
    # The window is still rows 4..7 (sel 6 is inside it), so the move repaints only screen slots 2/3.
    # A full-page oracle would start on a different window (SEL=6 alone puts row 6 at the bottom),
    # so this assertion is rectangle-based: every changed pixel is inside the two moved rows and the
    # preview card is untouched (a selection move never repaints the card, navv2 rule).
    d = T.diff_px(before_up, frame(m4))
    ck(bool(d), f"the move changed pixels ({len(d)})")
    ck(not outside(before_up, frame(m4), T.row_rects(2) + T.row_rects(3)),
       "every changed pixel is inside the two moved row rectangles (screen slots 2/3)")
    ck(changed_in(before_up, frame(m4), CARD["x"][0], CARD["x"][1], CARD["y"][0], CARD["y"][1]) == 0,
       "the preview card is untouched by a selection move")

    m5 = machine(T.cfgtxt(FRAMES=20, PAGE=5, SEL=2))
    T.write_key(m5, 0)
    m5.entry()
    f2 = frame(m5)
    press(m5, T.M_DOWN)
    ck(T.sel_of(m5) == 2 and frame(m5) == f2,
       "page 5 (3 rows): DOWN on row 2 is clamped and repaints nothing")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD, NAVV2, PACK_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    ap.add_argument("--navv2", default=str(ROOT / "out" / "GX9LDR_NAVV2.BIN"))
    ap.add_argument("--pack", default=str(HERE / "out" / "NOVALANG.BIN"))
    args = ap.parse_args()

    PACK_PATH = Path(args.pack)

    PAYLOAD = Path(args.bin).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    NAVV2 = Path(args.navv2).read_bytes()
    if NAVV2[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.navv2)

    T.SYMS = T.load_syms(Path(args.readelf))
    for need in ("ui_page", "compose", "nav_redraw_rows", "v_accent", "ui_nav_sel"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}: the build did not produce it")

    print(f"payload  {args.bin} ({len(PAYLOAD)} B)")
    print(f"baseline {args.navv2} ({len(NAVV2)} B)")
    print(f"pack     {PACK_PATH}")
    print(f"ui_page=0x{T.SYMS['ui_page'][0]:08X}  compose=0x{T.SYMS['compose'][0] & ~1:08X}"
          f"(+{T.SYMS['compose'][1]})  key block 0x{T.KEYBLK:08X}\n")

    t0 = time.time()
    p1_is_navv2(PAYLOAD, NAVV2)
    print()
    p2_next_flips(PAYLOAD)
    print()
    p3_round_trip(PAYLOAD)
    print()
    p4_accent(PAYLOAD)
    print()
    p5_chinese_pages(PAYLOAD)
    print()
    p6_new_pages(PAYLOAD)
    print()

    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
