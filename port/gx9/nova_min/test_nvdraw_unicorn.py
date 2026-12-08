#!/usr/bin/env python3
"""test_nvdraw_unicorn.py -- execute the REAL GX9 payload binary under unicorn against a modelled
GX9 platform: a card with a:\\NVADDR.TXT, a fake 720x480x2 scan-out buffer, and stubs for exactly
the firmware entry points the payload may call.

Why unicorn and not a host recompile: port/gx9/PAYLOAD-RULES.md rule 1 ("任何载荷上机前必须先用
unicorn 跑真二进制"). The host selftest of min-draw recompiles the C; this runs out/GX9LDR_NOVADRAW.BIN
byte for byte, so a miscompile (rule 2: clang 23.1.7 dead-loop bug) would be caught.

What it asserts, scenario by scenario:

  S1 PRESENT      a valid measured OSD0 (+OSD1) => every one of the 720x480 visible pixels of BOTH
                  buffers becomes exactly NOVA's g_present() word for the expected frame; pixels
                  beyond 720 per row, rows >= 480 and the whole guard area around the buffers stay
                  untouched; the 10 band hashes in the log equal an independent Python oracle.
  S2 RENDERONLY   no card config  => verdict=RENDERONLY, zero bytes of the framebuffer change,
                  band hashes still correct (the renderer ran).
  S3 REFUSE_BLANK a measured address that reads back as zero => verdict=REFUSE why=0x4, zero writes.
  S4 REFUSE_LOW   OSD0 below the RAM window    => why=0x2, zero writes.
  S5 REFUSE_ALIGN OSD0 not word aligned        => why=0x1, zero writes.
  S6 REFUSE_DIFF  OSD1 holds a different picture => why=0x5, zero writes.
  S7 PROBE        PROBE=1 => 9 "P NAME=0x........,0x........" lines equal the words planted at the
                  resolved GX9 display sites; verdict is RENDERONLY (no OSD0 in that config).

usage:  python port/gx9/nova_min/test_nvdraw_unicorn.py [--bin out/GX9LDR_NOVADRAW.BIN] [-v]
exit code 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
PAYLOAD_MAP = (0x00A00000, 0x00240000)
SITE_MAP = (0x03E00000, 0x01200000)          # 0x03E00000..0x05000000: all resolved display sites
TABLE_MAP = (0x05F00000, 0x00100000)         # firmware Gfx-plane table (0x05F8D890) + neighbours
REC_MAP = (0x07F00000, 0x00100000)           # screen table 0x07F98248 / surface record 0x07F98198
FB_MAP = (0x06000000, 0x00800000)            # 8 MiB: two 0x384000 buffers + a guard band

PLANE_TAB = 0x05F8D890                       # reports/plane-present.md 2.5
SCR_LCD = 0x07F98248                         # reports/surface-hunt.md 2.2
SCR_REC = SCR_LCD + 0x2C
REC = 0x07F98198                            # reports/surface-hunt.md 2.1 (surface record)
STACK_TOP = 0x00C3F000
STOP_ADDR = 0x00BF0000

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
DLY_TSK = 0x041B2F34
SYS_TICKS = 0x04079CE8
DCACHE_CLEAN = 0x0432688C
ICACHE_INVAL = 0x043269A0
MOVW_MOVT_SKIP = {SYS_TICKS, DLY_TSK, FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, DCACHE_CLEAN, ICACHE_INVAL}

# --- geometry (must equal nvdraw.c) ---
SCR_W, SCR_H = 720, 480
BAND_H = 48
BANDS = SCR_H // BAND_H
CELL = 24
DEF_STRIDE = 5120
FRAME = DEF_STRIDE * 720                     # 0x384000

C_BG, C_DARK, C_LIGHT = 0xFF000000, 0xFF202020, 0xFFE6E6E6
C_MAGENTA, C_CYAN = 0xFFFF00FF, 0xFF00FFFF

# --- resolved sites planted with recognisable words (must equal nvdraw.c SITES[]) ---
SITES = [
    ("SWAP", 0x0480A442), ("VISSITE", 0x0406C368), ("VISFN", 0x0407F9AA),
    ("LOCKA", 0x0406C278), ("LOCKR", 0x0406C6D6), ("EGLW", 0x047F83AE),
    ("PLANE", 0x0405F850), ("DCACHE", 0x0432688C), ("UITASK", 0x03F6D5B4),
]
# a plausible firmware Gfx-plane config: output 0, sel 6 (graphics plane), source = FB base with the
# bus-handle bit set, stride 80*64 = 5120 B, 720x720 window (the GX80 geometry).
T_TAB = {4: 0, 8: 6, 12: 0x06000000 | 0x10000000, 20: 80, 24: 720, 28: 720}

# the screen record as reports/surface-hunt.md 2.1/2.2 describes it, with the two buffers planted in
# our modelled framebuffer window; idx = 1 so disp.c:114 front_of() picks buffer A.
T_REC = {"rec": REC, "w": 1280, "h": 720, "stride": 5120, "idx": 1,
         "a": FB_MAP[0] | 0x10000000, "b": FB_MAP[0] + FRAME | 0x10000000}

CFG_PATH = b"a:\\NVADDR.TXT"
LOG_PATH = b"a:\\NVADRAW.LOG"

CHECKS = 0
FAILS = 0


def ck(ok: bool, what: str, detail: str = "") -> bool:
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


# --------------------------------------------------------------------------- oracle
def expected_frame() -> list[list[int]]:
    """The exact AARRGGBB frame the scene() in nvdraw.c draws (opaque fills only)."""
    f = [[C_BG] * SCR_W for _ in range(SCR_H)]
    for y in range(0, SCR_H, CELL):
        cy = y // CELL
        for x in range(0, SCR_W, CELL):
            cx = x // CELL
            c = C_LIGHT if ((cx + cy) & 1) else C_DARK
            for yy in range(y, min(y + CELL, SCR_H)):
                row = f[yy]
                for xx in range(x, min(x + CELL, SCR_W)):
                    row[xx] = c
    for (x0, y0, w, h, c) in ((24, 24, 240, 120, C_MAGENTA), (456, 336, 240, 120, C_CYAN)):
        for yy in range(y0, y0 + h):
            for xx in range(x0, x0 + w):
                f[yy][xx] = c
    return f


def osd_word(c: int) -> int:
    """gfx.c:362 g_present: (0xAARRGGBB << 8) | A, and A == 0xFF for every colour used."""
    return ((c << 8) | 0xFF) & 0xFFFFFFFF


def band_hashes(frame: list[list[int]]) -> list[int]:
    """gfx.c:361 g_band_hash: FNV-1a over the band's 720*48 words."""
    out = []
    for b in range(BANDS):
        h = 0x811C9DC5
        for y in range(b * BAND_H, (b + 1) * BAND_H):
            for w in frame[y]:
                h = ((h ^ w) * 0x01000193 + (h >> 15)) & 0xFFFFFFFF
        out.append(h)
    return out


# --------------------------------------------------------------------------- emulation
class Run:
    def __init__(self):
        self.log = b""
        self.error = None
        self.steps = 0
        self.opens = []
        self.calls = []


def cstr(uc, addr, limit=128):
    out = bytearray()
    for i in range(limit):
        c = uc.mem_read(addr + i, 1)[0]
        if c == 0:
            break
        out.append(c)
    return bytes(out)


def emulate(payload: bytes, cfg: bytes | None, fb_mode: str = "ui", osd0: int = 0x06000000,
            osd1: int | None = None, stride: int = DEF_STRIDE, probe_words: dict | None = None,
            table: dict | None = None, record: dict | None = None, max_steps: int = 20_000_000):
    """fb_mode: 'ui' pixel-like identical buffers, 'blank' all zero, 'diff' different picture."""
    run = Run()
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    for base, size in (PAYLOAD_MAP, SITE_MAP, TABLE_MAP, REC_MAP, FB_MAP):
        uc.mem_map(base, size)
    uc.mem_write(PAYLOAD_BASE, payload)

    # plant the resolved display sites with recognisable instruction-looking words
    for (name, addr) in SITES:
        w0 = 0xE1A00000 | (hash(name) & 0xFFFF)          # recognisable, not a real instruction we run
        w1 = 0xE28F0000 | ((hash(name) >> 8) & 0xFF)
        uc.mem_write(addr, struct.pack("<II", w0 & 0xFFFFFFFF, w1 & 0xFFFFFFFF))

    # framebuffer + guard: a sentinel pattern everywhere, then pixel-like content in the buffers
    fb_base, fb_size = FB_MAP
    sentinel = b"\xa5\x5a\xa5\x5a" * (fb_size // 4)
    uc.mem_write(fb_base, sentinel)
    nwords = FRAME // 4
    if fb_mode in ("ui", "diff"):
        # OSD words are 0xRRGGBBAA: the ALPHA byte is the LOW one (validated in nvdraw.c)
        words = [((((i * 37) & 0x7F) << 24) | (((i * 11) & 0x7F) << 16) | (((i * 3) & 0x7F) << 8) | 0xFF)
                 for i in range(nwords)]
        buf0 = struct.pack("<%dI" % nwords, *words)
        if fb_mode == "diff":
            words1 = [((w & 0xFFFFFF00) ^ 0x00FFFF00) | 0xFF for w in words]
            buf1 = struct.pack("<%dI" % nwords, *words1)
        else:
            buf1 = buf0
        uc.mem_write(fb_base, buf0)
        uc.mem_write(fb_base + FRAME, buf1)          # the second buffer is always modelled
        if osd1 is not None and osd1 != fb_base + FRAME:
            uc.mem_write(osd1, buf1)

    # the screen entry -> surface record: +0x08 w, +0x0A h, +0x0C stride, +0x0E idx, +0x10 A, +0x14 B
    if record:
        uc.mem_write(SCR_REC, struct.pack("<I", record["rec"]))
        base = record["rec"]
        uc.mem_write(base + 0x08, struct.pack("<HHHH", record["w"], record["h"], record["stride"], record["idx"]))
        uc.mem_write(base + 0x10, struct.pack("<II", record["a"], record["b"]))

    # the firmware's Gfx-plane table: out@+4, sel@+8, addr@+12, stride64@+20, hSize@+24, vSize@+28
    if table:
        for off, val in table.items():
            uc.mem_write(PLANE_TAB + off, struct.pack("<I", val))

    snapshot = bytes(uc.mem_read(FB_MAP[0], FB_MAP[1]))      # the whole modelled RAM window, before the payload runs
    state = {"clock": 0, "handles": {}, "files": {}, "done": False}
    if cfg is not None:
        state["files"][CFG_PATH] = bytearray(cfg)

    def on_code(uc_, address, size, user):
        if (address & ~1) == STOP_ADDR:
            state["done"] = True
            uc_.emu_stop()
            return
        key = address & ~1
        if key == SYS_TICKS:
            uc_.reg_write(UC_ARM_REG_R0, state["clock"] & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == DLY_TSK:
            state["clock"] += uc_.reg_read(UC_ARM_REG_R0)
            uc_.reg_write(UC_ARM_REG_R0, 0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key in (DCACHE_CLEAN, ICACHE_INVAL):
            uc_.reg_write(UC_ARM_REG_R0, 0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_OPEN:
            fn, path = uc_.reg_read(UC_ARM_REG_R0), cstr(uc_, uc_.reg_read(UC_ARM_REG_R1))
            mode = uc_.reg_read(UC_ARM_REG_R2)
            run.opens.append(path)
            if mode == 2:
                if path in state["files"]:
                    state["handles"][fn] = [state["files"][path], 0]
                    uc_.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc_.reg_write(UC_ARM_REG_R0, 1)
            else:
                state["files"][path] = bytearray()          # mode 1 truncates (PAYLOAD-RULES 8)
                state["handles"][fn] = [state["files"][path], 0]
                uc_.reg_write(UC_ARM_REG_R0, 0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_READ:
            fn = uc_.reg_read(UC_ARM_REG_R0)
            buf, n = uc_.reg_read(UC_ARM_REG_R1), uc_.reg_read(UC_ARM_REG_R2)
            h = state["handles"].get(fn)
            if h is None:
                uc_.reg_write(UC_ARM_REG_R0, 0x80000000)
            else:
                data, off = h
                take = min(n, len(data) - off)
                if take > 0:
                    uc_.mem_write(buf, bytes(data[off:off + take]))
                    h[1] = off + take
                uc_.reg_write(UC_ARM_REG_R0, take)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_WRITE:
            fn = uc_.reg_read(UC_ARM_REG_R0)
            buf, n = uc_.reg_read(UC_ARM_REG_R1), uc_.reg_read(UC_ARM_REG_R2)
            h = state["handles"].get(fn)
            if h is None:
                uc_.reg_write(UC_ARM_REG_R0, 0x80000000)
            else:
                h[0].extend(bytes(uc_.mem_read(buf, n)))
                uc_.reg_write(UC_ARM_REG_R0, n)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_CLOSE:
            state["handles"].pop(uc_.reg_read(UC_ARM_REG_R0), None)
            uc_.reg_write(UC_ARM_REG_R0, 0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        run.calls.append(key)
        run.steps += 1
        if run.steps > max_steps:
            raise RuntimeError("step limit exceeded (payload did not return)")
        if run.steps < 8:
            pass

    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)            # loader_status
    uc.hook_add(UC_HOOK_CODE, on_code)
    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=200_000_000)
    except Exception as exc:                            # noqa: BLE001
        run.error = f"{type(exc).__name__}: {exc}"
    run.log = bytes(state["files"].get(LOG_PATH, b""))
    run.files = state["files"]
    run.clock = state["clock"]
    run.snapshot = snapshot
    run.after = bytes(uc.mem_read(FB_MAP[0], FB_MAP[1]))
    return run, uc


def kv(log: bytes, key: str):
    for line in log.decode("latin-1").splitlines():
        for tok in line.replace("\n", " ").split():
            if tok.startswith(key + "="):
                return tok[len(key) + 1:]
    return None


def hexints(log: bytes, prefix: str):
    """Band hashes: tokens "h0=XXXXXXXX" .. "h9=XXXXXXXX" (never "hold=")."""
    out = []
    for tok in log.decode("latin-1").replace("\n", " ").split():
        if tok.startswith(prefix) and len(tok) > len(prefix) + 1 \
                and tok[len(prefix)].isdigit() and tok[len(prefix) + 1] == "=":
            out.append(int(tok[len(prefix) + 2:], 16))
    return out


def fb_region(uc, base, count):
    return struct.unpack("<%dI" % count, bytes(uc.mem_read(base, count * 4)))


# --------------------------------------------------------------------------- scenarios
def expected_region(snapshot: bytes, writes) -> bytes:
    """Apply the expected writes (buffer address, stride, rows of OSD words) to the snapshot."""
    exp = bytearray(snapshot)
    base = FB_MAP[0]
    for (buf, stride, rows) in writes:
        for y in range(SCR_H):
            packed = struct.pack("<%dI" % SCR_W, *rows[y])
            off = buf - base + y * stride
            exp[off:off + len(packed)] = packed
    return bytes(exp)


def first_diff(a: bytes, b: bytes):
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return (FB_MAP[0] + i, a[i], b[i])
    return None


def scenario_present(bin_bytes, frame, hashes, stride=DEF_STRIDE, with_osd1=True):
    osd0 = FB_MAP[0]
    osd1 = osd0 + FRAME if with_osd1 else None
    cfg = b"OSD0=0x%08X\n" % osd0
    if with_osd1:
        cfg += b"OSD1=0x%08X\n" % osd1
    cfg += b"STRIDE=%d\nHOLD=0\nSETTLE=3000\n" % stride
    print(f"scenario S1 PRESENT (osd0=0x{osd0:X}, osd1={('0x%X' % osd1) if with_osd1 else 'none'})")
    run, uc = emulate(bin_bytes, cfg, fb_mode="ui", osd0=osd0, osd1=osd1, stride=stride)
    ck(run.error is None, "emulation finished without fault", run.error or "")
    ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT", run.log[:48].decode("latin-1"))
    ck(kv(run.log, "why") == "0x00000000", "why=0", str(kv(run.log, "why")))

    exp_rows = [[osd_word(c) for c in row] for row in frame]
    writes = [(osd0, stride, exp_rows)]
    if with_osd1:
        writes.append((osd1, stride, exp_rows))
    exp = expected_region(run.snapshot, writes)
    d = first_diff(run.after, exp)
    ck(d is None, "every written pixel equals NOVA's g_present word; padding/rows>=480/guard untouched",
       "" if d is None else f"first diff at 0x{d[0]:X}: got 0x{d[1]:08X} want 0x{d[2]:08X}")
    ck(hexints(run.log, "h") == hashes, "10 band hashes equal the Python oracle",
       f"{[hex(x) for x in hexints(run.log, 'h')][:3]}...")
    npasses = int(kv(run.log, "passes") or 0)
    ck(npasses >= 1, "at least one present pass", str(npasses))
    return run


def scenario_no_write(name, bin_bytes, cfg, fb_mode, expect_log, expect_why=None, with_osd1=None, hashes=None):
    print(f"scenario {name}")
    run, uc = emulate(bin_bytes, cfg, fb_mode=fb_mode, osd0=FB_MAP[0], osd1=with_osd1)
    ck(run.error is None, "emulation finished without fault", run.error or "")
    ck(expect_log in run.log, f"log says {expect_log.decode()}", run.log[:48].decode("latin-1"))
    if expect_why is not None:
        ck(kv(run.log, "why") == expect_why, f"why={expect_why}", str(kv(run.log, "why")))
    d = first_diff(run.after, run.snapshot)
    ck(d is None, "framebuffer window byte-identical to the pre-run snapshot",
       "" if d is None else f"first diff at 0x{d[0]:X}: got 0x{d[1]:02X} was 0x{d[2]:02X}")
    if hashes is not None:
        ck(hexints(run.log, "h") == hashes, "band hashes equal the oracle (renderer ran)")
    ck(kv(run.log, "wrote") == "0", "wrote=0", str(kv(run.log, "wrote")))
    return run


def scenario_probe(bin_bytes):
    print("scenario S7 PROBE=1")
    run, uc = emulate(bin_bytes, b"PROBE=1\n", fb_mode="ui", table=T_TAB)
    ck(run.error is None, "emulation finished without fault", run.error or "")
    lines = [ln for ln in run.log.decode("latin-1").splitlines() if ln.startswith("P ")]
    ck(b"verdict=RENDERONLY" in run.log, "no OSD0 => verdict=RENDERONLY")
    ck(len(lines) == len(SITES), f"{len(SITES)} probe lines", str(len(lines)))
    ok = 0
    for (name, addr), ln in zip(SITES, lines):
        w0, w1 = struct.unpack("<II", bytes(uc.mem_read(addr, 8)))
        want = "P %s=0x%08X,0x%08X" % (name, w0, w1)
        if ln.strip() == want:
            ok += 1
        else:
            print(f"    mismatch: got {ln!r} want {want!r}")
    ck(ok == len(SITES), "every probe word equals what the CPU reads at that site", f"{ok}/{len(SITES)}")
    tline = [ln for ln in run.log.decode("latin-1").splitlines() if ln.startswith("T PLANE=")]
    ck(len(tline) == 1, "one plane-table line", str(len(tline)))
    if tline:
        want = ("T PLANE=0x%08X out=0x%08X sel=0x%08X addr=0x%08X sq=0x%08X hs=0x%08X vs=0x%08X"
                % (PLANE_TAB, T_TAB[4], T_TAB[8], T_TAB[12], T_TAB[20], T_TAB[24], T_TAB[28]))
        ck(tline[0].strip() == want, "plane-table probe equals the planted config", tline[0][:64])
    d = first_diff(run.after, run.snapshot)
    ck(d is None, "probe scenario writes nothing to RAM", "" if d is None else hex(d[0]))
    return run


def scenario_auto(bin_bytes, frame, hashes, table, expect_present, why=None):
    name = "S8 AUTO present" if expect_present else "S9 AUTO refuse (sel != 6)"
    print(f"scenario {name}")
    run, uc = emulate(bin_bytes, b"OSD0=AUTO\nHOLD=0\n", fb_mode="ui", table=table)
    ck(run.error is None, "emulation finished without fault", run.error or "")
    if expect_present:
        ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT", run.log[:48].decode("latin-1"))
        ck(kv(run.log, "auto") == "1", "log says auto=1", str(kv(run.log, "auto")))
        exp_rows = [[osd_word(c) for c in row] for row in frame]
        exp = expected_region(run.snapshot, [(FB_MAP[0], DEF_STRIDE, exp_rows)])
        d = first_diff(run.after, exp)
        ck(d is None, "pixels at the table's source address == expected frame",
           "" if d is None else f"first diff 0x{d[0]:X}")
        ck(hexints(run.log, "h") == hashes, "band hashes equal the oracle")
    else:
        ck(b"verdict=REFUSE" in run.log, "log says verdict=REFUSE")
        ck(kv(run.log, "why") == why, f"why={why}", str(kv(run.log, "why")))
        d = first_diff(run.after, run.snapshot)
        ck(d is None, "framebuffer byte-identical to the snapshot (nothing written)",
           "" if d is None else hex(d[0]))
    return run


def scenario_record(bin_bytes, frame, hashes):
    print("scenario S10 AUTO via the screen record (both buffers)")
    run, uc = emulate(bin_bytes, b"OSD0=AUTO\nHOLD=0\n", fb_mode="ui", record=T_REC, table=T_TAB)
    ck(run.error is None, "emulation finished without fault", run.error or "")
    ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT", run.log[:48].decode("latin-1"))
    ck(kv(run.log, "osd0") == "0x%08X" % (FB_MAP[0]), "front buffer = record A (idx==1)", str(kv(run.log, "osd0")))
    ck(kv(run.log, "osd1") == "0x%08X" % (FB_MAP[0] + FRAME), "back buffer = record B",
       str(kv(run.log, "osd1")))
    ck(kv(run.log, "rec") == "0x%08X" % REC, "record pointer logged", str(kv(run.log, "rec")))
    exp_rows = [[osd_word(c) for c in row] for row in frame]
    exp = expected_region(run.snapshot, [(FB_MAP[0], DEF_STRIDE, exp_rows),
                                        (FB_MAP[0] + FRAME, DEF_STRIDE, exp_rows)])
    d = first_diff(run.after, exp)
    ck(d is None, "both buffers == expected frame", "" if d is None else f"first diff 0x{d[0]:X}")
    ck(hexints(run.log, "h") == hashes, "band hashes equal the oracle")
    return run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NOVADRAW.BIN"))
    args = ap.parse_args()
    bin_bytes = Path(args.bin).read_bytes()
    if bin_bytes[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)

    frame = expected_frame()
    hashes = band_hashes(frame)
    print(f"oracle: frame {SCR_W}x{SCR_H}, {BANDS} bands, h0=0x{hashes[0]:08X} h9=0x{hashes[9]:08X}")

    scenario_present(bin_bytes, frame, hashes)
    scenario_no_write("S2 RENDERONLY (no card config)", bin_bytes, None, "ui",
                      b"verdict=RENDERONLY", hashes=hashes)
    scenario_no_write("S3 REFUSE blank buffer", bin_bytes, b"OSD0=0x06000000\nHOLD=0\n", "blank",
                      b"verdict=REFUSE", "0x00000004")
    scenario_no_write("S4 REFUSE below RAM window", bin_bytes, b"OSD0=0x00100000\nHOLD=0\n", "ui",
                      b"verdict=REFUSE", "0x00000002")
    scenario_no_write("S5 REFUSE unaligned", bin_bytes, b"OSD0=0x06000002\nHOLD=0\n", "ui",
                      b"verdict=REFUSE", "0x00000001")
    scenario_no_write("S6 REFUSE OSD1 different picture",
                      bin_bytes, b"OSD0=0x06000000\nOSD1=0x06384000\nHOLD=0\n", "diff",
                      b"verdict=REFUSE", "0x00000005", with_osd1=FB_MAP[0] + FRAME)
    scenario_probe(bin_bytes)
    scenario_record(bin_bytes, frame, hashes)
    scenario_auto(bin_bytes, frame, hashes, T_TAB, expect_present=True)
    bad = dict(T_TAB); bad[8] = 7                     # sel != 6: not the graphics plane
    scenario_auto(bin_bytes, frame, hashes, bad, expect_present=False, why="0x00000006")

    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
