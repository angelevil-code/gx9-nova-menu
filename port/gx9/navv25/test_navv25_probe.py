#!/usr/bin/env python3
"""test_navv25_probe.py -- navv25's PSTYLE_PROBE and its fourth audit region, in unicorn.

WHAT THIS PROVES (the delivery requirements, one group each)
  P1  the switches/constants: the probe exists, the fourth region is 0x05EB0000+0x9800, and it is
      DISABLED unless REAL=1 AND SUBMIT_GUARD=1 AND PSTYLE_PROBE=1;
  P2  the fourth region's own snapshot/diff: 0 when disabled (even after a synthetic change), and
      it really SEES a 127-byte synthetic change when enabled (verification #5);
  P3  ONE simulated submit of 0x001F: pscase=1, psapply=1, psflag 0->1, rej=0000, win/eep/ctr/664B
      all 0, psreg1=127 -- counted BOTH by the payload (G_BLOCK+0x14 handshake) and independently
      by unicorn code hooks at 0x0426E814 / 0x0413E53A (verification #2);
  P4  the second identical submit: psreg2=0 (idempotence), counters 2/2, psflag 1->1
      (verification #3);
  P5  the full ps_probe_run(): the summary fields, a:\\NAVPS.LOG's exact lines, the success
      criterion, one-shot semantics, and that the three setting regions and G_BLOCK are untouched;
  P6  the wrong item 0x0032: pscase=0, rej=0101, the ledger is rolled back, the log says
      "PS probe: no effect" and the probe is NOT judged successful (verification #4);
  P7  the guard still rolls back an out-of-mask WIN write in a PSTYLE_PROBE=1 flight (verification
      #6) and the page still says "Rolled back";
  P8  the flight trigger: one probe at the 2nd suppressed exchange, ok/no-effect toasts, no probe
      when HOOK=0, no probe/fields/file when PSTYLE_PROBE=0;
  P9  PSTYLE_ITEM/PSTYLE_VALUE: 0x001F accepts 0/1/2, 0xFFFF and 0x0055 are rejected; the item the
      card spells is the item submitted.

The machine is navv23_harness (navv19's payload machine + the REAL dispatcher option + the guard
RAM).  Every count the payload reports is cross-checked against a unicorn code hook at the two
firmware addresses, so "pscase=2" is not the payload grading itself.

usage: python port/gx9/navv25/test_navv25_probe.py --bin port/gx9/navv25/out/navv25.sealed.bin \\
                                                   --nm port/gx9/navv25/out/navanav.nm.txt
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
sys.path.insert(0, str(HERE.parent / "navv23"))

import navv23_harness as N                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402
from unicorn import UC_HOOK_CODE                 # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR  # noqa: E402

H = T.H
PASSES, FAILS = [], []
STOP = 0x06FFFFF0
SG_MENU, SG_MENU_LEN = 0x05EB0000, 0x9800
CASE_SITE, APPLY_SITE = 0x0426E814, 0x0413E53A
PS_FLAG, PS_REJ = 0x061293F8, 0x061387B4
GBLOCK, GB_SAVE = 0x0613B0E0, 0x2C

SYMS = (
    "sg_menu_on", "sg_set_menu", "sg_menu_snap", "sg_menu_diff", "sg_menu_rebase",
    "sg_menu_len", "sg_menu_addr", "sg_last_win", "sg_last_eep", "sg_last_ctr", "sg_last_mir",
    "ps_reset", "ps_probe_run", "ps_probe_done", "ps_ok", "ps_case", "ps_apply",
    "ps_hs1", "ps_hs2", "ps_flag0", "ps_flag1", "ps_flag2",
    "ps_rej0", "ps_rej1", "ps_rej2", "ps_reg1", "ps_reg2",
    "ps_win", "ps_eep", "ps_ctr", "ps_mir", "ps_item", "ps_value",
    "ps_report_line", "ps_log_write", "ps_log_bytes",
    "p0_l2_submit_hs", "p0_l2_last_rej",
    "p0_commit", "sg_measure_arm", "sg_measure_disarm", "p0_guard", "p0_guard_v",
    "p0_guard_side", "p0_guard_rb", "sg_n", "sg_nok", "ui_toast_get",
)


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
    """call a payload function; args go in r0..r3; returns r0 as a signed int."""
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
    while len(out) < 512:
        b = bytes(m.rd(ptr + len(out), 1))
        if b == b"\x00":
            break
        out += b
    return out.decode("latin-1", "replace")


def base_cfg(**kw):
    d = dict(FRAMES=30, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0, HOOK=0,
             SUBMIT_GUARD=1, PSTYLE_PROBE=1)
    d.update(kw)
    return T.keyed_cfg(**d)


def boot(m, cfg):
    m = N.boot(m, cfg, real_dispatch=True, plant_guard_ram=True)
    return m


def flight(blob, cfg, frames=12):
    m = N.boot(blob, cfg, real_dispatch=True, plant_guard_ram=True)
    for _ in range(frames):
        m.wrapper()
    return m


def hook_hits(m):
    """count executions of the two firmware addresses, independently of the payload."""
    hits = {"case": 0, "apply": 0}

    def on_code(uc, address, size, user):
        if address == CASE_SITE:
            hits["case"] += 1
        elif address == APPLY_SITE:
            hits["apply"] += 1

    m.uc.hook_add(UC_HOOK_CODE, on_code)
    return hits


def navps(m) -> str:
    v = m.files.get(b"a:\\NAVPS.LOG")
    return v.decode("latin-1", "replace") if v is not None else ""


def summary(m) -> str:
    return m.files.get(b"a:\\NOVAHOLD.LOG", b"").decode("latin-1", "replace")


def menu_snap(m):
    return bytes(m.rd(SG_MENU, SG_MENU_LEN))


def menu_net_diff(m, before):
    now = bytes(m.rd(SG_MENU, SG_MENU_LEN))
    return sum(1 for a, b in zip(before, now) if a != b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv25.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    syms = load_syms(Path(a.nm))
    ck(len(payload) > 250000, "the payload loaded (%d B)" % len(payload))
    miss = [s for s in SYMS if s not in syms]
    ck(not miss, "every navv25 probe symbol is in the image", str(miss))

    # ==========================================================================================
    print("\nP1 the switches and the fourth region's constants")
    m = boot(payload, base_cfg(PSTYLE_PROBE=0))
    ck(call(m, syms["sg_menu_on"]) == 0, "P1 PSTYLE_PROBE=0: sg_menu_on() == 0")
    ck(call(m, syms["sg_menu_len"]) == SG_MENU_LEN, "P1 sg_menu_len() == 0x9800")
    ck(call(m, syms["sg_menu_addr"]) == SG_MENU, "P1 sg_menu_addr() == 0x05EB0000")
    ck(call(m, syms["ps_probe_done"]) == 0 and call(m, syms["ps_ok"]) == 0,
       "P1 the probe starts not-run and not-ok")
    p = call(m, syms["ps_report_line"])
    ck(cstr(m, p) == "", "P1 the summary token is empty when the fourth region is disabled")
    ck(call(m, syms["ps_probe_run"], 0x001F, 0) == 0,
       "P1 ps_probe_run() refuses when PSTYLE_PROBE=0")
    ck(call(m, syms["ps_probe_done"]) == 0, "P1 ... and does not mark itself done")
    ck(b"a:\\NAVPS.LOG" not in m.files, "P1 ... and writes no a:\\NAVPS.LOG")
    ck("psprobe=" not in summary(m), "P1 ... and adds no psprobe= field to NOVAHOLD.LOG")
    ck(m.u32(PS_FLAG) == 0, "P1 the receipt 0x061293F8 starts at 0", hex(m.u32(PS_FLAG)))
    ck(m.rd(PS_REJ, 2) == b"\x00\x00", "P1 the rejection ledger starts at 0000")

    m = boot(payload, base_cfg(PSTYLE_PROBE=1, SUBMIT_GUARD=0))
    ck(call(m, syms["sg_menu_on"]) == 0,
       "P1 PSTYLE_PROBE=1 without SUBMIT_GUARD=1 latches the region OFF")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, REAL=0))
    ck(call(m, syms["sg_menu_on"]) == 0,
       "P1 PSTYLE_PROBE=1 without REAL=1 latches the region OFF")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1))
    ck(call(m, syms["sg_menu_on"]) == 1, "P1 PSTYLE_PROBE=1 + REAL=1 + SUBMIT_GUARD=1 arms it")
    ck(call(m, syms["ps_probe_done"]) == 0, "P1 arming does not run the probe")

    # ==========================================================================================
    print("\nP2 the fourth region sees a synthetic change only when enabled (verification #5)")
    m = boot(payload, base_cfg(PSTYLE_PROBE=0))
    call(m, syms["sg_menu_snap"])
    m.uc.mem_write(SG_MENU + 0x07DA, bytes([m.byte(SG_MENU + 0x07DA) ^ 0xFF]))
    ck(call(m, syms["sg_menu_diff"]) == 0,
       "P2 disabled: a synthetic menu change is NOT seen (0), because no snapshot was taken")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1))
    call(m, syms["sg_menu_snap"])
    base = menu_snap(m)
    old = m.byte(SG_MENU + 0x07DA)
    m.uc.mem_write(SG_MENU + 0x07DA, bytes([old ^ 0xFF]))
    ck(call(m, syms["sg_menu_diff"]) == 1, "P2 enabled: one synthetic byte is seen")
    ck(call(m, syms["sg_menu_rebase"]) == 0 and call(m, syms["sg_menu_diff"]) == 0,
       "P2 a rebase makes the current block the new baseline (0)")
    # the measured shape: 127 consecutive bytes
    m.uc.mem_write(SG_MENU + 0x0700, bytes(range(127)))
    ck(call(m, syms["sg_menu_diff"]) == 127,
       "P2 enabled: a synthetic 127-byte change is seen as 127 (the measured shape)")
    call(m, syms["sg_menu_rebase"])
    m.uc.mem_write(SG_MENU + SG_MENU_LEN - 1, bytes([m.byte(SG_MENU + SG_MENU_LEN - 1) ^ 1]))
    ck(call(m, syms["sg_menu_diff"]) == 1, "P2 the last byte of the region is inside the audit")
    call(m, syms["sg_menu_rebase"])
    m.uc.mem_write(0x06137C90, bytes([m.byte(0x06137C90) ^ 1]))
    ck(call(m, syms["sg_menu_diff"]) == 0, "P2 a change OUTSIDE the region is not counted")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1))
    before3 = m.snap()
    call(m, syms["sg_menu_snap"])
    ck(m.snap() == before3, "P2 the fourth snapshot writes nothing into the guard's three regions")

    # ==========================================================================================
    print("\nP3 ONE simulated 0x001F submit: pscase=1 psapply=1 psflag=0->1 psreg1=127")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1))
    hits = hook_hits(m)
    call(m, syms["ps_reset"])
    before3 = m.snap()
    gb0 = bytes(m.rd(GBLOCK, GB_SAVE))
    call(m, syms["sg_menu_snap"])
    ck(m.u32(PS_FLAG) == 0 and m.rd(PS_REJ, 2) == b"\x00\x00", "P3 the witnesses start at 0 / 0000")
    hs = call(m, syms["p0_l2_submit_hs"], 0x001F, 0x0000)
    ck(hs == 1, "P3 the G_BLOCK+0x14 completion handshake reads 1", str(hs))
    ck(hits["case"] == 1, "P3 unicorn counted the case entry 0x0426E814 exactly once",
       str(hits["case"]))
    ck(hits["apply"] == 1, "P3 unicorn counted the apply entry 0x0413E53A exactly once",
       str(hits["apply"]))
    ck(m.u32(PS_FLAG) == 1, "P3 the receipt 0x061293F8 is 1 after the submit", hex(m.u32(PS_FLAG)))
    ck(m.rd(PS_REJ, 2) == b"\x00\x00", "P3 the gate ledger stayed 0000 (accepted)")
    ck(call(m, syms["p0_l2_last_rej"]) == 0, "P3 the pre-rollback ledger accessor says 0")
    ck(m.snap() == before3, "P3 the three setting regions are byte-identical")
    for name in ("sg_last_win", "sg_last_eep", "sg_last_ctr", "sg_last_mir"):
        ck(call(m, syms[name]) == 0, "P3 %s == 0" % name)
    ck(call(m, syms["sg_n"]) == 1 and call(m, syms["sg_nok"]) == 1,
       "P3 the empty-mask guard ran once and judged it ok")
    ck(call(m, syms["sg_menu_diff"]) == 127, "P3 psreg1 == 127 (the derived menu block)",
       str(call(m, syms["sg_menu_diff"])))
    ck(bytes(m.rd(GBLOCK, GB_SAVE)) == gb0, "P3 G_BLOCK is restored byte for byte")

    # P4: the SECOND identical submit
    call(m, syms["sg_menu_rebase"])
    hs2 = call(m, syms["p0_l2_submit_hs"], 0x001F, 0x0000)
    ck(hs2 == 1, "P4 the second submit also completes its case body", str(hs2))
    ck(hits["case"] == 2, "P4 unicorn: 2 case entries after two submits", str(hits["case"]))
    ck(hits["apply"] == 2, "P4 unicorn: 2 apply entries after two submits", str(hits["apply"]))
    ck(call(m, syms["sg_menu_diff"]) == 0, "P4 psreg2 == 0 (idempotent: the second submit moves nothing)",
       str(call(m, syms["sg_menu_diff"])))
    ck(m.u32(PS_FLAG) == 1, "P4 the receipt stays 1 (1->1)")
    ck(m.rd(PS_REJ, 2) == b"\x00\x00", "P4 the ledger is still 0000")
    ck(m.snap() == before3, "P4 the three setting regions are still byte-identical")
    ck(bytes(m.rd(GBLOCK, GB_SAVE)) == gb0, "P4 G_BLOCK is restored again")

    # ==========================================================================================
    print("\nP5 the full ps_probe_run(): summary + a:\\NAVPS.LOG + one-shot")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1))
    hits = hook_hits(m)
    before3 = m.snap()
    gb0 = bytes(m.rd(GBLOCK, GB_SAVE))
    menu0 = menu_snap(m)
    rc = call(m, syms["ps_probe_run"], 0x001F, 0x0000)
    ck(rc == 1, "P5 ps_probe_run() reports that it ran", str(rc))
    ck(call(m, syms["ps_probe_done"]) == 1, "P5 ps_probe_done() == 1")
    ck(hits["case"] == 2 and hits["apply"] == 2,
       "P5 unicorn counted 2 case + 2 apply entries", "%s" % hits)
    ck(call(m, syms["ps_case"]) == 2, "P5 pscase == 2", str(call(m, syms["ps_case"])))
    ck(call(m, syms["ps_apply"]) == 2, "P5 psapply == 2", str(call(m, syms["ps_apply"])))
    ck(call(m, syms["ps_hs1"]) == 1 and call(m, syms["ps_hs2"]) == 1,
       "P5 both handshakes are 1")
    ck(call(m, syms["ps_flag0"]) == 0 and call(m, syms["ps_flag1"]) == 1
       and call(m, syms["ps_flag2"]) == 1, "P5 psflag is 0 -> 1 -> 1")
    ck(call(m, syms["ps_rej1"]) == 0 and call(m, syms["ps_rej2"]) == 0,
       "P5 psrej is 0000 after both submits")
    ck(call(m, syms["ps_reg1"]) == 127, "P5 psreg1 == 127", str(call(m, syms["ps_reg1"])))
    ck(call(m, syms["ps_reg2"]) == 0, "P5 psreg2 == 0", str(call(m, syms["ps_reg2"])))
    for name in ("ps_win", "ps_eep", "ps_ctr", "ps_mir"):
        ck(call(m, syms[name]) == 0, "P5 %s == 0 (no setting-region byte)" % name)
    ck(call(m, syms["ps_ok"]) == 1, "P5 the success criterion holds (ps_ok == 1)")
    ck(call(m, syms["ps_item"]) == 0x001F and call(m, syms["ps_value"]) == 0,
       "P5 the measured item/value are recorded")
    ck(m.snap() == before3, "P5 the three setting regions are byte-identical after the probe")
    ck(menu_net_diff(m, menu0) == 127,
       "P5 the menu block ends 127 bytes from where it started (first-run effect)")
    ck(bytes(m.rd(GBLOCK, GB_SAVE)) == gb0, "P5 G_BLOCK is restored")
    log = navps(m)
    ck(log != "", "P5 a:\\NAVPS.LOG exists and is not empty")
    ck(len(log.encode("latin-1")) == call(m, syms["ps_log_bytes"]),
       "P5 ps_log_bytes() is the file's length")
    lines = log.splitlines()
    ck(any(l.startswith("navv25 PSTYLE probe: item=001F value=0000") for l in lines),
       "P5 line 1 names the item and value")
    ck("ps1 case=1 apply=1 flag=0->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=127" in log,
       "P5 line 2 is the first submit's exact evidence")
    ck("ps2 case=1 apply=1 flag=1->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=0" in log,
       "P5 line 3 is the second submit's exact evidence")
    ck("pscrit psflag=0->1 && psrej=0000 && win=0 && eep=0 && ctr=0 && x664=0 && second=0" in log,
       "P5 the success criterion is written into the log verbatim")
    ck("pstyle=ok" in log and "PS probe: no effect" not in log,
       "P5 the log says pstyle=ok and never says no effect")
    sm = call(m, syms["ps_report_line"])
    txt = cstr(m, sm)
    for tok in ("psprobe=1", "pst=1", "item=001F", "value=0000", "pscase=2", "psapply=2",
                "psflag=0->1", "psrej=0000", "psreg1=127", "psreg2=0", "win=0", "eep=0",
                "ctr=0", "x664=0", "second=0", "psok=1", "pstyle=ok"):
        ck(tok in txt, "P5 summary carries %s" % tok, txt[:120])
    ck(call(m, syms["sg_n"]) == 2 and call(m, syms["sg_nok"]) == 2,
       "P5 the two probe submits went through the guard (sgn=2 sgok=2)")
    ck(call(m, syms["ps_probe_run"], 0x001F, 0x0000) == 0,
       "P5 the probe is one-shot (a second call returns 0)")
    ck(hits["case"] == 2, "P5 ... and really did not submit again", str(hits["case"]))

    # ==========================================================================================
    print("\nP6 the wrong item 0x0032: pscase=0, rejected, no effect (verification #4)")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, PSTYLE_ITEM=0x0032))
    hits = hook_hits(m)
    before3 = m.snap()
    gb0 = bytes(m.rd(GBLOCK, GB_SAVE))
    rc = call(m, syms["ps_probe_run"], 0x0032, 0x0000)
    ck(rc == 1, "P6 the probe ran (a rejection is still a measurement)")
    ck(hits["case"] == 0 and hits["apply"] == 0,
       "P6 unicorn counted 0 case and 0 apply entries", "%s" % hits)
    ck(call(m, syms["ps_case"]) == 0, "P6 pscase == 0")
    ck(call(m, syms["ps_hs1"]) == 0 and call(m, syms["ps_hs2"]) == 0,
       "P6 no completion handshake on either submit")
    ck(call(m, syms["ps_flag0"]) == 0 and call(m, syms["ps_flag1"]) == 0
       and call(m, syms["ps_flag2"]) == 0, "P6 psflag stays 0 (the case body never ran)")
    ck(call(m, syms["ps_rej1"]) == 0x0101 and call(m, syms["ps_rej2"]) == 0x0101,
       "P6 the gate ledger really says 0101 (read before the rollback)")
    ck(call(m, syms["ps_reg1"]) == 0 and call(m, syms["ps_reg2"]) == 0,
       "P6 the derived menu block did not move")
    ck(call(m, syms["ps_win"]) == 4,
       "P6 win == 4: the 2 ledger bytes moved on each submit and were rolled back",
       str(call(m, syms["ps_win"])))
    ck(call(m, syms["ps_eep"]) == 0 and call(m, syms["ps_ctr"]) == 0
       and call(m, syms["ps_mir"]) == 0, "P6 eep/ctr/x664 are still 0")
    ck(call(m, syms["ps_ok"]) == 0, "P6 the probe is NOT judged successful")
    log = navps(m)
    ck("PS probe: no effect" in log, "P6 a:\\NAVPS.LOG says 'PS probe: no effect' verbatim")
    ck("pstyle=ok" not in log, "P6 ... and never claims ok")
    ck("pstyle=no effect" in log and "psok=0" in log, "P6 the summary says pstyle=no effect psok=0")
    ck("psrej=0101" in log and "psflag=0->0" in log,
       "P6 the summary carries the rejection evidence")
    ck(m.rd(PS_REJ, 2) == b"\x00\x00",
       "P6 the guard rolled the rejection ledger back to 0000 (no unexplained bytes left)")
    ck(m.snap() == before3, "P6 the three setting regions are byte-identical after the rollback")
    ck(bytes(m.rd(GBLOCK, GB_SAVE)) == gb0, "P6 G_BLOCK is restored")
    ck(cstr(m, call(m, syms["ps_report_line"])).find("psok=0") >= 0,
       "P6 the summary accessor agrees (psok=0)")

    # ==========================================================================================
    print("\nP7 the guard still rolls back an out-of-mask WIN write (verification #6)")
    # 0x000A is navv23's measured SIDEBAR row: 3 bytes outside its own field.
    p0f = (HERE / "page0_fields.h").read_text(encoding="utf-8")
    ids = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{4}),\s*P0K", p0f)]
    row0a = ids.index(0x000A)
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, GUARD_MEASURE=1))
    before3 = m.snap()
    call(m, syms["sg_measure_arm"], 0, row0a)
    rc = call(m, syms["p0_commit"], row0a, 1)
    call(m, syms["sg_measure_disarm"])
    ck(rc == 0, "P7 the commit is refused (rc=0)", str(rc))
    ck(call(m, syms["p0_guard"]) == 1, "P7 the guard ran in a PSTYLE_PROBE=1 flight")
    ck(call(m, syms["p0_guard_v"]) == 1, "P7 verdict == SG_RB (rollback)")
    ck(call(m, syms["p0_guard_side"]) == 3, "P7 side == 3 (the measured side bytes)",
       str(call(m, syms["p0_guard_side"])))
    ck(call(m, syms["p0_guard_rb"]) == 1, "P7 rb == SG_RB_OK (write-back confirmed)")
    ck(m.snap() == before3, "P7 the three regions are byte-identical after the rollback")
    ev = m.files.get(b"a:\\NAVW10.LOG", b"").decode("latin-1", "replace")
    line = [l for l in ev.splitlines() if "p0wr" in l]
    ck(bool(line) and "why=guard" in line[-1] and "guard=rollback" in line[-1]
       and "side=3" in line[-1] and "rb=ok" in line[-1],
       "P7 the p0wr line reports why=guard guard=rollback side=3 rb=ok",
       line[-1] if line else "")
    ck(call(m, syms["ps_probe_done"]) == 0, "P7 no probe ran in this direct-commit test")

    # ==========================================================================================
    print("\nP8 the flight trigger: one probe at the 2nd suppressed exchange")
    m = flight(payload, base_cfg(PSTYLE_PROBE=1, HOOK=1, FRAMES=8), frames=12)
    ck(call(m, syms["ps_probe_done"]) == 1, "P8 the probe ran in a real HOOK=1 flight")
    ck(navps(m) != "", "P8 the flight wrote a:\\NAVPS.LOG")
    ck(cstr(m, call(m, syms["ui_toast_get"])) == "PS probe: ok",
       "P8 the page says 'PS probe: ok'")
    final = summary(m)
    ck("psprobe=1 pst=1" in final and "pscase=2" in final and "psok=1" in final,
       "P8 the final NOVAHOLD.LOG carries the measured psprobe= line",
       [l for l in final.splitlines() if "psprobe=" in l][:1])
    ck(any("guard=1" in l and "sgn=2" in l for l in final.splitlines()),
       "P8 the summary counts the two guarded probe submits")
    m = flight(payload, base_cfg(PSTYLE_PROBE=1, HOOK=0, FRAMES=8), frames=4)
    ck(call(m, syms["ps_probe_done"]) == 0, "P8 HOOK=0: no exchange hook, so no probe")
    ck(b"a:\\NAVPS.LOG" not in m.files, "P8 HOOK=0: no a:\\NAVPS.LOG")
    ck("psran=0" in summary(m), "P8 HOOK=0: the summary honestly says psran=0")
    m = flight(payload, base_cfg(PSTYLE_PROBE=1, HOOK=1, FRAMES=8, PSTYLE_ITEM=0x0032), frames=12)
    ck(cstr(m, call(m, syms["ui_toast_get"])) == "PS probe: no effect",
       "P8 a failing probe says 'PS probe: no effect' on screen")
    ck("PS probe: no effect" in navps(m), "P8 ... and in a:\\NAVPS.LOG")
    m = flight(payload, base_cfg(PSTYLE_PROBE=0, HOOK=1, FRAMES=8), frames=12)
    ck(call(m, syms["ps_probe_done"]) == 0, "P8 PSTYLE_PROBE=0: no probe")
    ck(b"a:\\NAVPS.LOG" not in m.files, "P8 PSTYLE_PROBE=0: no a:\\NAVPS.LOG")
    ck("psprobe=" not in summary(m), "P8 PSTYLE_PROBE=0: no psprobe= field (navv23's log)")
    m = flight(payload, base_cfg(PSTYLE_PROBE=1, SUBMIT_GUARD=0, HOOK=1, FRAMES=8), frames=12)
    ck(call(m, syms["ps_probe_done"]) == 0,
       "P8 PSTYLE_PROBE=1 without SUBMIT_GUARD: latched off, nothing runs")
    ck(b"a:\\NAVPS.LOG" not in m.files, "P8 ... and no file")
    ck("psprobe=1 pst=0" in summary(m),
       "P8 ... and the summary says pst=0 (the latch is reported, not hidden)")

    # ==========================================================================================
    print("\nP9 PSTYLE_ITEM / PSTYLE_VALUE")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, PSTYLE_VALUE=1))
    call(m, syms["ps_probe_run"], 0x001F, 0x0001)
    ck(call(m, syms["ps_value"]) == 1, "P9 PSTYLE_VALUE=1 is what was submitted")
    ck(call(m, syms["ps_case"]) == 2 and call(m, syms["ps_ok"]) == 1,
       "P9 0x001F value 1 is accepted and the probe succeeds")
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, PSTYLE_VALUE=2))
    call(m, syms["ps_probe_run"], 0x001F, 0x0002)
    ck(call(m, syms["ps_case"]) == 2 and call(m, syms["ps_ok"]) == 1,
       "P9 0x001F value 2 is accepted and the probe succeeds")
    for item, value, tag in ((0x001F, 0xFFFF, "0xFFFF"), (0x0055, 0x0000, "0x0055")):
        m = boot(payload, base_cfg(PSTYLE_PROBE=1, PSTYLE_ITEM=item, PSTYLE_VALUE=value))
        call(m, syms["ps_probe_run"], item, value)
        ck(call(m, syms["ps_case"]) == 0 and call(m, syms["ps_ok"]) == 0
           and call(m, syms["ps_rej1"]) == 0x0101,
           "P9 %s is rejected by the gate (pscase=0, rej=0101)" % tag)
        ck("PS probe: no effect" in navps(m), "P9 %s: the log says no effect" % tag)
    m = boot(payload, base_cfg(PSTYLE_PROBE=1, PSTYLE_ITEM=0x001F, PSTYLE_VALUE=0))
    ck(call(m, syms["ps_item"]) == 0, "P9 the item is only latched when the probe runs")
    call(m, syms["ps_probe_run"], 0x001F, 0)
    ck(call(m, syms["ps_item"]) == 0x001F and call(m, syms["ps_value"]) == 0,
       "P9 the payload records the item/value it really submitted")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: PSTYLE_PROBE measures 0x001F twice (case/apply/psflag/psreg), the "
          "fourth region sees the 127 B, the wrong item is a logged no-effect, and the guard still "
          "rolls back the WIN side writes." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
