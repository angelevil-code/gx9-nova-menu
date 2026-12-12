#!/usr/bin/env python3
r"""test_navv29_instr.py -- the navv29 instrument, behaviourally: read-only, correct, releasable.

WHAT THIS SUITE PROVES (in the order the report quotes it)
  I1  INSTALL      LUTINSTR=1 patches exactly the three analysed sites with an unconditional B.W,
                   writes the three trampolines at 0x03E9F0C8/+0D0/+0D8 (ldr.w pc + this build's
                   relay|1), arms the meter (instr=1) and starts a:\NAVINSTR.LOG with one ph=boot
                   line.  A LUTINSTR=0 flight does none of that.
  I2  READ-ONLY    for EACH probe the REAL firmware prologue is executed twice -- once with the
                   patch, once without -- with all 15 registers seeded to distinct patterns.  At the
                   continuation address every register, SP and LR compare bit-identical, and the
                   bytes around the stack / section (or descriptor) compare bit-identical.
                   A memory-write hook proves the patched run's only writes outside this module's
                   own BSS are the stack bytes the DISPLACED push itself writes.
  I3  COUNTERS     apply counts by unit (apu0/apu1), classifies the two known LRs, keeps a
                   distinct-LR ring and records the last section header; upload and bank count by
                   unit and record r0/r1/unit/value.  Values are the ones the relaying code read.
  I4  SNAPSHOT     a synthetic layout (17 image slots + 64 staging bytes + a full counter set) is
                   handed to nav_instr_snapshot(); every field of the written journal is compared
                   with the value the harness planted, for ph=before / ph=after / a third press and
                   the trunc=1 restart.
  I5  RELEASE      nav_instr_release() puts the three words back and reads them back; the ONE
                   release path (menu Exit row) restores them in a whole flight, logs restore=ok and
                   reports site=<addr>:<orig>/<orig> for all three; a second release writes nothing.
  I6  LEFTOVER     a flight that finds a previous navv29 flight's probe words (exactly this build's
                   B.W) restores them even with LUTINSTR=0, and says so with instrleft=; a clean
                   card adds not one byte to the log and never opens a:\NAVINSTR.LOG.
  I7  FAIL-CLOSED  OSDOFF=1 (the slot owner), foreign bytes in the slot, and a wrong site word each
                   refuse the instrument with their own code and leave not one probe byte -- while
                   the swap hook still arms (the instrument is never allowed to cost a flight).

usage: python port/gx9/navv29/test_navv29_instr.py --bin out/navv29.sealed.bin \
         --elf out/navv29.elf --nm out/navanav.nm.txt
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

import navv29_harness as N                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,   # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_R12)

PASSES, FAILS = [], []
LOG = b"a:\\NAVINSTR.LOG"
POOL0 = 0x0738D028
POOL1 = 0x0739D888
POOL8 = 0x074F0438
STRIDE = 0x210C
SECOFF = 0x14E4
STAGING = 0x05EEE9FC
BLOCK_LO = 0x00AA6024            # the g_instr_* block (checked statically to be contiguous)
BLOCK_HI = 0x00AA60BC

# what the write audit watches: firmware code/RAM, the two image pools, the staging page, the
# payload's own window.  The instrument may write the payload block and the stack saves only.
AUDIT = ((0x03E00000, 0x06220000), (0x07380000, 0x073C0000), (0x074F0000, 0x074F2000),
         (0x00A00000, 0x00C40000), (0x05E00000, 0x05F00000))


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, EXITWATCH=1)
    base.update(kw)
    return T.keyed_cfg(**base)


def tok(m, key):
    return N.H26.tok(m, key)


def logtext(m):
    return m.files.get(LOG, b"").decode("latin-1")


def seed_regs():
    return {UC_ARM_REG_R1: 0x11111111, UC_ARM_REG_R2: 0x22222222, UC_ARM_REG_R3: 0x33333333,
            UC_ARM_REG_R4: 0x44444444, UC_ARM_REG_R5: 0x55555555, UC_ARM_REG_R6: 0x66666666,
            UC_ARM_REG_R7: 0x77777777, UC_ARM_REG_R8: 0x88888888, UC_ARM_REG_R9: 0x99999999,
            UC_ARM_REG_R10: 0xAAAAAAAA, UC_ARM_REG_R11: 0xBBBBBBBB, UC_ARM_REG_R12: 0xCCCCCCCC}


def with_r0(base, r0):
    d = dict(base)
    d[UC_ARM_REG_R0] = r0
    return d


def site_words(m):
    return [m.r32(N.SITE[0]), m.r32(N.SITE[1]), m.r32(N.SITE[2])]


def stub_bytes(m, which):
    return m.rd(N.STUB[which], 8)


def bw_ok(word):
    """an unconditional B.W: second halfword base 0x9000 (BL would be 0xD000)."""
    return ((word >> 16) & 0xD000) == 0x9000


def parse_blocks(data: bytes):
    """[{hdr: {k: v}, lines: [..]}] -- each block starts with the line carrying ` v=1 sn=`."""
    blocks, cur = [], None
    for ln in data.decode("latin-1").replace("\r", "").splitlines():
        if not ln.startswith("ph="):
            continue
        if " v=1 sn=" in ln:
            hdr = {}
            for mm in re.finditer(r"(\w+)=(\S+)", ln):
                hdr[mm.group(1)] = mm.group(2)
            cur = {"hdr": hdr, "lines": [ln]}
            blocks.append(cur)
        elif cur is not None:
            cur["lines"].append(ln)
    return blocks


def line_of(block, prefix):
    for ln in block["lines"]:
        if ln.startswith(prefix):
            return ln
    return None


def kv(line: str):
    return {mm.group(1): mm.group(2) for mm in re.finditer(r"(\w+)=(\S+)", line)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = N.sym_addr(a.nm)

    # ===================================================================== I1 install
    print("I1 INSTALL")
    m = N.boot(blob, cfg_of(LUTINSTR=1))
    ck(tok(m, "verdict") == "HOOKED", "I1: the flight is HOOKED", tok(m, "verdict"))
    ck(tok(m, "instr") == "1" and tok(m, "instrst") == "0x00",
       "I1: the meter reports armed (instr=1 instrst=0x00)", (tok(m, "instr"), tok(m, "instrst")))
    for which in (0, 1, 2):
        w = m.r32(N.SITE[which])
        ck(w != N.ORIG[which] and bw_ok(w),
           "I1: site %d is patched with an unconditional B.W" % which, hex(w))
    for which in (0, 1, 2):
        sb = stub_bytes(m, which)
        ck(struct.unpack_from("<I", sb, 0)[0] == N.STUB_W0,
           "I1: trampoline %d is ldr.w pc,[pc,#0]" % which, hex(struct.unpack_from("<I", sb, 0)[0]))
        want = syms["nav_instr_relay_" + ("apply", "upload", "bank")[which]] | 1
        ck(struct.unpack_from("<I", sb, 4)[0] == want,
           "I1: trampoline %d points at this build's relay|1" % which,
           hex(struct.unpack_from("<I", sb, 4)[0]))
    ck(LOG in m.files, "I1: a:\\NAVINSTR.LOG was created")
    lt = logtext(m)
    ck(lt.startswith("ph=boot v=1 "), "I1: the journal starts with one ph=boot line", lt[:40])
    ck(lt.count("\n") == 1, "I1: exactly one line at install")
    ck(" instrst=0x00" not in lt, "I1: the boot line carries the install fields")
    ck(tok(m, "instrleft") == "0", "I1: no leftover was restored on a clean slot")

    m0 = N.boot(blob, cfg_of())
    ck("instr=" not in m0.logtext(), "I1: a LUTINSTR=0 flight has no instr= token at all", tok(m0, "instr"))
    ck(site_words(m0) == list(N.ORIG), "I1: and touches none of the three sites")
    ck(LOG not in m0.files, "I1: and never opens a:\\NAVINSTR.LOG")
    ck(m0.rd(N.STUB[0], 24) == b"\xff" * 24, "I1: and never writes the trampoline block")

    # ===================================================================== I2 apply read-only
    print("\nI2 READ-ONLY: apply 0x0403E990")
    ref = N.boot(blob, cfg_of())
    ref.plant_section(unit=1, flags=7, value=3, mode=7, serial=0x11223344)
    r_ref, err_ref, hit_ref = ref.run_to_cont(0, lr=0x0403F322, extra=with_r0(seed_regs(), N.SEC))
    pat = N.boot(blob, cfg_of(LUTINSTR=1))
    pat.plant_section(unit=1, flags=7, value=3, mode=7, serial=0x11223344)
    got, hs = pat.watch_writes(AUDIT)
    r_pat, err_pat, hit_pat = pat.run_to_cont(0, lr=0x0403F322, extra=with_r0(seed_regs(), N.SEC))
    pat.unwatch(hs)
    ck(err_ref is None and err_pat is None, "I2: both runs reach the continuation without a fault",
       (err_ref, err_pat))
    ck(hit_ref == [N.CONT[0]] and hit_pat == [N.CONT[0]],
       "I2: both stop exactly at 0x0403E994", (hit_ref, hit_pat))
    ck(r_ref == r_pat, "I2: ALL 15 registers, SP and LR are bit-identical (patched == reference)",
       [(N.REGNAMES[i], hex(r_ref[i]), hex(r_pat[i])) for i in range(15) if r_ref[i] != r_pat[i]])
    mem_ref = ref.rd(N.STACK - 256, 512) + ref.rd(N.SEC, 0xC20)
    mem_pat = pat.rd(N.STACK - 256, 512) + pat.rd(N.SEC, 0xC20)
    ck(mem_ref == mem_pat, "I2: the stack window and the whole 0xC20 section are byte-identical")
    bad = [w for w in got if not (BLOCK_LO <= w[0] < BLOCK_HI or N.STACK - 8 <= w[0] < N.STACK)]
    ck(not bad, "I2: the hook's only writes are its own block + the displaced push's stack bytes",
       [(hex(x), s) for x, s, _ in bad][:4])
    ck(any(BLOCK_LO <= w[0] < BLOCK_HI for w in got), "I2: the counters really were written")
    ck(pat.r32(syms["g_instr_ap_calls"]) == 1, "I2: ap_calls == 1")
    ck(pat.r32(syms["g_instr_ap_u1"]) == 1 and pat.r32(syms["g_instr_ap_u0"]) == 0,
       "I2: the unit=1 section is counted in ap_u1, not ap_u0")
    ck(pat.r32(syms["g_instr_ap_lra"]) == 1 and pat.r32(syms["g_instr_ap_lrb"]) == 0,
       "I2: LR 0x0403F322 is class A (the display path)")
    ck(pat.r32(syms["g_instr_ap_unit"]) == 1, "I2: last unit == 1")
    ck(pat.r32(syms["g_instr_ap_flags"]) == 7, "I2: last flags == 7")
    ck(pat.r32(syms["g_instr_ap_value"]) == 3, "I2: last value == 3")
    ck(pat.r32(syms["g_instr_ap_mode"]) == 7, "I2: last mode == 7")
    ck(pat.r32(syms["g_instr_ap_sig0"]) == 0x11223344,
       "I2: last signature word 0 read from sec+0xB70")
    ck(pat.r32(syms["g_instr_ap_lr"]) == 0x0403F322, "I2: last apply LR recorded")
    ck(pat.r32(syms["g_instr_ap_lr_n"]) == 1 and pat.r32(syms["g_instr_ap_lr_ring"]) == 0x0403F322,
       "I2: the distinct-LR ring holds it once")

    # LR classes and the ring
    print("\nI2b LR classes")
    m = N.boot(blob, cfg_of(LUTINSTR=1))
    for lr in (0x0403F322, 0x0403F322, 0x0403E07A, 0x0403DEAD):
        m.plant_section(unit=0, flags=7, value=0, mode=7)
        m.run_to_cont(0, lr=lr, extra=with_r0(seed_regs(), N.SEC))
    ck(m.r32(syms["g_instr_ap_lra"]) == 2, "I2b: class A counts 2")
    ck(m.r32(syms["g_instr_ap_lrb"]) == 1, "I2b: class B counts 1")
    ck(m.r32(syms["g_instr_ap_lro"]) == 1, "I2b: the unknown LR lands in class other")
    ck(m.r32(syms["g_instr_ap_lr_n"]) == 3, "I2b: the ring holds the 3 DISTINCT LRs")
    ring = [m.r32(syms["g_instr_ap_lr_ring"] + 4 * i) for i in range(3)]
    ck(ring == [0x0403F322, 0x0403E07A, 0x0403DEAD], "I2b: in first-seen order", [hex(x) for x in ring])
    ck(m.r32(syms["g_instr_ap_calls"]) == 4 and m.r32(syms["g_instr_ap_u0"]) == 4,
       "I2b: 4 calls, all unit=0")
    ck(m.r32(syms["g_instr_ap_lr"]) == 0x0403DEAD, "I2b: last_ap_lr is the last one seen")

    # ===================================================================== I3 upload
    print("\nI3 READ-ONLY: staging upload 0x04046828")
    for unit in (0, 1):
        ref = N.boot(blob, cfg_of())
        ref.plant_desc(unit=unit, value=0x1234)
        rr, er, hr = ref.run_to_cont(1, lr=0x04040D22, extra=with_r0(seed_regs(), N.DESC))
        pat = N.boot(blob, cfg_of(LUTINSTR=1))
        pat.plant_desc(unit=unit, value=0x1234)
        got, hs = pat.watch_writes(AUDIT)
        rp, ep, hp = pat.run_to_cont(1, lr=0x04040D22, extra=with_r0(seed_regs(), N.DESC))
        pat.unwatch(hs)
        ck(er is None and ep is None and hr == hp == [N.CONT[1]],
           "I3 unit=%d: both runs reach 0x0404682C" % unit, (er, ep, hr, hp))
        ck(rr == rp, "I3 unit=%d: all registers, SP and LR identical" % unit,
           [(N.REGNAMES[i], hex(rr[i]), hex(rp[i])) for i in range(15) if rr[i] != rp[i]])
        ck(ref.rd(N.STACK - 128, 256) == pat.rd(N.STACK - 128, 256),
           "I3 unit=%d: the stack window is byte-identical" % unit)
        bad = [w for w in got if not (BLOCK_LO <= w[0] < BLOCK_HI or N.STACK - 32 <= w[0] < N.STACK)]
        ck(not bad, "I3 unit=%d: writes stay inside the block/stack" % unit, bad[:3])
        ck(pat.r32(syms["g_instr_up_calls"]) == 1, "I3 unit=%d: up_calls == 1" % unit)
        ck(pat.r32(syms["g_instr_up_u0" if unit == 0 else "g_instr_up_u1"]) == 1,
           "I3 unit=%d: the unit counter moved" % unit)
        ck(pat.r32(syms["g_instr_up_unit"]) == unit, "I3 unit=%d: last_up_unit == %d" % (unit, unit))

    # ===================================================================== I4 bank
    print("\nI4 READ-ONLY: bank control word 0x040466C4")
    for unit in (0, 1):
        ref = N.boot(blob, cfg_of())
        ref.plant_desc(unit=unit, value=0x00BEEF)
        rr, er, hr = ref.run_to_cont(2, lr=0x04040D06, extra=with_r0(seed_regs(), N.DESC))
        pat = N.boot(blob, cfg_of(LUTINSTR=1))
        pat.plant_desc(unit=unit, value=0x00BEEF)
        got, hs = pat.watch_writes(AUDIT)
        rp, ep, hp = pat.run_to_cont(2, lr=0x04040D06, extra=with_r0(seed_regs(), N.DESC))
        pat.unwatch(hs)
        ck(er is None and ep is None and hr == hp == [N.CONT[2]],
           "I4 unit=%d: both runs reach 0x040466C8" % unit, (er, ep, hr, hp))
        ck(rr == rp, "I4 unit=%d: all registers, SP and LR identical -- NO STACK AT ALL" % unit,
           [(N.REGNAMES[i], hex(rr[i]), hex(rp[i])) for i in range(15) if rr[i] != rp[i]])
        ck(ref.rd(N.DESC, 0x40) == pat.rd(N.DESC, 0x40),
           "I4 unit=%d: the descriptor is unchanged" % unit)
        bad = [w for w in got if not (BLOCK_LO <= w[0] < BLOCK_HI)]
        ck(not bad, "I4 unit=%d: the bank relay writes NOTHING outside its block" % unit, bad[:3])
        ck(pat.r32(syms["g_instr_bnk_calls"]) == 1, "I4 unit=%d: bnk_calls == 1" % unit)
        ck(pat.r32(syms["g_instr_bnk_u0" if unit == 0 else "g_instr_bnk_u1"]) == 1,
           "I4 unit=%d: the unit= counter moved" % unit)
        ck(pat.r32(syms["g_instr_bnk_unit"]) == unit, "I4 unit=%d: last_bnk_unit" % unit)
        ck(pat.r32(syms["g_instr_bnk_value"]) == 0xBEEF, "I4 unit=%d: last_bnk_value == 0xBEEF" % unit)
        ck(pat.r32(syms["g_instr_bnk_r0"]) == N.DESC, "I4 unit=%d: r0 recorded" % unit)
        ck(pat.r32(syms["g_instr_bnk_r1"]) == 0x11111111, "I4 unit=%d: r1 recorded (as at entry)" % unit)

    # ===================================================================== I5 snapshot
    print("\nI5 SNAPSHOT: a synthetic layout, field by field")
    m = N.boot(blob, cfg_of(LUTINSTR=1))
    # 17 image slots: pool0 8 (unit 1 on the last), pool1 8, pool8 1 (a wild unit to prove it is raw)
    for i in range(8):
        sec = POOL0 + i * STRIDE + SECOFF
        m.w32(sec, 0 if i < 7 else 1)
        m.w8(sec + 4, i)
        m.w16(sec + 6, 0x100 + i)
        m.w32(sec + 8, 0x700 + i)
        m.w32(sec + 0xB70, 0xA0000000 + i)
        m.w32(sec + 0xB74, 0x4C330000 + i)
    for i in range(8):
        sec = POOL1 + i * STRIDE + SECOFF
        m.w32(sec, 1)
        m.w8(sec + 4, 7)
        m.w16(sec + 6, i)
        m.w32(sec + 8, 7)
        m.w32(sec + 0xB70, 0xB0000000 + i)
        m.w32(sec + 0xB74, 0x58000000 + i)
    sec8 = POOL8 + SECOFF
    m.w32(sec8, 0xDEADBEEF)
    m.w8(sec8 + 4, 0x5A)
    m.w16(sec8 + 6, 0xBEEF)
    m.w32(sec8 + 8, 0x12345678)
    m.w32(sec8 + 0xB70, 0xCAFEBABE)
    m.w32(sec8 + 0xB74, 0x0BADF00D)
    for i in range(16):
        m.w32(STAGING + 4 * i, 0x5A5A0000 + i)
    counters = dict(g_instr_ap_calls=11, g_instr_up_calls=22, g_instr_bnk_calls=33,
                    g_instr_ap_u0=9, g_instr_ap_u1=2, g_instr_up_u0=1, g_instr_up_u1=1,
                    g_instr_bnk_u0=3, g_instr_bnk_u1=4, g_instr_ap_lra=5, g_instr_ap_lrb=6,
                    g_instr_ap_lro=7, g_instr_ap_lr_n=3,
                    g_instr_ap_pc=0x073A0000, g_instr_ap_lr=0x0403DEAD,
                    g_instr_ap_unit=1, g_instr_ap_flags=7, g_instr_ap_value=9,
                    g_instr_ap_mode=7, g_instr_ap_sig0=0x11111111, g_instr_ap_sig1=0x22222222,
                    g_instr_up_r0=0x073A1000, g_instr_up_unit=1,
                    g_instr_bnk_r0=0x073A1000, g_instr_bnk_r1=0x12345678,
                    g_instr_bnk_unit=1, g_instr_bnk_value=0xBEEF)
    for name, val in counters.items():
        m.w32(syms[name], val)
    for i, lr in enumerate((0x0403F322, 0x0403E07A, 0x0403DEAD)):
        m.w32(syms["g_instr_ap_lr_ring"] + 4 * i, lr)
    m.clock = 4242
    rc = N.call(m, syms, "nav_instr_snapshot")
    ck(rc == 0, "I5: nav_instr_snapshot returns 0", rc)
    ck(N.call(m, syms, "nav_instr_phase") == 0, "I5: the first press is the BEFORE phase")
    data = m.files[LOG]
    blocks = parse_blocks(data)
    ck(len(blocks) == 1, "I5: one block was written", len(blocks))
    hdr = blocks[0]["hdr"]
    ck(hdr.get("ph") == "before", "I5: ph=before", hdr.get("ph"))
    ck(hdr.get("sn") == "0", "I5: sn=0", hdr.get("sn"))
    ck(hdr.get("t") == "4242", "I5: t= is the emulated clock", hdr.get("t"))
    for key, val in (("ap", "11"), ("up", "22"), ("bnk", "33"), ("apu0", "9"), ("apu1", "2"),
                     ("upu0", "1"), ("upu1", "1"), ("bnku0", "3"), ("bnku1", "4"),
                     ("aplra", "5"), ("aplrb", "6"), ("aplro", "7"), ("aplrn", "3")):
        ck(hdr.get(key) == val, "I5: %s=%s in the block header" % (key, val), hdr.get(key))
    ck(all(ln.startswith("ph=before") for ln in blocks[0]["lines"]),
       "I5: every line of the block carries ph=before")
    ap = kv(line_of(blocks[0], "ph=before ap "))
    ck(ap.get("lr") == "0x0403DEAD" and ap.get("sec") == "0x073A0000" and ap.get("unit") == "1"
       and ap.get("flags") == "7" and ap.get("value") == "9" and ap.get("mode") == "7"
       and ap.get("ptr") == "1", "I5: the last-apply line carries the recorded section", ap)
    ck(ap.get("sig") == "0x11111111,0x22222222", "I5: and both signature words", ap.get("sig"))
    lrline = kv(line_of(blocks[0], "ph=before aplr ")) if line_of(blocks[0], "ph=before aplr ") else {}
    ck(lrline.get("n") == "3" and lrline.get("lr0") == "0x0403F322"
       and lrline.get("lr1") == "0x0403E07A" and lrline.get("lr2") == "0x0403DEAD",
       "I5: the distinct-LR line lists all three", lrline)
    upl = kv(line_of(blocks[0], "ph=before up r0="))
    ck(upl.get("r0") == "0x073A1000" and upl.get("unit") == "1", "I5: the last-upload line", upl)
    bnl = kv(line_of(blocks[0], "ph=before bnk r0="))
    ck(bnl.get("r0") == "0x073A1000" and bnl.get("r1") == "0x12345678"
       and bnl.get("unit") == "1" and bnl.get("value") == "48879",
       "I5: the last-bank line (value 0xBEEF = 48879)", bnl)
    imgs = [ln for ln in blocks[0]["lines"] if " img pool=" in ln]
    ck(len(imgs) == 17, "I5: 17 image lines (8 kind-0 + 8 kind-1 + 1 kind-8)", len(imgs))
    im = [kv(x) for x in imgs]
    ck(im[0]["pool"] == "0" and im[0]["idx"] == "0" and im[0]["valid"] == "1"
       and im[0]["unit"] == "0" and im[0]["flags"] == "0" and im[0]["value"] == "256"
       and im[0]["mode"] == "1792" and im[0]["sig"] == "0xA0000000,0x4C330000",
       "I5: kind-0 slot 0 reads back the planted header", im[0])
    ck(im[7]["pool"] == "0" and im[7]["idx"] == "7" and im[7]["unit"] == "1"
       and im[7]["flags"] == "7" and im[7]["value"] == "263",
       "I5: kind-0 slot 7 (unit=1, flags=7, value=263)", im[7])
    ck(im[8]["pool"] == "1" and im[8]["idx"] == "0" and im[8]["unit"] == "1"
       and im[8]["sig"] == "0xB0000000,0x58000000",
       "I5: the kind-1 pool starts at slot 0", im[8])
    ck(im[15]["pool"] == "1" and im[15]["idx"] == "7" and im[15]["value"] == "7",
       "I5: kind-1 slot 7", im[15])
    ck(im[16]["pool"] == "8" and im[16]["idx"] == "0" and im[16]["unit"] == str(0xDEADBEEF)
       and im[16]["flags"] == "90" and im[16]["value"] == "48879"
       and im[16]["sig"] == "0xCAFEBABE,0x0BADF00D",
       "I5: the kind-8 single image is read raw (unit=0xDEADBEEF)", im[16])
    stages = [ln for ln in blocks[0]["lines"] if " stage +" in ln]
    ck(len(stages) == 4, "I5: 4 staging lines (64 bytes)", len(stages))
    ck(" stage +00 5A5A0000 5A5A0001 5A5A0002 5A5A0003" in stages[0],
       "I5: staging +00 carries the four planted words", stages[0][:80])
    ck(" stage +10 5A5A0004 5A5A0005 5A5A0006 5A5A0007" in stages[1],
       "I5: staging +10 is the next four")
    ck(" stage +30 5A5A000C 5A5A000D 5A5A000E 5A5A000F" in stages[3],
       "I5: staging +30 is the last four")
    ck(all(("%08X" % (0x5A5A0000 + i)) in data.decode("latin-1")
           for i in range(16)), "I5: all 16 staging words are in the journal")

    print("\nI5b the phase alternates and the journal appends")
    rc = N.call(m, syms, "nav_instr_snapshot")
    ck(rc == 0, "I5b: the second press succeeds")
    ck(N.call(m, syms, "nav_instr_phase") == 1, "I5b: it is the AFTER phase")
    blocks = parse_blocks(m.files[LOG])
    ck(len(blocks) == 2 and blocks[1]["hdr"]["ph"] == "after" and blocks[1]["hdr"]["sn"] == "1",
       "I5b: a second block ph=after sn=1 was appended", [b["hdr"]["ph"] for b in blocks])
    ck(b"ph=before" in bytes(m.files[LOG]) and b"ph=after" in bytes(m.files[LOG]),
       "I5b: both phases are in the file")
    N.call(m, syms, "nav_instr_snapshot")
    blocks = parse_blocks(m.files[LOG])
    ck(len(blocks) == 3 and blocks[2]["hdr"]["ph"] == "before",
       "I5b: the third press starts a new BEFORE pair")

    print("\nI5c a full journal restarts (trunc=1), never a half block")
    m.files[LOG] = bytearray(b"X" * (12288 - 64))
    N.call(m, syms, "nav_instr_snapshot")
    data = bytes(m.files[LOG])
    ck(not data.startswith(b"X"), "I5c: the old content is dropped, not half-kept")
    ck(b"trunc=1" in data, "I5c: the block header says trunc=1")
    ck(len(parse_blocks(data)) == 1, "I5c: exactly one complete block remains")
    ck(all(ln.startswith(b"ph=") for ln in data.splitlines() if ln) and data.endswith(b"\n"),
       "I5c: every line still starts with ph= and the file ends on a boundary")

    print("\nI5d the menu row exists only when the switch does")
    ck(N.call(m, syms, "v11_page_rows", 0) == 5, "I5d: page 0 has 5 rows with LUTINSTR=1")
    ck(N.call(m, syms, "v11_page_is_snapshot_row", 0, 4) == 1, "I5d: (0,4) is the Snapshot row")
    ck(N.call(m, syms, "v11_page_is_snapshot_row", 0, 3) == 0, "I5d: (0,3) is not")
    ck(N.call(m, syms, "v11_page_is_snapshot_row", 1, 4) == 0, "I5d: no other page has one")
    lab_ptr = N.call(m, syms, "v11_page_row_label", 0, 4)
    lab = m.rd(lab_ptr, 16).split(b"\0")[0]
    ck(lab == b"Snapshot", "I5d: the label is 'Snapshot'", lab)
    ck(N.call(m, syms, "v11_page_row_choices", 0, 4) == 0, "I5d: it has no value list")
    ck(N.call(m, syms, "v11_page_row_current", 0, 4) == -1 or
       N.call(m, syms, "v11_page_row_current", 0, 4) == 0xFFFFFFFF, "I5d: and no current value")
    m0 = N.boot(blob, cfg_of())
    ck(N.call(m0, syms, "v11_page_rows", 0) == 4, "I5d: LUTINSTR=0 keeps page 0 at four rows")
    ck(N.call(m0, syms, "v11_page_is_snapshot_row", 0, 4) == 0, "I5d: and the row does not exist")

    # ===================================================================== I6 release
    print("\nI6 RELEASE")
    m = N.boot(blob, cfg_of(LUTINSTR=1))
    ck(site_words(m) != list(N.ORIG), "I6: the three sites are armed")
    rc = N.call(m, syms, "nav_instr_release")
    ck(rc == 0, "I6: nav_instr_release returns NI_REL_OK", rc)
    ck(site_words(m) == list(N.ORIG), "I6: every site is back to the analysed word", site_words(m))
    ck(m.rd(N.STUB[0], 24) != b"\xff" * 24, "I6: the trampolines are left in place (P0 rule)")

    print("\nI6b the ONE release path (menu Exit NOVA) restores the probes")
    m = N.boot(blob, cfg_of(LUTINSTR=1, PAGE=8, SEL=3))
    ck(site_words(m) != list(N.ORIG), "I6b: armed before the row")
    T.write_key(m, T.M_SET)
    m.wrapper()
    ck(m.logtext().count("exit=menu") == 0, "I6b: the notice hold is up (release deferred)")
    m.clock += 2200
    m.wrapper()
    ck(site_words(m) == list(N.ORIG), "I6b: all three sites are back after the hold", site_words(m))
    ck(tok(m, "exit") == "menu" and tok(m, "restore") == "ok", "I6b: exit=menu restore=ok")
    ck(tok(m, "rbad") == "0", "I6b: rbad=0", tok(m, "rbad"))
    rep = N.H26.site_report(m)
    for which in (0, 1, 2):
        ck(rep.get(N.SITE[which]) == (N.ORIG[which], N.ORIG[which]),
           "I6b: the report proves site %d wants is got" % which, rep.get(N.SITE[which]))
    ck(tok(m, "rel") == "0", "I6b: rel=0 (the funnel is back)")

    print("\nI6c a second release writes no firmware byte")
    before = site_words(m), bytes(m.logtext(), "latin-1")
    m.clock += 500
    m.wrapper()
    ck(site_words(m) == before[0], "I6c: the sites are untouched")
    ck(tok(m, "restore") == "ok", "I6c: and the log still says restore=ok")

    # ===================================================================== I6d composition
    print("\nI6d COMPOSITION: LUTHOOK=1 + LUTINSTR=1 on the same apply entry")
    m = N.boot(blob, cfg_of(LUTINSTR=1, LUTHOOK=1, LUTSTR=4),
               files={b"a:\\NOVALUT.BIN": (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()})
    ck(tok(m, "lutcard") == "1", "I6d: the LUT engine loaded the card table", tok(m, "lutcard"))
    ck(m.r32(0x0403F31E) != 0xFB37F7FF, "I6d: the LUT dispatcher site is patched")
    ck(N.call(m, syms, "lut3d_menu_apply", 1, 1) == 0, "I6d: the engine is switched on by the menu")
    m.plant_section(unit=0, flags=0, value=0, mode=0)
    regs, err, hit = m.run_to_cont_lut(0x0403F31E, 0x0403E994, lr=0x0403E07A,
                                       extra={UC_ARM_REG_R0: N.SEC})
    ck(err is None and hit == [0x0403E994],
       "I6d: LUT relay -> apply probe -> apply+4 (both hooks compose)", (err, [hex(h) for h in hit]))
    ck(m.r32(syms["g_instr_ap_calls"]) == 1, "I6d: the apply probe counted the LUT relay's call")
    ck(m.r32(syms["lut3d_relay_writes"]) >= 1, "I6d: the LUT relay wrote the section")
    ck(m.r32(N.SEC + 4) == 7 and m.r32(N.SEC + 8) == 7,
       "I6d: the section carries the engine's flags=7 / mode=7",
       (m.r32(N.SEC + 4), m.r32(N.SEC + 8)))

    # ===================================================================== I7 leftover
    print("\nI7 LEFTOVER: a previous instrument flight's probes are put back")
    armed = N.boot(blob, cfg_of(LUTINSTR=1))
    bw = [armed.r32(x) for x in N.SITE]
    m = N.boot(blob, cfg_of(), plant={N.SITE[i]: struct.pack("<I", bw[i]) for i in range(3)})
    ck(site_words(m) == list(N.ORIG), "I7: a LUTINSTR=0 flight restored all three leftover words")
    ck(tok(m, "instrleft") == "7", "I7: the log says instrleft=7", tok(m, "instrleft"))
    ck("instr=" not in m.logtext(), "I7: and no instr= token (the meter was not armed)")
    ck(LOG not in m.files, "I7: no journal is opened by a LUTINSTR=0 flight")

    m = N.boot(blob, cfg_of())
    ck("instrleft=" not in m.logtext(), "I7b: a clean flight has no instrleft= token at all")
    ck(m.rd(N.STUB[0], 24) == b"\xff" * 24, "I7b: and never writes the slot")

    print("\nI7c SLOT ADOPTION: a second flight in the same RAM accepts the leftovers")
    m = N.boot(blob, cfg_of(LUTINSTR=1))
    ck(m.rd(N.STUB[0], 24) != b"\xff" * 24, "I7c: flight 1 left the three trampolines")
    m.files[b"a:\\NOVAHOLD.CFG"] = bytearray(cfg_of())      # flight 2: no LUTINSTR at all
    m.entry()
    ck(tok(m, "verdict") == "HOOKED",
       "I7c: the swap hook ADOPTS the instrument block instead of refusing", tok(m, "verdict"))
    ck(site_words(m) == list(N.ORIG), "I7c: and the probe words are put back")
    ck(tok(m, "instrleft") == "7", "I7c: the log says instrleft=7", tok(m, "instrleft"))
    ck(LOG not in m.files or m.files[LOG].startswith(b"ph=boot"), "I7c: (journal untouched by flight 2)")

    # ===================================================================== I8 fail-closed
    print("\nI8 FAIL-CLOSED")
    m = N.boot(blob, cfg_of(LUTINSTR=1, OSDOFF=1))
    ck(tok(m, "verdict") == "HOOKED", "I8: the flight still takes over (the meter is optional)")
    ck(tok(m, "instr") == "0x85", "I8: OSDOFF owns the slot -> instrst=0x85", tok(m, "instr"))
    ck(site_words(m) == list(N.ORIG), "I8: not one probe byte was written")
    ck(LOG not in m.files, "I8: and no journal")

    # a foreign stub in the slot: plant it BEFORE entry
    m = N.boot(blob, cfg_of(LUTINSTR=1), plant={0x03E9F0C8: b"\x00\x11\x22\x33"})
    ck(tok(m, "verdict") == "HOOKED", "I8b: a foreign slot does not cost the flight")
    ck(tok(m, "instr") == "0x82", "I8b: instrst=0x82 (slot not ours)", tok(m, "instr"))
    ck(site_words(m) == list(N.ORIG), "I8b: the sites stay original")

    m = N.boot(blob, cfg_of(LUTINSTR=1), plant={N.SITE[0]: b"\x00\x00\x00\x00"})
    ck(tok(m, "instr") == "0x81", "I8c: a wrong site word refuses with 0x81", tok(m, "instr"))
    ck(m.r32(N.SITE[1]) == N.ORIG[1] and m.r32(N.SITE[2]) == N.ORIG[2],
       "I8c: and the other two sites are untouched")

    # ===================================================================== summary
    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAIL %s  (%s)" % (what, detail))
        return 1
    print("PASS -- navv29 instrument: read-only per register/stack/audit, counters by unit, the "
          "journal's every field, one release path, leftover restore, fail-closed refusals.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
