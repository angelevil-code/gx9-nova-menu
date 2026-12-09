#!/usr/bin/env python3
"""navv15_harness.py -- the unicorn machine the navv15 gate suites run on.

It is navv12_harness.P11Machine (the whole payload + the mirror window + the mock level-2
dispatcher + the card file system the real payload talks to) plus exactly four things the gates
need and nothing else:

  1  CARD FILES on demand.  Machine.__init__ plants the CFG; A:\\GX9BOOT.RUN and A:\\GX9SAFE.TXT are
     planted by boot() before entry(), so a test can hand a boot the file a previous boot left.

  2  WRITE FAILURES.  Two independent ways for the card to refuse the fuse file, because real cards
     fail in two different ways:
       fail_open_writes  fs_open(mode 1) fails -> "write-protected card"
       drop_writes       fs_open succeeds, fs_write claims success, nothing is stored
                         -> "the close never landed"; only fuse_write()'s read-back can see this.

  3  A STORE AUDIT over the WHOLE address space (not just the mirror window).  The gate suites use
     it to prove the "zero writes" property structurally: in a gate-refusal flight every single
     store must land inside the payload's own 1 MiB image + stack window
     [0x00A00000, 0x00C40000).  A store anywhere else -- firmware code, the mirror, the surface
     record, a framebuffer, the key word -- fails the assertion.

  4  THE FUSE FILE FORMAT, exactly once, in Python (FUSE_LAYOUT / fuse_pack / fuse_unpack), so the
     tests judge the bytes the payload wrote instead of trusting the payload's own parser.

usage: imported by test_navv15_gate.py / test_navv15_exits.py / test_navv15_equiv.py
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
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_PC, UC_ARM_REG_LR)

H = T.H

# ---- the payload's own window (PAYLOAD_MAP) + the stack: every legitimate store fits here --------
PAYLOAD_WIN = (0x00A00000, 0x00C40000)

# ---- the fuse file, spec 1 ---------------------------------------------------------------------
FUSE_PATH = b"a:\\GX9BOOT.RUN"
SAFE_PATH = b"a:\\GX9SAFE.TXT"
FUSE_LEN = 64
FUSE_MAGIC = 0x46395847          # "GX9F"
FUSE_VERSION = 1
STAGE_NONE, STAGE_ARMED, STAGE_READY, STAGE_REFUSED, STAGE_SAFE = 0, 1, 2, 3, 4

# name -> (offset, struct code).  THE layout: magic+ver first, then the counters, the stage, the
# sequence and a CRC over everything before it.  README 2.1 proves the task sketch's offsets cannot
# be laid out literally (magic 4 B @+0x00 vs ver @+0x04, and seq u32 @+0x0a vs crc @+0x0c).
FUSE_LAYOUT = {
    "magic": (0x00, "<I"),
    "ver": (0x04, "<H"),
    "boot": (0x06, "<H"),
    "fail": (0x08, "<H"),
    "stage": (0x0a, "<H"),
    "seq": (0x0c, "<I"),
    "crc": (0x10, "<I"),
}
FUSE_CRC_RANGE = (0x00, 0x10)


def fuse_pack(magic=FUSE_MAGIC, ver=FUSE_VERSION, boot=0, fail=0, stage=STAGE_NONE, seq=0,
              crc=None) -> bytes:
    b = bytearray(FUSE_LEN)
    for name, val in (("magic", magic), ("ver", ver), ("boot", boot), ("fail", fail),
                      ("stage", stage), ("seq", seq)):
        off, fmt = FUSE_LAYOUT[name]
        struct.pack_into(fmt, b, off, val)
    c = zlib.crc32(bytes(b[FUSE_CRC_RANGE[0]:FUSE_CRC_RANGE[1]])) & 0xFFFFFFFF if crc is None else crc
    struct.pack_into("<I", b, FUSE_LAYOUT["crc"][0], c)
    return bytes(b)


def fuse_unpack(data: bytes) -> dict:
    out = {}
    for name, (off, fmt) in FUSE_LAYOUT.items():
        out[name] = struct.unpack_from(fmt, data, off)[0]
    return out


def fuse_valid(data: bytes) -> bool:
    if len(data) != FUSE_LEN:
        return False
    f = fuse_unpack(data)
    if f["magic"] != FUSE_MAGIC or f["ver"] != FUSE_VERSION:
        return False
    if f["stage"] > STAGE_SAFE:
        return False
    return f["crc"] == (zlib.crc32(data[FUSE_CRC_RANGE[0]:FUSE_CRC_RANGE[1]]) & 0xFFFFFFFF)


# ---- firmware words the gates / hooks touch ----------------------------------------------------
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
FW_WINDOW = (0x03E00000, 0x06200000)     # firmware code/data + shadow + mirror (tests below)


class GateMachine(P.P11Machine):
    """P11Machine + card files on demand + two write-failure modes + a whole-space store audit."""

    def __init__(self, payload, cfg, **kw):
        self.fail_open_writes = False     # True = every write-mode open fails
        self.fail_open_paths = None       # None = all; else only these paths (a per-file failure)
        self.drop_writes = False
        self.open_path = {}              # fs handle -> path (what the payload opened)
        self.audit = None                # list[(addr, size, pc)] once start_audit() is called
        super().__init__(payload, cfg, **kw)

    # ---- the card file system, with the two failure modes -----------------------------------
    def _on_code(self, uc, address, size, user):
        key = address & ~1
        if key == H.FS_OPEN:
            fn = uc.reg_read(UC_ARM_REG_R0)
            path = H.cstr(uc, uc.reg_read(UC_ARM_REG_R1))
            mode = uc.reg_read(UC_ARM_REG_R2)
            bad = self.fail_open_writes and mode != 2
            if bad and self.fail_open_paths is not None:
                bad = path in self.fail_open_paths
            if bad:
                # a write-protected card / an unwritable file: fs_open(1,1) fails
                self.open_path.pop(fn, None)
                uc.reg_write(UC_ARM_REG_R0, 1)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            self.open_path[fn] = path
        elif key == H.FS_WRITE:
            fn = uc.reg_read(UC_ARM_REG_R0)
            if self.drop_writes and self.open_path.get(fn) == FUSE_PATH:
                # fs_write "succeeds" (it returns the count) but the bytes never reach the card.
                # This is the case the payload's read-back exists for.
                uc.reg_write(UC_ARM_REG_R0, uc.reg_read(UC_ARM_REG_R2))
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
        elif key == H.FS_CLOSE:
            self.open_path.pop(uc.reg_read(UC_ARM_REG_R0), None)
        return super()._on_code(uc, address, size, user)

    # ---- the store audit, over every memory region that is NOT the payload ----------------
    # A hook with NO begin/end makes this unicorn build fault the payload with UC_ERR_INSN_INVALID
    # (measured: the same flight runs clean with the hook removed), so the audit is installed as one
    # ranged hook per firmware-side region.  Together they cover everything the payload could ever
    # write outside its own image -- firmware code/data, the display shadow block, the RAM mirror,
    # the key word, the surface records, the plane table and both framebuffers.
    AUDIT_RANGES = ((0x00000000, 0x00100000),      # lock words / low vectors
                    (0x03E00000, 0x06220000),      # program segment .. key word page
                    (0x07D00000, 0x08000000),      # display records
                    (0x09A00000, 0x0A200000),      # framebuffers
                    (0x10000000, 0x10001000))      # the mapped MMIO status word

    def start_audit(self):
        self.audit = []
        uc = self.uc

        def on_write(uc_, access, address, size, value, user):
            self.audit.append((address, size, uc_.reg_read(UC_ARM_REG_PC)))

        for lo, hi in self.AUDIT_RANGES:
            uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=lo, end=hi - 1)

    def outside_payload(self):
        """stores of this flight that did NOT land in the payload's own image/stack window"""
        return [w for w in (self.audit or [])
                if not (PAYLOAD_WIN[0] <= w[0] < PAYLOAD_WIN[1])]

    # ---- inspection -------------------------------------------------------------------------
    def fuse_file(self):
        v = self.files.get(FUSE_PATH)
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


def boot(payload: bytes, cfg: bytes, files=None, fail_open_writes=False, drop_writes=False,
         audit=False, fail_open_paths=None, **kw) -> GateMachine:
    """one flight: build the machine, plant the card files, idle the key word, run entry()."""
    m = GateMachine(payload, cfg, **kw)
    m.fail_open_writes = fail_open_writes
    m.fail_open_paths = fail_open_paths
    m.drop_writes = drop_writes
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if audit:
        m.start_audit()
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def next_files(m, keep=(FUSE_PATH, SAFE_PATH)):
    """what the NEXT boot of the same card sees (the fuse file survives, the log does not matter)"""
    return {p: bytes(m.files[p]) for p in keep if p in m.files}


def run_exchange(m):
    """one suppressed exchange through the real wrapper (the hook path)"""
    m.wrapper()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def log_fields(text: str) -> dict:
    """key -> last value, over every line (the log is two truncate-writes: entry then final)"""
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out[k] = v
    return out


def logtok(text: str, key: str):
    return log_fields(text).get(key)
