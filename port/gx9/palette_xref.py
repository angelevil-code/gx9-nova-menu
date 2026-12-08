#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""palette_xref.py -- static cross-reference finder for the GX9 OSD palette chain.

READ-ONLY.  Inputs:
    out/gx9_dec/03_program.bin        (program image, loaded at 0x03E80000)
    out/ghidra/gx9_b3e8/functions.tsv (function table of that same image)

What it does
------------
Ghidra's decompiler hides absolute addresses behind `DAT_xxxxxxxx` symbols whose
*values* live in literal pools, so a textual grep of `out/ghidra/gx9_b3e8/*.c`
for `0x06291cec` finds nothing (verified: 0 hits).  This tool therefore reads the
actual code: for every function in functions.tsv it disassembles the body with
capstone (Thumb-2, little endian) and recovers

    * `ldr rX, [pc, #imm]`  -> literal-pool load, target = (pc & ~3) + imm
    * `movw rX, #lo` / `movt rX, #hi` -> immediate absolute address
    * `add rX, pc, #imm`    -> pc-relative address build

then reports every (target address, code site, enclosing function, access kind)
for the addresses passed on the command line.

Access kind is taken from the instruction that *uses* the loaded register inside
the same basic block: a `str`/`strb` counts as WRITE, a `ldr`/`ldrb`/`ldrh` as
READ, a `bl`/`blx` as CALL, and a MOV/ADD/SUB/CMP without memory op as USE.
This is a lexical heuristic (documented as such) -- good enough to tell
"who writes it" from "who reads it back", not a dataflow proof.

Usage
-----
    python port/gx9/palette_xref.py                     # built-in target set
    python port/gx9/palette_xref.py --addr 0x06291CEC   # any address
    python port/gx9/palette_xref.py --json out.json

Exit code 0 always (analysis tool); 2 on bad input.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys

try:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN
    from capstone.arm import ARM_OP_MEM, ARM_OP_IMM, ARM_OP_REG
except Exception as exc:  # pragma: no cover
    sys.stderr.write("capstone missing: %r\n" % (exc,))
    raise

BASE = 0x03E80000
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PROGRAM = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
FUNCS = os.path.join(ROOT, "out", "ghidra", "gx9_b3e8", "functions.tsv")

# ----------------------------------------------------------------------------- targets
# (label, address, note)
TARGETS = [
    ("PAL_SRC",      0x0467B88C, "source table, 368 x 0xAARRGGBB (descriptor 0x0467BE4C)"),
    ("PAL_DESC",     0x0467BE4C, "descriptor {0, PAL_SRC, 0x170, 0}"),
    ("PAL_OBJ",      0x062924EC, "expander object; +0x10 -> live table"),
    ("PAL_LIVE",     0x06291CEC, "live table 256 x 8 B (A6,R,G,B records)"),
    ("AVIO_COLP",    0x05EE39E4, "hardware-facing YCbCr CLUT block 0 (256 x u32)"),
    ("AVIO_COLP_P1", 0x05EE45E4, "same CLUT, block 3 (+0xC00, plane 1 / fmt 0)"),
    ("AVIO_CTX",     0x05EEE4E4, "avio plane context (FUN_040659ac iVar4)"),
    ("AVIO_CTX2",    0x05EE5DE4, "avio plane context (FUN_040659ac iVar6)"),
    ("AVIO_KICK",    0x05EBEFDC, "avio apply/doorbell block (+0x10..+0x28 = 7 CLUT blocks)"),
    ("REG_AVIO",     0x7C015000, "display/AVIO register window (FUN_0405f3c8)"),
    ("REG_AVIO2",    0x7C050DCC, "display register used by avio_plane_colp_init"),
]

WRITE_MNEM = {"str", "strb", "strh", "strd", "strt", "stm", "stmia", "push"}
READ_MNEM = {"ldr", "ldrb", "ldrh", "ldrsb", "ldrsh", "ldrd", "ldrt", "ldm", "ldmia", "pop"}


def load_functions():
    rows = []
    with open(FUNCS, "r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            p = ln.rstrip("\n").split("\t")
            if len(p) < 3:
                continue
            try:
                addr = int(p[0], 16)
                size = int(p[2])
            except ValueError:
                continue
            rows.append((addr, size, p[1]))
    rows.sort()
    return rows


def load_image():
    with open(PROGRAM, "rb") as fh:
        return fh.read()


def reg_name(insn, rid):
    try:
        n = insn.reg_name(rid)
    except Exception:
        return "r?"
    return n or "r?"


def scan_function(md, img, addr, size):
    """Yield (target_addr, insn, kind, note) for absolute addresses built in this function."""
    start = addr - BASE
    end = min(start + max(size, 1), len(img))
    if start < 0 or start >= len(img):
        return
    code = img[start:end]
    pend = {}     # reg -> value (from movw)
    out = []
    insns = list(md.disasm(code, addr))
    for idx, insn in enumerate(insns):
        tgt = None
        why = ""
        pool = None
        m = insn.mnemonic
        ops = insn.operands
        if m == "ldr" and len(ops) == 2 and ops[1].type == ARM_OP_MEM:
            mem = ops[1].mem
            if insn.reg_name(mem.base) == "pc":
                pc = (insn.address + 4) & ~3
                poola = (pc + mem.disp) & 0xFFFFFFFF
                pool = poola
                # a pc-relative ldr loads the WORD stored at poola; that word is
                # what the firmware actually uses (pointer), so that is the target.
                off = poola - BASE
                if 0 <= off <= len(img) - 4:
                    tgt = struct.unpack_from("<I", img, off)[0]
                why = "ldr-literal"
        elif m == "add" and len(ops) >= 2 and ops[0].type == ARM_OP_REG and ops[1].type == ARM_OP_REG:
            if insn.reg_name(ops[1].reg) == "pc" and len(ops) == 3 and ops[2].type == ARM_OP_IMM:
                tgt = (((insn.address + 4) & ~3) + ops[2].imm) & 0xFFFFFFFF
                why = "adr-pc"
        elif m == "movw" and len(ops) == 2 and ops[0].type == ARM_OP_REG and ops[1].type == ARM_OP_IMM:
            pend[ops[0].reg] = ops[1].imm & 0xFFFF
        elif m == "movt" and len(ops) == 2 and ops[0].type == ARM_OP_REG and ops[1].type == ARM_OP_IMM:
            lo = pend.get(ops[0].reg)
            if lo is not None:
                tgt = ((ops[1].imm & 0xFFFF) << 16) | lo
                why = "movw/movt"
                pend.pop(ops[0].reg, None)

        if tgt is not None:
            reg = None
            if m == "ldr" and ops and ops[0].type == ARM_OP_REG:
                reg = ops[0].reg
            kind, detail = classify(insns, idx, reg)
            out.append((tgt, insn, kind, why, detail, pool))
    return out


def classify(insns, idx, reg):
    """Lexically classify how the address loaded at insns[idx] is used."""
    if reg is None:
        return "USE", ""
    look = []
    for insn in insns[idx + 1: idx + 13]:
        m = insn.mnemonic
        ops = insn.operands
        uses_reg = False
        if len(ops) >= 2 and ops[1].type == ARM_OP_REG and ops[1].reg == reg:
            uses_reg = True
        if len(ops) >= 3 and ops[2].type == ARM_OP_REG and ops[2].reg == reg:
            uses_reg = True
        if m.startswith("ldr") and len(ops) >= 2 and ops[1].type == ARM_OP_MEM:
            if ops[1].mem.base == reg:
                return "READ", "ldr [%s+0x%x]" % (reg_name(insn, reg), ops[1].mem.disp & 0xFFFFFFFF)
            return "READ", "ldr"
        if m.startswith("str") and len(ops) >= 2 and ops[1].type == ARM_OP_MEM:
            if ops[1].mem.base == reg:
                return "WRITE", "str [%s+0x%x]" % (reg_name(insn, reg), ops[1].mem.disp & 0xFFFFFFFF)
            return "WRITE", "str"
        if m in ("bl", "blx"):
            return "CALL", ""
        if m in ("mov", "movs", "add", "adds", "sub", "subs", "cmp", "and", "orr", "lsl", "lsr"):
            look.append(insn)
            if uses_reg:
                continue
            return "USE", "%s ..." % m
        if m in ("bx", "b", "beq", "bne", "bne.w", "cbz", "cbnz"):
            return "USE", "branch"
        if uses_reg and m not in ("mov", "add", "sub"):
            return "USE", m
    return "USE", ""


def decompose_cbcr(hi, lo):
    """Stored chroma is (Cr<<8)|Cb, both two's complement 8-bit, no +128 bias."""
    def s8(v):
        return v - 256 if v >= 128 else v
    return s8(hi), s8(lo)


def verify_hw_clut(img, dump_path):
    """Recompute the avio_plane_colp_init conversion and compare to the on-target dump."""
    res = {"checked": False}
    if not os.path.exists(dump_path):
        return res
    d = open(dump_path, "rb").read()
    n = struct.unpack_from("<I", d, 8)[0]
    off = 16
    blocks = []
    for _ in range(n):
        a, ln = struct.unpack_from("<II", d, off)
        off += 8
        blocks.append((a, ln, off))
        off += ln

    def locate(a):
        for ba, bl, bo in blocks:
            if ba <= a < ba + bl:
                return bo + (a - ba)
        return None

    src = []
    for i in range(256):
        src.append(struct.unpack_from("<I", img, 0x0467B88C - BASE + 4 * i)[0])

    def expand(v):
        a6 = ((v >> 24) + 3) >> 2
        r = (v >> 16) & 0xFF
        g = (v >> 8) & 0xFF
        b = v & 0xFF
        y = (601 * g + 306 * r + 117 * b) >> 10
        cb = (b * 0x200 - (r * 0xad + g * 0x153)) >> 10
        cr = (g * -0x1AD + r * 0x200 + b * -0x53) >> 10
        return ((a6 & 0xFF) << 24) | ((y & 0xFF) << 16) | ((cr & 0xFF) << 8) | (cb & 0xFF), (a6, y, cr, cb)

    exp = [expand(v)[0] for v in src]
    got = []
    for i in range(256):
        o = locate(0x05EE39E4 + 4 * i)
        got.append(struct.unpack_from("<I", d, o)[0] if o is not None else None)
    got1 = []
    for i in range(256):
        o = locate(0x05EE45E4 + 4 * i)
        got1.append(struct.unpack_from("<I", d, o)[0] if o is not None else None)

    live = []
    for i in range(256):
        o = locate(0x06291CEC + 8 * i)
        live.append(d[o:o + 8] if o is not None else None)
    liveexp = []
    for v in src:
        a6 = ((v >> 24) + 3) >> 2
        liveexp.append(bytes([0, 0, 0, 0, a6 & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF]))

    res.update(
        checked=True,
        block0_match=sum(1 for a, b in zip(exp, got) if a == b),
        block0_total=sum(1 for x in got if x is not None),
        block3_match=sum(1 for a, b in zip(exp, got1) if a == b),
        block3_total=sum(1 for x in got1 if x is not None),
        live_match=sum(1 for a, b in zip(liveexp, live) if a == b),
        live_total=sum(1 for x in live if x is not None),
        sample=[
            {"idx": i, "src": "0x%08X" % src[i], "exp": "0x%08X" % exp[i],
             "got0": ("0x%08X" % got[i]) if got[i] is not None else None}
            for i in (0, 1, 2, 3, 4, 5, 6, 7)
        ],
    )
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--addr", action="append", default=None, help="extra address (hex)")
    ap.add_argument("--json", default=None)
    ap.add_argument("--dump", default=os.path.join(ROOT, "out", "ramdump", "GX9RAM_full.BIN"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    targets = list(TARGETS)
    for a in args.addr or []:
        targets.append(("0x%08X" % int(a, 0), int(a, 0), "user"))

    img = load_image()
    funcs = load_functions()
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
    md.detail = True

    want = {t[1]: t for t in targets}
    hits = {t[1]: [] for t in targets}

    for addr, size, name in funcs:
        for tgt, insn, kind, why, detail, pool in scan_function(md, img, addr, size):
            if tgt in want:
                hits[tgt].append({
                    "site": "0x%08X" % insn.address,
                    "func": "0x%08X" % addr,
                    "func_name": name,
                    "func_size": size,
                    "offset_in_func": insn.address - addr,
                    "kind": kind,
                    "detail": detail,
                    "insn": "%s %s" % (insn.mnemonic, insn.op_str),
                    "how": why,
                    "pool": ("0x%08X" % pool) if pool is not None else None,
                })

    result = {
        "image": os.path.relpath(PROGRAM, ROOT),
        "base": "0x%08X" % BASE,
        "functions": len(funcs),
        "targets": [
            {
                "label": lab, "addr": "0x%08X" % a, "note": note,
                "hits": hits[a],
                "n_hits": len(hits[a]),
            }
            for lab, a, note in targets
        ],
    }
    result["hw_clut_verification"] = verify_hw_clut(img, args.dump)

    if not args.quiet:
        print("== %s (base %s), %d functions" % (result["image"], result["base"], len(funcs)))
        for t in result["targets"]:
            print("\n-- %s  %s  [%d refs]  %s" % (t["label"], t["addr"], t["n_hits"], t["note"]))
            for h in t["hits"]:
                print("    %-10s %s  %-24s +0x%-4x  %-32s %s" % (
                    h["kind"], h["site"], h["func_name"], h["offset_in_func"], h["insn"], h["detail"]))
        v = result["hw_clut_verification"]
        if v.get("checked"):
            print("\n-- on-target dump verification (%s)" % os.path.relpath(args.dump, ROOT))
            print("   live 0x06291CEC records  : %d/%d byte-identical to expand(PAL_SRC)"
                  % (v["live_match"], v["live_total"]))
            print("   CLUT 0x05EE39E4 (block 0): %d/%d identical to colp(PAL_SRC)"
                  % (v["block0_match"], v["block0_total"]))
            print("   CLUT 0x05EE45E4 (block 3): %d/%d identical to colp(PAL_SRC)"
                  % (v["block3_match"], v["block3_total"]))
            for s in v["sample"]:
                print("     idx %3d src=%s exp=%s got0=%s" % (s["idx"], s["src"], s["exp"], s["got0"]))
        else:
            print("\n-- no RAM dump at %s, skipping runtime verification" % args.dump)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
        if not args.quiet:
            print("\nwrote %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
