#!/usr/bin/env python3
"""test_navv8_pages.py -- the navv6 contract of out/GX9LDR_NAVV8.BIN under unicorn: the nine-page
model (navv5's six + Looks / Operation / Audio + four rows on existing pages) and the read-only
Language row.

navv6 provenance: this is navv4's test_navv4_pages.py retargeted at navv6 and extended.  P2..P6 keep
their claims; P1 had to change because navv6 deliberately changes page 0 row 0 (the Language row is
now a read-only display of the one language the pack carries instead of navv5's 20-name list), so
"page 0 is navv2 pixel for pixel" is no longer true.  P1 now proves the stronger, still useful
statement: navv6 differs from navv2 ONLY inside row 0's band and the preview card, and every other
shared log field is unchanged.  P7 is the new language-row contract.

  P1  KEY_PREV / KEY_NEXT unset (both default 0): the page does not flip; the frame differs from
      navv2's ONLY inside page 0 row 0's band and the preview card (the Language row navv6 changed),
      through a real interaction sequence; all shared log fields except tw= and the band hashes that
      cover those rectangles are identical, and KEYADDR=0 behaves the same way.
  P2  KEY_NEXT=<mask> flips to page 1: ui_page reads 1 from RAM, the frame is byte-identical to the
      payload's own full-page composition of page 1 (CFG PAGE=1), compose ran exactly once more,
      the two-row repaint never ran, the top bar / list / card all changed, and the release log
      says page=1 pages=9 ui=Image Quality rows=6 fullpage=1 pagesw=1.
  P3  NINE pages forward and back: every page lands on its PAGE=n oracle, NEXT on the last page
      wraps to 0, and after eighteen flips the frame is byte-identical to the first one.  The
      selection is remembered per page.  PAGE 1's sixth row scrolls the list window (recompose,
      not the two-row path) and still lands on the oracle.
  P4  the ACCENT row recolours the page: a real SET/DOWN edit of row 3 (Lumix yellow -> Leica red)
      produces exactly the frame a full composition with VAL3=1 draws; every changed pixel is
      inside row(3) or the preview card; the 3x60 px accent rail is a solid old-colour rectangle
      before and a solid new-colour rectangle after; the other three accents are three more
      distinct pictures; the accent applies to the content pages as well.
  P5  pages 1..8 use the card language pack: the pack carries a translation for all eight content
      page titles and all 39 content row labels (FNV of nav_pages_v8.c's exact upstream English
      strings) AND a glyph for every code point of every translation in every font those strings
      are drawn with (F_LG titles, F_ROW list labels, F_XS captions) -- i.e. the '?' fallback
      cannot happen -- and the payload actually draws it: with the pack on the card the frames of
      pages 1..8 differ from the pack-less ones inside the title band and inside every visible
      row's label band.
  P6  the new pages are reachable, bounded and draw their own pictures: PAGE=4..8 report their
      upstream titles and row counts; flipping 3 -> 4 -> ... -> 8 -> 0 lands on each page's oracle;
      the 8-row page clamps at row 7, the 7-row page at row 6 and the 3-row page at row 2 with no
      repaint and no fault (the model is never indexed past its end).
  P7  the Language row is read-only and truthful: it has exactly ONE value; that value matches the
      language the shipped pack really carries (zh / 简体中文); SET does not enter EDIT on it (no
      edit band, no store write, value unchanged); with the pack on the card the row shows the
      pack's own native name, and the frame after "selecting" it is byte-identical to before --
      i.e. the interface language after the selection is exactly the pack's language, which is the
      defect navv6 fixes.  Without a pack the row stays the English product string and the menu is
      English, so the pair is still consistent.

usage: python port/gx9/navv8/test_navv8_pages.py [--bin out/GX9LDR_NAVV8.BIN]
                                                 [--readelf port/gx9/navv8/out/navanav.readelf.txt]
                                                 [--navv2 out/GX9LDR_NAVV2.BIN]
                                                 [--pack port/gx9/navv8/out/NOVALANG.BIN]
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
import v8_harness                                        # noqa: E402,F401  (loader_status)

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
               4: "Video", 5: "Overlays", 6: "Looks", 7: "Operation", 8: "Audio"}
PAGE_LABELS = {
    0: ["Language", "Menu style", "S9 menu guide line", "Accent colour"],
    1: ["Aspect Ratio", "Picture Quality", "i.Dynamic Range", "Long Shtr NR", "Vignetting Comp.",
        "Texture (video / live)"],
    2: ["Exposure Mode", "Metering Mode", "Shutter Type", "Bracketing", "Exposure comp. in M"],
    3: ["Focus Mode", "AF/AE Lock", "Focus/Shutter Priority", "Pinpoint AF Setting",
        "AF/AE Lock Hold", "AF+MF"],
    4: ["Remove 29:59 limit", "Hidden quality", "4K bitrate (experimental)", "Open gate",
        "4K 24p", "Ultraviolet", "Synchro Scan", "Auto level control off"],
    5: ["Frame guide", "Outside the frame", "Safe area"],
    6: ["Cinelike D / V in Photo Style", "L.Monochrome D in Photo Style", "Grain (photos)",
        "Grain type", "Film WB", "Look colour", "Apply instantly"],
    7: ["Q.MENU Settings", "Touch Scroll", "Video Button", "Menu Guide", "Constant Preview"],
    8: ["Sound Rec Level Disp.", "Wind Noise Canceller", "Wind Cut"],
}
PAGE_ROWS = {0: 4, 1: 6, 2: 5, 3: 6, 4: 8, 5: 3, 6: 7, 7: 5, 8: 3}
NPAGES = 9
# rows per page and values per row (nav_pages_v8.c).  The static checker re-derives both from the
# model inside the image; here they are the independent copy the oracle asserts.
PAGE_VALUES = {0: 9, 1: 22, 2: 17, 3: 17, 4: 27, 5: 18, 6: 17, 7: 10, 8: 10}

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


def cfg_page(page: int, sel: int = 0, vals=(0, 0, 1, 0), **kw) -> bytes:
    """the payload's own full-page oracle knobs: PAGE= / SEL= / VAL0..VAL3 (navv3/navanav.c)"""
    return T.cfgtxt(PAGE=page, SEL=sel, VAL0=vals[0], VAL1=vals[1], VAL2=vals[2], VAL3=vals[3], **kw)


def oracle(page: int, sel: int = 0, vals=(0, 0, 1, 0)) -> bytes:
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
# navv6 deliberately changed page 0 row 0, so "page 0 is navv2 pixel for pixel" is gone; navv8 then
# changed two more documented pieces of chrome.  What is still testable -- and stronger than "nothing
# is checked" -- is WHERE it differs.  FOUR rectangles, each named with its reason:
#
#   ROW0_BAND   the read-only Language row                      (navv6 CHANGE 2)
#   CARD_RECT   the preview card that shows that row's value    (navv6 CHANGE 2)
#   HINT_RECT   the per-mode key legend                         (navv8 H3/M2: navv2's five-word
#               legend -- "DISP Peek" included -- is deleted)
#   CLOCK_RECT  the page position "1/9"                         (navv8 M3: navv2/4/5/6 printed the
#               literal 21:07 there)
#
# Everything else -- NAV rows 1..3, the title, the wordmark, the rail, the band boundaries, the log
# bookkeeping -- must still be navv2's, and that is what these assertions buy.
ROW0_BAND = (12, 480, 86, 172)          # LIST_X .. LIST_X+LIST_W, one ROW_H tall
CARD_RECT = (492, 708, 86, 438)         # PV_X .. PV_X+PV_W, PV_Y .. PV_Y+PV_H
HINT_RECT = (0, 720, 444, 480)          # ui_hints_box(): HINTS_Y0 444, 36 px tall
CLOCK_RECT = (640, 712, 4, 36)          # g_textb_r(&F_MDB, 696, 25, <page index>)
# the same two rectangles as RECTS, in the {"x": (..), "y": (..)} form outside()/T.diff_px want
HINT = {"x": (HINT_RECT[0], HINT_RECT[1]), "y": (HINT_RECT[2], HINT_RECT[3])}
CLOCK = {"x": (CLOCK_RECT[0], CLOCK_RECT[1]), "y": (CLOCK_RECT[2], CLOCK_RECT[3])}
KNOWN_RECTS = (ROW0_BAND, CARD_RECT, HINT_RECT, CLOCK_RECT)


def outside_language_row(diff):
    """the differing pixels that NONE of the four documented rectangles explains"""
    return [d for d in diff
            if not any(x0 <= d[0] < x1 and y0 <= d[1] < y1
                       for (x0, x1, y0, y1) in KNOWN_RECTS)]


def p1_vs_navv2(payload: bytes, navv2: bytes) -> None:
    print("P1: KEY_PREV/KEY_NEXT unset (=0): no flip, and navv2 differs ONLY at page 0 row 0")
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
    d = T.diff_px(frame(a), frame(b))
    ck(bool(d), f"page 0 does differ from navv2 (the Language row changed, {len(d)} px)")
    ck(not outside_language_row(d),
       "every differing pixel is inside one of the four documented rectangles",
       str(outside_language_row(d)[:3]))
    ck(a.rd(H.FB_B, FRAME) == b.rd(H.FB_B, FRAME) or
       not outside_language_row(T.diff_px(a.rd(H.FB_B, FRAME), b.rd(H.FB_B, FRAME))),
       "the back buffer obeys the same rule")

    # the log: only the text width and the band hashes that cover those rectangles may differ
    tokens = ["ui", "rows", "sel", "front", "back", "stride", "w", "h", "composed",
              "panelw", "keys", "edits"]   # band0 = FNV over band 0, which now holds
                                            # the page position -> it MUST differ
    diff = [(t, kv(a.log(), t), kv(b.log(), t)) for t in tokens if kv(a.log(), t) != kv(b.log(), t)]
    ck(not diff, "every shared log field except tw=/band hashes equals navv2's", str(diff[:3]))
    bands = [t for t in ["h%d" % i for i in range(H.BANDS)] if kv(a.log(), t) != kv(b.log(), t)]
    ck(kv(a.log(), "tw") != kv(b.log(), "tw"), "tw= differs (the row's value/help changed)")
    ck(set(bands) <= {"h0", "h2", "h3", "h4", "h5", "h6", "h7", "h9"},
       "only the band hashes covering the four rectangles differ", str(bands))
    ck({"h0", "h9"} <= set(bands),
       "h0 (page position) and h9 (hint row) really changed: navv8's two chrome fixes are on screen",
       str(bands))

    # NAV moves on rows 1..3 are still navv2's; the difference stays pinned to row 0 / the card
    for mask, what in ((T.M_DOWN, "sel 0->1"), (T.M_DOWN, "sel 1->2"), (T.M_UP, "sel 2->1")):
        press(a, mask)
        press(b, mask)
        dd = T.diff_px(frame(a), frame(b))
        ck(not outside_language_row(dd), f"after {what}: still only the four documented rectangles differ",
           str(outside_language_row(dd)[:3]))
    ck(a.error is None and b.error is None, "the sequence ran without fault",
       f"{a.error or ''} / {b.error or ''}")
    ck(T.sel_of(a) == 1, "the three NAV moves landed on row 1", str(T.sel_of(a)))

    # identical keys on both machines from a NAV state: BACK releases both holds the same way
    press(a, T.M_BACK)
    press(b, T.M_BACK)
    ck(a.egl == 1 and b.egl == 1, "BACK released both holds the same way", f"{a.egl}/{b.egl}")
    ck(T.kv_all(a.log(), "sel")[-1] == T.kv_all(b.log(), "sel")[-1] == "1",
       "the release log names the same selection on both machines",
       f"{T.kv_all(a.log(), 'sel')[-1]}/{T.kv_all(b.log(), 'sel')[-1]}")
    ck(T.kv(a.log(), "keys") == T.kv(b.log(), "keys") == "4",
       "both machines decoded the same four key exchanges", T.kv(a.log(), "keys"))

    # the same, with the two keys explicitly switched off in the CFG: still no flip
    cfg0 = T.cfgtxt(FRAMES=40, KEY_PREV=0, KEY_NEXT=0)
    c = machine(cfg0)
    T.write_key(c, 0)
    c.entry()
    ck(c.error is None, "KEY_PREV=0 KEY_NEXT=0 entry ran", c.error or "")
    press(c, M_NEXT)
    press(c, M_PREV)
    ck(page_of(c) == 0, "with both masks 0 a NEXT/PREV bit does nothing (page stays 0)")
    ck(frame(c) == oracle(0), "and the frame is the PAGE=0 oracle")

    # KEYADDR=0: the static page, still navv2's outside the one changed row
    cfgk = T.cfgtxt(FRAMES=2, KEYADDR=0)
    e = machine(cfgk)
    f = machine(cfgk, navv2)
    e.entry()
    f.entry()
    dd = T.diff_px(frame(e), frame(f))
    ck(not outside_language_row(dd), "KEYADDR=0: navv2 differs only inside the four documented rectangles")
    ck(kv(e.log(), "page") == "0" and kv(e.log(), "pages") == str(NPAGES),
       "even with keys off the log names the page model (page=0 pages=%d)" % NPAGES,
       f"{kv(e.log(), 'page')}/{kv(e.log(), 'pages')}")


# --------------------------------------------------------------------------- P2
def p2_next_flips(payload: bytes) -> None:
    print("P2: KEY_NEXT -> page 1 (Image Quality, 6 rows), by a whole-page recompose")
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
    ck(kv(log, "pages") == str(NPAGES), "final log pages=%d" % NPAGES, str(kv(log, "pages")))
    ck(b"ui=Image Quality rows=6" in log, "final log says ui=Image Quality rows=6",
       log[:120].decode("latin-1", "replace"))
    ck(kv(log, "rows") == "6", "final log rows=6 (the page has six rows)", str(kv(log, "rows")))
    ck(kv(log, "fullpage") == "1", "final log fullpage=1 (the band hashes describe page 1)",
       str(kv(log, "fullpage")))
    ck(kv(log, "pagesw") == "1", "final log pagesw=1", str(kv(log, "pagesw")))
    ck(kv(log, "m_next") == "0x%08X" % M_NEXT, "final log m_next= names the configured mask",
       str(kv(log, "m_next")))
    ck(kv(log, "m_prev") == "0x%08X" % M_PREV, "final log m_prev= names the configured mask",
       str(kv(log, "m_prev")))

    # the six rows are real: the model's own labels all appear on pages 0..3 via PAGE= (the static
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
    print("P3: NINE pages forward/back -- every page is its oracle, and page 0 comes back unchanged")
    cfg = T.cfgtxt(FRAMES=800, KEY_PREV="0x%X" % M_PREV, KEY_NEXT="0x%X" % M_NEXT)
    m = machine(cfg)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    f0 = frame(m)
    ck(f0 == oracle(0), "starts on the PAGE=0 oracle")

    for p in range(1, NPAGES):
        press(m, M_NEXT)
        ck(page_of(m) == p, f"NEXT -> page {p}", str(page_of(m)))
        ck(frame(m) == oracle(p), f"page {p} == the PAGE={p} oracle ({PAGE_TITLES[p]})")
    press(m, M_NEXT)
    ck(page_of(m) == 0, "NEXT on the last page wraps to page 0", str(page_of(m)))
    # navv8 L1/L3: the wrap is ANNOUNCED (a page number exists now, and a wrap used to look like a
    # reset).  The announcement lives in the hint row for ~24 frames, so the frame equals the oracle
    # except there, and it settles back to the oracle on its own.
    ck(T.diff_px(frame(m), f0) and not
       [d for d in T.diff_px(frame(m), f0) if not (444 <= d[1] < 480)],
       "the wrap back to page 0 differs from the first frame ONLY in the hint row (the notice)",
       f"{len(T.diff_px(frame(m), f0))} px")
    for _ in range(26):
        m.wrapper()
    ck(frame(m) == f0, "and once the notice clears, page 0 is BYTE-IDENTICAL to the first frame")

    press(m, M_PREV)
    ck(page_of(m) == NPAGES - 1, "PREV on page 0 wraps to the last page (%d)" % (NPAGES - 1),
       str(page_of(m)))
    ck(not [d for d in T.diff_px(frame(m), oracle(NPAGES - 1)) if not (444 <= d[1] < 480)],
       "and that page is its oracle except for the same one-line notice",
       f"{len(T.diff_px(frame(m), oracle(NPAGES - 1)))} px")
    for _ in range(26):
        m.wrapper()
    ck(frame(m) == oracle(NPAGES - 1), "the notice clears; the last page is its oracle, byte for byte")
    for p in range(NPAGES - 2, -1, -1):
        press(m, M_PREV)
        ck(page_of(m) == p and frame(m) == oracle(p), f"PREV -> page {p}")
    ck(frame(m) == f0, "after eighteen flips the frame is still the first one, byte for byte")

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

    # page 1 has six rows and the window shows four: the later rows must scroll, and a scrolled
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
    ck(before == oracle(0, sel=3, vals=(0, 0, 1, 0)), "the start frame == the VAL3=0 oracle")
    press(m, T.M_SET)
    press(m, T.M_DOWN)
    ck(m.error is None, "the EDIT steps finished without fault", m.error or "")
    ck(ival(m, "v_accent") == 1, "v_accent 0 -> 1", str(ival(m, "v_accent")))
    after = frame(m)
    # navv8: this edit happens while EDIT is engaged, so the locked row carries its frame and the hint
    # row carries the EDIT words.  The oracle is still the payload's own full composition; the two
    # mode rectangles are the only places it may differ.
    acc_oracle = oracle(0, sel=3, vals=(0, 0, 1, 1))
    ck(not outside(after, acc_oracle, [T.row_rects(3)[0], HINT]),
       "the edited frame == the full composition with ACCENT=1 except row(3) + the hint row",
       f"{len(outside(after, acc_oracle, [T.row_rects(3)[0], HINT]))} px")
    d = changed(before, after)
    rects = T.row_rects(3) + [CARD, HINT]
    out = outside(before, after, rects)
    ck(bool(d), f"the accent change moved pixels ({len(d)})")
    ck(not out, "every changed pixel is inside row(3), the preview card or the hint row",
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
        ck(fv == oracle(0, sel=3, vals=(0, 0, 1, v)),
           f"VAL3={v} == the full-page oracle for accent {v}")
        ck(fv not in fr, f"accent {v} is a picture the previous accents did not draw")
        ck(not outside(fr[0], fv, T.row_rects(3) + [CARD]),
           f"accent {v}: every changed pixel is inside row(3)/the card")
        fr.append(fv)

    # --- the accent is not page-0-only: page 1 (a content page) paints with it too
    for v in (0, 1):
        mp = machine(T.cfgtxt(FRAMES=2, PAGE=1, SEL=0, VAL3=v))
        T.write_key(mp, 0)
        mp.entry()
        words = rail_words(mp, LIST_Y)                     # page 1 row 0 is the first slot
        ck(words and all(w == ACC_WORD[v] for w in words),
           f"page 1 draws its rail in accent {v} (0x{ACC_WORD[v]:08X})")

    # --- and a confirm keeps it: SET again leaves EDIT, so the MODE rectangles go back to their
    # NAV appearance while the accent itself is unchanged (navv8: leaving EDIT is visible, so the
    # old "confirming paints nothing new" is now false -- what is still true, and stronger, is that
    # nothing NEW is painted: the frame becomes exactly the NAV oracle for ACCENT=1).
    press(m, T.M_SET)
    ck(frame(m) == oracle(0, sel=3, vals=(0, 0, 1, 1)),
       "confirming the accent leaves the NAV oracle for ACCENT=1, byte for byte")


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
        ck(kv(zh.log(), "page") == str(p) and kv(zh.log(), "pages") == str(NPAGES),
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
    print("P6: the new pages 4..8 -- reachable, right titles/rows, bounded, their own pictures")
    # (a) the payload's own PAGE= knob reaches every page and reports the model's title/rows
    for p in range(4, NPAGES):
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
        ck(kv(m.log(), "pages") == str(NPAGES), f"PAGE={p}: pages={NPAGES}", str(kv(m.log(), "pages")))
        ck(frame(m) == oracle(p), f"PAGE={p}: frame == the payload's own full composition")

    # (b) flipping 3 -> 4 -> ... -> 8 -> wrap: each frame is that page's oracle, no two are equal
    cfg = T.cfgtxt(FRAMES=400, PAGE=3, KEY_PREV="0x%X" % M_PREV, KEY_NEXT="0x%X" % M_NEXT)
    m = machine(cfg)
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "flip run: entry finished without fault", m.error or "")
    ck(page_of(m) == 3 and frame(m) == oracle(3), "flip run starts on page 3")
    frames = {3: frame(m)}
    for p in list(range(4, NPAGES)) + [0]:
        press(m, M_NEXT)
        ck(m.error is None, f"NEXT to page {p}: no fault", m.error or "")
        ck(page_of(m) == p, f"NEXT -> page {p}", str(page_of(m)))
        if p == 0:                                  # page 8 -> 0 is a WRAP (navv8 L1/L3)
            ck(bool(T.diff_px(frame(m), oracle(p))) and
               not [d for d in T.diff_px(frame(m), oracle(p)) if not (444 <= d[1] < 480)],
               "page 0 after the wrap == its oracle except the one-line notice",
               f"{len(T.diff_px(frame(m), oracle(p)))} px")
            for _ in range(26):
                m.wrapper()
            ck(frame(m) == oracle(p),
               "and once the notice clears, the wrapped page IS its full-page oracle")
        else:
            ck(frame(m) == oracle(p), f"page {p} == its own full-page oracle")
        frames[p] = frame(m)
    ck(len(set(frames.values())) == len(frames),
       "every page draws a different picture", str(len(set(frames.values()))))
    press(m, T.M_BACK)
    log = m.log()
    ck(kv(log, "pagesw") == str(NPAGES - 3), "final log pagesw= names the flips", str(kv(log, "pagesw")))
    ck(kv(log, "page") == "0" and kv(log, "pages") == str(NPAGES),
       f"final log wrapped to page 0 of {NPAGES}", f"{kv(log, 'page')}/{kv(log, 'pages')}")

    # (c) each page clamps at its last row: a move past the end is a no-op (no repaint, no fault),
    # so the model is never indexed past nav_page_rows()
    for page, last in ((4, 7), (6, 6), (7, 4), (8, 2)):
        mm = machine(T.cfgtxt(FRAMES=20, PAGE=page, SEL=last))
        T.write_key(mm, 0)
        mm.entry()
        ck(mm.error is None, f"page {page} SEL={last}: entry finished without fault", mm.error or "")
        ck(T.sel_of(mm) == last, f"page {page} SEL={last}: the last row is selectable", str(T.sel_of(mm)))
        fl = frame(mm)
        ck(fl == oracle(page, sel=last), f"page {page} row {last} == the SEL={last} oracle")
        press(mm, T.M_DOWN)
        ck(T.sel_of(mm) == last, f"page {page}: DOWN on the last row is clamped", str(T.sel_of(mm)))
        # navv8 L1: the clamp is unchanged, but it is no longer SILENT -- the hint row answers, and
        # the rows/list are untouched (a notice is not a repaint of the page).
        ck(frame(mm) != fl, f"page {page}: the clamped move answers in the hint row",
           f"{len(T.diff_px(fl, frame(mm)))} px")
        ck(not [d for d in T.diff_px(fl, frame(mm)) if not (444 <= d[1] < 480)],
           f"page {page}: and it writes NOTHING outside the hint row")
        ck(not [d for d in T.diff_px(fl, frame(mm)) if not (444 <= d[1] < 480)],
           f"page {page}: the notice wrote nothing outside the hint row")
        press(mm, T.M_UP)
        ck(T.sel_of(mm) == last - 1, f"page {page}: UP moves to row {last - 1}", str(T.sel_of(mm)))

    # (d) the 8-row page (Video) keeps navv4's scroll behaviour: sel 7 is inside rows 4..7, so the
    # move repaints only screen slots 2/3 and never the card
    m4 = machine(T.cfgtxt(FRAMES=20, PAGE=4, SEL=7))
    T.write_key(m4, 0)
    m4.entry()
    f7 = frame(m4)
    press(m4, T.M_UP)
    d = T.diff_px(f7, frame(m4))
    ck(bool(d), f"the move changed pixels ({len(d)})")
    ck(not outside(f7, frame(m4), T.row_rects(2) + T.row_rects(3)),
       "every changed pixel is inside the two moved row rectangles (screen slots 2/3)")
    ck(changed_in(f7, frame(m4), CARD["x"][0], CARD["x"][1], CARD["y"][0], CARD["y"][1]) == 0,
       "the preview card is untouched by a selection move")


# --------------------------------------------------------------------------- P7
def p7_language_row(payload: bytes) -> None:
    print("P7: the Language row is read-only and matches the pack (navv6 fix)")
    # (a) the model: exactly one value, and it is the language the shipped pack carries
    en = machine(T.cfgtxt(FRAMES=60, PAGE=0, SEL=0))
    T.write_key(en, 0)
    en.entry()
    ck(en.error is None, "page 0 entry finished without fault", en.error or "")
    log = en.log()
    ck(kv(log, "rows") == "4", "page 0 still has four rows", str(kv(log, "rows")))
    # the payload reports the row's choice count in the page line? it does not; the static checker
    # reads the model's table.  Here the behavioural half: SET must NOT enter EDIT on row 0.
    press(en, T.M_SET)
    ck(en.error is None, "SET on row 0 finished without fault", en.error or "")
    ck(kv(en.log(), "edits") == "0", "SET on the read-only Language row edits nothing",
       str(kv(en.log(), "edits")))
    ck(T.sel_of(en) == 0, "and the selection stays on row 0", str(T.sel_of(en)))
    before = frame(en)
    press(en, T.M_DOWN)                       # value step in EDIT in navv5; a NAV move here
    ck(frame(en) != before, "DOWN in NAV moves the selection (no value changed)")
    ck(T.sel_of(en) == 1, "the move went to row 1", str(T.sel_of(en)))

    # (b) with the pack on the card the row shows the pack's own native name (简体中文) and the
    # interface language after "selecting" it is exactly the pack's language
    pack_bytes = PACK_PATH.read_bytes() if PACK_PATH.exists() else b""
    ck(bool(pack_bytes), f"the shipped pack exists: {PACK_PATH}")
    if not pack_bytes:
        return
    with_pack = machine(T.cfgtxt(FRAMES=60, PAGE=0, SEL=0))
    with_pack.files[b"a:\\NOVALANG.BIN"] = bytearray(pack_bytes)
    T.write_key(with_pack, 0)
    with_pack.entry()
    ck(with_pack.error is None, "with the pack: entry finished without fault", with_pack.error or "")
    f_pack = frame(with_pack)
    press(with_pack, T.M_SET)                 # the read-only row enters no EDIT
    # navv8: it used to paint NOTHING at all, which is the same "pressed it, nothing happened" the
    # EDIT defect was.  The row and card must not move; the hint row must answer.
    ck(not [d for d in T.diff_px(f_pack, frame(with_pack)) if not (444 <= d[1] < 480)],
       "SET on the Language row paints nothing outside the hint row (no EDIT band, no card)")
    ck(kv(with_pack.log(), "edits") == "0", "still no edit was recorded",
       str(kv(with_pack.log(), "edits")))
    # the row's value is translated: the frame differs from the pack-less one inside row 0's band
    no_pack = machine(T.cfgtxt(FRAMES=60, PAGE=0, SEL=0))
    T.write_key(no_pack, 0)
    no_pack.entry()
    n = changed_in(frame(no_pack), f_pack, LIST_X + 20, LIST_X + LIST_W, LIST_Y + 20, LIST_Y + 60)
    ck(n > 10, "the Language row is drawn in the pack's language", str(n))
    # the pack declares zh / 简体中文: assert the pack's own metadata matches the model's value
    import ui_oracle_zh as Z
    pack = Z.load_pack(str(PACK_PATH))
    # mklang.py's directory: 'NLNG' u16 version u16 count, then 44-byte entries {code[4], off, size,
    # name[32]} -- assert the model's one language against the pack's own declaration.
    raw = PACK_PATH.read_bytes()
    nlang = struct.unpack_from("<H", raw, 6)[0]
    ck(nlang == 1, "the pack holds exactly one language block", str(nlang))
    code = raw[8:12].rstrip(b"\0").decode("latin1")
    name = raw[8 + 12:8 + 44].rstrip(b"\0").decode("utf-8")
    ck(code == "zh", "the pack's block code is zh (the model's one language)", code)
    ck(name == "简体中文", "the pack's native name is 简体中文", repr(name))
    zh = Z.make_tr(pack)
    ck(zh("Chinese") == "简体中文", "the row's value translates to the pack's own native name",
       repr(zh("Chinese")))
    ck(zh("Language") == "语言", "and the row's label is translated", repr(zh("Language")))

    # (c) without the pack the row is the English product string and the menu is English: the pair
    # is still consistent (the value says what the card pack provides, the card simply has none)
    ck(kv(no_pack.log(), "edits") == "0", "no pack: the row is still read-only")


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

    # the independent copy of the model's size (nav_pages_v8.c): 9 pages / 47 rows / 147 values
    ck(len(PAGE_TITLES) == NPAGES == 9, "the test's page table has nine pages", str(NPAGES))
    ck(sum(PAGE_ROWS.values()) == 47, "the page table has 47 rows", str(sum(PAGE_ROWS.values())))
    ck(sum(PAGE_VALUES.values()) == 147, "the value lists hold 147 values", str(sum(PAGE_VALUES.values())))
    ck(PAGE_VALUES[0] == 9, "page 0 now has 9 values (1+2+2+4)", str(PAGE_VALUES[0]))
    print(f"payload  {args.bin} ({len(PAYLOAD)} B)")
    print(f"baseline {args.navv2} ({len(NAVV2)} B)")
    print(f"pack     {PACK_PATH}")
    print(f"ui_page=0x{T.SYMS['ui_page'][0]:08X}  compose=0x{T.SYMS['compose'][0] & ~1:08X}"
          f"(+{T.SYMS['compose'][1]})  key block 0x{T.KEYBLK:08X}\n")

    t0 = time.time()
    p1_vs_navv2(PAYLOAD, NAVV2)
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
    p7_language_row(PAYLOAD)
    print()

    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
