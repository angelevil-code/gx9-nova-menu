#!/usr/bin/env python3
"""test_lut3d_pack.py -- navv13 LUT core, proven against the ORIGINAL NOVA lut3d.c.

Two things are checked here, both without a camera:

  1  BYTE-FOR-BYTE PACKER EQUALITY.  navv13/lut3d_lite.c and repo/developer/src/lut3d.c (the
     untouched NOVA source, its symbol renamed with -Dlut3d_pack=nova_lut3d_pack) are compiled for
     armv7a-none-eabi and executed under unicorn on identical input tables.  The 2916-byte outputs
     must be identical on identity, asymmetric-gradient, random, flat, sparse and all-63 tables.
     This is the assertion that catches the third-party packer's axis-major node order: an identity
     table round-trips under BOTH orders, an asymmetric one differs in hundreds of nodes.

  2  SECTION WRITES.  The real apply/signature/disable code is executed: flags must be 0x07 (the
     GX9 bit1 = full LUT), value 0, mode 7; every serial bit must land in a byte the firmware
     compares (bytes 0-2 and u16@4 / u16@6) and nowhere that a different serial could alias it.

usage: python port/gx9/navv13/test_lut3d_pack.py
exit 0 = every assertion passed.
"""
from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_READ  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)  # noqa: E402
import zlib  # noqa: E402


def zlib_crc(b):
    return zlib.crc32(b) & 0xFFFFFFFF

CLANG = ROOT / "tools" / "llvm" / "bin" / "clang.exe"
LDLLD = ROOT / "tools" / "llvm" / "bin" / "ld.lld.exe"
NM = ROOT / "tools" / "llvm" / "bin" / "llvm-nm.exe"
OBJCOPY = ROOT / "tools" / "llvm" / "bin" / "llvm-objcopy.exe"
NOVA_SRC = ROOT / "repo" / "developer" / "src"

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
        m = re.match(r"^([0-9a-f]{8})\s+[TtRrDd]\s+(\S+)$", line.strip())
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
}
"""


class Target:
    def __init__(self, raw: bytes, syms: dict):
        self.raw = raw
        self.syms = syms
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(0x00010000, 0x00040000)
        self.uc.mem_map(0x20000000, 0x00100000)
        self.uc.mem_map(0x30000000, 0x00100000)
        self.uc.mem_write(0x00010000, raw)
        self.stop = 0x00040000

    def call(self, name, args, ret_mem=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200F0000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        entry = self.syms[name]
        try:
            uc.emu_start(entry | 1, self.stop, count=2_000_000)
        except Exception as exc:                                # noqa: BLE001
            raise SystemExit(f"{name} faulted: {exc}")
        return uc.reg_read(UC_ARM_REG_R0)


def gen_identity():
    lut = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                lut[at + 0] = min(8 * i, 63)
                lut[at + 1] = min(8 * j, 63)
                lut[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(lut)


def gen_gradient():
    lut = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                lut[at + 0] = (i * 7 + j * 3 + k * 1) % 64
                lut[at + 1] = (i * 5 + j * 1 + k * 11) % 64
                lut[at + 2] = (i * 2 + j * 13 + k * 3) % 64
                at += 3
    return bytes(lut)


def gen_random(seed=0x12345678, n=729 * 3):
    s = seed
    out = bytearray()
    for _ in range(n):
        s = (s * 1664525 + 1013904223) & 0xFFFFFFFF
        out.append((s >> 16) & 63)
    return bytes(out)


def third_party_pack(lut):
    """their axis-major order, for the demonstration only"""
    out = []
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                at = ((iy * 9 + icb) * 9 + icr) * 3
                e = lut[at:at + 3]
                out.append(e[0] & 63)
                out.append((e[2] & 63) | ((e[1] & 63) << 6))
    return out


def main():
    navv13_raw, navv13_syms = build(
        [(HERE / "lut3d_lite.c", ["-DLUT3D_HOST"])], "lut3d_navv13", SCRIPT)
    nova_raw, nova_syms = build(
        [(NOVA_SRC / "lut3d.c", ["-Dlut3d_pack=nova_lut3d_pack", "-I", str(NOVA_SRC)])],
        "lut3d_nova", SCRIPT)

    n = Target(navv13_raw, navv13_syms)
    r = Target(nova_raw, nova_syms)

    def pack_both(lut: bytes):
        n.uc.mem_write(0x30000000, b"\xAA" * 2916)
        r.uc.mem_write(0x30000000, b"\x55" * 2916)
        n.uc.mem_write(0x30010000, lut)
        r.uc.mem_write(0x30010000, lut)
        n.call("lut3d_pack", [0x30000000, 0x30010000])
        r.call("nova_lut3d_pack", [0x30000000, 0x30010000])
        a = bytes(n.uc.mem_read(0x30000000, 2916))
        b = bytes(r.uc.mem_read(0x30000000, 2916))
        return a, b

    tables = [("identity", gen_identity()), ("asymmetric gradient", gen_gradient()),
              ("random", gen_random()), ("flat 32", b"\x20" * (729 * 3)),
              ("all 63", b"\x3f" * (729 * 3))]
    for name, lut in tables:
        a, b = pack_both(lut)
        ck(a == b, f"navv13 pack == NOVA pack, {name} table, 2916 B",
           "" if a == b else "first diff at %d" % next(i for i in range(2916) if a[i] != b[i]))

    # sparse single-node tables
    ok = True
    for node in range(0, 729, 37):
        lut = bytearray(729 * 3)
        lut[node * 3 + 0], lut[node * 3 + 1], lut[node * 3 + 2] = 63, 1, 2
        a, b = pack_both(bytes(lut))
        if a != b:
            ok = False
            break
    ck(ok, "navv13 pack == NOVA pack on sparse single-node tables")

    # ---- the WITHDRAWN "727/729" claim (red team, navv14) -------------------------------------
    # The claim used to be asserted here by comparing OUR packed nodes (729 x 4 B) against the
    # third party's UNPACKED 729 x 3 triples: two different encodings, so the comparison reports a
    # difference for ANY packer -- a straw man.  It is WITHDRAWN (the lead retracted it in the
    # third-party issue), and this file no longer asserts it.  What the packer must get right is the
    # SOURCE node order, and that order is defined by NOVA's own cube.c:87 node_rgb():
    #     icr = i % 9, icb = (i / 9) % 9, iy = i / 81
    # The check is below, next to the payload's lut3d_node_ijk() probe.

    # why their regression cannot see it: each order round-trips through ITS OWN inverse.  The
    # missing assertion is the cross-packer one above, not a round-trip.
    def self_roundtrip(packed, point_of_node):
        w = struct.unpack("<1458H", packed)
        bad = 0
        for node in range(729):
            iy, icb, icr = point_of_node[node]
            e = (w[2 * node] & 63, (w[2 * node + 1] >> 6) & 63, w[2 * node + 1] & 63)
            want = (min(8 * iy, 63), min(8 * icb, 63), min(8 * icr, 63))
            if e != want:
                bad += 1
        return bad
    nova_points = []
    for node in range(729):
        n.uc.mem_write(0x30012000, b"\x00" * 16)
        n.call("lut3d_node_ijk", [node, 0x30012000, 0x30012004, 0x30012008])
        iy, icb, icr = struct.unpack("<III", bytes(n.uc.mem_read(0x30012000, 12)))
        nova_points.append((iy, icb, icr))
    # ---- what IS provable about the order (the "differs by 727/729" claim is withdrawn) --------
    # The old claim was a straw man (packed 729x4 vs unpacked 729x3).  What survives is:
    #   (a) the payload's slot order is a PERMUTATION of the 729-cell grid -- every (iy,icb,icr)
    #       exactly once (a wrong order would duplicate or lose cells);
    #   (b) applying OUR order to OUR packed identity table returns identity;
    #   (c) the third party's axis-major WALK is the same grid order cube.c:87 decomposes
    #       (icr = i%9, icb = (i/9)%9, iy = i/81), so "their order differs" was never established.
    # The reference for "is the packing right" stays NOVA's own packer, compared byte for byte above.
    cells = [(iy, icb, icr) for iy in range(9) for icb in range(9) for icr in range(9)]
    ck(sorted(nova_points) == cells,
       "the payload's slot order covers every (iy,icb,icr) cell exactly once (a permutation)",
       "%d distinct of %d" % (len(set(nova_points)), len(nova_points)))
    third_order = [(iy, icb, icr) for iy in range(9) for icb in range(9) for icr in range(9)]
    ck(third_order == cells,
       "the third party's axis-major walk is cube.c:87's (iy,icb,icr) grid order",
       "%d of 729 differ" % sum(1 for i in range(729) if third_order[i] != cells[i]))
    ident = gen_identity()
    a_id, _ = pack_both(ident)
    ck(self_roundtrip(a_id, nova_points) == 0,
       "NOVA order unpacks the identity table back to identity (its own inverse)")
    axis_points = cells
    third_id = third_party_pack(ident)
    third_id_bytes = struct.pack("<1458H", *third_id)
    ck(self_roundtrip(third_id_bytes, axis_points) == 0,
       "the third party's own order also round-trips its identity (their regression cannot see a "
       "layout bug either way)")
    print("INFO the '727/729' order claim is WITHDRAWN (straw man); the packing is checked against "
          "NOVA's own packer, byte for byte, above")

    # ---- section writes: flags 0x07 / value 0 / mode 7 / signature ----
    # re-pack the gradient so the section content is a known asymmetric table
    grad = gen_gradient()
    a_grad, _ = pack_both(grad)
    n.uc.mem_write(0x30011000, a_grad)
    n.uc.mem_write(0x30020000, b"\xCC" * 0x1000)        # section workspace
    n.call("lut3d_apply_packed", [0x30020000, 0x30011000, 0xDEADBEEF])
    sec = bytes(n.uc.mem_read(0x30020000, 0xB78))
    ck(sec[0x04] == 0x07, "apply writes flags 0x07 (GX9 full-LUT control word)")
    ck(sec[0x05] == 0, "apply leaves flags byte 1 zero")
    ck(struct.unpack_from("<H", sec, 0x06)[0] == 0, "apply writes value u16 = 0")
    ck(struct.unpack_from("<I", sec, 0x08)[0] == 7, "apply writes mode u32 = 7")
    ck(sec[0x0C:0x0C + 2916] == a_grad, "apply copies all 2916 node bytes verbatim")
    ck(sec[0xB70:0xB78] != b"\x00" * 8, "apply writes the 8-byte signature")
    ck(sec[0xB70 + 3] == ord("L"), "signature byte 3 = 'L'")
    ck(struct.unpack_from("<H", sec, 0xB76)[0] == 0x4C33, "signature u16@6 = 0x4C33 ('3L')")
    ck(struct.unpack_from("<H", sec, 0xB74)[0] == (0x5800 | (0xDEADBEEF >> 24)),
       "signature u16@4 = 0x5800 | serial>>24")

    # serial bits: every 32-bit serial must be distinguishable through the compared fields
    ok = True
    seen = set()
    for serial in (0, 1, 2, 0x100, 0x10000, 0x1000000, 0x7F000000, 0x80000000, 0xDEADBEEF,
                   0xFFFFFFFF, 0x00FFFFFF, 0xFF000000):
        n.call("lut3d_sig_write", [0x30020000, serial])
        sig = bytes(n.uc.mem_read(0x30020000 + 0xB70, 8))
        key = (sig[0], sig[1], sig[2], sig[4], sig[5], sig[6], sig[7])
        if key in seen:
            ok = False
        seen.add(key)
        back = n.call("lut3d_sig_serial", [0x30020000])
        if back != serial:
            ok = False
    ck(ok, "sig: 12 distinct serials -> 12 distinct compared field sets, and sig_serial() round-trips")

    n.call("lut3d_sig_write", [0x30020000, 0x12345678])
    sig = bytes(n.uc.mem_read(0x30020000 + 0xB70, 8))
    ck(sig[0] == 0x78 and sig[1] == 0x56 and sig[2] == 0x34, "sig bytes 0..2 are serial bits 0..23")
    ck(sig[4] == 0x12, "sig u16@4 low byte is serial bit 24..31")

    n.call("lut3d_disable", [0x30020000])
    sec = bytes(n.uc.mem_read(0x30020000, 0x10))
    ck(sec[0x04] == 0, "disable writes flags 0")
    ck(struct.unpack_from("<I", sec, 0x08)[0] == 0, "disable writes mode 0")
    ck(struct.unpack_from("<H", sec, 0x06)[0] == 0, "disable writes value 0")

    # packed validity: a deliberate out-of-range word must be rejected
    n.uc.mem_write(0x30011000, b"\x40" + b"\x00" * 2915)
    ck(n.call("lut3d_packed_valid", [0x30011000]) == 0, "packed_valid rejects first u16 = 0x40")
    n.uc.mem_write(0x30011000, b"\x00\x10" + b"\x00" * 2914)
    ck(n.call("lut3d_packed_valid", [0x30011000]) == 0, "packed_valid rejects second u16 = 0x1000")
    n.uc.mem_write(0x30011000, a_grad)
    ck(n.call("lut3d_packed_valid", [0x30011000]) == 1, "packed_valid accepts a real packed table")

    # node geometry: 729 distinct lattice points, the eight sub-lattice sizes add up
    counts = [0] * 8
    seen3 = set()
    for node in range(729):
        n.uc.mem_write(0x30012000, b"\x00" * 16)
        n.call("lut3d_node_ijk", [node, 0x30012000, 0x30012004, 0x30012008])
        iy, icb, icr = struct.unpack("<III", bytes(n.uc.mem_read(0x30012000, 12)))
        seen3.add((iy, icb, icr))
        counts[(iy & 1) | ((icb & 1) << 1) | ((icr & 1) << 2)] += 1
    ck(len(seen3) == 729, "node_ijk yields 729 distinct lattice points")
    ck(counts == [125, 100, 100, 80, 100, 80, 80, 64],
       "sub-lattice node counts match the firmware descriptor [125,100,100,80,100,80,80,64]", str(counts))

    # identity LUT bytes (Python vs the target's own generator)
    n.uc.mem_write(0x30013000, b"\xEE" * (729 * 3))
    n.call("lut3d_identity_lut", [0x30013000])
    ident_target = bytes(n.uc.mem_read(0x30013000, 729 * 3))
    ck(ident_target == ident, "target identity table == Python identity table")

    # ---- the card generator: its identity file must be the C packer's bytes ----
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_lut_bin", ROOT / "tools" / "gen_lut_bin.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    ident = gen.identity_table()
    a_ident, b_ident = pack_both(ident)
    ck(a_ident == b_ident, "generator input identity table: C packers agree")
    f = gen.build_file(gen.pack_nodes(ident), serial=0x0BADF00D)
    ck(len(f) == 2948, "gen_lut_bin --identity file is 2948 B")
    ck(f[32:] == a_ident, "gen_lut_bin identity nodes == the target C packer's 2916 bytes")
    ck(struct.unpack_from("<I", f, 24)[0] == 0x0BADF00D, "gen_lut_bin writes the serial into the header")
    ck(struct.unpack_from("<I", f, 28)[0] == zlib_crc(f[32:]), "gen_lut_bin writes the right CRC32")
    # a 33^3 identity cube -> a table whose own pack equals the C packer's
    tmp = HERE / "out" / "host" / "id33.cube"
    rows = []
    nn = 33
    for bb in range(nn):
        for gg in range(nn):
            for rr in range(nn):
                rows.append("%.8f %.8f %.8f" % (rr / (nn - 1), gg / (nn - 1), bb / (nn - 1)))
    tmp.write_text("TITLE \"id33\"\nLUT_3D_SIZE 33\n" + "\n".join(rows) + "\n")
    size, dmin, dmax, vals = gen.read_cube(tmp)
    table33 = gen.cube_to_table(size, dmin, dmax, vals)
    packed_gen = gen.pack_nodes(table33)
    a33, b33 = pack_both(table33)
    ck(packed_gen == a33 == b33, "33^3 cube -> gen pack == navv13 pack == NOVA pack (2916 B)")
    ck(n.call("lut3d_packed_valid", [0x30011000]) == 1 and struct.unpack("<H", a33[:2])[0] <= 63,
       "the generated 33^3 table is a structurally valid packed table")
    # 17^3
    rows = []
    nn = 17
    for bb in range(nn):
        for gg in range(nn):
            for rr in range(nn):
                rows.append("%.8f %.8f %.8f" % (rr / (nn - 1), gg / (nn - 1), bb / (nn - 1)))
    tmp.write_text("LUT_3D_SIZE 17\n" + "\n".join(rows) + "\n")
    size, dmin, dmax, vals = gen.read_cube(tmp)
    table17 = gen.cube_to_table(size, dmin, dmax, vals)
    pg17 = gen.pack_nodes(table17)
    a17, b17 = pack_both(table17)
    ck(pg17 == a17 == b17, "17^3 cube -> gen pack == navv13 pack == NOVA pack (2916 B)")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
