#!/usr/bin/env python3
"""test_navv14_real.py -- page 9's commits against the REAL firmware bytes, with aborts counted.

WHY THIS FILE IS NOT test_navv11_real.py
  The red team found two defects in navv11's suite (which navv13 inherited):
    * `Fw.run()` swallowed `UcError` and RETURNED the message, so a call that aborted half-way was
      indistinguishable from a call that returned; the suite then read the field back out of the
      emulator and called it "proven end-to-end".
    * the machine never mapped the two MMIO pages the dispatcher reads
      (0x10000000, 0x7C015090), so 16/16 calls aborted and the "16 writes" figure was wrong.
  Here `Fw.run()` RAISES `FwAbort` (never returns a status string), every scenario runs on a fresh
  machine, and the outcome of each call is one of exactly three things:
      COMPLETED   emu_start returned: the call ran to the return address
      ABORTED     a UcError: recorded with the last instruction executed and the faulting address
      (there is no third: a refusal is a COMPLETED call whose stores did not happen)
  "closed loop" is defined as COMPLETED **and** the read-back equals the value asked for -- the only
  definition under which the firmware actually took the value.

WHAT IT MEASURES (out/gx9_dec/03_program.bin + out/ramdump/GX9RAM.BIN, both read-only)
  A  the read side of page 9 (17 field rows) still agrees with items.json -- unchanged from navv11.
  B  the 16 committable page-9 rows, run twice: on a machine WITHOUT the two MMIO pages and on one
     WITH them.  Both abort counts are reported per row; nothing is inferred.
  C  the closed-loop count is the true one, and it is what the report quotes.
  D  an abort in the SECOND call of a row does not silently become a pass.

usage: python port/gx9/navv14/test_navv14_real.py [--img ...] [--dump ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "port" / "gx9" / "navv11"))    # the generated-table reader (read-only)

import navv11_harness as NH                        # noqa: E402

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError, UC_HOOK_CODE)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)  # noqa: E402

DISPATCH = 0x04270042
G_BLOCK = 0x0613B0E0
PG9 = 0x05EB23C0
STOP = 0x06FFFFF0
# the two MMIO pages the dispatcher reads (the red team's finding)
MMIO = [(0x10000000, 0x1000), (0x7C015000, 0x1000)]
MMIO_ADDrs = (0x10000000, 0x7C015090)

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return ok


class FwAbort(Exception):
    """a UcError inside the firmware call -- NEVER a return value"""

    def __init__(self, what: str, pc: int, fault: str):
        super().__init__("%s at 0x%08X: %s" % (what, pc, fault))
        self.pc = pc
        self.fault = fault


class Fw:
    """the real firmware image + the hardware RAM in a bare ARM context.

    mmio=False is the navv11 machine (the two MMIO pages unmapped, i.e. the old behaviour);
    mmio=True maps them, which is what the red team asked for."""

    def __init__(self, img: bytes, dump: bytes, mmio: bool = False, trace_at: int | None = None):
        self.blocks = {}
        off = 16
        while off + 8 <= len(dump):
            a, n = struct.unpack_from("<II", dump, off)
            off += 8
            self.blocks[a] = dump[off:off + n]
            off += n
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0, 0x03E00000)
        uc.mem_map(0x03E00000, 0x03000000)
        uc.mem_map(0x06E00000, 0x01200000)
        uc.mem_map(0x08000000, 0x02000000)
        self.mmio = mmio
        if mmio:
            for base, size in MMIO:
                if not self._mapped(uc, base):
                    uc.mem_map(base, size)
                    uc.mem_write(base, b"\x00" * size)
        uc.mem_write(0x03E80000, img)
        for a, b in self.blocks.items():
            if mmio and any(lo <= a < lo + n2 for lo, n2 in MMIO):
                continue                      # the dump does not own an MMIO page
            uc.mem_write(a, b)
        uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
        self.last_pc = 0
        uc.hook_add(UC_HOOK_CODE, self._on_code)
        if trace_at is not None:
            self.trace: list[int] = []
            uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, u: self.trace.append(a),
                        begin=trace_at, end=trace_at + 3)
        self.uc = uc

    @staticmethod
    def _mapped(uc, base: int) -> bool:
        try:
            uc.mem_read(base, 1)
            return True
        except UcError:
            return False

    def _on_code(self, uc, addr, size, _):
        self.last_pc = addr

    def peek(self, addr: int, n: int = 1) -> bytes:
        for a, b in self.blocks.items():
            if a <= addr and addr + n <= a + len(b):
                return b[addr - a: addr - a + n]
        return b"\0" * n

    def rd(self, addr: int, n: int) -> bytes:
        return bytes(self.uc.mem_read(addr, n))

    def row(self, table: int, item: int):
        i = 0
        while True:
            id_, st, ty, sub = struct.unpack("<HBBI", self.peek(table + 8 * i, 8))
            if id_ == 0xFFFF:
                return None
            if id_ == item:
                return (id_, st, ty, sub)
            i += 1

    def values(self, table: int, item: int):
        r = self.row(table, item)
        if not r or not r[3]:
            return []
        out, i = [], 0
        while True:
            v, st, ty, s = struct.unpack("<HBBI", self.peek(r[3] + 8 * i, 8))
            if v == 0xFFFF:
                return out
            out.append((v, st))
            i += 1

    def run(self, page: int, item: int, value: int, level: int = 2, table: int = PG9):
        """run ONE real dispatcher call.  Returns None when it COMPLETED; raises FwAbort otherwise.

        The navv11 suite returned `str(exc)` here -- that is the defect this file exists for."""
        gb = bytearray(0x30)
        gb[0] = page
        struct.pack_into("<H", gb, 2, item)
        struct.pack_into("<H", gb, 4, value)
        gb[0xA] = level
        struct.pack_into("<I", gb, 0xC, table)
        self.uc.mem_write(G_BLOCK, bytes(gb))
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.last_pc = 0
        try:
            self.uc.emu_start(DISPATCH | 1, STOP, count=3_000_000)
        except UcError as exc:
            raise FwAbort("UcError", self.last_pc, str(exc).split("(")[0]) from None
        return None


def val9(fw: Fw, row: int) -> int:
    f = NH.FIELDS9[row]
    if f["kind"] == 1:
        return fw.rd(f["addr"], 1)[0]
    if f["kind"] == 2:
        return struct.unpack("<H", fw.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", fw.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def committable():
    return [i for i, f in enumerate(NH.FIELDS9) if f["kind"] != 0 and f["sub"] and not f["gate"]]


def sweep(img: bytes, dump: bytes, mmio: bool):
    """run every committable row once; returns [(row, item, want, outcome, pc, readback_ok)]"""
    out = []
    for i in committable():
        f = NH.FIELDS9[i]
        fw = Fw(img, dump, mmio=mmio)
        cur = val9(fw, i)
        enabled = [v for v, st in fw.values(PG9, f["id"]) if st == 4]
        cand = [v for v in enabled if ((v & 1) if f["kind"] == 3 else v) != cur]
        if not cand:
            out.append((i, f["id"], None, "NO-CANDIDATE", 0, False, ""))
            continue
        want = cand[0]
        fw = Fw(img, dump, mmio=mmio)
        try:
            fw.run(9, f["id"], want)
            got = val9(fw, i)
            ok = ((got & 1) if f["kind"] == 3 else got) == ((want & 1) if f["kind"] == 3 else want)
            out.append((i, f["id"], want, "COMPLETED", fw.last_pc, ok, ""))
        except FwAbort as ab:
            out.append((i, f["id"], want, "ABORT", ab.pc, False, ab.fault))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--dump", default=str(ROOT / "out" / "ramdump" / "GX9RAM.BIN"))
    a = ap.parse_args()
    img = Path(a.img).read_bytes()
    dump = Path(a.dump).read_bytes()
    ck(len(img) > 0x200000, "the firmware image is present", "%d B" % len(img))
    ck(dump[:4] == b"GXRM", "the RAM dump is a GXRM block list", str(dump[:4]))
    items9 = [it for it in json.load(io.open(ROOT / "out" / "page-map-others" / "items.json",
                                             encoding="utf-8"))["items"] if it["page"] == 9]

    print("\nA the read side of page 9 is unchanged (17 field rows vs items.json)")
    fw = Fw(img, dump)
    ck(len(fw.values(PG9, 0x0023)) == 2, "page 9's row table has Rec Format with 2 values")
    got = {}
    for i, f in enumerate(NH.FIELDS9):
        if f["kind"] == 0:
            continue
        got[i] = val9(fw, i)
    live_bad = []
    for i, f in enumerate(NH.FIELDS9):
        if f["kind"] == 0:
            continue
        want = items9[i].get("live_values", {}).get("GX9RAM")
        if want is None:
            live_bad.append((i, "no live value recorded"))
            continue
        txt = want.strip()
        if txt.startswith("bit"):
            txt = txt.split("=", 1)[1]
        if got[i] != int(txt, 16):
            live_bad.append((i, hex(got[i]), txt))
    ck(not live_bad, "every page-9 field row reads the value items.json recorded for this dump",
       str(live_bad[:3]))
    ck(len(got) == 17, "17 rows carry a field", str(len(got)))
    ck(len(committable()) == 16, "16 rows are committable (kind != 0, sub, not gate)",
       str(len(committable())))

    print("\nB without the two MMIO pages: every call ABORTS (the old suite counted these as writes)")
    no = sweep(img, dump, mmio=False)
    n_completed = sum(1 for r in no if r[3] == "COMPLETED")
    n_abort = sum(1 for r in no if r[3] == "ABORT")
    print("    completed=%d aborted=%d" % (n_completed, n_abort))
    ck(n_completed + n_abort == 16, "16 calls were attempted", "%d + %d" % (n_completed, n_abort))
    ck(n_abort == 16, "ALL 16 abort without the MMIO pages -- the red team's finding, reproduced",
       "%d aborted" % n_abort)
    pcs = sorted({r[4] for r in no if r[3] == "ABORT"})
    ck(pcs and pcs[0] != 0, "each abort carries the last instruction executed", str([hex(p) for p in pcs[:4]]))
    ck(len(pcs) <= 3, "the aborts cluster in at most 3 instructions (same MMIO read)", str([hex(p) for p in pcs]))

    print("\nC with the two MMIO pages mapped: recorded honestly, per row")
    yes = sweep(img, dump, mmio=True)
    y_completed = sum(1 for r in yes if r[3] == "COMPLETED")
    y_abort = sum(1 for r in yes if r[3] == "ABORT")
    y_closed = sum(1 for r in yes if r[3] == "COMPLETED" and r[5])
    print("    completed=%d aborted=%d closed_loop=%d" % (y_completed, y_abort, y_closed))
    for r in yes:
        print("      row %2d 0x%04X want=%s -> %s pc=0x%08X readback=%s%s"
              % (r[0], r[1], ("0x%04X" % r[2]) if r[2] is not None else "-", r[3],
                 r[4], "ok" if r[5] else "no", ("  " + r[6]) if r[6] else ""))
    ck(y_completed + y_abort == 16, "16 calls were attempted", "%d + %d" % (y_completed, y_abort))
    ck(y_completed == 8, "exactly 8 calls run to completion once the MMIO pages exist",
       "%d completed (the red team's number)" % y_completed)
    ck(y_abort == 8, "the other 8 still abort (mapping the pages is necessary, not sufficient)",
       "%d aborted" % y_abort)
    ck(y_completed > n_completed, "mapping the pages moves calls from ABORT to COMPLETED",
       "%d -> %d" % (n_completed, y_completed))
    ck(y_closed <= y_completed, "closed_loop <= completed (a closed loop also needs the read-back)")
    ck(y_closed == y_completed, "every COMPLETED call also reads back the value it asked for",
       "%d of %d" % (y_closed, y_completed))
    both = {r[0] for r in no if r[3] == "ABORT"} & {r[0] for r in yes if r[3] == "ABORT"}
    ck(bool(both), "the rows that abort with the pages mapped also abort without them", str(sorted(both))[:80])

    print("\nD an abort is never a pass (the API contract)")
    fw = Fw(img, dump, mmio=False)
    try:
        fw.run(9, 0x007B, 0x0001)          # a row that really aborts without the MMIO pages
        ck(False, "Fw.run() raises FwAbort instead of returning a status string")
    except FwAbort as ab:
        ck(True, "Fw.run() raises FwAbort instead of returning a status string",
           "pc=0x%08X %s" % (ab.pc, ab.fault))
    except Exception as exc:                              # pragma: no cover
        ck(False, "Fw.run() raises FwAbort instead of returning a status string", repr(exc)[:80])
    # determinism: the same scenario twice leaves the same bytes
    fa = Fw(img, dump, mmio=True)
    fb = Fw(img, dump, mmio=True)
    for m in (fa, fb):
        try:
            m.run(9, 0x0023, 0x0004)
        except FwAbort:
            pass
    ck(fa.rd(0x0613B500, 0x100) == fb.rd(0x0613B500, 0x100),
       "two independent runs leave the same bytes around the settings block")

    print()
    print("%d assertions, %d failed" % (CHECKS, len(FAILED)))
    if FAILED:
        for f in FAILED:
            print("  FAIL: " + f)
        print("FAIL")
        return 1
    print("PASS -- page 9's commits are measured, not assumed: 16/16 abort without the MMIO pages,")
    print("        %d/16 complete with them, %d/%d closed-loop.  The old '16 writes' figure is"
          % (y_completed, y_closed, y_completed))
    print("        withdrawn (see reports/navv14-2026-12-09.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
