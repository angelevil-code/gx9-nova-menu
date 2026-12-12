#!/usr/bin/env python3
"""navv30_harness.py -- the ONE unicorn machine every navv30 suite boots.

navv30 = navv28 (LUT pass-through) + CAPLUT (the same table in the photo record); nothing in the machine changed (AWAY is pure payload logic), so
this file is navv26_harness.py with the identity renamed.  It is navv23_harness.GuardMachine
(navv19_harness.GateMachine + the submit guard's REAL-dispatcher
switch, its GXRM planting and its fault injectors) plus the three things navv26's merged flight
needs and none of the parents' machines had together:

  acre_tsk mock (0x03FC2820)      navv22's card-gone watchdog creates a kernel task in entry();
                                  unicorn has no kernel, so the call is answered here (T_CTSK is
                                  recorded verbatim, a fake id is returned).  acre_ret=-1 is the
                                  "the kernel refused" case (the log then says wd=0).
  0x07380000 mapped               the two 3D-LUT image slots (navv13..navv21's hook writes the
                                  sections; navv23/25's machine never needed them mapped because
                                  the guard's rows live in 0x0613xxxx).
  msg_send / msg_recv stubs       navv12's UI task transport (0x0421ACF4 / 0x0421AE16): UIHOOK=1
                                  flights call them from the relay.

Nothing else is added: the guard's injectors (poison / poison_bulk / ctr_write / sabotage) and the
REAL dispatcher switch come straight from navv23_harness, so a navv26 test is written exactly like a
navv23/navv25 one.

usage: imported by test_navv26_*.py / mk_cards_navv26.py / run_inherited.py
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
for _p in ("navv30", "navv26", "navv23", "navv22", "navv19", "novanav"):
    _d = HERE if _p == "navv30" else HERE.parent / _p
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import navv23_harness as G                                 # noqa: E402
import navv19_harness as N                                 # noqa: E402
import test_novanav_keys as T                              # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_PC,   # noqa: E402
                               UC_ARM_REG_SP)

H = T.H
ACRE_TSK = 0x03FC2820           # gx9.h / repo/developer/src/fw.c:609
MSG_SEND = 0x0421ACF4
MSG_RECV = 0x0421AE16
LUT_IMG_BASE = 0x07380000       # both 3D-LUT image slots (LUT_IMG0_BASE/LUT_IMG1_BASE live here)
LUT_IMG_LEN = 0x00040000

# the payload's own windows, repeated here so a test can judge what the flight touched
PAYLOAD_WIN = N.PAYLOAD_WIN


class Machine(G.GuardMachine):
    """navv23's guard machine + acre_tsk + the LUT slots + the UI transport stubs."""

    def __init__(self, payload, cfg, acre_ret=7, lut_slots=True, ui_task=True, **kw):
        self.acre_ret = acre_ret
        self.acre = []
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        if lut_slots:
            try:
                uc.mem_map(LUT_IMG_BASE, LUT_IMG_LEN)
                uc.mem_write(LUT_IMG_BASE, bytes(LUT_IMG_LEN))
            except Exception:                                  # noqa: BLE001 -- already mapped
                pass
        if ui_task:
            from unicorn import UC_HOOK_CODE
            uc.hook_add(UC_HOOK_CODE, self._ret0, begin=MSG_SEND, end=MSG_SEND)
            uc.hook_add(UC_HOOK_CODE, self._retm1, begin=MSG_RECV, end=MSG_RECV)

    # ---- the kernel task-create call ---------------------------------------------------------
    def _on_code(self, uc, address, size, user):
        if (address & ~1) == ACRE_TSK:
            pk = uc.reg_read(UC_ARM_REG_R0)
            try:
                words = struct.unpack("<6I", bytes(uc.mem_read(pk, 24)))
            except Exception:                                  # noqa: BLE001
                words = ()
            self.acre.append({"pk": pk, "words": words})
            uc.reg_write(UC_ARM_REG_R0, self.acre_ret & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        return super()._on_code(uc, address, size, user)

    def _ret0(self, uc, address, size, user):
        uc.reg_write(UC_ARM_REG_R0, 0)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _retm1(self, uc, address, size, user):
        uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))


def boot(payload, cfg, files=None, acre_ret=7, audit=False, **kw) -> Machine:
    """one flight: build the machine, plant the card files, idle the key word, run entry()."""
    m = Machine(payload, cfg, acre_ret=acre_ret, **kw)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def load_syms(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDdRr":
            out[parts[2]] = int(parts[0], 16)
    return out


def call(m, syms, name, *args):
    """call a payload function (statics included) and return r0."""
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, H.STOP_ADDR | 1)
    for i, a in enumerate(list(args)[:4]):
        uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
    try:
        uc.emu_start(syms[name] | 1, H.STOP_ADDR, count=40_000_000)
    except Exception as exc:                                   # noqa: BLE001
        m.error = "%s: %s" % (type(exc).__name__, exc)
    return uc.reg_read(UC_ARM_REG_R0)


def press(m, word):
    T.write_key(m, word)
    m.wrapper()


def release_key(m):
    T.write_key(m, 0)
    m.wrapper()


def tok(m, key):
    return N.logtok(m.logtext(), key)


SITE_LINE = re.compile(r"site=([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8})/([0-9A-Fa-f]{8})$")


def site_report(m):
    out = {}
    for ln in m.logtext().splitlines():
        mm = SITE_LINE.match(ln.strip())
        if mm:
            out[int(mm.group(1), 16)] = (int(mm.group(2), 16), int(mm.group(3), 16))
    return out


def diff_px(a, b):
    n = 0
    for i in range(0, min(len(a), len(b)), 4):
        if a[i:i + 4] != b[i:i + 4]:
            n += 1
    return n


# the site constants a release test needs, straight from the parent harnesses
FUNNEL = N.FUNNEL
FUNNEL_ORIG = N.FUNNEL_ORIG
MUTE2_SITE = N.MUTE2_SITE
UI_SITE = N.UI_SITE
OSDOFF_SITE = N.OSDOFF_SITE
LUT_SITE = N.LUT_SITE
STUB_SLOT = N.STUB_SLOT
LOG_PATH = N.LOG_PATH
CFG_PATH = b"a:\\NOVAHOLD.CFG"

keyed_cfg = T.keyed_cfg
cfgtxt = T.cfgtxt

if __name__ == "__main__":                                     # a smoke test, not a suite
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    a = ap.parse_args()
    m = boot(Path(a.bin).read_bytes(), keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, REAL=0,
                                                 P9REAL=0, P23L1=0, FUSE=0, SAFE=0, IDGATE=0))
    print("verdict", tok(m, "verdict"), "acre", len(m.acre))
    print(m.logtext().splitlines()[0][:110])


# ==================================================================================================
# navv30: CAPLUT -- the photo record.  The machine above is navv28's; the helpers below only add
# what a CAPLUT suite needs: the REAL 03_program.bin mapped at its real base (the firmware's own
# 0x041C7E80 / 0x0403E828 / 0x03FC5D62 / 0x0403F580 have to execute for real, because the whole
# claim is "the firmware itself writes sec[8]=7 from our record"), the near stub page planted as
# 0xFF, and a stop-at-address runner.
# ==================================================================================================
from unicorn import UC_HOOK_CODE                                      # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR,
                               UC_ARM_REG_PC)                          # noqa: E402

PROGRAM_BASE = 0x03E80000
PROGRAM_FILE = ROOT / "out" / "gx9_dec" / "03_program.bin"

LOADER_KEEP_LO = 0x03E9F000
LOADER_KEEP_HI = 0x03E9F220
CAPLUT_SLOT = 0x03E9F120
CAPLUT_SLOT_LEN = 0x100
CAPLUT_STUB_A = CAPLUT_SLOT + 0x00
CAPLUT_STUB_B = CAPLUT_SLOT + 0x40
CAPLUT_STUB_C = CAPLUT_SLOT + 0x80
CAPLUT_SITE_A = 0x04051C82
CAPLUT_SITE_A_ORIG = 0x46684629
CAPLUT_CONT_A = 0x04051C86
CAPLUT_SITE_B = 0x041D0CC4
CAPLUT_SITE_B_ORIG = 0xF9FAF000
CAPLUT_CONT_B = 0x041D0CC8
CAPLUT_APPLY_B = 0x041D10BC
CAPLUT_SITE_C = 0x04052412
CAPLUT_SITE_C_ORIG = 0xFFA4F1B1
CAPLUT_CONT_C = 0x04052416
CAPLUT_NEXT_C = 0x0420435E
CAPLUT_SEC_OFF = 0x14E4
CAPLUT_LUT_IMAGE = 0x0739D888        # LUT_IMG1_BASE, inside the 0x07380000 map
CAPLUT_SCRATCH = 0x05000000          # zero RAM inside FW_MAP: the synthetic record/stack lives here

REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
        UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
        UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR]


class Stop(Exception):
    pass


class CaplutMachine(Machine):
    """navv30's machine + the real program image + the CAPLUT near page."""

    def load_program(self):
        """map the REAL program image, but keep the loader page the machine planted: 0x03E9F000
        is the loader's own slot inside the image's address range (the image reads 0xFF there --
        confirmed against 03_program.bin and every hardware dump), and the payload refuses to
        install unless the slot holds the loader's first word."""
        uc = self.uc
        keep = bytes(uc.mem_read(LOADER_KEEP_LO, LOADER_KEEP_HI - LOADER_KEEP_LO))
        data = PROGRAM_FILE.read_bytes()
        uc.mem_write(PROGRAM_BASE, data)
        uc.mem_write(LOADER_KEEP_LO, keep)
        self.program = data

    def plant_slot(self, fill=0xFF):
        self.uc.mem_write(CAPLUT_SLOT, bytes([fill]) * CAPLUT_SLOT_LEN)

    def rd(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def wr(self, addr, data):
        self.uc.mem_write(addr, bytes(data))

    def regs(self):
        return [self.uc.reg_read(r) for r in REGS]

    def run_to(self, start, stop, max_insn=200000):
        """run from `start` (Thumb, odd ok) and stop the moment PC reaches `stop` (even)."""
        uc = self.uc
        hit = {"pc": None}

        def _stop(u, address, size, user):
            if address & ~1 == stop:
                hit["pc"] = address
                raise Stop()

        h = uc.hook_add(UC_HOOK_CODE, _stop, begin=stop & ~1, end=(stop & ~1) + 1)
        try:
            uc.emu_start(start | 1, 0, count=max_insn)
        except Stop:
            pass
        except Exception as exc:                                       # noqa: BLE001
            self.error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            uc.hook_del(h)                    # a leftover hook would fire for a later run's list
        return hit["pc"]


def boot_caplut(payload, cfg, files=None, acre_ret=7, audit=False, **kw) -> CaplutMachine:
    """boot a flight with the REAL program image in place: the CAPLUT install reads the three site
    words, so the emulator must contain the firmware's own bytes before entry() runs."""
    m = CaplutMachine(payload, cfg, acre_ret=acre_ret, **kw)
    m.load_program()
    m.plant_slot()
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m
