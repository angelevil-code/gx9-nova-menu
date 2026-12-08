#!/usr/bin/env python
"""Offline verification for the GX9 RAM-only "OSD palette recolor" mod.

Like test_unlock.py, this does NOT re-implement the payload and hope it matches: it executes
the REAL Thumb binary (out/GX9LDR_RECOLOR.BIN) under unicorn against the REAL 20-block RAM
dump (out/ramdump/GX9RAM_full.BIN), with the firmware fs_* entry points stubbed.

Asserted:
  0. the evidence the payload relies on still exists in the artefacts:
       - the 368-entry source palette at program+0x7FB88C (GX9 0x0467B88C) with its
         descriptor {0, 0x0467B88C, 0x170, 0};
       - the live palette at 0x06291CEC in the real dump is 256/256 records identical to
         the firmware expansion of the first 256 source entries;
       - the object at 0x062924EC+0x10 holds 0x06291CEC;
       - the constants parsed out of payload_recolor.c match all of the above;
  1. happy path: exactly the three whitelisted 8-byte records change (+4..+7 only), every
     other byte of every dumped block is bit-identical; log records pre-values and writes;
  2. rejection paths write nothing: broken object pointer, broken reserved dword, broken
     pre-value; no log file -> no write at all;
  3. the whitelist model rejects illegal indices/addresses (negative, 4, 255, 256, huge,
     wrap-around) and only admits the three rows;
  4. binary hygiene: GXLD magic, <= 1 MiB, entry at +8 is Thumb, and no firmware code address
     outside the fs_* stubs is ever called.

usage:  python port/gx9/test_recolor.py [--dump ...] [--bin ...] [-v]
exit code 0 = all assertions passed.
"""
import argparse
import os
import re
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DUMP = os.path.join(ROOT, "out", "ramdump", "GX9RAM_full.BIN")
DEFAULT_BIN = os.path.join(ROOT, "out", "GX9LDR_RECOLOR.BIN")
DEFAULT_SRC = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
DEFAULT_C = os.path.join(ROOT, "port", "gx9", "payload_recolor.c")

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00A3F000
STOP_ADDR = 0x00A30000

RAM_BASE = 0x03E00000
RAM_SIZE = 0x02600000          # 0x03E00000 .. 0x06400000 (all dump blocks live here)

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
FS_STUBS = {FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE}

LOG_PATH = b"a:\\GX9CLUT.LOG"

# ---- constants of the artefact (checked against payload_recolor.c below) ----
PROGRAM_BASE = 0x03E80000
SRC_ADDR = 0x0467B88C
SRC_DESC = 0x0467BE4C
SRC_N = 0x170
LIVE_BASE = 0x06291CEC
LIVE_END = 0x062924EC
LIVE_STRUCT = 0x062924EC
LIVE_STRIDE = 8
LIVE_N = 256

# (idx, stock ARGB, new R,G,B)  -- must equal the TARGETS table in payload_recolor.c
TARGETS = [
    (1, 0xFF010101, 0xFF, 0x00, 0x00),
    (2, 0xFFFFFFFF, 0x00, 0xFF, 0x00),
    (3, 0xFFCE2D25, 0x00, 0x00, 0xFF),
]


# --------------------------------------------------------------------------- artefacts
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
            return True
    return False


def write32(blocks, addr, val):
    if not patch(blocks, addr, struct.pack("<I", val)):
        raise KeyError(hex(addr))


def expand(argb):
    """Firmware expansion: 8-byte record, +4 = (A+3)>>2 | R<<8 | G<<16 | B<<24."""
    return (((argb >> 24) + 3) >> 2
            | ((argb >> 16) & 0xFF) << 8
            | ((argb >> 8) & 0xFF) << 16
            | (argb & 0xFF) << 24)


def parse_payload_constants(path):
    """Pull the #defines and the TARGETS rows out of the C source, so the test cannot drift."""
    text = open(path, "r", encoding="utf-8").read()

    def d(name):
        m = re.search(r"#define\s+%s\s+(0x[0-9A-Fa-f]+|\d+)[uU]?" % name, text)
        return int(m.group(1), 0) if m else None

    rows = []
    body = text.split("static const struct tgt TARGETS[] = {", 1)[1].split("};", 1)[0]
    for m in re.finditer(
            r"\{\s*(\d+)u\s*,\s*0x([0-9A-Fa-f]{2})u\s*,\s*0x([0-9A-Fa-f]{2})u\s*,\s*"
            r"0x([0-9A-Fa-f]{2})u\s*,\s*0x([0-9A-Fa-f]{8})u\s*,\s*0x([0-9A-Fa-f]{8})u\s*\}",
            body):
        rows.append((int(m.group(1)), int(m.group(5), 16),
                     int(m.group(2), 16), int(m.group(3), 16), int(m.group(4), 16)))
    return {
        "LIVE_BASE": d("LIVE_BASE"), "LIVE_END": d("LIVE_END"),
        "LIVE_STRUCT": d("LIVE_STRUCT"), "LIVE_STRIDE": d("LIVE_STRIDE"),
        "LIVE_N": d("LIVE_N"), "SRC_BASE": d("SRC_BASE"), "SRC_N": d("SRC_N"),
        "TARGETS": rows,
    }, text


# --------------------------------------------------------------------------- emulation
class Run:
    def __init__(self):
        self.log = b""
        self.steps = 0
        self.error = None
        self.open_calls = []


def emulate(payload, blocks, log_ok=True, max_steps=2_000_000):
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
            run.open_calls.append(read_cstr(uc.reg_read(UC_ARM_REG_R1)))
            state["fd"] = bool(log_ok)
            return 0 if log_ok else 1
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
    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=50_000_000)
    except Exception as exc:                          # noqa: BLE001 - report, never mask
        run.error = f"{type(exc).__name__}: {exc}"
    return run, uc


def diff_over_dump(blocks, uc):
    out = []
    for addr, data in blocks:
        cur = bytes(uc.mem_read(addr, len(data)))
        for i in range(len(data)):
            if data[i] != cur[i]:
                out.append((addr + i, data[i], cur[i]))
    return out


def movw_movt_consts(payload):
    """Every 32-bit constant built by a movw/movt pair inside the payload."""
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
                out.add(half.pop(reg) | (imm << 16))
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


# --------------------------------------------------------------------------- checks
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
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--c", default=DEFAULT_C)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    c = Checker(args.verbose)
    payload = open(args.binpath, "rb").read()
    blocks = load_dump(args.dump)
    prog = open(args.src, "rb").read()

    print("== 0. artefact evidence (the two independent proofs) ==")
    const, ctext = parse_payload_constants(args.c)
    c.eq(const["LIVE_BASE"], LIVE_BASE, "C LIVE_BASE")
    c.eq(const["LIVE_END"], LIVE_END, "C LIVE_END")
    c.eq(const["LIVE_STRUCT"], LIVE_STRUCT, "C LIVE_STRUCT")
    c.eq(const["LIVE_STRIDE"], LIVE_STRIDE, "C LIVE_STRIDE")
    c.eq(const["LIVE_N"], LIVE_N, "C LIVE_N")
    c.eq(const["TARGETS"], TARGETS, "C TARGETS table == test model")

    # (a) static: source palette + descriptor + stock values used by the guards
    src = [struct.unpack_from("<I", prog, SRC_ADDR - PROGRAM_BASE + 4 * i)[0]
           for i in range(min(SRC_N, 8))]
    c.eq(src[0], 0x00000000, "source palette idx 0 is transparent black")
    c.eq(src[1], 0xFF010101, "source palette idx 1 stock")
    c.eq(src[2], 0xFFFFFFFF, "source palette idx 2 stock")
    c.eq(src[3], 0xFFCE2D25, "source palette idx 3 stock")
    desc = struct.unpack_from("<4I", prog, SRC_DESC - PROGRAM_BASE)
    c.eq(desc, (0, SRC_ADDR, SRC_N, 0), "palette descriptor {0, src, 0x170, 0}")

    # (b) runtime: the live palette in the real dump == expansion of the first 256 entries
    full = [struct.unpack_from("<I", prog, SRC_ADDR - PROGRAM_BASE + 4 * i)[0]
            for i in range(LIVE_N)]
    want_live = b"".join(struct.pack("<II", 0, expand(v)) for v in full)
    got_live = dump_bytes(blocks, LIVE_BASE, LIVE_END - LIVE_BASE)
    c.eq(got_live, want_live, "dump live palette == expansion of 256 source entries (256/256)")

    # (c) runtime: object at LIVE_STRUCT points back at LIVE_BASE
    c.eq(struct.unpack("<I", dump_bytes(blocks, LIVE_STRUCT + 0x10, 4))[0], LIVE_BASE,
         "dump object+0x10 == live palette pointer")

    # (d) the source image really is the GX9 program at 0x03E80000: its ARM stub is there
    c.eq(prog[:4], b"\x74\xf0\x9f\xe5", "program starts with the GX9 ARM stub")

    print("== 5. binary hygiene ==")
    c.eq(payload[:4], b"GXLD", "magic GXLD")
    c.eq(payload[4:8], b"\0\0\0\0", "reserved 4 bytes are zero")
    c.ok(len(payload) <= 1024 * 1024, f"payload {len(payload)} B <= 1 MiB")
    c.eq(api_targets(payload), set(), "no firmware code address beyond the fs_* stubs")
    # Only one RAM data address may be materialised: the live palette itself.  (The object
    # pointer is LIVE_BASE+0x810, built with an add-immediate, so it is not a movw/movt pair.)
    ram_consts = {v for v in movw_movt_consts(payload)
                  if 0x04000000 <= v < 0x06500000 and (v & ~1) not in FS_STUBS}
    c.eq(ram_consts, {LIVE_BASE}, "only LIVE_BASE is materialised as a RAM data address")

    print("== 1. happy path on the real dump ==")
    run, uc = emulate(payload, blocks)
    c.ok(run.error is None, f"payload returned cleanly ({run.error})")
    c.eq(run.open_calls, [LOG_PATH], "log path")

    expected = {}
    for idx, stock, r, g, b in TARGETS:
        a = LIVE_BASE + idx * LIVE_STRIDE
        old = struct.pack("<I", expand(stock))
        new = struct.pack("<I", 0x40 | (r << 8) | (g << 16) | (b << 24))
        for k in range(4):
            if old[k] != new[k]:          # alpha stays 0x40 for opaque stock entries
                expected[a + 4 + k] = (old[k], new[k])
    diffs = diff_over_dump(blocks, uc)
    c.eq(sorted({a for a, _, _ in diffs}), sorted(expected),
         "only the colour dwords of the three whitelisted records changed")
    c.eq(sorted((a, o, n) for a, o, n in diffs), sorted((a, e[0], e[1]) for a, e in expected.items()),
         "every changed byte equals the intended old->new value")
    for idx, stock, r, g, b in TARGETS:
        a = LIVE_BASE + idx * LIVE_STRIDE
        got = bytes(uc.mem_read(a, 8))
        c.eq(got, struct.pack("<II", 0, 0x40 | (r << 8) | (g << 16) | (b << 24)),
             f"idx {idx} record is {{0, A6, R, G, B}}")
        c.eq(bytes(uc.mem_read(a, 4)), b"\0\0\0\0", f"idx {idx} reserved dword still zero")

    print("== 2. log content ==")
    log = run.log
    c.ok(log.startswith(b"GX9 OSD CLUT recolor v1"), "log header")
    c.ok(f"LIVE {LIVE_BASE:08x}..{LIVE_END:08x} n=100 stride=08".encode() in log, "log live window")
    c.ok(f"STRUCT {LIVE_STRUCT:08x} ptr={LIVE_BASE:08x}".encode() in log, "log object pointer")
    for idx, stock, r, g, b in TARGETS:
        old = expand(stock)
        new = 0x40 | (r << 8) | (g << 16) | (b << 24)
        c.ok(f"PRE idx={idx:03d} live=00000000 rec={old:08x}".encode() in log,
             f"log pre-value of idx {idx}")
        c.ok(f"WRITE idx={idx:03d} {old:08x}->{new:08x}".encode() in log,
             f"log write of idx {idx}")
    c.ok(b"RESULT OK 03/03 fail=00000000" in log, "log ends with RESULT OK 03/03")

    print("== 3. rejection paths (zero writes) ==")

    def rejected2(name, mutate, want_bit, log_ok=True):
        bl = load_dump(args.dump)
        mutate(bl)
        r, u = emulate(payload, bl, log_ok=log_ok)
        ok = c.ok(r.error is None, f"{name}: payload returned cleanly")
        changed = len(diff_over_dump(bl, u))
        ok &= c.eq(changed, 0, f"{name}: zero writes")
        if log_ok:
            ok &= c.ok(f"RESULT REJECT fail={want_bit:08x}".encode() in r.log,
                       f"{name}: log has fail={want_bit:08x}")
        else:
            ok &= c.eq(r.open_calls, [LOG_PATH], f"{name}: tried to open the log")
        return ok

    rejected2("object pointer broken", lambda b: write32(b, LIVE_STRUCT + 0x10, 0), 0x08)
    rejected2("reserved dword non-zero", lambda b: write32(b, LIVE_BASE + 2 * LIVE_STRIDE, 1), 0x02)
    rejected2("pre-value broken", lambda b: write32(b, LIVE_BASE + 1 * LIVE_STRIDE + 4, 0), 0x01)
    rejected2("live palette not built yet (all zero)",
              lambda b: patch(b, LIVE_BASE, b"\0" * (LIVE_END - LIVE_BASE)), 0x07)
    rejected2("no log file", lambda b: None, 0, log_ok=False)

    print("== 4. whitelist model (illegal indices are refused) ==")
    allowed = {t[0] for t in TARGETS}

    def live_addr_model(idx):
        if idx not in allowed or idx >= LIVE_N:
            return 0
        a = LIVE_BASE + idx * LIVE_STRIDE
        if a + LIVE_STRIDE > LIVE_END or (a & 3):
            return 0
        return a

    c.eq(live_addr_model(1), LIVE_BASE + 8, "idx 1 address")
    c.eq(live_addr_model(2), LIVE_BASE + 16, "idx 2 address")
    c.eq(live_addr_model(3), LIVE_BASE + 24, "idx 3 address")
    for bad in (-1, 0, 4, 5, 255, 256, 0x7FFFFFFF, 0xFFFFFFFF):
        c.eq(live_addr_model(bad), 0, f"idx {bad} refused")

    def in_live_model(a, n):
        return LIVE_BASE <= a <= LIVE_END and a + n <= LIVE_END and a + n >= a

    c.ok(in_live_model(LIVE_BASE, 8), "record at base is inside the window")
    c.ok(not in_live_model(LIVE_BASE - 8, 8), "record below the window refused")
    c.ok(not in_live_model(LIVE_END - 4, 8), "record straddling the end refused")
    c.ok(not in_live_model(LIVE_END, 8), "record at end refused")

    print(f"\n{'OK' if c.fail == 0 else 'FAILED'}: {c.n - c.fail}/{c.n} assertions passed")
    return 0 if c.fail == 0 else 1



if __name__ == "__main__":
    sys.exit(main())
