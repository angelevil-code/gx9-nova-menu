#!/usr/bin/env python3
"""test_navsub_unicorn.py -- run the REAL payload (out/GX9LDR_NAVSUB.BIN) under unicorn against
the REAL GX9 firmware bytes and the REAL hardware RAM dump, and prove the whole contract.

What is emulated
----------------
  * the payload is the actual linked binary, executed instruction by instruction;
  * the camera RAM is the GXRM hardware dump (out/ramdump/GX9RAM_full.BIN): page 0's row table,
    the 0x7C row, eep+0x88, mirror+0x3910 and the success latch are the bytes the camera had;
  * the gate 0x0413F890 is the REAL firmware code (it is a pure function: lookup + available);
  * the level-2 dispatcher 0x04270042 is replaced by a mock that implements the documented contract:
    gate (row -> sub -> value state 4) and, for item 0x7C, the case body's two behaviours --
    values 1/7 are screen commands, every other value writes bit0 into bit9 of 0x03EAF088 and
    0x0613B5A0, then sets the success latch 0x061293F8 = 1.  The mock records the EXACT G_BLOCK the
    payload presented, so the page/item/value/level/table are audited from the camera side.
  * a separate section runs the REAL dispatcher bytes and the REAL success-tail function
    0x41AFE5E, proving the latch address and the eep bit9 destination without any mock.

Scenarios
  N0  the image: GXLD, entry, tokens, one store helper, no display/hook constants.
  N1  SUB0 absent (default 0): read-only baseline, ZERO writes, gate_pre 0.
  N2  SUB0=0 cards: clean, dirty hole, bad row, pre_ok -> zero writes and the right abort.
  N3  SUB0=1 SUBVAL=0: the seven steps, table/sub writes, gate 0->1, G_BLOCK exactly
      {page 0,item 0x7C,value 0,level 2,table 0x05EB08E0}, apply latch 1, bit9 stays 0, full restore.
  N4  SUB0=1 SUBVAL=1: value 3 -> eep bit9=1, clear it, restore eep/mirror, full restore.
  N5  step 4 failure (gate_post forced 0): abort=step_4, sub and table restored.
  N6  step 3 failure (sub read back as 0): abort=step_3, table restored to FF.
  N7  step 2 failure (table corrupted after the write): abort=step_2, table restored to FF.
  N8  pre_ok: a leftover sub==table -> gate_pre 1 -> abort=pre_ok, zero writes.
  N9  hole dirty -> abort=hole_dirty, zero writes.
  N10 deterministic: two identical boots produce identical logs and writes.
  N11 every payload store is one of the experiment's six sites.

usage: python port/gx9/navsub/test_navsub_unicorn.py [--bin out/GX9LDR_NAVSUB.BIN]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "navprobe"))        # the proven probe harness (read-only use)
sys.path.insert(0, str(HERE))
import test_navprobe_unicorn as P                        # noqa: E402
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE,
                     UC_HOOK_MEM_READ, UcError)                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3)  # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []

PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
GXRM = ROOT / "out" / "ramdump" / "GX9RAM_full.BIN"
PROG_BASE = 0x03E80000

# the payload's constants (port/gx9/navsub/navsub.h)
DISPATCH = 0x04270042
GATE = 0x0413F890
G_BLOCK = 0x0613B0E0
PG0 = 0x05EB08E0
ROW = 0x05EB0990
SUB = 0x05EB0994
HOLE = 0x03E9F200
EEP = 0x03EAF088
MIR = 0x0613B5A0
APPLY = 0x061293F8
BIT9 = 1 << 9
FW_WIN = (0x03E00000, 0x0A000000)
ALLOWED_WRITE = [(HOLE, HOLE + 32), (SUB, SUB + 4), (G_BLOCK, G_BLOCK + 0x2C),
                 (APPLY, APPLY + 4), (EEP, EEP + 4), (MIR, MIR + 4)]

CFG_PATH = b"a:\\NOVAHOLD.CFG"
LOG_PATH = b"a:\\NOVAHOLD.LOG"

TBL = struct.pack("<IIII", 0x01040000, 0, 0x01040003, 0) + b"\xff" * 8


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS %s" % what)
    else:
        FAIL += 1
        FAILS.append(what)
        print("  FAIL %s    %s" % (what, detail))
    return ok


def field(line: str, key: str):
    m = re.search(r"\b%s=([0-9A-Fa-f]+)\b" % re.escape(key), line)
    return int(m.group(1), 16) if m else None


def gxrm_blocks(path):
    d = path.read_bytes()
    if d[:4] != b"GXRM":
        raise SystemExit("%s is not a GXRM dump" % path)
    off, out = 16, []
    while off + 8 <= len(d):
        a, n = struct.unpack_from("<II", d, off)
        if n == 0 or n > 0x400000:
            break
        out.append((a, d[off + 8:off + 8 + n]))
        off += 8 + n
    return out


class NavSubMachine(P.ProbeMachine):
    """ProbeMachine + the real gate bytes + a mock level-2 dispatcher for item 0x7C."""

    def __init__(self, payload, cfg, gxrm, tpl, prog, sub=0, hole=None, eep=None, mirror=None,
                 apply=None, row_id=0x007C, row_state=4, row_type=1, table_ok=False,
                 gate_force0=(), corrupt_step2=False, corrupt_step3=False):
        super().__init__(payload, cfg, gxrm, tpl, cfg_name=CFG_PATH)
        uc = self.uc
        # the real firmware bytes must be under the payload's gate call; the GXRM live RAM wins
        # over the image where the two overlap (the settings block 0x03EAF000)
        uc.mem_write(PROG_BASE, prog)
        for base, data in gxrm:
            uc.mem_write(base, data)

        self.calls = []             # the base harness also appends "cache" tags here
        self.disp_calls = []        # (level,page,item,value,table) presented at 0x04270042
        self.commits = []           # (item,value) the mock case body ran for
        self.rejections = 0         # how many times the mock took the 0x41A555E reject path
        self.screen = 0             # values 1/7 branch to a screen command
        self.gate_calls = 0
        self.gate_ret = []
        self.wv = []                # (addr,size,value) of REAL payload stores
        self.prog = prog
        self._one2 = False
        self._one3 = False
        self._arm2 = False
        self._arm3 = False
        self.gate_force0 = set(gate_force0)
        self.corrupt_step2 = corrupt_step2
        self.corrupt_step3 = corrupt_step3

        # plant the starting state (the dump already has the pristine values; these are overrides)
        if hole is not None:
            uc.mem_write(HOLE, hole)
        if table_ok:
            uc.mem_write(HOLE, TBL)
        if sub is not None:
            uc.mem_write(SUB, struct.pack("<I", sub))
        if eep is not None:
            uc.mem_write(EEP, struct.pack("<I", eep))
        if mirror is not None:
            uc.mem_write(MIR, struct.pack("<I", mirror))
        if apply is not None:
            uc.mem_write(APPLY, struct.pack("<I", apply))
        r0 = (row_id & 0xFFFF) | ((row_state & 0xFF) << 16) | ((row_type & 0xFF) << 24)
        uc.mem_write(ROW, struct.pack("<I", r0))

        uc.hook_add(UC_HOOK_CODE, self._on_gate, begin=GATE, end=GATE + 3)
        uc.hook_add(UC_HOOK_CODE, self._on_dispatch, begin=DISPATCH, end=DISPATCH + 3)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_wv, begin=FW_WIN[0], end=FW_WIN[1] - 1)
        # read hooks are the injection point: a MEM_WRITE hook runs BEFORE the store, so a
        # corruption there is overwritten by the payload's own store.  A MEM_READ hook runs before
        # the load and can change the bytes the payload is about to read.
        uc.hook_add(UC_HOOK_MEM_READ, self._on_rd_hole, begin=HOLE, end=HOLE + 31)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_rd_sub, begin=SUB, end=SUB + 3)

    # ---------------------------------------------------------------- helpers
    def u8(self, a):
        return self.rd(a, 1)[0]

    def u16(self, a):
        return struct.unpack("<H", self.rd(a, 2))[0]

    def poke32(self, a, v):
        self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    def _find_row(self, table, item):
        for i in range(64):
            a = table + 8 * i
            rid = self.u16(a)
            if rid == 0xFFFF:
                return None
            if rid == item:
                return rid, self.u8(a + 2), self.u8(a + 3), self.u32(a + 4)
        return None

    def _val_state(self, sub, value):
        if not sub:
            return None
        for k in range(64):
            a = sub + 8 * k
            vid = self.u16(a)
            if vid == 0xFFFF:
                return None
            if vid == value:
                return self.u8(a + 2)
        return None

    # ---------------------------------------------------------------- hooks
    def _on_gate(self, uc, address, size, user):
        if (address & ~1) != GATE:
            return
        self.gate_calls += 1
        if self.gate_calls in self.gate_force0:
            self.gate_ret.append(0)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _on_dispatch(self, uc, address, size, user):
        if (address & ~1) != DISPATCH:
            return
        level = self.u8(G_BLOCK + 0xA)
        page = self.u8(G_BLOCK + 0)
        item = self.u16(G_BLOCK + 2)
        value = self.u16(G_BLOCK + 4)
        table = self.u32(G_BLOCK + 0xC)
        self.disp_calls.append((level, page, item, value, table))
        if level == 2:
            row = self._find_row(table, item)
            ok = row is not None and table == PG0
            if ok:
                ok = self._val_state(row[3], value) == 4
            if ok:
                self.commits.append((item, value))
                if value in (1, 7):
                    self.screen += 1
                else:
                    bit = (value & 1) << 9
                    e = self.u32(EEP)
                    self.poke32(EEP, (e & ~BIT9) | bit)
                    m = self.u32(MIR)
                    self.poke32(MIR, (m & ~BIT9) | bit)
                self.poke32(APPLY, 1)
            else:
                self.rejections += 1
        uc.reg_write(UC_ARM_REG_R0, 1)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _on_wv(self, uc, access, addr, size, value, user):
        if not (FW_WIN[0] <= addr < FW_WIN[1]):
            return
        self.wv.append((addr, size, value))
        # one-shot fault injections, applied from the camera side between the payload's store
        # and its read-back
        if self.corrupt_step2 and not self._one2 and addr == HOLE + 12:
            self._one2 = True
            self._arm2 = True
        if self.corrupt_step3 and not self._one3 and addr == SUB and (value & 0xFFFFFFFF) == HOLE:
            self._one3 = True
            self._arm3 = True

    def _on_rd_hole(self, uc, access, addr, size, value, user):
        if self._arm2:
            self._arm2 = False
            uc.mem_write(HOLE + 8, struct.pack("<I", 0xDEADBEEF))

    def _on_rd_sub(self, uc, access, addr, size, value, user):
        if self._arm3:
            self._arm3 = False
            uc.mem_write(SUB, struct.pack("<I", 0))

    # ---------------------------------------------------------------- inspection
    def log(self):
        return bytes(self.files.get(LOG_PATH, b""))

    def text(self):
        return self.log().decode("latin-1")


def boot(binp, cfg, gxrm, tpl, prog, **kw):
    m = NavSubMachine(binp, cfg, gxrm, tpl, prog, **kw)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def line_with(text, prefix):
    for line in text.splitlines():
        if line.startswith(prefix):
            return line
    return ""


def kv(text, key):
    for line in text.splitlines():
        for tok in line.split():
            if tok.startswith(key + "="):
                return tok[len(key) + 1:]
    return None


# ===========================================================================
# N0 the image
# ===========================================================================
def image_tests(binp, disasm_txt):
    print("\nN0 the image")
    ck(binp[:4] == b"GXLD", "N0.1 GXLD header")
    size_word = struct.unpack_from("<I", binp, 4)[0]
    ck(size_word == len(binp), "N0.2 the size word equals the file length",
       "%d vs %d" % (size_word, len(binp)))
    ck(len(binp) < 0x100000, "N0.3 below the loader's 1 MiB bound", hex(len(binp)))
    for tok in (b"[sub] navsub=1", b"[sub] step2 ", b"[sub] step5 ", b"[sub] abort=",
                b"[sub] readonly=", b"a:\\NOVAHOLD.LOG", b"a:\\NOVAHOLD.CFG"):
        ck(tok in binp, "N0.4 log/card token %r is in the image" % tok.decode())
    # exactly one call to the single store helper, from ns_wr32
    calls = re.findall(r"bl\s+0x[0-9a-f]+ <ns_store32>", disasm_txt)
    ck(len(calls) == 1, "N0.5 exactly one `bl ns_store32` (all writes funnel through it)",
       str(len(calls)))
    ck(disasm_txt.count("<ns_store32>:") == 1, "N0.6 ns_store32 is a single function")
    for word in (HOLE, ROW, SUB, EEP, MIR, APPLY, PG0, G_BLOCK):
        present = struct.pack("<I", word) in binp
        movw = "#0x%x" % (word & 0xFFFF)
        movt = "#0x%x" % (word >> 16)
        ck(present or (movw in disasm_txt and movt in disasm_txt),
           "N0.7 the address %08X is materialised" % word)
    for word, name in ((0x0480A442, "swap funnel"), (0x03E9F098, "near-stub slot"),
                       (0x03E9F0C8, "OSDOFF trampoline")):
        ck(struct.pack("<I", word) not in binp,
           "N0.8 the display/stub constant %08X (%s) is NOT in the image" % (word, name))
    ck(b"\xd4" * 8 in binp, "N0.9 the linker's 0xD4 .text padding is present")


# ===========================================================================
# N1/N2 SUB0=0: read-only, zero writes
# ===========================================================================
def readonly_tests(binp, gxrm, tpl, prog):
    print("\nN1 SUB0 absent (default 0): read-only baseline")
    m = boot(binp, b"PROBE=1\nSETTLE=0\n", gxrm, tpl, prog)
    t = m.text()
    ck(len(m.writes) == 0, "N1.1 ZERO writes in the firmware window", str(m.writes[:4]))
    ck("readonly=1" in t, "N1.2 the log says readonly=1")
    ck(kv(t, "writes") == "0", "N1.3 the log says writes=0")
    ck(kv(t, "gate_pre") == "0", "N1.4 gate_pre=0 on the untouched row")
    ck(kv(t, "gate_pre3") == "0", "N1.5 gate_pre3=0 too")
    ck(field(t.split("gate_pre")[0], "sub") == 0, "N1.6 the row's sub is read as 0")
    ck(any("step" not in ln and "abort" not in ln for ln in t.splitlines()),
       "N1.7 a baseline log was produced")

    print("\nN2 SUB0=0 variants: every one stays zero-write")
    cases = [
        ("dirty hole", dict(hole=b"\x00" * 32)),
        ("bad row", dict(row_id=0x0002)),
        ("pre_ok leftover sub", dict(sub=HOLE, table_ok=True)),
        ("pre-existing latch 1", dict(apply=1)),
    ]
    for name, kw in cases:
        m = boot(binp, b"SUB0=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog, **kw)
        ck(len(m.writes) == 0, "N2 %s: zero writes" % name, str(m.writes[:4]))
        ck("readonly=1" in m.text(), "N2 %s: readonly=1 in the log" % name)


# ===========================================================================
# N3/N4 SUB0=1 happy paths
# ===========================================================================
def experiment_tests(binp, gxrm, tpl, prog, subval):
    v = 3 if subval else 0
    print("\nN%d SUB0=1 SUBVAL=%d (value %d): the seven steps" % (3 + subval, subval, v))
    m = boot(binp, ("SUB0=1\nSUBVAL=%d\nPROBE=1\nSETTLE=0\n" % subval).encode(), gxrm, tpl, prog)
    t = m.text()
    ck(m.error is None, "N%d.1 no fault" % (3 + subval))
    ck(len(m.disp_calls) == 1, "N%d.2 exactly one dispatcher call" % (3 + subval), str(m.disp_calls))
    if m.disp_calls:
        lv, pg, it, val, tb = m.disp_calls[0]
        ck((lv, pg, it, val, tb) == (2, 0, 0x7C, v, PG0),
           "N%d.3 G_BLOCK was exactly {2,page 0,0x7C,%d,0x05EB08E0}" % (3 + subval, v),
           str(m.disp_calls[0]))
    ck(m.rejections == 0, "N%d.4 the reject path 0x41A555E was not taken" % (3 + subval))
    ck(kv(t, "gate_pre") == "0", "N%d.5 gate_pre=0 before the table" % (3 + subval))
    ck(kv(t, "gate_post") == "1", "N%d.6 gate_post=1 after the sub write" % (3 + subval))
    ck(kv(t, "apply") is not None and int(kv(t, "apply"), 16) == 1,
       "N%d.7 the success latch 0x061293F8 became 1" % (3 + subval), str(kv(t, "apply")))
    ck(kv(t, "abort") == "none", "N%d.8 abort=none" % (3 + subval))
    ck(kv(t, "done") == "1", "N%d.9 done=1" % (3 + subval))
    step7 = line_with(t, "[sub] step7 ")
    ck(field(step7, "sub") == 0, "N%d.10 the row's sub is back to 0" % (3 + subval), step7)
    ck(field(step7, "hole_ff") == 1, "N%d.11 the table area is back to 0xFF" % (3 + subval), step7)
    ck(field(step7, "eep_eq") == 1, "N%d.12 eep+0x88 equals the baseline" % (3 + subval), step7)
    ck(field(step7, "gb_eq") == 1, "N%d.13 G_BLOCK equals the baseline" % (3 + subval), step7)
    # the table really was written (first 8 hole stores are FF, then the two entries)
    hole_w = [w for w in m.wv if HOLE <= w[0] < HOLE + 32]
    ck(len(hole_w) >= 12, "N%d.14 the table area received the 32 B FF pass + 4 entry words" % (3 + subval),
       str(len(hole_w)))
    sub_w = [w for w in m.wv if w[0] == SUB]
    ck(any(w[2] == HOLE for w in sub_w), "N%d.15 sub was written to 0x03E9F200" % (3 + subval))
    ck(any(w[2] == 0 for w in sub_w), "N%d.16 sub was written back to 0" % (3 + subval))
    gb_w = [w for w in m.wv if G_BLOCK <= w[0] < G_BLOCK + 0x2C]
    ck(len(gb_w) >= 15, "N%d.17 G_BLOCK got the five-field poke + the 11-word restore" % (3 + subval),
       str(len(gb_w)))
    ck(m.rd(ROW, 8) == struct.pack("<I", 0x0104007C) + struct.pack("<I", 0),
       "N%d.18 page 0 row 0x7C is byte-identical to the baseline" % (3 + subval))
    ck(m.rd(HOLE, 32) == b"\xff" * 32, "N%d.19 the whole 32 B hole is 0xFF again" % (3 + subval))
    ck(struct.unpack("<I", m.rd(EEP, 4))[0] == 0x071A0000,
       "N%d.20 eep+0x88 is back to 0x071A0000" % (3 + subval))
    ck((struct.unpack("<I", m.rd(MIR, 4))[0] & BIT9) == 0,
       "N%d.21 mirror+0x3910 bit9 is back to 0" % (3 + subval))
    ck(m.rd(G_BLOCK, 0x2C) == struct.pack("<I", 0) * 11,
       "N%d.22 G_BLOCK is back to its all-zero baseline" % (3 + subval))
    step6 = line_with(t, "[sub] step6 ")
    if subval:
        ck(field(step6, "bit9") == 1 and field(step6, "expect") == 1,
           "N4.5 value 3 -> eep bit9 read back as 1 (objective PASS)", step6)
        ck(field(step6, "rb") == 0, "N4.6 ... and the immediate clear left bit9=0", step6)
    else:
        ck(field(step6, "bit9") == 0 and field(step6, "expect") == 0,
           "N3.5 value 0 -> eep bit9 stayed 0 (net change 0)", step6)
    # every store is one of the six sites
    bad = [w for w in m.wv if not any(lo <= w[0] < hi for lo, hi in ALLOWED_WRITE)]
    ck(not bad, "N%d.23 every payload store is one of the experiment's six sites" % (3 + subval),
       str(bad[:5]))
    return m


# ===========================================================================
# N5-N9 failures
# ===========================================================================
def failure_tests(binp, gxrm, tpl, prog):
    print("\nN5 step 4 failure: the post-gate is forced to 0")
    m = boot(binp, b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog, gate_force0=(2,))
    t = m.text()
    ck(kv(t, "abort") == "step_4", "N5.1 abort=step_4", kv(t, "abort"))
    ck(kv(t, "gate_post") == "0", "N5.2 gate_post=0 in the log")
    ck(len(m.disp_calls) == 0, "N5.3 the dispatcher was never called", str(m.disp_calls))
    rev = line_with(t, "[sub] revert ")
    ck(field(rev, "sub") == 0, "N5.4 sub restored to 0", rev)
    ck(field(rev, "hole_ff") == 1, "N5.5 table restored to FF", rev)

    print("\nN6 step 3 failure: the sub read-back is swallowed")
    m = boot(binp, b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog, corrupt_step3=True)
    t = m.text()
    ck(kv(t, "abort") == "step_3", "N6.1 abort=step_3", kv(t, "abort"))
    ck(len(m.disp_calls) == 0, "N6.2 the dispatcher was never called", str(m.disp_calls))
    rev = line_with(t, "[sub] revert ")
    ck(field(rev, "hole_ff") == 1, "N6.3 table restored to FF", rev)
    ck(field(rev, "sub") == 0, "N6.4 sub is 0", rev)

    print("\nN7 step 2 failure: the table is corrupted after the write")
    m = boot(binp, b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog, corrupt_step2=True)
    t = m.text()
    ck(kv(t, "abort") == "step_2", "N7.1 abort=step_2", kv(t, "abort"))
    ck(len(m.disp_calls) == 0, "N7.2 the dispatcher was never called", str(m.disp_calls))
    rev = line_with(t, "[sub] revert ")
    ck(field(rev, "hole_ff") == 1, "N7.3 table restored to FF", rev)

    print("\nN8 pre_ok: a leftover sub already opens the gate")
    m = boot(binp, b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog,
             sub=HOLE, table_ok=True)
    t = m.text()
    ck(kv(t, "abort") == "pre_ok", "N8.1 abort=pre_ok", kv(t, "abort"))
    ck(kv(t, "gate_pre") == "1", "N8.2 gate_pre=1 before any write")
    ck(len(m.writes) == 0, "N8.3 ZERO writes: the experiment gave up", str(m.writes[:4]))

    print("\nN9 hole dirty: the target is not an FF hole")
    m = boot(binp, b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog, hole=b"\x00" * 32)
    t = m.text()
    ck(kv(t, "abort") == "hole_dirty", "N9.1 abort=hole_dirty", kv(t, "abort"))
    ck(len(m.writes) == 0, "N9.2 ZERO writes: the experiment gave up", str(m.writes[:4]))

    print("\nN10 determinism")
    m1 = boot(binp, b"SUB0=1\nSUBVAL=1\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog)
    m2 = boot(binp, b"SUB0=1\nSUBVAL=1\nPROBE=1\nSETTLE=0\n", gxrm, tpl, prog)
    ck(m1.log() == m2.log(), "N10.1 two identical boots produce identical logs")
    ck(m1.wv == m2.wv, "N10.2 ... and identical store sequences")


# ===========================================================================
# R real firmware functions (no mock)
# ===========================================================================
def real_machine(gxrm, prog, sub=HOLE, table=True):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x00000000, 0x03E00000)
    uc.mem_map(0x03E00000, 0x03000000)
    uc.mem_map(0x06E00000, 0x01200000)
    uc.mem_map(0x08000000, 0x02000000)
    uc.mem_write(PROG_BASE, prog)
    for base, data in gxrm:
        uc.mem_write(base, data)
    uc.mem_write(SUB, struct.pack("<I", sub))
    if table:
        uc.mem_write(HOLE, TBL)
    uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
    return uc


def real_call(uc, fn, a0=0, a1=0, a2=0, a3=0):
    stop = 0x06FFFFF0
    uc.reg_write(UC_ARM_REG_R0, a0)
    uc.reg_write(UC_ARM_REG_R1, a1)
    uc.reg_write(UC_ARM_REG_R2, a2)
    uc.reg_write(UC_ARM_REG_R3, a3)
    uc.reg_write(UC_ARM_REG_LR, stop | 1)
    err = None
    try:
        uc.emu_start(fn | 1, stop, count=4000000)
    except UcError as exc:
        err = str(exc).split("(")[0]
    return err, uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


def real_tests(gxrm, prog):
    print("\nR the REAL firmware functions (emulated firmware bytes)")
    uc = real_machine(gxrm, prog, sub=0)
    err, r = real_call(uc, GATE, 2, PG0, 0x7C, 0)
    ck(err is None and r == 0, "R1 gate(2,page0,0x7C,0) with sub=0 -> 0 (reject)", "%s %s" % (err, r))

    uc = real_machine(gxrm, prog)
    err, r = real_call(uc, GATE, 2, PG0, 0x7C, 0)
    ck(err is None and r == 1, "R2 gate with the synthetic sub + value 0 -> 1 (pass)", "%s %s" % (err, r))
    uc = real_machine(gxrm, prog)
    err, r = real_call(uc, GATE, 2, PG0, 0x7C, 3)
    ck(err is None and r == 1, "R3 ... value 3 -> 1", "%s %s" % (err, r))
    uc = real_machine(gxrm, prog)
    err, r = real_call(uc, GATE, 2, PG0, 0x7C, 0x99)
    ck(err is None and r == 0, "R4 ... value 0x99 (not in the table) -> 0", "%s %s" % (err, r))
    uc = real_machine(gxrm, prog)
    uc.mem_write(HOLE + 8, struct.pack("<I", 0x00000003))      # entry1 value 3, state 0
    err, r = real_call(uc, GATE, 2, PG0, 0x7C, 3)
    ck(err is None and r == 0, "R5 ... a state!=4 entry is refused", "%s %s" % (err, r))
    uc = real_machine(gxrm, prog, sub=0)
    err, r = real_call(uc, GATE, 1, PG0, 0x7C, 0x7C)
    ck(err is None and r == 1, "R6 level 1 with item=0x7C (row state 4) -> 1", "%s %s" % (err, r))

    # the success tail: 0x41AFE5E sets the latch at 0x061293F8
    uc = real_machine(gxrm, prog)
    uc.mem_write(APPLY, struct.pack("<I", 0))
    err, r = real_call(uc, 0x041AFE5E)
    ck(err is None, "R7 the success tail 0x41AFE5E runs under the real bytes", str(err))
    ck(struct.unpack("<I", uc.mem_read(APPLY, 4))[0] == 1,
       "R8 ... and stores 1 at 0x061293F8 (the latch this payload clears/reads)")

    # the real dispatcher: value 0 -> net zero, value 3 -> eep bit9=1; apply latch set in both
    for value, want in ((0, 0), (3, 1)):
        uc = real_machine(gxrm, prog)
        uc.mem_write(EEP, struct.pack("<I", 0x071A0000))
        uc.mem_write(APPLY, struct.pack("<I", 0))
        gb = bytearray(0x30)
        struct.pack_into("<H", gb, 2, 0x7C)
        struct.pack_into("<H", gb, 4, value)
        gb[0xA] = 2
        struct.pack_into("<I", gb, 0xC, PG0)
        uc.mem_write(G_BLOCK, bytes(gb))
        err, _ = real_call(uc, DISPATCH)
        eep = struct.unpack("<I", uc.mem_read(EEP, 4))[0]
        app = struct.unpack("<I", uc.mem_read(APPLY, 4))[0]
        ck(((eep >> 9) & 1) == want, "R9 value %d -> real eep bit9=%d" % (value, want),
           "err=%s eep=%08X" % (err, eep))
        ck(app == 1, "R10 value %d -> the real success tail set the latch" % value, str(app))

    # reject path: a value not in the table must not touch eep
    uc = real_machine(gxrm, prog)
    eep0 = struct.unpack("<I", uc.mem_read(EEP, 4))[0]
    gb = bytearray(0x30)
    struct.pack_into("<H", gb, 2, 0x7C)
    struct.pack_into("<H", gb, 4, 0x99)
    gb[0xA] = 2
    struct.pack_into("<I", gb, 0xC, PG0)
    uc.mem_write(G_BLOCK, bytes(gb))
    err, _ = real_call(uc, DISPATCH)
    ck(struct.unpack("<I", uc.mem_read(EEP, 4))[0] == eep0,
       "R11 a value outside the table leaves eep+0x88 untouched", str(err))


# ===========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVSUB.BIN"))
    ap.add_argument("--disasm", default=str(HERE / "out" / "navsub.disasm.txt"))
    ap.add_argument("--emit", default="", help="write sample SUB0=0 / SUBVAL=0 / SUBVAL=1 logs here")
    a = ap.parse_args()
    binp = Path(a.bin).read_bytes()
    gxrm = gxrm_blocks(GXRM)
    prog = PROG.read_bytes()
    # the ROM template used by ProbeMachine for its comparisons is inside the program image
    tpl = prog[0x0472E69C - PROG_BASE: 0x0472E69C - PROG_BASE + 0x28D7C]
    disasm_txt = Path(a.disasm).read_text(encoding="utf-8", errors="replace")
    print("test_navsub_unicorn: payload %s (%d B), %d GXRM blocks, program %d B"
          % (Path(a.bin).name, len(binp), len(gxrm), len(prog)))

    image_tests(binp, disasm_txt)
    readonly_tests(binp, gxrm, tpl, prog)
    experiment_tests(binp, gxrm, tpl, prog, 0)
    experiment_tests(binp, gxrm, tpl, prog, 1)
    failure_tests(binp, gxrm, tpl, prog)
    real_tests(gxrm, prog)

    if a.emit:
        out = Path(a.emit)
        out.mkdir(parents=True, exist_ok=True)
        for name, cfg in (("navsub-sub0.log", b"SUB0=0\nPROBE=1\nSETTLE=0\n"),
                          ("navsub-subval0.log", b"SUB0=1\nSUBVAL=0\nPROBE=1\nSETTLE=0\n"),
                          ("navsub-subval1.log", b"SUB0=1\nSUBVAL=1\nPROBE=1\nSETTLE=0\n")):
            mm = boot(binp, cfg, gxrm, tpl, prog)
            (out / name).write_bytes(mm.log())
            print("  sample log -> %s (%d B)" % (out / name, len(mm.log())))

    print("\n%d assertions, %d failed" % (PASS + FAIL, FAIL))
    if FAIL:
        print("FAILED: " + "; ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
