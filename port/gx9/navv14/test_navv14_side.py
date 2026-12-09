#!/usr/bin/env python3
"""test_navv14_side.py -- the red team's P0-1: the 664 B block that a commit silently re-pumps.

THE DEFECT
  A level-2 commit is not "write one field".  The case body re-pumps the whole 664-byte settings
  block 0x03EAF000 into its RAM mirror at 0x0613B518 (the `eep_fix` block), so ONE item can silently
  change OTHER items.  navv11/navv13 only read back the row they asked for, so the damage was
  invisible to the card.  The red team measured, on the real dump:
      0x007B=1 -> 0x0010 (=0x0613B618) 0x20 -> 0x21   and 0x0125 (=0x0613B63D) 0x00 -> 0x01
      0x002A=1 -> 0x0613B615 0x00 -> 0x80, eep 0x03EAF085 0x8D -> 0x8F ...
  ...and writing the original value back still leaves bytes that are not what they were.

WHAT THIS SUITE PROVES (two layers, both offline)
  L1  the REAL dispatcher (out/gx9_dec/03_program.bin + the RAM dump, via fwemu) really moves those
      bytes: the exact addresses/values are asserted, so the payload's audit has a ground truth.
  L2  navv14's audit (eep_audit.c, called from p9_call/p0_call) reports exactly that set: the
      compiled page9_live.c is run in unicorn against a stub that replays L1's measured diff, and
      ea_count()/ea_text()/p9_cross() are checked against L1's numbers.
  L3  the contract: the log carries `p9side=<count> <addr:old:new;...>` and the card is told to
      reboot when another row moved.

exit 0 = every assertion passed.
    PYTHONIOENCODING=utf-8 python port/gx9/navv14/test_navv14_side.py
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

IMAGE = ROOT / "out" / "gx9_dec" / "03_program.bin"
DUMP = ROOT / "out" / "ramdump" / "GX9RAM.BIN"
EEP = 0x03EAF000
MIR = 0x0613B518
BLK = 0x664
PG9 = 0x05EB23C0
GB = 0x0613B0E0
STOP = 0x06FFFFF0
CODE = 0x08100000
ROW_7B, ROW_2A = 2, 15            # the P9F[] rows of items 0x007B / 0x002A

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return ok


def tool(name: str) -> str:
    p = ROOT / "tools" / "llvm" / "bin" / (name + ".exe")
    return str(p) if p.is_file() else (shutil.which(name) or name)


def measure(item: int, value: int):
    """L1: run the REAL dispatcher once and return the (eep+mirror) diffs, absolute addresses."""
    sys.path.insert(0, str(ROOT / "out" / "commit-gaps"))
    import fwemu as F
    e = F.Emu(periph=0, trace=False)
    e0 = bytes(e.rd(EEP, BLK)) + bytes(e.rd(MIR, BLK))
    err = e.commit(9, item, value, 2, PG9)
    e1 = bytes(e.rd(EEP, BLK)) + bytes(e.rd(MIR, BLK))
    out = []
    for i in range(BLK * 2):
        if e0[i] == e1[i]:
            continue
        addr = (EEP + i) if i < BLK else (MIR + (i - BLK))
        out.append((addr, e0[i], e1[i]))
    return out, err


HARNESS_C = r"""
#include "ui_queue.h"

#define GB  0x0613B0E0u

u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v)  { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v)  { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)    { *(volatile u8 *)a = v; }
int p_file_write(const char *p, const void *s, u32 n) { (void)p; (void)s; return (int)n; }

/* the measured side effects of ONE item, generated from layer 1 */
static const u32 mt_addr[] = { %(addrs)s };
static const u8  mt_new[]  = { %(vals)s };
#define MT_N  %(n)du
#define MT_ITEM 0x%(item)04Xu
#define MT_VAL  0x%(val)04Xu

u32 p_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    volatile const u16 *gb = (volatile const u16 *)GB;
    u16 item = gb[1], val = gb[2];
    (void)fn; (void)a0; (void)a1; (void)a2; (void)a3;
    if (item == MT_ITEM && val == MT_VAL) {
        u32 i;
        for (i = 0u; i < MT_N; i++) *(volatile u8 *)mt_addr[i] = mt_new[i];
    }
    return 0u;
}

int ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3) { (void)fn; (void)a0; (void)a1; (void)a2; (void)a3; return -1; }
int ui_wait(int tk, u32 tmo, u32 *ret) { (void)tk; (void)tmo; (void)ret; return -1; }

#include "page9_live.h"
#include "eep_audit.h"

char h_side[EA_TEXT];

u32 h_run(int row, int idx) { p9_log_reset(); return (u32)p9_commit(row, idx); }
u32 h_why(void) { return p9_last_why(); }
int h_index(int row) { return p9_index(row); }
u32 h_cross(void) { return p9_cross(); }
u32 h_count(void) { return ea_count(); }
u32 h_named(void) { return ea_named(); }
int h_side_text(void) { return ea_text(h_side, (int)sizeof h_side); }
void h_reset(void) { ea_reset(); p9_log_reset(); }
"""

HARNESS_LD = """
ENTRY(h_run)
SECTIONS
{
  . = 0x08100000;
  .text   : { *(.text*) }
  .rodata : { *(.rodata*) }
  .data   : { *(.data*) }
  .bss    : { *(.bss*) *(COMMON) }
}
"""

CF = ["--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", "-O1", "-ffreestanding",
      "-nostdlib", "-fPIC", "-fno-builtin", "-fno-inline", "-mfloat-abi=soft",
      "-mno-unaligned-access", "-fno-asynchronous-unwind-tables", "-ffunction-sections",
      "-fdata-sections", "-I", str(HERE), "-I", str(ROOT / "port/gx9/sdk"),
      "-I", str(ROOT / "port/gx9/common"), "-I", str(ROOT / "repo/developer/src"),
      "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-unused-const-variable",
      "-Wno-unused-variable", "-Wno-missing-field-initializers"]


def build(tmp: Path, item: int, val: int, diff) -> dict:
    clang, lld, objcopy, nm = tool("clang"), tool("ld.lld"), tool("llvm-objcopy"), tool("llvm-nm")
    src = HARNESS_C % dict(addrs=", ".join("0x%08Xu" % a for a, _o, _n in diff),
                           vals=", ".join("0x%02Xu" % n for _a, _o, n in diff),
                           n=len(diff), item=item, val=val)
    (tmp / "harness.c").write_text(src, encoding="utf-8")
    (tmp / "harness.ld").write_text(HARNESS_LD, encoding="utf-8")
    objs = []
    for name, path in (("page9_live.c", HERE / "page9_live.c"),
                       ("eep_audit.c", HERE / "eep_audit.c"),
                       ("harness.c", tmp / "harness.c")):
        o = tmp / (name.replace(".c", ".o"))
        r = subprocess.run([clang] + CF + ["-c", str(path), "-o", str(o)],
                           capture_output=True, text=True)
        if not ck(r.returncode == 0, "clang compiles %s" % name, (r.stderr or "").strip()[:200]):
            return {}
        objs.append(str(o))
    elf = tmp / "h.elf"
    r = subprocess.run([lld, "-T", str(tmp / "harness.ld"), "-o", str(elf)] + objs,
                       capture_output=True, text=True)
    if not ck(r.returncode == 0, "ld.lld links the audit harness", (r.stderr or "").strip()[:200]):
        return {}
    bp = tmp / "h.bin"
    subprocess.run([objcopy, "-O", "binary", str(elf), str(bp)], check=True)
    syms = {}
    for line in subprocess.run([nm, str(elf)], capture_output=True, text=True).stdout.splitlines():
        p = line.split()
        if len(p) >= 3:
            syms[p[2]] = int(p[0], 16)
    return {"elf": elf, "bin": bp, "syms": syms}


def run_harness(tmp: Path, item: int, val: int, diff, row: int, idx: int):
    sys.path.insert(0, str(ROOT / "out" / "commit-gaps"))
    import fwemu as F
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                   UC_ARM_REG_LR, UC_ARM_REG_SP)
    h = build(tmp, item, val, diff)
    if not h:
        return None
    e = F.Emu(periph=0, trace=False)
    e.wr(CODE, h["bin"].read_bytes())
    e.uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
    syms = h["syms"]

    def call(name, *args):
        for reg, a in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            e.uc.reg_write(reg, a & 0xFFFFFFFF)
        e.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        e.uc.emu_start(syms[name] | 1, STOP, count=500000)
        return e.uc.reg_read(UC_ARM_REG_R0)

    def s(v):
        return v - (1 << 32) if v >= (1 << 31) else v

    call("h_reset")
    ok = s(call("h_run", row, idx))
    text = ""
    n = s(call("h_side_text"))
    if n > 0:
        text = e.rd(syms["h_side"], n).decode("ascii", "replace")
    return dict(ok=ok, count=call("h_count"), named=call("h_named"),
                cross=call("h_cross"), text=text, why=call("h_why"), index=s(call("h_index", row)))


def main() -> int:
    ck(IMAGE.is_file() and DUMP.is_file(), "the firmware image and the RAM dump are present",
       "%s / %s" % (IMAGE.name, DUMP.name))

    print("\nL1 the REAL dispatcher: what a commit silently moves in the 664 B block")
    d7b, err7b = measure(0x007B, 1)
    d2a, err2a = measure(0x002A, 1)
    print("    0x007B=1: %d bytes (%s)  0x002A=1: %d bytes (%s)"
          % (len(d7b), err7b, len(d2a), err2a))
    for a, o, n in d7b:
        print("      0x%08X: %02X -> %02X" % (a, o, n))
    ck(bool(d7b), "0x007B=1 really changes the settings block (it is not a single-field write)")
    ck(bool(d2a), "0x002A=1 really changes the settings block")
    t7 = {(a, o, n) for a, o, n in d7b}
    t2 = {(a, o, n) for a, o, n in d2a}
    # the red team's bytes, on our ground truth
    ck((0x0613B618, 0x20, 0x21) in t7,
       "0x007B=1: 0x0613B618 0x20 -> 0x21 (the Rec Quality byte the red team measured)")
    ck((0x0613B63D, 0x00, 0x01) in t7,
       "0x007B=1: 0x0613B63D 0x00 -> 0x01 (item 0x005B's mirror byte)")
    ck((0x03EAF1C5, 0x00, 0x01) in t7, "0x007B=1: the eep copy moves too (0x03EAF1C5)")
    ck(any(a == 0x0613B615 and o == 0x00 and n == 0x80 for a, o, n in d2a),
       "0x002A=1: 0x0613B615 0x00 -> 0x80 (the Rec Quality high byte)")
    ck(any(a == 0x03EAF085 for a, _o, _n in d2a),
       "0x002A=1: the eep copy at 0x03EAF085 moves (bits 19 in that word)")
    mirror = [x for x in d7b if x[0] >= MIR]
    eep = [x for x in d7b if x[0] < MIR]
    ck(len(mirror) > len(eep), "the damage is mostly in the RAM MIRROR, not the eep copy",
       "mirror %d / eep %d" % (len(mirror), len(eep)))

    print("\nL2 navv14's audit reports exactly that set (page9_live.c + eep_audit.c in unicorn)")
    idx = 0                                  # p9_sub_02[0] = 0x0001
    tmp = Path(tempfile.mkdtemp(prefix="navv14side-"))
    try:
        r = run_harness(tmp, 0x007B, 1, d7b, ROW_7B, idx)
        if r is None:
            return finish()
        print("    audit: count=%d named=%d cross=%d why=%d side=%s"
              % (r["count"], r["named"], r["cross"], r["why"], r["text"][:120]))
        ck(r["count"] == len(d7b),
           "the logged changed-byte COUNT equals the real dispatcher's (%d)" % len(d7b), str(r["count"]))
        ck(r["named"] == min(len(d7b), 16), "every changed byte is NAMED (<= the 16-item cap)",
           "%d named" % r["named"])
        ck(r["count"] > 0, "the audit says the call changed the block")
        ck("0613B618:20:21;" in r["text"], "the log names 0x0613B618:20:21",
           r["text"][:160])
        ck("0613B63D:00:01;" in r["text"], "the log names 0x0613B63D:00:01")
        ck("03EAF1C5:00:01;" in r["text"], "the log names the eep copy 03EAF1C5:00:01")
        ck(r["text"].count(";") == r["named"], "the text has one entry per named byte")
        ck(r["cross"] >= 1, "the cross-row rescan saw at least one OTHER row move (0x005B)", str(r["cross"]))
        ck(r["ok"] == 1, "the commit itself still verifies (the row's own field was written)")
        ck(r["index"] == idx, "the committed row shows the value it asked for")

        # 0x002A=1: a different item, its own count
        r2 = run_harness(tmp, 0x002A, 1, d2a, ROW_2A, idx)
        if r2 is None:
            return finish()
        ck(r2["count"] == len(d2a),
           "0x002A=1: the logged count equals the real dispatcher's (%d)" % len(d2a), str(r2["count"]))
        ck(any(x in r2["text"] for x in ("0613B615:00:80", "03EAF085:8D:8F")),
           "0x002A=1: the log names one of its measured bytes", r2["text"][:120])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\nL3 the contract in navanav.c (so the card, not just the harness, carries it)")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    ck('sb_s(&s, "\\np9side=")' in nav, "the log prints p9side=")
    ck("sb_d(&s, ea_count())" in nav, "...with the TRUE changed-byte count")
    ck("ea_text(side" in nav and "sb_s(&s, side)" in nav, "...and the addr:old:new; list")
    ck('sb_s(&s, " p9x=")' in nav and "p9_cross()" in nav, "...and p9x= (page 9's moved rows)")
    ck('sb_s(&s, " p0x=")' in nav and "p0_cross()" in nav, "...and p0x= (page 0's moved rows)")
    ck('"Other rows changed: reboot"' in nav,
       "the card tells the operator to reboot when another row moved")
    ck("ea_reset();" in nav, "entry() forgets the audit (REAL=0 prints no field)")
    p0 = (HERE / "page0_live.c").read_text(encoding="utf-8")
    p9 = (HERE / "page9_live.c").read_text(encoding="utf-8")
    ck("ea_begin();" in p0 and "(void)ea_end();" in p0,
       "page 0 snapshots around the ONLY firmware call (so level 1 and the UI job are covered too)")
    ck("ea_begin();" in p9 and "(void)ea_end();" in p9, "page 9 does the same")
    ck("p0_rescan_except(row);" in p0, "page 0 re-reads the OTHER rows after a commit")
    ck("p9_rescan_except(row);" in p9, "page 9 re-reads the OTHER rows after a commit")
    return finish()


def finish() -> int:
    print()
    print("%d assertions, %d failed" % (CHECKS, len(FAILED)))
    if FAILED:
        for f in FAILED:
            print("  FAIL: " + f)
        print("FAIL")
        return 1
    print("PASS -- the 664 B side-write is measured on the real firmware, reported by the payload's")
    print("        own audit with the true byte count, and the card is told to reboot.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
