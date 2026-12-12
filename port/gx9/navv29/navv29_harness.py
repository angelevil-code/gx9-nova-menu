#!/usr/bin/env python3
"""navv29_harness.py -- navv26's unicorn machine + what the navv29 instrument needs.

navv26_harness.Machine answers acre_tsk (the watchdog), maps the two 3D-LUT image slots at
0x07380000 and stubs the UI transport.  navv29 adds exactly two things:

  0x074F0000 mapped        the kind-8 image pool (NI_POOL8_BASE = 0x074F0438) the snapshot reads.
  0x05EEE9FC               the 729-node staging buffer is already inside the V4 machine's
                           0x05E00000 window; nothing to add.
  run_site / regs / writes the synthetic-call helpers the read-only proof uses: run the REAL
                           firmware prologue with or without the patch, stop at the continuation and
                           compare every register, SP, LR and the memory around them.

Everything else (card files, key word, frame, store audit, the real program segment, the loader
slot page that holds the trampolines) comes from the parents unchanged.

usage: imported by test_navv29_equiv.py / test_navv29_instr.py / mk_cards_navv29.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv26_harness as H26                              # noqa: E402
import test_novanav_keys as T                              # noqa: E402
from unicorn import (UC_HOOK_CODE, UC_HOOK_MEM_WRITE)      # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,   # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

H = H26.H
POOL8_BASE = 0x074F0000
POOL8_LEN = 0x00004000   # one whole 0x210C slot + signature

# the three probe sites and their continuations (mirrors nav_instr.h; the static check re-derives
# them from the firmware image, this is only the test's copy)
SITE = (0x0403E990, 0x04046828, 0x040466C4)
CONT = (0x0403E994, 0x0404682C, 0x040466C8)
ORIG = (0xB088B510, 0x43F0E92D, 0x68028881)
STUB = (0x03E9F0C8, 0x03E9F0D0, 0x03E9F0D8)
STUB_W0 = 0xF000F8DF

# where the synthetic test layout lives: inside the LUT/DRAM window the machine already maps
SEC = 0x073A0000            # a fake section (apply r0 = image+0x14E4, so +0xB70..+0xB78 must exist)
DESC = 0x073A1000           # a fake committer descriptor (upload/bank r0)
STACK = 0x073B0000          # the synthetic stack top (grows down)

REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
        UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
        UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
REGNAMES = ("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12",
            "sp", "lr")


class Machine(H26.Machine):
    """navv26's machine + the kind-8 pool page."""

    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        try:
            self.uc.mem_map(POOL8_BASE, POOL8_LEN)
        except Exception:                                  # noqa: BLE001 -- already mapped
            pass
        self.uc.mem_write(POOL8_BASE, bytes(POOL8_LEN))

    # ---- raw access ---------------------------------------------------------------------------
    def rd(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def w32(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value & 0xFFFFFFFF))

    def w16(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<H", value & 0xFFFF))

    def w8(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<B", value & 0xFF))

    def r32(self, addr):
        return struct.unpack("<I", self.rd(addr, 4))[0]

    # ---- the synthetic invocation ------------------------------------------------------------
    def plant_section(self, unit=0xFFFFFFFF, flags=0x07, value=0x0000, mode=0x07, serial=0x12345678):
        """fill SEC the way a developed image would look (unit is 0 or 1 on the real camera)."""
        if unit == 0xFFFFFFFF:
            unit = 0
        self.uc.mem_write(SEC, bytes(0xC20))
        self.w32(SEC + 0x000, unit)
        self.w8(SEC + 0x004, flags)
        self.w16(SEC + 0x006, value)
        self.w32(SEC + 0x008, mode)
        self.w32(SEC + 0xB70, serial)
        self.w32(SEC + 0xB74, 0x4C335800 | (serial & 0xFF))

    def plant_desc(self, unit=0, value=0):
        self.uc.mem_write(DESC, bytes(0x40))
        self.w32(DESC, unit)
        self.w16(DESC + 4, value)

    def run_to_cont(self, which, sp=STACK, lr=0x0403F322, extra=None, count=200000):
        """run the REAL firmware at the site until the continuation, return (regs, sp, lr, hit)."""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, lr)
        for reg, val in (extra or {}).items():
            uc.reg_write(reg, val)
        cont = CONT[which]
        hit = []

        def stop(uc_, address, size, user):
            hit.append(address)
            uc_.emu_stop()

        h = uc.hook_add(UC_HOOK_CODE, stop, begin=cont, end=cont)
        err = None
        try:
            uc.emu_start(SITE[which] | 1, 0, count=count)
        except Exception as exc:                            # noqa: BLE001
            err = "%s: %s" % (type(exc).__name__, exc)
        finally:
            uc.hook_del(h)
        regs = tuple(uc.reg_read(r) for r in REGS)
        return regs, err, hit

    def run_to_cont_lut(self, start, cont, lr, extra=None, count=400000):
        """run a patched LUT site until the post-apply continuation (composition test)."""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, lr)
        for reg, val in (extra or {}).items():
            uc.reg_write(reg, val)
        hit = []

        def stop(uc_, address, size, user):
            hit.append(address)
            uc_.emu_stop()

        h = uc.hook_add(UC_HOOK_CODE, stop, begin=cont, end=cont)
        err = None
        try:
            uc.emu_start(start | 1, 0, count=count)
        except Exception as exc:                            # noqa: BLE001
            err = "%s: %s" % (type(exc).__name__, exc)
        finally:
            uc.hook_del(h)
        regs = tuple(uc.reg_read(r) for r in REGS)
        return regs, err, hit

    def watch_writes(self, ranges):
        """every memory write in `ranges` while the context is active -> [(addr,size,pc)]."""
        got = []

        def on_write(uc, access, address, size, value, user):
            got.append((address, size, uc.reg_read(UC_ARM_REG_PC)))

        hs = [self.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=lo, end=hi - 1)
              for lo, hi in ranges]
        return got, hs

    def unwatch(self, hs):
        for h in hs or ():
            try:
                self.uc.hook_del(h)
            except Exception:                               # noqa: BLE001
                pass


def boot(payload, cfg, files=None, plant=None, **kw) -> Machine:
    """one flight.  `plant` is {address: bytes} written into RAM BEFORE entry() -- the tests use it
    to leave a previous flight's probe words (or a foreign trampoline) behind."""
    m = Machine(payload, cfg, **kw)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    for addr, data in (plant or {}).items():
        m.uc.mem_write(addr, bytes(data))
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def call(m, syms, name, *args):
    return H26.call(m, syms, name, *args)


def sym_addr(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDdRr":
            out[parts[2]] = int(parts[0], 16)
    return out


if __name__ == "__main__":                                  # a smoke test, not a suite
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    m = boot(blob, T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, REAL=0, P9REAL=0, P23L1=0,
                               FUSE=0, SAFE=0, IDGATE=0, LUTINSTR=1))
    print("verdict", H26.tok(m, "verdict"), "instr", H26.tok(m, "instr"),
          "instrst", H26.tok(m, "instrst"))
    print("site", hex(m.r32(SITE[0])), "stub", hex(m.r32(STUB[0])), hex(m.r32(STUB[0] + 4)))
    print("log", bytes(m.files.get(b"a:\\NAVINSTR.LOG", b""))[:80])
