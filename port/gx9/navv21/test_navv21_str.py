#!/usr/bin/env python3
"""test_navv21_str.py -- navv21: the strength rung turned into the exact section table.

WHAT IS COMPARED (one unicorn image, four translation units)
  repo/developer/src/lutc.c   upstream NOVA, symbols renamed to nova_*          (the arithmetic)
  navv21/lut9.c               the byte-exact port of that file                 (the port)
  navv21/lut3d_lite.c         NOVA's parity sub-lattice packer + its inverse   (the node order)
  navv21/lut_str.c            the rung -> packed table rule this build adds    (the subject)

  rung 4 (100%)  -> lut_str_build must return the card table itself, byte for byte, and the card's
                    serial: that is exactly what navv20 writes, so the default rung is byte-identical
                    to navv20 (assertion 5 of the task).
  rung 0 (0%)    -> must return the packed identity table (== "no LUT" pixels).
  rung 1..3      -> must equal pack(nova_lut9_strength(unpack(card), 25*rung)) computed with the
                    UPSTREAM file, not ours: if the port and the rule ever disagree, this fails.
  50%            -> per component, round-half-up midpoint of identity and card; the table sits
                    strictly between them wherever they differ by >= 2.

usage: python port/gx9/navv21/test_navv21_str.py
exit 0 = every assertion passed.
"""
from __future__ import annotations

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

TB = 0x30000000          # 729x3 table (2187 B)
TB2 = 0x30001000
PK = 0x30002000          # 2916 B packed
PK2 = 0x30003000
OUT = 0x30004000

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


def build(obj_sources, name):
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
    script.write_text(SCRIPT)
    elf = out / f"{name}.elf"
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / f"{name}.bin"
    sh([OBJCOPY, "-O", "binary", elf, raw])
    syms = {}
    for line in sh([NM, elf]).splitlines():
        m = re.match(r"^([0-9a-f]{8})\s+[TtRrDdBb]\s+(\S+)$", line.strip())
        if m:
            syms[m.group(2)] = int(m.group(1), 16)
    return raw.read_bytes(), syms


class T:
    def __init__(self, raw, syms):
        self.syms = syms
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(0x00010000, 0x00060000)
        self.uc.mem_map(0x20000000, 0x00100000)
        self.uc.mem_map(0x30000000, 0x00100000)
        self.uc.mem_write(0x00010000, raw)
        self.stop = 0x00060000

    def call(self, name, args):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200F0000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=8_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def call5(self, name, a0, a1, a2, a3, *words):
        uc = self.uc
        uc.mem_write(0x200F0000, struct.pack("<%dI" % len(words), *words))
        uc.reg_write(UC_ARM_REG_SP, 0x200F0000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate((a0, a1, a2, a3)):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=8_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def ta(self, a, d):
        self.uc.mem_write(a, d)

    def rb(self, a, n):
        return bytes(self.uc.mem_read(a, n))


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


def gen_lcg(seed, n=729 * 3, mod=64):
    s = seed
    out = bytearray()
    for _ in range(n):
        s = (s * 1664525 + 1013904223) & 0xFFFFFFFF
        out.append((s >> 16) % mod)
    return bytes(out)


def gen_card(seed=0xC0FFEE11):
    out = bytearray(729 * 3)
    at = 0
    s = seed
    for i in range(9):
        for j in range(9):
            for k in range(9):
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 20) & 0x1F
                out[at + 0] = max(0, min(63, 8 * i + (d - 16)))
                out[at + 1] = max(0, min(63, 8 * j - (d - 16)))
                out[at + 2] = max(0, min(63, 8 * k + ((d * 3) % 9) - 4))
                at += 3
    return bytes(out)


def c_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def main():
    import hashlib
    sha = hashlib.sha256((NOVA_SRC / "lutc.c").read_bytes()).hexdigest()
    ck(sha == LUTC_SHA, "the upstream arithmetic file is the analysed lutc.c (sha256 pinned)")

    raw, syms = build([(HERE / "lut9.c", ["-DLUT9_HOST"]),
                       (HERE / "lut3d_lite.c", ["-DLUT3D_HOST"]),
                       (HERE / "lut_str.c", ["-DLUT9_HOST", "-DLUT3D_HOST"]),
                       (NOVA_SRC / "lutc.c", [f"-D{f}=nova_{f}" for f in API] + ["-I", str(NOVA_SRC)])],
                      "navv21_str")
    t = T(raw, syms)
    ck(all(f in syms for f in ("lut_str_build", "lut_str_unpack", "lut_str_pct", "lut_str_same",
                               "lut3d_pack", "lut3d_unpack", "lut9_strength", "nova_lut9_strength")),
       "the test image links the strength rule, both packers and both arithmetic implementations")

    # ---- helpers -------------------------------------------------------------------------
    def pack(lut):
        t.ta(TB, lut)
        t.call("lut3d_pack", [PK, TB])
        return t.rb(PK, 2916)

    def unpack(packed):
        t.ta(PK2, packed)
        t.call("lut3d_unpack", [TB2, PK2])
        return t.rb(TB2, 2187)

    def build_str(card_packed, rung, serial):
        t.ta(PK, card_packed)
        t.ta(OUT, struct.pack("<I", serial))
        t.call5("lut_str_build", PK, rung, serial, PK2, OUT)
        return t.rb(PK2, 2916), struct.unpack("<I", t.rb(OUT, 4))[0]

    def nova_strength(lut, s):
        t.ta(TB, lut)
        t.call("nova_lut9_strength", [TB, TB2, s])
        return t.rb(TB2, 2187)

    id_ref = gen_identity()
    id_packed = pack(id_ref)
    card = gen_card()
    card_packed = pack(card)
    card_serial = 0x5A5A1234

    # ---- the ladder ----------------------------------------------------------------
    built = {}
    for rung in range(5):
        got, ser = build_str(card_packed, rung, card_serial)
        built[rung] = (got, ser)
        exp_lut = nova_strength(unpack(card_packed), rung * 25) if rung < 4 else card
        exp = pack(exp_lut)
        d = next((i for i in range(2916) if got[i] != exp[i]), -1)
        ck(got == exp, f"rung {rung} ({rung*25}%): lut_str_build == pack(UPSTREAM lut9_strength(unpack(card)))",
           "" if d < 0 else f"first diff at byte {d}")

    ck(built[4][0] == card_packed, "rung 4 (100%) == the card table byte for byte (navv20's bytes)")
    ck(built[4][1] == card_serial, "rung 4 (100%) keeps the card's serial (byte-identical section)")
    ck(built[0][0] == id_packed, "rung 0 (0%) == the packed identity table ('no LUT' pixels)")
    ck(built[0][0] != card_packed, "rung 0 differs from the card table (not vacuous)")
    ck(len({built[r][0] for r in range(5)}) == 5, "the five rungs are five distinct tables")
    ck(len({built[r][1] for r in range(5)}) == 5, "the five rungs carry five distinct serials")
    ck(built[2][1] != card_serial, "50% does not reuse the card's serial (the firmware must reload)")

    # ---- serials -------------------------------------------------------------------
    for rung in range(4):
        ser = built[rung][1]
        ck((ser >> 24) == 0x4D + rung, f"rung {rung}: serial top byte == 0x{0x4D + rung:02X}")
        ck((ser & 0x00FFFFFF) == (card_serial & 0x00FFFFFF),
           f"rung {rung}: serial low 24 bits are the card's (same table family)")
    ck(built[1][1] != built[2][1] and built[2][1] != built[3][1],
       "adjacent rungs cannot share a signature serial")

    # ---- the 50% middle state, in the packed domain ---------------------------------
    p_id = struct.unpack("<1458H", id_packed)
    p_card = struct.unpack("<1458H", card_packed)
    p_mid = struct.unpack("<1458H", built[2][0])
    differ = interior = 0
    midpoint_ok = monotone_ok = True
    worst = None
    for n in range(729):
        for field in (0, 1):
            a = p_id[2 * n + field]
            b = p_card[2 * n + field]
            m = p_mid[2 * n + field]
            if field == 0:
                av, bv, mv = a & 63, b & 63, m & 63
            else:
                # two 6-bit fields in one word: Cr (low) and Cb (high) must both be midpoints
                for sh in (0, 6):
                    x, y, z = (a >> sh) & 63, (b >> sh) & 63, (m >> sh) & 63
                    if x == y:
                        if z != x:
                            midpoint_ok = False
                            worst = (n, field, sh, x, y, z)
                        continue
                    differ += 1
                    if z != (x + y + 1) // 2:
                        midpoint_ok = False
                        worst = (n, field, sh, x, y, z)
                    if not (min(x, y) <= z <= max(x, y)):
                        monotone_ok = False
                        worst = (n, field, sh, x, y, z)
                    if abs(x - y) >= 2 and z != x and z != y:
                        interior += 1
                continue
            if av == bv:
                if mv != av:
                    midpoint_ok = False
                    worst = (n, field, av, bv, mv)
                continue
            differ += 1
            if mv != (av + bv + 1) // 2:
                midpoint_ok = False
                worst = (n, field, av, bv, mv)
            if not (min(av, bv) <= mv <= max(av, bv)):
                monotone_ok = False
                worst = (n, field, av, bv, mv)
            if abs(av - bv) >= 2 and mv != av and mv != bv:
                interior += 1
    ck(midpoint_ok, "50%: every 6-bit field is the round-half-up midpoint of identity and card",
       "" if midpoint_ok else f"first offender {worst}")
    ck(monotone_ok, "50%: every 6-bit field stays inside the [identity, card] segment")
    ck(differ > 500, "50%: the check is not vacuous (>500 fields differ)", f"differ={differ}")
    ck(interior > 500, "50%: strictly between the endpoints on >500 fields", f"interior={interior}")

    # the ladder is monotone per field: identity -> 25 -> 50 -> 75 -> card
    ladder_ok = True
    for n in range(729):
        for field in (0, 1):
            for sh in ((0, 6) if field else (0,)):
                seq = [(built[r][0], n, field, sh) for r in range(5)]
                vals = []
                for blob, nn, ff, ss in seq:
                    w = struct.unpack_from("<H", blob, 4 * nn + 2 * ff)[0]
                    vals.append((w >> ss) & 63)
                inc = all(vals[k] <= vals[k + 1] for k in range(4))
                dec = all(vals[k] >= vals[k + 1] for k in range(4))
                if not (inc or dec):
                    ladder_ok = False
    ck(ladder_ok, "the 0/25/50/75/100 ladder is monotone in every 6-bit field of every node")

    # ---- unpack / pack round trip ---------------------------------------------------
    ok = True
    for k in range(6):
        lut = gen_lcg(0xDEADBEEF + k * 977, 2187, 64) if k % 2 else gen_card(0x1234 + k)
        if unpack(pack(lut)) != lut:
            ok = False
    ck(ok, "unpack(pack(x)) == x for 6 tables (the inverse is the pack's own permutation)")
    ck(unpack(id_packed) == id_ref, "unpack(identity pack) == the identity table")

    # lut3d_unpack agrees with per-node lut3d_unpack_node for all 729 nodes
    t.ta(PK, card_packed)                     # unpack()/pack() helpers reuse PK: restore the card
    t.ta(TB2, unpack(card_packed))
    table = t.rb(TB2, 2187)
    t.ta(PK, card_packed)
    ok = True
    node_ok = True
    for n in range(729):
        t.ta(OUT, b"\x00" * 16)
        t.call("lut3d_node_ijk", [n, OUT, OUT + 4, OUT + 8])
        iy, icb, icr = struct.unpack("<3I", t.rb(OUT, 12))
        t.call("lut3d_unpack_node", [PK, n, OUT + 12])
        e = t.rb(OUT + 12, 3)
        at = ((iy * 9 + icb) * 9 + icr) * 3
        if (table[at], table[at + 1], table[at + 2]) != (e[0], e[1], e[2]):
            node_ok = False
        if (e[0], e[1], e[2]) != (card[at], card[at + 1], card[at + 2]):
            ok = False
    ck(node_ok, "lut3d_unpack and lut3d_unpack_node agree on all 729 nodes")
    ck(ok, "and both return the card table's own values at the node's (iy,icb,icr)")

    # ---- rung helpers ---------------------------------------------------------------
    ck(t.call("lut_str_valid", [0]) == 1 and t.call("lut_str_valid", [4]) == 1,
       "lut_str_valid accepts 0..4")
    ck(t.call("lut_str_valid", [5]) == 0 and t.call("lut_str_valid", [99]) == 0,
       "lut_str_valid rejects 5 and 99")
    ck([t.call("lut_str_pct", [r]) for r in range(5)] == [0, 25, 50, 75, 100],
       "lut_str_pct maps 0..4 to 0/25/50/75/100")
    ck(t.call("lut_str_clamp", [7]) == 4 and t.call("lut_str_clamp", [1 << 31]) == 4,
       "lut_str_clamp never lets a caller address a rung outside 0..4")
    t.ta(PK, card_packed)
    t.ta(PK2, card_packed)
    ck(t.call("lut_str_same", [PK, PK2]) == 1, "lut_str_same sees two equal tables")
    t.ta(PK2, id_packed)
    ck(t.call("lut_str_same", [PK, PK2]) == 0, "lut_str_same sees two different tables")

    # ---- fuzz: random card tables, all rungs ----------------------------------------
    for batch in range(6):
        lut = gen_lcg(0xFEED0000 + batch * 31337, 2187, 64)
        packed = pack(lut)
        bad = None
        for rung in range(5):
            got, ser = build_str(packed, rung, 0x11223344 + batch)
            exp_lut = nova_strength(unpack(packed), rung * 25) if rung < 4 else lut
            exp = pack(exp_lut)
            if got != exp:
                bad = rung
                break
            if rung < 4 and (ser >> 24) != 0x4D + rung:
                bad = ("serial", rung)
                break
            if rung == 4 and ser != 0x11223344 + batch:
                bad = ("serial4", rung)
                break
        ck(bad is None, f"fuzz batch {batch}: all 5 rungs match the upstream arithmetic", str(bad))

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
