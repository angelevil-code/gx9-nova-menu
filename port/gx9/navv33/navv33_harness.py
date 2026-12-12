#!/usr/bin/env python3
"""navv33_harness.py -- the ONE unicorn machine every navv33 suite boots.

navv33 = navv32 + navv31's AWAY detector rebuild (press edge, bit test, beacon) + the Looks
page's section-driven rows.  Both features are pure payload logic, so the machine is navv32's
navv26_harness.py with the identity renamed.  It is navv23_harness.GuardMachine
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

usage: imported by test_navv33_*.py / mk_cards_navv33.py / run_inherited.py
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
for _p in ("navv33", "navv26", "navv23", "navv22", "navv19", "novanav"):
    _d = HERE if _p == "navv33" else HERE.parent / _p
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
