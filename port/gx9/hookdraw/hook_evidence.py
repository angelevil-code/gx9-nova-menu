#!/usr/bin/env python3
"""hook_evidence.py -- one command that re-derives every byte-level fact reports/frame-hook.md
rests on. Read-only; prints a table, writes nothing.

  python port/gx9/hookdraw/hook_evidence.py            # everything
  python port/gx9/hookdraw/hook_evidence.py --site     # just the hook site
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PB1 = (ROOT / "out" / "gx9_dec" / "05_postboot1.bin", 0x047F0000)
P0 = (ROOT / "out" / "gx9_dec" / "03_program.bin", 0x03E80000)

FUNNEL = 0x0480A442
WRAPPER = 0x047F420A
EGL_TABLE = 0x04BC4400          # {name_ptr, fn_ptr} pair for "eglSwapBuffers"
EGL_NAME = 0x04B4C559
APP_CALL, APP_BODY = 0x0406C368, 0x0407F9AA
SRC_FN = 0x0405F850


def load(seg):
    path, base = seg
    return path.read_bytes(), base


def rd(data, base, addr, n):
    return data[addr - base: addr - base + n]


def u16(data, base, addr):
    return struct.unpack("<H", rd(data, base, addr, 2))[0]


def u32(data, base, addr):
    return struct.unpack("<I", rd(data, base, addr, 4))[0]


def dis(data, base, addr, n, title):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.detail = True
    print(f"  {title} @0x{addr:08X}:")
    for ins in md.disasm(rd(data, base, addr, n), addr):
        print(f"    {ins.address:08x}  {ins.bytes.hex():10s} {ins.mnemonic:9s} {ins.op_str}")
        if ins.mnemonic.startswith("bl") and ins.operands and ins.operands[0].type == 2:
            tgt = ins.operands[0].imm
            print(f"      -> bl target 0x{tgt & ~1:08X}{' (odd = Thumb)' if tgt & 1 else ''}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", action="store_true")
    a = ap.parse_args()
    pb, pbb = load(PB1)
    pg, pgb = load(P0)
    print(f"postboot1 0x{pbb:08X} {len(pb):,} B   program 0x{pgb:08X} {len(pg):,} B\n")

    # 1. the funnel and its uniqueness
    print("1. swap funnel")
    print(f"  bytes @0x{FUNNEL:08X}: {rd(pb, pbb, FUNNEL, 0x1E).hex(' ')}")
    sig4 = bytes.fromhex("404a70b5")
    hits = [i for i in range(len(pb)) if pb.startswith(sig4, i)]
    print(f"  '40 4a 70 b5' occurrences in postboot1: {len(hits)} at {[hex(pbb + h) for h in hits]}")
    sig12 = bytes.fromhex("404a70b5143a0c4605460146")
    print(f"  12-byte signature occurrences: {pb.count(sig12)}")
    dis(pb, pbb, FUNNEL, 0x1E, "funnel")

    # 2. the literal, and the formula trap
    print("\n2. the displaced `ldr r2,[pc,#0x100]` literal")
    for off, why in ((0x102, "site+0x102  (correct)"), (0x104, "site+0x104  (wrong by 2 B)"),
                     (0x106, "Align4(site+4)+0x100 = site+0x106 (formula, wrong)")):
        addr = FUNNEL + off
        print(f"  0x{addr:08X} = 0x{u32(pb, pbb, addr):08X}   {why}")

    # 3. the caller that writes the index back
    print("\n3. the funnel's only caller (writes S+0x0e after the exchange)")
    dis(pb, pbb, WRAPPER, 0x1A, "wrapper")
    print(f"  u16@0x{WRAPPER:08X} = 0x{u16(pb, pbb, WRAPPER):04X} (self-check value 0xB538)")

    # 4. eglSwapBuffers identity: the EGL dispatch table entry
    print("\n4. eglSwapBuffers is a *different* function: the EGL name table says so")
    name_ptr = u32(pb, pbb, EGL_TABLE - 4)
    fn_ptr = u32(pb, pbb, EGL_TABLE)
    raw = rd(pb, pbb, name_ptr, 32)
    name = raw[:raw.index(b"\0")].decode("latin-1")
    print(f"  entry @0x{EGL_TABLE - 4:08X}: name=0x{name_ptr:08X} \"{name}\"  fn=0x{fn_ptr:08X}")
    print(f"  the funnel CALLS that fn: 0x{FUNNEL + 0x0E:08X} bl 0x{u32(pb, pbb, FUNNEL + 0xE) and 0:x}")
    dis(pb, pbb, FUNNEL + 0x0E, 8, "the funnel's call into EGL")

    # 5. the applier pair and the plane-source signature (A1 addresses, not used by this payload)
    print("\n5. A1 pieces (resolved, deliberately NOT hooked: the record layout is unmeasured)")
    print(f"  call site 0x{APP_CALL:08X}: {rd(pg, pgb, APP_CALL, 4).hex(' ')}")
    dis(pg, pgb, APP_CALL, 4, "applier call")
    print(f"  body     0x{APP_BODY:08X}: {rd(pg, pgb, APP_BODY, 6).hex(' ')}")
    print(f"  plane src 0x{SRC_FN:08X}: {rd(pg, pgb, SRC_FN, 12).hex(' ')}")
    dis(pg, pgb, SRC_FN, 12, "plane_set_source prologue (r4=arg0, r6=arg1 -> 2 args)")

    # 6. the stub slot
    print("\n6. the near-stub slot (B.W range)")
    loader = ROOT / "out" / "loader_gx9.bin"
    if loader.exists():
        d = loader.read_bytes()
        print(f"  out/loader_gx9.bin = {len(d)} B; used 152 B of the 256 B window; "
              f"padding 0x98..0x100 = {set(d[0x98:0x100])}")
    off = (0x03E9F098 & ~1) - (FUNNEL + 4)
    print(f"  distance funnel->slot: {off} ({abs(off) / 1048576:.2f} MiB, limit 16.00)")

    # 7. the artefact
    print("\n7. the built artefact")
    for nm in ("GX9LDR_DISPHOLD.BIN", "GX9LDR_HOOKDRAW.BIN"):
        p = ROOT / "out" / nm
        if p.exists():
            d = p.read_bytes()
            import hashlib
            print(f"  {nm}: {len(d)} B sha256={hashlib.sha256(d).hexdigest()[:16]}… "
                  f"size_word=0x{struct.unpack_from('<I', d, 4)[0]:X}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
