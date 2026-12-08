#!/usr/bin/env python3
"""test_hookdraw_unicorn.py -- run the REAL GX9 payload binary under unicorn against the REAL
firmware bytes of the swap wrapper and the swap funnel, and prove the exchange is suppressed.

Why unicorn and not a host recompile: port/gx9/PAYLOAD-RULES.md rule 1. This runs
out/GX9LDR_DISPHOLD.BIN byte for byte, so a miscompile (rule 2) would be caught, and it executes
the *decrypted firmware bytes* of 0x047F420A (wrapper) and 0x0480A442 (funnel), so the register
contract (r0 = EGLSurface, r1 = int *idxp, r4 = idxp inside the funnel) is the real one.

What it proves, scenario by scenario:

  A  suppress   entry(HOOK=1, FRAMES=3) patches the funnel with the expected B.W, writes the 48 B
                stub into the loader slot's padding, draws NOVA's frame into the front buffer,
                then three wrapper calls are swallowed: eglSwapBuffers 0x, driver submit 0x,
                eglWaitClient 3x, the record's index unchanged, every one of the 720x480 pixels
                equal to NOVA's g_present word, the back buffer and the guard area untouched.
                The 4th call releases: the funnel's original bytes are back, eglSwapBuffers and
                the submit run once, and the record's index becomes the submit's answer.
  B  control    the same wrapper call with HOOK=0 (gate off) MUST exchange: eglSwapBuffers 1x.
                This is the negative control: if the gate were stuck on, B fails.
  C  pairing    the wrapper call after the hook is armed but with a foreign surface handle is a
                pass-through (no suppression) -- the hook never suppresses a frame it cannot name.
  D  fail-closed four corruptions (funnel bytes / literal / stub padding / record buffer pair)
                must each give verdict=REFUSE with zero writes to the framebuffer, zero writes to
                the stub slot and the site left exactly as found.

usage: python port/gx9/hookdraw/test_hookdraw_unicorn.py [--bin out/GX9LDR_DISPHOLD.BIN] [-v]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_SP)

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00C3F000
STOP_ADDR = 0x00BF0000

PAYLOAD_MAP = (0x00A00000, 0x00240000)
FW_MAP = (0x03E00000, 0x02000000)          # program + postboot1 head: wrapper, funnel, slots
PLANE_MAP = (0x05F00000, 0x00100000)
DISP_MAP = (0x07D00000, 0x00300000)      # display state 0x07DF5BE8 + SCR_LCD 0x07F98248
FB_MAP = (0x09A00000, 0x00800000)          # contains 0x09A2C800 and 0x09DB0800

# --- the firmware bytes we execute (real, from out/gx9_dec/05_postboot1.bin) ---
PB1_FILE = ROOT / "out" / "gx9_dec" / "05_postboot1.bin"
PB1_BASE = 0x047F0000
WRAPPER, WRAPPER_LEN = 0x047F420A, 0x1A
FUNNEL, FUNNEL_LEN = 0x0480A442, 0x1E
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
FB_A, FB_B = 0x09DB0800, 0x09A2C800
PLANE_TAB, PLANE_SLOT = 0x05F8D890, 0x44

# --- geometry (must equal hookdraw.c / gfx.c) ---
SCR_W, SCR_H, BAND_H = 720, 480, 48
BANDS = SCR_H // BAND_H
CELL = 24
C_BG, C_DARK, C_LIGHT = 0xFF000000, 0xFF202020, 0xFFE6E6E6
C_MAGENTA, C_CYAN = 0xFFFF00FF, 0xFF00FFFF

CFG_PATH = b"a:\\\\HOOKDRAW.CFG"
LOG_PATH = b"a:\\\\HOOKDRAW.LOG"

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
def expected_frame(pattern: int = 0):
    f = [[C_BG] * SCR_W for _ in range(SCR_H)]
    if pattern == 1:
        return [[C_MAGENTA] * SCR_W for _ in range(SCR_H)]
    for y in range(0, SCR_H, CELL):
        cy = y // CELL
        for x in range(0, SCR_W, CELL):
            cx = x // CELL
            c = C_LIGHT if ((cx + cy) & 1) else C_DARK
            for yy in range(y, min(y + CELL, SCR_H)):
                f[yy][x:x + CELL] = [c] * min(CELL, SCR_W - x)
    for (x0, y0, w, h, c) in ((24, 24, 240, 120, C_MAGENTA), (456, 336, 240, 120, C_CYAN)):
        for yy in range(y0, y0 + h):
            f[yy][x0:x0 + w] = [c] * w
    return f


def osd_word(c: int) -> int:
    return ((c << 8) | 0xFF) & 0xFFFFFFFF


# --------------------------------------------------------------------------- B.W reference
def enc_bw(at: int, to: int):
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


# --------------------------------------------------------------------------- machine
class Machine:
    def __init__(self, payload: bytes, cfg: bytes | None, pattern: int = 0, fb_mode: str = "ui",
                 record=None, table=None, funnel_patch: int = 0, literal: int | None = None,
                 slot_fill: int = 0xFF, record_broken: bool = False, surface_override=None):
        self.pattern = pattern
        self.files = {}
        self.handles = {}
        self.clock = 0
        self.egl = 0
        self.submit = 0
        self.eglw = 0
        self.submit_ret = 0
        self.wh = []
        self.calls = []
        self.error = None
        self.surface_override = surface_override
        self.record_broken = record_broken

        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for base, size in (PAYLOAD_MAP, FW_MAP, PLANE_MAP, DISP_MAP, FB_MAP):
            uc.mem_map(base, size)
        self.uc = uc
        uc.mem_write(PAYLOAD_BASE, payload)

        # real firmware bytes: the wrapper and the funnel
        pb1 = PB1_FILE.read_bytes()
        self.pb1 = pb1
        uc.mem_write(WRAPPER, pb1[WRAPPER - PB1_BASE: WRAPPER - PB1_BASE + WRAPPER_LEN])
        uc.mem_write(FUNNEL - 8, pb1[FUNNEL - 8 - PB1_BASE: FUNNEL - 8 - PB1_BASE + FUNNEL_LEN + 8])
        # the literal the funnel's displaced `ldr r2,[pc,#0x100]` reads, and the display state behind it
        uc.mem_write(FUNNEL + 0x102, struct.pack("<I", 0x07DF5BFC))
        uc.mem_write(0x07DF5BE8, struct.pack("<III", 0, 1, 0))
        self.site_expect = FUNNEL_ORIG
        if funnel_patch:                                       # scenario D3: the site drifted
            uc.mem_write(FUNNEL, struct.pack("<I", funnel_patch))
            self.site_expect = funnel_patch
        if literal is not None:                                # scenario D1: the literal drifted
            uc.mem_write(FUNNEL + 0x102, struct.pack("<I", literal))

        # the loader-hook slot: first 8 bytes of our own stub + 0xFF padding in the 104 B window
        uc.mem_write(LOADER_SLOT, struct.pack("<III", LOADER_W0, 0x4E224C21, 0x300168E0))
        uc.mem_write(STUB_SLOT, bytes([slot_fill]) * 104)

        # framebuffer + guard
        uc.mem_write(FB_MAP[0], b"\xa5\x5a\xa5\x5a" * (FB_MAP[1] // 4))
        n = 0x384000 // 4
        if fb_mode == "ui":
            words = [((((i * 37) & 0x7F) << 24) | (((i * 11) & 0x7F) << 16) |
                      (((i * 3) & 0x7F) << 8) | 0xFF) for i in range(n)]
            buf = struct.pack("<%dI" % n, *words)
            uc.mem_write(FB_A, buf)
            uc.mem_write(FB_B, buf)

        # surface record (reports/surface-hunt.md 2.1); idx = 1 -> front = +0x10 = FB_A
        r = record or {"w": 1280, "h": 720, "stride": 5120, "idx": 1,
                       "a": FB_A | 0x10000000, "b": FB_B | 0x10000000, "surf": 0x0977A200}
        uc.mem_write(SCR_REC, struct.pack("<I", REC))
        a, b = r["a"], r["b"]
        if record_broken:
            a, b = 0x08000000 | 0x10000000, 0x08400000 | 0x10000000
        uc.mem_write(REC + 0x04, struct.pack("<I", r["surf"]))
        uc.mem_write(REC + 0x08, struct.pack("<HHHH", r["w"], r["h"], r["stride"], r["idx"]))
        uc.mem_write(REC + 0x10, struct.pack("<II", a, b))

        if table is not None:
            for off, val in table.items():
                uc.mem_write(PLANE_TAB + off, struct.pack("<I", val))

        if cfg is not None:
            self.files[CFG_PATH] = bytearray(cfg)

        self.snap_fw = bytes(uc.mem_read(FW_MAP[0], FW_MAP[1]))
        self.snap_fb = bytes(uc.mem_read(FB_MAP[0], FB_MAP[1]))
        uc.hook_add(UC_HOOK_CODE, self._on_code)

    # ------------------------------------------------------------------ hooks
    def _on_code(self, uc, address, size, user):
        if (address & ~1) == STOP_ADDR:
            raise StopIteration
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
    def _go(self, start, r0=0, max_steps=400_000_000):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
        uc.reg_write(UC_ARM_REG_R0, r0)
        try:
            uc.emu_start(start, STOP_ADDR, count=max_steps)
        except StopIteration:
            pass
        except Exception as exc:                                # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"

    def entry(self, max_steps=400_000_000):
        self._go(ENTRY | 1, 0x03E9F100, max_steps)

    def wrapper(self, scr=SCR_LCD, max_steps=400_000_000):
        self._go(WRAPPER | 1, scr, max_steps)

    # ------------------------------------------------------------------ inspection
    def log(self) -> bytes:
        return bytes(self.files.get(LOG_PATH, b""))

    def rd(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def u32(self, addr):
        return struct.unpack("<I", self.rd(addr, 4))[0]

    def u16(self, addr):
        return struct.unpack("<H", self.rd(addr, 2))[0]

    def site(self):
        return self.u32(FUNNEL)

    def pixels_written(self):
        a = bytes(self.uc.mem_read(FB_MAP[0], FB_MAP[1]))
        return sum(1 for x, y in zip(a, self.snap_fb) if x != y)

    def fb_after(self):
        return bytes(self.uc.mem_read(FB_MAP[0], FB_MAP[1]))

    def fw_after(self):
        return bytes(self.uc.mem_read(FW_MAP[0], FW_MAP[1]))


def kv(log: bytes, key: str):
    for line in log.decode("latin-1").splitlines():
        for tok in line.replace("\n", " ").split():
            if tok.startswith(key + "="):
                return tok[len(key) + 1:]
    return None


def first_diff(a: bytes, b: bytes, base: int):
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return (base + i, a[i], b[i])
    return None


def diff_excluding(a: bytes, b: bytes, base: int, ranges):
    """first differing byte outside the given (lo,hi) absolute ranges"""
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            ad = base + i
            if any(lo <= ad < hi for lo, hi in ranges):
                continue
            return (ad, a[i], b[i])
    return None


# words the payload legitimately writes into the framebuffer: 720x480 of FB_A (front, idx==1)
def expected_fb_patch(snapshot: bytes, base_addr: int, rows, stride, pattern=0):
    exp = bytearray(snapshot)
    for y in range(SCR_H):
        packed = struct.pack("<%dI" % SCR_W, *rows[y])
        off = base_addr - FB_MAP[0] + y * stride
        exp[off:off + len(packed)] = packed
    return bytes(exp)


# --------------------------------------------------------------------------- scenarios
def scenario_A(bin_bytes, frame, stride=5120, frames=3):
    print(f"scenario A: hook armed, {frames} exchanges suppressed, then release")
    cfg = b"HOOK=1\nFRAMES=%d\nHOLD=0\nSETTLE=0\nPROBE=0\n" % frames
    m = Machine(bin_bytes, cfg)
    m.entry()
    log0 = m.log()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in log0, "install log says verdict=HOOKED", log0[:40].decode("latin-1"))
    ck(kv(log0, "why") == "0x00000000", "install log why=0", str(kv(log0, "why")))

    bw = enc_bw(FUNNEL, STUB_SLOT)
    ck(m.site() == struct.unpack("<I", bw)[0],
       "the payload wrote exactly the reference B.W at the swap funnel", m.rd(FUNNEL, 4).hex())
    ck(m.rd(STUB_SLOT, STUB_LEN)[:4] == bytes.fromhex("2de90f50"),
       "the 48 B stub is in the loader slot's padding", m.rd(STUB_SLOT, 4).hex())
    hook_val = m.u32(STUB_SLOT + 0x24)
    ck(hook_val & 1 == 1, "stub hook literal is odd (Thumb bit)", hex(hook_val))
    syms_ok = 0x00A13800 <= (hook_val & ~1) < 0x00A14000
    ck(syms_ok, "stub hook literal points into the payload's hook_swap", hex(hook_val & ~1))
    ck(m.u32(STUB_SLOT + 0x28) == FUNNEL + 0x102, "stub site literal == 0x0480A544")
    ck(m.u32(STUB_SLOT + 0x2C) == (FUNNEL + 4) | 1, "stub continuation literal == 0x0480A447")

    # --- the frozen frame is NOVA's ---
    exp_rows = [[osd_word(c) for c in row] for row in frame]
    exp_fb = expected_fb_patch(m.snap_fb, FB_A, exp_rows, stride)
    d = first_diff(m.fb_after(), exp_fb, FB_MAP[0])
    ck(d is None, "720x480 pixels of the FRONT buffer == NOVA's g_present output",
       "" if d is None else f"first diff at 0x{d[0]:X}: got 0x{d[1]:02X} want 0x{d[2]:02X}")
    # the back buffer and the guard area must be untouched
    d = diff_excluding(m.fb_after(), m.snap_fb, FB_MAP[0], [(FB_A, FB_A + 480 * stride)])
    ck(d is None, "back buffer + guard area untouched", "" if d is None else hex(d[0]))

    idx_before = m.u16(REC + 0x0E)
    # --- three suppressed exchanges ---
    for i in range(frames):
        m.wrapper()
    ck(m.error is None, "three suppressed exchanges finished without fault", m.error or "")
    ck(m.egl == 0, "eglSwapBuffers was NOT called while suppressed", str(m.egl))
    ck(m.submit == 0, "the driver submit was NOT called while suppressed", str(m.submit))
    ck(m.eglw == frames, "eglWaitClient drained the GPU queue once per suppressed exchange", str(m.eglw))
    ck(m.u16(REC + 0x0E) == idx_before, "the record's front index never changed (nothing to flicker)",
       f"{idx_before} -> {m.u16(REC + 0x0E)}")
    log1 = m.log()
    ck(log1 == log0, "the hook wrote nothing to the card while holding (bounded work)")
    ck(kv(log1, "suppressed") == "0", "the install snapshot still says suppressed=0", str(kv(log1, "suppressed")))

    # --- the 4th exchange releases ---
    m.submit_ret = 0                                     # the driver answers "index 0"
    m.wrapper()
    ck(m.error is None, "the release exchange finished without fault", m.error or "")
    ck(m.site() == FUNNEL_ORIG, "the funnel's original 4 bytes are back after the release",
       hex(m.site()))
    ck(m.egl == 1, "the releasing exchange really called eglSwapBuffers", str(m.egl))
    ck(m.submit == 1, "the releasing exchange really called the driver submit", str(m.submit))
    ck(m.u16(REC + 0x0E) == 0, "the record's index now holds the submit's answer (0)",
       str(m.u16(REC + 0x0E)))
    log2 = m.log()
    ck(b"verdict=HOOKED-THEN-RELEASED" in log2, "final log says HOOKED-THEN-RELEASED")
    ck(kv(log2, "frames") == str(frames + 1), f"final log frames={frames + 1}", str(kv(log2, "frames")))
    ck(kv(log2, "suppressed") == str(frames), f"final log suppressed={frames}", str(kv(log2, "suppressed")))

    # --- nothing else was touched ---
    ranges = [(FUNNEL, FUNNEL + 4), (STUB_SLOT, STUB_SLOT + STUB_LEN)]
    d = diff_excluding(m.fw_after(), m.snap_fw, FW_MAP[0], ranges)
    ck(d is None, "no firmware byte outside the site and the stub slot changed",
       "" if d is None else f"0x{d[0]:X}")
    return m


def scenario_B(bin_bytes, frame):
    print("scenario B (negative control): HOOK=0 -- the same exchange MUST go through")
    cfg = b"HOOK=0\nSETTLE=0\nPROBE=0\n"
    m = Machine(bin_bytes, cfg)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=PROBEONLY" in m.log(), "HOOK=0 => verdict=PROBEONLY", m.log()[:40].decode("latin-1"))
    ck(m.site() == FUNNEL_ORIG, "the funnel is NOT patched in read-only mode", hex(m.site()))
    d = first_diff(m.fb_after(), m.snap_fb, FB_MAP[0])
    ck(d is None, "read-only mode writes no framebuffer byte", "" if d is None else hex(d[0]))
    m.submit_ret = 0
    m.wrapper()
    ck(m.egl == 1, "the exchange reached eglSwapBuffers (control passes only because the gate is off)",
       str(m.egl))
    ck(m.u16(REC + 0x0E) == 0, "the index flipped to the submit's answer", str(m.u16(REC + 0x0E)))
    return m


def scenario_C(bin_bytes):
    print("scenario C: armed, but the record stops naming the measured pair -> pass-through")
    cfg = b"HOOK=1\nFRAMES=2\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=0\n"
    m = Machine(bin_bytes, cfg)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(b"verdict=HOOKED" in m.log(), "hook armed", m.log()[:44].decode("latin-1"))
    ck(m.site() == struct.unpack("<I", enc_bw(FUNNEL, STUB_SLOT))[0],
       "the funnel is patched while armed", hex(m.site()))
    # the record now names a buffer pair that is not the measured one: the hook must not
    # suppress an exchange it cannot name (fail-closed on the *frame*, not on the mechanism)
    m.uc.mem_write(REC + 0x10, struct.pack("<II", 0x08000000 | 0x10000000, 0x08400000 | 0x10000000))
    m.submit_ret = 1
    m.wrapper()
    ck(m.error is None, "the call finished without fault", m.error or "")
    ck(m.egl == 1, "an exchange it cannot name is NOT suppressed (eglSwapBuffers ran)", str(m.egl))
    ck(m.submit == 1, "the driver submit ran for that exchange", str(m.submit))
    ck(m.u16(REC + 0x0E) == 1, "the record's index was written by the firmware, not by us",
       str(m.u16(REC + 0x0E)))
    log = m.log()
    ck(kv(log, "suppressed") == "0", "log says suppressed=0", str(kv(log, "suppressed")))
    ck(m.pixels_written() == 0, "the hook wrote no framebuffer byte", str(m.pixels_written()))
    return m


def scenario_D(name, bin_bytes, expect_why, **kw):
    print(f"scenario D ({name}): must REFUSE and write nothing")
    cfg = b"HOOK=1\nFRAMES=4\nHOLD=0\nSETTLE=0\nPROBE=0\n"
    m = Machine(bin_bytes, cfg, **kw)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(b"verdict=REFUSE" in log, "verdict=REFUSE", log[:44].decode("latin-1"))
    ck(kv(log, "why") == expect_why, f"why={expect_why}", str(kv(log, "why")))
    ck(m.site() == m.site_expect, "the site was not patched", hex(m.site()))
    fill = kw.get("slot_fill", 0xFF)
    ck(m.rd(STUB_SLOT, STUB_LEN) == bytes([fill]) * STUB_LEN, "the stub slot was not written",
       m.rd(STUB_SLOT, 4).hex())
    d = first_diff(m.fb_after(), m.snap_fb, FB_MAP[0])
    ck(d is None, "no framebuffer byte written", "" if d is None else hex(d[0]))
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_DISPHOLD.BIN"))
    args = ap.parse_args()
    bin_bytes = Path(args.bin).read_bytes()
    if bin_bytes[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    frame = expected_frame(0)
    print(f"payload {args.bin} ({len(bin_bytes)} B); oracle 720x480, {BANDS} bands\n")

    scenario_A(bin_bytes, frame)
    print()
    scenario_B(bin_bytes, frame)
    print()
    scenario_C(bin_bytes)
    print()
    scenario_D("funnel bytes drifted", bin_bytes, "0x00000021", funnel_patch=0xB5704A41)
    print()
    scenario_D("swap literal drifted", bin_bytes, "0x00000021", literal=0x07DF5BFD)
    print()
    scenario_D("stub padding occupied", bin_bytes, "0x00000022", slot_fill=0x00)
    print()
    scenario_D("record names an unmeasured pair", bin_bytes, "0x00000014", record_broken=True)

    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
