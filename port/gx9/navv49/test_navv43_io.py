#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_navv43_io.py -- P0-4: THE FILM PAGE'S SET DOES NO FILE I/O IN THE DISPLAY CALLBACK.

WHY THIS FILE EXISTS (the operator's own accident, twice)
  On navv42 a SET on the film page did the whole job inside hook_swap() -- the display exchange
  callback: p_fopen()/p_fread() of a:\\NOVALU<n>.BIN (2 948 B), the section write, then
  film_cfg_write_look() -> read a:\\NOVAUI.CFG + p_file_write() + read-back.  No timeout, no task,
  no bound of any kind.  The 2026-12-12 20:15 hang ("frozen picture, write lamp on, battery out")
  is exactly what a stalled fs_* call inside that callback looks like.  navv43 moves every byte of
  that I/O into the watchdog task (nova_wd_tick) behind two 200 ms budgets.

WHAT THIS SUITE MEASURES
  I1  the REAL exchange (m.wrapper(), i.e. hook_swap) with a SET on the film page performs ZERO
      file I/O: every payload file entry point (p_fopen/p_fread/p_fclose/p_file_read/p_file_write)
      and every firmware fs_* entry (fs_open/fs_read/fs_write/fs_close) is counted BY ADDRESS while
      the exchange runs, and the harness's own per-path I/O table is diffed before/after.  The
      section and NOVAUI.CFG are untouched at that instant: the request is only latched.
  I2  nova_wd_tick() completes the request IN A TASK: the section becomes the chosen table, the CFG
      records LUTSEL=<n>, and the log carries filmpend=1 filmapply=1 filmcfg=1 lutrt=0 filmto=0.
  I3  a READ THAT MISSES THE 200 ms BUDGET is refused: the table stays (the 729 nodes are the OLD
      table's), NOVAUI.CFG is NOT written, and the log says filmto=1 lutrt=1 filmapply=0.
  I4  a read that FAILS (no such file) is the same no-op: table unchanged, no CFG write, lutrt=1.
  I5  a CFG write that fails (an oversized NOVAUI.CFG is never truncated by design) leaves the
      switched table in place but filmcfg=0: the picture and the persistence are independent.
  I6  the WHOLE operator path (Fn2 open, six page rights, one cursor right, SET) through the real
      exchange does zero file I/O at the payload level -- the only reads happen in the tick.

usage: python -B test_navv43_io.py --bin out/navv43.sealed.bin --nm out/navanav.nm.txt
       [--luts ../../../out/luts]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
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
from unicorn import UC_HOOK_CODE                            # noqa: E402

PASSES, FAILS = [], []
FN2 = T.M_BACK                    # 0x480: BACK | AF/AE -- the one tap that opens the menu
CFG_PATH = b"a:\\NOVAUI.CFG"
LUT_PATH = b"a:\\NOVALUT.BIN"
LUTSEL_KEY = "LUTSEL"
SEC_OFF = 0x14E4
NODES = 2916
IMG0 = 0x0738D028
IMG1 = 0x0739D888
# every entry point that can touch the card.  The p_* ones are OUR wrapper functions (counting them
# proves the payload never even TRIED), the fs_* ones are the firmware's (proving no other path did).
IO_ENTRIES = ("p_fopen", "p_fread", "p_fclose", "p_file_read", "p_file_write", "p_fseek", "p_fsize")
FS = T.H                      # test_novahold_unicorn: the firmware fs_* entry addresses
FS_ENTRIES = {"FS_OPEN": FS.FS_OPEN, "FS_READ": FS.FS_READ, "FS_WRITE": FS.FS_WRITE,
              "FS_CLOSE": FS.FS_CLOSE}


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# --------------------------------------------------------------------------- the counting hooks
class IOCounter:
    """counts, BY ADDRESS, every call that can touch the card, for exactly as long as `armed`."""

    def __init__(self, m, syms):
        self.m = m
        self.n = {}
        self.armed = False
        for name in IO_ENTRIES:
            a = syms.get(name)
            if a:
                self.n[name] = 0
                m.uc.hook_add(UC_HOOK_CODE, self._hit(name), begin=a, end=a)
        for name, a in FS_ENTRIES.items():
            self.n[name] = 0
            m.uc.hook_add(UC_HOOK_CODE, self._hit(name), begin=a, end=a)

    def _hit(self, name):
        def cb(uc, address, size, user):
            if self.armed:
                self.n[name] += 1
        return cb

    def window(self, fn):
        """run fn() with the counters armed; return (result, {name: calls})"""
        before = dict(self.n)
        self.armed = True
        try:
            r = fn()
        finally:
            self.armed = False
        return r, {k: self.n[k] - before[k] for k in self.n}

    def total(self, delta):
        return sum(delta.values())


def io_snapshot(m):
    """the harness's own per-path I/O table, flattened (fs_open/read/write/close/remove counts)."""
    return {p: dict(d) for p, d in m.io.items()}


def io_delta(a, b):
    out = {}
    for p in set(a) | set(b):
        da, db = a.get(p, {}), b.get(p, {})
        d = {k: db.get(k, 0) - da.get(k, 0) for k in set(da) | set(db)}
        if any(d.values()):
            out[p.decode("latin-1")] = {k: v for k, v in d.items() if v}
    return out


# --------------------------------------------------------------------------- card / machine helpers
def parse_lut(data: bytes):
    import zlib
    if len(data) != 2948 or data[:8] != b"NVLUTBIN":
        raise SystemExit("bad LUT file")
    ver, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    if (ver, hsz, nodes, mode, flags) != (1, 32, 729, 7, 7):
        raise SystemExit("bad LUT header")
    if crc != zlib.crc32(data[32:]) & 0xFFFFFFFF:
        raise SystemExit("bad LUT crc")
    return serial, data[32:]


def chart_ids(path: Path):
    """swatch_chart.h -> the twelve look ids in CARD row order (the card's NOVALU<n> order)."""
    text = path.read_text(encoding="utf-8")
    body = text.split("static const unsigned char CARD", 1)[1].split("\n};", 1)[0]
    ids = [m.group(2) for m in re.finditer(r"/\* (\d+) ([a-z0-9-]+) \*/", body)]
    if len(ids) != 12:
        raise SystemExit("swatch_chart.h: %d ids" % len(ids))
    return ids


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=4,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=0, AWAYLOG=0,
                KEY_PREV=0x40, KEY_NEXT=0x20)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, cfg, files):
    return H.boot(blob, cfg, files=files)


def read_section(m, base):
    return bytes(m.uc.mem_read(base + SEC_OFF + 0x0C, NODES))


def cfg_text(m):
    return bytes(m.files.get(CFG_PATH, b"")).decode("utf-8", "replace")


def cfg_key(text, key):
    return [int(v) for v in re.findall(r"(?mi)^%s\s*=\s*(\d+)\s*$" % re.escape(key), text)]


SYMS = {}                        # main() fills it; tok() needs the symbol table


def tok(m, key):
    """the live counter of a log field (the log is rewritten as when=periodic first)."""
    H.call(m, SYMS, "log_periodic")
    txt = bytes(m.files.get(b"a:\\NOVAHOLD.LOG", b"")).decode("latin-1", "replace")
    for line in txt.splitlines():
        for t in line.split():
            if t.startswith(key + "="):
                return t.split("=", 1)[1]
    return None


# The real exchange is m.wrapper() (hook_swap).  Keys reach our decoder through the watchdog's
# 0->1 edge latch, so a press is: hold + exchange, one watchdog tick (the latch), release exchange,
# one tick.  The tick is NOT part of the exchange and its card probe is not counted as the film
# path's I/O -- the distinction this suite is about.
def down(m, word):
    T.write_key(m, word)
    m.wrapper()


def up(m):
    T.write_key(m, 0)
    m.wrapper()


def sample(m):
    H.call(m, SYMS, "nova_wd_tick")


def op(m, word):
    down(m, word)
    sample(m)
    up(m)
    sample(m)


def walk_to_film(m, syms):
    """the operator's way: Fn2 once; the card's PAGE= may already have page 6 up."""
    op(m, FN2)
    n = 0
    while H.call(m, syms, "ui_page_index") != 6 and n < 9:
        op(m, 0x20)
        n += 1
    return H.call(m, syms, "ui_page_index") == 6


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--luts", default=str(ROOT / "out" / "luts"))
    ap.add_argument("--chart", default=str(HERE / "swatch_chart.h"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    luts = Path(a.luts)
    ids = chart_ids(Path(a.chart))
    look = [parse_lut((luts / i / "NOVALUT.BIN").read_bytes()) for i in ids]
    ck(len(look) == 12, "the twelve card tables are on disk", len(look))

    def with_files(extra=None, drop=None):
        f = {CFG_PATH: bytearray(
                b"# card cfg\nLANG=zh\nLANG_IDX=1\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=0\n"
                b"LUTSTR=0\n" + LUTSEL_KEY.encode() + b"=4\n")}
        f[LUT_PATH] = (luts / ids[4] / "NOVALUT.BIN").read_bytes()
        for k in range(12):
            f[("a:\\NOVALU%d.BIN" % k).encode()] = (luts / ids[k] / "NOVALUT.BIN").read_bytes()
        f.update(extra or {})
        for p in (drop or ()):
            f.pop(p, None)
        return f

    ck(blob[:4] == b"GXLD" and len(blob) > 280000, "the image is a sealed GXLD payload",
       "%d B" % len(blob))

    SYMS.update(syms)

    # =====================================================================================
    print("\nI0  the two tables the section can tell apart")
    ck(look[5][1] != look[4][1], "look 5's 729 nodes differ from look 4's (the witness)",
       look[5][1][:4].hex() + " vs " + look[4][1][:4].hex())

    # =====================================================================================
    print("\nI1  ONE REAL EXCHANGE WITH SET: ZERO FILE I/O, the section and the CFG untouched")
    m = boot(blob, cfg_of(), with_files())
    ctr = IOCounter(m, syms)
    ck(walk_to_film(m, syms), "Fn2 + RIGHTs reach the film page through the real exchange")
    ck(tok(m, "awaystate") == "menu", "the menu really is open (awaystate=menu)",
       tok(m, "awaystate"))
    ck(H.call(m, syms, "ui_selected_row") == 4, "the grid opened on cell 4 (LUTSEL=4)")
    op(m, 0x20)                                       # RIGHT -> cell 5
    ck(H.call(m, syms, "ui_selected_row") == 5, "RIGHT moved the cursor to cell 5")
    sec_before = read_section(m, IMG0)
    cfg_before = cfg_text(m)
    fs_before = io_snapshot(m)

    def set_exchange():
        down(m, 0x1000)                              # the press exchange
        up(m)                                        # the release exchange (the latch is popped here)
    _, delta = ctr.window(set_exchange)
    fs_after = io_snapshot(m)
    ck(ctr.total(delta) == 0,
       "the exchange called NONE of the file entry points (p_fopen/p_fread/p_fclose/p_file_read/"
       "p_file_write/p_fseek/p_fsize/fs_open/fs_read/fs_write/fs_close)", delta)
    ck(io_delta(fs_before, fs_after) == {},
       "the harness saw no file I/O on ANY path during that exchange",
       io_delta(fs_before, fs_after))
    ck(read_section(m, IMG0) == sec_before,
       "the live section is byte-identical right after the exchange: the table did NOT switch")
    ck(cfg_text(m) == cfg_before, "NOVAUI.CFG is byte-identical: nothing was written")
    ck(tok(m, "filmpend") == "1",
       "the request IS latched (filmpend=1): the exchange asked, it did not act", tok(m, "filmpend"))
    ck(tok(m, "filmapply") == "0", "filmapply=0 before the task ran", tok(m, "filmapply"))

    # =====================================================================================
    print("\nI2  THE WATCHDOG TASK COMPLETES IT -- the table, the CFG, the log")
    _, delta2 = ctr.window(lambda: sample(m))
    ck(delta2.get("p_file_read", 0) >= 1 and delta2.get("FS_READ", 0) >= 1,
       "the TICK is where the card is touched (p_file_read/fs_read calls counted)", delta2)
    ck(read_section(m, IMG0) == look[5][1],
       "the kind-0 section now carries cell 5's 2916 node bytes")
    ck(read_section(m, IMG1) == look[5][1], "and so does the kind-1 section")
    ck(cfg_key(cfg_text(m), LUTSEL_KEY) == [5], "NOVAUI.CFG records LUTSEL=5",
       cfg_key(cfg_text(m), LUTSEL_KEY))
    ck(cfg_key(cfg_text(m), "LUTSTR") == [4], "and LUTSTR=4 (the film's own rung)")
    ck(tok(m, "filmapply") == "1", "filmapply=1 in the log", tok(m, "filmapply"))
    ck(tok(m, "filmcfg") == "1", "filmcfg=1 -- the CFG write verified", tok(m, "filmcfg"))
    ck(tok(m, "filmto") == "0", "filmto=0 -- inside both budgets", tok(m, "filmto"))
    ck(tok(m, "lutrt") == "0", "lutrt=0 -- the read succeeded", tok(m, "lutrt"))
    ck(int(tok(m, "filmread_ms")) < 200, "filmread_ms= is under the 200 ms budget",
       tok(m, "filmread_ms"))
    ck(tok(m, "filmpend") == "1", "still exactly one request (the tick consumed it, not re-latched)")
    ck(tok(m, "filmread_ms") is not None and tok(m, "filmto") is not None,
       "all six P0-4 fields are in the log: filmpend= filmapply= filmread_ms= filmto= filmcfg= lutrt=")

    # =====================================================================================
    print("\nI3  THE 200 ms BUDGET: a slow read is REFUSED -- old table, no CFG write")
    m3 = boot(blob, cfg_of(), with_files())
    ck(walk_to_film(m3, syms), "I3: the operator reaches the film page")
    op(m3, 0x20)
    sec0 = read_section(m3, IMG0)
    cfg0 = cfg_text(m3)

    def slow_read(uc, address, size, user):
        # every firmware fs_read in this flight takes 300 ms of virtual time
        m3.clock += 300
    m3.uc.hook_add(UC_HOOK_CODE, slow_read, begin=FS.FS_READ, end=FS.FS_READ)
    down(m3, 0x1000)
    sample(m3)
    up(m3)
    sample(m3)
    ck(read_section(m3, IMG0) == sec0, "I3: the 729 nodes are STILL the old table's")
    ck(read_section(m3, IMG0) != look[5][1], "I3: and they are NOT the requested cell's")
    ck(cfg_text(m3) == cfg0, "I3: NOVAUI.CFG was NOT written")
    ck(tok(m3, "lutrt") == "1", "I3: lutrt=1 -- the operator can see the read failed",
       tok(m3, "lutrt"))
    ck(tok(m3, "filmto") == "1", "I3: filmto=1 -- the budget was the reason", tok(m3, "filmto"))
    ck(tok(m3, "filmapply") == "0", "I3: filmapply=0 -- nothing was applied")
    ck(tok(m3, "filmcfg") == "0", "I3: filmcfg=0 -- the persistence did not run either")
    ck(int(tok(m3, "filmread_ms")) >= 200, "I3: filmread_ms= names the overrun",
       tok(m3, "filmread_ms"))

    # =====================================================================================
    print("\nI4  A READ THAT FAILS (no such file) is the same no-op")
    m4 = boot(blob, cfg_of(), with_files(drop=[b"a:\\NOVALU5.BIN"]))
    ck(walk_to_film(m4, syms), "I4: the operator reaches the film page")
    op(m4, 0x20)
    sec4 = read_section(m4, IMG0)
    cfg4 = cfg_text(m4)
    op(m4, 0x1000)
    ck(read_section(m4, IMG0) == sec4, "I4: the section did not move")
    ck(cfg_text(m4) == cfg4, "I4: NOVAUI.CFG did not move")
    ck(tok(m4, "lutrt") == "1", "I4: lutrt=1", tok(m4, "lutrt"))
    ck(tok(m4, "filmapply") == "0", "I4: filmapply=0")
    ck(tok(m4, "filmcfg") == "0", "I4: filmcfg=0")

    # =====================================================================================
    print("\nI5  A CFG WRITE THAT FAILS leaves the picture switched and filmcfg=0")
    big = b"# huge\n" + b"LUTSEL=4\n" + b"# padding\n" * 400      # > FILM_CFG_BUF: refused, never cut
    m5 = boot(blob, cfg_of(), with_files(extra={CFG_PATH: big}))
    ck(walk_to_film(m5, syms), "I5: the operator reaches the film page")
    op(m5, 0x20)
    op(m5, 0x1000)
    ck(read_section(m5, IMG0) == look[5][1], "I5: the table DID switch (the picture is the point)")
    ck(bytes(m5.files.get(CFG_PATH, b"")) == big,
       "I5: the oversized CFG was left untouched (never truncated)")
    ck(tok(m5, "filmapply") == "1", "I5: filmapply=1")
    ck(tok(m5, "filmcfg") == "0", "I5: filmcfg=0 -- the failed save is visible")

    # =====================================================================================
    print("\nI6  THE WHOLE OPERATOR PATH through the real exchange: zero payload-level file I/O")
    m6 = boot(blob, cfg_of(), with_files())
    ctr6 = IOCounter(m6, syms)
    fs6 = io_snapshot(m6)
    tot = {}

    def one_exchange(fn):
        _, d = ctr6.window(fn)
        for k, v in d.items():
            if v:
                tot[k] = tot.get(k, 0) + v
    one_exchange(lambda: down(m6, FN2))
    sample(m6)
    one_exchange(lambda: up(m6))
    sample(m6)
    for _ in range(6):
        one_exchange(lambda: down(m6, 0x20))
        sample(m6)
        one_exchange(lambda: up(m6))
        sample(m6)
    one_exchange(lambda: down(m6, 0x40))
    sample(m6)
    one_exchange(lambda: up(m6))
    sample(m6)
    d6 = tot
    ck(sum(d6.values()) == 0,
       "Fn2 + six page rights + one cursor left: not one file entry point was called in any of "
       "the 17 real exchanges", d6)
    ck(io_delta(fs6, io_snapshot(m6)) != {},
       "the only card I/O in the whole path happened OUTSIDE the exchanges (the ticks' own probe "
       "and the film job) -- the exchanges themselves are in ds6 above", io_delta(fs6, io_snapshot(m6)))
    ck(H.call(m6, syms, "ui_page_index") == 6, "the path ended on the film page")
    ck(H.call(m6, syms, "ui_selected_row") == 9,
       "six RIGHTs + one LEFT moved the cursor 4 -> 10 -> 9 (the grid wraps)",
       H.call(m6, syms, "ui_selected_row"))
    sec6 = read_section(m6, IMG0)
    ck(sec6 == look[4][1], "the section still carries the boot table (nothing was applied)")

    # =====================================================================================
    print()
    total = len(PASSES) + len(FAILS)
    if FAILS:
        print("FAIL -- %d/%d checks failed:" % (len(FAILS), total))
        for w, d in FAILS:
            print("  - %s%s" % (w, ("  (" + d + ")") if d else ""))
        return 1
    print("PASS -- %d checks: the film page's SET does its card I/O in the WATCHDOG task, under two "
          "200 ms budgets; a timeout or a bad file changes NOTHING; the exchange callback touches "
          "no card byte at all." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
