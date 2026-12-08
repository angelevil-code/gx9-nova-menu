#!/usr/bin/env python3
"""test_novahold_unicorn.py -- run the REAL merged GX9 payload (out/GX9LDR_NOVAHOLD.BIN) under
unicorn against the REAL firmware bytes of the swap wrapper/funnel, and prove the whole contract:

  * the funnel is patched with the reference B.W to the near stub, and the stub's hook literal is
    the odd (Thumb) address of hook_swap;
  * while holding, eglSwapBuffers and the driver submit are NEVER called, eglWaitClient is called
    exactly once per suppressed exchange, and the surface record's front index never changes;
  * the frozen front buffer is pixel-for-pixel NOVA's `Interface` page, as decoded independently by
    port/gx9/nova_ui/ui_oracle.py from the upstream fonts (720x480 = 345,600 pixels), and the 10
    per-band g_band_hash values equal the oracle's;
  * the release restores the funnel's 4 original bytes and lets THIS exchange happen for real --
    no buf_copy: the back buffer (the frame that comes to the screen) is still byte-for-byte the
    firmware's pre-run pattern;
  * negative control (HOOK=0) really swaps, and five deliberate corruptions each fail closed with
    zero framebuffer bytes written (one of them is "change one byte of ORIG").

Scenarios
  S1  HOOK=1 FRAMES=3 DRAW=1          install, paint, suppress x3, release; pixels == oracle
  S2  HOOK=0 (negative control)       PROBEONLY, no patch, no pixels, the wrapper swaps for real
  S3  PROBE=1 HOOK=0                  read-only: 9 site pairs + 4 plane slots == planted, 0 writes
  S4  DRAW=0 FRAMES=2                 freeze the firmware's frame: 0 pixel bytes, still suppresses
  S5  RERENDER=2                      corrupt a pixel -> re-paint on the 2nd/4th suppression
  S6  INTACT=1                        corrupt a pixel -> intact=0/1 at the 8th exchange (no repair)
  S7  record stops naming the pair    an exchange it cannot name is NOT suppressed (pass-through)
  S8  5x fail-closed                  funnel byte / literal / stub padding / record pair / pixels
  S9  config fallback                 only a:\\HOOKDRAW.CFG on the card -> cfgfile=2

usage: python port/gx9/novahold/test_novahold_unicorn.py [--bin out/GX9LDR_NOVAHOLD.BIN]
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
sys.path.insert(0, str(HERE.parent / "nova_ui"))          # the independent page oracle
import ui_oracle                                            # noqa: E402

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00C3F000
STOP_ADDR = 0x00BF0000

PAYLOAD_MAP = (0x00A00000, 0x00240000)
FW_MAP = (0x03E00000, 0x02000000)          # wrapper, funnel, slots, probe sites
PLANE_MAP = (0x05F00000, 0x00100000)
DISP_MAP = (0x07D00000, 0x00300000)
FB_MAP = (0x09A00000, 0x00800000)          # contains 0x09A2C800 and 0x09DB0800 + 0x384000

# --- real firmware bytes (out/gx9_dec/05_postboot1.bin) ---
PB1_FILE = ROOT / "out" / "gx9_dec" / "05_postboot1.bin"
PB1_BASE = 0x047F0000
WRAPPER = 0x047F420A
FUNNEL = 0x0480A442
FUNNEL_CONT = 0x0480A446
FUNNEL_LIT_ADDR = 0x0480A544
FUNNEL_ORIG = 0xB5704A40
STUB_SLOT = 0x03E9F098
STUB_LEN = 48
LOADER_SLOT = 0x03E9F000
LOADER_W0 = 0xB088B57F

EGL_SWAP = 0x047F9CE6
SUBMIT = 0x04809F10
EGL_WAIT = 0x047F83AE
DC_CLEAN, DC_CLEAN_INV, IC_INVAL = 0x0432688C, 0x04326778, 0x043269A0
FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
DLY_TSK, SYS_TICKS = 0x041B2F34, 0x04079CE8
STUBBED = {EGL_SWAP, SUBMIT, EGL_WAIT, DC_CLEAN, DC_CLEAN_INV, IC_INVAL,
           FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, DLY_TSK, SYS_TICKS}

SCR_LCD, SCR_REC = 0x07F98248, 0x07F98248 + 0x2C
REC = 0x07F98198
FB_A, FB_B = 0x09DB0800, 0x09A2C800     # sites.h: FB_A is the "A" the record names first here
PLANE_TAB, PLANE_SLOT = 0x05F8D890, 0x44

SCR_W, SCR_H, BAND_H = 720, 480, 48
BANDS = SCR_H // BAND_H

SITES = [("SWAP", 0x0480A442), ("VISSITE", 0x0406C368), ("VISFN", 0x0407F9AA),
         ("LOCKA", 0x0406C278), ("LOCKR", 0x0406C6D6), ("EGLW", 0x047F83AE),
         ("PLANE", 0x0405F850), ("DCACHE", 0x0432688C), ("UITASK", 0x03F6D5B4)]
PLANE_PLANT = {0x04: 0, 0x08: 6, 0x0C: FB_B | 0x10000000, 0x14: 80, 0x18: 720, 0x1C: 720}

CFG_PATH = b"a:\\NOVAHOLD.CFG"
CFG_ALT = b"a:\\HOOKDRAW.CFG"
LOG_PATH = b"a:\\NOVAHOLD.LOG"

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def kv(log: bytes, key: str):
    for line in log.decode("latin-1").splitlines():
        for tok in line.split():
            if tok.startswith(key + "="):
                return tok[len(key) + 1:]
    return None


def hexints(log: bytes, prefix: str):
    out = []
    for tok in log.decode("latin-1").split():
        if tok.startswith(prefix) and len(tok) > len(prefix) + 1 \
                and tok[len(prefix)].isdigit() and tok[len(prefix) + 1] == "=":
            out.append(int(tok[len(prefix) + 2:], 16))
    return out


# --------------------------------------------------------------------------- reference B.W
def enc_bw(at, to):
    off = (to & ~1) - (at + 4)
    if off < -0x1000000 or off > 0xFFFFFE:
        return None
    o = off & 0x1FFFFFF
    s = (o >> 24) & 1
    i1 = (o >> 23) & 1
    i2 = (o >> 22) & 1
    h1 = 0xF000 | (s << 10) | ((o >> 12) & 0x3FF)
    h2 = 0x9000 | ((~(i1 ^ s) & 1) << 13) | ((~(i2 ^ s) & 1) << 11) | ((o >> 1) & 0x7FF)
    return struct.pack("<HH", h1, h2)


def cstr(uc, addr, limit=160):
    out = bytearray()
    for i in range(limit):
        c = uc.mem_read(addr + i, 1)[0]
        if c == 0:
            break
        out.append(c)
    return bytes(out)


def pixel_like(n, salt=0):
    """OSD word 0xRRGGBBAA: alpha is the LOW byte and must be in {0x00,0xFF} for >= 90 %."""
    return [((((i * 37 + salt) & 0x7F) << 24) | (((i * 11 + salt) & 0x7F) << 16) |
             (((i * 3 + salt) & 0x7F) << 8) | 0xFF) for i in range(n)]


# --------------------------------------------------------------------------- machine
class Machine:
    def __init__(self, payload: bytes, cfg: bytes | None, cfg_name: bytes = CFG_PATH,
                 frame_pixels: bytes | None = None, funnel_patch: int = 0,
                 literal: int | None = None, slot_fill: int = 0xFF,
                 record_broken: bool = False, front_blank: bool = False,
                 probe_sites: bool = False, probe_plane: bool = False,
                 pair_swapped: bool = False, pattern: int = 0):
        self.files = {}
        self.handles = {}
        self.clock = 0
        self.egl = 0
        self.submit = 0
        self.eglw = 0
        self.submit_ret = 0
        self.calls = []
        self.error = None
        self.site_expect = FUNNEL_ORIG
        self.pattern = pattern

        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for base, size in (PAYLOAD_MAP, FW_MAP, PLANE_MAP, DISP_MAP, FB_MAP):
            uc.mem_map(base, size)
        self.uc = uc
        uc.mem_write(PAYLOAD_BASE, payload)

        # real firmware bytes: the wrapper and the funnel (and their neighbours)
        pb1 = PB1_FILE.read_bytes()
        uc.mem_write(WRAPPER, pb1[WRAPPER - PB1_BASE: WRAPPER - PB1_BASE + 0x1A])
        uc.mem_write(FUNNEL - 8, pb1[FUNNEL - 8 - PB1_BASE: FUNNEL - 8 - PB1_BASE + 0x1E + 8])
        uc.mem_write(FUNNEL_LIT_ADDR, struct.pack("<I", 0x07DF5BFC))
        uc.mem_write(0x07DF5BE8, struct.pack("<III", 0, 1, 0))
        if funnel_patch:
            uc.mem_write(FUNNEL, struct.pack("<I", funnel_patch))
            self.site_expect = funnel_patch
        if literal is not None:
            uc.mem_write(FUNNEL_LIT_ADDR, struct.pack("<I", literal))

        uc.mem_write(LOADER_SLOT, struct.pack("<III", LOADER_W0, 0x4E224C21, 0x300168E0))
        uc.mem_write(STUB_SLOT, bytes([slot_fill]) * 104)

        # framebuffer: two different "firmware frames" (pixel-like, alpha 0xFF)
        uc.mem_write(FB_MAP[0], b"\xa5\x5a\xa5\x5a" * (FB_MAP[1] // 4))
        n = 0x384000 // 4
        uc.mem_write(FB_A, struct.pack("<%dI" % n, *pixel_like(n)))
        uc.mem_write(FB_B, struct.pack("<%dI" % n, *pixel_like(n, 0x55)))
        if front_blank:
            uc.mem_write(FB_A, b"\0" * 0x384000)

        # surface record: idx=1 -> front = +0x10 = FB_A (disp.c:114 front_of)
        uc.mem_write(SCR_REC, struct.pack("<I", REC))
        a, b = FB_A | 0x10000000, FB_B | 0x10000000
        if pair_swapped:
            a, b = b, a
        if record_broken:
            a, b = 0x08000000 | 0x10000000, 0x08400000 | 0x10000000
        uc.mem_write(REC + 0x04, struct.pack("<I", 0x0977A200))
        uc.mem_write(REC + 0x08, struct.pack("<HHHH", 1280, 720, 5120, 1))
        uc.mem_write(REC + 0x10, struct.pack("<II", a, b))

        if probe_plane:
            for off, val in PLANE_PLANT.items():
                uc.mem_write(PLANE_TAB + off, struct.pack("<I", val))
        if probe_sites:
            for i, (name, addr) in enumerate(SITES):
                if addr == FUNNEL:
                    continue        # keep the real funnel bytes: the probe must read, not the test
                uc.mem_write(addr, struct.pack("<II", 0xA1B20000 + i, 0xE28F0000 + i))

        if cfg is not None:
            self.files[cfg_name] = bytearray(cfg)

        self.snap_fw = bytes(uc.mem_read(FW_MAP[0], FW_MAP[1]))
        self.snap_fb = bytes(uc.mem_read(FB_MAP[0], FB_MAP[1]))
        # one code hook over the firmware window only: payload code runs at native speed
        uc.hook_add(UC_HOOK_CODE, self._on_code, begin=FW_MAP[0], end=FW_MAP[0] + FW_MAP[1] - 1)

    # ------------------------------------------------------------------ firmware stubs
    def _on_code(self, uc, address, size, user):
        key = address & ~1
        if key == EGL_SWAP:
            self.egl += 1
            self.calls.append("egl")
            uc.reg_write(UC_ARM_REG_R0, 1)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == SUBMIT:
            self.submit += 1
            self.calls.append("submit")
            uc.reg_write(UC_ARM_REG_R0, self.submit_ret)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == EGL_WAIT:
            self.eglw += 1
            self.calls.append("eglw")
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key in (DC_CLEAN, DC_CLEAN_INV, IC_INVAL):
            self.calls.append("cache")
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == SYS_TICKS:
            uc.reg_write(UC_ARM_REG_R0, self.clock & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == DLY_TSK:
            self.clock += uc.reg_read(UC_ARM_REG_R0)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_OPEN:
            fn, path = uc.reg_read(UC_ARM_REG_R0), cstr(uc, uc.reg_read(UC_ARM_REG_R1))
            mode = uc.reg_read(UC_ARM_REG_R2)
            if mode == 2:
                if path in self.files:
                    self.handles[fn] = [self.files[path], 0]
                    uc.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 1)
            else:
                self.files[path] = bytearray()                 # mode 1 truncates (rule 8)
                self.handles[fn] = [self.files[path], 0]
                uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_READ:
            fn = uc.reg_read(UC_ARM_REG_R0)
            buf, cnt = uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)
            h = self.handles.get(fn)
            if h is None:
                uc.reg_write(UC_ARM_REG_R0, 0x80000000)
            else:
                data, off = h
                take = min(cnt, len(data) - off)
                if take > 0:
                    uc.mem_write(buf, bytes(data[off:off + take]))
                    h[1] = off + take
                uc.reg_write(UC_ARM_REG_R0, take)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_WRITE:
            h = self.handles.get(uc.reg_read(UC_ARM_REG_R0))
            buf, cnt = uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)
            if h is None:
                uc.reg_write(UC_ARM_REG_R0, 0x80000000)
            else:
                h[0].extend(bytes(uc.mem_read(buf, cnt)))
                uc.reg_write(UC_ARM_REG_R0, cnt)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if key == FS_CLOSE:
            self.handles.pop(uc.reg_read(UC_ARM_REG_R0), None)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return

    # ------------------------------------------------------------------ runs
    def _go(self, start, r0=0, r1=0, max_steps=400_000_000):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
        uc.reg_write(UC_ARM_REG_R0, r0)
        uc.reg_write(UC_ARM_REG_R1, r1)
        try:
            uc.emu_start(start, STOP_ADDR, count=max_steps)
        except StopIteration:
            pass
        except Exception as exc:                                # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"

    def entry(self):
        self._go(ENTRY | 1, 0x03E9F100)

    def wrapper(self, scr=SCR_LCD):
        self._go(WRAPPER | 1, scr)

    # ------------------------------------------------------------------ inspection
    def log(self):
        return bytes(self.files.get(LOG_PATH, b""))

    def rd(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def u32(self, addr):
        return struct.unpack("<I", self.rd(addr, 4))[0]

    def u16(self, addr):
        return struct.unpack("<H", self.rd(addr, 2))[0]

    def site(self):
        return self.u32(FUNNEL)

    def front(self):
        return self.u32(REC + 0x10) & ~0x10000000 if self.u16(REC + 0x0E) == 1 else \
            self.u32(REC + 0x14) & ~0x10000000

    def fb_after(self):
        return bytes(self.uc.mem_read(FB_MAP[0], FB_MAP[1]))

    def fw_after(self):
        return bytes(self.uc.mem_read(FW_MAP[0], FW_MAP[1]))

    def corrupt_front(self, row=6, col=90, word=0xEFBEADDE):
        self.uc.mem_write(FB_A + row * 5120 + col * 4, struct.pack("<I", word))
        return FB_A + row * 5120 + col * 4


# --------------------------------------------------------------------------- expectations
def first_diff(a, b, base=FB_MAP[0]):
    if a == b:
        return None
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return (base + i, a[i], b[i])
    return (base + min(len(a), len(b)), -1, -1)


PANEL_W = 864          # the panel's visible plane (measured: PL0 w=864 h=480 on hardware)
U_BG_OSD = 0x101013FF  # RGB(16,16,19) through g_present's (c<<8)|a


def expected_fb_patch(snapshot, buf_addr, osd_rows, stride=5120, panel_w=PANEL_W):
    """The expected buffer: NOVA's page in 0..SCR_W, then the page background out to the panel width.

    NOVAHOLD fills SCR_W..panel_w with U_BG_OSD so the right edge of the 864-wide plane belongs to the
    page instead of showing a stale fragment of the firmware UI.  panel_w=SCR_W reproduces the older
    behaviour (the page only, strip left as it was)."""
    exp = bytearray(snapshot)
    pad = struct.pack("<I", U_BG_OSD) * (panel_w - SCR_W) if panel_w > SCR_W else b""
    for y in range(SCR_H):
        packed = struct.pack("<%dI" % SCR_W, *osd_rows[y])
        off = buf_addr - FB_MAP[0] + y * stride
        exp[off:off + len(packed)] = packed
        if pad:
            exp[off + len(packed):off + len(packed) + len(pad)] = pad
    return bytes(exp)


def diff_excluding(a, b, base, ranges):
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            ad = base + i
            if any(lo <= ad < hi for lo, hi in ranges):
                continue
            return (ad, a[i], b[i])
    return None


# --------------------------------------------------------------------------- scenarios
def install_expectations(m, frames, suppressed, log0=None):
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(m.site() == struct.unpack("<I", enc_bw(FUNNEL, STUB_SLOT))[0],
       "the payload wrote exactly the reference B.W at the swap funnel", m.rd(FUNNEL, 4).hex())
    ck(m.rd(STUB_SLOT, STUB_LEN)[:4] == bytes.fromhex("2de90f50"),
       "the 48 B stub is in the loader slot's padding", m.rd(STUB_SLOT, 4).hex())
    hook_val = m.u32(STUB_SLOT + 0x24)
    ck(hook_val & 1 == 1, "stub hook literal is odd (Thumb bit)", hex(hook_val))
    ck(PAYLOAD_BASE <= (hook_val & ~1) < 0x00C40000,
       "stub hook literal points into the payload", hex(hook_val & ~1))
    ck(m.u32(STUB_SLOT + 0x28) == FUNNEL_LIT_ADDR, "stub site literal == 0x0480A544")
    ck(m.u32(STUB_SLOT + 0x2C) == (FUNNEL_CONT | 1), "stub continuation literal == 0x0480A447")


def frame_expectations(m, log, osd_px, hashes, info, label="S1"):
    """front buffer pixel-for-pixel against the independent oracle + the log's own numbers."""
    rows = [[osd_px[y * SCR_W + x] for x in range(SCR_W)] for y in range(SCR_H)]
    exp = expected_fb_patch(m.snap_fb, m.front(), rows)
    d = first_diff(m.fb_after(), exp)
    ck(d is None, f"{label}: 720x480 front buffer == NOVA page pixel by pixel "
                  f"({SCR_W}x{SCR_H} = {SCR_W*SCR_H} px)",
       "" if d is None else f"first diff at 0x{d[0]:X}: got 0x{d[1]:02X} want 0x{d[2]:02X}")
    ck(hexints(log, "h") == hashes, f"{label}: 10 band hashes == oracle",
       f"{['%08X' % h for h in hexints(log, 'h')][:3]}...")
    ck(kv(log, "tw") is not None and int(kv(log, "tw")) == info["text_widths"],
       f"{label}: logged text-width sum == oracle", f"C={kv(log, 'tw')} py={info['text_widths']}")
    ck(kv(log, "ui") == ui_oracle.PAGE_TITLE, f"{label}: page title == {ui_oracle.PAGE_TITLE}")
    ck(kv(log, "rows") == str(len(ui_oracle.ITEMS)) and kv(log, "sel") == "0",
       f"{label}: page descriptor rows/sel", f"{kv(log, 'rows')}/{kv(log, 'sel')}")


def s1_default(payload):
    print("S1: HOOK=1 FRAMES=3 -- arm, paint the real page, suppress x3, release")
    cfg = b"HOOK=1\nFRAMES=3\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\nINTACT=1\nRERENDER=0\n"
    m = Machine(payload, cfg)
    m.entry()
    log0 = m.log()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"when=install verdict=HOOKED" in log0, "install log says verdict=HOOKED", log0[:60].decode("latin-1"))
    ck(kv(log0, "why") == "0x00000000", "install log why=0", str(kv(log0, "why")))
    ck(kv(log0, "composed") == "1", "the page was composed into the frozen frame")
    ck(kv(log0, "front") == "0x%08X" % FB_A, "front buffer is the record's A (0x09DB0800)",
       str(kv(log0, "front")))
    install_expectations(m, 3, 0)
    frame_expectations(m, log0, OSD_PX, HASHES, INFO, "S1")

    idx_before = m.u16(REC + 0x0E)
    for _ in range(3):
        m.wrapper()
    ck(m.error is None, "three suppressed exchanges finished without fault", m.error or "")
    ck(m.egl == 0, "eglSwapBuffers was NOT called while holding", str(m.egl))
    ck(m.submit == 0, "the driver submit was NOT called while holding", str(m.submit))
    ck(m.eglw == 3, "eglWaitClient drained the GPU queue once per suppressed exchange", str(m.eglw))
    ck(m.u16(REC + 0x0E) == idx_before, "the record's front index never changed",
       f"{idx_before} -> {m.u16(REC + 0x0E)}")
    ck(m.log() == log0, "the hook wrote nothing to the card while holding (bounded work)")

    m.submit_ret = 0
    m.wrapper()
    ck(m.error is None, "the release exchange finished without fault", m.error or "")
    ck(m.site() == FUNNEL_ORIG, "the funnel's 4 original bytes are back after the release",
       hex(m.site()))
    ck(m.egl == 1, "the releasing exchange really called eglSwapBuffers", str(m.egl))
    ck(m.submit == 1, "the releasing exchange really called the driver submit", str(m.submit))
    ck(m.u16(REC + 0x0E) == 0, "the record's index holds the submit's answer (0)",
       str(m.u16(REC + 0x0E)))
    log2 = m.log()
    ck(b"when=final verdict=HOOKED-THEN-RELEASED" in log2, "final log says HOOKED-THEN-RELEASED")
    ck(kv(log2, "frames") == "4", "final log frames=4", str(kv(log2, "frames")))
    ck(kv(log2, "suppressed") == "3", "final log suppressed=3", str(kv(log2, "suppressed")))
    ck(kv(log2, "rerenders") == "0", "final log rerenders=0", str(kv(log2, "rerenders")))

    # release = exchange, NOT a copy: the buffer that comes to the screen (front_of(0) = FB_B)
    # is still the firmware's pre-run frame byte for byte, and our frame is still in FB_A.
    after = m.fb_after()
    base_b = FB_B - FB_MAP[0]
    ck(after[base_b:base_b + 0x384000] == m.snap_fb[base_b:base_b + 0x384000],
       "no buf_copy: the firmware frame that comes back is byte-identical to the pre-run back buffer")
    ck(m.u16(REC + 0x0E) == 0 and (m.u32(REC + 0x14) & ~0x10000000) == FB_B,
       "after the release the record scans FB_B (the firmware's own frame)")
    rows = [[OSD_PX[y * SCR_W + x] for x in range(SCR_W)] for y in range(SCR_H)]
    exp = expected_fb_patch(m.snap_fb, FB_A, rows)
    d = first_diff(after, exp)
    ck(d is None, "the release wrote no pixel (our frame stays exactly in FB_A)",
       "" if d is None else hex(d[0]))

    ranges = [(FUNNEL, FUNNEL + 4), (STUB_SLOT, STUB_SLOT + STUB_LEN)]
    d = diff_excluding(m.fw_after(), m.snap_fw, FW_MAP[0], ranges)
    ck(d is None, "no firmware byte outside the site and the stub slot changed",
       "" if d is None else f"0x{d[0]:X}")
    return m


def s2_control(payload):
    print("S2 (negative control): HOOK=0 -- the same exchange MUST go through")
    m = Machine(payload, b"HOOK=0\nSETTLE=0\nPROBE=0\n")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=PROBEONLY" in m.log(), "HOOK=0 => verdict=PROBEONLY", m.log()[:50].decode("latin-1"))
    ck(m.site() == FUNNEL_ORIG, "the funnel is NOT patched in read-only mode", hex(m.site()))
    ck(m.fb_after() == m.snap_fb, "read-only mode writes no framebuffer byte")
    m.submit_ret = 0
    m.wrapper()
    ck(m.egl == 1, "the exchange reached eglSwapBuffers", str(m.egl))
    ck(m.submit == 1, "the driver submit ran", str(m.submit))
    ck(m.u16(REC + 0x0E) == 0, "the index flipped to the submit's answer", str(m.u16(REC + 0x0E)))


def s3_probe(payload):
    print("S3: PROBE=1 HOOK=0 -- read-only: 9 site pairs + 4 plane slots, zero writes")
    m = Machine(payload, b"HOOK=0\nSETTLE=0\nPROBE=1\n", probe_sites=True, probe_plane=True)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(b"verdict=PROBEONLY" in log, "verdict=PROBEONLY")
    lines = [ln for ln in log.decode("latin-1").splitlines() if ln.startswith("P ")]
    ck(len(lines) == len(SITES), "9 probe lines", str(len(lines)))
    ok = 0
    for (name, addr), ln in zip(SITES, lines):
        w0, w1 = struct.unpack("<II", m.rd(addr, 8))
        ok += (ln.strip() == f"P {name}=0x{w0:08X},0x{w1:08X}")
    ck(ok == len(SITES), "every probe word equals what the CPU reads at that site", f"{ok}/{len(SITES)}")
    pl = [ln for ln in log.decode("latin-1").splitlines() if ln.startswith("PL0 ")]
    ck(len(pl) == 1 and "sel=6" in pl[0] and "addr=0x19A2C800" in pl[0],
       "plane slot 0 reports the planted Gfx config", pl[0][:60] if pl else "missing")
    ck(m.fb_after() == m.snap_fb, "probe writes nothing to the framebuffer window")
    ck(m.site() == FUNNEL_ORIG, "probe does not patch the funnel")


def s4_draw0(payload):
    print("S4: DRAW=0 FRAMES=2 -- freeze the firmware's frame, zero pixel writes")
    m = Machine(payload, b"HOOK=1\nFRAMES=2\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=0\n")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in m.log(), "hook armed")
    ck(kv(m.log(), "composed") == "0", "composed=0 (no pixel written)")
    ck(kv(m.log(), "front") == "0x%08X" % FB_A, "front still named in the log")
    ck(m.fb_after() == m.snap_fb, "DRAW=0 writes no framebuffer byte")
    for _ in range(2):
        m.wrapper()
    ck(m.egl == 0 and m.submit == 0 and m.eglw == 2,
       "two exchanges suppressed without EGL/submit", f"egl={m.egl} submit={m.submit} eglw={m.eglw}")
    ck(m.u16(REC + 0x0E) == 1, "the front index is unchanged", str(m.u16(REC + 0x0E)))
    m.submit_ret = 0
    m.wrapper()
    ck(m.site() == FUNNEL_ORIG and m.egl == 1, "release restores the funnel and swaps for real")


def s5_rerender(payload):
    print("S5: RERENDER=2 FRAMES=4 -- a corrupted pixel is re-painted every 2nd suppression")
    cfg = b"HOOK=1\nFRAMES=4\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\nINTACT=0\nRERENDER=2\n"
    m = Machine(payload, cfg)
    m.entry()
    log0 = m.log()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in log0, "hook armed")
    frame_expectations(m, log0, OSD_PX, HASHES, INFO, "S5-install")
    addr = m.corrupt_front()
    ck(m.u32(addr) == 0xEFBEADDE, "a pixel was corrupted after the paint")
    m.wrapper()                                             # 1st suppression: no rerender yet
    ck(kv(m.log(), "suppressed") == "0", "hook does not write the log while holding")
    ck(m.u32(addr) == 0xEFBEADDE, "1st suppression did not re-render", hex(m.u32(addr)))
    m.wrapper()                                             # 2nd suppression: rerender
    rows = [[OSD_PX[y * SCR_W + x] for x in range(SCR_W)] for y in range(SCR_H)]
    exp = expected_fb_patch(m.snap_fb, FB_A, rows)
    ck(m.u32(addr) != 0xEFBEADDE, "2nd suppression re-painted the corrupted pixel", hex(m.u32(addr)))
    ck(first_diff(m.fb_after(), exp) is None, "after RERENDER=2 the frame is pixel-exact again")
    ck(m.egl == 0 and m.submit == 0 and m.eglw == 2, "both exchanges were still suppressed",
       f"egl={m.egl} submit={m.submit} eglw={m.eglw}")
    m.wrapper()                                             # 3rd: no
    m.wrapper()                                             # 4th: rerender
    m.submit_ret = 0
    m.wrapper()                                             # release
    log = m.log()
    ck(kv(log, "rerenders") == "2", "final log rerenders=2 (2nd and 4th suppression)",
       str(kv(log, "rerenders")))
    ck(kv(log, "suppressed") == "4" and kv(log, "frames") == "5", "final suppressed=4 frames=5",
       f"{kv(log, 'suppressed')}/{kv(log, 'frames')}")
    ck(m.site() == FUNNEL_ORIG and m.egl == 1, "release restores the funnel and swaps for real")


def s6_intact(payload):
    print("S6: INTACT=1 FRAMES=9 -- third-party corruption of the frozen frame is DETECTED")
    cfg = b"HOOK=1\nFRAMES=9\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\nINTACT=1\nRERENDER=0\n"
    m = Machine(payload, cfg)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    m.corrupt_front()
    for _ in range(9):
        m.wrapper()
    ck(m.egl == 0 and m.submit == 0, "all nine exchanges were suppressed")
    m.submit_ret = 0
    m.wrapper()
    log = m.log()
    ck(kv(log, "intact") == "0/1", "INTACT sampled the 8th exchange and saw the corruption",
       str(kv(log, "intact")))
    ck(kv(log, "rerenders") == "0", "RERENDER=0 means no repair was attempted")


def s7_passthrough(payload):
    print("S7: armed, but the record stops naming this surface -> pass-through")
    m = Machine(payload, b"HOOK=1\nFRAMES=3\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=0\n")
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in m.log(), "hook armed")
    # the record stops naming the measured buffer pair: the hook must not suppress a frame it
    # cannot name (hookdraw scenario C). The wrapper still passes the record's own surface.
    m.uc.mem_write(REC + 0x10, struct.pack("<II", 0x08000000 | 0x10000000, 0x08400000 | 0x10000000))
    m.submit_ret = 1
    m.wrapper()
    ck(m.error is None, "the call finished without fault", m.error or "")
    ck(m.egl == 1, "an exchange it cannot name is NOT suppressed (eglSwapBuffers ran)", str(m.egl))
    ck(m.submit == 1, "the driver submit ran for that exchange", str(m.submit))
    ck(m.u16(REC + 0x0E) == 1, "the record's index was written by the firmware, not by us")
    ck(kv(m.log(), "suppressed") == "0", "log says suppressed=0", str(kv(m.log(), "suppressed")))
    ck(m.fb_after() == m.snap_fb, "pass-through wrote no framebuffer byte")


def s8_failclosed(payload, name, why, **kw):
    print(f"S8 ({name}): must REFUSE and write nothing")
    cfg = b"HOOK=1\nFRAMES=4\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\n"
    m = Machine(payload, cfg, **kw)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(b"verdict=REFUSE" in log, "verdict=REFUSE", log[:60].decode("latin-1"))
    ck(kv(log, "why") == why, f"why={why}", str(kv(log, "why")))
    ck(m.site() == m.site_expect, "the funnel's bytes are exactly as found (not patched / restored)",
       hex(m.site()))
    ck(m.fb_after() == m.snap_fb, "no framebuffer byte written")
    if "record_broken" not in kw:
        ck(m.rd(STUB_SLOT, STUB_LEN) == bytes([kw.get("slot_fill", 0xFF)]) * STUB_LEN,
           "the stub slot was not written", m.rd(STUB_SLOT, 4).hex())
    return m


def s10_pair_order(payload):
    print("S10: the record names the pair in the OTHER order -- the paint follows the record")
    cfg = b"HOOK=1\nFRAMES=2\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\nINTACT=0\nRERENDER=0\n"
    m = Machine(payload, cfg, pair_swapped=True)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(kv(log, "front") == "0x%08X" % FB_B,
       "front follows the record: 0x09A2C800 (the B address is now A)", str(kv(log, "front")))
    rows = [[OSD_PX[y * SCR_W + x] for x in range(SCR_W)] for y in range(SCR_H)]
    exp = expected_fb_patch(m.snap_fb, FB_B, rows)
    ck(first_diff(m.fb_after(), exp) is None,
       "the page landed in the buffer the RECORD names, not in a baked-in address")
    base_a = FB_A - FB_MAP[0]
    ck(m.fb_after()[base_a:base_a + 0x384000] == m.snap_fb[base_a:base_a + 0x384000],
       "the other measured buffer is untouched (no hard-coded paint target)")
    for _ in range(2):
        m.wrapper()
    ck(m.egl == 0 and m.eglw == 2 and m.u16(REC + 0x0E) == 1,
       "both exchanges suppressed, index unchanged", f"egl={m.egl} eglw={m.eglw}")
    m.submit_ret = 1
    m.wrapper()
    ck(m.site() == FUNNEL_ORIG and m.egl == 1, "release restores the funnel and swaps for real")


def s9_cfg_fallback(payload):
    print("S9: only a:\\HOOKDRAW.CFG on the card -> the fallback config is used")
    cfg = b"HOOK=0\nSETTLE=0\nPROBE=0\n"
    m = Machine(payload, cfg, cfg_name=CFG_ALT)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(kv(m.log(), "cfgfile") == "2", "log cfgfile=2 (a:\\HOOKDRAW.CFG fallback)",
       str(kv(m.log(), "cfgfile")))
    ck(b"verdict=PROBEONLY" in m.log(), "the fallback file's HOOK=0 was honoured")


OSD_PX, HASHES, INFO = [], [], {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NOVAHOLD.BIN"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)

    global OSD_PX, HASHES, INFO
    data = ui_oracle.load_data()
    px, INFO = ui_oracle.render_page(data)
    OSD_PX = ui_oracle.osd_frame(px)
    HASHES = ui_oracle.band_hashes(px)
    print(f"payload {args.bin} ({len(payload)} B)")
    print(f"oracle: {SCR_W}x{SCR_H}, {INFO['text_calls']} text calls, "
          f"{INFO['glyph_draws']} glyph instances, tw={INFO['text_widths']}")
    print(f"oracle band hashes: {['%08X' % h for h in HASHES]}\n")

    t0 = time.time()
    s1_default(payload)
    print()
    s2_control(payload)
    print()
    s3_probe(payload)
    print()
    s4_draw0(payload)
    print()
    s5_rerender(payload)
    print()
    s6_intact(payload)
    print()
    s7_passthrough(payload)
    print()
    s8_failclosed(payload, "one ORIG byte changed", "0x00000021", funnel_patch=0xB5704A41)
    print()
    s8_failclosed(payload, "swap literal drifted", "0x00000021", literal=0x07DF5BFD)
    print()
    s8_failclosed(payload, "stub padding occupied", "0x00000022", slot_fill=0x00)
    print()
    s8_failclosed(payload, "record no longer names the measured pair", "0x00000014",
                  record_broken=True)
    print()
    s8_failclosed(payload, "front buffer is not pixels", "0x00000016", front_blank=True)
    print()
    s9_cfg_fallback(payload)
    print()
    s10_pair_order(payload)

    print(f"\n{CHECKS} checks, {FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
