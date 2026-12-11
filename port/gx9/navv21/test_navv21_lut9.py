#!/usr/bin/env python3
"""test_navv21_lut9.py -- navv21: does the strength maths equal upstream NOVA's lutc.c, byte for byte?

WHAT IS COMPARED
  repo/developer/src/lutc.c (upstream NOVA, untouched, 69 lines) is compiled for armv7a-none-eabi
  with its public symbols renamed (-Dlut9_sample=nova_lut9_sample, ...).  port/gx9/navv21/lut9.c is
  compiled for the same target (-DLUT9_HOST only changes the typedef).  Both run in ONE unicorn
  instance on the SAME inputs, and the results are compared:

     lut9_strength   5 rungs x 6 tables + 8 fuzz batches          (the menu's actual arithmetic)
     lut9_sample     729 node centres + 300 boundary probes        (the trilinear sampler)
     lut9_compose    4 table pairs                                 (base+LUT composition)
     lut9_blend      8 (base,src,s) triples                        (the general blend)
     lut9_identity   1                                             (the 0% anchor)
     lut9_luma_q4    256 neutral inputs                            (the tone probe)
     lut9_apply_ycc  80 pixel probes                               (the preview path)

  Plus the three properties the menu RELIES on, which are not upstream claims but ours:
     0%   == the identity table, byte for byte            (so "strength 0" == "no LUT")
     100% == the card table, byte for byte                (so navv21@100% writes navv20's bytes)
     50%  == round-half-up midpoint of identity and card, strictly inside on every component that
            differs by >= 2 -- a verifiable middle state, not just "some third table"
  and one structural identity:
     pack(lut9_strength(card, s)) == component-wise blend of pack(identity) and pack(card)
     i.e. the packer is a permutation, so mixing before packing == mixing the packed words.  This
     is what lets navv21 keep navv20's pack/section layout untouched.

usage: python port/gx9/navv21/test_navv21_lut9.py
exit 0 = every assertion passed.
"""
from __future__ import annotations

import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR  # noqa: E402

LLVM = ROOT / "tools" / "llvm" / "bin"
CLANG = LLVM / "clang.exe"
LDLLD = LLVM / "ld.lld.exe"
NM = LLVM / "llvm-nm.exe"
OBJCOPY = LLVM / "llvm-objcopy.exe"
NOVA_SRC = ROOT / "repo" / "developer" / "src"
LUTC_SHA = "177785fcc0acb1ac79c051e22665e7d1d997b1600e1a690bdf97ea216f5082e5"
API = ["lut9_sample", "lut9_compose", "lut9_strength", "lut9_blend", "lut9_identity",
       "lut9_luma_q4", "lut9_apply_ycc"]

PASSES = []
FAILS = []


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")


def sh(cmd):
    r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       cwd=str(HERE))
    if r.returncode != 0:
        raise SystemExit("command failed: %s\n%s" % (" ".join(map(str, cmd)),
                                                     r.stdout.decode("utf-8", "replace")))
    return r.stdout.decode("utf-8", "replace")


def build(obj_sources, name, ldscript):
    out = HERE / "out" / "host"
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for i, (src, extra) in enumerate(obj_sources):
        o = out / f"{name}{i}.o"
        sh([CLANG, "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", "-O1",
            "-ffreestanding", "-nostdlib", "-fno-inline", "-fno-builtin", *extra,
            "-c", src, "-o", o])
        objs.append(o)
    script = out / f"{name}.ld"
    script.write_text(ldscript)
    elf = out / f"{name}.elf"
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / f"{name}.bin"
    sh([OBJCOPY, "-O", "binary", elf, raw])
    nm = sh([NM, elf])
    syms = {}
    for line in nm.splitlines():
        m = re.match(r"^([0-9a-f]{8})\s+[TtRrDdBb]\s+(\S+)$", line.strip())
        if m:
            syms[m.group(2)] = int(m.group(1), 16)
    return raw.read_bytes(), syms


SCRIPT = """
SECTIONS {
  . = 0x00010000;
  .text : { *(.text*) }
  . = 0x00020000;
  .rodata : { *(.rodata*) }
  . = 0x00030000;
  .data : { *(.data*) }
  . = 0x00050000;
  .bss : { *(.bss*) *(COMMON) }
}
"""

A = 0x30000000          # table A (2187 B)
B = 0x30001000          # table B
O = 0x30002000          # 2187 B output
OUT3 = 0x30004000       # int[3] / u32[3] scratch
PK = 0x30005000         # 2916 B packed output
SPTOP = 0x200F0000      # stack top (0x20000000 block is mapped)


class Target:
    def __init__(self, raw: bytes, syms: dict):
        self.syms = syms
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(0x00010000, 0x00060000)
        self.uc.mem_map(0x20000000, 0x00100000)
        self.uc.mem_map(0x30000000, 0x00100000)
        self.uc.mem_write(0x00010000, raw)
        self.stop = 0x00060000

    def call(self, name, args):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, SPTOP)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=4_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def call5(self, name, a0, a1, a2, a3, ptrs):
        """arguments 5.. are passed on the stack (AAPCS): `ptrs` are those words"""
        uc = self.uc
        uc.mem_write(SPTOP, struct.pack("<%dI" % len(ptrs), *ptrs))
        uc.reg_write(UC_ARM_REG_SP, SPTOP)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate((a0, a1, a2, a3)):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=4_000_000)

    def ta(self, addr, data):
        self.uc.mem_write(addr, data)

    def rb(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))


# ------------------------------------------------------------------ tables
def gen_identity():
    out = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = min(8 * i, 63)
                out[at + 1] = min(8 * j, 63)
                out[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(out)


def gen_lcg(seed=0x12345678, n=729 * 3, mod=64):
    s = seed
    out = bytearray()
    for _ in range(n):
        s = (s * 1664525 + 1013904223) & 0xFFFFFFFF
        out.append((s >> 16) % mod)
    return bytes(out)


def gen_card(seed=0xC0FFEE11):
    """a plausible card LUT: strong, smooth-looking deviations from identity on every axis"""
    out = bytearray(729 * 3)
    at = 0
    s = seed
    for i in range(9):
        for j in range(9):
            for k in range(9):
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 20) & 0x1F                     # 0..31
                out[at + 0] = max(0, min(63, 8 * i + (d - 16)))
                out[at + 1] = max(0, min(63, 8 * j - (d - 16)))
                out[at + 2] = max(0, min(63, 8 * k + ((d * 3) % 9) - 4))
                at += 3
    return bytes(out)


def gen_inv_table():
    """node (iy,ib,ir) -> (63-8*iy, ...): a table that moves every component"""
    out = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = max(0, min(63, 63 - 8 * i))
                out[at + 1] = max(0, min(63, 63 - 8 * j))
                out[at + 2] = max(0, min(63, 63 - 8 * k))
                at += 3
    return bytes(out)


def c_div(a, b):
    """C99 integer division (truncation toward zero)"""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def model_strength(src, s):
    """an INDEPENDENT re-implementation of lutc.c:53-61 in Python, written from the upstream text so
    a C-side typo cannot hide behind shared code."""
    s = max(0, min(100, s))
    out = bytearray(729 * 3)
    at = 0
    for iy in range(9):
        for ib in range(9):
            for ir in range(9):
                ident = (min(iy * 8, 63), min(ib * 8, 63), min(ir * 8, 63))
                for c in range(3):
                    t = ident[c]
                    v = t * 100 + (src[at + c] - t) * s
                    v = c_div(v + (50 if v >= 0 else -50), 100)
                    out[at + c] = max(0, min(63, v))
                at += 3
    return bytes(out)


def first_diff(a, b):
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return i
    return -1


def rung_pct(rung):
    """lut9.h's lut9_strength_s(), mirrored (a static inline has no symbol to call)"""
    if rung >= 5:
        rung = 4
    return rung * 25


def main():
    sha = hashlib.sha256((NOVA_SRC / "lutc.c").read_bytes()).hexdigest()
    ck(sha == LUTC_SHA, "the file being compared is the analysed upstream lutc.c (sha256 pinned)",
       f"{sha} != {LUTC_SHA}")

    nova_raw, nova_syms = build(
        [(NOVA_SRC / "lutc.c", [f"-D{f}=nova_{f}" for f in API] + ["-I", str(NOVA_SRC)])],
        "lutc_nova", SCRIPT)
    mine_raw, mine_syms = build([(HERE / "lut9.c", ["-DLUT9_HOST"]),
                                 (HERE.parent / "navv19" / "lut3d_lite.c", ["-DLUT3D_HOST"])],
                                "lut9_navv21", SCRIPT)
    n = Target(nova_raw, nova_syms)          # upstream
    m = Target(mine_raw, mine_syms)          # navv21

    ck(all(f"nova_{f}" in nova_syms for f in API),
       "upstream lutc.c exports all 7 renamed entry points (nothing optimised away)")
    ck(all(f in mine_syms for f in API), "navv21 lut9.c exports the same 7 entry points")

    def both(name, args, nbytes):
        m.uc.mem_write(O, b"\xAA" * nbytes)
        n.uc.mem_write(O, b"\x55" * nbytes)
        m.call(name, args)
        n.call(f"nova_{name}", args)
        return m.rb(O, nbytes), n.rb(O, nbytes)

    tables = [("identity", gen_identity()), ("card", gen_card()),
              ("inverted ramp", gen_inv_table()), ("gradient", gen_lcg(0x5A5A5A5A)),
              ("flat 32", b"\x20" * (729 * 3)), ("all 63", b"\x3f" * (729 * 3))]
    tmap = dict(tables)

    # ---------------------------------------------------------- identity anchor
    m.call("lut9_identity", [O])
    a_mine = m.rb(O, 2187)
    n.call("nova_lut9_identity", [O])
    a_nova = n.rb(O, 2187)
    id_ref = gen_identity()
    ck(a_mine == a_nova, "lut9_identity == upstream lut9_identity (2187 B)")
    ck(a_mine == id_ref, "lut9_identity == the Python identity table (node n -> 8n)")
    ck(a_nova == id_ref, "upstream identity also == the Python identity table (no vacuous compare)")

    # ---------------------------------------------------------- strength: 5 rungs x 6 tables
    per = {}
    for tname, tab in tables:
        rows = []
        for rung in range(5):
            s = rung_pct(rung)
            m.ta(A, tab)
            n.ta(A, tab)
            a, b = both("lut9_strength", [A, O, s], 2187)
            rows.append((s, a, b))
            d = first_diff(a, b)
            ck(a == b, f"lut9_strength({tname}, s={s}) == upstream, 2187 B",
               "" if d < 0 else f"first diff at byte {d}")
        per[tname] = rows

    for tname in ("card", "inverted ramp", "gradient"):
        tab = tmap[tname]
        rows = per[tname]
        ck(rows[0][1] == id_ref, f"{tname}: strength 0 == identity table byte for byte ('no LUT')")
        ck(rows[4][1] == tab, f"{tname}: strength 100 == the source table byte for byte")
        ck(rows[0][2] == id_ref, f"{tname}: upstream strength 0 also == identity")
        ck(rows[4][2] == tab, f"{tname}: upstream strength 100 also == source")

    for tname, tab in tables:
        for s, a, _b in per[tname]:
            want = model_strength(tab, s)
            d = first_diff(a, want)
            ck(a == want, f"model {tname} s={s}: C == independent Python model of lutc.c:53-61",
               "" if d < 0 else f"first diff at byte {d}")

    # ---------------------------------------------------------- the 50% middle state
    card = tmap["card"]
    r25, mid, r75 = per["card"][1][1], per["card"][2][1], per["card"][3][1]
    differ = 0
    interior = 0
    midpoint_ok = True
    monotone_ok = True
    worst = None
    for i in range(729 * 3):
        t, v, mm = id_ref[i], card[i], mid[i]
        if t == v:
            if mm != t:
                midpoint_ok = False
                worst = (i, t, v, mm)
            continue
        differ += 1
        if mm != (t + v + 1) // 2:
            midpoint_ok = False
            worst = (i, t, v, mm)
        if not (min(t, v) <= mm <= max(t, v)):
            monotone_ok = False
            worst = (i, t, v, mm)
        if abs(t - v) >= 2 and mm != t and mm != v:
            interior += 1
    ck(midpoint_ok, "strength 50 == round-half-up midpoint of identity and card on EVERY component",
       "" if midpoint_ok else f"first offender {worst}")
    ck(monotone_ok, "strength 50 never leaves the [identity, card] segment (per component)")
    ck(differ > 500, "the 50% test is not vacuous: >500 components differ between identity and card",
       f"differ={differ}")
    ck(interior > 500, "strength 50 is strictly inside the segment on >500 components",
       f"interior={interior}")
    ck(mid != id_ref and mid != card, "strength 50 is neither the identity nor the card table")
    step_ok = True
    for i in range(729 * 3):
        seq = [id_ref[i], r25[i], mid[i], r75[i], card[i]]
        if not (all(seq[k] <= seq[k + 1] for k in range(4)) or
                all(seq[k] >= seq[k + 1] for k in range(4))):
            step_ok = False
            break
    ck(step_ok, "0/25/50/75/100 form a monotone ladder per component (towards the card table)")
    ck(mid != r25 and mid != r75, "the 25/50/75 tables are three genuinely different tables")
    ck(len({r25[i] for i in range(0, 2187, 7)}) > 1, "the 25% table is not a clamped constant")

    # ---------------------------------------------------------- clamping matches upstream
    m.ta(A, card)
    n.ta(A, card)
    clamped = {}
    for s in (-100, -1, 0, 101, 1000):
        a, b = both("lut9_strength", [A, O, s], 2187)
        clamped[s] = a
        ck(a == b, f"out-of-range strength s={s} clamps exactly like upstream")
    ck(clamped[-100] == clamped[0] and clamped[-1] == clamped[0],
       "s<0 lands on the same table as s=0 (clamp, both sides)")
    ck(clamped[101] == per["card"][4][1] and clamped[1000] == per["card"][4][1],
       "s>100 lands on the same table as s=100 (clamp)")

    # ---------------------------------------------------------- sampler
    ok = True
    worst = None
    for iy in range(9):
        for ib in range(9):
            for ir in range(9):
                m.ta(A, card)
                n.ta(A, card)
                m.call5("lut9_sample", A, (8 * iy) << 8, (8 * ib) << 8, (8 * ir) << 8, (OUT3,))
                n.call5("nova_lut9_sample", A, (8 * iy) << 8, (8 * ib) << 8, (8 * ir) << 8, (OUT3,))
                if struct.unpack("<3i", m.rb(OUT3, 12)) != struct.unpack("<3i", n.rb(OUT3, 12)):
                    ok = False
                    worst = (iy, ib, ir)
    ck(ok, "lut9_sample == upstream on all 729 lattice node centres", "" if ok else str(worst))

    edges = [0, 1, 31, 32, 33, 223, 224, 225, 254, 255]
    ok = True
    worst = None
    for y in edges:
        for cb in edges:
            for cr in (0, 128, 255):
                m.ta(A, card)
                n.ta(A, card)
                m.call5("lut9_sample", A, y << 8, cb << 8, cr << 8, (OUT3,))
                n.call5("nova_lut9_sample", A, y << 8, cb << 8, cr << 8, (OUT3,))
                if struct.unpack("<3i", m.rb(OUT3, 12)) != struct.unpack("<3i", n.rb(OUT3, 12)):
                    ok = False
                    worst = (y, cb, cr)
    ck(ok, "lut9_sample == upstream on 300 boundary probes (0/31/32/223/224/225/254/255 edges)",
       "" if ok else str(worst))

    # ---------------------------------------------------------- compose
    pairs = [("identity", id_ref, "card", card), ("card", card, "identity", id_ref),
             ("inverted ramp", tmap["inverted ramp"], "card", card),
             ("gradient", tmap["gradient"], "inverted ramp", tmap["inverted ramp"])]
    for an, a_tab, bn, b_tab in pairs:
        m.ta(A, a_tab)
        m.ta(B, b_tab)
        n.ta(A, a_tab)
        n.ta(B, b_tab)
        a, b = both("lut9_compose", [A, B, O], 2187)
        d = first_diff(a, b)
        ck(a == b, f"lut9_compose({an}, then {bn}) == upstream", "" if d < 0 else f"first diff {d}")

    # ---------------------------------------------------------- blend
    combos = [("identity", id_ref, "card", card, 50),
              ("card", card, "identity", id_ref, 50),
              ("inverted ramp", tmap["inverted ramp"], "card", card, 0),
              ("inverted ramp", tmap["inverted ramp"], "card", card, 100),
              ("inverted ramp", tmap["inverted ramp"], "card", card, 33),
              ("gradient", tmap["gradient"], "inverted ramp", tmap["inverted ramp"], 17),
              ("flat 32", b"\x20" * 2187, "all 63", b"\x3f" * 2187, 50),
              ("all 63", b"\x3f" * 2187, "flat 32", b"\x20" * 2187, 50)]
    for an, a_tab, bn, b_tab, s in combos:
        m.ta(A, a_tab)
        m.ta(B, b_tab)
        n.ta(A, a_tab)
        n.ta(B, b_tab)
        a, b = both("lut9_blend", [A, B, O, s], 2187)
        ck(a == b, f"lut9_blend({an}, {bn}, s={s}) == upstream")
        want = bytearray(2187)
        for i in range(2187):
            t = a_tab[i]
            v = t * 100 + (b_tab[i] - t) * max(0, min(100, s))
            want[i] = max(0, min(63, c_div(v + (50 if v >= 0 else -50), 100)))
        ck(bytes(want) == a, f"lut9_blend({an}, {bn}, s={s}) == the Python model of lutc.c:46-52")

    # ---------------------------------------------------------- luma + apply_ycc
    ok = True
    worst = None
    for y in range(256):
        m.ta(A, card)
        n.ta(A, card)
        va = m.call("lut9_luma_q4", [A, y])
        vb = n.call("nova_lut9_luma_q4", [A, y])
        if va != vb:
            ok = False
            worst = (y, va, vb)
    ck(ok, "lut9_luma_q4 == upstream for all 256 neutral inputs", "" if ok else str(worst))

    ok = True
    worst = None
    for y in range(0, 256, 17):
        for cb in range(0, 256, 51):
            for cr in range(0, 256, 51):
                m.ta(A, card)
                n.ta(A, card)
                m.ta(OUT3, b"\x00" * 12)
                n.ta(OUT3, b"\x00" * 12)
                for tgt, fn in ((m, "lut9_apply_ycc"), (n, "nova_lut9_apply_ycc")):
                    tgt.call5(fn, A, y, cb, cr, (OUT3, OUT3 + 4, OUT3 + 8))
                a = struct.unpack("<3i", m.rb(OUT3, 12))
                b = struct.unpack("<3i", n.rb(OUT3, 12))
                if a != b:
                    ok = False
                    worst = (y, cb, cr, a, b)
    ck(ok, "lut9_apply_ycc == upstream on 80 pixel probes (incl. stack-passed out pointers)",
       "" if ok else str(worst))

    # ---------------------------------------------------------- pack/lattice commutation
    m.ta(A, card)
    m.call("lut3d_pack", [PK, A])
    packed_card = struct.unpack("<1458H", m.rb(PK, 2916))
    m.ta(A, id_ref)
    m.call("lut3d_pack", [PK, A])
    packed_id = struct.unpack("<1458H", m.rb(PK, 2916))
    ok = True
    detail = ""
    for s in (0, 25, 50, 75, 100):
        m.ta(A, card)
        m.call("lut9_strength", [A, O, s])
        m.ta(B, m.rb(O, 2187))
        m.call("lut3d_pack", [PK, B])
        got = m.rb(PK, 2916)
        want = bytearray(2916)

        def b6(t, v):
            """lut9_blend's per-component arithmetic for one 6-bit field (t,v >= 0 -> no sign term)"""
            return max(0, min(63, c_div(t * 100 + (v - t) * s + 50, 100)))

        for node in range(729):
            # packed node = u16 Y | (u16 Cr | Cb<<6): THREE 6-bit fields, never one 18-bit number
            y = b6(packed_id[2 * node], packed_card[2 * node])
            cr = b6(packed_id[2 * node + 1] & 63, packed_card[2 * node + 1] & 63)
            cb = b6(packed_id[2 * node + 1] >> 6, packed_card[2 * node + 1] >> 6)
            struct.pack_into("<HH", want, 4 * node, y, cr | (cb << 6))
        if bytes(want) != got:
            ok = False
            detail = f"s={s}"
    ck(ok, "pack(strength(card,s)) == componentwise blend of pack(identity)/pack(card), all 5 rungs",
       detail)

    # unpack(pack(x)) == x through the payload's own node order
    m.ta(A, card)
    m.call("lut3d_pack", [PK, A])
    packed = struct.unpack("<1458H", m.rb(PK, 2916))
    back = bytearray(2187)
    for node in range(729):
        m.ta(OUT3, b"\x00" * 12)
        m.call("lut3d_node_ijk", [node, OUT3, OUT3 + 4, OUT3 + 8])
        iy, icb, icr = struct.unpack("<3I", m.rb(OUT3, 12))
        w0, w1 = packed[2 * node], packed[2 * node + 1]
        at = ((iy * 9 + icb) * 9 + icr) * 3
        back[at + 0] = w0 & 63          # Y
        back[at + 1] = (w1 >> 6) & 63   # Cb (bits 6..11 of the packed word)
        back[at + 2] = w1 & 63          # Cr (bits 0..5)
    ck(bytes(back) == card, "unpack(pack(card)) == card through lut3d_node_ijk (729 nodes)")

    # ---------------------------------------------------------- fuzz: random tables x all rungs
    for batch in range(8):
        tab = gen_lcg(0xA5A50000 + batch * 7919, 2187, 64)
        bad = None
        for rung in range(5):
            s = rung_pct(rung)
            m.ta(A, tab)
            n.ta(A, tab)
            a, b = both("lut9_strength", [A, O, s], 2187)
            if a != b:
                bad = s
                break
        ck(bad is None, f"fuzz batch {batch}: all 5 rungs == upstream on a random 729x3 table",
           "" if bad is None else f"differs at s={bad}")

    # ---------------------------------------------------------- the menu scale
    ck([rung_pct(r) for r in range(5)] == [0, 25, 50, 75, 100],
       "the 5-rung menu scale maps to upstream's 0/25/50/75/100 percent")
    ck(rung_pct(5) == 100 and rung_pct(99) == 100,
       "a rung above 4 clamps to 100% (the row can never address an out-of-range strength)")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
