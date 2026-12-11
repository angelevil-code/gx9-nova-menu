#!/usr/bin/env python3
"""navv22_harness.py -- navv19_harness.py PLUS the acre_tsk mock and the watchdog helpers.

It is navv17_harness.py's machine (navv12_harness.P11Machine + card files + a whole-space store
audit), unchanged: navv19 adds a POLICY layer above the dispatcher, not a new machine.  The
navv16 fuse fixtures are still here so a stale-file test can plant a navv16 card; navv19 never
opens any of those files.  They build the stale files a navv16 card could leave behind:

  RECORD   A:\\GX9BOOT.RUN = 128 B = slot A (+0x00) + slot B (+0x40), 64 B each.  The Python side
           packs/unpacks it independently of the payload, so the tests judge the bytes the payload
           wrote instead of trusting the payload's own parser.
  LEDGER   A:\\GX9FAIL.LOG = 16 B rows (seq u32 / code u16 / pad u16 / crc32 u32 / 0 u32).
  RESET    A:\\GX9FUSE.RESET / A:\\GX9FUSE.RESET.DONE.

  FAILURE INJECTORS (all at the fs_* boundary):
    fail_open_writes / fail_open_paths   write-mode fs_open fails (write-protected / full card)
    drop_writes / drop_paths             fs_open succeeds and truncates; fs_write claims the byte
                                         count but stores nothing (the read-back case)
    fail_close                           fs_close returns 1 (the A8 root: the close did not land)
    read_error_paths / read_error_once   fs_read returns 0x80000000 (persistent or one-shot)

  IO COUNTERS   every open/read/write/close/remove per path, so "navv17 never touches the navv16
                fuse files" is measured, not promised.

usage: imported by test_navv19_whitelist.py / test_navv19_equiv.py / mk_cards_navv19.py
"""
from __future__ import annotations

import hashlib
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "novanav"))

import navv12_harness as P                                   # noqa: E402
import test_novanav_keys as T                                # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE                         # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,   # noqa: E402
                               UC_ARM_REG_PC, UC_ARM_REG_LR)

H = T.H

# ---- the payload's own window (PAYLOAD_MAP) + the stack ------------------------------------------
PAYLOAD_WIN = (0x00A00000, 0x00C40000)

# ---- LEGACY FIXTURES: the navv16 on-card format ------------------------------------------------
# navv17 NEVER calls any of this.  The helpers exist so the damage matrix can plant the exact
# files a navv16 card could leave behind (fail=3 record, ledger, RESET) and prove navv17 ignores
# them.  Nothing below is linked into the payload.
FUSE_PATH = b"a:\\GX9BOOT.RUN"
LOG_PATH = b"a:\\GX9FAIL.LOG"
RESET_PATH = b"a:\\GX9FUSE.RESET"
RESET_DONE_PATH = b"a:\\GX9FUSE.RESET.DONE"
SAFE_PATH = b"a:\\GX9SAFE.TXT"

FUSE_SLOT_LEN = 64
FUSE_LEN = 128
FUSE_SLOT_A = 0x00
FUSE_SLOT_B = 0x40
FUSE_MAGIC = 0x46395847          # "GX9F"
FUSE_VERSION = 2
FUSE_VERSION_LEGACY = 1          # navv15's 64 B file, read-only
STAGE_NONE, STAGE_ARMED, STAGE_READY, STAGE_REFUSED, STAGE_SAFE = 0, 1, 2, 3, 4
FAIL_LIMIT = 3

LOG_ROW = 16
LOG_ARMED = 0x0001
LOG_RESET = 0xFFFF

FS_REMOVE = 0x040E5AA2


# ---- the record, independently implemented ------------------------------------------------------
def slot_pack(*, seq=0, boot=0, fail=0, stage=STAGE_NONE, magic=FUSE_MAGIC,
              ver=FUSE_VERSION, crc=None) -> bytes:
    b = bytearray(FUSE_SLOT_LEN)
    struct.pack_into("<I", b, 0x00, magic)
    struct.pack_into("<H", b, 0x04, ver)
    struct.pack_into("<H", b, 0x06, boot)
    struct.pack_into("<H", b, 0x08, fail)
    struct.pack_into("<H", b, 0x0a, stage)
    struct.pack_into("<I", b, 0x0c, seq)
    if crc is None:
        crc = zlib.crc32(bytes(b[0x00:0x10])) & 0xFFFFFFFF
    struct.pack_into("<I", b, 0x10, crc)
    # the seal at +0x3c is written last, so a torn prefix never looks complete
    struct.pack_into("<I", b, 0x3c, zlib.crc32(bytes(b[0x00:0x3c])) & 0xFFFFFFFF)
    return bytes(b)


def slot_unpack(b: bytes) -> dict:
    if len(b) != FUSE_SLOT_LEN:
        raise ValueError("slot is %d B, want %d" % (len(b), FUSE_SLOT_LEN))
    return {
        "magic": struct.unpack_from("<I", b, 0x00)[0],
        "ver": struct.unpack_from("<H", b, 0x04)[0],
        "boot": struct.unpack_from("<H", b, 0x06)[0],
        "fail": struct.unpack_from("<H", b, 0x08)[0],
        "stage": struct.unpack_from("<H", b, 0x0a)[0],
        "seq": struct.unpack_from("<I", b, 0x0c)[0],
        "crc": struct.unpack_from("<I", b, 0x10)[0],
        "seal": struct.unpack_from("<I", b, 0x3c)[0],
    }


def slot_valid(b: bytes, ver=FUSE_VERSION) -> bool:
    if len(b) != FUSE_SLOT_LEN:
        return False
    try:
        f = slot_unpack(b)
    except ValueError:
        return False
    if f["magic"] != FUSE_MAGIC or f["ver"] != ver:
        return False
    if f["stage"] > STAGE_SAFE:
        return False
    if f["crc"] != (zlib.crc32(b[0x00:0x10]) & 0xFFFFFFFF):
        return False
    return struct.unpack_from("<I", b, 0x3c)[0] == (zlib.crc32(b[0x00:0x3c]) & 0xFFFFFFFF)


def fuse_pack(slot_a: bytes = None, slot_b: bytes = None) -> bytes:
    """build the 128 B file from two optional 64 B slot images (missing = zeroed)"""
    a = bytes(slot_a) if slot_a is not None else b"\x00" * FUSE_SLOT_LEN
    b = bytes(slot_b) if slot_b is not None else b"\x00" * FUSE_SLOT_LEN
    assert len(a) == FUSE_SLOT_LEN and len(b) == FUSE_SLOT_LEN
    return a + b


def fuse_record(*, boot=0, fail=0, stage=STAGE_NONE, seq=1, both=True) -> bytes:
    """a whole file with the same record in one slot (both=True) or in slot B only"""
    s = slot_pack(boot=boot, fail=fail, stage=stage, seq=seq)
    return fuse_pack(s, s) if both else fuse_pack(None, s)


def fuse_read(data: bytes):
    """(slot_index, fields) of the record the payload MUST pick, or None.
    slot_index -1 = a legacy navv15 64 B record."""
    if data is None:
        return None
    if len(data) == FUSE_SLOT_LEN and slot_valid(data, FUSE_VERSION_LEGACY):
        return -1, slot_unpack(data)
    if len(data) != FUSE_LEN:
        return None
    a, b = data[0:64], data[64:128]
    va, vb = slot_valid(a), slot_valid(b)
    if not va and not vb:
        return None
    if va and vb:
        sa, sb = slot_unpack(a)["seq"], slot_unpack(b)["seq"]
        if sb > sa:
            return 1, slot_unpack(b)
        return 0, slot_unpack(a)
    return (1, slot_unpack(b)) if vb else (0, slot_unpack(a))


def fuse_both_valid(data: bytes) -> bool:
    return (data is not None and len(data) == FUSE_LEN
            and slot_valid(data[0:64]) and slot_valid(data[64:128]))


def fuse_slots(data: bytes):
    if data is None or len(data) != FUSE_LEN:
        return None, None
    return data[0:64], data[64:128]


# ---- the failure ledger, independently implemented ----------------------------------------------
def log_row_pack(seq: int, code: int) -> bytes:
    b = bytearray(LOG_ROW)
    struct.pack_into("<I", b, 0x00, seq)
    struct.pack_into("<H", b, 0x04, code)
    struct.pack_into("<H", b, 0x06, 0)
    struct.pack_into("<I", b, 0x08, zlib.crc32(bytes(b[0x00:0x08])) & 0xFFFFFFFF)
    struct.pack_into("<I", b, 0x0c, 0)
    return bytes(b)


def log_rows(data: bytes):
    out = []
    if not data:
        return out
    for i in range(0, len(data) - LOG_ROW + 1, LOG_ROW):
        row = data[i:i + LOG_ROW]
        if struct.unpack_from("<I", row, 0x0c)[0] != 0:
            continue
        if struct.unpack_from("<H", row, 0x06)[0] != 0:
            continue
        if struct.unpack_from("<I", row, 0x08)[0] != (zlib.crc32(row[0:8]) & 0xFFFFFFFF):
            continue
        out.append({"seq": struct.unpack_from("<I", row, 0x00)[0],
                    "code": struct.unpack_from("<H", row, 0x04)[0]})
    return out


def log_fail_since_reset(data: bytes) -> int:
    n = 0
    for r in log_rows(data):
        if r["code"] == LOG_RESET:
            n = 0
        elif r["code"] == LOG_ARMED:
            n += 1
    return n


def log_pack(*rows) -> bytes:
    return b"".join(log_row_pack(*r) for r in rows)


# ---- firmware words the gates / hooks touch -----------------------------------------------------
FUNNEL = 0x0480A442
FUNNEL_ORIG = 0xB5704A40
STUB_SLOT = 0x03E9F098
STUB_SLOT_LEN = 104
LOADER_SLOT = 0x03E9F000
MUTE2_SITE = 0x041B5C2C
UI_SITE = 0x03F6D5B4
OSDOFF_SITE = 0x0401E4A6
LUT_SITE = 0x0403F31E
FWVER = 0x03F60002
MODEL = 0x03F1C020
LOADER_HOOK = 0x0407D030
FW_WINDOW = (0x03E00000, 0x06200000)


class GateMachine(P.P11Machine):
    """P11Machine + the navv16 card files + failure injectors + whole-space store audit."""

    AUDIT_RANGES = ((0x00000000, 0x00100000),
                    (0x03E00000, 0x06220000),
                    (0x07D00000, 0x08000000),
                    (0x09A00000, 0x0A200000),
                    (0x10000000, 0x10001000))

    def __init__(self, payload, cfg, **kw):
        self.fail_open_writes = False
        self.fail_open_paths = None
        self.drop_writes = False
        self.drop_paths = None
        self.fail_close = False
        self.read_error_paths = None
        self.read_error_once = False
        self.paths = {}                  # fs_file handle -> path
        self.io = {}                     # path -> {open,read,write,close,remove}
        self.audit = None
        self._read_erred = set()
        super().__init__(payload, cfg, **kw)

    # ---- helpers -----------------------------------------------------------------------------
    def _count(self, path, op):
        d = self.io.setdefault(path, {"open": 0, "read": 0, "write": 0,
                                      "close": 0, "remove": 0})
        d[op] += 1

    def _io(self, path, op=("open", "read", "write", "close", "remove")):
        d = self.io.get(path)
        if d is None:
            return 0 if isinstance(op, str) else {k: 0 for k in op}
        return d[op] if isinstance(op, str) else {k: d[k] for k in op}

    def _path_hit(self, paths, path):
        return paths is None or path in paths

    # ---- the fs_* boundary -------------------------------------------------------------------
    def _on_code(self, uc, address, size, user):
        key = address & ~1
        if key == H.FS_OPEN:
            fn = uc.reg_read(UC_ARM_REG_R0)
            path = H.cstr(uc, uc.reg_read(UC_ARM_REG_R1))
            mode = uc.reg_read(UC_ARM_REG_R2)
            self._count(path, "open")
            bad = self.fail_open_writes and mode != 2 and self._path_hit(self.fail_open_paths, path)
            if bad:
                self.paths.pop(fn, None)
                uc.reg_write(UC_ARM_REG_R0, 1)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            super()._on_code(uc, address, size, user)
            self.paths[fn] = path
            return
        if key == H.FS_WRITE:
            fn = uc.reg_read(UC_ARM_REG_R0)
            path = self.paths.get(fn)
            self._count(path, "write")
            if self.drop_writes and self._path_hit(self.drop_paths, path):
                # the FS claims the write; nothing is stored (the open already truncated)
                uc.reg_write(UC_ARM_REG_R0, uc.reg_read(UC_ARM_REG_R2))
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            super()._on_code(uc, address, size, user)
            return
        if key == H.FS_READ:
            fn = uc.reg_read(UC_ARM_REG_R0)
            path = self.paths.get(fn)
            self._count(path, "read")
            if (self.read_error_paths is not None and path in self.read_error_paths
                    and (not self.read_error_once or path not in self._read_erred)):
                self._read_erred.add(path)
                uc.reg_write(UC_ARM_REG_R0, 0x80000000)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            super()._on_code(uc, address, size, user)
            return
        if key == H.FS_CLOSE:
            fn = uc.reg_read(UC_ARM_REG_R0)
            path = self.paths.pop(fn, None)
            self._count(path, "close")
            if self.fail_close:
                uc.reg_write(UC_ARM_REG_R0, 1)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            super()._on_code(uc, address, size, user)
            return
        if key == FS_REMOVE:
            path = H.cstr(uc, uc.reg_read(UC_ARM_REG_R0))
            self._count(path, "remove")
            self.files.pop(path, None)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        return super()._on_code(uc, address, size, user)

    # ---- store audit -------------------------------------------------------------------------
    def start_audit(self):
        self.audit = []
        uc = self.uc

        def on_write(uc_, access, address, size, value, user):
            self.audit.append((address, size, uc_.reg_read(UC_ARM_REG_PC)))

        for lo, hi in self.AUDIT_RANGES:
            uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=lo, end=hi - 1)

    def outside_payload(self):
        return [w for w in (self.audit or [])
                if not (PAYLOAD_WIN[0] <= w[0] < PAYLOAD_WIN[1])]

    # ---- inspection -------------------------------------------------------------------------
    def fuse_file(self):
        v = self.files.get(FUSE_PATH)
        return bytes(v) if v is not None else None

    def log_file(self):
        v = self.files.get(LOG_PATH)
        return bytes(v) if v is not None else None

    def reset_file(self):
        v = self.files.get(RESET_PATH)
        return bytes(v) if v is not None else None

    def has_file(self, path):
        return path in self.files

    def file_set(self):
        return sorted(self.files.keys())

    def fb_snapshot(self):
        return self.rd(H.FB_A, 0x384000)

    def site_words(self):
        return {
            "funnel": self.u32(FUNNEL),
            "mute2": self.u32(MUTE2_SITE),
            "ui": self.u32(UI_SITE),
            "osdoff": self.u32(OSDOFF_SITE),
            "lut": self.u32(LUT_SITE),
            "loader": self.u32(LOADER_HOOK),
            "stub0": self.u32(STUB_SLOT),
            "loader_slot": self.u32(LOADER_SLOT),
        }

    def stub_bytes(self):
        return self.rd(STUB_SLOT, STUB_SLOT_LEN)

    def fuse_io(self):
        """all io counters for the three fuse files (plus SAFE)"""
        return {p: self._io(p) for p in (FUSE_PATH, LOG_PATH, RESET_PATH, RESET_DONE_PATH,
                                         SAFE_PATH)}


def boot(payload: bytes, cfg: bytes, files=None, fail_open_writes=False, drop_writes=False,
         fail_open_paths=None, drop_paths=None, fail_close=False, read_error_paths=None,
         read_error_once=False, audit=False, **kw) -> GateMachine:
    """one flight: build the machine, plant the card files, idle the key word, run entry()."""
    m = GateMachine(payload, cfg, **kw)
    m.fail_open_writes = fail_open_writes
    m.fail_open_paths = fail_open_paths
    m.drop_writes = drop_writes
    m.drop_paths = drop_paths
    m.fail_close = fail_close
    m.read_error_paths = read_error_paths
    m.read_error_once = read_error_once
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def next_files(m, keep=(FUSE_PATH, LOG_PATH, RESET_PATH, RESET_DONE_PATH, SAFE_PATH)):
    """what the NEXT boot of the same card sees"""
    return {p: bytes(m.files[p]) for p in keep if p in m.files}


def run_exchange(m):
    m.wrapper()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def log_fields(text: str) -> dict:
    """key -> last value over every line (the log is a truncate-write per log_entry)"""
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out[k] = v
    return out


def logtok(text: str, key: str):
    """the LAST value of `key` in a log (two log writes: entry then final)"""
    return log_fields(text).get(key)


# ===========================================================================
# navv22: acre_tsk mock + the watchdog driver
# ===========================================================================
ACRE_TSK = 0x03FC2820          # gx9.h: kernel task-create entry (upstream fw.c:609 uses it)


class WdMachine(GateMachine):
    """navv19's machine + the kernel task-create call navv22 makes.

    The payload starts a dedicated card-gone watchdog task (acre_tsk).  Unicorn has no kernel, so
    the call is answered here: the T_CTSK is recorded verbatim and a fake positive id is returned.
    The task body never runs; the tests call nova_wd_tick() by symbol, which is exactly one
    iteration of the real loop ("dly_tsk(250); nova_wd_tick()").  acre_ret=-1 simulates a body where
    the kernel refuses the task (the log then says wd=0 and the pull-the-card path is unavailable).
    """

    def __init__(self, payload, cfg, acre_ret=7, **kw):
        self.acre_ret = acre_ret
        self.acre = []
        super().__init__(payload, cfg, **kw)

    def _on_code(self, uc, address, size, user):
        key = address & ~1
        if key == ACRE_TSK:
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


def boot(payload: bytes, cfg: bytes, files=None, fail_open_writes=False, drop_writes=False,
         fail_open_paths=None, drop_paths=None, fail_close=False, read_error_paths=None,
         read_error_once=False, audit=False, acre_ret=7, **kw) -> WdMachine:
    """one flight: build the machine, plant the card files, idle the key word, run entry()."""
    m = WdMachine(payload, cfg, acre_ret=acre_ret, **kw)
    m.fail_open_writes = fail_open_writes
    m.fail_open_paths = fail_open_paths
    m.drop_writes = drop_writes
    m.drop_paths = drop_paths
    m.fail_close = fail_close
    m.read_error_paths = read_error_paths
    m.read_error_once = read_error_once
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


# the copied tests (and mk_cards) name GateMachine directly; keep that name working
GateMachine = WdMachine
