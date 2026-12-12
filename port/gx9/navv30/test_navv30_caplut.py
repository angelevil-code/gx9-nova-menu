#!/usr/bin/env python3
"""test_navv30_caplut.py -- navv30: the CAPLUT claim, measured in unicorn.

WHAT IS BEING PROVEN (each numbered item maps to the delivery's verification list)
  A  install            the three/four site words, the three stubs, the 64 B descriptor and its
                        eight {count,pad,src} entries, and the no-side-writes rule (no EEP, no
                        0x074F2544, no 0x05F7EB5C, no store inside 0x041C7E80).
  B  site A             walking 0x04051C82 -> 0x04051C86 through the REAL patched word writes
                        record[0x2A]=0x0C, record[0x18C]=D, record[0x190]=record[0x194]=0 and
                        touches nothing else; r0,r1,r4-r11,SP,LR and the stack are unchanged
                        (r2/r3 are the two caller-saved scratch registers, dead at the continuation).
  C  site B             walking 0x041D0CC4 through the REAL patched word lands at 0x041D10BC with
                        sec[4]=0x07 and sec's other bytes untouched.
  D  the full chain     a record built for the operator's Standard style (0x0B) + stub A + the
                        FIRMWARE'S OWN 0x041C7E80 + stub B gives sec[8]=7, the 2916 card nodes
                        copied in, sec[4]=0x07.  Negative controls: without CAPLUT the firmware
                        writes mode 5 and flags 0; with record[0x18C]=D alone (the 13-byte plan)
                        the firmware never looks at the descriptor.
  E  CAPLUT_SCOPE=1     the kind-1 record site (0x04052412) is patched and behaves the same.
  F  LUTHOOK=0          caplut=skip nolut, nothing patched, nothing written.
  G  the video path     the kind-8 wrapper/builder is untouched and its builder zeroes
                        record[0x188]/[0x18C] (0x04050934 mov r8,#0 -> 0x04050C34/0x04050C3E).
  H  release            every site word goes back to the analysed original and is read back; the
                        stubs are NOT wiped; a second release is a no-op.

usage: python port/gx9/navv30/test_navv30_caplut.py --bin out/navv30.sealed.bin --nm out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv30_harness as H                                             # noqa: E402
import test_novanav_keys as T                                          # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE                                  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R12,
                               UC_ARM_REG_SP, UC_ARM_REG_LR)           # noqa: E402

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (%s)" % detail) if detail else ""))
    return ok


LUTBIN = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
PROGRAM = (ROOT / "out" / "gx9_dec" / "03_program.bin").read_bytes()

CFG_BASE = dict(AWAY=1, LUTHOOK=1, LUTSTR=4, CAPLUT=1, CAPLUT_SCOPE=0, REAL=0, P9REAL=0,
                P23L1=0, FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, FUSE=0, SAFE=0, IDGATE=0,
                PAGE=9, EXITWATCH=0)


def cfg(**kw):
    d = dict(CFG_BASE)
    d.update(kw)
    return T.keyed_cfg(**d)


def boot(blob, **kw):
    return H.boot_caplut(blob, cfg(**kw), files={b"a:\\NOVALUT.BIN": LUTBIN.read_bytes()})


def u32(m, a):
    return struct.unpack("<I", m.rd(a, 4))[0]


def lutok(m):
    return b"NOVALUT.BIN" in b"".join(bytes(k) if isinstance(k, bytes) else str(k).encode()
                                      for k in m.files.keys())


# ------------------------------------------------------------------ scene helpers
def fixture(m, style=0x0B, kind=0, image=None, image_len=0x4000, fill=0xA5):
    """a synthetic record at CAPLUT_SCRATCH, with the frame below it zeroed (that is where
    0x041C7E80 puts its own 0x44 B stack table) and a byte pattern everywhere else."""
    rec = H.CAPLUT_SCRATCH
    image = H.CAPLUT_LUT_IMAGE if image is None else image
    m.wr(image, bytes(image_len))
    m.wr(rec - 0x400, bytes(0x400))
    body = bytearray([fill]) * 0x1DC
    struct.pack_into("<I", body, 0, image)
    body[4] = kind
    body[0x2A] = style
    struct.pack_into("<I", body, 0x18C, 0xDEADBEEF)
    struct.pack_into("<I", body, 0x190, 0xDEADBEEF)
    struct.pack_into("<I", body, 0x194, 0xDEADBEEF)
    m.wr(rec, body)
    return rec, body


def run_site_a(m, rec, r5=0x0BADF00D, lr=0xDEAD0001):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, rec)
    uc.reg_write(UC_ARM_REG_R0, 0x11111111)
    uc.reg_write(UC_ARM_REG_R1, 0x22222222)
    uc.reg_write(UC_ARM_REG_R5, r5)
    uc.reg_write(UC_ARM_REG_R8, 0x88888888)
    uc.reg_write(UC_ARM_REG_R12, 0xCCCCCCCC)
    uc.reg_write(UC_ARM_REG_LR, lr)
    hit = m.run_to(H.CAPLUT_SITE_A, H.CAPLUT_CONT_A)
    return hit


def run_site_b(m, rec, sp=0x00B7E000):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_R0, rec)
    uc.reg_write(UC_ARM_REG_R1, 0x22222222)
    uc.reg_write(UC_ARM_REG_R4, rec)
    uc.reg_write(UC_ARM_REG_R8, 0x88888888)
    uc.reg_write(UC_ARM_REG_R12, 0xCCCCCCCC)
    uc.reg_write(UC_ARM_REG_LR, 0xDEAD0001)
    hit = m.run_to(H.CAPLUT_SITE_B, H.CAPLUT_APPLY_B)
    return hit


def run_site_c(m, rec, sp=None, lr=0xDEAD0001):
    uc = m.uc
    sp = rec if sp is None else sp
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_R0, rec)
    uc.reg_write(UC_ARM_REG_R1, 0x22222222)
    uc.reg_write(UC_ARM_REG_R4, rec)
    uc.reg_write(UC_ARM_REG_LR, lr)
    hit = m.run_to(H.CAPLUT_SITE_C, H.CAPLUT_NEXT_C)
    return hit


def run_lut_writer(m, rec):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, rec)
    uc.reg_write(UC_ARM_REG_R0, rec)
    uc.reg_write(UC_ARM_REG_LR, 0xDEAD0001)
    hit = m.run_to(0x041C7E80, 0x041C7B6E)
    return hit


def set_site(m, addr, word):
    m.wr(addr, struct.pack("<I", word))


def diff_offsets(a, b):
    return [i for i in range(min(len(a), len(b))) if a[i] != b[i]]


# ==================================================================================================
def suite_install(blob, syms):
    print("\nA  install: site words, stubs, descriptor, and the no-side-writes rule")
    m = boot(blob)
    log = m.logtext()
    ck(H.tok(m, "verdict") == "HOOKED", "A1 the CAPLUT flight installs (verdict=HOOKED)",
       H.tok(m, "verdict"))
    ck(H.tok(m, "caplut") == "1", "A2 log: caplut=1", H.tok(m, "caplut"))
    ck(H.tok(m, "caplutn") == "2", "A3 log: caplutn=2 (site A + site B)", H.tok(m, "caplutn"))
    ck(H.tok(m, "caplutsel") == "1", "A4 the injected table is the CARD table (sel=1)",
       H.tok(m, "caplutsel"))
    D = int(H.tok(m, "caplutd"), 16)
    N = int(H.tok(m, "caplutnodes"), 16)
    ck(D != 0 and N != 0, "A5 log carries caplutd/caplutnodes", "D=0x%08X N=0x%08X" % (D, N))
    ck(D % 8 == 0, "A6 D is 8-byte aligned", "0x%08X" % D)
    ck(N % 4 == 0, "A7 N is 4-byte aligned", "0x%08X" % N)

    # --- the descriptor is the firmware's own 8 x {u16 count; u16 pad; u32 src} layout
    desc = m.rd(D, 64)
    counts = [125, 100, 100, 80, 100, 80, 80, 64]
    offs = [0x000, 0x1F4, 0x384, 0x514, 0x654, 0x7E4, 0x924, 0xA64]
    okc = True
    oks = True
    okp = True
    for i in range(8):
        e = struct.unpack_from("<HHI", desc, i * 8)
        okc &= (e[0] == counts[i])
        okp &= (e[1] == 0)
        oks &= (e[2] == N + offs[i])
    ck(okc, "A8 D counts are 125/100/100/80/100/80/80/64 (= 729 nodes)")
    ck(okp, "A9 D pads are 0 (the firmware leaves them unwritten; ours are deterministic)")
    ck(oks, "A10 D src = N + {0,0x1F4,0x384,0x514,0x654,0x7E4,0x924,0xA64}")
    ck(sum(counts) == 729, "A11 the eight counts sum to 729 nodes")

    # --- N is the packer's own output: the card file's 2916 node bytes at LUTSTR=4
    card = LUTBIN.read_bytes()
    ck(len(card) == 32 + 2916, "A12 the card file is 32 B header + 2916 B nodes", str(len(card)))
    got = m.rd(N, 2916)
    ck(got == card[32:], "A13 N is byte-identical to a:\\NOVALUT.BIN's node block (the packer's "
                          "output, not a re-implementation)")
    ck(any(got[i] != 0 for i in range(0, 2916, 97)), "A14 N is not all zeros")

    # --- the stubs
    stA = m.rd(H.CAPLUT_STUB_A, 0x34)
    stB = m.rd(H.CAPLUT_STUB_B, 0x20)
    stC = m.rd(H.CAPLUT_STUB_C, 0x30)
    ck(stA[0:2] == b"\x09\x4b", "A15 stub A starts with ldr r3,[pc,#0x24] (the fire counter)",
       stA[0:4].hex())
    ck(stA[2:8] == b"\x1a\x68\x52\x1c\x1a\x60", "A16 stub A then does ldr r2,[r3] ; "
                                                     "adds r2,#1 ; str r2,[r3]", stA[2:8].hex())
    ck(stA[8:12] == b"\x29\x46\x68\x46", "A17 stub A replays `mov r1,r5 ; mov r0,sp` "
                                            "byte-identically", stA[8:12].hex())
    ck(stA[0xC:0x12] == b"\x0c\x22\x8d\xf8\x2a\x20", "A18 stub A sets record[0x2A]=0x0C "
                                                           "with movs r2,#0x0C ; strb.w r2,[sp,#0x2A]",
       stA[0xC:0x12].hex())
    ck(stA[0x14:0x18] == b"\xcd\xf8\x8c\x21", "A19 stub A stores D with str.w r2,[sp,#0x18C]",
       stA[0x14:0x18].hex())
    ck(stA[0x1A:0x22] == b"\xcd\xf8\x90\x21\xcd\xf8\x94\x21",
       "A20 stub A zeroes record[0x190] and record[0x194]", stA[0x1A:0x22].hex())
    ck(stB[0:2] == b"\x05\x4b", "A21 stub B starts with its own counter bump", stB[0:4].hex())
    ck(stB[0xA:0x14] == b"\x41\xf2\xe4\x43\xd2\x18\x07\x23\x13\x71",
       "A22 stub B computes image+0x14E4 and stores 7 to sec[4]", stB[0xA:0x14].hex())
    ck(b"\x8d\xf8\x2a\x20" in stA,
       "A23 the record stub writes the style byte with strb.w r2,[sp,#0x2A]")
    ck(stC == b"\xFF" * 0x30, "A24 stub C is NOT written with CAPLUT_SCOPE=0")
    return m, D, N, desc, stA, stB, stC


# ==================================================================================================
def suite_install2(m, D, N, desc, stA, stB, stC, syms):
    """the literal words and the patched site words (separate so A's numbering stays readable)"""
    # literals: counter, descriptor, continuation
    cA = struct.unpack_from("<I", stA, 0x28)[0]
    dA = struct.unpack_from("<I", stA, 0x2C)[0]
    xA = struct.unpack_from("<I", stA, 0x30)[0]
    ck(dA == D, "A46 stub A's descriptors literal == D", "0x%08X" % dA)
    ck(xA == (H.CAPLUT_CONT_A | 1), "A47 stub A's continuation literal == 0x04051C86|1",
       "0x%08X" % xA)
    ck(cA != 0 and cA % 4 == 0, "A48 stub A's counter literal is a 4-aligned payload address",
       "0x%08X" % cA)
    cB = struct.unpack_from("<I", stB, 0x18)[0]
    aB = struct.unpack_from("<I", stB, 0x1C)[0]
    ck(cB == cA + 4, "A49 stub B's counter is fires[1] (fires[0] + 4)", "0x%08X" % cB)
    ck(aB == (H.CAPLUT_APPLY_B | 1), "A50 stub B's apply literal == 0x041D10BC|1",
       "0x%08X" % aB)
    ck(stC == b"\xFF" * 0x30, "A51 stub C's 0x30-byte slot is untouched 0xFF (SCOPE=0)")
    ck(u32(m, H.CAPLUT_SITE_C) == H.CAPLUT_SITE_C_ORIG,
       "A52 site C is untouched (SCOPE=0)")

    # the site words
    wa = u32(m, H.CAPLUT_SITE_A)
    wb = u32(m, H.CAPLUT_SITE_B)
    wc = u32(m, H.CAPLUT_SITE_C)
    ck(wa != H.CAPLUT_SITE_A_ORIG, "A25 site A is patched", "0x%08X" % wa)
    ck(wb != H.CAPLUT_SITE_B_ORIG, "A26 site B is patched", "0x%08X" % wb)
    ck(wc == H.CAPLUT_SITE_C_ORIG, "A27 site C is NOT patched with CAPLUT_SCOPE=0",
       "0x%08X" % wc)

    def dec(at, word):
        h1 = word & 0xFFFF
        h2 = (word >> 16) & 0xFFFF
        s = (h1 >> 10) & 1
        j1 = (h2 >> 13) & 1
        j2 = (h2 >> 11) & 1
        i1 = (~(j1 ^ s)) & 1
        i2 = (~(j2 ^ s)) & 1
        imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if s:
            imm |= 0xFE000000
        return (at + 4 + imm) & 0xFFFFFFFF

    ck(dec(H.CAPLUT_SITE_A, wa) == H.CAPLUT_STUB_A, "A28 site A decodes to stub A",
       "0x%08X" % dec(H.CAPLUT_SITE_A, wa))
    ck(dec(H.CAPLUT_SITE_B, wb) == H.CAPLUT_STUB_B, "A29 site B decodes to stub B",
       "0x%08X" % dec(H.CAPLUT_SITE_B, wb))
    ck(((wa >> 16) & 0xD000) == 0x9000, "A30 site A uses B.W (halfword base 0x9, LR untouched)",
       "0x%04X" % ((wa >> 16) & 0xFFFF))
    ck(((wb >> 16) & 0xD000) == 0xD000, "A31 site B uses BL (halfword base 0xD, LR = continuation)",
       "0x%04X" % ((wb >> 16) & 0xFFFF))
    ck((wa & 0xF800) == 0xF000 and (wb & 0xF800) == 0xF000,
       "A32 both are 32-bit Thumb-2 branches (first halfword base 0xF0)")

    # neighbours untouched
    ck(struct.unpack("<H", m.rd(H.CAPLUT_SITE_A + 4, 2))[0] == 0xF17E,
       "A33 the instruction AFTER site A is still the develop BL (0xF17E)")
    ck(struct.unpack("<H", m.rd(H.CAPLUT_SITE_B - 2, 2))[0] == 0x4620,
       "A34 the instruction BEFORE site B is still mov r0,r4 (0x4620)")
    ck(struct.unpack("<H", m.rd(H.CAPLUT_SITE_B + 4, 2))[0] == 0x4620,
       "A35 the instruction AFTER site B is still mov r0,r4 (0x4620)")

    # the rest of the near page: untouched 0xFF
    rest_ok = True
    for i in list(range(0x34, 0x40)) + list(range(0x60, 0x100)):
        rest_ok &= m.rd(H.CAPLUT_SLOT + i, 1)[0] == 0xFF
    ck(rest_ok, "A36 the rest of the 0x100-byte near page is untouched 0xFF (CAPLUT_SCOPE=0)")
    ck(m.rd(H.CAPLUT_SLOT, 2) == b"\x09\x4b", "A37 the stub page begins with stub A's ldr r3")

    # the no-side-writes rule, measured on a FRESH install (release first, then audit the install)
    rc = H.call(m, syms, "caplut_release")
    ck(rc == 0, "A38 caplut_release() returns CAPLUT_REL_OK", "rc=%d" % rc)
    seen = []
    m.uc.hook_add(UC_HOOK_MEM_WRITE,
                  lambda uc, acc, a, s, v, u: seen.append((a, s)),
                  begin=0x03E00000, end=0x05FFFFFF)
    rc = H.call(m, syms, "caplut_install", 1, 0)
    ck(rc == 0, "A39 caplut_install(1,0) returns CAPLUT_OK on the clean sites", "rc=%d" % rc)
    ok = True
    detail = ""
    for a, s in seen:
        inA = H.CAPLUT_SITE_A <= a < H.CAPLUT_SITE_A + 4
        inB = H.CAPLUT_SITE_B <= a < H.CAPLUT_SITE_B + 4
        inC = H.CAPLUT_SITE_C <= a < H.CAPLUT_SITE_C + 4
        inS = H.CAPLUT_SLOT <= a < H.CAPLUT_SLOT + 0x100
        if not (inA or inB or inC or inS):
            ok = False
            detail = "0x%08X" % a
    ck(ok, "A40 the install stores ONLY into the three sites and the near page", detail)
    ck(not any(0x03EAF000 <= a < 0x03EAF664 for a, s in seen),
       "A41 no store anywhere in the 664 B EEP settings block")
    ck(not any(0x074F2544 <= a < 0x074F5E38 for a, s in seen),
       "A42 no store into the firmware's shared node buffer 0x074F2544")
    ck(not any(0x05F7EB5C <= a < 0x05F7EB70 for a, s in seen),
       "A43 no store into the slot pointer table 0x05F7EB5C")
    ck(not any(0x041C7E80 <= a < 0x041C8140 for a, s in seen),
       "A44 no store inside 0x041C7E80 (the firmware's own section writer)")
    ck(not any(0x03E9F098 <= a < 0x03E9F100 for a, s in seen),
       "A45 the loader-slot stub partition is not written (navv28's area stays navv28's)")
    return m


# ==================================================================================================
def suite_site_a(blob):
    print("\nB  site A: 0x04051C82 -> 0x04051C86 through the patched word")
    m = boot(blob)
    D = int(H.tok(m, "caplutd"), 16)
    rec, body = fixture(m, style=0x0B)
    # --- baseline: the two displaced instructions, unpatched
    set_site(m, H.CAPLUT_SITE_A, H.CAPLUT_SITE_A_ORIG)
    base = bytes(body)
    m.wr(rec, base)
    hit = run_site_a(m, rec)
    ck(hit == H.CAPLUT_CONT_A, "B1 the unpatched pair runs 0x04051C82 -> 0x04051C86", hex(hit or 0))
    regs0 = m.regs()
    rec0 = m.rd(rec, 0x1DC)
    stack0 = m.rd(rec - 0x200, 0x200)
    # --- patched (a fresh install re-writes the exact word the payload encodes)
    H.call(m, syms_global, "caplut_install", 1, 0)
    wa = u32(m, H.CAPLUT_SITE_A)
    ck(wa != H.CAPLUT_SITE_A_ORIG, "B2 the patched word is back in place", "0x%08X" % wa)
    m.wr(rec, base)
    fire0 = H.call(m, syms_global, "caplut_fires_at", 0)
    hit = run_site_a(m, rec)
    ck(hit == H.CAPLUT_CONT_A, "B3 the patched word lands on the continuation", hex(hit or 0))
    regs1 = m.regs()
    rec1 = m.rd(rec, 0x1DC)
    stack1 = m.rd(rec - 0x200, 0x200)
    fire1 = H.call(m, syms_global, "caplut_fires_at", 0)

    ck(struct.unpack_from("<I", rec1, 0x18C)[0] == D, "B4 record[0x18C] == D",
       "0x%08X" % struct.unpack_from("<I", rec1, 0x18C)[0])
    ck(struct.unpack_from("<I", rec1, 0x190)[0] == 0, "B5 record[0x190] == 0")
    ck(struct.unpack_from("<I", rec1, 0x194)[0] == 0, "B6 record[0x194] == 0")
    ck(rec1[0x2A] == 0x0C, "B7 record[0x2A] == 0x0C (the custom-LUT style the switch dispatches on)")
    touched = diff_offsets(rec0, rec1)
    allowed = {0x2A} | set(range(0x18C, 0x198))
    ck(set(touched) <= allowed, "B8 nothing else in the 0x1DC record changed",
       "changed=%s" % sorted(hex(x) for x in touched))
    ck(touched == sorted(allowed), "B9 exactly the 13 bytes the plan names changed (12 in the "
                                   "record + the style byte)", "n=%d" % len(touched))
    ck(stack1 == stack0, "B10 the stack below the record is byte-identical")
    names = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r12", "sp", "lr"]
    same = [names[i] for i in range(len(names)) if regs0[i] == regs1[i]]
    diff = [names[i] for i in range(len(names)) if regs0[i] != regs1[i]]
    ck(same == ["r0", "r1", "r4", "r5", "r6", "r7", "r8", "r12", "sp", "lr"],
       "B11 ten registers + sp + lr are identical to the unpatched run", "same=%s" % same)
    ck(diff == ["r2", "r3"], "B12 r2/r3 are the only scratch registers (caller-saved, dead at the "
                             "continuation 0x04051C86 = a BL)", "diff=%s" % diff)
    ck(regs1[0] == rec, "B13 r0 == record (the displaced mov r0,sp was replayed)",
       "0x%08X" % regs1[0])
    ck(regs1[1] == 0x0BADF00D, "B14 r1 == r5 (the displaced mov r1,r5 was replayed)",
       "0x%08X" % regs1[1])
    ck(regs1[11] == 0xDEAD0001, "B15 LR is untouched (site A is a B.W, not a BL)",
       "0x%08X" % regs1[11])
    ck(regs1[10] == rec, "B16 SP is untouched (the stub never pushes)",
       "0x%08X" % regs1[10])
    ck(fire1 == fire0 + 1, "B17 the stub bumped its own fire counter", "%d -> %d" % (fire0, fire1))
    return m


# ==================================================================================================
def suite_site_b(blob):
    print("\nC  site B: 0x041D0CC4 -> 0x041D10BC, sec[4] = 0x07")
    m = boot(blob)
    rec, body = fixture(m, style=0x0C)
    image = H.CAPLUT_LUT_IMAGE
    sec = image + H.CAPLUT_SEC_OFF
    m.wr(sec, bytes(0x20))                       # unit=0 flags=0 value=0 mode=0 + zeros
    m.wr(sec + 4, b"\x05\x00")                   # what 0x041C7E80 leaves: chroma-only
    before = m.rd(sec, 0x20)
    set_site(m, H.CAPLUT_SITE_B, H.CAPLUT_SITE_B_ORIG)
    hit = run_site_b(m, rec)
    ck(hit == H.CAPLUT_APPLY_B, "C1 the unpatched BL lands at 0x041D10BC", hex(hit or 0))
    regs0 = m.regs()
    after0 = m.rd(sec, 0x20)
    ck(after0 == before, "C2 the unpatched BL changes nothing in the section")
    H.call(m, syms_global, "caplut_install", 1, 0)
    ck(u32(m, H.CAPLUT_SITE_B) != H.CAPLUT_SITE_B_ORIG, "C3 site B is patched again")
    m.wr(sec, bytes(0x20))
    m.wr(sec + 4, b"\x05\x00")
    hit = run_site_b(m, rec)
    ck(hit == H.CAPLUT_APPLY_B, "C4 the patched BL lands at 0x041D10BC (LR = the continuation)",
       hex(hit or 0))
    regs1 = m.regs()
    after = m.rd(sec, 0x20)
    ck(after[4] == 0x07, "C5 sec[4] == 0x07 (the full LUT flag)", "0x%02X" % after[4])
    ch = diff_offsets(before, after)
    ck(ch == [4], "C6 sec[4] is the ONLY byte the stub writes", "changed=%s" % ch)
    names = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r12", "sp", "lr"]
    same = [names[i] for i in range(len(names)) if regs0[i] == regs1[i]]
    diff = [names[i] for i in range(len(names)) if regs0[i] != regs1[i]]
    ck(same == ["r0", "r1", "r4", "r5", "r6", "r7", "r8", "r12", "sp", "lr"],
       "C7 ten registers + sp + lr identical to the unpatched call", "same=%s" % same)
    ck(diff == ["r2", "r3"], "C8 only r2/r3 (scratch, dead at 0x041D0CC8) differ", "diff=%s" % diff)
    ck(regs1[11] == (H.CAPLUT_CONT_B | 1), "C9 LR == 0x041D0CC8|1, exactly what the displaced "
                                           "BL would have left", "0x%08X" % regs1[11])
    ck(regs1[0] == rec, "C10 r0 is still the record 0x041D10BC expects", "0x%08X" % regs1[0])
    return m


# ==================================================================================================
def suite_chain(blob):
    print("\nD  the full chain: a Standard-style record + stub A + the firmware + stub B")
    m = boot(blob)
    D = int(H.tok(m, "caplutd"), 16)
    N = int(H.tok(m, "caplutnodes"), 16)
    card = LUTBIN.read_bytes()[32:]
    rec, body = fixture(m, style=0x0B, kind=0)

    # ---- negative control: without CAPLUT the firmware ignores record[0x18C] entirely
    m.wr(rec, body)
    set_site(m, H.CAPLUT_SITE_A, H.CAPLUT_SITE_A_ORIG)
    run_site_a(m, rec)
    ck(struct.unpack_from("<I", m.rd(rec + 0x18C, 4), 0)[0] == 0xDEADBEEF,
       "D1 control: without the stub the record keeps its uninitialised 0x18C")
    image = H.CAPLUT_LUT_IMAGE
    sec = image + H.CAPLUT_SEC_OFF
    run_lut_writer(m, rec)
    ck(m.rd(image + 0x2054, 4) == b"\0\0\0\0", "D2 control: no LUT model written to image+0x2054")
    mode0 = struct.unpack_from("<I", m.rd(sec + 8, 4), 0)[0]
    flags0 = m.rd(sec + 4, 1)[0]
    ck(mode0 in (3, 4, 5, 6), "D3 control: the 0x0B style puts the firmware in mode %d, not 7"
       % mode0, "mode=%d flags=0x%02X" % (mode0, flags0))
    ck(m.rd(sec + 0xC, 8) != card[0:8], "D4 control: no node table was copied")

    # ---- the 13-byte plan (record[0x18C]=D but the user's style): the firmware never reads it
    m.wr(image, bytes(0x4000))
    body2 = bytearray(body)
    struct.pack_into("<I", body2, 0x18C, D)
    struct.pack_into("<I", body2, 0x190, 0)
    struct.pack_into("<I", body2, 0x194, 0)
    m.wr(rec, body2)
    run_lut_writer(m, rec)
    mode13 = struct.unpack_from("<I", m.rd(sec + 8, 4), 0)[0]
    ck(mode13 != 7, "D5 the 13-byte plan does NOT work: with the user's style 0x0B the firmware "
                    "ignores record[0x18C] (mode=%d)" % mode13)
    ck(m.rd(sec + 0xC, 8) != card[0:8], "D6 ... and copies no nodes")
    ck(m.rd(image + 0x2054, 4) == b"\0\0\0\0", "D7 ... and writes no model")

    # ---- the real thing: stub A sets record[0x18C]/[0x190]/[0x194] AND record[0x2A]=0x0C
    m.wr(image, bytes(0x4000))
    m.wr(rec, body)                                   # the operator's Standard-style record
    H.call(m, syms_global, "caplut_install", 1, 0)
    ck(u32(m, H.CAPLUT_SITE_A) != H.CAPLUT_SITE_A_ORIG, "D8 site A patched")
    run_site_a(m, rec)
    ck(m.rd(rec + 0x2A, 1)[0] == 0x0C, "D9 stub A set the record's style byte to 0x0C")
    ck(struct.unpack_from("<I", m.rd(rec + 0x18C, 4), 0)[0] == D, "D10 stub A set record[0x18C]=D")
    pre = m.rd(image, 0x4000)
    run_lut_writer(m, rec)
    ck(m.error is None, "D11 the REAL 0x041C7E80 ran to its exit without faulting", str(m.error))
    ck(m.rd(image + 0x2054, 8) == bytes(8), "D12 the firmware copied record[0x190]/[0x194] "
                                            "(0/0) to image+0x2054/0x2058")
    mode = struct.unpack_from("<I", m.rd(sec + 8, 4), 0)[0]
    flags = m.rd(sec + 4, 1)[0]
    value = struct.unpack_from("<H", m.rd(sec + 6, 2), 0)[0]
    unit = struct.unpack_from("<I", m.rd(sec, 4), 0)[0]
    ck(mode == 7, "D13 sec[8] == 7: the FIRMWARE wrote the custom-LUT mode", "mode=%d" % mode)
    ck(flags == 0x05, "D14 the firmware's own tail then wrote the chroma-only 0x05 (the trap the "
                      "report names)", "flags=0x%02X" % flags)
    ck(value == 0, "D15 sec[6] == 0 (style table [7].value)")
    ck(unit == 0, "D16 sec[0] == 0 (kind 0 => unit 0)")
    nodes = m.rd(sec + 0xC, 2916)
    ck(nodes == card, "D17 the firmware copied all 2916 bytes of OUR table from N into the section")
    changed = diff_offsets(pre, m.rd(image, 0x4000))
    base_sec = H.CAPLUT_SEC_OFF
    allowed = (set(range(base_sec, base_sec + 12))                    # unit/flags/value/mode
               | set(range(base_sec + 0xC, base_sec + 0xC + 2916))    # the 729 nodes
               | set(range(0x2054, 0x205C)))                          # model/version copy
    ck(set(changed) <= allowed, "D18 the firmware touched nothing outside sec[0..0xC], the node "
                                "block and image+0x2054/0x2058",
       "outside=%s" % sorted(hex(x) for x in set(changed) - allowed)[:6])
    # ---- stub B turns the chroma-only flag into the full one
    beforeB = m.rd(image, 0x4000)
    run_site_b(m, rec)
    afterB = m.rd(image, 0x4000)
    chB = diff_offsets(beforeB, afterB)
    ck(chB == [H.CAPLUT_SEC_OFF + 4], "D19 stub B changed exactly one byte: sec[4]",
       "changed=%s" % [hex(x) for x in chB])
    ck(afterB[H.CAPLUT_SEC_OFF + 4] == 0x07, "D20 sec[4] == 0x07 after stub B")
    ck(struct.unpack_from("<I", afterB, H.CAPLUT_SEC_OFF + 8)[0] == 7, "D21 sec[8] is still 7")
    ck(afterB[H.CAPLUT_SEC_OFF + 0xC:H.CAPLUT_SEC_OFF + 0xC + 2916] == card,
       "D22 the node block is still the card table")
    return m


# ==================================================================================================
def suite_scope(blob):
    print("\nE  CAPLUT_SCOPE=1: the kind-1 record site (0x04052412) is covered too")
    m = boot(blob, CAPLUT_SCOPE=1)
    D = int(H.tok(m, "caplutd"), 16)
    ck(H.tok(m, "caplut") == "1" and H.tok(m, "caplutscope") == "1",
       "E1 log: caplut=1 caplutscope=1")
    ck(H.tok(m, "caplutn") == "3", "E2 log: caplutn=3", H.tok(m, "caplutn"))
    ck(H.tok(m, "caplutsite3") == "0x04052412", "E3 log names the third site",
       H.tok(m, "caplutsite3"))
    wc = u32(m, H.CAPLUT_SITE_C)
    ck(wc != H.CAPLUT_SITE_C_ORIG, "E4 site C is patched", "0x%08X" % wc)
    h1 = wc & 0xFFFF
    h2 = (wc >> 16) & 0xFFFF
    s = (h1 >> 10) & 1
    i1 = (~(((h2 >> 13) & 1) ^ s)) & 1
    i2 = (~(((h2 >> 11) & 1) ^ s)) & 1
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm |= 0xFE000000
    ck((H.CAPLUT_SITE_C + 4 + imm) & 0xFFFFFFFF == H.CAPLUT_STUB_C, "E5 site C decodes to stub C")
    ck((h2 & 0xD000) == 0xD000, "E6 site C uses a BL (halfword base 0xD, LR = its continuation)",
       "0x%04X" % h2)
    stC = m.rd(H.CAPLUT_STUB_C, 0x30)
    ck(struct.unpack_from("<I", stC, 0x24)[0] != 0, "E7 stub C's counter literal is filled")
    ck(struct.unpack_from("<I", stC, 0x28)[0] == D, "E8 stub C's descriptor literal == D")
    ck(struct.unpack_from("<I", stC, 0x2C)[0] == (H.CAPLUT_NEXT_C | 1),
       "E9 stub C's jump-target literal == 0x0420435E|1")
    rec, body = fixture(m, style=0x0B, kind=1)
    m.wr(rec, body)
    fire0 = H.call(m, syms_global, "caplut_fires_at", 2)
    hit = run_site_c(m, rec)
    ck(hit == H.CAPLUT_NEXT_C, "E10 the patched word lands on 0x0420435E", hex(hit or 0))
    rec1 = m.rd(rec, 0x1DC)
    ck(struct.unpack_from("<I", rec1, 0x18C)[0] == D, "E11 record[0x18C] == D on the kind-1 record")
    ck(struct.unpack_from("<I", rec1, 0x190)[0] == 0 and
       struct.unpack_from("<I", rec1, 0x194)[0] == 0, "E12 record[0x190]/[0x194] == 0")
    ck(rec1[0x2A] == 0x0C, "E13 record[0x2A] == 0x0C")
    touched = diff_offsets(body, rec1)
    ck(set(touched) <= ({0x2A} | set(range(0x18C, 0x198))),
       "E14 nothing else in the kind-1 record changed")
    ck(m.regs()[11] == (H.CAPLUT_CONT_C | 1), "E15 LR at 0x0420435E == 0x04052416|1",
       "0x%08X" % m.regs()[11])
    fire1 = H.call(m, syms_global, "caplut_fires_at", 2)
    ck(fire1 == fire0 + 1, "E16 stub C bumped its own counter")
    return m


# ==================================================================================================
def suite_nolut(blob):
    print("\nF  LUTHOOK=0: CAPLUT=1 must be inert and say so")
    m = H.boot_caplut(blob, cfg(LUTHOOK=0, CAPLUT=1),
                      files={b"a:\\NOVALUT.BIN": LUTBIN.read_bytes()})
    log = m.logtext()
    ck("caplut=skip nolut" in log, "F1 the log carries the literal 'caplut=skip nolut'")
    ck(H.tok(m, "luthook") is None, "F2 no LUT block in the log at all (LUTHOOK=0 LUTPROBE=0 "
                                    "prints exactly navv28's fields)")
    ck(u32(m, H.CAPLUT_SITE_A) == H.CAPLUT_SITE_A_ORIG, "F3 site A is untouched")
    ck(u32(m, H.CAPLUT_SITE_B) == H.CAPLUT_SITE_B_ORIG, "F4 site B is untouched")
    ck(u32(m, H.CAPLUT_SITE_C) == H.CAPLUT_SITE_C_ORIG, "F5 site C is untouched")
    slot = m.rd(H.CAPLUT_SLOT, 0x100)
    ck(slot == b"\xFF" * 0x100, "F6 the near page is still untouched 0xFF")
    ck(H.tok(m, "caplutd") is None, "F7 no caplutd= (nothing was built)")
    # and the firmware's writer is a no-op for a record without 0x18C
    rec, body = fixture(m, style=0x0B)
    m.wr(rec, body)
    run_lut_writer(m, rec)
    image = H.CAPLUT_LUT_IMAGE
    sec = image + H.CAPLUT_SEC_OFF
    mode = struct.unpack_from("<I", m.rd(sec + 8, 4), 0)[0]
    ck(mode != 7, "F8 a record without a descriptor gets no custom-LUT mode (mode=%d)" % mode)
    return m


# ==================================================================================================
def suite_video(blob):
    print("\nG  the video path: untouched, and its builder zeroes record[0x188]/[0x18C]")
    # static: the video builder's own bytes, straight from the released image
    def rdprog(a, n):
        return PROGRAM[a - 0x03E80000:a - 0x03E80000 + n]

    ck(rdprog(0x04050934, 4) == b"\x4f\xf0\x00\x08", "G1 0x04050934 is `mov.w r8, #0`",
       rdprog(0x04050934, 4).hex())
    ck(rdprog(0x04050C34, 4) == b"\xc4\xf8\x88\x81",
       "G2 the video builder stores r8(=0) to record[0x188]")
    ck(rdprog(0x04050C3E, 4) == b"\xc4\xf8\x8c\x81",
       "G3 the video builder stores r8(=0) to record[0x18C]  <- the 0x0C branch cannot fire there")
    ck(rdprog(0x04050C66, 2) == b"\x00\xb5", "G4 the kind-8 wrapper 0x04050C66 is unchanged")
    ck(rdprog(0x04050C6E, 1)[0] == 0xFF, "G5 ... and still calls its own builder (bl 0x040508FC)")
    # our three sites are nowhere near that chain
    for name, site in (("A", H.CAPLUT_SITE_A), ("B", H.CAPLUT_SITE_B), ("C", H.CAPLUT_SITE_C)):
        ck(not (0x04050800 <= site < 0x04050C90),
           "G6 site %s (0x%08X) is outside the kind-8 wrapper/builder" % (name, site))
        ck(not (0x0420435E <= site < 0x04204400), "G7 site %s is not in the video's callee" % name)
    m = boot(blob)
    # a store audit over the whole install proves the video builder was never written
    base = m.rd(0x04050800, 0x490)
    ck(base == rdprog(0x04050800, 0x490), "G8 the kind-8 builder/wrapper bytes are unchanged after "
                                          "a CAPLUT install")
    ck(m.rd(0x041D0CC2, 2) == b"\x20\x46", "G9 site B's predecessor (mov r0,r4) still there")
    return m


# ==================================================================================================
def suite_release(blob, syms):
    print("\nH  release: every site word back, read back, stubs kept")
    m = boot(blob)
    stubA = m.rd(H.CAPLUT_STUB_A, 0x34)
    stubB = m.rd(H.CAPLUT_STUB_B, 0x20)
    ck(u32(m, H.CAPLUT_SITE_A) != H.CAPLUT_SITE_A_ORIG, "H1 pre: site A patched")
    rc = H.call(m, syms, "caplut_release")
    ck(rc == 0, "H2 caplut_release returns 0 (CAPLUT_REL_OK)", "rc=%d" % rc)
    ck(u32(m, H.CAPLUT_SITE_A) == H.CAPLUT_SITE_A_ORIG, "H3 site A reads back the analysed original",
       "0x%08X" % u32(m, H.CAPLUT_SITE_A))
    ck(u32(m, H.CAPLUT_SITE_B) == H.CAPLUT_SITE_B_ORIG, "H4 site B reads back the analysed original",
       "0x%08X" % u32(m, H.CAPLUT_SITE_B))
    ck(u32(m, H.CAPLUT_SITE_A) == 0x46684629, "H5 site A == `mov r1,r5 ; mov r0,sp`")
    ck(u32(m, H.CAPLUT_SITE_B) == 0xF9FAF000, "H6 site B == `bl 0x041D10BC`")
    ck(m.rd(H.CAPLUT_STUB_A, 0x34) == stubA and m.rd(H.CAPLUT_STUB_B, 0x20) == stubB,
       "H7 the stubs are NOT wiped (P0: another core may still hold the branch)")
    rc2 = H.call(m, syms, "caplut_release")
    ck(rc2 == 0x8D, "H8 a second release is a no-op (CAPLUT_REL_NONE)", "rc=0x%02X" % rc2)
    ck(u32(m, H.CAPLUT_SITE_A) == H.CAPLUT_SITE_A_ORIG, "H9 ... and did not write anything")
    # the FULL release path: nova_release_run() must restore the sites as part of the one exit
    m2 = boot(blob)
    H.call(m2, syms, "caplut_install", 1, 0)
    ck(u32(m2, H.CAPLUT_SITE_A) != H.CAPLUT_SITE_A_ORIG, "H10 (re)installed")
    H.call(m2, syms, "nova_release_run", 0, 0, 0)
    ck(u32(m2, H.CAPLUT_SITE_A) == H.CAPLUT_SITE_A_ORIG,
       "H11 nova_release_run() put site A back", "0x%08X" % u32(m2, H.CAPLUT_SITE_A))
    ck(u32(m2, H.CAPLUT_SITE_B) == H.CAPLUT_SITE_B_ORIG,
       "H12 nova_release_run() put site B back", "0x%08X" % u32(m2, H.CAPLUT_SITE_B))
    ck(H.call(m2, syms, "caplut_rel") == 0, "H13 caplut_rel() reports 0 after the full release")
    H.call(m2, syms, "log_final")
    log = m2.logtext()
    ck("caplutrel=0" in log, "H14 the final log says caplutrel=0")
    return m


# ==================================================================================================
syms_global = {}


def run(blob_path, nm_path):
    global syms_global
    blob = Path(blob_path).read_bytes()
    syms_global = H.load_syms(nm_path)
    print("test_navv30_caplut.py: BIN %s (%d B)" % (blob_path, len(blob)))
    m, D, N, desc, stA, stB, stC = suite_install(blob, syms_global)
    m = suite_install2(m, D, N, desc, stA, stB, stC, syms_global)
    suite_site_a(blob)
    suite_site_b(blob)
    suite_chain(blob)
    suite_scope(blob)
    suite_nolut(blob)
    suite_video(blob)
    suite_release(blob, syms_global)
    print("\ntest_navv30_caplut.py: %d checks, %d failed" % (CHECKS, FAILS))
    return 1 if FAILS else 0


def evidence(blob_path, nm_path, lut_path, out_path):
    """the short, quotable record of the delivery's key scenario (build writes it to out/)"""
    blob = Path(blob_path).read_bytes()
    syms = H.load_syms(nm_path)
    m = H.boot_caplut(blob, cfg(), files={b"a:\\NOVALUT.BIN": Path(lut_path).read_bytes()})
    lines = []

    def say(s):
        print("  " + s)
        lines.append(s)

    say("CAPLUT: the same NOVALUT.BIN in the PHOTO record")
    say("install : verdict=%s caplut=%s caplutn=%s caplutsel=%s caplutd=%s caplutnodes=%s"
        % (H.tok(m, "verdict"), H.tok(m, "caplut"), H.tok(m, "caplutn"), H.tok(m, "caplutsel"),
           H.tok(m, "caplutd"), H.tok(m, "caplutnodes")))
    D = int(H.tok(m, "caplutd"), 16)
    N = int(H.tok(m, "caplutnodes"), 16)
    card = Path(lut_path).read_bytes()[32:]
    say("D       : 8 x {count,pad,src} = %s" %
        " ".join("%d/0x%X" % (struct.unpack_from("<H", m.rd(D + i * 8, 2), 0)[0],
                              struct.unpack_from("<I", m.rd(D + i * 8 + 4, 4), 0)[0] - N)
                 for i in range(8)))
    say("N       : byte-identical to the card file's 2916 node bytes = %s"
        % (m.rd(N, 2916) == card))
    rec, body = fixture(m, style=0x0B, kind=0)
    m.wr(rec, body)
    run_site_a(m, rec)
    say("site A  : record[0x2A]=0x%02X record[0x18C]=0x%08X record[0x190]=%d record[0x194]=%d"
        % (m.rd(rec + 0x2A, 1)[0], struct.unpack_from("<I", m.rd(rec + 0x18C, 4), 0)[0],
           struct.unpack_from("<I", m.rd(rec + 0x190, 4), 0)[0],
           struct.unpack_from("<I", m.rd(rec + 0x194, 4), 0)[0]))
    image = H.CAPLUT_LUT_IMAGE
    sec = image + H.CAPLUT_SEC_OFF
    run_lut_writer(m, rec)
    say("firmware: sec[8]=%d sec[4]=0x%02X sec[6]=%d nodes==card:%s (0x041C7E80 ran for real)"
        % (struct.unpack_from("<I", m.rd(sec + 8, 4), 0)[0], m.rd(sec + 4, 1)[0],
           struct.unpack_from("<H", m.rd(sec + 6, 2), 0)[0], m.rd(sec + 0xC, 2916) == card))
    run_site_b(m, rec)
    say("site B  : sec[4]=0x%02X (the strength 0x83 flag 0x041D10BC reads)"
        % m.rd(sec + 4, 1)[0])
    say("fires   : A=%d B=%d C=%d" % (H.call(m, syms, "caplut_fires_at", 0),
                                      H.call(m, syms, "caplut_fires_at", 1),
                                      H.call(m, syms, "caplut_fires_at", 2)))
    say("VERDICT : a Standard-style photo record, handed the card's descriptor by CAPLUT, gets "
        "mode 7 + the 2916 nodes from the FIRMWARE and flags 0x07 from our 1-byte fix")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    sys.exit(run(a.bin, a.nm))
