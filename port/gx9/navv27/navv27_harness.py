#!/usr/bin/env python3
r"""navv27_harness.py -- the ONE unicorn machine every navv27 suite boots.

It is navv26_harness.Machine (navv23's GuardMachine + acre_tsk + the LUT slots + the UI transport
stubs) plus the two things the Photo Style control needs and no parent machine had:

  plant_guard_ram=True by default
      0x03EAF000 is the EEP copy of the 664 B settings block.  In the firmware FILE that address
      is zero-filled .bss; on the camera it holds the live block.  Every navv27 verdict is about
      that block, so the default machine plants the whole GXRM dump (which is exactly what
      navv23's plant_guard_ram option already did for the guard suites).

  the publisher mock at 0x0401E03E
      The REAL publisher cannot be used for the behavioural suites: in unicorn it enters the
      firmware's ARM-mode IRQ lock/restore helpers, reads the hardware register 0x10000000 and
      finally jumps through RAM-resident state the dump does not carry -- see
      test_navv27_set.py "P" and reports/navv27-2026-12-12.md 3.  The mock is a faithful model of
      the CONTRACT the payload relies on:
          RAM  [0x0613B518..+0x664) = EEP [0x03EAF000..+0x664)   (the publisher's first memcpy)
          RAM  +2/+3 = EEP +2/+3,  mirror+0x47C/+0x47D = EEP +2/+3
      and it can be made to violate exactly one clause, which is how the guard is falsified:
          pub_eff=0xNN      write a WRONG style to mirror+0x47C (the "eff not in sync" case)
          pub_skip_mir=1    do not touch mirror+0x47C/D at all
          pub_eep=(off,val) corrupt one EEP byte the payload never wrote (out-of-mask case)
          pub_ram=(off,val) corrupt one RAM byte after the copy (out-of-mask case)
          pub_no_copy=1     skip the EEP->RAM memcpy (the RAM mask must notice)
          pub_calls         the list of (style, variant) pairs the mock was asked to publish
      pub_mock=False turns the hook off, so the real 0x0401E03E runs (the UNPROVEN test).

usage: imported by test_navv27_*.py / mk_cards_navv27.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
for _p in ("navv27", "navv26", "navv23", "navv22", "navv19", "novanav"):
    _d = HERE if _p == "navv27" else HERE.parent / _p
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import navv26_harness as G                                 # noqa: E402
import navv23_harness as G23                               # noqa: E402
import navv19_harness as N                                 # noqa: E402
import test_novanav_keys as T                              # noqa: E402
from unicorn import UC_HOOK_CODE                           # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0)  # noqa: E402

H = T.H

# the measure points (reports/ps-u1-2026-12-12.md 2.1/2.2) -- repeated here so a test judges the
# bytes the payload wrote instead of trusting the payload's own constants
PS_EEP, PS_EEP_LEN = 0x03EAF000, 0x664
PS_RAM, PS_RAM_LEN = 0x0613B518, 0x664
PS_MIR = 0x06137C90
PS_EFF = (PS_MIR + 0x47C, PS_MIR + 0x47D)
PS_CTR, PS_CTR_LEN = 0x03E9F100, 0x20
PUB = 0x0401E03E
PS_ORIG = b"a:\\NAVPS27.ORIG"
PS_LOG = b"a:\\NAVPS27.LOG"


class Machine(G.Machine):
    """navv26's machine + the GXRM EEP block by default + the publisher mock/contract."""

    def __init__(self, payload, cfg, pub_mock=True, pub_eff=None, pub_skip_mir=False,
                 pub_eep=None, pub_ram=None, pub_no_copy=False, **kw):
        self.pub_mock = bool(pub_mock)
        self.pub_eff = pub_eff
        self.pub_skip_mir = bool(pub_skip_mir)
        self.pub_eep = pub_eep
        self.pub_ram = pub_ram
        self.pub_no_copy = bool(pub_no_copy)
        self.pub_calls = []
        self.pub_stub_hits = 0
        kw.setdefault("plant_guard_ram", True)
        super().__init__(payload, cfg, **kw)
        if self.pub_mock:
            self.uc.hook_add(UC_HOOK_CODE, self._on_pub, begin=PUB, end=PUB + 3)

    # ---- the publisher contract -----------------------------------------------------------------
    def _on_pub(self, uc, address, size, user):
        self.pub_stub_hits += 1
        eep = bytes(uc.mem_read(PS_EEP, PS_EEP_LEN))
        style, var = eep[2], eep[3]
        self.pub_calls.append((style, var))
        if not self.pub_no_copy:
            uc.mem_write(PS_RAM, eep)
        uc.mem_write(PS_RAM + 2, bytes([style, var]))
        if not self.pub_skip_mir:
            eff_style = style if (self.pub_eff is None or self.pub_stub_hits > 1) \
                else (self.pub_eff & 0xFF)
            uc.mem_write(PS_MIR + 0x47C, bytes([eff_style, var]))
        if self.pub_eep is not None:
            off, val = self.pub_eep
            uc.mem_write(PS_EEP + off, bytes([val & 0xFF]))
        if self.pub_ram is not None:
            off, val = self.pub_ram
            uc.mem_write(PS_RAM + off, bytes([val & 0xFF]))
        uc.reg_write(UC_ARM_REG_R0, 0)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # ---- inspection -----------------------------------------------------------------------------
    def eep_word(self):
        return bytes(self.uc.mem_read(PS_EEP + 2, 2))

    def ram_word(self):
        return bytes(self.uc.mem_read(PS_RAM + 2, 2))

    def eff_word(self):
        return bytes(self.uc.mem_read(PS_EFF[0], 2))


def boot(payload, cfg, files=None, pub_mock=True, audit=False, **kw) -> Machine:
    """one flight: build the machine, plant the card files, idle the key word, run entry()."""
    m = Machine(payload, cfg, pub_mock=pub_mock, **kw)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def step(m, n=1, word=0):
    """run n suppressed exchanges without a new key edge (the frame count advances)."""
    T.write_key(m, word)
    for _ in range(n):
        if m.error:
            raise SystemExit("flight faulted: %s" % m.error)
        m.wrapper()
    return m


def press(m, word):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    return m


def tok(m, key):
    return N.logtok(m.logtext(), key)


def line_with(m, prefix):
    for ln in m.logtext().replace("\r", "").splitlines():
        if ln.strip().startswith(prefix):
            return ln.strip()
    return ""


def orig_file(m):
    return bytes(m.files.get(PS_ORIG, b""))


def ps_log(m):
    return bytes(m.files.get(PS_LOG, b""))


load_syms = G.load_syms
call = G.call
cfgtxt = T.cfgtxt
keyed_cfg = T.keyed_cfg
LOG_PATH = N.LOG_PATH
CFG_PATH = b"a:\\NOVAHOLD.CFG"


def __getattr__(name):
    """The inherited navv26 suites import this module as `H`.  Everything this file does not add
    (release_key, FUNNEL, MUTE2_SITE, PAYLOAD_WIN, the site constants, ...) is navv26's, so the
    parent suites run unmodified against the navv27 BIN."""
    return getattr(G, name)
