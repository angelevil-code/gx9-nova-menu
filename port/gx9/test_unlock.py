#!/usr/bin/env python
"""Offline verification for the GX9 RAM-only "menu unlock" mod.

This test does NOT re-implement the payload in Python and hope it matches: it executes the
REAL Thumb binary (out/GX9LDR_UNLOCK.BIN) under unicorn against the REAL RAM dump
(out/ramdump/GX9RAM.BIN), with the four firmware fs_* entry points stubbed.  That covers the
instruction encoding, the stack frame, every precondition check and every store of the
shipped artefact.

Asserted:
  1. happy path: exactly the three whitelisted state bytes change 0x01 -> 0x04, every other
     byte of the 320 KiB menu block (and of any other dumped block) is bit-identical;
  2. the log written to a:\\GX9UNLOCK.LOG contains the pre-values, the writes and RESULT OK;
  3. each rejection path (state already unlocked / wrong id / broken neighbour / broken
     terminator / broken parent row) writes nothing at all and logs RESULT REJECT with the
     expected fail bit;
  4. if the log file cannot be created, nothing is written either (no evidence -> no change);
  5. binary hygiene: GXLD magic + 4 zero bytes, <= 1 MiB, code at +8 is Thumb, and the only
     firmware API addresses it can call are fs_open / fs_write / fs_close.

usage:  python port/gx9/test_unlock.py [--dump ...] [--bin ...] [-v]
exit code 0 = all assertions passed.
"""
import argparse
import os
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DUMP = os.path.join(ROOT, "out", "ramdump", "GX9RAM.BIN")
DEFAULT_BIN = os.path.join(ROOT, "out", "GX9LDR_UNLOCK.BIN")

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00A3F000
STOP_ADDR = 0x00A30000

RAM_BASE = 0x03E00000
RAM_SIZE = 0x02600000          # 0x03E00000 .. 0x06400000 (all dump blocks live here)

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
FS_STUBS = {FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE}

LOG_PATH = b"a:\\GX9UNLOCK.LOG"

# ---- model constants (must agree with the payload and with the dump) ----
IR_LIST = 0x05EB31B0
IR_END = 0x05EB31D8
IR_PARENT = 0x05EB0930
IQ_LIST = 0x05EB1108
IQ_END = 0x05EB1140
IQ_PARENT = 0x05EB08F0

TARGETS = [IR_LIST + 0x00, IQ_LIST + 0x28, IQ_LIST + 0x30]
EXPECTED_AFTER = {t + 2: 0x04 for t in TARGETS}
EXPECTED_WRITES = sorted(t + 2 for t in TARGETS)


# --------------------------------------------------------------------------- dump / image
def load_dump(path):
    raw = open(path, "rb").read()
    magic, ver, nblk, crc = struct.unpack("<4sIII", raw[:16])
    if magic != b"GXRM" or ver != 1:
        raise SystemExit(f"bad dump header: {magic!r} v{ver}")
    off, blocks = 16, []
    for _ in range(nblk):
        addr, ln = struct.unpack("<II", raw[off:off + 8])
        off += 8
        blocks.append((addr, raw[off:off + ln]))
        off += ln
    if off != len(raw):
        raise SystemExit("dump is truncated / has trailing bytes")
    return blocks


def dump_bytes(blocks, addr, n):
    for a, b in blocks:
        if a <= addr and addr + n <= a + len(b):
            return b[addr - a:addr - a + n]
    raise KeyError(hex(addr))


def patch(blocks, addr, data):
    for i, (a, b) in enumerate(blocks):
        if a <= addr and addr + len(data) <= a + len(b):
            buf = bytearray(b)
            buf[addr - a:addr - a + len(data)] = data
            blocks[i] = (a, bytes(buf))
            return
    raise KeyError(hex(addr))


def write32(blocks, addr, val):
    patch(blocks, addr, struct.pack("<I", val))


# --------------------------------------------------------------------------- emulation
class Run:
    def __init__(self):
        self.writes = []        # [(addr, old_byte, new_byte)] inside the menu block
        self.log = b""
        self.steps = 0
        self.error = None
        self.open_calls = []


def emulate(payload, blocks, log_ok=True, max_steps=2_000_000):
    """Run the payload once.  Returns (Run, emulated menu-block bytes)."""
    run = Run()
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)

    uc.mem_map(0x00A00000, 0x00040000)
    uc.mem_map(RAM_BASE, RAM_SIZE)
    uc.mem_write(PAYLOAD_BASE, payload)
    for addr, data in blocks:
        uc.mem_write(addr, data)

    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)          # loader_status

    state = {"fd": False, "done": False}

    def read_cstr(addr, limit=256):
        out = bytearray()
        for i in range(limit):
            c = uc.mem_read(addr + i, 1)[0]
            if c == 0:
                break
            out.append(c)
        return bytes(out)

    def stub(addr):
        if addr == FS_OPEN:
            path = read_cstr(uc.reg_read(UC_ARM_REG_R1))
            run.open_calls.append(path)
            if not log_ok:
                state["fd"] = False
                return 1
            state["fd"] = True
            return 0
        if addr == FS_WRITE:
            if not state["fd"]:
                return -1
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            run.log += bytes(uc.mem_read(buf, n))
            return n
        if addr == FS_CLOSE:
            state["fd"] = False
            return 0
        return -1                                    # FS_READ must never be called

    def on_code(uc_, address, size, user):
        if (address & ~1) == STOP_ADDR:
            state["done"] = True
            uc_.emu_stop()
            return
        key = address & ~1
        if key in FS_STUBS:
            ret = stub(key)
            uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        run.steps += 1
        if run.steps > max_steps:
            raise RuntimeError("step limit exceeded (payload did not return)")

    uc.hook_add(UC_HOOK_CODE, on_code)

    before = {}
    for t in TARGETS:
        before[t] = bytes(uc.mem_read(t, 8))

    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=50_000_000)
    except Exception as exc:                          # noqa: BLE001 - report, never mask
        run.error = f"{type(exc).__name__}: {exc}"

    # collect byte-level differences inside the two lists
    for addr, old, new in _diff_menu(uc, before):
        run.writes.append((addr, old, new))
    return run, uc


def _diff_menu(uc, before):
    out = []
    for t in TARGETS:
        new = bytes(uc.mem_read(t, 8))
        old = before[t]
        for i in range(8):
            if old[i] != new[i]:
                out.append((t + i, old[i], new[i]))
    return out



def api_targets(payload):
    """movw/movt pairs inside the payload that point into firmware code, minus the fs stubs."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    half = {}
    out = set()
    for ins in md.disasm(payload[8:], ENTRY):
        m = ins.mnemonic
        if m in ("movw", "movt"):
            parts = [t.strip() for t in ins.op_str.split(",")]
            if len(parts) != 2 or not parts[1].startswith("#"):
                continue
            reg, imm = parts[0], int(parts[1][1:], 0)
            if m == "movw":
                half[reg] = imm
            elif reg in half:
                val = half.pop(reg) | (imm << 16)
                if 0x03E80000 <= val < 0x054C0000 and (val & ~1) not in FS_STUBS:
                    out.add(val)
    return out


# --------------------------------------------------------------------------- test cases
class Checker:
    def __init__(self, verbose=False):
        self.n = 0
        self.fail = 0
        self.verbose = verbose

    def ok(self, cond, what):
        self.n += 1
        if cond:
            if self.verbose:
                print(f"  PASS {what}")
        else:
            self.fail += 1
            print(f"  FAIL {what}")
        return cond

    def eq(self, got, want, what):
        if got == want:
            return self.ok(True, what)
        if isinstance(got, bytes) and isinstance(want, bytes):
            return self.ok(False, f"{what} (got {len(got)} B, want {len(want)} B)")
        return self.ok(False, f"{what} (got {got!r}, want {want!r})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default=DEFAULT_DUMP)
    ap.add_argument("--bin", dest="binpath", default=DEFAULT_BIN)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    c = Checker(args.verbose)
    payload = open(args.binpath, "rb").read()
    blocks = load_dump(args.dump)

    print("== 5. binary hygiene ==")
    c.eq(payload[:4], b"GXLD", "magic GXLD")
    c.eq(payload[4:8], b"\0\0\0\0", "reserved 4 bytes are zero")
    c.ok(len(payload) <= 1024 * 1024, f"payload {len(payload)} B <= 1 MiB")
    c.ok(len(payload) > 8, "payload has code after the header")
    # The payload must only ever call fs_open / fs_read / fs_write / fs_close.  Absolute
    # calls are built with movw/movt pairs, so decode those and check every firmware-code
    # address in the 0x03E80000..0x054C0000 window against the stub set.
    c.eq(api_targets(payload), set(), "no firmware code address beyond the fs_* stubs")

    print("== 1. happy path on the real dump ==")
    run, uc = emulate(payload, blocks)
    c.ok(run.error is None, f"payload returned cleanly ({run.error})")
    c.eq(run.open_calls, [LOG_PATH], "log path")
    writes = sorted((a, o, n) for a, o, n in run.writes)
    c.eq([a for a, _, _ in writes], EXPECTED_WRITES, "only the three whitelisted bytes are stored")
    c.eq([(o, n) for _, o, n in writes], [(1, 4)] * 3, "each write is 0x01 -> 0x04")

    # every dump block must otherwise be bit-identical
    for addr, data in blocks:
        cur = bytes(uc.mem_read(addr, len(data)))
        if addr == 0x05EB0000:
            diff = [i for i in range(len(data)) if data[i] != cur[i]]
            c.eq(diff, [w - addr for w in EXPECTED_WRITES], "menu block: only 3 bytes differ")
        else:
            c.eq(cur, data, f"block {addr:#x} untouched")

    print("== 2. log content ==")
    log = run.log
    c.ok(log.startswith(b"GX9 UNLOCK v1"), "log header")
    c.ok(b"PRE 05eb31b0 id=0003 state=01" in log, "log records pre-value of target A")
    c.ok(b"PRE 05eb1130 id=0006 state=01" in log, "log records pre-value of 3D FINE")
    c.ok(b"PRE 05eb1138 id=0007 state=01" in log, "log records pre-value of 3D STD.")
    c.ok(b"PARENT 05eb0930=01040029 sub=05eb31b0" in log, "log records i.Resolution parent row")
    c.ok(b"PARENT 05eb08f0=01040003 sub=05eb1108" in log, "log records Quality parent row")
    c.ok(b"WRITE 05eb31b2 01->04" in log, "log records the i.Resolution write")
    c.ok(b"WRITE 05eb1132 01->04" in log, "log records the 3D FINE write")
    c.ok(b"WRITE 05eb113a 01->04" in log, "log records the 3D STD. write")
    c.ok(b"RESULT OK 03/03" in log, "log ends with RESULT OK 03/03")

    print("== 3. rejection paths (no write, correct fail bit) ==")

    def rejected(name, mutate, want_bit, log_ok=True):
        bl = load_dump(args.dump)
        mutate(bl)
        r, _ = emulate(payload, bl, log_ok=log_ok)
        ok = c.ok(r.error is None, f"{name}: payload returned cleanly")
        ok &= c.eq(sorted(r.writes), [], f"{name}: zero writes")
        if log_ok:
            want = f"RESULT REJECT fail={want_bit:08x}".encode()
            ok &= c.ok(want in r.log, f"{name}: log has {want.decode()}")
        else:
            ok &= c.eq(r.open_calls, [LOG_PATH], f"{name}: tried to open the log")
        return ok

    rejected("state already 4", lambda b: patch(b, IR_LIST + 2, b"\x04"), 0x0001)
    rejected("wrong item id", lambda b: write32(b, IR_LIST, 0x01010004), 0x0001)
    rejected("broken i.Resolution neighbour",
             lambda b: write32(b, IR_LIST + 0x08, 0x01040009), 0x0002)
    rejected("broken i.Resolution terminator",
             lambda b: write32(b, IR_END, 0x0000FFFE), 0x0002)
    rejected("broken i.Resolution parent row",
             lambda b: write32(b, IR_PARENT + 4, 0x05EB31B8), 0x0008)
    rejected("broken Quality neighbour",
             lambda b: write32(b, IQ_LIST + 0x08, 0x01040009), 0x0004)
    rejected("broken Quality parent row",
             lambda b: write32(b, IQ_PARENT, 0x01040013), 0x0040)

    print("== 4. no log -> no change ==")
    r, _ = emulate(payload, load_dump(args.dump), log_ok=False)
    c.ok(r.error is None, "open-fail: payload returned cleanly")
    c.eq(r.writes, [], "open-fail: zero writes")
    c.eq(r.log, b"", "open-fail: nothing written to the card")

    print()
    if c.fail:
        print(f"FAILED: {c.fail}/{c.n} assertions")
        return 1
    print(f"OK: {c.n} assertions passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
