#!/usr/bin/env python3
"""dis.py -- dump Thumb disassembly of a runtime address range from out/gx9_dec/*.bin
usage: python out/osdplane/dis.py 0x0407F9AA 200
"""
import sys, os
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_OPT_SKIPDATA, CS_OPT_DETAIL

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEGS = [
    ("03_program.bin", 0x03E80000),
    ("05_postboot1.bin", 0x047F0000),
    ("06_postboot2.bin", 0x04C30000),
]
def seg_for(addr):
    for name, base in reversed(SEGS):
        p = os.path.join(ROOT, "out", "gx9_dec", name)
        if os.path.exists(p) and addr >= base:
            return name, base, open(p, "rb").read()
    raise SystemExit("no segment")

def dump(addr, n, base=None, data=None, name=""):
    if data is None:
        name, base, data = seg_for(addr)
    off = addr - base
    code = data[off:off+n]
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.skipdata = True
    md.detail = True
    print(f"== {name}  addr=0x{addr:08X} off=0x{off:X} len=0x{n:X} ==")
    for ins in md.disasm(code, addr):
        b = code[ins.address-addr: ins.address-addr+ins.size].hex()
        print(f"0x{ins.address:08X}: {b:<12} {ins.mnemonic:<8} {ins.op_str}")
        if ins.mnemonic in ("pop",) and "pc" in ins.op_str:
            break
        if ins.mnemonic == "bx" and ins.op_str == "lr":
            break

def main():
    a = int(sys.argv[1], 0)
    n = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x200
    dump(a, n)
if __name__ == "__main__":
    main()
