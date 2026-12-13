#!/usr/bin/env python3
"""render_ui.py -- navv48's offline renderer: boot the REAL payload in unicorn and save the pixels.

This is not a mockup and not a re-implementation: it boots out/navv48.sealed.bin on the same
unicorn machine the suites use (navv43_harness), drives it with the card's own key words, and reads
the SCAN-OUT FRONT BUFFER the payload wrote -- the same bytes the camera's LCD controller reads, in
the camera's own 0xRRGGBBAA word format (navanav.c present_rect / gfx.c g_present).

    python -B render_ui.py --bin out/navv48.sealed.bin --nm out/navanav.nm.txt \
        --out ../../../out/navv48-ui.png --state list --pack ../../../out/NOVALANG_NAVV46.BIN

--state picks the screen to capture (the key script below is the ONLY input, so the picture is a
consequence of the payload's own key decoder, not of a screenshot switch):

    l1    the menu as it OPENS (the page rail's current page is the accent block)
    film  PAGE=6: the film shelf
    edit  DOWN + SET: the locked row, fully accent-filled, and the L1 rail collapsed to 40 px
    film  PAGE=6 (the film shelf)
    about UP from the LUT page -- the reported bug: UP at L1 must reach the next page

usage: python -B render_ui.py [--bin B] [--nm N] [--out PNG] [--state S] [--page P] [--sel R]
                              [--pack NOVALANG.BIN] [--scale N]
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402

M_PREV, M_NEXT = 0x40, 0x20                      # the shipped card: KEY_PREV=0x40 KEY_NEXT=0x20
STRIDE = 5120                                    # the plane's stride, from the scan-out record


def card_cfg(page=0, sel=0, **kw) -> bytes:
    """The CFG every render uses: the delivered card's key wiring, AWAY=0 (the menu-holding
    flight -- the one that paints), no OSD plane (the harness has no applier) and a long budget so
    the hold never expires while we drive keys."""
    base = dict(FRAMES=4000, HOLD=0, HOLDMAX=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, P0L1=1,
                AUTOBACK=0, KEY_PREV="0x40", KEY_NEXT="0x20", PAGE=page, SEL=sel)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, cfg, files=None):
    m = H.Machine(blob, cfg)
    for k, v in (files or {}).items():
        m.files[k] = bytearray(v)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def press(m, word):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def script(state: str) -> list:
    """the key script for a state -- the payload's own decoder decides what each press does"""
    if state in ("l1", "l2", "list", "film"):
        return [0]                              # navv46's interaction: no column to enter
    if state == "edit":
        return [0, T.M_DOWN, T.M_SET]           # move to row 1, SET locks it for editing
    if state == "row3":
        return [0, T.M_DOWN, T.M_DOWN, T.M_DOWN]
    if state == "up-from-lut":
        return [0, T.M_UP]                      # LEFT/RIGHT page in our table; kept for probes
    raise SystemExit("unknown state %r" % state)


def read_fb(m) -> bytes:
    """the front buffer the payload last presented (the record's front pointer, 480 rows)."""
    front = m.front()
    return bytes(m.uc.mem_read(front, 480 * STRIDE))


def words_to_rgb(buf: bytes, w: int, h: int, stride: int = STRIDE) -> bytes:
    """0xRRGGBBAA (the camera's OSD word) -> packed RGB.  Same conversion the tests use."""
    out = bytearray(w * h * 3)
    for y in range(h):
        base = y * stride
        o = y * w * 3
        for x in range(w):
            wd = struct.unpack_from("<I", buf, base + x * 4)[0]
            out[o + x * 3] = (wd >> 24) & 255
            out[o + x * 3 + 1] = (wd >> 16) & 255
            out[o + x * 3 + 2] = (wd >> 8) & 255
    return bytes(out)


def save_png(path: Path, rgb: bytes, w: int, h: int, scale: int = 1) -> None:
    from PIL import Image
    img = Image.frombytes("RGB", (w, h), rgb)
    if scale > 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv48.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--out", default=str(HERE.parents[2] / "out" / "navv48-ui.png"))
    ap.add_argument("--state", default="list")
    ap.add_argument("--page", type=int, default=0)
    ap.add_argument("--sel", type=int, default=0)
    ap.add_argument("--pack", default=None, help="a:\\NOVALANG.BIN (the Chinese glyph pack)")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--title", default="")
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(Path(a.nm))
    files = {}
    if a.pack:
        files[b"a:\\NOVALANG.BIN"] = Path(a.pack).read_bytes()
    page = 6 if a.state == "film" else a.page
    m = boot(blob, card_cfg(page=page, sel=a.sel), files)
    for word in script(a.state):
        press(m, word)
    buf = read_fb(m)
    w, h = 864, 480
    rgb = words_to_rgb(buf, w, h)
    save_png(Path(a.out), rgb, w, h, a.scale)
    def rdi(name):
        return struct.unpack("<i", bytes(m.uc.mem_read(syms[name], 4)))[0]
    pg, sel, mode, row = rdi("ui_page"), rdi("ui_nav_sel"), rdi("nav_mode"), rdi("nav_edit_row")
    print("render_ui: %s -> %s  (%dx%d%s)" % (a.state, a.out, w * a.scale, h * a.scale,
                                              ("  " + a.title) if a.title else ""))
    print("           live: page=%d sel=%d mode=%d editrow=%d" % (pg, sel, mode, row))
    print("           log tail: %s" % m.logtext().strip().splitlines()[-1][:160])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
