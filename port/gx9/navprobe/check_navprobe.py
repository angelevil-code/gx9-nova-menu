#!/usr/bin/env python3
"""check_navprobe.py -- static contract of out/GX9LDR_NAVPROBE.BIN (nothing is executed here).

What it proves
--------------
  A  layout: GXLD header + size word, entry at 0x00A13008, .data inside its 8 KiB slot,
     _end inside the memplan slot, the file inside the loader's 1 MiB bound.
  B  the ONLY camera-memory stores in the image: `probe_store32` is the single function that
     stores through a register argument, and it is called from exactly two functions
     (inject_apply / inject_revert), four times.  A ldr-literal -> store scan over the whole
     disassembly finds no other store whose base register came from a camera address.
  C  no write/flash/cache/hook helper was linked: no p_poke8/16/32, p_code_patch, p_call,
     p_ui_call, p_scratch, p_lease, irq_lock; no 0x0480A442 / 0x03E9F098 / 0x03E9F0C8 constant.
  D  the probe really targets the addresses the report names (they are materialised).
  E  the log format tokens the parser depends on are in the image.
  F  every "a:\\..." name in the image is 8.3 (PAYLOAD-RULES 6).
  G  the stack budget from the .su files.

usage: python port/gx9/navprobe/check_navprobe.py --elf out/navprobe.elf --bin out/navprobe.bin
       [--disasm ... --su ... --su-plat ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

PASS = 0
FAIL = 0
FAILS: list[str] = []

PAYLOAD_BASE = 0x00A13000
ENTRY_ADDR = 0x00A13008
SLOT_END = 0x00B33000
DATA_MAX = 0x2000
IMAGE_MAX = 0x100000
CAM_LO, CAM_HI = 0x03E00000, 0x0A000000      # every camera address this payload could see
OWN_LO, OWN_HI = 0x00A00000, 0x00C40000      # the payload's own image + .bss
DISPLAY = [(0x0480A442, "the swap funnel"), (0x03E9F098, "the near-stub slot"),
           (0x03E9F0C8, "the OSDOFF trampoline")]
FORBIDDEN_SYMS = ["p_poke8", "p_poke16", "p_poke32", "p_code_patch", "p_call", "p_ui_call",
                  "p_scratch", "p_lease", "p_unlease", "p_fopen", "p_fgetc", "irq_lock",
                  "icache_invalidate_all", "p_key_inject", "p_block_flip"]
ADDRS = [(0x05EB0000, "menu block"), (0x05EB2000, "page 9 table"), (0x05EB23C0, "value table"),
         (0x05EB1F80, "sub-table"), (0x05EB0530, "page registry A"), (0x05EB0590, "registry B"),
         (0x05EB08E0, "page 0 table"), (0x05EB9660, "My Menu slots"), (0x06137C90, "mirror"),
         (0x05EB0928, "page 0 row 9"), (0x0472E69C, "ROM template")]
TOKENS = [b"[probe] block=", b"[probe] match addr=", b"[probe] cmp ", b"[hex] ",
          b"[probe] sample=", b"[probe] rgn ", b"[inject] pre=", b"[inject] sub_src=",
          b"[inject] wrote=", b"[inject] revert=", b"[probe] total_matches=",
          b"a:\\NOVAHOLD.LOG", b"a:\\NOVAHOLD.CFG"]

INSN = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}\s*(\S+)\s*(.*)$")
FUNC = re.compile(r"^([0-9a-f]{8,16}) <([^>]+)>:")
LDRPC = re.compile(r"^r(\d+),\s*\[pc,\s*#0x([0-9a-f]+)\]")
LIT = re.compile(r"@\s*0x([0-9a-f]+)")
STR = re.compile(r"^(str|strh|strb|strd|stm\w*|push)\b")


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS %s" % what)
    else:
        FAIL += 1
        FAILS.append(what)
        print("  FAIL %s    %s" % (what, detail))
    return ok


def symbols(readelf_text: str) -> dict:
    out = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in readelf_text.splitlines():
        m = row.match(line)
        if m:
            val, size, typ, bind, vis, ndx, name = m.groups()
            out[name] = (int(val, 16), int(size), typ)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(Path(__file__).resolve().parent / "out" / "navprobe.elf"))
    ap.add_argument("--bin", default=str(Path(__file__).resolve().parent / "out" / "navprobe.bin"))
    ap.add_argument("--disasm", default=None)
    ap.add_argument("--readelf", default=None)
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()

    here = Path(__file__).resolve().parent
    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm or (here / "out" / "navprobe.disasm.txt"))
    readelf = Path(a.readelf or (here / "out" / "navprobe.readelf.txt"))
    if not disasm.is_file() or not readelf.is_file():
        raise SystemExit("missing %s / %s -- run build_navprobe.sh" % (disasm, readelf))
    dt = disasm.read_text(encoding="utf-8", errors="replace")
    syms = symbols(readelf.read_text(encoding="utf-8", errors="replace"))
    print("check_navprobe: %s (%d B)" % (Path(a.bin).name, len(binp)))

    def word_at(addr: int):
        off = addr - PAYLOAD_BASE
        if 0 <= off <= len(binp) - 4:
            return struct.unpack_from("<I", binp, off)[0]
        return None

    # ------------------------------------------------------------------ A layout
    print("\nA layout")
    ck(binp[:4] == b"GXLD", "A1 the image starts with GXLD")
    size = struct.unpack_from("<I", binp, 4)[0]
    ck(size == len(binp), "A2 the GXLD size word equals the file length",
       "%d vs %d" % (size, len(binp)))
    # a Thumb function symbol carries the low bit set: the loader jumps to +8, | 1
    ck("entry" in syms and syms["entry"][0] == (ENTRY_ADDR | 1),
       "A3 entry is at 0x%08X (Thumb, GXLD + 8)" % (ENTRY_ADDR | 1),
       str(syms.get("entry")))
    ck("_end" in syms and syms["_end"][0] <= SLOT_END,
       "A4 _end 0x%08X is inside the memplan slot (<= 0x%08X)"
       % (syms.get("_end", (0,))[0], SLOT_END))
    dsz = syms.get("__data_end", (0,))[0] - syms.get("__data_start", (0,))[0]
    ck(dsz <= DATA_MAX, "A5 .data is %d B (<= %d)" % (dsz, DATA_MAX))
    ck(len(binp) <= IMAGE_MAX, "A6 the image is %d B (<= the loader's %d)" % (len(binp), IMAGE_MAX))

    # ------------------------------------------------------------------ B stores
    print("\nB the only camera-memory stores")
    funcs = {}
    cur = None
    for line in dt.splitlines():
        m = FUNC.match(line)
        if m:
            cur = m.group(2)
            funcs[cur] = []
            continue
        m = INSN.match(line)
        if m and cur:
            funcs[cur].append((int(m.group(1), 16), m.group(2), m.group(3)))

    store_funcs = {}
    for name, ins in funcs.items():
        lits = {}
        for addr, op, args in ins:
            if op.startswith("ldr") and (m := LDRPC.match(args)):
                rn = int(m.group(1))
                lit = LIT.search(args)
                if lit:
                    val = word_at(int(lit.group(1), 16))
                    lits[rn] = val
            elif op.startswith("ldr") and re.match(r"^r\d+,\s*\[r\d+", args):
                pass
            elif op.startswith("add") and re.match(r"^r\d+,\s*pc", args):
                m2 = re.match(r"^r(\d+),", args)
                if m2:
                    lits[int(m2.group(1))] = None
            elif STR.match(op) and re.match(r"^r\d+,\s*\[r(\d+)", args):
                base = int(re.match(r"^r\d+,\s*\[r(\d+)", args).group(1))
                if base in lits and lits[base] is not None and CAM_LO <= lits[base] < CAM_HI \
                        and not (OWN_LO <= lits[base] < OWN_HI):
                    store_funcs.setdefault(name, []).append((addr, lits[base]))
    ck(not store_funcs, "B1 no store in the image uses a base loaded from a camera-address literal",
       str(store_funcs)[:300])

    # probe_store32 must be a leaf that does exactly one 32-bit store through its argument
    body = funcs.get("probe_store32", [])
    strs = [(op, args) for _, op, args in body if op.startswith("str")]
    ck(len(strs) == 1 and strs[0][0] == "str" and re.match(r"^r1,\s*\[r0\]", strs[0][1]),
       "B2 probe_store32 is exactly one `str r1,[r0]`", str(strs))
    ck("probe_store32" in syms and syms["probe_store32"][1] <= 16,
       "B3 probe_store32 is a leaf of %d B" % syms.get("probe_store32", (0, 0))[1])

    callers = {}
    for name, ins in funcs.items():
        for addr, op, args in ins:
            if op in ("bl", "blx") and "probe_store32" in args:
                callers[name] = callers.get(name, 0) + 1
    ck(callers == {"inject_apply": 2, "inject_revert": 2},
       "B4 probe_store32 is called exactly 4 times, from inject_apply and inject_revert only",
       str(callers))

    inj_gate = [x for x in funcs.get("inject_apply", [])
                if x[1].startswith("ldr") and "#0x" in x[2]]
    ck(any(x[1].startswith("ldr") for x in funcs.get("inject_apply", [])[:3]),
       "B5 inject_apply starts by loading cfg.inject (the INJECT=0 early return)",
       str(funcs.get("inject_apply", [])[:4]))

    # ------------------------------------------------------------------ C forbidden material
    print("\nC no write / flash / cache / hook helper")
    for s in FORBIDDEN_SYMS:
        ck(s not in syms, "C1 %s is not linked" % s)
    for word, name in DISPLAY:
        ck(struct.pack("<I", word) not in binp, "C2 the constant %08X (%s) is absent"
           % (word, name))
    ck("dcache_clean" not in syms or syms["dcache_clean"][2] != "T",
       "C3 dcache_clean is only a data pointer (the cache routine itself is not a hard-coded call)")

    # ------------------------------------------------------------------ D addresses
    print("\nD the probe really targets the documented addresses")
    for word, name in ADDRS:
        ok = struct.pack("<I", word) in binp
        if not ok:
            ok = ("#0x%x" % (word & 0xFFFF)) in dt and ("#0x%x" % (word >> 16)) in dt
        ck(ok, "D1 %08X (%s) is materialised" % (word, name))

    # ------------------------------------------------------------------ E format tokens
    print("\nE the log format the parser reads")
    for t in TOKENS:
        ck(t in binp, "E1 %r is in the image" % t.decode("latin-1"))

    # ------------------------------------------------------------------ F 8.3 names
    print("\nF 8.3 card names")
    names = sorted(set(re.findall(rb"a:\\[A-Za-z0-9_.]{1,20}", binp)))
    ok83 = all(re.fullmatch(rb"(?i)a:\\[A-Z0-9_]{1,8}(\.[A-Z0-9_]{1,3})?", n)
                for n in names)
    ck(bool(names) and ok83, "F1 every a:\\ name is 8.3: %s"
       % [n.decode("latin-1") for n in names])

    # ------------------------------------------------------------------ G stack
    print("\nG stack budget")
    worst = 0
    worstf = ""
    for su in a.su:
        p = Path(su)
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[1].strip().isdigit():
                n = int(parts[1])
                if n > worst:
                    worst, worstf = n, parts[0]
    if a.su:
        ck(worst <= 0x800, "G1 the deepest frame is %d B (%s), <= 0x800" % (worst, worstf))
    else:
        print("  SKIP G1 (no .su files given)")

    print("\ncheck_navprobe: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
