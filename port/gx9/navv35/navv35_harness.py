#!/usr/bin/env python3
"""navv35_harness.py -- the ONE unicorn machine every navv35 suite boots.

navv35 = navv31 + the three LUT boot fixes.  The machine is navv31_harness.py's plus ONE page:

  0x06359000 (0x1000) mapped        navv35's lut3d_init() reads the firmware's per-unit
                                    "already uploaded" signature at 0x06359738 (F1) -- on the camera
                                    that is ordinary firmware RAM, and navv31's machine never had
                                    to map it.  `plant_shadow(m, unit, sig)` writes a signature
                                    there BEFORE entry() (a test standing in for the camera's
                                    previous flight); the same mapping is installed for the
                                    inherited parent suites by run_inherited.py.

Nothing else in the machine changed.
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
for _p in ("navv35", "navv26", "navv23", "navv22", "navv19", "novanav"):
    _d = HERE if _p == "navv35" else HERE.parent / _p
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
LUT_SIG_SHADOW = 0x06359738     # F1: the firmware's per-unit "already uploaded" signature
SHADOW_PAGE = LUT_SIG_SHADOW & ~0xFFF
SIG_LEGACY = bytes.fromhex("4e56494c5458334c")   # "NVILTX3L" -- navv31's inverted-card signature

# the payload's own windows, repeated here so a test can judge what the flight touched
PAYLOAD_WIN = N.PAYLOAD_WIN


def ensure_shadow(uc) -> bool:
    """map the page that holds LUT_SIG_SHADOW and prove the 8 bytes are readable.

    On the camera 0x06359738 is ordinary firmware RAM (above the highest loaded segment, so the
    loader never touches it).  The parent machines stop at 0x05E00000 / 0x06200000, so navv35's
    lut3d_init() needs this page to be a plain load here too."""
    try:
        uc.mem_map(SHADOW_PAGE, 0x1000)
        uc.mem_write(SHADOW_PAGE, bytes(0x1000))
    except Exception:                                      # noqa: BLE001 -- already mapped is fine
        pass
    try:
        uc.mem_read(LUT_SIG_SHADOW, 8)
        return True
    except Exception:                                      # noqa: BLE001
        return False


def plant_shadow(m, unit: int, sig: bytes) -> None:
    """plant an 8-byte signature into a unit's shadow slot -- BEFORE entry().

    This is the test standing in for "the previous flight uploaded a table": the camera keeps
    these bytes across a soft power-off, and F1's whole point is to survive that state."""
    if len(sig) != 8:
        raise ValueError("a signature is 8 bytes")
    m.uc.mem_write(LUT_SIG_SHADOW + (unit & 1) * 8, bytes(sig))


def read_shadow(m, unit: int) -> bytes:
    return bytes(m.uc.mem_read(LUT_SIG_SHADOW + (unit & 1) * 8, 8))


def read_section(m, img: int, off: int = 0x14E4, n: int = 0xB78) -> bytes:
    return bytes(m.uc.mem_read(img + off, n))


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
        # navv35 F1: the signature shadow page (see ensure_shadow()); a parent machine that already
        # covers 0x06359xxx (the guard's plant_guard_ram does) keeps its bytes.
        self.shadow_mapped = ensure_shadow(uc)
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
