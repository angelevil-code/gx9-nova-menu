#!/usr/bin/env python3
"""navv23_harness.py -- the unicorn machine the navv23 submit-guard suite runs on.

It is navv19_harness.py's machine (the REAL payload, the GXRM dump mirror window, the card
filesystem, the IO counters) plus what the guard needs to be *falsified*:

  real_dispatch   Do not hook 0x04270042 with the mock.  The REAL firmware dispatcher runs
                  (program segment at 0x03E80000), so the guard's diff is measured against the
                  bytes the camera itself writes -- 0x000A's 3 side bytes included.
  plant_guard_ram Plant the GXRM dump blocks that intersect the guard's audit regions.  The
                  eep copy (0x03EAF000 + 0x3C00) is block 1 of the dump; navv19's machine only
                  planted the mirror window, which is enough for the mock but not for the REAL
                  dispatcher (its case bodies read the eep copy before they store).
  poison          {addr: byte} written to RAM once the mock dispatcher has stored the field --
                  the fault injector that turns a clean row into a SIDEBAR row.
  poison_bulk     (addr, n) written with 0xA5.. after the mock: the CAP case (>64 changed bytes).
  ctr_write       (addr, value) written during the dispatch: the camera touching OUR counter area
                  (loader_status), which the guard must notice and must NOT roll back.
  sabotage        set of addresses whose guard write-back is undone by a memory-write hook: the
                  "write-back did not land" case (rb=fail), which must be reported, not hidden.

usage: imported by test_navv23_guard.py / test_navv23_equiv.py / mk_cards_navv23.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "navv19"))

import navv19_harness as N                       # noqa: E402
import navv12_harness as P                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE  # noqa: E402

H = T.H

# the guard's regions (submit_guard.h): the payload's own numbers, repeated here so the test can
# take an independent snapshot of exactly what the guard promised to audit.
SG_WIN, SG_WIN_LEN = 0x06137C90, 0x4740
SG_EEP, SG_EEP_LEN = 0x03EAF000, 0x664
SG_MIR, SG_MIR_LEN = 0x0613B518, 0x664
SG_CTR, SG_CTR_LEN = 0x03E9F100, 0x20
SG_REGIONS = ((SG_WIN, SG_WIN_LEN), (SG_EEP, SG_EEP_LEN), (SG_CTR, SG_CTR_LEN))

GX9RAM = ROOT / "out" / "ramdump" / "GX9RAM.BIN"


def gxrm_blocks():
    """[(addr, bytes)] of the whole GXRM dump"""
    data = GX9RAM.read_bytes()
    if data[:4] != b"GXRM":
        raise SystemExit("not a GXRM dump: %s" % GX9RAM)
    n = struct.unpack_from("<I", data, 8)[0]
    off, out = 16, []
    for _ in range(n):
        addr, ln = struct.unpack_from("<II", data, off)
        off += 8
        out.append((addr, data[off:off + ln]))
        off += ln
    return out


def intersects(a, n, lo, hi):
    return a < hi and a + n > lo


class GuardMachine(N.GateMachine):
    """navv19's machine + the guard's fault injectors and the REAL dispatcher option."""

    def __init__(self, payload, cfg, real_dispatch=False, plant_guard_ram=False,
                 poison=None, poison_bulk=None, ctr_write=None, sabotage=None, **kw):
        self.real_dispatch = bool(real_dispatch)
        self.poison = dict(poison or {})
        self.poison_bulk = poison_bulk
        self.ctr_write = ctr_write
        self.sabotage = dict(sabotage or {})
        self.sabotage_hits = []
        self._pending = None
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        if plant_guard_ram or self.real_dispatch:
            # The payload machine maps the pieces the PAYLOAD reads (FW_MAP 0x03E00000+0x2000000,
            # the mirror window, the frame buffers).  The REAL firmware dispatcher also reads RAM
            # this harness never needed: fwemu.py maps 0x03E00000..0x06E00000, so fill the two
            # uncovered stretches with zeros and plant EVERY GXRM block -- the same state
            # out/sidebar-whitelist/build.py measured against.
            for lo, hi in ((0x06000000, 0x06137000),
                           (0x0613D000, T.KEYPAGE),                 # the key page is mapped already
                           (T.KEYPAGE + 0x1000, 0x06E00000)):
                try:
                    uc.mem_map(lo, hi - lo)
                    uc.mem_write(lo, bytes(hi - lo))
                except Exception:                 # noqa: BLE001 -- already mapped is fine
                    pass
            for addr, blob in gxrm_blocks():
                uc.mem_write(addr, blob)
            # the display block page the case bodies read-modify-write (out/sidebar-whitelist/
            # build.py maps the same page, zeroed: the measured CLEAN rows depend on it)
            try:
                uc.mem_map(0x7C015000, 0x1000)
                uc.mem_write(0x7C015000, bytes(0x1000))
            except Exception:                     # noqa: BLE001
                pass
        if self.sabotage:
            for lo, ln in SG_REGIONS:
                uc.hook_add(UC_HOOK_MEM_WRITE, self._on_sabotage, begin=lo, end=lo + ln - 1)
            # A unicorn memory-write hook runs BEFORE the store lands, so a mem_write() from inside
            # it would be overwritten by the store itself.  Record the address there and apply the
            # sabotage at the next instruction boundary (still long before the guard's confirm read).
            uc.hook_add(UC_HOOK_CODE, self._apply_sabotage)

    # ---- the mock / the real dispatcher ------------------------------------------------------
    def _mock_dispatch(self, uc, address, size, user):
        if self.real_dispatch:
            return                              # let the firmware's own bytes run
        r = P.P11Machine._mock_dispatch(self, uc, address, size, user)
        for a, v in self.poison.items():
            uc.mem_write(a, bytes([v & 0xFF]))
        if self.poison_bulk:
            a, n = self.poison_bulk
            uc.mem_write(a, bytes([(0xA5 + i) & 0xFF for i in range(n)]))
        if self.ctr_write:
            a, v = self.ctr_write
            uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
        return r

    # ---- the "write-back did not land" injector ----------------------------------------------
    def _on_sabotage(self, uc, access, address, size, value, user):
        """remember a payload store to a sabotaged address; _apply_sabotage() undoes it"""
        if address not in self.sabotage:
            return
        self.sabotage_hits.append(address)
        self._pending = (address, self.sabotage[address] & 0xFF)

    def _apply_sabotage(self, uc, address, size, user):
        if self._pending is None:
            return
        a, v = self._pending
        self._pending = None
        uc.mem_write(a, bytes([v]))

    # ---- inspection -------------------------------------------------------------------------
    def snap(self):
        """the guard's three regions as one bytes object, in the payload's own order"""
        out = bytearray()
        for lo, ln in SG_REGIONS:
            out += bytes(self.uc.mem_read(lo, ln))
        return bytes(out)

    def region_bytes(self, lo, ln):
        return bytes(self.uc.mem_read(lo, ln))

    def diff_bytes(self, a: bytes, b: bytes):
        return [(i, a[i], b[i]) for i in range(min(len(a), len(b))) if a[i] != b[i]]

    def addr_of(self, i: int) -> int:
        off = 0
        for lo, ln in SG_REGIONS:
            if i < off + ln:
                return lo + (i - off)
            off += ln
        raise IndexError(i)

    def word(self, addr):
        return struct.unpack("<I", bytes(self.uc.mem_read(addr, 4)))[0]

    def byte(self, addr):
        return bytes(self.uc.mem_read(addr, 1))[0]


def boot(payload, cfg, **kw) -> GuardMachine:
    """one flight: build the machine, plant the card, idle the key word, run entry()"""
    m = GuardMachine(payload, cfg, **kw)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


# the card contract helper the navv19 suites use (T.keyed_cfg) is re-exported for the new suites
keyed_cfg = T.keyed_cfg
# navv19's log helpers, re-exported so a caller only imports this module
log_fields = N.log_fields
logtok = N.logtok

# symbols the guard suites call
GUARD_SYMS = (
    "p0_commit", "p9_commit", "p0_mask", "p9_mask", "p0_meas_emit", "p9_meas_emit",
    "p0_guard", "p0_guard_v", "p0_guard_side", "p0_guard_rb",
    "p9_guard", "p9_guard_v", "p9_guard_side", "p9_guard_rb",
    "p0_last_why", "p9_last_why", "p0_stat_wr", "p0_stat_wrok", "p9_stat_wr",
    "p0_log_text", "p9_log_text", "sg_on", "sg_win", "sg_measure", "sg_max",
    "sg_begin", "sg_end", "sg_n", "sg_nok", "sg_nrb", "sg_ncap", "sg_side", "sg_changed",
    "sg_ctr", "sg_verdict", "sg_rollback", "sg_name", "sg_rb_name", "sg_text",
    "sg_mask_of", "sg_exempt", "sg_measure_round", "sg_measure_done", "sg_measure_arm",
    "sg_measure_disarm", "sg_measure_residual", "sg_reset", "sg_nctr", "sg_nside",
    "ui_toast_get", "nav_confirm_edit",
)
