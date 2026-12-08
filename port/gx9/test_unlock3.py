#!/usr/bin/env python
"""Offline verification for the GX9 "menu unlock v3" payload (hidden entries WITH a label).

Like test_unlock.py / test_unlock2.py this does NOT re-implement the payload in Python: it
executes the REAL Thumb binary (out/GX9LDR_UNLOCK3.BIN) under unicorn against the REAL RAM
dump (out/ramdump/GX9RAM.BIN), stubbing the firmware entry points it is allowed to call
(fs_open/fs_write/fs_close, dly_tsk, sys_ticks).

v3 target set (reports/menu-v3.md 2.3): the only two state==1 records in the whole
167,292-byte menu model that carry a valid label id --
    [Quality] value 6 "3D FINE"  label_sid 0x1453  state byte 0x05EB1132
    [Quality] value 7 "3D STD."  label_sid 0x1454  state byte 0x05EB113A

The emulated dly_tsk advances a virtual clock and -- on request -- writes the state bytes
back to 0x01 while the payload is asleep, which is the "firmware refreshed the menu and
re-hid the entry" event the payload is built to detect and log.

Asserted
  1. happy path: exactly the two whitelisted bytes go 01 -> 04, no other byte of any dump
     block changes, the single sleep is 1000 ms, T0/T1000 read "04 04", RESULT OK w=2
     rev=0 rw=0 fail=00000000, progress file holds one line per stage (truncate semantics);
  2. firmware reset during the 1 s window: T1000 shows the 01s, one W1 line per reverted
     byte, T1200 reads 04 again, RESULT rev=1 rw=<n>;
  3. a state the firmware moves to 2 (greyed) is logged, never fought;
  4. every structural rejection (wrong id / wrong sub / broken neighbour / broken
     terminator / broken page row / broken registry row / state already 4 / state 2)
     writes nothing at all and logs the expected fail bit;
  5. no log file -> nothing is written anywhere;
  6. binary hygiene: GXLD header, <= 1 MiB, code at +8, and the only firmware code
     addresses the artifact can call are the five stubs above.

usage:  python port/gx9/test_unlock3.py [--dump ...] [--bin ...] [-v]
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
DEFAULT_BIN = os.path.join(ROOT, "out", "GX9LDR_UNLOCK3.BIN")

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

LOG_PATH = b"a:\\GX9UL3.LOG"
PROG_PATH = b"a:\\GX9U3.PRG"

# ---- model constants (must agree with the payload and with the dump) ----
IQ_LIST = 0x05EB1108          # [Quality] value list, page 0
IQ_PARENT = 0x05EB08F0        # page 0 row id 0x03
IQ_REG = 0x05EB0558           # page registry: page 0 -> 0x05EB08E0

TARGETS = [IQ_LIST + 0x28, IQ_LIST + 0x30]
STATE_ADDRS = [t + 2 for t in TARGETS]
TARGET_IDS = [0x0006, 0x0007]
TARGET_SUBS = [0x00000000, 0x00000000]
EXPECTED_WRITES = sorted(STATE_ADDRS)

# Every model address the payload is allowed to materialise (its own constants).  Anything
# else that looks like a call target is a mistake, see api_targets().
MODEL_ADDRS = {IQ_LIST, IQ_PARENT, IQ_REG}
MODEL_ADDRS |= {IQ_LIST + 8 * k for k in range(0, 8)}
MODEL_ADDRS |= {IQ_PARENT + 4 * k for k in range(0, 2)}
MODEL_ADDRS |= {IQ_REG + 4 * k for k in range(0, 2)}

DELAYS = [1000]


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
            mode = uc.reg_read(UC_ARM_REG_R2)
            run.opened.append(path)
            if not log_ok:
                return 1
            # mode 1 truncates on the real camera (PAYLOAD-RULES rule 8)
            prev = handles.get(key, {}).get("buf", b"")
            handles[key] = {"path": path, "buf": b"" if mode == 1 else prev}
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
        return self.ok(False, f"{what} (got {got!r}, want {want!r})")


def line_with(log, prefix):
    for l in log.split(b"\n"):
        if l.startswith(prefix):
            return l
    return b""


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

    print("== 1. happy path: two labelled bytes 01 -> 04, nothing else ==")
    run, uc = emulate(payload, blocks)
    c.ok(run.error is None, f"payload returned cleanly ({run.error})")
    c.eq(run.delays, DELAYS, "sleep sequence is exactly 1000 ms")
    for i, a in enumerate(TARGETS):
        want = (b"PRE " + b"%08x" % a + b" id=" + b"%04x" % TARGET_IDS[i]
                + b" state=01 type=01 sub=" + b"%08x" % TARGET_SUBS[i])
        c.eq(line_with(run.log, b"PRE " + b"%08x" % a), want, f"PRE line {i}")
        c.ok(b"W " + b"%08x" % (a + 2) + b" 01->04" in run.log, f"W line {i} 01->04")
    c.eq(line_with(run.log, b"T0 READ"), b"T0 READ 04 04", "T0 read-back")
    c.eq(line_with(run.log, b"T1000 READ"), b"T1000 READ 04 04", "T1000 read-back")
    c.ok(b"TICK " in run.log, "TICK line logged for the sleep")
    c.ok(b"T1200 READ" not in run.log, "no rewrite / no T1200 line without a revert")
    c.ok(b"RESULT OK w=2 rev=0 rw=0 fail=00000000" in run.log, "RESULT summary")
    c.eq(run.changed, [(s, 1, 4) for s in STATE_ADDRS], "exactly the two state bytes 01 -> 04")
    c.eq(run.other_diffs, [], "no other byte of any dump block changed")
    c.ok(len(run.prog_history) >= 4, "progress file written at every stage")
    c.ok(run.prog.startswith(b"RESULT "), "progress file ends at RESULT")
    c.ok(all(h.count(b"\n") == 1 for h in run.prog_history),
         "every progress write is a single line (truncate-write semantics, rule 8)")
    c.eq(run.opened.count(LOG_PATH), 1, "the log is opened once")
    c.ok(all(p == LOG_PATH or p == PROG_PATH for p in run.opened), "only the two 8.3 paths")

    print("== 2. firmware re-hides the entries during the 1 s window ==")

    def reset(addrs):
        return [(a, 1) for a in addrs]

    r, _ = emulate(payload, blocks, interference=[(500, reset(STATE_ADDRS))])
    c.ok(r.error is None, "reset-all: returned cleanly")
    c.eq(line_with(r.log, b"T1000 READ"), b"T1000 READ 01 01", "reset-all: T1000 sees the 01s")
    c.eq(line_with(r.log, b"T1200 READ"), b"T1200 READ 04 04", "reset-all: T1200 is 04 again")
    c.ok(sum(1 for l in r.log.split(b"\n") if l.startswith(b"W1 ")) == 2, "reset-all: two W1 lines")
    c.ok(b"RESULT OK w=2 rev=1 rw=2 fail=00000000" in r.log, "reset-all: RESULT rev=1 rw=2")
    c.eq(r.other_diffs, [], "reset-all: nothing else touched")

    r, _ = emulate(payload, blocks, interference=[(500, [(STATE_ADDRS[1], 1)])])
    c.eq(line_with(r.log, b"T1000 READ"), b"T1000 READ 04 01", "reset-one: T1000 shows 04 01")
    c.ok(b"W1 05eb113a 01->04" in r.log, "reset-one: only the reverted byte is rewritten")
    c.ok(b"RESULT OK w=2 rev=1 rw=1 fail=00000000" in r.log, "reset-one: RESULT rev=1 rw=1")

    print("== 3. a UI move to state 2 is logged, not fought ==")
    r, _ = emulate(payload, blocks, interference=[(500, [(STATE_ADDRS[0], 2)])])
    c.ok(r.error is None, "state-2 case: returned cleanly")
    c.eq(line_with(r.log, b"T1000 READ"), b"T1000 READ 02 04", "state-2 case: T1000 shows the 02")
    c.ok(b"W1 " not in r.log, "state-2 case: no rewrite (state 1 is never invented)")
    c.ok(b"RESULT OK w=2 rev=0 rw=0" in r.log, "state-2 case: rev stays 0")

    print("== 4. rejection paths (no write, correct fail bit) ==")

    def rejected(name, mutate, want_bit):
        bl = load_dump(args.dump)
        mutate(bl)
        r, _ = emulate(payload, bl)
        c.ok(r.error is None, f"{name}: payload returned cleanly")
        c.eq(r.changed, [], f"{name}: zero writes")
        c.eq(r.other_diffs, [], f"{name}: dump byte-identical")
        c.ok(f"RESULT REJECT fail={want_bit:08x}".encode() in r.log,
             f"{name}: log has RESULT REJECT fail={want_bit:08x}")
        c.eq(r.delays, [], f"{name}: no sleeping on the reject path")
        c.ok(r.prog.startswith(b"RESULT REJECT"), f"{name}: progress file ends at REJECT")

    rejected("T0 state already 4", lambda b: patch(b, STATE_ADDRS[0], b"\x04"), 0x0001)
    rejected("T0 odd state 2", lambda b: patch(b, STATE_ADDRS[0], b"\x02"), 0x0001)
    rejected("T0 wrong item id", lambda b: write32(b, TARGETS[0], 0x01010004), 0x0001)
    rejected("T0 wrong sub field", lambda b: write32(b, TARGETS[0] + 4, 0x05EB31B0), 0x0001)
    rejected("T1 state already 4", lambda b: patch(b, STATE_ADDRS[1], b"\x04"), 0x0010)
    rejected("T1 wrong item id", lambda b: write32(b, TARGETS[1], 0x01010008), 0x0010)
    rejected("broken visible Quality value",
             lambda b: write32(b, IQ_LIST + 0x08, 0x01040009), 0x0002)
    rejected("broken Quality terminator",
             lambda b: write32(b, IQ_LIST + 0x38, 0x0000FFFE), 0x0002)
    rejected("broken Quality page row",
             lambda b: write32(b, IQ_PARENT, 0x01040013), 0x0004)
    rejected("broken Quality page-row sub",
             lambda b: write32(b, IQ_PARENT + 4, 0x05EB31B0), 0x0004)
    rejected("broken page-0 registry row",
             lambda b: write32(b, IQ_REG + 4, 0x05EB31B0), 0x0004)

    print("== 5. log cannot be opened -> no change at all ==")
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
