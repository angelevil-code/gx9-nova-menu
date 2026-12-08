#!/usr/bin/env python3
"""test_novanav_keys.py -- run the REAL interactive payload (out/GX9LDR_NOVANAV.BIN) under unicorn
and prove the interaction contract, using port/gx9/novahold/test_novahold_unicorn.py's Machine
(the same firmware stubs, the same real funnel bytes, the same surface record).

The contract, and the scenario that measures it
------------------------------------------------
  K0  The measured key word (0x062191A8) and the measured bit values are the payload's DEFAULTS:
      K1, K2, K3, K6 and K9 run with no KEY* keys in the CFG at all ("an empty card is already
      interactive"), K5 runs the card pack's explicit spelling, and KEYADDR=0 is still an explicit
      off switch (K4).

  K1  A key word written into RAM moves the selection: sel 0 -> 1 -> 2 -> 1, and after every step
      the frozen frame is PIXEL-IDENTICAL to a full page composed with that sel (a second Machine
      with SEL=n is the oracle).  The payload executes exactly ONE p_peek32(KEYADDR) per suppressed
      exchange -- counted with a unicorn memory-read hook on the four bytes of the key word.
  K2  A key word that does not change costs NOTHING: with the same word for four exchanges the
      payload runs nav_redraw_rows zero times (a code hook on that function counts entries), and
      the final log says redraws=0/navbands=0 for those exchanges.  Pressing a key that is already
      held is not a new event; releasing it is not an event either.
  K3  A move repaints ONLY the two affected rows: every byte that differs between the frame before
      and after the move lies inside row(old) or row(new) -- verified against the exact rectangles
      ui.c reports -- and the whole frame still equals the full-page oracle, so "only two rows"
      did not mean "less than the right picture".
  K4  KEYADDR=0 is novahold: the same CFG run through out/GX9LDR_NOVAHOLD.BIN and through this
      binary produces the same frame bytes, the same suppression numbers, the same band hashes,
      and not one load of any key word (memory-read hook: 0 hits).
  K5  KEY_BACK releases the hold through novahold's own release path: the exchange that sees it
      really swaps (eglSwapBuffers + submit), the funnel's 4 bytes come back, frames=2 suppressed=1.
  K6  HOLD= still releases the hold on its own while keys are configured (the key path must not
      eat the timeout path).
  K7  Fail-closed: a KEYADDR outside the RAM window, or not word-aligned, is NOT read (0 memory
      reads), the payload runs to completion and behaves exactly like KEYADDR=0 (keybad=1).
  K8  A configured KEYADDR with all masks 0 decodes no events: the word is read once per
      exchange, the selection never moves and nothing is repainted.
  K9  The key word is READ ONLY: a memory-write hook over its page sees zero writes in a whole
      session (writing it would forge a key press).
  K10 A card CFG really overrides the defaults: KEY_DOWN=0x20 moves, KEY_BACK=0 does not exit.

usage: python port/gx9/novanav/test_novanav_keys.py [--bin out/GX9LDR_NOVANAV.BIN]
                                                    [--readelf out/novanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import array
import re
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True          # importing novahold's harness must not touch that directory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novahold"))          # the proven harness (read-only import)
import test_novahold_unicorn as H                          # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE         # noqa: E402

# --- the page geometry, from port/gx9/novanav/ui.c (LIST_X/LIST_Y/LIST_W/ROW_H) ----------------
LIST_X, LIST_Y, LIST_W, ROW_H = 12, 86, 468, 86
STRIDE_PX = H.SCR_W + 560                                  # 1280 px = the 5120 B stride
FRAME = 0x384000                                           # 720x480x4 = one framebuffer

# --- the MEASURED key word (2026-12-07, eight hardware dumps): the first word of the firmware's
# --- key-scan structure.  It is the payload's DEFAULT, so the tests below use it by not setting
# --- KEYADDR at all.  0x062191A8 lies outside the harness' memory map -- the camera has it, unicorn
# --- does not -- so every Machine gets that one page mapped (KEYPAGE) and the word zeroed.
KEYBLK = 0x062191A8
KEYPAGE = KEYBLK & ~0xFFF

# --- the measured bit values (the payload's defaults; AFAE is measured too but unused by this page)
M_UP, M_DOWN, M_SET, M_BACK, M_AFAE = 0x08, 0x10, 0x1000, 0x80, 0x400

# --- novahold's baseline artifact (the KEYADDR=0 regression oracle) -----------------------------
NOVAHOLD_BIN = ROOT / "out" / "GX9LDR_NOVAHOLD.BIN"

SYMS: dict[str, tuple[int, int]] = {}
ORACLE: dict[int, bytes] = {}


# --------------------------------------------------------------------------- helpers
def ck(ok, what, detail=""):
    return H.ck(ok, what, detail)


def kv(log: bytes, key: str):
    return H.kv(log, key)


def kv_all(log: bytes, key: str):
    """every value of `key=` in the log (the payload logs sel= on the page line and on the nav line)"""
    out = []
    for ln in log.decode("latin-1").splitlines():
        for tok in ln.split():
            if tok.startswith(key + "="):
                out.append(tok[len(key) + 1:])
    return out


def load_syms(path: Path) -> dict[str, tuple[int, int]]:
    """value+sized symbols out of `llvm-readelf -s` (local functions included: nav_* is static)."""
    syms: dict[str, tuple[int, int]] = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = row.match(line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        if name and (name not in syms or int(size) > syms[name][1]):
            syms[name] = (int(value, 16), int(size))
    return syms


def words(buf: bytes) -> array.array:
    a = array.array("I")
    a.frombytes(buf)
    return a


def diff_px(a: bytes, b: bytes):
    """[(x, y, w0, w1)] for every 32-bit pixel that differs, in the 5120 B / 1280 px stride."""
    wa, wb = words(a), words(b)
    out = []
    for i in range(min(len(wa), len(wb))):
        if wa[i] != wb[i]:
            out.append((i % STRIDE_PX, i // STRIDE_PX, wa[i], wb[i]))
    return out


def rect_slice(buf: bytes, x0: int, x1: int, y0: int, y1: int, stride: int = 5120):
    return b"".join(buf[y * stride + x0 * 4: y * stride + x1 * 4] for y in range(y0, y1))


def without_rows(buf: bytes, rows):
    """the frame with the row rectangles blanked: equality of two of these == 'nothing else moved'"""
    b = bytearray(buf)
    pad = b"\0" * (LIST_W * 4)
    for r in rows:
        for y in range(LIST_Y + r * ROW_H, LIST_Y + (r + 1) * ROW_H):
            b[y * 5120 + LIST_X * 4: y * 5120 + (LIST_X + LIST_W) * 4] = pad
    return bytes(b)


def rows_equal(a: bytes, b: bytes, rows):
    """do the row rectangles match? (the only pixels a move is allowed to rewrite)"""
    for r in rows:
        y0 = LIST_Y + r * ROW_H
        if rect_slice(a, LIST_X, LIST_X + LIST_W, y0, y0 + ROW_H) != \
                rect_slice(b, LIST_X, LIST_X + LIST_W, y0, y0 + ROW_H):
            return False
    return True


def rows_differ(a: bytes, b: bytes, rows):
    """bytes of the named 720-px rows (the page's raster, stride 5120) """
    out = []
    for y in rows:
        off = y * 5120
        out.append((y, a[off:off + 5120] == b[off:off + 5120]))
    return out


def cfgtxt(**kw) -> bytes:
    base = {"HOOK": 1, "FRAMES": 40, "HOLD": 0, "SETTLE": 0, "PROBE": 0, "DRAW": 1,
            "INTACT": 1, "RERENDER": 0}
    base.update(kw)
    return ("".join(f"{k}={v}\n" for k, v in base.items())).encode()


def keyed_cfg(**kw) -> bytes:
    """explicitly spell out the measured defaults (a card that pins them, as the card pack does)"""
    return cfgtxt(KEYADDR="0x%08X" % KEYBLK, KEY_UP="0x%X" % M_UP, KEY_DOWN="0x%X" % M_DOWN,
                  KEY_SET="0x%X" % M_SET, KEY_BACK="0x%X" % M_BACK, **kw)


def machine(payload: bytes, cfg: bytes, **kw):
    """a Machine with the measured key page mapped and its word idle (0).

    The harness maps the payload, the firmware, the planes, the display records and the two
    framebuffers; 0x062191A8 is outside all of them because on the camera it is ordinary firmware
    RAM.  Mapping it here is the test standing in for that RAM, not a change to the payload."""
    m = H.Machine(payload, cfg, **kw)
    m.uc.mem_map(KEYPAGE, 0x1000)
    m.uc.mem_write(KEYBLK, struct.pack("<I", 0))
    return m


def sel_of(m) -> int:
    return struct.unpack("<I", m.rd(SYMS["ui_nav_sel"][0], 4))[0]


def write_key(m, word: int) -> None:
    m.uc.mem_write(KEYBLK, struct.pack("<I", word))


def count_reads(m):
    """hook the four key bytes; returns (counter, hook_handle)"""
    n = [0]

    def on_read(uc, access, address, size, value, user):
        n[0] += 1

    h = m.uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=KEYBLK, end=KEYBLK + 3)
    return n, h


def count_calls(m, name: str):
    """entry count for a payload function (address range straight out of llvm-readelf)"""
    value, size = SYMS[name]
    begin = value & ~1
    n = [0]

    def on_code(uc, address, size_, user):
        if address == begin:                # UC_HOOK_CODE fires per instruction: count ENTRIES
            n[0] += 1

    h = m.uc.hook_add(UC_HOOK_CODE, on_code, begin=begin, end=begin + size - 1)
    return n, h


def full_page(payload: bytes, sel: int) -> bytes:
    """a full-page composition with `sel` highlighted -- the independent oracle for a partial redraw.
    SEL=n is a CFG key of its own, so this is the page's own renderer, not a re-implementation."""
    if sel not in ORACLE:
        m = machine(payload, cfgtxt(FRAMES=1, SEL=sel))
        m.entry()
        if m.error:
            raise SystemExit(f"oracle SEL={sel} faulted: {m.error}")
        ORACLE[sel] = m.rd(H.FB_A, FRAME)
        assert kv(m.log(), "sel") == str(sel), (kv(m.log(), "sel"), sel)
    return ORACLE[sel]


def row_rects(*rows):
    return [{"x": (LIST_X, LIST_X + LIST_W), "y": (LIST_Y + r * ROW_H, LIST_Y + (r + 1) * ROW_H)}
            for r in rows]


def inside_any(x: int, y: int, rects) -> bool:
    return any(r["x"][0] <= x < r["x"][1] and r["y"][0] <= y < r["y"][1] for r in rects)


# --------------------------------------------------------------------------- scenarios
def k1_navigate(payload: bytes) -> None:
    print("K1: KEYADDR -> sel 0->1->2->1, pixel-exact against a full page, one read per exchange")
    m = machine(payload, cfgtxt())
    write_key(m, 0)
    nread, _ = count_reads(m)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log0 = m.log()
    ck(b"when=install verdict=HOOKED" in log0, "install log says verdict=HOOKED")
    ck(kv(log0, "keyaddr") == "0x%08X" % KEYBLK, "log keyaddr == the configured word",
       str(kv(log0, "keyaddr")))
    ck(kv(log0, "sel") == "0" and kv_all(log0, "sel") == ["0", "0"],
       "both sel= tokens say 0 (page line + nav line)", str(kv_all(log0, "sel")))
    ck(kv(log0, "keys") == "0", "no events yet")
    ck(sel_of(m) == 0, "ui_nav_sel == 0 after install", str(sel_of(m)))
    ck(m.rd(H.FB_A, FRAME) == full_page(payload, 0), "the composed frame == the SEL=0 oracle")

    r0 = m.rd(H.FB_A, FRAME)
    # --- a press: the word CHANGES, so exactly one move happens -----------------------------
    write_key(m, M_DOWN)
    m.wrapper()
    ck(m.error is None, "the exchange with a DOWN press finished without fault", m.error or "")
    ck(sel_of(m) == 1, "sel 0 -> 1", str(sel_of(m)))
    ck(m.egl == 0 and m.submit == 0, "the exchange was still suppressed (egl=0 submit=0)",
       f"egl={m.egl} submit={m.submit}")
    fa = m.rd(H.FB_A, FRAME)
    ck(rows_equal(fa, full_page(payload, 1), [0, 1]),
       "row(0)+row(1) == a FULL page composed with sel=1 (pixel for pixel)")
    ck(without_rows(fa, [0, 1]) == without_rows(r0, [0, 1]),
       "every other pixel of the frozen frame is untouched by the move")
    ck(fa != r0, "the frame really changed")

    write_key(m, 0)                                  # release: not an event, no repaint
    m.wrapper()
    ck(sel_of(m) == 1, "releasing the key does not move the selection", str(sel_of(m)))
    ck(m.rd(H.FB_A, FRAME) == fa, "releasing the key repaints nothing")

    write_key(m, M_DOWN)                              # second press of the same physical key
    m.wrapper()
    ck(sel_of(m) == 2, "sel 1 -> 2", str(sel_of(m)))
    ck(rows_equal(m.rd(H.FB_A, FRAME), full_page(payload, 2), [1, 2]),
       "row(1)+row(2) == a FULL page composed with sel=2")

    write_key(m, 0)
    m.wrapper()
    write_key(m, M_UP)
    m.wrapper()
    ck(sel_of(m) == 1, "sel 2 -> 1 (UP)", str(sel_of(m)))
    ck(rows_equal(m.rd(H.FB_A, FRAME), full_page(payload, 1), [1, 2]),
       "row(1)+row(2) == the SEL=1 page again")
    write_key(m, 0)
    m.wrapper()

    ck(sel_of(m) == 1 and kv(m.log(), "sel") == "0",
       "while holding, the card log still describes the install (sel=0); sel lives in RAM",
       f"sel_ram={sel_of(m)} log_sel={kv(m.log(), 'sel')}")

    write_key(m, M_BACK)                              # K5's exit: release through novahold's path
    m.wrapper()
    ck(m.error is None, "the releasing exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "the exchange that saw BACK really swapped",
       f"egl={m.egl} submit={m.submit}")
    ck(m.site() == H.FUNNEL_ORIG, "the funnel's 4 original bytes are back", hex(m.site()))
    log = m.log()
    ck(b"when=final verdict=HOOKED-THEN-RELEASED" in log, "final log says HOOKED-THEN-RELEASED")
    ck(kv(log, "keys") == "4", "keys=4 (DOWN, DOWN, UP, BACK)", str(kv(log, "keys")))
    ck(kv(log, "sel") == "1", "final log sel=1", str(kv(log, "sel")))
    ck(kv(log, "fullsel") == "0", "fullsel=0 (the last FULL page was the SEL=0 one)",
       str(kv(log, "fullsel")))
    ck(kv(log, "redraws") == "3", "redraws=3 (three moves, BACK is not a move)", str(kv(log, "redraws")))
    ck(kv(log, "navbands") == str(3 * 5), "navbands=15 (rows 0+1 cross 5 of the page's 10 bands)",
       str(kv(log, "navbands")))
    ck(kv(log, "keyreads") == "7", "keyreads=7 (one per suppressed-or-deciding exchange)",
       str(kv(log, "keyreads")))
    ck(kv(log, "suppressed") == "6", "suppressed=6", str(kv(log, "suppressed")))
    ck(kv(log, "frames") == "7", "frames=7", str(kv(log, "frames")))
    # THE read contract: the install latch + exactly one load per exchange that reached the poll
    ck(nread[0] == 8, "one p_peek32(KEYADDR) per suppressed exchange + the install latch (8)",
       f"reads={nread[0]}")
    ck(nread[0] == int(kv(log, "keyreads")) + 1, "... i.e. keyreads + the latch",
       f"{nread[0]} vs {kv(log, 'keyreads')}")


def k2_no_redraw(payload: bytes) -> None:
    print("K2: an unchanged key word costs nothing (0 repaints), a held key is not a new event")
    m = machine(payload, cfgtxt(FRAMES=40))
    write_key(m, 0)
    nred, _ = count_calls(m, "nav_redraw_rows")
    nread, _ = count_reads(m)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(nred[0] == 0, "install does not repaint a row", str(nred[0]))
    ck(m.rd(H.FB_A, FRAME) == full_page(payload, 0), "install composed the SEL=0 page")

    for _ in range(4):                                # four exchanges, key word never changes
        m.wrapper()
    ck(m.error is None, "four idle exchanges finished without fault", m.error or "")
    ck(nred[0] == 0, "four exchanges with an unchanged word: nav_redraw_rows was never entered",
       str(nred[0]))
    ck(nread[0] == 5, "each of them still read the key word exactly once (1 latch + 4)",
       str(nread[0]))
    ck(sel_of(m) == 0, "the selection did not move", str(sel_of(m)))

    write_key(m, M_DOWN)                              # 5th exchange: the word changes once
    m.wrapper()
    ck(nred[0] == 1, "the press repainted the two rows exactly once", str(nred[0]))
    for _ in range(4):                                # held: the word stays M_DOWN
        m.wrapper()
    ck(nred[0] == 1, "a HELD key does not repeat (still 1 repaint after 4 more exchanges)",
       str(nred[0]))
    ck(sel_of(m) == 1, "sel stayed at 1 while the key was held", str(sel_of(m)))

    write_key(m, 0)                                   # release: a change, but not a press edge
    m.wrapper()
    ck(nred[0] == 1, "releasing the key repainted nothing", str(nred[0]))
    ck(sel_of(m) == 1, "releasing the key moved nothing", str(sel_of(m)))

    write_key(m, M_BACK)
    m.wrapper()
    log = m.log()
    ck(b"verdict=HOOKED-THEN-RELEASED" in log, "BACK released the hold")
    ck(kv(log, "redraws") == "1", "final log redraws=1", str(kv(log, "redraws")))
    ck(kv(log, "navbands") == "5", "final log navbands=5 (one two-row move, 5 bands)",
       str(kv(log, "navbands")))
    ck(kv(log, "keys") == "2", "final log keys=2 (DOWN + BACK)", str(kv(log, "keys")))
    ck(int(kv(log, "suppressed")) == 10, "final log suppressed=10", str(kv(log, "suppressed")))


def k3_two_rows(payload: bytes) -> None:
    print("K3: a move rewrites ONLY the two affected rows -- byte diff, row by row")
    m = machine(payload, cfgtxt(FRAMES=40))
    write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    before = m.rd(H.FB_A, FRAME)
    ck(before == full_page(payload, 0), "the frame before the move is the SEL=0 page")

    write_key(m, M_DOWN)
    m.wrapper()
    after = m.rd(H.FB_A, FRAME)
    ck(m.error is None, "the move finished without fault", m.error or "")
    ck(sel_of(m) == 1, "sel 0 -> 1", str(sel_of(m)))

    d = diff_px(before, after)
    ck(bool(d), f"the move changed pixels ({len(d)} of {H.SCR_W * H.SCR_H})")
    rects = row_rects(0, 1)
    outside = [(x, y) for (x, y, _, _) in d if not inside_any(x, y, rects)]
    ck(not outside, "every changed pixel lies inside row(0) or row(1)",
       f"{len(outside)} outside, first {outside[:4]}")
    worst = max(((x, y) for (x, y, _, _) in d), default=None)
    ck(worst is None or (worst[0] < LIST_X + LIST_W and LIST_Y <= worst[1] < LIST_Y + 2 * ROW_H),
       "the changed pixels stay inside the list column, not the preview card", str(worst))

    # the row-level statement, in rows: nothing else in the raster moved
    other = [y for y in range(H.SCR_H) if not (LIST_Y <= y < LIST_Y + 2 * ROW_H)]
    bad = [y for (y, same) in rows_differ(before, after, other) if not same]
    ck(not bad, "all 394 rows outside row(0)/row(1) are byte-identical", f"{len(bad)} rows differ")
    card = sum(1 for (x, y, _, _) in d if x >= 492)
    ck(card == 0, "no pixel of the preview card (x >= 492) was rewritten", str(card))

    ck(rows_equal(after, full_page(payload, 1), [0, 1]),
       "and the two rows are pixel-identical to a FULL page with sel=1")
    ck(without_rows(after, [0, 1]) == without_rows(before, [0, 1]),
       "nothing outside the two row rectangles was rewritten (incl. the preview card)")
    nred, _ = count_calls(m, "nav_redraw_rows")      # installed after the move: counts the next one
    write_key(m, 0)
    m.wrapper()
    write_key(m, M_DOWN)
    m.wrapper()
    ck(nred[0] == 1 and sel_of(m) == 2, "the next move is exactly one nav_redraw_rows call",
       f"{nred[0]} calls, sel={sel_of(m)}")
    ck(rows_equal(m.rd(H.FB_A, FRAME), full_page(payload, 2), [1, 2]),
       "and it lands on the SEL=2 full-page row pixels")


def k4_keyaddr_zero(payload: bytes, novahold: bytes) -> None:
    print("K4: KEYADDR=0 == novahold (frame bytes, counters, band hashes) and reads no key word")
    cfg = cfgtxt(FRAMES=3, INTACT=1, KEYADDR=0)      # the off switch, no longer the default
    m = machine(payload, cfg)
    write_key(m, M_DOWN)                              # a "key" exists, but KEYADDR=0 must ignore it
    nread, _ = count_reads(m)
    m.entry()
    ck(m.error is None, "novanav entry finished without fault", m.error or "")
    log = m.log()
    ck(kv(log, "keyaddr") == "0x00000000", "log keyaddr=0x00000000", str(kv(log, "keyaddr")))
    ck(kv(log, "keys") == "0" and kv(log, "redraws") == "0" and kv(log, "navbands") == "0",
       "keys=0 redraws=0 navbands=0", f"{kv(log, 'keys')}/{kv(log, 'redraws')}/{kv(log, 'navbands')}")
    ck(kv(log, "keyreads") == "0", "keyreads=0", str(kv(log, "keyreads")))
    ck(nread[0] == 0, "not one read of the mapped key word", f"reads={nread[0]}")

    for _ in range(3):
        m.wrapper()
    ck(m.egl == 0 and m.submit == 0 and m.eglw == 3, "three exchanges suppressed, no EGL/submit",
       f"egl={m.egl} submit={m.submit} eglw={m.eglw}")
    m.wrapper()                                       # release (FRAMES=3)
    ck(m.site() == H.FUNNEL_ORIG and m.egl == 1, "release restores the funnel and swaps for real")
    log = m.log()                                     # the FINAL log, not the install snapshot
    ck(b"when=final" in log, "novanav wrote its final log", log[:34].decode("latin-1"))

    # --- the same CFG through novahold's own binary ---------------------------------------
    base = machine(novahold, cfg)
    base.entry()
    ck(base.error is None, "novahold entry finished without fault", base.error or "")
    for _ in range(3):
        base.wrapper()
    base.wrapper()
    ck(base.egl == 1 and base.site() == H.FUNNEL_ORIG, "novahold baseline released the same way")

    ck(m.rd(H.FB_A, FRAME) == base.rd(H.FB_A, FRAME),
       "the frozen frame is byte-identical to novahold's")
    ck(m.rd(H.FB_B, FRAME) == base.rd(H.FB_B, FRAME),
       "the back buffer is byte-identical to novahold's (no copy either way)")
    tokens = ["front", "back", "idx", "w", "h", "stride", "composed", "band0", "frames",
              "suppressed", "passed", "skip", "eglw", "rerenders", "intact", "repairs", "panelw",
              "tw", "ui", "rows", "sel"]
    same = [(t, kv(log, t), kv(base.log(), t)) for t in tokens if kv(log, t) != kv(base.log(), t)]
    ck(not same, "every shared log field equals novahold's", str(same[:3]))
    bands = [kv(log, "h%d" % i) for i in range(10)]
    ck(bands == [kv(base.log(), "h%d" % i) for i in range(10)],
       "all ten per-band hashes equal novahold's", str(bands[:3]))
    ck(kv(log, "verdict").startswith("HOOKED"), "novanav verdict is HOOKED", kv(log, "verdict"))


def k5_back_releases(payload: bytes) -> None:
    print("K5: KEY_BACK releases the hold on its own (novahold's release path, not a copy)")
    m = machine(payload, keyed_cfg(FRAMES=1000, HOLD=60000))
    write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in m.log(), "hook armed")
    m.wrapper()                                       # one ordinary suppressed exchange
    ck(m.egl == 0 and kv(m.log(), "suppressed") == "0", "the first exchange was suppressed")
    write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "the BACK exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.submit == 1, "BACK let THAT exchange swap for real",
       f"egl={m.egl} submit={m.submit}")
    ck(m.site() == H.FUNNEL_ORIG, "the funnel is restored", hex(m.site()))
    log = m.log()
    ck(kv(log, "frames") == "2" and kv(log, "suppressed") == "1",
       "frames=2 suppressed=1 (the BACK exchange was not suppressed)",
       f"{kv(log, 'frames')}/{kv(log, 'suppressed')}")
    ck(kv(log, "keys") == "1" and kv(log, "redraws") == "0", "keys=1 redraws=0",
       f"{kv(log, 'keys')}/{kv(log, 'redraws')}")
    m.wrapper()                                       # the site is back: a plain firmware swap
    ck(m.egl == 2, "a later exchange goes straight through the restored funnel", str(m.egl))


def k6_hold_releases(payload: bytes) -> None:
    print("K6: HOLD= still releases while keys are configured (the key path does not eat it)")
    m = machine(payload, cfgtxt(FRAMES=1000, HOLD=1000))
    write_key(m, 0)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    m.clock += 1500                                   # the payload's p_ticks() reads this
    m.wrapper()
    ck(m.error is None, "the timed-out exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG, "HOLD released the hold: this exchange swapped",
       f"egl={m.egl}")
    ck(b"when=final verdict=HOOKED-THEN-RELEASED" in m.log(), "final log written")
    ck(kv(m.log(), "keys") == "0", "no key event was involved", str(kv(m.log(), "keys")))


def k7_bad_keyaddr(payload: bytes) -> None:
    print("K7: a KEYADDR that is not a word in RAM is switched off, never read (fail-closed)")
    # 0x3FFFFFFC is inside the RAM window and word-aligned, so the payload ACCEPTS it (and would
    # then read it); an in-window but unmapped word cannot be refused without an MMU probe, which
    # needs an abort handler the payload does not install.  K7 covers what CAN be refused.
    for bad in (0x00000002, 0x00000004, 0x05000001, 0x40000000, 0x3FFFFFFF):
        m = machine(payload, cfgtxt(FRAMES=2, KEYADDR="0x%08X" % bad,
                                     KEY_UP="0x%X" % M_UP, KEY_DOWN="0x%X" % M_DOWN,
                                     KEY_BACK="0x%X" % M_BACK))
        nread, _ = count_reads(m)
        m.entry()
        ck(m.error is None, f"KEYADDR=0x{bad:08X}: entry finished without fault", m.error or "")
        log = m.log()
        ck(kv(log, "keyaddr") == "0x00000000", f"KEYADDR=0x{bad:08X}: keyaddr=0 in the log",
           str(kv(log, "keyaddr")))
        ck(kv(log, "keybad") == "1", f"KEYADDR=0x{bad:08X}: keybad=1 (the operator's value was refused)")
        ck(nread[0] == 0, f"KEYADDR=0x{bad:08X}: not one load of that address", str(nread[0]))
        ck(m.rd(H.FB_A, FRAME) == full_page(payload, 0),
           f"KEYADDR=0x{bad:08X}: the page is exactly the novahold composition")
        for _ in range(2):
            m.wrapper()
        ck(m.egl == 0 and m.submit == 0, f"KEYADDR=0x{bad:08X}: exchanges still suppressed",
           f"egl={m.egl}")


def k8_masks_zero(payload: bytes) -> None:
    print("K8: KEYADDR set but all masks 0 -> the word is read, nothing is decoded, nothing repaints")
    m = machine(payload, cfgtxt(FRAMES=100, KEYADDR="0x%08X" % KEYBLK,
                                 KEY_UP=0, KEY_DOWN=0, KEY_SET=0, KEY_BACK=0, KEY_AFAE=0))
    write_key(m, 0)
    nread, _ = count_reads(m)
    nred, _ = count_calls(m, "nav_redraw_rows")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    before = m.rd(H.FB_A, FRAME)
    for word in (M_DOWN, 0, M_UP, M_BACK):             # every one of these would be an event
        write_key(m, word)                             # if a mask were configured
        m.wrapper()
    ck(m.error is None, "the exchanges finished without fault", m.error or "")
    ck(kv(m.log(), "verdict").startswith("HOOKED") or b"HOOKED" in m.log(),
       "BACK with no KEY_BACK mask did not release the hold", m.log()[:40].decode("latin-1"))
    ck(m.egl == 0 and m.u16(H.REC + 0x0E) == 1, "all four exchanges were suppressed, index unchanged")
    ck(nred[0] == 0, "no row was repainted", str(nred[0]))
    ck(sel_of(m) == 0, "the selection never moved", str(sel_of(m)))
    ck(m.rd(H.FB_A, FRAME) == before, "not one framebuffer byte changed")
    ck(nread[0] == 5, "the word was still read once per exchange (1 latch + 4)", str(nread[0]))
    ck(kv(m.log(), "keys") == "0", "no key EVENTS: an unset mask is not a key", str(kv(m.log(), "keys")))


def k9_key_read_only(payload: bytes) -> None:
    print("K9: the key word is READ, never written (writing it would fake a key press)")
    m = machine(payload, cfgtxt(FRAMES=40))          # shipped defaults: keys ON
    nwrite = [0]

    def on_write(uc, access, address, size, value, user):
        nwrite[0] += 1

    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=KEYPAGE, end=KEYPAGE + 0xFFF)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    for word in (M_DOWN, 0, M_DOWN, 0, M_UP, 0, M_SET, 0, M_AFAE, 0):
        write_key(m, word)
        m.wrapper()
    write_key(m, M_BACK)
    m.wrapper()                                       # release
    ck(m.error is None, "the whole session finished without fault", m.error or "")
    ck(nwrite[0] == 0, "not one write to the key word (or its page) in the whole session",
       f"writes={nwrite[0]}")
    log = m.log()
    ck(kv(log, "keys") == "6", "keys=6 (DOWN,DOWN,UP,SET,AFAE,BACK)", str(kv(log, "keys")))
    ck(kv(log, "sel") == "1", "sel=1 at the end (DOWN,DOWN,UP)", str(kv(log, "sel")))
    ck(m.site() == H.FUNNEL_ORIG and m.egl == 1, "BACK released the hold and this exchange swapped")
    ck(kv(log, "m_afae") == "0x00000400", "the AF/AE mask is in force and logged", str(kv(log, "m_afae")))
    ck(kv(log, "m_up") == "0x00000008" and kv(log, "m_down") == "0x00000010"
       and kv(log, "m_set") == "0x00001000" and kv(log, "m_back") == "0x00000080",
       "the measured defaults are the ones in force",
       f"{kv(log, 'up')}/{kv(log, 'down')}/{kv(log, 'set')}/{kv(log, 'back')}")


def k10_cfg_overrides(payload: bytes) -> None:
    print("K10: a card CFG really overrides the defaults (mask re-map and key-off)")
    m = machine(payload, cfgtxt(FRAMES=100, HOLD=1000, KEY_DOWN="0x20", KEY_BACK=0, KEY_UP=0))
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(kv(m.log(), "m_down") == "0x00000020" and kv(m.log(), "m_back") == "0x00000000",
       "the log prints the overridden masks",
       f"{kv(m.log(), 'm_down')}/{kv(m.log(), 'm_back')}")
    write_key(m, 0x10)                                # the DEFAULT DOWN bit: now unmapped
    m.wrapper()
    ck(sel_of(m) == 0, "the default DOWN bit does nothing when KEY_DOWN=0x20", str(sel_of(m)))
    write_key(m, 0)
    m.wrapper()
    write_key(m, 0x20)                                # the overridden bit moves the selection
    m.wrapper()
    ck(sel_of(m) == 1, "the overridden KEY_DOWN=0x20 moves the selection", str(sel_of(m)))
    write_key(m, 0)
    m.wrapper()
    write_key(m, M_BACK)                              # 0x80 is what KEY_BACK used to be
    m.wrapper()
    ck(m.egl == 0 and m.site() != H.FUNNEL_ORIG,
       "KEY_BACK=0: the back bit does NOT release the hold", f"egl={m.egl}")
    write_key(m, 0)
    m.wrapper()
    m.clock += 1500                                   # let HOLD release, so the FINAL log is written
    m.wrapper()
    log = m.log()
    ck(b"when=final" in log and m.egl == 1, "the hold ended through HOLD= (not through a key)")
    ck(kv(log, "keys") == "1", "final log keys=1 (only the one mapped press)", str(kv(log, "keys")))
    ck(kv(log, "redraws") == "1", "final log redraws=1", str(kv(log, "redraws")))
    ck(kv(log, "sel") == "1", "final log sel=1", str(kv(log, "sel")))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NOVANAV.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "novanav.readelf.txt"))
    ap.add_argument("--novahold", default=str(NOVAHOLD_BIN))
    args = ap.parse_args()

    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    novahold = Path(args.novahold).read_bytes()
    if novahold[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.novahold)

    global SYMS
    SYMS = load_syms(Path(args.readelf))
    for need in ("ui_nav_sel", "nav_redraw_rows", "ui_draw_row", "ui_set_selected_row"):
        if need not in SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}: the build did not produce it")
    print(f"payload  {args.bin} ({len(payload)} B)")
    print(f"baseline {args.novahold} ({len(novahold)} B)")
    print(f"ui_nav_sel=0x{SYMS['ui_nav_sel'][0]:08X}  "
          f"nav_redraw_rows=0x{SYMS['nav_redraw_rows'][0] & ~1:08X}"
          f"(+{SYMS['nav_redraw_rows'][1]})  key block 0x{KEYBLK:08X}\n")

    t0 = time.time()
    k1_navigate(payload)
    print()
    k2_no_redraw(payload)
    print()
    k3_two_rows(payload)
    print()
    k4_keyaddr_zero(payload, novahold)
    print()
    k5_back_releases(payload)
    print()
    k6_hold_releases(payload)
    print()
    k7_bad_keyaddr(payload)
    print()
    k8_masks_zero(payload)
    print()
    k9_key_read_only(payload)
    print()
    k10_cfg_overrides(payload)

    print(f"\n{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
