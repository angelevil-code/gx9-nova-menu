#!/usr/bin/env python3
"""navv24_harness.py -- the unicorn machine the navv24 RAM-fuse suite runs on.

It is navv19_harness.GateMachine (navv12's P11Machine + card files + failure injectors + the
whole-space store audit) PLUS the one thing navv19 never needed: a way to say what
loader_status.user[0]/user[1] hold when the payload starts, and to carry the 32-byte block from
one "boot" to the next.

WHAT THE FLASHED STUB DOES, AND WHAT THE HARNESS THEREFORE DOES
  The real stub (port/gx9/loader_gx9.S) writes the first four words of 0x03E9F100 on EVERY mount
  (open_rc / bytes_read / ret / tries) and never touches +0x10..+0x1F.  P11Machine.entry() already
  models exactly that: it mem_writes 4 words and leaves user[] alone.  So:

    machine A, entry()            the payload runs on a block whose user[] is what we planted
    machine A .ls()               read the 32 B back -- this is what a soft restart would leave
    machine B .ls_plant(A.ls())   the next boot starts with those bytes (the OPTIMISTIC model:
                                  the loader did not re-initialise the block)
    machine B .ls_zero()          the next boot starts with 00 everywhere (the PESSIMISTIC model:
                                  the boot image reloaded and wiped it -- see the report)

  Nothing else is carried: firmware sites, the stub slot and the framebuffers are re-planted stock
  by the new machine, which is what a real reboot does.

FAILURE INJECTORS (unchanged from navv19): fail_open_writes / drop_writes / fail_close /
read_error_paths / read_error_once, all at the fs_* boundary; io counters per path.

usage: imported by test_navv24_ramfuse.py / test_navv24_equiv.py / mk_cards_navv24.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv19_harness as N                                    # noqa: E402
import test_novanav_keys as T                                 # noqa: E402

H = N.H

# ---- the block the flashed stub owns ------------------------------------------------------------
LS_ADDR = 0x03E9F100
LS_LEN = 32
LS_FAIL_OFF = 0x10
LS_OK_OFF = 0x14
BOOT_OK = 0x4B4F564E          # "NVOK" LE -- ramfuse.h RAMFUSE_BOOT_OK
LIMIT = 2

# the three files the retired navv15/16 fuse used; navv24 must never name them
LEGACY_FUSE_PATHS = (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH, N.RESET_DONE_PATH)


class RamFuseMachine(N.GateMachine):
    """navv19's GateMachine + loader_status save/plant and the RAM-fuse accessors."""

    def ls(self) -> bytes:
        """the whole 32-byte block as it is right now (what the next boot would see)."""
        return self.rd(LS_ADDR, LS_LEN)

    def ls_plant(self, data: bytes) -> None:
        if len(data) != LS_LEN:
            raise ValueError("loader_status is %d B, got %d" % (LS_LEN, len(data)))
        self.uc.mem_write(LS_ADDR, bytes(data))

    def ls_zero(self) -> None:
        """the pessimistic "the boot image reloaded / the battery was pulled" state."""
        self.uc.mem_write(LS_ADDR, b"\x00" * LS_LEN)

    def ls_fail(self) -> int:
        return struct.unpack("<I", self.rd(LS_ADDR + LS_FAIL_OFF, 4))[0]

    def ls_ok(self) -> int:
        return struct.unpack("<I", self.rd(LS_ADDR + LS_OK_OFF, 4))[0]

    def ram_audit(self):
        """every CPU store this flight made inside the loader_status block."""
        lo, hi = LS_ADDR, LS_ADDR + LS_LEN
        return [w for w in (self.audit or []) if lo <= w[0] < hi]

    def fuse_roundtrip(self):
        """the 32 B a NEXT boot of the same card would see (optimistic: not re-initialised)."""
        return self.ls()


def boot(payload: bytes, cfg: bytes, files=None, status: bytes = None,
         zero_status: bool = False, audit: bool = False,
         fail_open_writes: bool = False, fail_open_paths=None,
         drop_writes: bool = False, drop_paths=None, fail_close: bool = False,
         read_error_paths=None, read_error_once: bool = False, **kw) -> RamFuseMachine:
    """one flight: build the machine, plant the status and card files, idle the key word, run entry()."""
    m = RamFuseMachine(payload, cfg, **kw)
    m.fail_open_writes = fail_open_writes
    m.fail_open_paths = fail_open_paths
    m.drop_writes = drop_writes
    m.drop_paths = drop_paths
    m.fail_close = fail_close
    m.read_error_paths = read_error_paths
    m.read_error_once = read_error_once
    if status is not None:
        m.ls_plant(status)
    if zero_status:
        m.ls_zero()
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def next_boot(payload: bytes, cfg: bytes, prev: RamFuseMachine, zero: bool = False,
              audit: bool = False, **kw) -> RamFuseMachine:
    """the next insertion of the same card.  zero=True models a power cycle that wiped the block."""
    if zero:
        return boot(payload, cfg, zero_status=True, audit=audit, **kw)
    return boot(payload, cfg, status=prev.ls(), audit=audit, **kw)


def make_status(fail: int = 0, ok: int = 0) -> bytes:
    """a block whose four stub words are plausible and whose two user words are fail/ok."""
    b = bytearray(LS_LEN)
    struct.pack_into("<4I", b, 0, 0, 0, 0, 0)          # open_rc / bytes_read / ret / tries
    struct.pack_into("<I", b, LS_FAIL_OFF, fail & 0xFFFFFFFF)
    struct.pack_into("<I", b, LS_OK_OFF, ok & 0xFFFFFFFF)
    return bytes(b)


def fs_write_paths(m: RamFuseMachine):
    """card paths this flight opened for writing (the log is expected; a fuse file is not)."""
    return sorted(p for p, d in m.io.items() if d.get("write") and p is not None)


def touched_fuse_files(m: RamFuseMachine):
    """any open/read/write/close/remove on a navv15/16 fuse path."""
    hit = []
    for p, d in m.io.items():
        if p in LEGACY_FUSE_PATHS and any(d.values()):
            hit.append((p, d))
    return hit


def logtok(text: str, key: str):
    return N.logtok(text, key)


def logfields(text: str) -> dict:
    return N.log_fields(text)
