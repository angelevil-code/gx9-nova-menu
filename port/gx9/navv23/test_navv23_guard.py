#!/usr/bin/env python3
"""test_navv23_guard.py -- the navv23 submit guard, on the compiled payload, in unicorn.

WHAT THIS PROVES (the seven things the milestone asked for, plus what an honest "unproven" needs)
  G1  SUBMIT_GUARD=0 is the guard OFF: sg_on()==0, sg_n()==0 after a commit, and the p0wr line has
      no guard= token (test_navv23_equiv.py owns the byte-for-byte comparison with navv19).
  G2  0x0016 (measured CLEAN) through the REAL firmware dispatcher: diff subset of the row's mask
      -> guard=ok side=0 rb=na, exactly the field's 2 bytes changed, no rollback, rc=1.
  G3  0x000A (measured SIDEBAR) through the REAL firmware dispatcher: the diff leaves the mask ->
      guard=rollback side=3 rb=ok, the p0gd line names 061381FA/061381FB/06138201 with their
      old/new values, a SECOND snapshot proves the regions are back to the pre-commit image, and
      the row's own field is put back (ok=0 why=guard, page hint "Rolled back").
  G4  a write-back that does not land: the memory-write injector undoes the guard's store ->
      guard=rollback + rb=fail in the log, sg_rollback()==-1, and the page hint says
      "Rollback failed" (never "Wrote OK").
  G5  the SG_MAX_CHANGED=64 cap: a dispatcher that writes 100 bytes -> guard=cap, side=100,
      ok=0 why=guard, and the 100 bytes are rolled back from the snapshot.
  G6  the counter area (loader_status 0x03E9F100) is exempt: a "camera" write there is noticed
      (ctr=) but is NOT counted as side and is NOT rolled back; sg_exempt() classifies the range.
  G7  GUARD_MEASURE=1: the round writes a:\\NAVGUARD.LOG with one line per closed row (26 page-0 +
      15 page-9), one guarded commit per measurable row with a legal (state==4) value, the
      original value restored after every row, and a final full-region comparison `round=ok
      residual=0`.  GUARD_MEASURE without SUBMIT_GUARD is latched OFF (it would be unsafe).

  M1  the mask is NOT hand-written: for every field row of both pages the mask the payload uses
      (sg_mask_of) equals the one re-derived here from page0_fields.h / page9_fields.h
      (addr, width, bit, the eep copy, and the window/eep membership).
  M2  GUARD_WIN=0 (the task's literal two-664-B reading) is measurably BLIND to 0x000A's 3 side
      bytes: same commit, same dispatcher, verdict ok -- which is why GUARD_WIN defaults to 1.

The machine is navv23_harness: navv19's payload machine + the guard's fault injectors + the option
to run the REAL 0x04270042 instead of the mock.

usage: python port/gx9/navv23/test_navv23_guard.py --bin port/gx9/navv23/out/navv23.sealed.bin \
                                                    --nm port/gx9/navv23/out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv23_harness as N                       # noqa: E402
import navv12_harness as P                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR,  # noqa: E402
                               UC_ARM_REG_PC)

H = T.H
PASSES, FAILS = [], []
STOP = 0x06FFFFF0

SG_OK, SG_RB, SG_CAP, SG_MISS = 0, 1, 2, 3
SG_RB_NA, SG_RB_OK, SG_RB_FAIL = 0, 1, -1


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            out[parts[2]] = int(parts[0], 16)
    return out


def call(m, addr, *args):
    """call a payload function; args go in r0..r3; returns r0 as a signed int"""
    uc = m.uc
    for i, a in enumerate(args[:4]):
        uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=40_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def cstr(m, ptr: int) -> str:
    ptr &= 0xFFFFFFFF
    if not ptr:
        return ""
    out = bytearray()
    while len(out) < 128:
        b = bytes(m.rd(ptr + len(out), 1))
        if b == b"\x00":
            break
        out += b
    return out.decode("latin-1", "replace")


def ev(m, page: int) -> str:
    p = b"a:\\NAVW10.LOG" if page == 0 else b"a:\\NAVW11.LOG"
    return m.files.get(p, b"").decode("latin-1", "replace")


# ---- the field tables, parsed from THIS suite's own headers (not from navv19's) ---------------
def load_table(name: str):
    txt = (HERE / name).read_text(encoding="utf-8")
    subs = {}
    for m in re.finditer(r"static const u16 (p\d+_sub_\d+)\[(\d+)\] = \{([^}]*)\};", txt):
        subs[m.group(1)] = [int(x, 16) for x in m.group(3).replace(" ", "").split(",") if x]
    rows = []
    body = txt.split("static const p0_field P0F[P0_N] = {", 1)[-1] if "page0" in name else \
        txt.split("static const p9_field P9F[P9_N] = {", 1)[-1]
    body = body.split("};", 1)[0]
    for line in body.splitlines():
        line = line.split("/*", 1)[0]
        line = re.sub(r"\s*,\s*", ",", line)
        mm = re.search(r"\{\s*0x([0-9a-fA-F]+)u,(\w+|0),(\w+|0),\"((?:[^\"\\]|\\.)*)\","
                       r"0x([0-9a-fA-F]+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\s*\}", line)
        if not mm:
            continue
        kind = {"P0K_NONE": 0, "P0K_D8": 1, "P0K_D16": 2, "P0K_BIT": 3,
                "P9K_NONE": 0, "P9K_D8": 1, "P9K_D16": 2, "P9K_BIT": 3}[mm.group(6)]
        rows.append(dict(addr=int(mm.group(1), 16), sub=subs.get(mm.group(2)), label=mm.group(4),
                         id=int(mm.group(5), 16), kind=kind, bit=int(mm.group(7)),
                         width=int(mm.group(8)), nsub=int(mm.group(9)),
                         gate=int(mm.group(10)), ev=int(mm.group(11))))
    return rows


F0 = load_table("page0_fields.h")
F9 = load_table("page9_fields.h")


def want_mask(f, page: int, pageid: int):
    """the mask the header says: addr / eep / width / bits / bitoff / in_win / in_eep"""
    eep = 0
    in_eep = 0
    if f["addr"] >= N.SG_MIR and f["addr"] + f["width"] <= N.SG_MIR + N.SG_MIR_LEN:
        eep = N.SG_EEP + (f["addr"] - N.SG_MIR)
        in_eep = 1
    in_win = 1 if (f["addr"] >= N.SG_WIN and
                   f["addr"] + f["width"] <= N.SG_WIN + N.SG_WIN_LEN) else 0
    if f["kind"] == 3:
        bits = (1 << (f["bit"] & 7)) | 0x80000000
        bitoff = f["bit"] >> 3
    else:
        bits = 0xFF
        bitoff = 0
    return dict(addr=f["addr"], eep=eep, width=f["width"], bits=bits, bitoff=bitoff,
                in_win=in_win, in_eep=in_eep)


def read_raw(m, f):
    if f["kind"] == 1:
        return m.byte(f["addr"])
    if f["kind"] == 2:
        return struct.unpack("<H", bytes(m.rd(f["addr"], 2)))[0]
    if f["kind"] == 3:
        return (m.word(f["addr"]) >> f["bit"]) & 1
    return 0


def row_of(table, item):
    for i, f in enumerate(table):
        if f["id"] == item:
            return i
    raise KeyError("0x%04X" % item)


def boot_guard(payload, page=9, sel=0, guard=1, win=1, measure=0, hook=0, real=False,
               **inject):
    cfg = T.keyed_cfg(FRAMES=30, HOLD=0, PROBE=0, SETTLE=0, PAGE=page, REAL=1, SEL=sel,
                      HOOK=hook, SUBMIT_GUARD=guard, GUARD_WIN=win, GUARD_MEASURE=measure)
    kw = {"real_dispatch": bool(real)}
    for k in ("plant_guard_ram", "poison", "poison_bulk", "ctr_write", "sabotage"):
        if k in inject:
            kw[k] = inject[k]
    m = N.boot(payload, cfg, **kw)
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv23.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    syms = load_syms(Path(a.nm))
    ck(len(payload) > 240000, "the payload loaded (%d B)" % len(payload))
    miss = [s for s in N.GUARD_SYMS if s not in syms]
    ck(not miss, "every guard symbol is in the image", str(miss))

    print("\nM1 the mask is generated from the field tables, not typed by hand")
    ck(len(F0) == 32 and len(F9) == 22,
       "the headers parse: 32 page-0 rows + 22 page-9 rows", "%d/%d" % (len(F0), len(F9)))
    m = boot_guard(payload, hook=0, guard=0)
    n_mask = sum(1 for t in (F0, F9) for f in t if f["kind"] != 0)
    ck(n_mask == 24 + 17, "41 field rows exist (24 page-0 + 17 page-9)", str(n_mask))

    # ---- mask cross-check through the payload's OWN functions ---------------------------------
    # sg_mask_of(page,item,u32 *out) needs a pointer; the machine has a scratch page at 0x00B00000
    # (the payload stack area) that is free during this call.
    SCRATCH = 0x00B7E000

    def mask_of(page, item):
        uret = call(m, syms["sg_mask_of"], page, item, SCRATCH)
        if uret != 1:
            return None
        vals = struct.unpack("<7I", bytes(m.rd(SCRATCH, 28)))
        return dict(addr=vals[0], eep=vals[1], width=vals[2], bits=vals[3], bitoff=vals[4],
                    in_win=vals[5], in_eep=vals[6])

    for page, table in ((0, F0), (9, F9)):
        for f in table:
            if f["kind"] == 0:
                continue
            got = mask_of(page, f["id"])
            want = want_mask(f, page, page)
            tag = "M1 page%d 0x%04X" % (page, f["id"])
            ck(got is not None, "%s: the payload has a mask for this field row" % tag)
            if got is None:
                continue
            ck(got["addr"] == want["addr"], "%s: addr == header 0x%08X" % (tag, want["addr"]),
               hex(got["addr"]))
            ck(got["eep"] == want["eep"], "%s: eep copy == header (0x%08X)" % (tag, want["eep"]),
               hex(got["eep"]))
            ck(got["width"] == want["width"], "%s: width == header (%d)" % (tag, want["width"]),
               str(got["width"]))
            ck(got["bits"] == want["bits"], "%s: bit mask == header (0x%08X)" % (tag, want["bits"]),
               hex(got["bits"]))
            ck(got["bitoff"] == want["bitoff"], "%s: bit byte offset == header (%d)"
               % (tag, want["bitoff"]), str(got["bitoff"]))
            ck(got["in_win"] == want["in_win"] and got["in_eep"] == want["in_eep"],
               "%s: region membership == header (win=%d eep=%d)"
               % (tag, want["in_win"], want["in_eep"]),
               "win=%d eep=%d" % (got["in_win"], got["in_eep"]))
    ck(mask_of(0, 0xFFFF) is None, "M1: an item with no field has no mask (0xFFFF)")
    ck(mask_of(7, 0x0016) is None, "M1: a page with no table has no mask (page 7)")

    # ==========================================================================================
    print("\nG1 SUBMIT_GUARD=0 is the guard switched off (navv19 behaviour)")
    m = boot_guard(payload, hook=0, guard=0)
    row16 = row_of(F0, 0x0016)
    rc = call(m, syms["p0_commit"], row16, 1)
    ck(call(m, syms["sg_on"]) == 0, "G1: sg_on() == 0")
    ck(call(m, syms["sg_n"]) == 0, "G1: sg_n() == 0 (no guarded submit ran)")
    ck(call(m, syms["p0_guard"]) == 0, "G1: p0_guard() == 0 (this commit was not guarded)")
    line = [l for l in ev(m, 0).splitlines() if "p0wr" in l][-1]
    ck(rc == 1 and "ok=1 side=0" in line and "guard=" not in line,
       "G1: 0x0016 commits with navv19's line (ok=1 side=0, no guard=)", line)
    ck("guard=" not in m.logtext(), "G1: the summary log has no guard= field",
       [l for l in m.logtext().splitlines() if "guard=" in l][:1])

    # ==========================================================================================
    print("\nG2 0x0016 (CLEAN) through the REAL dispatcher: the diff is inside the mask")
    m = boot_guard(payload, hook=0, guard=1, real=True, plant_guard_ram=True)
    before = m.snap()
    f16 = F0[row16]
    rc = call(m, syms["p0_commit"], row16, 1)
    after = m.snap()
    d = m.diff_bytes(before, after)
    ck(call(m, syms["sg_on"]) == 1, "G2: sg_on() == 1")
    ck(call(m, syms["p0_guard"]) == 1, "G2: the guard ran for this commit")
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_OK, "G2: verdict is SG_OK")
    ck(call(m, syms["p0_guard_side"]) == 0, "G2: side == 0", str(call(m, syms["p0_guard_side"])))
    ck(call(m, syms["p0_guard_rb"], 0, 0) == SG_RB_NA, "G2: rb=na (nothing was rolled back)")
    ck(call(m, syms["sg_n"]) == 1 and call(m, syms["sg_nok"]) == 1 and call(m, syms["sg_nrb"]) == 0,
       "G2: the guard census is n=1 ok=1 rb=0")
    ck(rc == 1, "G2: the commit verifies (rc=1)", str(rc))
    ck(read_raw(m, f16) == 1, "G2: the field holds the committed value")
    ck([(m.addr_of(i), a, b) for i, a, b in d] ==
       [(f16["addr"], 0, 1), (N.SG_EEP + (f16["addr"] - N.SG_MIR), 0, 1)],
       "G2: exactly the field and its eep copy changed, nothing else", str(
           [(hex(m.addr_of(i)), a, b) for i, a, b in d]))
    line = [l for l in ev(m, 0).splitlines() if "p0wr" in l][-1]
    ck(line == "p0wr id=0016 v=0001 back=0001 ok=1 side=0 guard=ok rb=na",
       "G2: the log line is ok=1 side=0 guard=ok rb=na", line)
    ck(not [l for l in ev(m, 0).splitlines() if "p0gd" in l],
       "G2: a clean commit has no p0gd detail line")
    ck(any("sgn=" in l and "sgmax=64" in l for l in m.logtext().splitlines()),
       "G2: the REAL=1 summary carries the guard census (sgn=... sgmax=64)",
       [l for l in m.logtext().splitlines() if "sgn=" in l])

    # ==========================================================================================
    print("\nG3 0x000A (SIDEBAR) through the REAL dispatcher: rollback + second snapshot")
    row0a = row_of(F0, 0x000A)
    m = boot_guard(payload, hook=0, guard=1, measure=1, real=True, plant_guard_ram=True)
    before = m.snap()
    call(m, syms["sg_measure_arm"], 0, row0a)          # the measure path may try a closed row
    rc = call(m, syms["p0_commit"], row0a, 1)          # 0x0002: the value the report committed
    call(m, syms["sg_measure_disarm"])
    after = m.snap()
    d = m.diff_bytes(before, after)
    ck(call(m, syms["p0_guard"]) == 1, "G3: the guard ran")
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_RB, "G3: verdict is SG_RB (rolled back)")
    ck(call(m, syms["p0_guard_side"]) == 3, "G3: side == 3 (the report's 3 ui_churn bytes)",
       str(call(m, syms["p0_guard_side"])))
    ck(call(m, syms["p0_guard_rb"], 0, 0) == SG_RB_OK, "G3: rb=ok (the write-back read back)")
    ck(call(m, syms["sg_nrb"]) >= 1 and call(m, syms["sg_n"]) >= 1,
       "G3: the guard census counts the rollback (sgrb>=1)", str(call(m, syms["sg_nrb"])))
    ck(rc == 0, "G3: the commit is NOT reported as applied (rc=0)", str(rc))
    ck(call(m, syms["p0_last_why"]) == 8, "G3: p0_last_why() == 8 (why=guard)",
       str(call(m, syms["p0_last_why"])))
    ck(d == [], "G3: the third snapshot equals the pre-commit image in all three regions",
       str([(hex(m.addr_of(i)), a, b) for i, a, b in d]))
    ck(read_raw(m, F0[row0a]) == 1, "G3: the row's own field was put back (0x0001)",
       hex(read_raw(m, F0[row0a])))
    ev0 = ev(m, 0)
    line = [l for l in ev0.splitlines() if "p0wr" in l][-1]
    ck(line == "p0wr id=000A v=0002 back=0001 ok=0 why=guard guard=rollback side=3 rb=ok",
       "G3: the log line says ok=0 why=guard guard=rollback side=3 rb=ok", line)
    gd = [l for l in ev0.splitlines() if l.startswith("p0gd")][-1]
    ck(gd == "p0gd 061381FA:88:00;061381FB:01:00;06138201:06:00;",
       "G3: the p0gd line names the 3 side bytes with addr:old:new", gd)
    ck(m.byte(0x061381FA) == 0x88 and m.byte(0x061381FB) == 0x01 and m.byte(0x06138201) == 0x06,
       "G3: the 3 addresses hold their ORIGINAL bytes again")

    # ==========================================================================================
    print("\nM2 GUARD_WIN=0 (the literal two-664 B reading) is measurably blind to 0x000A")
    m = boot_guard(payload, hook=0, guard=1, measure=1, win=0, real=True, plant_guard_ram=True)
    before = m.snap()
    call(m, syms["sg_measure_arm"], 0, row0a)
    rc = call(m, syms["p0_commit"], row0a, 1)
    call(m, syms["sg_measure_disarm"])
    d = m.diff_bytes(before, m.snap())
    ck(call(m, syms["sg_win"]) == 0, "M2: GUARD_WIN=0 is latched (sg_win()==0)")
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_OK,
       "M2: the same commit is judged OK when the window is not audited",
       str(call(m, syms["p0_guard_v"], 0, 0)))
    ck(call(m, syms["p0_guard_side"]) == 0, "M2: side == 0 (the 3 bytes are invisible)")
    side_addrs = [m.addr_of(i) for i, _, _ in d if m.addr_of(i) in (0x061381FA, 0x061381FB,
                                                                   0x06138201)]
    ck(sorted(side_addrs) == [0x061381FA, 0x061381FB, 0x06138201],
       "M2: but 0x000A's 3 side bytes DID change in RAM", str(
           [(hex(m.addr_of(i)), a, b) for i, a, b in d]))
    ck(rc == 1, "M2: and the commit is reported applied", str(rc))
    line = [l for l in ev(m, 0).splitlines() if "p0wr" in l][-1]
    ck("guard=ok" in line and "side=0" in line, "M2: the log says guard=ok side=0", line)

    # ==========================================================================================
    print("\nG4 a write-back that does not land: rb=fail, never a pretended success")
    SIDE = 0x0613B5C1                     # inside the window, not any row's own byte
    m = boot_guard(payload, hook=0, guard=1, real=False,
                   poison={SIDE: 0xEE}, sabotage={SIDE: 0xEE})
    before = m.snap()
    rc = call(m, syms["p0_commit"], row16, 1)
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_RB, "G4: verdict is SG_RB")
    ck(call(m, syms["p0_guard_rb"], 0, 0) == SG_RB_FAIL,
       "G4: rb == SG_RB_FAIL (the write-back was undone)", str(call(m, syms["p0_guard_rb"], 0, 0)))
    ck(m.sabotage_hits == [SIDE], "G4: the write-back really was attempted at the side address",
       str([hex(x) for x in m.sabotage_hits]))
    ck(m.byte(SIDE) == 0xEE, "G4: the sabotaged byte still holds the poisoned value (not restored)")
    ck(rc == 0, "G4: the commit is not reported applied")
    ev0 = ev(m, 0)
    line = [l for l in ev0.splitlines() if "p0wr" in l][-1]
    ck("ok=0 why=guard guard=rollback side=1 rb=fail" in line,
       "G4: the log line says ok=0 why=guard guard=rollback side=1 rb=fail", line)
    ck("Wrote OK" not in m.logtext(), "G4: nothing anywhere says the write succeeded")

    # the same commit without the sabotage: rb=ok
    m = boot_guard(payload, hook=0, guard=1, real=False, poison={SIDE: 0xEE})
    call(m, syms["p0_commit"], row16, 1)
    ck(call(m, syms["p0_guard_rb"], 0, 0) == SG_RB_OK and m.byte(SIDE) == 0x00,
       "G4: without the sabotage the same rollback lands (rb=ok, byte restored)",
       "%d/0x%02X" % (call(m, syms["p0_guard_rb"], 0, 0), m.byte(SIDE)))

    # ==========================================================================================
    print("\nG5 the 64-byte cap: a large diff fails and is rolled back")
    m = boot_guard(payload, hook=0, guard=1, real=False, poison_bulk=(0x0613B600, 100))
    before = m.snap()
    rc = call(m, syms["p0_commit"], row16, 1)
    ck(call(m, syms["sg_max"]) == 64, "G5: SG_MAX_CHANGED == 64 (sg_max())")
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_CAP, "G5: verdict is SG_CAP",
       str(call(m, syms["p0_guard_v"], 0, 0)))
    nside = call(m, syms["p0_guard_side"])
    ck(90 <= nside <= 100, "G5: side is the exact out-of-mask count (~100)", str(nside))
    after = m.snap()
    d = m.diff_bytes(before, after)
    ck(rc == 0, "G5: the commit fails (rc=0)")
    ck(call(m, syms["sg_ncap"]) >= 1, "G5: the census counts the cap",
       str(call(m, syms["sg_ncap"])))
    ck(d == [], "G5: all 100 bytes were written back from the snapshot",
       str(len(d)))
    ev0 = ev(m, 0)
    line = [l for l in ev0.splitlines() if "p0wr" in l][-1]
    ck("guard=cap" in line and ("side=%d" % nside) in line and "rb=ok" in line,
       "G5: the log line says guard=cap side=%d rb=ok" % nside, line)

    # ==========================================================================================
    print("\nG6 the counter area (loader_status) is exempt: noticed, never rolled back")
    CTR = N.SG_CTR
    ck(call(m, syms["sg_exempt"], CTR) == 1 and call(m, syms["sg_exempt"], CTR + 0x1F) == 1,
       "G6: sg_exempt() covers 0x03E9F100..0x03E9F11F")
    ck(call(m, syms["sg_exempt"], CTR - 1) == 0 and call(m, syms["sg_exempt"], CTR + 0x20) == 0,
       "G6: sg_exempt() excludes the neighbours (0x03E9F0FF / 0x03E9F120)")
    ctr_before = m.word(CTR)
    m2 = boot_guard(payload, hook=0, guard=1, real=False, ctr_write=(CTR + 4, 0xC0FFEE11))
    ctr_before = m2.word(CTR + 4)
    call(m2, syms["p0_commit"], row16, 1)
    ck(m2.word(CTR + 4) == 0xC0FFEE11, "G6: the camera's counter write SURVIVES the commit",
       hex(m2.word(CTR + 4)))
    ck(m2.word(CTR + 4) != ctr_before, "G6: the counter really was changed by the dispatcher")
    ck(call(m2, syms["p0_guard_v"], 0, 0) == SG_OK,
       "G6: an exempt change is not a side write (verdict SG_OK)",
       str(call(m2, syms["p0_guard_v"], 0, 0)))
    ck(call(m2, syms["p0_guard_side"]) == 0, "G6: side == 0 (exempt bytes are not counted)")
    ck(call(m2, syms["sg_ctr"]) >= 1, "G6: sg_ctr() >= 1 (the change was noticed)",
       str(call(m2, syms["sg_ctr"])))
    ck(call(m2, syms["sg_nctr"]) >= 1, "G6: the flight census counts it (sg_nctr>=1)",
       str(call(m2, syms["sg_nctr"])))

    # ==========================================================================================
    print("\nG7 GUARD_MEASURE: the round, a:\\NAVGUARD.LOG, and the restore")
    CLOSED0 = [r for r in range(len(F0)) if not _wl_open(F0[r]["id"], 0)]
    CLOSED9 = [r for r in range(len(F9)) if not _wl_open(F9[r]["id"], 9)]
    ck(len(CLOSED0) == 26 and len(CLOSED9) == 15,
       "G7: the round covers page 0's 26 closed rows + page 9's 15", "%d/%d" % (len(CLOSED0),
                                                                              len(CLOSED9)))
    meas0 = [r for r in CLOSED0 if F0[r]["kind"] != 0 and F0[r]["nsub"] and not F0[r]["gate"]]
    meas9 = [r for r in CLOSED9 if F9[r]["kind"] != 0 and F9[r]["nsub"] and not F9[r]["gate"]]
    ck(len(meas0) == 16 and len(meas9) == 9,
       "G7: 16 page-0 + 9 page-9 closed rows can actually be committed", "%d/%d" % (len(meas0),
                                                                                  len(meas9)))
    m = boot_guard(payload, hook=0, guard=1, measure=1, real=False, plant_guard_ram=True)
    before = m.snap()
    raw_before = {(0, f["id"]): read_raw(m, f) for f in F0 if f["kind"]}
    raw_before.update({(9, f["id"]): read_raw(m, f) for f in F9 if f["kind"]})
    ck(call(m, syms["sg_measure"]) == 1, "G7: GUARD_MEASURE=1 is latched")
    ran = call(m, syms["sg_measure_round"])
    ck(ran == 1, "G7: sg_measure_round() ran", str(ran))
    ck(call(m, syms["sg_measure_done"]) == 1, "G7: sg_measure_done() == 1")
    log = m.files.get(b"a:\\NAVGUARD.LOG")
    ck(log is not None, "G7: a:\\NAVGUARD.LOG exists")
    txt = log.decode("latin-1", "replace") if log else ""
    lines = txt.splitlines()
    p0l = [l for l in lines if l.startswith("p0 ")]
    p9l = [l for l in lines if l.startswith("p9 ")]
    ck(len(p0l) == 26, "G7: 26 page-0 lines (one per closed row)", str(len(p0l)))
    ck(len(p9l) == 15, "G7: 15 page-9 lines (one per closed row)", str(len(p9l)))
    skip = [l for l in lines if "mask=skip" in l]
    ck(len(skip) == 16, "G7: 16 rows have no value table and are logged mask=skip", str(len(skip)))
    okn = [l for l in lines if "mask=ok" in l]
    non = [l for l in lines if "mask=none" in l]
    ck(len(okn) + len(non) == 25,
       "G7: 25 rows were really submitted (16+9); the rest are skips",
       "ok=%d none=%d" % (len(okn), len(non)))
    round_line = [l for l in lines if l.startswith("round=")][-1]
    ck("residual=0" in round_line and "round=ok" in round_line,
       "G7: the full-region comparison after the round is residual=0", round_line)
    ck(" measured=25" in round_line and " skipped=16" in round_line,
       "G7: the round line reports measured=25 skipped=16", round_line)
    d = m.diff_bytes(before, m.snap())
    ck(d == [], "G7: the three regions are byte-identical to the pre-round snapshot",
       str([(hex(m.addr_of(i)), a, b) for i, a, b in d]))
    same = 0
    for page, rows in ((0, CLOSED0), (9, CLOSED9)):
        for r in rows:
            f = (F0 if page == 0 else F9)[r]
            if not f["kind"] or not f["nsub"] or f["gate"]:
                continue
            same += 1 if read_raw(m, f) == raw_before[(page, f["id"])] else 0
    ck(same == 25, "G7: every measured row's own field is back to its pre-round value",
       "%d/25" % same)
    # the value in each line IS "the first legal table value that differs from the camera's value"
    bad = []
    for l in okn + non:
        mt = re.match(r"p([09]) ([0-9A-F]{4}) r=([0-9A-F]{4}) v=([0-9A-F]{4}) idx=(\d+)", l)
        if not mt:
            bad.append(l)
            continue
        page, item = int(mt.group(1) == "9") * 9, int(mt.group(2), 16)
        tbl = F0 if page == 0 else F9
        f = next(x for x in tbl if x["id"] == item)
        cur = raw_before[(page, item)]
        first = None
        for v in f["sub"]:
            vv = v & 1 if f["kind"] == 3 else v
            if vv != (cur & 1 if f["kind"] == 3 else cur):
                first = v
                break
        if first is None:
            bad.append(l)
            continue
        if int(mt.group(4), 16) != first:
            bad.append(l)
    ck(not bad, "G7: every v= is the first legal table value different from the current value",
       str(bad[:2]))
    ck(call(m, syms["sg_measure_round"]) == 0, "G7: the round runs at most once per flight")
    # GUARD_MEASURE without SUBMIT_GUARD must be inert
    m = boot_guard(payload, hook=0, guard=0, measure=1)
    ck(call(m, syms["sg_measure"]) == 0, "G7: GUARD_MEASURE=1 with SUBMIT_GUARD=0 is latched OFF")
    ck(call(m, syms["sg_measure_round"]) == 0, "G7: and the round refuses to run")
    ck(m.files.get(b"a:\\NAVGUARD.LOG") is None, "G7: no a:\\NAVGUARD.LOG is written")

    # the automatic trigger: 2 suppressed exchanges on an installed (HOOK=1) flight
    m = boot_guard(payload, page=0, hook=1, guard=1, measure=1, real=False, plant_guard_ram=True)
    for _ in range(2):
        m.wrapper()
    ck(call(m, syms["sg_measure_done"]) == 1,
       "G7: the flight itself runs the round at the 2nd suppressed exchange")
    t = m.files.get(b"a:\\NAVGUARD.LOG", b"").decode("latin-1", "replace")
    ck(t.count("p0 ") == 26 and t.count("p9 ") == 15 and "round=" in t,
       "G7: the auto-run round wrote the same 41-row log", str(len(t)))

    # ==========================================================================================
    print("\nG8 0x001A: the BLOCK-side rollback (2 bytes), through the REAL dispatcher")
    row1a = row_of(F0, 0x001A)
    m = boot_guard(payload, hook=0, guard=1, measure=1, real=True, plant_guard_ram=True)
    call(m, syms["sg_measure_arm"], 0, row1a)
    m.uc.mem_write(0x0613B717, b"\x2B")     # L1A2STEP: make the monotonic gate let 0x2B through
    before = m.snap()                        # the baseline includes the two-step poke
    rc = call(m, syms["p0_commit"], row1a, 0)
    call(m, syms["sg_measure_disarm"])
    ck(call(m, syms["p0_guard_v"], 0, 0) == SG_RB,
       "G8: 0x001A is judged rollback (its shadow bytes 0x03EAF066/0x0613B57E move)",
       str(call(m, syms["p0_guard_v"], 0, 0)))
    ck(call(m, syms["p0_guard_side"]) == 2, "G8: side == 2",
       str(call(m, syms["p0_guard_side"])))
    d = m.diff_bytes(before, m.snap())
    outside = [(m.addr_of(i), a, b) for i, a, b in d
               if m.addr_of(i) not in (0x0613B717, 0x03EAF1FF)]
    ck(outside == [], "G8: after the rollback the only difference is 0x1A's own in-mask field",
       str([(hex(x), a, b) for x, a, b in outside]))
    ck(m.byte(0x03EAF066) == 0x14 and m.byte(0x0613B57E) == 0x14,
       "G8: the 2 shadow bytes are back to 0x14",
       "0x%02X/0x%02X" % (m.byte(0x03EAF066), m.byte(0x0613B57E)))
    ck(rc == 0, "G8: the commit is not reported applied")

    # ==========================================================================================
    print("\nG9 the page hint: Rolled back / Rollback failed (never Wrote OK)")
    SIDE = 0x0613B5C1

    def ui_commit(sabotage=None):
        m = boot_guard(payload, page=9, sel=row16, hook=1, guard=1, real=False,
                       poison={SIDE: 0xEE}, sabotage=(sabotage or None))
        m.disp.clear()
        P.press(m, T.M_SET)          # enter EDIT on the selected row
        P.press(m, T.M_DOWN)         # one step down the value list
        P.press(m, T.M_SET)          # confirm -> nav_confirm_edit -> p0_commit
        return m

    m = ui_commit()
    txt = cstr(m, call(m, syms["ui_toast_get"]))
    ck(txt == "Rolled back", "G9: a successful rollback shows 'Rolled back'", repr(txt))
    ck("Wrote OK" not in txt, "G9: it does not claim the write succeeded")
    ck(m.byte(SIDE) == 0x00, "G9: the poisoned side byte is back to 0x00")
    m = ui_commit(sabotage={SIDE: 0xEE})
    txt = cstr(m, call(m, syms["ui_toast_get"]))
    ck(txt == "Rollback failed", "G9: a failed write-back shows 'Rollback failed'", repr(txt))
    ck(m.byte(SIDE) == 0xEE, "G9: and the byte really is not restored")

    # ==========================================================================================
    print("\nG10 the guard's own plumbing")
    m = boot_guard(payload, hook=0, guard=1, real=False)
    ck(call(m, syms["sg_end"]) == SG_MISS, "G10: sg_end() without sg_begin() is SG_MISS")
    ck(call(m, syms["sg_max"]) == 64, "G10: sg_max() == 64")
    n = call(m, syms["sg_text"], 0, 0)
    ck(n == 0, "G10: sg_text() with no side bytes is empty")
    ck(syms["sg_mask_of"] and syms["sg_exempt"], "G10: the type-facing accessors are linked")
    # the toast strings are in the image (a static gate, independent of the run)
    ck(b"Rolled back\x00" in payload and b"Rollback failed\x00" in payload,
       "G10: both page hints are compiled into the payload")
    ck(b"NAVGUARD.LOG" in payload, "G10: a:\\NAVGUARD.LOG is compiled into the payload")

    # ==========================================================================================
    print("\n%d assertions, %d failed" % (len(PASSES) + len(FAILS), len(FAILS)))
    for what, detail in FAILS:
        print("  FAILED: %s  (%s)" % (what, detail))
    return 0 if not FAILS else 1


def _wl_open(item, page):
    """the navv19 whitelist, restated here from whitelist.c's table (open rows only)"""
    OPEN0 = {0x0016, 0x0029, 0x0018, 0x0090, 0x0017, 0x007E}
    OPEN9 = {0x0029, 0x00A4, 0x007E, 0x0035, 0x002D, 0x0022, 0x007F}
    return item in (OPEN0 if page == 0 else OPEN9)


if __name__ == "__main__":
    sys.exit(main())
