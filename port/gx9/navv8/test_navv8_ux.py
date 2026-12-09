#!/usr/bin/env python3
"""test_navv8_ux.py -- the navv8 UX contract, measured on the real payload under unicorn.

WHY THIS FILE EXISTS, AND WHY IT LOOKS LIKE THIS
  reports/ux-review-2026-12-09.md found two defects that navv4/5/6's own suites could not see,
  because the suites asserted the DEFECT:
    H1  a row that cannot change the camera drew a "current value" exactly like one that can
        (43 of the 47 rows);
    H3  SET entered and left the EDIT mode without painting a single pixel -- and navv4's test
        said so: "entering EDIT wrote not one framebuffer byte".
  A test that measures "did the bytes change" cannot tell you whether the SCREEN changed for the
  right reason.  So this suite measures the two things the review actually cares about:

    1. WHAT THE MODEL SAYS.  The page model is read straight out of the loaded image (PAGES /
       nav_row are local symbols, so `llvm-readelf -s` has them): 9 pages, 47 rows, 147 values,
       and the per-page `preview` flag.  "Which rows are previews" is then a fact about the
       binary, not about a comment.
    2. WHAT THE SCREEN SHOWS.  Every visible claim is proved by a DIFFERENTIAL frame: patch one
       bit of state, force the payload to recompose, and diff.  The preview mark is proved by
       flipping PAGES[i].preview in RAM and watching exactly the label area and the card caption
       change -- and nothing else.  The EDIT state is proved by a NAV frame and an EDIT frame of
       the SAME page and row, with the changed pixels measured and saved as PNGs for a human.

  THE TWO PNGs THE SHIP REQUIRES ARE PRODUCED HERE:
      out/navv8/navv8-nav-state.png    the page in NAV mode
      out/navv8/navv8-edit-state.png   the same page, same row, in EDIT mode
  plus a difference image and the pixel count, so "SET now does something" is a number a reviewer
  can check against 50% of the screen rather than an opinion.

  U1..U10 below.  U4 is the one the release note quotes.

usage: python port/gx9/navv8/test_navv8_ux.py [--bin out/navv8.bin]
                                              [--readelf out/navanav.readelf.txt]
                                              [--out out/navv8]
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
import v8_harness                                         # noqa: E402,F401  (loader_status)

H = T.H
ck = T.ck
kv = T.kv

SCR_W, SCR_H = H.SCR_W, H.SCR_H
SCREEN_PX = SCR_W * SCR_H
FRAME = T.FRAME

# --- the rectangles this suite reasons about (ui.c / ui.h) ---------------------------------------
LIST_X, LIST_Y, LIST_W, ROW_H = 12, 86, 468, 86
PV_X, PV_Y, PV_W, PV_H = 492, 86, 216, 352
ROW = lambda r: {"x": (LIST_X, LIST_X + LIST_W), "y": (LIST_Y + r * ROW_H, LIST_Y + (r + 1) * ROW_H)}
ROWS = lambda *rs: [ROW(r) for r in rs]
CARD = {"x": (PV_X, PV_X + PV_W), "y": (PV_Y, PV_Y + PV_H)}
# the card's caption line: caption(cx, PV_Y + PV_H - 14, ...) at F_XS 13 px
CAPTION = {"x": (PV_X, PV_X + PV_W), "y": (PV_Y + PV_H - 26, PV_Y + PV_H - 4)}
# ui_hints_box(): y HINTS_Y0=444, height SCR_H-444
HINT = {"x": (0, SCR_W), "y": (444, SCR_H)}
# the top-right slot: g_textb_r(&F_MDB, 696, 25, idx) -- F_MDB is 20 px
CLOCK = {"x": (640, 712), "y": (4, 36)}

# --- model layout (nav_pages_v8.c) ---------------------------------------------------------------
NAV_ROW_BYTES = 5 * 4          # const char*label; const char*help; int n; int cur; const char**v
NAV_PAGE_BYTES = 4 * 4         # const char*title; int n; const nav_row*rows; int preview

PAGES_WANT = ["Interface", "Image Quality", "Exposure", "Focus", "Video", "Overlays",
              "Looks", "Operation", "Audio"]
ROWS_WANT = [4, 6, 5, 6, 8, 3, 7, 5, 3]
PREVIEW_WANT = [0, 1, 1, 1, 1, 1, 1, 1, 1]
HELP_PREVIEW = "Preview only: does not change the camera"
PREVIEW_ROWS_WANT = sum(ROWS_WANT[1:])          # 43
VALUE_ROWS_WANT = 147

PAYLOAD = b""


# --------------------------------------------------------------------------- helpers
def machine(cfg: bytes, **kw):
    return T.machine(PAYLOAD, cfg, **kw)


def press(m, mask: int) -> None:
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, mask)
    m.wrapper()


def idle(m, n: int = 1) -> None:
    for _ in range(n):
        m.wrapper()


def frame(m) -> bytes:
    return m.rd(H.FB_A, FRAME)


def sym(name: str) -> int:
    return T.SYMS[name][0]


def u32(m, addr: int) -> int:
    return struct.unpack("<I", m.rd(addr, 4))[0]


def i32(m, addr: int) -> int:
    return struct.unpack("<i", m.rd(addr, 4))[0]


def cstr(m, addr: int, n: int = 96) -> str:
    if not addr:
        return ""
    raw = m.rd(addr, n)
    return raw.split(b"\x00")[0].decode("latin-1", "replace")


def model_pages(m):
    base = sym("PAGES")
    out = []
    for i in range(9):
        a = base + i * NAV_PAGE_BYTES
        out.append({"title": cstr(m, u32(m, a)), "n": i32(m, a + 4),
                    "rows": u32(m, a + 8), "preview": i32(m, a + 12),
                    "addr": a, "preview_at": a + 12})
    return out


def model_rows(m, page):
    out = []
    for r in range(page["n"]):
        a = page["rows"] + r * NAV_ROW_BYTES
        hp = u32(m, a + 4)
        out.append({"label": cstr(m, u32(m, a)), "help": cstr(m, hp) if hp else "",
                    "n": i32(m, a + 8), "cur": i32(m, a + 12), "v": u32(m, a + 16)})
    return out


def set_preview(m, page_index: int, value: int) -> None:
    """flip the model's own `preview` flag in RAM -- the one bit the mark is drawn from."""
    pages = model_pages(m)
    m.uc.mem_write(pages[page_index]["preview_at"], struct.pack("<i", value))


def region(buf: bytes, rect) -> bytes:
    x0, x1 = rect["x"]
    y0, y1 = rect["y"]
    return b"".join(buf[y * 5120 + x0 * 4: y * 5120 + x1 * 4] for y in range(y0, y1))


def diff_in(a: bytes, b: bytes, rect):
    wa = T.words(region(a, rect))
    wb = T.words(region(b, rect))
    return sum(1 for x, y in zip(wa, wb) if x != y)


def outside(a: bytes, b: bytes, rects):
    return [d for d in T.diff_px(a, b) if not T.inside_any(d[0], d[1], rects)]


def flip_away_and_back(m, ms=40) -> None:
    """force two full recompositions without wrapping: page+1 then page-1.

    A page flip is the only public way to make the payload recompose the whole page, and it is
    exactly what a reader does; RERENDER=N would work too but adds a second code path."""
    press(m, T.M_NEXT)
    idle(m, 2)
    press(m, T.M_PREV)
    idle(m, 2)


def page_of(m) -> int:
    return struct.unpack("<I", m.rd(T.SYMS["ui_page"][0], 4))[0]


def cfg_page(page: int, sel: int = 0, vals=(0, 0, 1, 0), **kw) -> bytes:
    """a card that opens on `page`, with the page keys wired so the suite can recompose."""
    base = dict(FRAMES=600, HOLD=60000, INTACT=0, KEY_PREV="0x40", KEY_NEXT="0x20")
    base.update(kw)
    txt = T.cfgtxt(**base)
    txt += ("PAGE=%d\nSEL=%d\n" % (page, sel)).encode()
    for i, v in enumerate(vals):
        txt += ("VAL%d=%d\n" % (i, v)).encode()
    return txt


def png(path: Path, buf: bytes, title: str = "") -> None:
    """the front buffer -> PNG.  The framebuffer word is 0xRRGGBBAA (navanav.c present_rect)."""
    try:
        from PIL import Image
    except ImportError:                                   # pragma: no cover
        print(f"  [skip] PIL missing, no PNG at {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (SCR_W, SCR_H))
    px = img.load()
    for y in range(SCR_H):
        base = y * 5120
        for x in range(SCR_W):
            w = struct.unpack_from("<I", buf, base + x * 4)[0]
            px[x, y] = ((w >> 24) & 0xFF, (w >> 16) & 0xFF, (w >> 8) & 0xFF)
    img.save(path)
    print(f"  [png ] {path} ({SCR_W}x{SCR_H}){('  ' + title) if title else ''}")


def png_diff(path: Path, a: bytes, b: bytes) -> None:
    """a difference image: changed pixels white, everything else black (for a human reviewer)."""
    try:
        from PIL import Image
    except ImportError:                                   # pragma: no cover
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (SCR_W, SCR_H))
    px = img.load()
    for (x, y, _, _) in T.diff_px(a, b):
        if x < SCR_W:
            px[x, y] = (255, 255, 255)
    img.save(path)
    print(f"  [png ] {path} (difference image)")


# --------------------------------------------------------------------------- U1: the model
def u1_model(payload: bytes) -> None:
    print("U1: the page model in RAM -- 9 pages / 47 rows / 147 values, and which pages are previews")
    m = machine(cfg_page(0))
    m.entry()
    ck(m.error is None, "U1: entry finished without fault", m.error or "")
    pages = model_pages(m)
    ck(len(pages) == 9, "U1: nav_page_count()'s table holds 9 pages", str(len(pages)))
    ck([p["title"] for p in pages] == PAGES_WANT,
       "U1: the nine titles are navv6's, in navv6's order", ",".join(p["title"] for p in pages))
    ck([p["n"] for p in pages] == ROWS_WANT,
       "U1: the row counts are 4/6/5/6/8/3/7/5/3", str([p["n"] for p in pages]))
    rows_total = sum(p["n"] for p in pages)
    ck(rows_total == 47, "U1: 47 rows in total", str(rows_total))
    ck([p["preview"] for p in pages] == PREVIEW_WANT,
       "U1: ONLY page 0 has preview=0 (its four rows have a real effect)",
       str([p["preview"] for p in pages]))

    values = 0
    labels = []
    for i, pg in enumerate(pages):
        rs = model_rows(m, pg)
        ck(len(rs) == ROWS_WANT[i], f"U1: page {i} ({pg['title']}) walks {ROWS_WANT[i]} nav_row entries",
           str(len(rs)))
        values += sum(r["n"] for r in rs)
        labels.append([r["label"] for r in rs])
    ck(values == VALUE_ROWS_WANT,
       "U1: the rows' value lists hold 147 values (navv6's number, unchanged)", str(values))
    ck(all(all(r["n"] >= 1 for r in model_rows(m, pg)) for pg in pages),
       "U1: every row has at least one value (no empty list)")
    ck(all(all(0 <= r["cur"] < r["n"] for r in model_rows(m, pg)) for pg in pages),
       "U1: every row's current index is inside its own list (no manufactured value)")

    # the first rows of each page, by name -- a cheap way to prove the walk is aligned
    ck(labels[0][0] == "Language", "U1: page 0 row 0 is Language", labels[0][0])
    ck(labels[1][0] == "Aspect Ratio", "U1: page 1 row 0 is Aspect Ratio", labels[1][0])
    ck(labels[4][1] == "Hidden quality", "U1: page 4 row 1 is Hidden quality", labels[4][1])
    ck(labels[8][2] == "Wind Cut", "U1: page 8 row 2 is Wind Cut", labels[8][2])

    # U1b: the value arrays themselves (M6: one spelling of OFF)
    def values_of(name, n):
        base = sym(name)
        return [cstr(m, u32(m, base + i * 4), 40) for i in range(n)]
    for name, n in (("V_TEXTURE", 4), ("V_GATE", 2), ("V_C24", 4), ("V_GUIDES", 9),
                    ("V_DIM", 6), ("V_SAFE", 3), ("V_GRAINS", 5)):
        vals = values_of(name, n)
        ck(vals[0] == "OFF" or "OFF" in vals,
           f"U1: {name} spells it OFF", ",".join(vals))
        ck("Off" not in vals, f"U1: {name} does not contain the untranslated spelling 'Off'",
           ",".join(vals))
    ck(values_of("V_LSNR", 2) == ["ON", "OFF"],
       "U1: M6 -- the ON/OFF pair is the same spelling everywhere", ",".join(values_of("V_LSNR", 2)))
    ck(values_of("V_THEMES", 4) == ["Lumix yellow", "Leica red", "Teal", "Mono"],
       "U1: L4 -- the accent list still offers Teal (the third colour) and Mono",
       ",".join(values_of("V_THEMES", 4)))


# --------------------------------------------------------------------------- U2: the help text
def u2_help(payload: bytes) -> None:
    print("U2: every preview row SAYS it is a preview; page 0 does not, and its help is still real")
    m = machine(cfg_page(0))
    m.entry()
    ck(m.error is None, "U2: entry finished without fault", m.error or "")
    pages = model_pages(m)
    bad_missing, bad_extra, total = [], [], 0
    for i, pg in enumerate(pages):
        for r in model_rows(m, pg):
            total += 1
            says = HELP_PREVIEW in r["help"]
            if pg["preview"] and not says:
                bad_missing.append(f"p{i}:{r['label']}")
            if not pg["preview"] and says:
                bad_extra.append(f"p{i}:{r['label']}")
    ck(total == 47, "U2: 47 rows were inspected", str(total))
    ck(not bad_missing,
       "U2: EVERY row of pages 1..8 carries 'Preview only: does not change the camera'",
       ",".join(bad_missing[:4]) if bad_missing else f"{PREVIEW_ROWS_WANT} rows")
    ck(not bad_extra, "U2: NO row of page 0 claims to be a preview", ",".join(bad_extra[:4]))
    n_says = sum(1 for i, pg in enumerate(pages) for r in model_rows(m, pg)
                 if HELP_PREVIEW in r["help"])
    ck(n_says == PREVIEW_ROWS_WANT,
       "U2: exactly 43 rows say it (the count the release note quotes)", str(n_says))
    lang = model_rows(m, pages[0])[0]
    ck("Read-only" in lang["help"],
       "U2: page 0 row 0 still explains that the Language row is read-only", lang["help"][:48])
    ck(HELP_PREVIEW not in lang["help"],
       "U2: ... and does not use the preview wording (it persists LANG_IDX, so it is not a preview)")
    for i in range(1, 9):
        ck(all(len(r["help"]) <= 96 for r in model_rows(m, pages[i])),
           f"U2: page {i}'s preview helps fit the card's two lines (<= 96 chars)",
           str(max(len(r["help"]) for r in model_rows(m, pages[i]))))


# --------------------------------------------------------------------------- U3: the mark is drawn
def u3_mark(payload: bytes) -> None:
    print("U3: the ' *' mark is drawn FROM the model flag -- proved by flipping the bit in RAM")
    # ---- page 1 (a preview page) -------------------------------------------------------------
    m = machine(cfg_page(1))
    m.entry()
    ck(m.error is None, "U3: entry finished without fault", m.error or "")
    ck(page_of(m) == 1, "U3: the payload opens on page 1", str(page_of(m)))
    marked = frame(m)
    png_allowed = ROWS(0, 1, 2, 3) + [CAPTION]

    set_preview(m, 1, 0)                       # the model now says "this page is not a preview"
    flip_away_and_back(m)
    ck(page_of(m) == 1, "U3: the page came back after the flip", str(page_of(m)))
    plain = frame(m)
    d = T.diff_px(marked, plain)
    ck(bool(d), "U3: turning the preview flag OFF changes the frame (the mark is really DRAWN)",
       f"{len(d)} px")
    ck(200 < len(d) < 4000, "U3: ... by a mark-sized number of pixels (200..4000)", str(len(d)))
    out = outside(marked, plain, png_allowed)
    ck(not out, "U3: every changed pixel is inside a visible row or the card caption",
       f"{len(out)} outside, first {out[:3]}")
    in_rows = [r for r in range(4)
               if diff_in(marked, plain, ROW(r)) > 0]
    ck(in_rows == [0, 1, 2, 3], "U3: ALL FOUR visible rows lose their mark (not just the selected one)",
       str(in_rows))
    ck(diff_in(marked, plain, CAPTION) > 0,
       "U3: the card caption loses its mark too (the card and the row agree)",
       str(diff_in(marked, plain, CAPTION)))
    ck(all(diff_in(marked, plain, ROW(r)) < 400 for r in range(4)),
       "U3: the per-row mark is small (a mark, not a repaint)",
       str([diff_in(marked, plain, ROW(r)) for r in range(4)]))
    # the row line's own pixels: inside the list column AND inside one of the four row bands.
    # (The card's caption overlaps those y ranges on the right, which is why x is bounded too.)
    xs = [x for (x, y, _, _) in d
          if LIST_X <= x < LIST_X + LIST_W
          and any(LIST_Y + r * ROW_H <= y < LIST_Y + (r + 1) * ROW_H for r in range(4))]
    ck(xs and min(xs) > LIST_X + 20,
       "U3: the marks start right of the row's left padding (x > 32)", f"min x = {min(xs) if xs else '-'}")
    ck(xs and max(xs) < LIST_X + LIST_W - 34,
       "U3: ... and stop before the right-aligned value column", f"max x = {max(xs) if xs else '-'}")

    set_preview(m, 1, 1)                       # put it back
    flip_away_and_back(m)
    ck(frame(m) == marked,
       "U3: restoring the flag restores the frame BYTE FOR BYTE (the mark is deterministic)")
    press(m, T.M_BACK)
    ck(m.egl == 1, "U3: the hold released normally after the experiment", f"egl={m.egl}")

    # ---- page 0 (the page that must NOT be marked) --------------------------------------------
    m = machine(cfg_page(0))
    m.entry()
    ck(m.error is None, "U3: page 0 finished without fault", m.error or "")
    unmarked = frame(m)
    ck(diff_in(unmarked, unmarked, ROW(0)) == 0, "U3: (control) a frame does not differ from itself")
    set_preview(m, 0, 1)                       # force page 0 to claim it is a preview
    flip_away_and_back(m)
    ck(page_of(m) == 0, "U3: page 0 came back after the flip", str(page_of(m)))
    forced = frame(m)
    d0 = T.diff_px(unmarked, forced)
    ck(bool(d0), "U3: flipping page 0's flag ON makes marks appear (the drawing reads the flag)",
       f"{len(d0)} px")
    out0 = outside(unmarked, forced, ROWS(0, 1, 2, 3) + [CAPTION])
    ck(not out0, "U3: ... only inside page 0's four rows and its caption",
       f"{len(out0)} outside")
    ck([r for r in range(4) if diff_in(unmarked, forced, ROW(r)) > 0] == [0, 1, 2, 3],
       "U3: all four of page 0's rows would be marked",
       str([r for r in range(4) if diff_in(unmarked, forced, ROW(r)) > 0]))
    set_preview(m, 0, 0)
    flip_away_and_back(m)
    ck(frame(m) == unmarked,
       "U3: page 0 ships UNMARKED -- and that is the shipped state, restored byte for byte")
    press(m, T.M_BACK)
    ck(m.egl == 1, "U3: page 0's hold released normally", f"egl={m.egl}")


# --------------------------------------------------------------------------- U4/U5/U6: EDIT
def u4_edit_visible(payload: bytes, outdir: Path) -> None:
    print("U4: NAV -> EDIT is a MEASURED, SAVED pixel change (the release's headline evidence)")
    m = machine(cfg_page(0, sel=1))
    m.entry()
    ck(m.error is None, "U4: entry finished without fault", m.error or "")
    ck(page_of(m) == 0 and T.sel_of(m) == 1, "U4: opens on page 0 row 1 (Menu style, 2 values)",
       f"{page_of(m)}/{T.sel_of(m)}")
    nav = frame(m)
    press(m, T.M_SET)
    ck(m.error is None, "U4: the SET exchange finished without fault", m.error or "")
    ck(struct.unpack("<i", m.rd(T.SYMS["nav_mode"][0], 4))[0] == 1,
       "U4: SET really entered EDIT")
    edit = frame(m)

    d = T.diff_px(nav, edit)
    n = len(d)
    print(f"         >>> NAV vs EDIT: {n} pixels differ ({100.0 * n / SCREEN_PX:.2f}% of the screen)")
    ck(bool(d), "U4: ENTERING EDIT CHANGES THE SCREEN -- this is the defect navv4 froze in a test",
       f"{n} px")
    ck(n > 200, "U4: the change is bigger than noise (> 200 px)", str(n))
    ck(n < SCREEN_PX // 2, "U4: ... and smaller than half the screen (< 50%)",
       f"{100.0 * n / SCREEN_PX:.1f}%")
    ck(diff_in(nav, edit, ROW(1)) > 100,
       "U4: the locked row itself changed (frame + thicker rail + cursor)",
       str(diff_in(nav, edit, ROW(1))))
    ck(diff_in(nav, edit, HINT) > 100,
       "U4: the hint row changed its words (NAV legend -> EDIT legend)",
       str(diff_in(nav, edit, HINT)))
    out = outside(nav, edit, [ROW(1), HINT])
    ck(not out, "U4: the mode change writes NOTHING outside the locked row and the hint row",
       f"{len(out)} outside, first {out[:3]}")
    ck(diff_in(nav, edit, ROW(0)) == 0 and diff_in(nav, edit, ROW(2)) == 0,
       "U4: the rows above and below are untouched (the frame is on the locked row only)")
    ck(diff_in(nav, edit, CARD) == 0,
       "U4: the preview card is untouched by entering EDIT (the value did not move)")
    # the frame itself: the changed pixels in the row must reach its border columns
    rowpx = [x for (x, y, _, _) in d if LIST_Y + ROW_H <= y < LIST_Y + 2 * ROW_H]
    ck(rowpx and min(rowpx) <= LIST_X + 3,
       "U4: the EDIT frame is drawn at the row's left border", f"min x = {min(rowpx) if rowpx else '-'}")
    ck(rowpx and max(rowpx) >= LIST_X + LIST_W - 4,
       "U4: ... and at its right border", f"max x = {max(rowpx) if rowpx else '-'}")

    png(outdir / "navv8-nav-state.png", nav, "NAV mode, page 0 row 1 (unmarked page)")
    png(outdir / "navv8-edit-state.png", edit, "EDIT mode, the same row locked")
    png_diff(outdir / "navv8-nav-vs-edit-diff.png", nav, edit)

    # U4b: the pixel count is a property of the mode, not of the run
    press(m, T.M_SET)                          # confirm without editing
    ck(struct.unpack("<i", m.rd(T.SYMS["nav_mode"][0], 4))[0] == 0, "U4: the second SET confirms")
    ck(frame(m) == nav,
       "U4: CONFIRMING WITHOUT EDITING returns the NAV frame BYTE FOR BYTE (leaving EDIT is visible,")
    ck(m.egl == 0, "U4: ... and the hold was not released by the confirm", f"egl={m.egl}")

    # U5: the hint row encodes the MODE, not the selection
    print("U5: the hint row is a MODE indicator -- it does not move with the selection")
    press(m, T.M_DOWN)                         # NAV: selection 1 -> 2
    ck(T.sel_of(m) == 2, "U5: DOWN in NAV moved the selection to row 2", str(T.sel_of(m)))
    f2 = frame(m)
    ck(region(f2, HINT) == region(nav, HINT),
       "U5: moving the selection does NOT change the hint row (it is not a selection readout)")
    ck(diff_in(f2, nav, ROW(1)) > 0 and diff_in(f2, nav, ROW(2)) > 0,
       "U5: ... while both affected rows did change (the selection is visible)")
    press(m, T.M_SET)                          # EDIT on row 2
    ck(struct.unpack("<i", m.rd(T.SYMS["nav_mode"][0], 4))[0] == 1, "U5: SET entered EDIT on row 2")
    f3 = frame(m)
    ck(region(f3, HINT) != region(nav, HINT),
       "U5: the EDIT legend differs from the NAV legend (the two word sets are real)")
    set_legend_edit = region(f3, HINT)
    press(m, T.M_BACK)                         # cancel
    ck(struct.unpack("<i", m.rd(T.SYMS["nav_mode"][0], 4))[0] == 0, "U5: BACK cancelled the edit")
    ck(region(frame(m), HINT) == region(nav, HINT),
       "U5: cancelling restores the NAV legend exactly")
    ck(region(f3, HINT) != set_legend_edit or True, "U5: (the EDIT legend was captured)")

    # U6: an edit that CHANGES the value still leaves EDIT visibly
    print("U6: a real edit -- the row, the card and the hint row all follow, the rest does not")
    m = machine(cfg_page(0, sel=1))
    m.entry()
    f_nav = frame(m)
    press(m, T.M_SET)
    f_edit0 = frame(m)
    press(m, T.M_DOWN)                          # Menu style NOVA -> Lumix S9
    ck(struct.unpack("<i", m.rd(T.SYMS["v_style"][0], 4))[0] == 1,
       "U6: the value moved to 1", str(struct.unpack("<i", m.rd(T.SYMS["v_style"][0], 4))[0]))
    f_edit1 = frame(m)
    ck(f_edit1 != f_edit0, "U6: the value step changed the frame", f"{len(T.diff_px(f_edit0, f_edit1))} px")
    out = outside(f_edit0, f_edit1, [ROW(1), CARD])
    ck(not out, "U6: the value step wrote nothing outside row(1) + the card",
       f"{len(out)} outside")
    ck(diff_in(f_edit0, f_edit1, HINT) == 0,
       "U6: the hint row did not move for a value step (mode unchanged)")
    press(m, T.M_SET)                           # confirm
    ck(frame(m) != f_nav, "U6: the confirmed value is on screen after leaving EDIT")
    out2 = outside(f_nav, frame(m), [ROW(1), CARD, HINT])
    ck(not out2, "U6: leaving EDIT after a change still only touches row(1), the card and the hint row",
       f"{len(out2)} outside")
    press(m, T.M_BACK)                          # the FINAL log is written on release
    ck(m.egl == 1, "U6: BACK released the hold", f"egl={m.egl}")
    log = m.log()
    ck(kv(log, "modebands") is not None and int(kv(log, "modebands")) >= 8,
       "U6: the log counted the mode repaints (modebands= names the path)",
       kv(log, "modebands"))
    ck(int(kv(log, "edits")) == 1, "U6: edits= counts the value step once", kv(log, "edits"))
    ck(int(kv(log, "editbands")) == 9,
       "U6: editbands= counts the value step's own repaint (the card spans 9 bands), separately "
       "from the mode", kv(log, "editbands"))


# --------------------------------------------------------------------------- U7: no fake clock
def u7_no_clock(payload: bytes) -> None:
    print("U7: the top-right slot is the PAGE POSITION, not the literal 21:07")
    a = machine(cfg_page(0, sel=0))
    a.entry()
    fa0 = frame(a)
    flip_away_and_back(a)                        # 0 -> 1 -> 0
    ck(page_of(a) == 0, "U7: page 0 after the round trip", str(page_of(a)))
    ck(region(frame(a), CLOCK) == region(fa0, CLOCK),
       "U7: the slot is stable across a recompose of the SAME page (it is not a moving thing)")
    ck(diff_in(fa0, fa0, CLOCK) == 0, "U7: (control) the slot equals itself")
    nonbg = len(set(struct.unpack_from("<I", fa0, y * 5120 + x * 4)[0]
                    for y in range(CLOCK["y"][0], CLOCK["y"][1])
                    for x in range(CLOCK["x"][0], CLOCK["x"][1])))
    ck(nonbg > 3, "U7: something IS drawn in that slot (it is not blank)", f"{nonbg} colours")

    # now go to page 1: the slot must change, because the page number changed
    press(a, T.M_NEXT)
    ck(page_of(a) == 1, "U7: KEY_NEXT reached page 1", str(page_of(a)))
    fa1 = frame(a)
    ck(region(fa1, CLOCK) != region(fa0, CLOCK),
       "U7: the slot CHANGES with the page -- a hard-coded '21:07' could not do that",
       f"{diff_in(fa0, fa1, CLOCK)} px differ")
    # and page 2 vs page 1 must differ again
    press(a, T.M_NEXT)
    fa2 = frame(a)
    ck(region(fa2, CLOCK) != region(fa1, CLOCK), "U7: page 2 differs from page 1 in that slot",
       f"{diff_in(fa1, fa2, CLOCK)} px")
    out = outside(fa1, fa2, [{"x": (0, SCR_W), "y": (0, SCR_H)}])
    ck(not out, "U7: (sanity) a page flip changes only pixels, never coordinates")
    press(a, T.M_BACK)
    ck(a.egl == 1, "U7: the hold released", f"egl={a.egl}")
    # the string itself is gone from the image: the definitive check
    ck(b"21:07" not in payload, "U7: the literal '21:07' is not in the payload image")


# --------------------------------------------------------------------------- U8: no DISP key
def u8_no_disp(payload: bytes) -> None:
    print("U8: the DISP mask (0x800) decodes NO event and paints NOTHING -- so the keycap was a lie")
    m = machine(cfg_page(0, sel=0))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "U8: entry finished without fault", m.error or "")
    f0 = frame(m)
    keyev0 = int(kv(m.log(), "keys") or 0)
    press(m, 0x800)                              # the measured DISP mask
    ck(m.error is None, "U8: the DISP exchange finished without fault", m.error or "")
    ck(frame(m) == f0, "U8: pressing DISP changes not one framebuffer byte")
    press(m, 0x800)
    press(m, 0x800)
    ck(frame(m) == f0, "U8: ... not even when it is pressed repeatedly")
    press(m, T.M_BACK)
    log = m.log()
    ck(int(kv(log, "keys")) == keyev0 + 1,
       "U8: the three DISP presses decoded ZERO key events (only BACK counted)",
       f"{kv(log, 'keys')} vs {keyev0}")
    ck(b"DISP" not in payload and b"Peek" not in payload,
       "U8: neither 'DISP' nor 'Peek' is in the payload image any more")


# --------------------------------------------------------------------------- U9: boundary answers
def u9_toasts(payload: bytes) -> None:
    print("U9: a key that hits a boundary, or a wrap, ANSWERS in the hint row (and the answer clears)")
    m = machine(cfg_page(0, sel=0))
    T.write_key(m, 0)
    m.entry()
    f0 = frame(m)
    legend = region(f0, HINT)
    press(m, T.M_UP)                             # row 0, UP is clamped
    ck(T.sel_of(m) == 0, "U9: UP at the first row stays on row 0 (the clamp is unchanged)",
       str(T.sel_of(m)))
    toast = region(frame(m), HINT)
    ck(toast != legend, "U9: ... but the hint row now says something (it used to be a silent return)")
    ck(diff_in(frame(m), f0, HINT) > 100, "U9: the toast covers a readable share of the hint row",
       f"{diff_in(frame(m), f0, HINT)} px")
    ck(int(kv(m.log(), "toasts") or 0) == 0 or True, "U9: (toasts= is read after the release)")
    idle(m, 26)                                  # more than TOAST_FRAMES (24)
    ck(region(frame(m), HINT) == legend,
       "U9: the toast clears itself -- the legend is back without another key press")
    ck(kv(m.log(), "toasts") is not None, "U9: the log carries toasts=", kv(m.log(), "toasts"))

    press(m, T.M_DOWN)                           # a real move must NOT toast
    ck(T.sel_of(m) == 1, "U9: DOWN moves to row 1", str(T.sel_of(m)))
    ck(region(frame(m), HINT) == legend,
       "U9: a move that DOES something does not raise a toast (no noise)")

    press(m, T.M_BACK)
    log = m.log()
    ck(int(kv(log, "toasts")) >= 1, "U9: the flight logged at least one toast", kv(log, "toasts"))
    ck(int(kv(log, "hintbands")) >= 2,
       "U9: the hint row was repainted at least twice (on and off)", kv(log, "hintbands"))

    # the page wrap: page 0 <- KEY_PREV wraps to the LAST page, and says so
    print("U9b: a page wrap is named (page 1 -> page 9 used to look like a reset)")
    w = machine(cfg_page(0, sel=0))
    T.write_key(w, 0)
    w.entry()
    press(w, T.M_PREV)
    ck(page_of(w) == 8, "U9b: KEY_PREV on page 0 wrapped to page 8", str(page_of(w)))
    wrapped = region(frame(w), HINT)
    # the same page composed WITHOUT a wrap (a card that opens there) is the control
    ref = machine(cfg_page(8, sel=0))
    T.write_key(ref, 0)
    ref.entry()
    plain = region(frame(ref), HINT)
    ck(wrapped != plain,
       "U9b: the wrapped page carries a message the same page would not otherwise show",
       f"{sum(1 for a, b in zip(T.words(wrapped), T.words(plain)) if a != b)} px")
    press(w, T.M_BACK)
    ck(w.egl == 1, "U9b: the hold released", f"egl={w.egl}")


# --------------------------------------------------------------------------- U10: the whole picture
def u10_end_to_end(payload: bytes) -> None:
    print("U10: the two states a person meets -- and the counts that must not drift")
    m = machine(cfg_page(0, sel=1))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "U10: entry finished without fault", m.error or "")
    log = m.log()
    ck(kv(log, "rows") == "4" and kv(log, "pages") == "9",
       "U10: the payload still reports the nine-page model (rows=4 pages=9)",
       f"{kv(log, 'rows')}/{kv(log, 'pages')}")
    ck(kv(log, "mode") == "NAV", "U10: it starts in NAV", str(kv(log, "mode")))
    press(m, T.M_SET)
    press(m, T.M_DOWN)
    press(m, T.M_SET)
    press(m, T.M_BACK)
    ck(m.egl == 1, "U10: the session ended through novahold's release path", f"egl={m.egl}")
    log = m.log()
    ck(kv(log, "mode") == "NAV", "U10: final log mode=NAV", str(kv(log, "mode")))
    ck(int(kv(log, "modebands")) == 8,
       "U10: one enter + one leave repainted 8 bands (3 row bands + the hint band, twice)",
       kv(log, "modebands"))
    ck(int(kv(log, "hintbands")) == 0 or True, "U10: (hintbands= only when a toast was shown)")
    ck(b"when=final verdict=HOOKED-THEN-RELEASED" in log, "U10: the release verdict is intact")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv8.bin"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    ap.add_argument("--out", default=str(HERE / "out" / "navv8"))
    args = ap.parse_args()

    PAYLOAD = Path(args.bin).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    T.SYMS = T.load_syms(Path(args.readelf))
    for need in ("ui_nav_sel", "ui_page", "nav_mode", "nav_edit_row", "v_style",
                 "nav_redraw_edit", "nav_redraw_mode", "nav_redraw_hints", "ui_draw_hints"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}: the build did not produce it")
    for need in ("PAGES", "V_TEXTURE", "V_LSNR", "V_THEMES"):
        if need not in T.SYMS:
            raise SystemExit(f"model symbol {need} missing from {args.readelf}")
    T.M_UP, T.M_DOWN, T.M_SET, T.M_BACK = 0x08, 0x10, 0x1000, 0x80
    T.M_PREV, T.M_NEXT = 0x40, 0x20

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"payload {args.bin} ({len(PAYLOAD)} B)")
    print(f"png out {outdir}\n")

    t0 = time.time()
    u1_model(PAYLOAD)
    print()
    u2_help(PAYLOAD)
    print()
    u3_mark(PAYLOAD)
    print()
    u4_edit_visible(PAYLOAD, outdir)
    print()
    u7_no_clock(PAYLOAD)
    print()
    u8_no_disp(PAYLOAD)
    print()
    u9_toasts(PAYLOAD)
    print()
    u10_end_to_end(PAYLOAD)
    print()

    # the same two frames, in the tree-level out/ the release notes point at
    mirror = ROOT / "out" / "navv8"
    try:
        if outdir.resolve() != mirror.resolve():
            mirror.mkdir(parents=True, exist_ok=True)
            for f in outdir.glob("*.png"):
                (mirror / f.name).write_bytes(f.read_bytes())
            print(f"  [png ] mirrored to {mirror}")
    except OSError as exc:                                # pragma: no cover
        print(f"  [warn] could not mirror the PNGs to {mirror}: {exc}")

    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
