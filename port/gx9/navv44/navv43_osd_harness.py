#!/usr/bin/env python3
"""navv43_osd_harness.py -- the ONE machine the navv40 overlay suite boots.

WHY A SECOND MACHINE
  navv38's defect 1 ("the AF frame floats on the menu") is fixed on the CAMERA's OSD planes, and the
  only honest way to test that offline is to run the REAL visibility builder (0x0406C2B2) -> the
  REAL applier (0x0407F9AA, patched with our B.W) -> our 28-byte trampoline -> our filter, against
  the REAL display shadow block (0x05EE5DE4) taken from a hardware dump.  navv43_harness.Machine maps
  the pieces the swap hook and the LUT need; it does not map the shadow block, and its firmware
  window is zero-filled except for the planted stubs, so executing the applier there would run zeros.

  This subclass adds exactly what the overlay path needs and nothing else:
    * the program segment 0x03E80000.. (out/gx9_dec/03_program.bin) so the builder and the applier
      are the firmware's own instructions,
    * the loader slot 0x03E9F000.. (out/loader_gx9.bin) so the 28-byte trampoline has its home,
    * the display shadow block + the mask cache (the GXRM dump A1-liveview.BIN),
    * the two panel probes the applier calls (the same two out/osdplane stubs),
    * the NEON memset 0x041B4CB8 the applier's clear path uses.
  It is navv4's OsdMachine (port/gx9/navv4/test_navv4_osdoff.py) re-parented onto navv38's machine,
  because that class is the one the OSDOFF contract was measured with (7/7 in unicorn).

usage: imported by test_navv43_merge.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import navv43_harness as H                                   # noqa: E402
from unicorn import UC_HOOK_CODE                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP)

PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
PROG_BASE = 0x03E80000
PROG_LEN = 0x00980000
LOADER = ROOT / "out" / "loader_gx9.bin"
LD_SLOT = 0x03E9F000
RAMDUMP = ROOT / "out" / "ramdump" / "A1-liveview.BIN"

BZERO = 0x041B4CB8
PROBE_A = 0x0405F2E6
PROBE_B = 0x0405F2CC

# the addresses the OSDOFF contract is written in (osd_off.h / osd_off.c)
APPLIER = 0x0407F9AA
APPLIER_ORIG = bytes.fromhex("10b5ceb0")
APPLIER_ORIG_W = 0xB0CEB510
STUBV = 0x03E9F0C8
STUBV_LEN = 28
STUBV_HOOK = 0x18
BLOCK = 0x05EE5DE4
BLOCK_SZ = 0x400
REG_UI, REG_UISRC, REG_OSD0, REG_OSD1 = 0x190, 0x120, 0x1CC, 0x20C
RET_MAGIC = 0x0000F00C


def load_gxrm_block(fn, addr, n) -> bytes:
    """the block a GXRM dump carries for [addr, addr+n) -- the same reader out/osdplane uses."""
    data = Path(fn).read_bytes()
    if data[:4] != b"GXRM":
        raise SystemExit("not a GXRM dump: %s" % fn)
    # GXRM v1: 16-byte header = 'GXRM' | version u32 | block count u32 | crc u32
    off, out = 16, bytearray(n)
    for _ in range(struct.unpack_from("<I", data, 8)[0]):
        a, ln = struct.unpack_from("<II", data, off)
        off += 8
        blob = data[off:off + ln]
        off += ln
        lo = max(a, addr)
        hi = min(a + ln, addr + n)
        if lo < hi:
            out[lo - addr:hi - addr] = blob[lo - a:hi - a]
    return bytes(out)


class OsdMachine(H.Machine):
    """navv38's machine + the real firmware bytes the camera's OSD planes are switched through."""

    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        # 0x00000000.. (lock 0x13 words live at 0x00060000; the osdplane Emu maps the same page list)
        for base, size in ((0x00000000, 0x00100000), (0x10000000, 0x00001000)):
            try:
                uc.mem_map(base, size)
                uc.mem_write(base, bytes(size))
            except Exception:                              # noqa: BLE001 -- already mapped
                pass
        try:
            uc.mem_map(0x05E00000, 0x00100000)
            uc.mem_write(0x05E00000, bytes(0x100000))
        except Exception:                                  # noqa: BLE001
            pass
        # the mask cache / UI mode / display block page from the hardware dump
        uc.mem_write(0x05EB0000, load_gxrm_block(str(RAMDUMP), 0x05EB0000, 0x00050000))
        uc.mem_write(BLOCK, load_gxrm_block(str(RAMDUMP), BLOCK, BLOCK_SZ))
        # the real program segment: the builder, the applier and the leaf are firmware instructions
        prog = PROG.read_bytes()
        for off in range(0, len(prog), 0x00100000):
            chunk = prog[off:off + 0x00100000]
            try:
                uc.mem_write(PROG_BASE + off, chunk)
            except Exception as exc:                        # noqa: BLE001
                raise SystemExit("planting the program segment failed at 0x%08X: %s"
                                 % (PROG_BASE + off, exc))
        uc.mem_write(LD_SLOT, LOADER.read_bytes())
        # the program segment carries the camera's OWN task-table pointer at 0x03FC28E8; the acre_tsk
        # mock writes its fake TCB into whatever that word points at, so it must be re-planted AFTER
        # the firmware bytes land (the harness planted it before them and the write above undid it).
        uc.mem_write(H.TASK_TBL_PTR, struct.pack("<I", H.FAKE_TBL))
        # the two probes are outside the logic under test (the same stubs out/osdplane uses)
        uc.mem_write(PROBE_A, b"\x01\x20\x70\x47")         # movs r0,#1; bx lr
        uc.mem_write(PROBE_B, b"\x00\x20\x70\x47")         # movs r0,#0; bx lr
        # the NEON memset the applier's clear path calls: emulate the zeroing and return
        uc.hook_add(UC_HOOK_CODE, self._osd_code, begin=BZERO, end=BZERO)

    def _osd_code(self, uc, address, size, user):
        if address == BZERO:
            r0, r1 = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
            if r1:
                uc.mem_write(r0, bytes(r1))
            uc.reg_write(UC_ARM_REG_R0, r0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        return

    def call_addr(self, addr, args=()):
        """call a firmware address under unicorn and return r0 (the osdplane RET_MAGIC trick)."""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP - 0x2000)
        uc.reg_write(UC_ARM_REG_LR, RET_MAGIC | 1)
        for i, a in enumerate(list(args)[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
        uc.emu_start(addr | 1, RET_MAGIC, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_R0)


def shadow(m, out=0) -> bytes:
    return bytes(m.uc.mem_read(BLOCK + out * 0x400, BLOCK_SZ))


def block_word(m, off, out=0) -> int:
    return struct.unpack("<I", bytes(m.uc.mem_read(BLOCK + out * 0x400 + off, 4)))[0]


def boot(payload, cfg, files=None, key=0):
    m = OsdMachine(payload, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    H.T.write_key(m, key)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m
