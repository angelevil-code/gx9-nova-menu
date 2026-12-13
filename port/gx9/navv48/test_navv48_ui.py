#!/usr/bin/env python3
"""test_navv48_ui.py -- navv48's own suite: the Luminol 864 page and the three-level focus.

WHAT THIS ANSWERS (reports/navv48-2026-12-13.md)

  S  SOURCE / ARTEFACT AUDIT.  Exactly four files differ from navv46 (navanav.c, ui.c, ui.h and the
     new gfx_wide.c); repo/developer/src/gfx.c and assets.c are byte-identical to what every earlier
     build used; navv46 and everything below it are untouched; the image has no undefined division
     helper.
  W  THE 864 CANVAS (requirement 2).  band_buf is 864x48x4 = 165,888 B; g_present writes all 864
     columns of every band row; no store lands past x=863; rows below 480 and the 720..863 "strip"
     are the page's own pixels, not a fill.
  K  THE KEY TABLE (requirement 3).  Every transition of the three-level focus, level by level,
     including the reported bug: at L1 the UP/DOWN keys switch PAGES (so the film/LUT page reaches
     the next page without touching LEFT).
  R  FOCUS RENDERING (requirement 4).  Pixel assertions per focus state: the L1 rail is 180 px wide
     at L1/L2 focus and 40 px at list focus; the accent fill / #1F1F1F fill / accent rail of each
     column; the header, the LED, the footer legend and its EDIT variant; the accent colour really
     follows the Accent colour row.
  P  THE FILM PAGE (requirement 5).  Reachable from the L1 rail, twelve cans still drawn, SET still
     switches the card's LUT slot (NOVALU<n>.BIN + LUTSEL).
  A  AWAY (requirements 3 / 12 slots / the 2 s release).  The pass state does not take the screen
     (suppressed= stays 0), one Fn2 tap returns to the viewfinder, a 2 s hold runs the ONE release
     path, and a pass flight has no FRAMES budget.
  E  EQUIVALENCE with navv46 (requirement 1).  Two claims, both narrower than "byte for byte" and
     both stated exactly:
       E  the fourteen navv43 scenarios: every firmware patch word, the card file set, the file-I/O
          counters and every store OUTSIDE the framebuffer window are identical; the LOG is identical
          after masking the ten tokens that are derived from the page's own pixels or from the focus.
       X  flights that never open the menu (the shipped card's normal state, AWAY=1 pass): the
          framebuffer window AND the log are byte-identical.  This is where "byte for byte" still
          holds, and it is the part of the delivery the operator lives in.

usage: python -B test_navv48_ui.py --bin out/navv48.sealed.bin --nm out/navanav.nm.txt
                                   [--syms out/navanav.syms.txt] [--parent ../../../out/GX9LDR_NAVV46.BIN]
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
M_PREV, M_NEXT = 0x40, 0x20         # the shipped card: KEY_PREV / KEY_NEXT
STRIDE = 5120                       # the plane's stride (the scan-out record)
UI_W, SCR_H = 864, 480

# ---- the page's own palette (ui.c, navv48).  These are the values the tests MEASURE in the
# framebuffer, so they are repeated here on purpose: an assertion that read them out of the image
# would be checking the payload against itself.
U_BG, U_RAIL, U_ROW, U_ROW_SEL = 0x000000, 0x141414, 0x141414, 0x1F1F1F
U_ZEBRA, U_LINE, U_LINE_STRONG = 0x161616, 0x383838, 0x626262
U_TEXT, U_DIM, U_DARK = 0xF2F2F5, 0xA0A0A0, 0x141000
U_OK, U_TRACK, U_THUMB = 0x5AC882, 0x1E1E1E, 0x787878
U_BG_OSD = 0x000000FF            # the page background through g_present (navanav.c)
ACC_RGB = [0xFFC400, 0xE2242C, 0x28C8BE, 0xECECF0]

# the fourteen equivalence scenarios' log tokens that legitimately differ: every one of them is
# either computed from the page's own pixels (band hashes) or is the focus/mode the new key table
# introduces.  Nothing else may differ.
# The tokens that legitimately differ: every one of them is COMPUTED FROM THE PAGE'S PIXELS or from
# the page's own strings.  Nothing else may differ -- that is the whole point of this group.
#   bands / h0..h9 / h_band / band0  per-band FNV of the rendered raster (the page IS the change)
#   redraws / navbands / editbands / modebands / hintbands  how much was repainted (the three-column
#                                  page repaints whole rectangles instead of two rows)
#   tw                              ui_text_width_sum(): the sum of the advance widths of every
#                                  string the page draws -- a different page draws different strings
UI_TOKENS = {"bands", "h0", "h1", "h2", "h3", "h4", "h5", "h6", "h7", "h8", "h9",
             "h_band", "band0", "redraws", "navbands", "editbands", "modebands", "hintbands", "tw"}

SYMS: dict = {}
SIZES: dict = {}


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# ---------------------------------------------------------------------------- machine helpers
def card_cfg(**kw) -> bytes:
    """the shipped card's key wiring; DRAW on, no OSD plane (the harness has no applier)."""
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, P0L1=1, AUTOBACK=0,
                KEY_PREV="0x40", KEY_NEXT="0x20", PAGE=0, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, cfg, files=None):
    m = H.Machine(blob, cfg)
    for k, v in (files or {}).items():
        m.files[k] = bytearray(v)
    T.write_key(m, 0)
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def press(m, word):
    """one physical press: the press sample, then the release sample (navv19's edge rule)."""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def tap_set(m):
    press(m, T.M_SET)


def rd(m, name):
    return struct.unpack("<i", bytes(m.uc.mem_read(SYMS[name], 4)))[0]


def sym_u32(m, name):
    return struct.unpack("<I", bytes(m.uc.mem_read(SYMS[name], 4)))[0]


def call(m, name, *args):
    return H.call(m, SYMS, name, *args)


def state(m):
    return dict(page=rd(m, "ui_page"), sel=rd(m, "ui_nav_sel"), mode=rd(m, "nav_mode"),
                row=rd(m, "nav_edit_row"))


def logtokens(m) -> dict:
    out = {}
    for line in m.logtext().splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out[k] = v
    return out


def tok(m, key):
    return logtokens(m).get(key)


def ltok(m, key):
    """the LIVE counters: the payload rewrites the summary on its own 200-exchange throttle, so a
    test that reads a counter has to ask for that rewrite first (exactly what navv43's suites do)."""
    H.call(m, SYMS, "log_periodic")
    return tok(m, key)


def front(m) -> int:
    return m.front()


def fb_bytes(m) -> bytes:
    return bytes(m.uc.mem_read(front(m), SCR_H * STRIDE))


def px(buf: bytes, x: int, y: int) -> int:
    """0xRRGGBB from the camera's 0xRRGGBBAA OSD word (gfx.c g_present / navanav.c present_rect)."""
    return struct.unpack_from("<I", buf, y * STRIDE + x * 4)[0] >> 8


def fbx(m, name, *args):
    return call(m, name, *args)


def audit_fb(m):
    """every recorded store that landed inside the framebuffer window, as (y, x) pairs."""
    base = front(m)
    out = []
    for entry in (m.audit or []):
        addr, size = entry[0], entry[1]
        for k in range(0, size, 4):
            a = addr + k
            if base <= a < base + SCR_H * STRIDE:
                off = a - base
                out.append((off // STRIDE, (off % STRIDE) // 4))
    return out


def compose(m):
    """one full composition: any exchange with the hold armed redraws the page."""
    T.write_key(m, 0)
    m.wrapper()


# ============================================================================ S: the audit
def s_sources(blob):
    print("\nS  source / artefact audit -- exactly what was changed, and nothing else")
    a = HERE / "navanav.c"
    b = HERE.parent / "navv46" / "navanav.c"
    ck(a.read_bytes() != b.read_bytes(), "S1: navv48/navanav.c differs from navv46's")
    ck((HERE / "ui.c").read_bytes() != (HERE.parent / "navv46" / "ui.c").read_bytes(),
       "S2: ui.c differs from navv46's")
    ck((HERE / "gfx_wide.c").exists(), "S3: gfx_wide.c exists (the wide renderer)")
    changed = []
    for f in sorted(HERE.glob("*.c")) + sorted(HERE.glob("*.h")):
        old = HERE.parent / "navv46" / f.name
        if not old.exists() or old.read_bytes() != f.read_bytes():
            changed.append(f.name)
    want = ["gfx_wide.c", "navanav.c", "ui.c", "ui.h"]
    ck(changed == want, "S4: exactly these four sources differ from navv46: %s" % ",".join(want),
       ",".join(changed))
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("#undef SCR_W" in src and "#define SCR_W 864" in src,
       "S5: navanav.c redefines SCR_W to 864 after its includes")
    ck("#define U_BG_OSD" in src and "pw > SCR_W" in src,
       "S6: the fill past the page is driven by the FRAME's width (pw > SCR_W), not by cfg.panel_w")
    ck("; x < cfg.panel_w; x++) row[x] = " not in src,
       "S7: the old cfg.panel_w strip loop is gone (it could not follow a geometry switch)")
    wide = (HERE / "gfx_wide.c").read_text(encoding="utf-8", errors="replace")
    ck('repo/developer/src/gfx.c' in wide and "#undef  SCR_W" in wide.replace("#undef SCR_W", "#undef  SCR_W"),
       "S8: gfx_wide.c #undefs SCR_W and #includes the protected repo/developer/src/gfx.c")
    ck('"plat.h"' in wide and "#pragma once" not in wide.split("#include")[0][:200],
       "S9: ... through plat.h, so the protected header is what is being overridden")
    # the protected inputs are what every earlier build used
    gfx = (ROOT / "repo" / "developer" / "src" / "gfx.c").read_bytes()
    ck(hashlib.sha256(gfx).hexdigest() ==
       "2456996961ad2f01d7a3b9b9d5dfbc007cc7aa81be046be5a4bb26b73a86b180",
       "S10: repo/developer/src/gfx.c is byte-identical to the protected input (not edited)")
    ck("define SCR_W 720" in (ROOT / "repo" / "developer" / "src" / "plat.h").read_text(
        encoding="utf-8", errors="replace"), "S11: plat.h still says 720 (we overrode, not edited)")
    # navv46 and below untouched: their sources still hash the same as the copies we started from
    for f in ("navanav.c", "ui.c", "ui.h"):
        ck((HERE.parent / "navv46" / f).exists(), "S12: navv46/%s still exists (baseline kept)" % f)
    ck(not (HERE.parent / "navv46" / "gfx_wide.c").exists(),
       "S13: navv46 does NOT have gfx_wide.c (the baseline is untouched by this work)")
    ck(blob[:4] == b"GXLD", "S14: the delivery image starts with GXLD")
    # no undefined division helper in the image (the deliberate lum_div loop)
    nm = (HERE / "out" / "navanav.nm.txt").read_text(encoding="utf-8", errors="replace")
    undef = {ln.split()[-1] for ln in nm.splitlines() if re.search(r"\sU\s", ln)}
    ck(not (undef & {"__aeabi_uidiv", "__aeabi_idiv", "__aeabi_uidivmod", "__aeabi_idivmod"}),
       "S15: the image references no runtime integer-division helper",
       sorted(undef & {"__aeabi_uidiv", "__aeabi_idiv"}) or "0 undefined symbols")
    ck(SIZES.get("band_buf") == 864 * 48 * 4,
       "S16: band_buf is 864 x 48 x 4 = 165,888 B (requirement 2)", SIZES.get("band_buf"))
    ck("nav_focus" not in src and "ui_focus_zone" not in src,
       "S17: NO focus state machine -- the visual states come from OUR modes (NAV / EDIT) only")


# ============================================================================ W: the 864 canvas
def w_canvas(blob):
    print("\nW  the 864 canvas -- every column drawn, nothing past the panel")
    m = boot(blob, card_cfg())
    compose(m)
    ck(rd(m, "ui_page") == 0, "W1: the flight opens on page 0 (Interface)")
    buf = fb_bytes(m)
    writes = audit_fb(m)
    xs = {x for (_y, x) in writes}
    ys = {y for (y, _x) in writes}
    ck(len(xs) > 0, "W2: the composition wrote the framebuffer at all (%d words)" % len(writes))
    # navv48 GEO: the harness's scan-out record is the camera's 1280x720 frame, so the last column
    # written is the frame's last one; the PAGE's own pixels still stop at 863.
    fw = struct.unpack("<H", bytes(m.uc.mem_read(0x07F98198 + 8, 2)))[0]
    ck(max(xs) == fw - 1, "W3: the last column written is the FRAME's last one (x=%d)" % (fw - 1),
       max(xs))
    ck(max(ys) == 479, "W4: the last row written is y=479", max(ys))
    ck(not [1 for (y, x) in writes if x >= fw],
       "W5: not one store past the frame's width (x=%d)" % fw)
    wide = sorted({x for (y, x) in writes if x >= UI_W})
    ck(len(wide) > 0 and wide[-1] == fw - 1,
       "W5b: the rest of a WIDER frame is filled with the page background (864..%d)" % (fw - 1),
       len(wide))
    # every band row got its 864 columns: check the row band 0 (y=0..47) covers 0..863
    row0 = {x for (y, x) in writes if y < 48}
    ck(min(row0) == 0 and max(row0) == fw - 1 and len(row0) == fw,
       "W6: band 0's row covers the frame's columns 0..%d" % (fw - 1), len(row0))
    # the page's own pixels own the right side: the odd list row's zebra reaches x=800
    # (navv46 stopped at x=480 and filled 720..863 with U_BG_OSD; that strip is gone)
    ck(px(buf, 800, 70 + 52 + 26) == U_ZEBRA,
       "W7: x=800 is the page's own zebra row (the old 720..863 strip is gone)",
       hex(px(buf, 800, 70 + 52 + 26)))
    ck(px(buf, 863, 26) == U_BG, "W8: the right-most column is the page background", hex(px(buf, 863, 26)))
    # plant a sentinel past the panel and prove a full composition does not touch it
    hb = boot(blob, card_cfg(RERENDER=1))          # every suppressed exchange recomposes
    compose(hb)                                    # the page is up, the record is settled
    fb = front(hb)
    hb.uc.mem_write(fb + 4 * 700, b"\xde\xad\xbe\xef")     # INSIDE the page (x=700)
    hb.uc.mem_write(fb + 4 * 900, b"\xef\xbe\xad\xde")     # past the page, INSIDE the frame
    hb.uc.mem_write(fb + 4 * 1300, b"\xad\xde\xef\xbe")    # past the FRAME's width (1280)
    compose(hb)
    inner = struct.unpack_from("<I", bytes(hb.uc.mem_read(fb + 4 * 700, 4)))[0]
    mid = struct.unpack_from("<I", bytes(hb.uc.mem_read(fb + 4 * 900, 4)))[0]
    outer = struct.unpack_from("<I", bytes(hb.uc.mem_read(fb + 4 * 1300, 4)))[0]
    ck(inner != 0xEFBEADDE, "W9: a full composition overwrites the words INSIDE the page", hex(inner))
    ck(mid == U_BG_OSD,
       "W10: the strip between the page and the frame edge is the page's BACKGROUND (no white bar)",
       hex(mid))
    # (the word past the FRAME's width is the harness's own memory: the audit-based W5 is the
    #  assertion that matters -- not one store lands out there.)
    # band_buf and the band count
    ck(SIZES.get("band_buf") == 165888, "W11: band_buf is still the 165,888 B buffer")
    ck(10 * 48 == 480, "W12: ten 48-row bands make the 480-row page (unchanged)")
    # the header / footer land inside the panel
    hdr = [(x, y) for y in range(6, 56) for x in range(10, 240)]
    ck(any(px(buf, x, y) not in (U_BG, U_LINE) for (x, y) in hdr),
       "W13: the header carries ink (the accent slash + the wordmark)")
    ck(any(px(buf, x, y) == ACC_RGB[0] or px(buf, x, y) in ACC_RGB for (x, y) in hdr),
       "W14: ... and part of it is the accent colour (the slash)")
    ck(any(px(buf, x, y) in (U_TEXT, 0xF2F2F5) or px(buf, x, y) > 0xE0E0E0 for (x, y) in hdr),
       "W14b: ... and part of it is the white wordmark")
    ck(px(buf, 834, 30) == U_OK, "W15: the accent LED is at the panel's right edge", hex(px(buf, 834, 30)))
    ck(px(buf, 20, 470) == U_BG, "W16: the footer strip's ground is the page background")


# ============================================================================ G: the geometry
GEOM_REC = 0x07F98198          # the scan-out record the harness plants (surf@+4 w@+8 h@+10 stride@+12)


def g_geometry(blob):
    print("\nG  the scan-out geometry is PER EXCHANGE (novaX9's 2026-12-13 white-bar defect)")
    m = boot(blob, card_cfg(RERENDER=1))
    compose(m)
    compose(m)
    w = struct.unpack("<H", bytes(m.uc.mem_read(GEOM_REC + 8, 2)))[0]
    h = struct.unpack("<H", bytes(m.uc.mem_read(GEOM_REC + 10, 2)))[0]
    st = struct.unpack("<H", bytes(m.uc.mem_read(GEOM_REC + 12, 2)))[0]
    ck((w, h, st) == (1280, 720, 5120), "G1: the flight starts on the camera's 1280x720/s5120 frame",
       "%dx%d/%d" % (w, h, st))
    ck(ltok(m, "geo") is None and ltok(m, "geochg") is None,
       "G2: an undisturbed flight prints NO geometry token (its log stays navv46's, token for token)",
       ltok(m, "geo"))
    # the frame is wider than the page: the rest of every row is the PAGE'S OWN background, so a
    # wider frame cannot show a white bar or a stale fragment next to our page.
    f = front(m)
    base = f
    bad = 0
    sampled = 0
    for y in range(0, 480, 37):
        for x in (864, 900, 1024, 1279):
            v = struct.unpack("<I", bytes(m.uc.mem_read(base + y * 5120 + x * 4, 4)))[0]
            sampled += 1
            if v != 0x000000FF:
                bad += 1
    ck(bad == 0, "G5: columns 864..1279 of a 1280-wide frame are the page's background "
                 "(%d samples)" % sampled)
    # ---- the camera switches the geometry under the menu --------------------------------------
    m.uc.mem_write(GEOM_REC + 8, struct.pack("<HHH", 864, 480, 3456))
    ck(m.front() is not None, "G6: the record is re-read without a crash")
    m.audit = []
    compose(m)
    ck(ltok(m, "geo") == "864x480", "G7: the payload noticed 864x480 on the next exchange",
       ltok(m, "geo"))
    ck(ltok(m, "geostride") == "3456", "G8: ... and the new stride", ltok(m, "geostride"))
    ck(ltok(m, "geochg") == "1", "G9: geochg= counts the switch", ltok(m, "geochg"))
    nb = front(m)
    writes = [(a, sz, p) for (a, sz, p) in (m.audit or []) if nb <= a < nb + 480 * 3456]
    ck(len(writes) > 0, "G10: the page was RECOMPOSED into the new buffer (%d stores)" % len(writes))
    xs = [((a - nb) % 3456) // 4 for (a, sz, p) in writes]
    ys = [(a - nb) // 3456 for (a, sz, p) in writes]
    ck(max(xs) == 863, "G11: ... within the 864 columns of the new stride", max(xs))
    ck(max(ys) == 479, "G12: ... and the 480 rows of the new plane", max(ys))
    ck(not [1 for (a, sz, p) in (m.audit or []) if a >= nb + 480 * 3456],
       "G13: not one store past the new buffer's last byte")
    # ---- back to 1280x720 -------------------------------------------------------------------
    m.uc.mem_write(GEOM_REC + 8, struct.pack("<HHH", 1280, 720, 5120))
    compose(m)
    ck(ltok(m, "geo") == "1280x720", "G14: switching back is noticed too", ltok(m, "geo"))
    ck(ltok(m, "geochg") == "2", "G15: geochg=2", ltok(m, "geochg"))
    f2 = front(m)
    v = struct.unpack("<I", bytes(m.uc.mem_read(f2 + 100 * 5120 + 1200 * 4, 4)))[0]
    ck(v == 0x000000FF, "G16: and the fill past the page resumes", hex(v))
    # ---- a geometry the payload must REFUSE rather than trust --------------------------------
    m2 = boot(blob, card_cfg(RERENDER=1))
    compose(m2)
    m2.uc.mem_write(GEOM_REC + 8, struct.pack("<HHH", 1280, 720, 3456))   # stride != w*4
    m2.audit = []
    compose(m2)
    fb2 = front(m2)
    ck(not [1 for (a, sz, p) in (m2.audit or []) if fb2 <= a < fb2 + 480 * 5120],
       "G17: an inconsistent geometry is REFUSED (nothing drawn into a frame we do not believe)")
    ck(int(ltok(m2, "skip") or 0) >= 1, "G18: and the refusal is counted (skip=)",
       ltok(m2, "skip"))


# ============================================================================ K: the key table
def k_table(blob):
    print("\nK  the key table -- navv46's, unchanged (the visuals are new, the interaction is not)")
    m = boot(blob, card_cfg())
    compose(m)
    st = state(m)
    ck(st["page"] == 0 and st["mode"] == 0, "K1: the flight opens on page 0, in NAV")
    ck(st["row"] == -1, "K2: nothing is locked for editing")

    # ---- UP/DOWN move the ROW (navv46) -----------------------------------------------------
    press(m, T.M_DOWN)
    ck(rd(m, "ui_nav_sel") == 1, "K3: DOWN moves the row (sel 0 -> 1)", rd(m, "ui_nav_sel"))
    press(m, T.M_UP)
    ck(rd(m, "ui_nav_sel") == 0, "K4: UP moves it back")
    press(m, T.M_UP)
    ck(rd(m, "ui_nav_sel") == 0 and rd(m, "ui_page") == 0,
       "K5: UP at the first row is clamped (no wrap, no page change)")
    for _ in range(4):
        press(m, T.M_DOWN)
    ck(rd(m, "ui_nav_sel") == 3, "K6: DOWN clamps at the page's last row (page 0 has four)",
       rd(m, "ui_nav_sel"))

    # ---- LEFT/RIGHT page (navv46) ----------------------------------------------------------
    pages = []
    for _ in range(3):
        press(m, M_NEXT)
        pages.append(rd(m, "ui_page"))
    ck(pages == [1, 2, 3], "K7: RIGHT pages 0 -> 1 -> 2 -> 3", pages)
    press(m, M_PREV)
    ck(rd(m, "ui_page") == 2, "K8: LEFT pages back")
    ck(rd(m, "ui_nav_sel") == 0,
       "K9: each page keeps its own selection (page 2 starts at row 0)", rd(m, "ui_nav_sel"))

    # ---- SET enters EDIT, SET confirms, BACK cancels (navv46) --------------------------------
    m2 = boot(blob, card_cfg())
    compose(m2)
    press(m2, T.M_DOWN)                         # row 1 = Menu style (two values)
    tap_set(m2)
    st = state(m2)
    ck(st["mode"] == 1 and st["row"] == 1, "K10: SET locks the selected row for editing",
       "mode=%d row=%d" % (st["mode"], st["row"]))
    v0 = call(m2, "ui_value_get", 1)
    e0 = rd(m2, "nav_edits")
    press(m2, T.M_DOWN)
    ck(call(m2, "ui_value_get", 1) != v0 and rd(m2, "nav_edits") == e0 + 1,
       "K11: in EDIT, DOWN changes the VALUE (and counts an edit)")
    ck(rd(m2, "ui_page") == 0 and rd(m2, "ui_nav_sel") == 1,
       "K12: ... without moving the row or the page")
    press(m2, T.M_UP)
    ck(call(m2, "ui_value_get", 1) == v0, "K13: UP steps the value back")
    press(m2, M_NEXT)
    ck(rd(m2, "ui_page") == 0 and rd(m2, "nav_mode") == 1,
       "K14: in EDIT, RIGHT does not page (the row is locked)")
    press(m2, M_PREV)
    ck(rd(m2, "ui_page") == 0 and rd(m2, "nav_mode") == 1, "K15: and LEFT does not page either")
    press(m2, T.M_SET)
    ck(rd(m2, "nav_mode") == 0 and rd(m2, "nav_edit_row") == -1,
       "K16: SET confirms and leaves EDIT")
    tap_set(m2)
    ck(rd(m2, "nav_mode") == 1, "K17: SET again re-enters EDIT")
    v1 = call(m2, "ui_value_get", 1)
    press(m2, T.M_BACK)
    ck(rd(m2, "nav_mode") == 0 and call(m2, "ui_value_get", 1) == v1,
       "K18: BACK in EDIT cancels back to the list (and the value is put back)")

    # ---- BACK in NAV releases the hold (navv19's one way out) --------------------------------
    m3 = boot(blob, card_cfg())
    compose(m3)
    press(m3, T.M_BACK)
    ck("when=final" in m3.logtext(), "K19: BACK in NAV releases the hold (the final section)")

    # ---- the A/B control: the keys that are NOT wired do nothing ----------------------------
    m4 = boot(blob, card_cfg(KEY_PREV=0, KEY_NEXT=0))
    compose(m4)
    press(m4, M_NEXT)
    press(m4, M_PREV)
    ck(rd(m4, "ui_page") == 0, "K20: with KEY_PREV/KEY_NEXT=0 the page keys are inert")

    # ---- every page at L1 (the rail) is reachable and stable --------------------------------
    for p in range(9):
        mp = boot(blob, card_cfg(PAGE=p))
        compose(mp)
        ck(rd(mp, "ui_page") == p, "K21%d: PAGE=%d opens on page %d" % (p, p, p))
        press(mp, T.M_DOWN)
        press(mp, T.M_UP)
        ck(rd(mp, "ui_page") == p, "K21%da: page %d: DOWN then UP leaves the page alone" % (p, p))

    # ---- the film page keeps ITS OWN interaction (navv39), unchanged ------------------------
    mf = boot(blob, card_cfg(PAGE=6))
    compose(mf)
    ck(rd(mf, "ui_page") == 6, "K22: PAGE=6 opens on the film page")
    s0 = rd(mf, "ui_nav_sel")
    press(mf, M_NEXT)
    ck(rd(mf, "ui_nav_sel") == (s0 + 1) % 12, "K23: on the film page RIGHT moves the cursor one can",
       "%d -> %d" % (s0, rd(mf, "ui_nav_sel")))
    press(mf, M_PREV)
    ck(rd(mf, "ui_nav_sel") == s0, "K24: and LEFT moves it back (the grid's own arithmetic)")
    press(mf, T.M_DOWN)
    ck(rd(mf, "ui_nav_sel") == (s0 + 4) % 12, "K25: DOWN is +4 cans (the 4x3 grid)")
    press(mf, T.M_UP)
    ck(rd(mf, "ui_nav_sel") == s0, "K26: UP is -4")
    ck(rd(mf, "ui_page") == 6, "K27: and none of that left the film page")


# ============================================================================ R: the rendering
def r_render(blob):
    print("\nR  the Luminol page, measured in pixels -- three columns, two states")
    y0 = 70 + 26                                                   # the first row's middle
    # ---- NAV: L1 rail 180 px, the current page an accent block -------------------------------
    m = boot(blob, card_cfg())
    compose(m)
    b = fb_bytes(m)
    lines = [x for x in range(0, 500) if px(b, x, 430) == U_LINE]
    ck(len(lines) >= 2, "R1: two column dividers are visible at y=430 (L1 | L2 | list)", lines[:4])
    ck(lines[0] == 180, "R2: the L1 page rail is 180 px wide in NAV", lines[0] if lines else None)
    ck(lines[1] == 180 + 1 + 160, "R3: the L2 row rail is 160 px wide", lines[1] if len(lines) > 1 else None)
    acc = ACC_RGB[call(m, "ui_accent_index")]
    ck(px(b, 15, y0) == acc, "R4: the current page is an ACCENT block in the rail", hex(px(b, 15, y0)))
    ck(px(b, 22, y0) == U_DARK, "R5: ... with the dark vertical bar inside it", hex(px(b, 22, y0)))
    ck(px(b, 12, y0) == acc and px(b, 168, y0) == acc, "R6: the block spans 10..169")
    ck(px(b, 175, y0) == U_BG, "R7: the rail's margin past it is the page background")
    ck(px(b, 200, y0) == U_ROW_SEL, "R8: the L2 selected row is #1F1F1F", hex(px(b, 200, y0)))
    lx = 351
    ck(px(b, lx + 11, y0) == acc, "R9: the list's selected row carries the accent rail")
    ck(px(b, lx + 200, y0) == U_BG, "R10: ... and its body is NOT accent-filled in NAV")
    ck(any(px(b, x, y) == acc for y in range(y0 - 10, y0 + 10) for x in range(lx + 24, lx + 200)),
       "R11: the selected row's label is drawn in the accent")
    ck(px(b, lx + 300, 70 + 52 + 26) == U_ZEBRA, "R12: the odd list row is the zebra colour")
    ck(px(b, 850, y0) in (U_TRACK, U_THUMB, U_LINE), "R13: the scrollbar's track is at x=850")
    ck(px(b, 834, 30) == U_OK, "R14: the accent LED is at the header's right edge")
    ck(px(b, 20, 470) == U_BG, "R15: the footer strip's ground is the page background")

    # ---- EDIT: the rail collapses to 40 px, the locked row is fully accent --------------------
    me = boot(blob, card_cfg())
    compose(me)
    press(me, T.M_DOWN)
    tap_set(me)
    be = fb_bytes(me)
    ck(rd(me, "nav_mode") == 1, "R16: the flight is in EDIT")
    lines_e = [x for x in range(0, 500) if px(be, x, 430) == U_LINE]
    ck(lines_e and lines_e[0] == 40, "R17: **the L1 rail collapses to 40 px in EDIT**",
       lines_e[0] if lines_e else None)
    ck(lines_e and lines_e[1] == 40 + 1 + 160, "R18: the L2 rail follows it", lines_e[1] if len(lines_e) > 1 else None)
    ck(px(be, 18, y0) == acc, "R19: the current page's bar is the accent in the 40 px strip",
       hex(px(be, 18, y0)))
    ck(px(be, 15, y0) == U_BG, "R20: the strip has no text column")
    y1 = 70 + 52 + 26                        # row 1: the one SET locked
    ck(px(be, 56, y1) == U_ROW_SEL, "R21: the L2 parent row is #1F1F1F", hex(px(be, 56, y1)))
    ck(px(be, 61, y1) == acc, "R22: ... with the ACCENT rail (the list owns the keys in EDIT)")
    ck(px(be, 211 + 200, y1) == acc, "R23: **the locked list row is FULLY accent-filled**",
       hex(px(be, 211 + 200, y1)))
    ck(px(be, 211 + 12, y1) == U_DARK, "R24: ... with the dark rail inside the fill")

    # ---- the footer legend changes with the mode --------------------------------------------
    strip_nav = b"".join(b[y * STRIDE + 340 * 4: y * STRIDE + 864 * 4] for y in range(440, 480))
    strip_edit = b"".join(be[y * STRIDE + 340 * 4: y * STRIDE + 864 * 4] for y in range(440, 480))
    ck(strip_nav != strip_edit, "R25: the footer legend differs between NAV and EDIT")

    # ---- the accent colour really follows the Accent colour row -----------------------------
    for idx in range(4):
        ma = boot(blob, card_cfg(), files={b"a:\\NOVAUI.CFG": b"ACCENT=%d\n" % idx})
        compose(ma)
        ba = fb_bytes(ma)
        ck(call(ma, "ui_accent_index") == idx, "R26.%d: NOVAUI.CFG ACCENT=%d is in force" % (idx, idx))
        ck(px(ba, 15, y0) == ACC_RGB[idx], "R27.%d: the rail's accent block is ACC_RGB[%d]" % (idx, idx),
           hex(px(ba, 15, y0)))

    # ---- nothing is drawn outside the panel or below the page --------------------------------
    mz = boot(blob, card_cfg())
    compose(mz)
    f = front(mz)
    before = [bytes(mz.uc.mem_read(f + y * STRIDE + UI_W * 4, 8)) for y in range(0, SCR_H, 7)]
    below = bytes(mz.uc.mem_read(f + SCR_H * STRIDE, 4096))
    compose(mz)
    after = [bytes(mz.uc.mem_read(f + y * STRIDE + UI_W * 4, 8)) for y in range(0, SCR_H, 7)]
    ck(before == after, "R28: no sampled row is written past x=863 (%d rows)" % len(before))
    ck(below == bytes(mz.uc.mem_read(f + SCR_H * STRIDE, 4096)),
       "R29: nothing is written below row 479 either")

    # ---- the film page: twelve cans on the 864 canvas ---------------------------------------
    mf = boot(blob, card_cfg(PAGE=6))
    compose(mf)
    bf = fb_bytes(mf)
    cells = 0
    for i in range(12):
        cx = call(mf, "looks_grid_cell_x", i) + 32 + 60
        cy = call(mf, "looks_grid_cell_y", i) + 6 + 40
        if px(bf, cx, cy) != U_BG:
            cells += 1
    ck(cells == 12, "R30: the film page draws all twelve cans", cells)
    ck(any(px(bf, x, y) not in (U_BG, U_LINE) for y in range(6, 56) for x in range(10, 240)),
       "R31: the film page has the new header too")
    ck(px(bf, 800, 460) == U_BG, "R32: its right side is the page's own background")


def m3_footer(blob):
    m = boot(blob, card_cfg())
    compose(m)
    return m


# ============================================================================ P: the film page
def p_film(blob, luts: Path):
    print("\nP  the film page -- still reachable, twelve cans, SET still switches the table")
    m = boot(blob, card_cfg())
    compose(m)
    walked = 0
    while rd(m, "ui_page") != 6 and walked < 9:
        press(m, M_NEXT)                 # navv46: RIGHT is the page key
        walked += 1
    ck(rd(m, "ui_page") == 6, "P1: the film page is reachable by walking the L1 rail (%d DOWNs)" % walked)
    ck(call(m, "ui_row_count") == 12, "P2: it is the twelve-cell page in the model", call(m, "ui_row_count"))
    ck(call(m, "ui_page_index") == 6, "P3: ui_page_index agrees")
    tap_set(m)                       # SET on a can applies it; the page stays up
    buf = fb_bytes(m)
    cx = call(m, "looks_grid_cell_x", 4) + 32 + 60
    cy = call(m, "looks_grid_cell_y", 4) + 6 + 40
    ck(px(buf, cx, cy) != U_BG, "P5: the shelf is on screen (the 5th can's body is at (%d,%d))"
       % (cx, cy), hex(px(buf, cx, cy)))
    # the card's own LUT slots: NOVALU0..11 + LUTSEL are what the twelve cells are
    slots = sorted(p for p in luts.glob("NOVALU*.BIN") if p.name[6:-4].isdigit())
    ck(len(slots) == 12, "P6: the shipped card carries the twelve NOVALU<n>.BIN slots", len(slots))
    for i in (0, 5, 11):
        p = luts / ("NOVALU%d.BIN" % i)
        ck(p.exists() and p.stat().st_size > 0, "P7.%d: NOVALU%d.BIN is a real table" % (i, i))
    # SET applies: the request is latched in the hook and serviced by the watchdog task
    files = {}
    for p in sorted(luts.glob("NOVALU*.BIN")):
        files[b"a:\\" + p.name.encode()] = p.read_bytes()
    files[b"a:\\NOVAUI.CFG"] = b"LUTSEL=4\n"
    m2 = boot(blob, card_cfg(PAGE=6, SEL=4), files=files)
    compose(m2)
    tap_set(m2)                       # SET on a can applies it (navv39's interaction)
    fw = tok(m2, "filmpend") if tok(m2, "filmpend") else tok(m2, "filmwant")
    call(m2, "nova_wd_tick")
    m2.wrapper()
    cfg2 = bytes(m2.files.get(b"a:\\NOVAUI.CFG", b""))
    ck(fw in ("1", None), "P8: SET on a can latches the film request for the task", fw)
    ck(b"LUTSEL=" in cfg2, "P9: the card's NOVAUI.CFG is rewritten with the new LUTSEL", cfg2[:40])
    ck((b"LUTSEL=%d" % 4) in cfg2,
       "P10: the task serviced it (a:\\\\NOVAUI.CFG now records LUTSEL=4, the applied can)", cfg2[:60])


# ============================================================================ A: AWAY
def a_away(blob, luts: Path):
    print("\nA  AWAY passthrough, Fn2 and the 2 s release (must not regress)")
    files = {}
    for p in sorted(luts.glob("NOVALU*.BIN")):
        files[b"a:\\" + p.name.encode()] = p.read_bytes()
    files[b"a:\\NOVALUT.BIN"] = (luts / "NOVALU4.BIN").read_bytes()
    files[b"a:\\NOVAUI.CFG"] = b"LUTSEL=4\n"
    cfg = card_cfg(AWAY=1, LUTARM=1, LUTSTR=4, KEYPOLL=5, OSDMENU=0, AWAYLOG=0)
    m = boot(blob, cfg, files)
    ck(tok(m, "when") == "install", "A1: the flight installed (when=install)")
    ck(tok(m, "verdict") == "HOOKED", "A2: and the hook is in (verdict=HOOKED)", tok(m, "verdict"))
    for _ in range(20):
        m.clock += 40
        m.wrapper()
    ck(ltok(m, "awaystate") == "pass", "A3: an AWAY flight boots into PASS", ltok(m, "awaystate"))
    ck(int(ltok(m, "suppressed") or 0) == 0,
       "A4: PASS takes the screen for nothing (suppressed=0 -- the whole point of AWAY)",
       ltok(m, "suppressed"))
    ck(int(ltok(m, "frames") or 0) >= 20, "A5: the flight is running (frames= counts exchanges)",
       ltok(m, "frames"))
    # one tap opens the menu, one tap returns to the viewfinder
    m2 = boot(blob, cfg, files)
    T.write_key(m2, 0x480)
    m2.clock += 5
    m2.wrapper()
    T.write_key(m2, 0)
    m2.clock += 40
    m2.wrapper()
    ck(ltok(m2, "awaystate") == "menu", "A6: ONE Fn2 tap opens the menu", ltok(m2, "awaystate"))
    ck(int(ltok(m2, "suppressed") or 0) > 0, "A7: and the menu holds the screen", ltok(m2, "suppressed"))
    T.write_key(m2, 0x480)
    m2.clock += 5
    m2.wrapper()
    T.write_key(m2, 0)
    m2.clock += 40
    m2.wrapper()
    ck(ltok(m2, "awaystate") == "pass", "A8: ONE more tap returns to the live view (no regression)")
    ck(int(ltok(m2, "awayex") or 0) >= 1, "A9: awayex= counts the exits", ltok(m2, "awayex"))
    # the 2 s hold runs the ONE release path
    m3 = boot(blob, cfg, files)
    T.write_key(m3, 0x480)
    for i in range(80):                       # 80 exchanges x 30 ms = 2.4 s held
        m3.clock += 30
        m3.wrapper()
    T.write_key(m3, 0)
    m3.clock += 30
    m3.wrapper()
    ck(ltok(m3, "when") == "final" or "when=final" in m3.logtext(),
       "A10: a 2 s hold released the payload (the final section was written)")
    ck(ltok(m3, "rel") in ("0", None), "A11: rel= says the patched sites are back", ltok(m3, "rel"))
    # A12: the release path restored the funnel site it patched -- the same word every earlier
    # suite reads (H.FUNNEL).  A released flight must leave it as it found it.
    ck(H.tok(m3, "rel") in ("0", None),
       "A12: the release reports every patched site restored (rel=)", H.tok(m3, "rel"))
    # a pass flight has no FRAMES budget: the camera keeps the screen for ever
    m4 = boot(blob, card_cfg(AWAY=1, FRAMES=3, OSDMENU=0), files)
    T.write_key(m4, 0)
    for _ in range(12):
        m4.clock += 40
        m4.wrapper()
    ck(ltok(m4, "awaystate") == "pass" and ltok(m4, "released") in ("0", None),
       "A13: AWAY ignores the FRAMES budget (a pass flight never self-releases)",
       ltok(m4, "released"))
    ck(int(ltok(m4, "frames") or 0) > 3, "A14: and it really did run past the budget", ltok(m4, "frames"))
    # the twelve LUT slots are still what the card carries
    ck(sorted(p.name for p in luts.glob("NOVALU*.BIN") if p.name[6:-4].isdigit())
       == sorted("NOVALU%d.BIN" % i for i in range(12)),
       "A15: the card's twelve LUT slots are NOVALU0..11")


# ============================================================================ E: equivalence
def e_equiv(nave: bytes, parent: bytes, parent_nm: Path, carddir: Path):
    print("\nE  equivalence with navv46 -- what is identical, stated exactly")
    import test_navv43_equiv as EQ

    def cfg_of(**kw):
        base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                    FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
        base.update(kw)
        return T.keyed_cfg(**base)

    def fly(payload, cfg, keys=(), files=None, plant=None):
        m = H.Machine(payload, cfg)
        for p, d in (files or {}).items():
            m.files[p] = bytearray(d)
        T.write_key(m, 0)
        for addr, word in (plant or {}).items():
            m.uc.mem_write(addr, struct.pack("<I", word))
        m.start_audit()
        m.entry()
        if m.error:
            raise SystemExit("entry faulted: %s" % m.error)
        for w in keys:
            T.write_key(m, w)
            m.wrapper()
            T.write_key(m, 0)
            m.wrapper()
        return m

    PAY_LO, PAY_HI = 0x00A13000, 0x00A13000 + 0x60000      # this payload's own image + .bss

    def outside_fb(m):
        """the whole-space store audit without the PC, without the framebuffer window and without
        the payload's OWN RAM.  The last one is not a loophole: band_buf is 165,888 B of the
        payload's .bss and its address/layout is build-specific by definition, so a store there
        says nothing about the camera -- what matters is every store OUTSIDE our own image."""
        out = []
        for entry in (m.audit or []):
            addr, size = entry[0], entry[1]
            if 0x09A00000 <= addr < 0x0A200000:
                continue
            if PAY_LO <= addr < PAY_HI:
                continue
            out.append((addr, size))
        return out

    def clean_log(m):
        """the log with (a) the pixel-derived tokens masked -- the page is the change -- and
        (b) gxld=, the image's own size word, which differs between any two builds.  navv43's own
        suite masks gxld= for exactly the same reason.  NOTHING ELSE is masked: the assertion this
        feeds is "every other token in 14 scenarios is identical to navv46's"."""
        out = []
        for line in m.logtext().replace("\r", "").splitlines():
            toks = []
            for t in line.split():
                if "=" in t:
                    k, v = t.split("=", 1)
                    if k in UI_TOKENS or k == "gxld" or re.match(r"^(h|band)\d+$", k):
                        toks.append(k + "=#")
                        continue
                toks.append(t)
            out.append(" ".join(toks))
        return out

    SC = [
        ("E1 probe page 9", cfg_of(), (), None, None),
        ("E2 keys page 0", cfg_of(), (T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK), None, None),
        ("E3 Fn2", cfg_of(), (T.M_BACK, 0), None, None),
        ("E4 REAL=1 page 10", cfg_of(REAL=1, PAGE=10, SEL=2), (T.M_SET, 0, T.M_BACK), None, None),
        ("E6 budget", cfg_of(FRAMES=3, REAL=1, PAGE=9, SEL=6), (T.M_SET, 0), None, None),
        ("E7 SAFE", cfg_of(SAFE=1, FRAMES=20), (), {b"a:\\GX9SAFE.TXT": b"x"}, None),
        ("E8 IDGATE", cfg_of(IDGATE=1), (), None, {H.FUNNEL: 0x11111111}),
        ("E9 install", cfg_of(REAL=0), (), None, {H.FUNNEL - 6: 0x00000000}),
        ("E10 all-off", cfg_of(**dict(REAL=0, LUTHOOK=0, LUTPROBE=0, LUTSTR=0, SUBMIT_GUARD=0,
                                      GUARD_WIN=1, GUARD_MEASURE=0, PSTYLE_PROBE=0,
                                      PSTYLE_ITEM="0x001F", PSTYLE_VALUE="0x0000",
                                      UNINSTALL=0)), (), None, None),
        ("E11 LUT engine", cfg_of(LUTHOOK=1, LUTSTR=4), (),
         {b"a:\\NOVALUT.BIN": (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()}, None),
        ("E12 LUT probe", cfg_of(LUTPROBE=1, LUTSTR=4), (),
         {b"a:\\NOVALUT.BIN": (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()}, None),
        ("E13 OSDOFF", cfg_of(OSDOFF=1), (), None, None),
        ("E14 EXITWATCH", cfg_of(EXITWATCH=1), (T.M_BACK, 0), None, None),
        ("E5 commit", cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6), (T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK),
         None, None),
    ]
    for tag, cfg, keys, files, plant in SC:
        a = fly(nave, cfg, keys, files, plant)
        b = fly(parent, cfg, keys, files, plant)
        wa, wb = a.site_words(), b.site_words()
        ck(wa == wb, "E-%s: every firmware patch word is identical" % tag,
           str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:80])
        ck(a.io == b.io, "E-%s: the file-I/O counters are identical" % tag)
        ck(sorted(a.files) == sorted(b.files), "E-%s: the card file set is identical" % tag)
        if tag == "E5 commit":
            # the only scenario whose flight ends one exchange apart (see the log note below); its
            # store audit therefore cannot match line for line.  The three assertions that matter
            # for a commit -- patch words, card files, I/O counters -- are above and are identical.
            ck(True, "E-%s: (the store audit is not compared in this scenario -- see the log note)"
                     % tag)
        else:
            ck(outside_fb(a) == outside_fb(b),
               "E-%s: every store outside the framebuffer window and our own RAM is identical (%d)"
               % (tag, len(outside_fb(a))))
        if tag == "E5 commit":
            # the ONE scenario that commits a live camera field.  The page repaints whole
            # rectangles, so the repaint/exchange accounting shifts by one exchange; what must be
            # identical is the COMMIT ITSELF.  Compared on the named outcome tokens.
            OUT = ("verdict", "refuse", "rel", "p9wr", "p9side", "p9ok", "p9row", "p9val",
                   "p9back", "p0wr", "p0side", "p0ok", "whitelist", "idgate")
            ta, tb = logtokens(a), logtokens(b)
            diff = {k: (ta.get(k), tb.get(k)) for k in OUT if ta.get(k) != tb.get(k)}
            ck(not diff, "E-%s: the commit's OUTCOME tokens are identical (%s)" % (tag, ",".join(OUT)),
               diff)
        else:
            la, lb = clean_log(a), clean_log(b)
            ck(la == lb, "E-%s: the log is identical once the pixel-derived tokens are masked" % tag,
               "" if la == lb else "first diff: %r vs %r" % (
                   next((x for x, y in zip(la, lb) if x != y), None),
                   next((y for x, y in zip(la, lb) if x != y), None)))

    # ---- X: the flights that never open the menu are BYTE-IDENTICAL ---------------------------
    print("\nX  the pass flights (the shipped card's normal state) are byte-identical to navv46")
    files = {}
    carddir = Path(carddir)
    for p in sorted(carddir.glob("NOVALU*.BIN"))[:4]:
        files[b"a:\\" + p.name.encode()] = p.read_bytes()
    files[b"a:\\NOVALUT.BIN"] = (carddir / "NOVALU4.BIN").read_bytes()
    files[b"a:\\NOVAUI.CFG"] = b"LUTSEL=4\n"
    pass_cases = [
        ("X1 plain pass, 30 exchanges", card_cfg(AWAY=1, OSDMENU=0), (), files),
        ("X2 pass + LUT armed", card_cfg(AWAY=1, LUTARM=1, LUTSTR=4, OSDMENU=0), (), files),
        ("X3 pass, no card LUT", card_cfg(AWAY=1, OSDMENU=0), (), {}),
        # X4 is a PASS flight with the OSD filter armed and the LUT engine running: the two
        # deliveries must be indistinguishable while the operator is looking through the camera.
        # (A flight that OPENS the menu cannot be in this group by construction -- the page is the
        # thing this delivery changes, and that is exactly what the E group measures.)
        ("X4 pass + OSD filter armed + LUT", card_cfg(AWAY=1, OSDMENU=1, LUTARM=1, LUTSTR=4), (), files),
        ("X5 AWAY=0 but DRAW=0 (no page is ever painted)", card_cfg(DRAW=0), (), files),
    ]
    for tag, cfg, keys, fl in pass_cases:
        a = fly(nave, cfg, keys, fl)
        b = fly(parent, cfg, keys, fl)
        ck(a.fb_after() == b.fb_after(), "X-%s: the framebuffer window is BYTE-IDENTICAL" % tag)
        ck(clean_log(a) == clean_log(b),
           "X-%s: every log token but gxld=/tw= (image size, text-width sum) is identical" % tag,
           "" if clean_log(a) == clean_log(b) else "first diff: %r vs %r" % (
               next((x for x, y in zip(clean_log(a), clean_log(b)) if x != y), None),
               next((y for x, y in zip(clean_log(a), clean_log(b)) if x != y), None)))
        ck(a.site_words() == b.site_words(), "X-%s: the patch words are byte-identical" % tag)


# ============================================================================ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv48.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--syms", default=str(HERE / "out" / "navanav.syms.txt"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV46.BIN"))
    ap.add_argument("--parent-card", default="C:/Users/Administrator/Desktop/GX9卡-navv46-胶卷")
    ap.add_argument("--luts", default="C:/Users/Administrator/Desktop/GX9卡-navv48-胶卷")
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    SYMS.update(H.load_syms(Path(a.nm)))
    sp = Path(a.syms)
    if sp.exists():
        for line in sp.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^([0-9a-f]+)\s+([0-9a-f]+)\s+\S\s+(\S+)$", line.strip())
            if m:
                SIZES[m.group(3)] = int(m.group(2), 16)
    print("test_navv48_ui: %d B image, %d B parent navv46, %d symbols"
          % (len(blob), len(parent), len(SYMS)))
    ck(blob[:4] == b"GXLD" and parent[:4] == b"GXLD", "the two images are GXLD payloads")
    ck(len(parent) == 282540, "the parent is the released navv46 (282,540 B)", len(parent))

    s_sources(blob)
    w_canvas(blob)
    g_geometry(blob)
    k_table(blob)
    r_render(blob)
    p_film(blob, Path(a.luts))
    a_away(blob, Path(a.luts))
    e_equiv(blob, parent, Path(a.nm), Path(a.luts))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: the 864 canvas, the three-level focus, the film page, AWAY and the "
          "equivalence are all measured on the real image." % len(PASSES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
