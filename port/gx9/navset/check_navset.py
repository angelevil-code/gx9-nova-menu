#!/usr/bin/env python3
"""check_navset.py -- the static contract of out/GX9LDR_NAVSET.BIN (nothing is executed here).

What it proves
--------------
  A  layout: GXLD header + size word, entry at 0x00A13008, .data inside its 8 KiB slot,
     _end inside the memplan slot, the file inside the loader's 1 MiB bound.
  B  the write surface: exactly three poke helpers (p_poke8/16/32), each one store; their only
     caller is recipe(); recipe's five calls are in the recipe's order (page @0, item @2, value @4,
     level @0xA, table @0xC) with the G_BLOCK base materialised; recipe() is called from exactly
     read_item / commit_value / restore_gblock; p_call is called from menu_call() only, and
     menu_call materialises 0x04270043 (Thumb bit set); menu_call is called from read_item and
     commit_value only.  A disassembly-wide ldr-literal -> store scan finds no other store whose
     base came from a camera address.
  C  no takeover / no flash / no hook: p_code_patch, p_ui_call, p_scratch, p_lease, p_file_write,
     p_file_remove, p_fopen, p_log, irq_lock, dcache_clean, icache_invalidate_all, p_key_inject,
     p_block_flip, p_touch_enable are not linked; the swap funnel / stub slot / OSDOFF constants
     and the two framebuffers are absent.
  D  the payload targets the addresses the report names, including the identity gate
     (0x04270042 == 41F0E92D) and the read-back field mirror+0x48C (0x0613811C).
  E  the log format tokens the test harness and the parser depend on are in the image.
  F  every "a:\\..." name is 8.3 (PAYLOAD-RULES 6).
  G  the stack budget from the .su files.
  H  the level-2 structure: closed_loop()'s first branch is the cfg.l2set test (so L2SET=0 cannot
     reach a level-2 call), commit_value() has exactly three call sites, all inside closed_loop,
     and entry() calls closed_loop() (not commit_value()).

usage: python port/gx9/navset/check_navset.py --elf port/gx9/navset/out/navset.elf
       --bin port/gx9/navset/out/navset.bin [--disasm ... --readelf ... --su ...]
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
           (0x03E9F0C8, "the OSDOFF trampoline"), (0x09A2C800, "framebuffer A"),
           (0x09DB0800, "framebuffer B")]
FORBIDDEN_SYMS = ["p_code_patch", "p_ui_call", "p_scratch", "p_lease", "p_unlease",
                  "p_file_write", "p_file_remove", "p_fopen", "p_fread", "p_fclose",
                  "p_log", "irq_lock", "irq_restore", "dcache_clean", "icache_invalidate_all",
                  "p_key_inject", "p_block_flip", "p_touch_enable", "p_cinelike", "p_recording"]

# every constant the payload is built around (A-level evidence, see navset.h)
ADDRS = [(0x0613B0E0, "G_BLOCK"), (0x04270042, "the dispatcher"),
         (0x05EB08E0, "page 0 row table"), (0x05EB0E98, "Aspect Ratio value table"),
         (0x0613811C, "the Aspect Ratio field (mirror+0x48C)"),
         (0x06137C90, "the settings mirror"), (0x05EC1A96, "the menu cursor the level-0 branch reads"),
         (0x41F0E92D, "the dispatcher prologue")]

TOKENS = [b"[set] navset=1", b"[set] gblock ", b"[set] gb ", b"[set] row i=",
          b"[set] page0=", b"[set] rd k=", b"[set] rdsum n=", b"[set] gate dispatch=",
          b"[set] l2read item=", b"[set] l2try item=", b"[set] l2write item=",
          b"[set] l2back item=", b"[set] l2restore item=", b"[set] l2ok=",
          b"[set] l2 off=1", b"[set] l2 skip=1", b"[set] gblock_restore ok=",
          b"[set] footer ", b"[set] done=1", b"a:\\NAVSET.LOG", b"a:\\NAVSET.CFG",
          b"a:\\NOVAHOLD.CFG"]

INSN = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}\s*(\S+)\s*(.*)$")
FUNC = re.compile(r"^([0-9a-f]{8,16}) <([^>]+)>:")
CALLEE = re.compile(r"<([A-Za-z_][A-Za-z0-9_]*)>")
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


def parse_funcs(text: str) -> dict:
    funcs: dict[str, list[tuple[int, str, str]]] = {}
    cur = None
    for line in text.splitlines():
        m = FUNC.match(line)
        if m:
            cur = m.group(2)
            funcs[cur] = []
            continue
        m = INSN.match(line)
        if m and cur:
            funcs[cur].append((int(m.group(1), 16), m.group(2), m.group(3)))
    return funcs


def call_targets(funcs: dict, name: str) -> list[str]:
    """bl / blx / b / b.w / b.w to a named function, in address order (tail calls included)."""
    out = []
    for _, op, args in funcs.get(name, []):
        if op in ("bl", "blx", "b", "b.w", "bx"):
            m = CALLEE.search(args)
            if m:
                out.append(m.group(1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(Path(__file__).resolve().parent / "out" / "navset.elf"))
    ap.add_argument("--bin", default=str(Path(__file__).resolve().parent / "out" / "navset.bin"))
    ap.add_argument("--disasm", default=None)
    ap.add_argument("--readelf", default=None)
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()

    here = Path(__file__).resolve().parent
    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm or (here / "out" / "navset.disasm.txt"))
    readelf = Path(a.readelf or (here / "out" / "navset.readelf.txt"))
    if not disasm.is_file() or not readelf.is_file():
        raise SystemExit("missing %s / %s -- run build_navset.sh" % (disasm, readelf))
    dt = disasm.read_text(encoding="utf-8", errors="replace")
    syms = symbols(readelf.read_text(encoding="utf-8", errors="replace"))
    funcs = parse_funcs(dt)
    print("check_navset: %s (%d B, %d functions in the disassembly)"
          % (Path(a.bin).name, len(binp), len(funcs)))

    def word_at(addr: int):
        off = addr - PAYLOAD_BASE
        if 0 <= off <= len(binp) - 4:
            return struct.unpack_from("<I", binp, off)[0]
        return None

    def materialised(word: int) -> bool:
        """A constant is materialised either as a literal-pool word or as movw + movt."""
        if struct.pack("<I", word) in binp:
            return True
        lo, hi = "#0x%x" % (word & 0xFFFF), "#0x%x" % (word >> 16)
        return (lo in dt) and (hi in dt)

    # ------------------------------------------------------------------ A layout
    print("\nA layout")
    ck(binp[:4] == b"GXLD", "A1 the image starts with GXLD")
    size = struct.unpack_from("<I", binp, 4)[0]
    ck(size == len(binp), "A2 the GXLD size word equals the file length",
       "%d vs %d" % (size, len(binp)))
    ck("entry" in syms and syms["entry"][0] == (ENTRY_ADDR | 1),
       "A3 entry is at 0x%08X (Thumb, GXLD + 8)" % (ENTRY_ADDR | 1), str(syms.get("entry")))
    ck("_end" in syms and syms["_end"][0] <= SLOT_END,
       "A4 _end 0x%08X is inside the memplan slot (<= 0x%08X)"
       % (syms.get("_end", (0,))[0], SLOT_END))
    dsz = syms.get("__data_end", (0,))[0] - syms.get("__data_start", (0,))[0]
    ck(dsz <= DATA_MAX, "A5 .data is %d B (<= %d)" % (dsz, DATA_MAX))
    ck(len(binp) <= IMAGE_MAX, "A6 the image is %d B (<= the loader's %d)" % (len(binp), IMAGE_MAX))

    # ------------------------------------------------------------------ B write surface
    print("\nB the write surface (the recipe and nothing else)")
    for name, opname, operand in (("p_poke8", "strb", "r1, [r0]"),
                                  ("p_poke16", "strh", "r1, [r0]"),
                                  ("p_poke32", "str", "r1, [r0]")):
        body = funcs.get(name, [])
        stores = [x for x in body if x[1].startswith("str")]
        ck(len(stores) == 1 and stores[0][1] == opname and stores[0][2].startswith(operand),
           "B1 %s is exactly one `%s %s`" % (name, opname, operand), str(stores))
        ck(name in syms and syms[name][1] <= 8, "B2 %s is a leaf of %d B"
           % (name, syms.get(name, (0, 0))[1]))

    callers: dict[str, dict[str, int]] = {}
    for fn in funcs:
        for callee in call_targets(funcs, fn):
            callers.setdefault(callee, {})
            callers[callee][fn] = callers[callee].get(fn, 0) + 1

    for name, want in (("p_poke8", 2), ("p_poke16", 2), ("p_poke32", 1)):
        got = callers.get(name, {})
        ck(got == {"recipe": want}, "B3 %s is called only from recipe() (%d calls)" % (name, want),
           str(got))

    # the recipe's poke order, from the disassembly: base r7 = 0x0613B0E0, offsets 0,2,4,0xA,0xC
    body = funcs.get("recipe", [])
    base_ok = any(op == "movw" and args.startswith("r7, #0xb0e0") for _, op, args in body) and \
              any(op == "movt" and args.startswith("r7, #0x613") for _, op, args in body)
    seq = []
    last_off = None
    for _, op, args in body:
        if op == "mov" and re.match(r"^r0,\s*r7\b", args):
            last_off = 0
        elif op in ("adds", "add.w") and re.match(r"^r0,\s*r7,\s*#0x([0-9a-f]+)", args):
            last_off = int(re.match(r"^r0,\s*r7,\s*#0x([0-9a-f]+)", args).group(1), 16)
        elif op in ("bl", "b.w", "b"):
            m = CALLEE.search(args)
            if m and m.group(1).startswith("p_poke"):
                seq.append((m.group(1), last_off))
    ck(base_ok, "B4 recipe() materialises the G_BLOCK base 0x0613B0E0")
    ck(seq == [("p_poke8", 0), ("p_poke16", 2), ("p_poke16", 4), ("p_poke8", 0xA),
               ("p_poke32", 0xC)],
       "B5 recipe() pokes in the recipe's order: page@0, item@2, value@4, level@0xA, table@0xC",
       str(seq))

    ck(callers.get("recipe", {}) == {"read_item": 1, "commit_value": 1, "restore_gblock": 1},
       "B6 recipe() is called from read_item, commit_value and restore_gblock only",
       str(callers.get("recipe")))
    ck(callers.get("p_call", {}) == {"menu_call": 1},
       "B7 p_call is called from menu_call() only", str(callers.get("p_call")))
    ck(callers.get("menu_call", {}) == {"read_item": 1, "commit_value": 1},
       "B8 menu_call() is called from read_item and commit_value only",
       str(callers.get("menu_call")))

    mc = funcs.get("menu_call", [])
    thumb_ok = any(op == "movs" and re.match(r"^r0,\s*#0x43\b", args) for _, op, args in mc) and \
               any(op == "movt" and re.match(r"^r0,\s*#0x427\b", args) for _, op, args in mc)
    ck(thumb_ok, "B9 menu_call materialises 0x04270043 (dispatcher | Thumb bit, PAYLOAD-RULES 9)")

    # a disassembly-wide ldr-literal -> store scan: no store may use a camera-address literal
    store_funcs = {}
    for name, ins in funcs.items():
        if name in ("p_poke8", "p_poke16", "p_poke32"):
            continue
        lits = {}
        for addr, op, args in ins:
            if op.startswith("ldr") and (m := LDRPC.match(args)):
                lit = LIT.search(args)
                if lit:
                    lits[int(m.group(1))] = word_at(int(lit.group(1), 16))
            elif op.startswith("add") and re.match(r"^r\d+,\s*pc", args):
                m2 = re.match(r"^r(\d+),", args)
                if m2:
                    lits[int(m2.group(1))] = None
            elif STR.match(op) and re.match(r"^r\d+,\s*\[r(\d+)", args):
                base = int(re.match(r"^r\d+,\s*\[r(\d+)", args).group(1))
                if base in lits and lits[base] is not None and CAM_LO <= lits[base] < CAM_HI \
                        and not (OWN_LO <= lits[base] < OWN_HI):
                    store_funcs.setdefault(name, []).append((addr, lits[base]))
    ck(not store_funcs, "B10 no store in the image uses a base loaded from a camera-address literal",
       str(store_funcs)[:300])
    ck("probe_store32" not in syms, "B11 probe_store32 (navprobe's experiment store) is not linked")

    # ------------------------------------------------------------------ C no takeover
    print("\nC no write / flash / hook helper, no display path")
    for s in FORBIDDEN_SYMS:
        ck(s not in syms, "C1 %s is not linked" % s)
    for word, name in DISPLAY:
        ck(struct.pack("<I", word) not in binp, "C2 the constant %08X (%s) is absent" % (word, name))

    # ------------------------------------------------------------------ D addresses
    print("\nD the payload really targets the documented addresses")
    for word, name in ADDRS:
        ck(materialised(word), "D1 %08X (%s) is materialised" % (word, name))

    # ------------------------------------------------------------------ E format tokens
    print("\nE the log format the harness reads")
    for t in TOKENS:
        ck(t in binp, "E1 %r is in the image" % t.decode("latin-1"))

    # ------------------------------------------------------------------ F 8.3 names
    print("\nF 8.3 card names")
    names = sorted(set(re.findall(rb"a:\\[A-Za-z0-9_.]{1,20}", binp)))
    ok83 = all(re.fullmatch(rb"(?i)a:\\[A-Z0-9_]{1,8}(\.[A-Z0-9_]{1,3})?", n) for n in names)
    ck(bool(names) and ok83, "F1 every a:\\ name is 8.3: %s" % [n.decode("latin-1") for n in names])

    # ------------------------------------------------------------------ G stack
    print("\nG stack budget")
    worst, worstf = 0, ""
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

    # ------------------------------------------------------------------ H the level-2 structure
    print("\nH the level-2 structure (L2SET=0 cannot reach a level-2 call)")
    cl = funcs.get("closed_loop", [])
    first_branch = None
    first_bl = None
    for i, (addr, op, args) in enumerate(cl):
        if first_branch is None and op in ("beq", "bne", "cbz", "cbnz", "b", "b.w") \
                and not CALLEE.search(args):
            first_branch = i
        if first_bl is None and op in ("bl", "blx", "b", "b.w") and CALLEE.search(args):
            first_bl = i
    ck(first_branch is not None and (first_bl is None or first_branch < first_bl),
       "H1 closed_loop's first branch is before its first named call "
       "(the cfg.l2set early return)", "branch=%s first_call=%s" % (first_branch, first_bl))
    ck(any(op == "ldr" and re.match(r"^r0,\s*\[r0,\s*#0x4\]", args) for _, op, args in cl[:8]),
       "H2 closed_loop's guard loads cfg.l2set (cfg offset 0x4)")
    ck(callers.get("commit_value", {}) == {"closed_loop": 3},
       "H3 commit_value() has exactly three call sites, all inside closed_loop",
       str(callers.get("commit_value")))
    ck(callers.get("closed_loop", {}) == {"entry": 1},
       "H4 closed_loop() is called from entry only", str(callers.get("closed_loop")))
    ck(callers.get("restore_gblock", {}) == {"entry": 1},
       "H5 restore_gblock() is called from entry only (every path goes through it)",
       str(callers.get("restore_gblock")))

    print("\ncheck_navset: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
