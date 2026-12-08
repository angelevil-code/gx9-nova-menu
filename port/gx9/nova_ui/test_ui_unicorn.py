#!/usr/bin/env python3
"""test_ui_unicorn.py -- execute the REAL NOVA-UI payload under unicorn and compare every pixel
with an independent oracle built from the upstream font data.

PAYLOAD-RULES 1: the thing under test is out/GX9LDR_NOVAUI.BIN byte for byte, not a host recompile.
The oracle (ui_oracle.py) parses repo/developer/src/assets.c, decodes the 4-bit RLE glyphs itself and
re-implements the gfx.c primitives the page uses; it shares no code with the payload.

Scenarios (each ends with a whole-window byte comparison against the pre-run snapshot):

  S1  DEFAULT   no OSD0 in the card file: the measured GX9 buffers 0x09A2C800 / 0x09DB0800 (T137/T138,
                HANDOVER-2026-12-06 2) are used -> PRESENT. 720x480 pixels of BOTH buffers == oracle;
                padding columns / rows >= 480 / the guard area untouched; 10 band hashes == oracle;
                the logged text-width sum == the oracle's (28 strings, 5 fonts).
  S2  RENDERONLY  OSD0=NONE -> verdict=RENDERONLY, wrote=0, framebuffer window byte-identical.
  S3  REFUSE blank buffer -> why=4, zero writes.
  S4  REFUSE below the RAM window -> why=2.
  S5  REFUSE unaligned -> why=1.
  S6  REFUSE the two buffers hold different pictures -> why=5.
  S7  PROBE=1 -> read-only: 9 site lines + plane table equal what was planted; zero writes.
  S8  OSD0=AUTO via the firmware plane table -> PRESENT at the table's source.
  S9  OSD0=AUTO with sel != 6 -> REFUSE why=6.
  S10 OSD0=AUTO via the screen record -> front+back both written.
  S11 explicit OSD0 overrides the default pair and leaves the other buffer untouched.

usage:  python port/gx9/nova_ui/test_ui_unicorn.py [--bin out/GX9LDR_NOVAUI.BIN] [--verbose]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import ui_oracle  # noqa: E402

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
PAYLOAD_MAP = (0x00A00000, 0x00240000)
SITE_MAP = (0x03E00000, 0x01200000)
TABLE_MAP = (0x05F00000, 0x00100000)
REC_MAP = (0x07F00000, 0x00100000)

# both measured buffers live here: 0x09A2C800 and 0x09DB0800 + 0x384000
FB_MAP = (0x09000000, 0x01200000)
FRAME = 5120 * 720                              # 0x384000, one 1280x720x4 buffer
OSD0_DEF = 0x09A2C800                           # T137 / T138 / HANDOVER 2026-12-06 2
OSD1_DEF = 0x09DB0800

PLANE_TAB = 0x05F8D890
SCR_LCD = 0x07F98248
SCR_REC = SCR_LCD + 0x2C
REC = 0x07F98198
STACK_TOP = 0x00C3F000
STOP_ADDR = 0x00BF0000

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
DLY_TSK = 0x041B2F34
SYS_TICKS = 0x04079CE8
DCACHE_CLEAN = 0x0432688C
ICACHE_INVAL = 0x043269A0

SITES = [
    ("SWAP", 0x0480A442), ("VISSITE", 0x0406C368), ("VISFN", 0x0407F9AA),
    ("LOCKA", 0x0406C278), ("LOCKR", 0x0406C6D6), ("EGLW", 0x047F83AE),
    ("PLANE", 0x0405F850), ("DCACHE", 0x0432688C), ("UITASK", 0x03F6D5B4),
]
T_TAB = {4: 0, 8: 6, 12: FB_MAP[0] | 0x10000000, 20: 80, 24: 720, 28: 720}
T_REC = {"rec": REC, "w": 1280, "h": 720, "stride": 5120, "idx": 1,
         "a": OSD0_DEF | 0x10000000, "b": OSD1_DEF | 0x10000000}

CFG_PATH = b"a:\\NVADDR.TXT"
LOG_PATH = b"a:\\NUIVIEW.LOG"

CHECKS = 0
FAILS = 0


def ck(ok: bool, what: str, detail: str = "") -> bool:
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


# --------------------------------------------------------------------------- emulation
class Run:
    pass


def cstr(uc, addr, limit=128):
    out = bytearray()
    for i in range(limit):
        c = uc.mem_read(addr + i, 1)[0]
        if c == 0:
            break
        out.append(c)
    return bytes(out)


def pixel_like(nwords, salt=0):
    # OSD word 0xRRGGBBAA: alpha is the LOW byte, and validate() wants it in {0x00,0xFF} for >=90%.
    return [((((i * 37 + salt) & 0x7F) << 24) | (((i * 11) & 0x7F) << 16) |
             (((i * 3 + salt) & 0x7F) << 8) | 0xFF) for i in range(nwords)]


def emulate(payload: bytes, cfg: bytes | None, fb_mode: str = "ui", plant=(),
            osd1_picture: int | None = None, table: dict | None = None,
            record: dict | None = None, max_count: int = 150_000_000):
    run = Run()
    run.files = {}
    run.calls = []
    run.error = None
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    for base, size in (PAYLOAD_MAP, SITE_MAP, TABLE_MAP, REC_MAP, FB_MAP):
        uc.mem_map(base, size)
    uc.mem_write(PAYLOAD_BASE, payload)

    for (name, addr) in SITES:                      # recognisable instruction-looking words
        w0 = (0xE1A00000 | (abs(hash(name)) & 0xFFFF)) & 0xFFFFFFFF
        w1 = (0xE28F0000 | ((abs(hash(name)) >> 8) & 0xFF)) & 0xFFFFFFFF
        uc.mem_write(addr, struct.pack("<II", w0, w1))

    fb_base, fb_size = FB_MAP
    uc.mem_write(fb_base, b"\xa5\x5a\xa5\x5a" * (fb_size // 4))

    nwords = FRAME // 4
    pat_a = struct.pack("<%dI" % nwords, *pixel_like(nwords))
    pat_b = pat_a
    if fb_mode in ("diff", "diffpair"):
        pat_b = struct.pack("<%dI" % nwords, *pixel_like(nwords, salt=0x55))
    if fb_mode in ("ui", "diff"):
        uc.mem_write(OSD0_DEF, pat_a)
        uc.mem_write(OSD1_DEF, pat_b)
    if fb_mode == "blank":
        uc.mem_write(0x09000000, b"\0" * FRAME)
    if fb_mode == "diffpair":
        uc.mem_write(0x09000000, pat_a)
        uc.mem_write(0x09384000, pat_b)
    for addr in plant:
        uc.mem_write(addr, pat_a)

    if record:
        uc.mem_write(SCR_REC, struct.pack("<I", record["rec"]))
        base = record["rec"]
        uc.mem_write(base + 0x08, struct.pack("<HHHH", record["w"], record["h"], record["stride"], record["idx"]))
        uc.mem_write(base + 0x10, struct.pack("<II", record["a"], record["b"]))
    if table:
        for off, val in table.items():
            uc.mem_write(PLANE_TAB + off, struct.pack("<I", val))

    snapshot = bytes(uc.mem_read(fb_base, fb_size))
    state = {"clock": 0, "handles": {}, "files": dict(run.files), "done": False}
    if cfg is not None:
        state["files"][CFG_PATH] = bytearray(cfg)

    def on_stub(uc_, address, size, user):
        key = address & ~1
        if key == SYS_TICKS:
            uc_.reg_write(UC_ARM_REG_R0, state["clock"] & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == DLY_TSK:
            state["clock"] += uc_.reg_read(UC_ARM_REG_R0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key in (DCACHE_CLEAN, ICACHE_INVAL):
            uc_.reg_write(UC_ARM_REG_R0, 0)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_OPEN:
            fn, path = uc_.reg_read(UC_ARM_REG_R0), cstr(uc_, uc_.reg_read(UC_ARM_REG_R1))
            mode = uc_.reg_read(UC_ARM_REG_R2)
            if mode == 2:
                if path in state["files"]:
                    state["handles"][fn] = [state["files"][path], 0]
                    uc_.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc_.reg_write(UC_ARM_REG_R0, 1)
            else:
                state["files"][path] = bytearray()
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
        raise RuntimeError("unexpected firmware call at 0x%08X" % key)

    uc.hook_add(UC_HOOK_CODE, on_stub, begin=SITE_MAP[0], end=SITE_MAP[0] + SITE_MAP[1] - 1)
    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)            # loader_status
    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=max_count)
    except Exception as exc:                            # noqa: BLE001
        run.error = f"{type(exc).__name__}: {exc}"
    pc = uc.reg_read(UC_ARM_REG_PC)
    run.done = (pc & ~1) == STOP_ADDR
    run.log = bytes(state["files"].get(LOG_PATH, b""))
    run.files = state["files"]
    run.clock = state["clock"]
    run.snapshot = snapshot
    run.after = bytes(uc.mem_read(fb_base, fb_size))
    return run, uc


def kv(log: bytes, key: str):
    for line in log.decode("latin-1").splitlines():
        for tok in line.replace("\n", " ").split():
            if tok.startswith(key + "="):
                return tok[len(key) + 1:]
    return None


def hexints(log: bytes, prefix: str):
    out = []
    for tok in log.decode("latin-1").replace("\n", " ").split():
        if tok.startswith(prefix) and len(tok) > len(prefix) + 1 \
                and tok[len(prefix)].isdigit() and tok[len(prefix) + 1] == "=":
            out.append(int(tok[len(prefix) + 2:], 16))
    return out


def expected_region(snapshot: bytes, writes) -> bytes:
    """writes = [(buffer address, stride, rows of OSD words)] over the pre-run snapshot."""
    exp = bytearray(snapshot)
    base = FB_MAP[0]
    for (buf, stride, rows) in writes:
        for y in range(ui_oracle.SCR_H):
            packed = struct.pack("<%dI" % ui_oracle.SCR_W, *rows[y])
            off = buf - base + y * stride
            exp[off:off + len(packed)] = packed
    return bytes(exp)


def first_diff(a: bytes, b: bytes):
    n = min(len(a), len(b))
    if a == b:
        return None
    for i in range(n):
        if a[i] != b[i]:
            return (FB_MAP[0] + i, a[i], b[i])
    return (FB_MAP[0] + n, -1, -1)


# --------------------------------------------------------------------------- scenarios
def check_rendered(run, label):
    """Frame + hashes + text widths for a scenario that rendered (writes may or may not happen)."""
    ck(hexints(run.log, "h") == HASHES, f"{label}: 10 band hashes == oracle",
       f"{['%08X' % h for h in hexints(run.log, 'h')][:3]}...")
    tw = kv(run.log, "tw")
    ck(tw is not None and int(tw) == INFO["text_widths"],
       f"{label}: logged text-width sum == oracle", f"C={tw} py={INFO['text_widths']}")
    ck(kv(run.log, "ui") == ui_oracle.PAGE_TITLE,
       f"{label}: logged page title == {ui_oracle.PAGE_TITLE}", str(kv(run.log, "ui")))
    ck(kv(run.log, "rows") == str(len(ui_oracle.ITEMS)) and kv(run.log, "sel") == "0",
       f"{label}: page descriptor rows/sel", f"{kv(run.log, 'rows')}/{kv(run.log, 'sel')}")


def scenario_default(bin_bytes):
    print("scenario S1 DEFAULT: no OSD0 in the card file -> the measured buffers are used")
    run, uc = emulate(bin_bytes, b"HOLD=0\n")
    ck(run.error is None, "emulation finished without a fault", run.error or "")
    ck(run.done, "payload returned to the loader")
    ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT", run.log[:40].decode("latin-1"))
    ck(kv(run.log, "why") == "0x00000000", "why=0", str(kv(run.log, "why")))
    ck(kv(run.log, "osd0") == "0x%08X" % OSD0_DEF, "osd0 == measured 0x09A2C800", str(kv(run.log, "osd0")))
    ck(kv(run.log, "osd1") == "0x%08X" % OSD1_DEF, "osd1 == measured 0x09DB0800", str(kv(run.log, "osd1")))
    ck(kv(run.log, "stride") == "5120", "stride == 5120", str(kv(run.log, "stride")))
    exp_rows = [[OSD_PX[y * ui_oracle.SCR_W + x] for x in range(ui_oracle.SCR_W)]
                for y in range(ui_oracle.SCR_H)]
    exp = expected_region(run.snapshot, [(OSD0_DEF, 5120, exp_rows), (OSD1_DEF, 5120, exp_rows)])
    d = first_diff(run.after, exp)
    ck(d is None, "both 720x480 buffers == oracle pixel by pixel; padding/rows>=480/guard untouched",
       "" if d is None else f"first diff at 0x{d[0]:X}: got 0x{d[1]:08X} want 0x{d[2]:08X}")
    ck(kv(run.log, "wrote") == "1", "wrote=1", str(kv(run.log, "wrote")))
    ck(int(kv(run.log, "passes") or 0) >= 1, "at least one present pass", str(kv(run.log, "passes")))
    check_rendered(run, "S1")
    return run


def no_write(name, bin_bytes, cfg, fb_mode, expect_log, why=None, plant=(), table=None):
    print(f"scenario {name}")
    run, uc = emulate(bin_bytes, cfg, fb_mode=fb_mode, plant=plant, table=table)
    ck(run.error is None, "emulation finished without a fault", run.error or "")
    ck(run.done, "payload returned to the loader")
    ck(expect_log in run.log, f"log says {expect_log.decode()}", run.log[:40].decode("latin-1"))
    if why is not None:
        ck(kv(run.log, "why") == why, f"why={why}", str(kv(run.log, "why")))
    d = first_diff(run.after, run.snapshot)
    ck(d is None, "framebuffer window byte-identical to the pre-run snapshot",
       "" if d is None else f"first diff at 0x{d[0]:X}")
    ck(kv(run.log, "wrote") == "0", "wrote=0", str(kv(run.log, "wrote")))
    check_rendered(run, name.split()[0])
    return run


def scenario_probe(bin_bytes):
    print("scenario S7 PROBE=1 (read-only)")
    run, uc = emulate(bin_bytes, b"PROBE=1\n", table=T_TAB)
    ck(run.error is None, "emulation finished without a fault", run.error or "")
    ck(b"verdict=RENDERONLY" in run.log, "PROBE forces zero writes: verdict=RENDERONLY")
    lines = [ln for ln in run.log.decode("latin-1").splitlines() if ln.startswith("P ")]
    ck(len(lines) == len(SITES), f"{len(SITES)} probe lines", str(len(lines)))
    ok = 0
    for (name, addr), ln in zip(SITES, lines):
        w0, w1 = struct.unpack("<II", bytes(uc.mem_read(addr, 8)))
        want = "P %s=0x%08X,0x%08X" % (name, w0, w1)
        ok += (ln.strip() == want)
    ck(ok == len(SITES), "every probe word equals what the CPU reads at that site", f"{ok}/{len(SITES)}")
    tline = [ln for ln in run.log.decode("latin-1").splitlines() if ln.startswith("T PLANE=")]
    want = ("T PLANE=0x%08X out=0x%08X sel=0x%08X addr=0x%08X sq=0x%08X hs=0x%08X vs=0x%08X"
            % (PLANE_TAB, T_TAB[4], T_TAB[8], T_TAB[12], T_TAB[20], T_TAB[24], T_TAB[28]))
    ck(len(tline) == 1 and tline[0].strip() == want, "plane-table probe equals the planted config",
       tline[0][:60] if tline else "missing")
    d = first_diff(run.after, run.snapshot)
    ck(d is None, "probe writes nothing to the framebuffer window", "" if d is None else hex(d[0]))
    check_rendered(run, "S7")
    return run


def scenario_auto(bin_bytes, expect_present, why=None, record=None, table=None, name=""):
    print(f"scenario {name}")
    run, uc = emulate(bin_bytes, b"OSD0=AUTO\nHOLD=0\n", table=table, record=record,
                      plant=([FB_MAP[0]] if (table and not record) else []))
    ck(run.error is None, "emulation finished without a fault", run.error or "")
    ck(run.done, "payload returned to the loader")
    if expect_present:
        ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT", run.log[:40].decode("latin-1"))
        ck(kv(run.log, "auto") == "1", "log says auto=1", str(kv(run.log, "auto")))
        bufs = []
        if record:
            bufs = [OSD0_DEF, OSD1_DEF]
            ck(kv(run.log, "rec") == "0x%08X" % REC, "record pointer logged", str(kv(run.log, "rec")))
            ck(kv(run.log, "osd0") == "0x%08X" % OSD0_DEF, "front buffer = record A", str(kv(run.log, "osd0")))
            ck(kv(run.log, "osd1") == "0x%08X" % OSD1_DEF, "back buffer = record B", str(kv(run.log, "osd1")))
        else:
            bufs = [FB_MAP[0]]
            ck(kv(run.log, "osd0") == "0x%08X" % FB_MAP[0], "buffer = the plane table's source",
               str(kv(run.log, "osd0")))
        exp_rows = [[OSD_PX[y * ui_oracle.SCR_W + x] for x in range(ui_oracle.SCR_W)]
                    for y in range(ui_oracle.SCR_H)]
        exp = expected_region(run.snapshot, [(b, 5120, exp_rows) for b in bufs])
        d = first_diff(run.after, exp)
        ck(d is None, "pixels at the chosen address(es) == oracle",
           "" if d is None else f"first diff at 0x{d[0]:X}")
    else:
        ck(b"verdict=REFUSE" in run.log, "log says verdict=REFUSE")
        ck(kv(run.log, "why") == why, f"why={why}", str(kv(run.log, "why")))
        d = first_diff(run.after, run.snapshot)
        ck(d is None, "nothing written", "" if d is None else hex(d[0]))
    check_rendered(run, name.split()[0])
    return run


def scenario_explicit(bin_bytes):
    print("scenario S11 explicit OSD0 overrides the default pair")
    run, uc = emulate(bin_bytes, b"OSD0=0x09000000\nHOLD=0\n", plant=[0x09000000])
    ck(run.error is None, "emulation finished without a fault", run.error or "")
    ck(b"verdict=PRESENT" in run.log, "log says verdict=PRESENT")
    ck(kv(run.log, "osd0") == "0x09000000", "osd0 = the file's address", str(kv(run.log, "osd0")))
    ck(kv(run.log, "osd1") == "0x00000000", "the default OSD1 is not written with an explicit OSD0",
       str(kv(run.log, "osd1")))
    exp_rows = [[OSD_PX[y * ui_oracle.SCR_W + x] for x in range(ui_oracle.SCR_W)]
                for y in range(ui_oracle.SCR_H)]
    exp = expected_region(run.snapshot, [(0x09000000, 5120, exp_rows)])
    d = first_diff(run.after, exp)
    ck(d is None, "only that buffer matches the oracle; the measured pair is untouched",
       "" if d is None else f"first diff at 0x{d[0]:X}")
    check_rendered(run, "S11")
    return run


OSD_PX = []
HASHES = []
INFO = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NOVAUI.BIN"))
    ap.add_argument("--png", default=None, help="optional: write the presented 720x480 frame here")
    args = ap.parse_args()
    bin_bytes = Path(args.bin).read_bytes()
    if bin_bytes[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)

    global OSD_PX, HASHES, INFO
    data = ui_oracle.load_data()
    px, INFO = ui_oracle.render_page(data)
    OSD_PX = ui_oracle.osd_frame(px)
    HASHES = ui_oracle.band_hashes(px)
    print(f"oracle: {ui_oracle.SCR_W}x{ui_oracle.SCR_H} page, {INFO['text_calls']} text calls, "
          f"{INFO['glyph_draws']} glyph instances, tw={INFO['text_widths']}")
    print(f"oracle band hashes: {['%08X' % h for h in HASHES]}")

    t0 = time.time()
    run1 = scenario_default(bin_bytes)
    if args.png:
        from PIL import Image
        off = OSD0_DEF - FB_MAP[0]
        im = Image.new("RGB", (ui_oracle.SCR_W, ui_oracle.SCR_H))
        pix = im.load()
        for y in range(ui_oracle.SCR_H):
            for x in range(ui_oracle.SCR_W):
                v = struct.unpack_from("<I", run1.after, off + y * 5120 + x * 4)[0]
                pix[x, y] = ((v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255)
        im.save(args.png)
        print(f"  [info] presented frame written to {args.png}")
    no_write("S2 RENDERONLY (OSD0=NONE)", bin_bytes, b"OSD0=NONE\nHOLD=0\n", "ui", b"verdict=RENDERONLY")
    no_write("S3 REFUSE blank buffer", bin_bytes, b"OSD0=0x09000000\nHOLD=0\n", "blank",
             b"verdict=REFUSE", "0x00000004")
    no_write("S4 REFUSE below RAM window", bin_bytes, b"OSD0=0x00100000\nHOLD=0\n", "ui",
             b"verdict=REFUSE", "0x00000002")
    no_write("S5 REFUSE unaligned", bin_bytes, b"OSD0=0x09A2C802\nHOLD=0\n", "ui",
             b"verdict=REFUSE", "0x00000001")
    no_write("S6 REFUSE different pictures", bin_bytes,
             b"OSD0=0x09000000\nOSD1=0x09384000\nHOLD=0\n", "diffpair",
             b"verdict=REFUSE", "0x00000005")
    scenario_probe(bin_bytes)
    scenario_auto(bin_bytes, True, table=T_TAB, name="S8 AUTO via plane table")
    bad = dict(T_TAB); bad[8] = 7
    scenario_auto(bin_bytes, False, why="0x00000006", table=bad, name="S9 AUTO refuse (sel != 6)")
    scenario_auto(bin_bytes, True, record=T_REC, table=T_TAB, name="S10 AUTO via screen record")
    scenario_explicit(bin_bytes)

    print(f"\n{CHECKS} checks, {FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
