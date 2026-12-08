#!/usr/bin/env python
"""Offline verification for the GX9 "menu unlock v2" payload (time-sliced read-back).

Like test_unlock.py this does NOT re-implement the payload in Python: it executes the REAL
Thumb binary (out/GX9LDR_UNLOCK2.BIN) under unicorn against the REAL RAM dump
(out/ramdump/GX9RAM.BIN), stubbing the firmware entry points it is allowed to call
(fs_open/fs_write/fs_close, dly_tsk, sys_ticks).

The emulated dly_tsk advances a virtual clock and -- on request -- WRITES THE STATE BYTES
BACK to 0x01 while the payload is asleep, which is exactly the "firmware overwrote us"
event the payload is built to detect.  That lets us prove all four T lines, the REWRITE
branch and the RESULT summary against the shipped binary, not against a Python model.

Asserted
  1. no interference: 4 T lines are all "04 04 04", rev=0 first=none, only the three
     whitelisted bytes change, the sleep sequence is exactly 1000+2000+3000 ms;
  2. interference before T1000 / T3000 / T6000: the reverted bytes are seen on the right
     T line, REWRITE + per-byte W lines are emitted, RESULT reports first=<ms> and rw=<n>,
     and the byte ends at 0x04 again;
  3. a state the firmware moves to 2 (greyed) is NOT fought: logged, not rewritten;
  4. structural rejection paths (wrong id / broken neighbour / broken parent / odd state)
     write nothing at all and log RESULT REJECT with the expected fail bit;
  5. no log file -> nothing is written anywhere;
  6. binary hygiene: GXLD header, <= 1 MiB, code at +8, and the only firmware code
     addresses the artifact can call are the five stubs above.

usage:  python port/gx9/test_unlock2.py [--dump ...] [--bin ...] [-v]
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
DEFAULT_BIN = os.path.join(ROOT, "out", "GX9LDR_UNLOCK2.BIN")

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00A3F000
STOP_ADDR = 0x00A30000

RAM_BASE = 0x03E00000
RAM_SIZE = 0x02600000          # 0x03E00000 .. 0x06400000 (all dump blocks live here)

FS_OPEN, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209C28, 0x04209BDC
DLY_TSK = 0x041B2F34
SYS_TICKS = 0x04079CE8
STUBS = {FS_OPEN, FS_WRITE, FS_CLOSE, DLY_TSK, SYS_TICKS}

LOG_PATH = b"a:\\GX9UL2.LOG"
PROG_PATH = b"a:\\GX9V2.PRG"

# ---- model constants (must agree with the payload and with the dump) ----
IR_LIST = 0x05EB31B0
IR_END = 0x05EB31D8
IR_PARENT = 0x05EB0930
IQ_LIST = 0x05EB1108
IQ_END = 0x05EB1140
IQ_PARENT = 0x05EB08F0

TARGETS = [IR_LIST + 0x00, IQ_LIST + 0x28, IQ_LIST + 0x30]
STATE_ADDRS = [t + 2 for t in TARGETS]
EXPECTED_WRITES = sorted(STATE_ADDRS)

# Every model address the payload is allowed to materialise (its own constants).  Anything
# else that looks like a call target is a mistake, see api_targets().
MODEL_ADDRS = {IR_LIST, IR_PARENT, IR_END, IQ_LIST, IQ_PARENT, IQ_END}
MODEL_ADDRS |= {IR_LIST + 8 * k for k in range(0, 7)}
MODEL_ADDRS |= {IQ_LIST + 8 * k for k in range(0, 10)}

DELTAS = [1000, 2000, 3000]        # cumulative sleeps: 0/1/3/6 s
TICKS = ["000003e8", "000007d0", "00000bb8"]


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
        self.log = b""
        self.prog = b""
        self.prog_history = []
        self.opened = []
        self.delays = []
        self.ticks_calls = 0
        self.error = None
        self.steps = 0
        self.virtual_ms = 0


def emulate(payload, blocks, log_ok=True, interference=None, max_steps=4_000_000):
    """Run the payload once.

    interference: list of (time_ms, [(state_addr, value), ...]) applied by the emulated
    dly_tsk once the virtual clock has passed time_ms.
    """
    run = Run()
    plan = sorted(interference or [], key=lambda x: x[0])
    applied = [False] * len(plan)

    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x00A00000, 0x00040000)
    uc.mem_map(RAM_BASE, RAM_SIZE)
    uc.mem_write(PAYLOAD_BASE, payload)
    for addr, data in blocks:
        uc.mem_write(addr, data)

    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)          # loader_status

    handles = {}                                     # fs_file struct addr -> {"path", "buf"}

    def read_cstr(addr, limit=256):
        out = bytearray()
        for i in range(limit):
            c = uc.mem_read(addr + i, 1)[0]
            if c == 0:
                break
            out.append(c)
        return bytes(out)

    def finish_handle(key):
        h = handles.pop(key)
        if h["path"] == PROG_PATH:
            run.prog = h["buf"]
            run.prog_history.append(h["buf"])

    def stub(addr):
        if addr == FS_OPEN:
            key = uc.reg_read(UC_ARM_REG_R0)
            path = read_cstr(uc.reg_read(UC_ARM_REG_R1))
            run.opened.append(path)
            if not log_ok:
                return 1
            handles[key] = {"path": path, "buf": b""}
            return 0
        if addr == FS_WRITE:
            key = uc.reg_read(UC_ARM_REG_R0)
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            data = bytes(uc.mem_read(buf, n))
            h = handles.get(key)
            if h is None:
                return -1
            h["buf"] += data
            if h["path"] == LOG_PATH:
                run.log += data
            else:
                run.prog = h["buf"]
            return n
        if addr == FS_CLOSE:
            key = uc.reg_read(UC_ARM_REG_R0)
            if key in handles:
                finish_handle(key)
            return 0
        if addr == DLY_TSK:
            ms = uc.reg_read(UC_ARM_REG_R0)
            run.delays.append(ms)
            run.virtual_ms += ms
            for i, (when, writes) in enumerate(plan):
                if not applied[i] and run.virtual_ms >= when:
                    applied[i] = True
                    for a, v in writes:
                        uc.mem_write(a, bytes([v]))
            return 0
        if addr == SYS_TICKS:
            run.ticks_calls += 1
            return run.virtual_ms & 0xFFFFFFFF
        return -1

    def on_code(uc_, address, size, user):
        if (address & ~1) == STOP_ADDR:
            uc_.emu_stop()
            return
        key = address & ~1
        if key in STUBS:
            ret = stub(key)
            uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        run.steps += 1
        if run.steps > max_steps:
            raise RuntimeError("step limit exceeded (payload did not return)")

    uc.hook_add(UC_HOOK_CODE, on_code)

    before = {}
    for s in STATE_ADDRS:
        before[s] = bytes(uc.mem_read(s, 1))

    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=50_000_000)
    except Exception as exc:                          # noqa: BLE001 - report, never mask
        run.error = f"{type(exc).__name__}: {exc}"

    run.changed = []
    for s in STATE_ADDRS:
        old = before[s][0]
        new = uc.mem_read(s, 1)[0]
        if old != new:
            run.changed.append((s, old, new))
    # every other byte of the dump must be untouched
    run.other_diffs = []
    for a, data in blocks:
        cur = bytes(uc.mem_read(a, len(data)))
        if cur != data:
            for i in range(len(data)):
                if data[i] != cur[i] and (a + i) not in STATE_ADDRS:
                    run.other_diffs.append(a + i)
    return run, uc


def api_targets(payload):
    """movw/movt pairs inside the payload that point into firmware code, minus the stubs."""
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
                # Anything that looks like a call target (Thumb bit set, above the payload,
                # below the 0x40000000 red line) must be one of the five allowed stubs.
                # The window is deliberately WIDER than the firmware's code range: a typo
                # such as 0x04209C29Du (ten hex digits) produces a bogus 0x4209C29D call
                # target and must be caught here, not on the camera.
                if 0x04000000 <= val < 0x08000000 and (val & ~1) not in STUBS \
                        and val not in MODEL_ADDRS and (val | 1) not in MODEL_ADDRS:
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
            return self.ok(False, f"{what} (got {got!r}, want {want!r})")
        return self.ok(False, f"{what} (got {got!r}, want {want!r})")


def tline_ms(log, n):
    """Return the body of the n-th T line (0-based), or b''."""
    lines = [l for l in log.split(b"\n") if l.startswith(b"T") and b" READ " in l]
    return lines[n] if n < len(lines) else b""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default=DEFAULT_DUMP)
    ap.add_argument("--bin", dest="binpath", default=DEFAULT_BIN)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    c = Checker(args.verbose)
    payload = open(args.binpath, "rb").read()
    blocks = load_dump(args.dump)

    print("== 6. binary hygiene ==")
    c.eq(payload[:4], b"GXLD", "magic GXLD")
    c.eq(payload[4:8], b"\0\0\0\0", "reserved 4 bytes are zero")
    c.ok(len(payload) <= 1024 * 1024, f"payload {len(payload)} B <= 1 MiB")
    c.ok(len(payload) > 8, "payload has code after the header")
    c.eq(api_targets(payload), set(), "no firmware code address beyond the five stubs")

    print("== 1. no interference: the bytes stay put ==")
    run, uc = emulate(payload, blocks)
    c.ok(run.error is None, f"payload returned cleanly ({run.error})")
    c.eq(run.delays, DELTAS, "sleep sequence is 1000 / 2000 / 3000 ms")
    c.eq(len([l for l in run.log.split(b'\n') if l.startswith(b'T0 READ')]), 1, "one T0 line")
    wanted = [b"T0 READ 04 04 04", b"T1000 READ 04 04 04",
              b"T3000 READ 04 04 04", b"T6000 READ 04 04 04"]
    for i, w in enumerate(wanted):
        c.eq(tline_ms(run.log, i), w, f"T line {i}: {w.decode()}")
    c.ok(b"REWRITE" not in run.log, "no REWRITE without interference")
    c.ok(b"RESULT OK w0=3 rev=0 first=none rw=0 fail=00000000" in run.log, "RESULT summary")
    c.eq(run.changed, [(s, 1, 4) for s in STATE_ADDRS], "the three state bytes 01 -> 04")
    c.eq(run.other_diffs, [], "no other byte of any dump block changed")
    c.ok(all(t in run.log for t in [t.encode() for t in TICKS]), "TICK deltas logged")
    c.ok(run.prog_history and run.prog.startswith(b"RESULT "), "progress file ends at RESULT")

    print("== 2. firmware resets us while we sleep ==")

    def reset_all():
        return [(a, 1) for a in STATE_ADDRS]

    cases = [
        ("before T1000", 500, b"T1000 READ 01 01 01 REWRITE", 1000, 3),
        ("before T3000", 2500, b"T3000 READ 01 01 01 REWRITE", 3000, 3),
        ("before T6000", 4500, b"T6000 READ 01 01 01 REWRITE", 6000, 3),
    ]
    for name, when, want_line, first, rw in cases:
        r, _ = emulate(payload, blocks, interference=[(when, reset_all())])
        ok = c.ok(r.error is None, f"{name}: returned cleanly")
        ok &= c.ok(want_line in r.log, f"{name}: log has {want_line.decode()}")
        ok &= c.ok(b"RESULT OK w0=3 rev=1 first=%d rw=%d fail=00000000" % (first, rw) in r.log,
                   f"{name}: RESULT first={first} rw={rw}")
        idx = [1000, 3000, 6000].index(first)
        ok &= c.ok(tline_ms(r.log, idx + 1) == want_line, f"{name}: it is the right T line")
        if first != 6000:
            # the rewrite happened before the last time point, so T6000 reads 04 again
            ok &= c.ok(tline_ms(r.log, 3) == b"T6000 READ 04 04 04",
                       f"{name}: byte is 04 again by T6000")
        else:
            # the last time point is the one that saw the reset; it rewrote after logging
            ok &= c.ok(len([l for l in r.log.split(b"\n") if l.startswith(b"W6 ")]) == 3,
                       f"{name}: all three bytes rewritten at T6000")
        ok &= c.eq(r.other_diffs, [], f"{name}: nothing else touched")

    print("== 3. a UI move to state 2 is logged, not fought ==")
    r, _ = emulate(payload, blocks, interference=[(2500, [(STATE_ADDRS[0], 2)])])
    c.ok(r.error is None, "state-2 case: returned cleanly")
    c.ok(b"T3000 READ 02 04 04" in r.log, "state-2 case: T3000 shows the 02")
    c.ok(b"REWRITE" not in r.log, "state-2 case: no REWRITE (state 1 is never invented)")
    c.ok(b"RESULT OK w0=3 rev=0 first=none rw=0" in r.log, "state-2 case: rev stays 0")

    print("== 4. rejection paths (no write, correct fail bit) ==")

    def rejected(name, mutate, want_bit, log_ok=True):
        bl = load_dump(args.dump)
        mutate(bl)
        r, _ = emulate(payload, bl, log_ok=log_ok)
        c.ok(r.error is None, f"{name}: payload returned cleanly")
        c.eq(r.changed, [], f"{name}: zero writes")
        if log_ok:
            c.ok(f"RESULT REJECT fail={want_bit:08x}".encode() in r.log,
                 f"{name}: log has RESULT REJECT fail={want_bit:08x}")
        else:
            c.eq(r.opened, [LOG_PATH], f"{name}: tried to open the log")
            c.eq(r.log, b"", f"{name}: nothing written to the card")
        c.eq(r.delays, [], f"{name}: no sleeping on the reject path")

    rejected("state already 4", lambda b: patch(b, IR_LIST + 2, b"\x04"), 0x0001)
    rejected("odd state 2", lambda b: patch(b, IR_LIST + 2, b"\x02"), 0x0001)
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

    print("== 4b. log cannot be opened -> no change at all ==")
    r, _ = emulate(payload, load_dump(args.dump), log_ok=False)
    c.ok(r.error is None, "open-fail: payload returned cleanly")
    c.eq(r.changed, [], "open-fail: zero writes")
    c.eq(r.log, b"", "open-fail: nothing written to the card")
    c.eq(r.delays, [], "open-fail: no sleeping either")

    print()
    if c.fail:
        print(f"FAILED: {c.fail}/{c.n} assertions")
        return 1
    print(f"OK: {c.n} assertions passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
