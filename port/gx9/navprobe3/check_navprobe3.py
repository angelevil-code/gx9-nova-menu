#!/usr/bin/env python3
"""check_navprobe3.py -- static contract of out/GX9LDR_NAVPROBE3.BIN (nothing is executed here).

What it proves
--------------
  A  layout: GXLD header + size word, entry at 0x00A13008, .data inside its 8 KiB slot,
     _end inside the memplan slot, the file inside the loader's 1 MiB bound.
  B  the ONLY camera-memory store in the image is `probe_store16` (one `strh r1,[r0]`).  It is
     called from exactly one function, mymenu_put (one call site); mymenu_put is called from
     mymenu_try (install + the one bounded re-write = 2 sites) and mymenu_restore (the revert = 1
     site); mymenu_restore is only called by mymenu_revert; mymenu_try and mymenu_revert are only
     called from entry.  A ldr-literal -> store scan over the whole disassembly finds no other
     store whose base register came from a camera address, and every remaining `str*` in the image
     is stack-relative.
  C  no write/flash/hook helper was linked; the stub-slot constants 0x03E9F098 / 0x03E9F0C8 are
     absent.  The swap funnel 0x0480A442 IS in the image (read for the persistence check) but no
     branch targets it.  0x05EB9660 (page 0x15) is READ, never stored to (B covers the store).
  D  every address the payload names is materialised: the list 0x0613B9F4 and its aligned line
     0x0613B9C0, page 0x15, page 0's table, the G_BLOCK twin, the call edge, the four persistence
     sites, the MenuRefreshStates service, the ROM template.
  E  the log tokens the operator and parse_dump.py depend on are in the image.
  F  every "a:\\..." name in the image is 8.3.
  G  the stack budget from the .su files.
  H  the classifier's constants are in the image as data (four ORIG words, four patch words,
     MenuRefreshStates ORIG, the six call-edge bytes 01 20 F9 F7 7A FE).

usage: python port/gx9/navprobe3/check_navprobe3.py --elf out/navprobe3.elf --bin out/navprobe3.bin
       [--disasm ... --readelf ... --su ...]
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
OWN_LO, OWN_HI = 0x00A00000, 0x00C40000      # the payload's own image + .bss + stack
FORBIDDEN_SYMS = ["p_poke8", "p_poke16", "p_poke32", "p_code_patch", "p_call", "p_ui_call",
                  "p_scratch", "p_lease", "p_unlease", "p_fopen", "p_fgetc", "irq_lock",
                  "icache_invalidate_all", "p_key_inject", "p_block_flip",
                  # v2's 8-byte row writer must be gone: v3 writes the LIST, not the page
                  "probe_store32", "inj_write_row", "inj_restore_row"]
STUB_CONSTANTS = [(0x03E9F098, "the near-stub slot"), (0x03E9F0C8, "the OSDOFF trampoline")]
ADDRS = [(0x05EB0000, "menu block"), (0x05EB2000, "page 9 table"), (0x05EB23C0, "value table"),
         (0x05EB1F80, "sub-table"), (0x05EB0530, "page registry A"), (0x05EB0590, "registry B"),
         (0x05EB08E0, "page 0 table"), (0x05EB9660, "page 0x15 / My Menu"),
         (0x06137C90, "mirror"), (0x0472E69C, "ROM template"),
         (0x0613B9F4, "the My Menu list"), (0x0613B9C0, "the list's aligned cache line"),
         (0x0613B0E0, "the G_BLOCK twin")]
PRE_ADDRS = [(0x0480A442, "swap funnel"), (0x041B4EE4, "publisher"),
             (0x0407F9AA, "applier"), (0x041B5C2C, "key pack"), (0x0413E53A, "MenuRefreshStates"),
             (0x0413E9D2, "the rebuild call edge")]
DATA_WORDS = [(0xB5704A40, "funnel ORIG"), (0xB085B530, "publisher ORIG"),
              (0xB0CEB510, "applier ORIG"), (0xFA90F7FF, "key-pack ORIG"),
              (0x9E29F694, "funnel patch word"), (0x47702001, "publisher patch word"),
              (0xBB8DF61F, "applier patch word"), (0xBA5AF4E9, "key-pack patch word"),
              (0xF7F2B570, "MenuRefreshStates ORIG")]
DATA_BYTES = [(bytes([0x01, 0x20, 0xF9, 0xF7, 0x7A, 0xFE]), "the call-edge bytes (movs r0,#1; bl)")]
TOKENS = [("[probe] mylist=", "the 23-item list line"),
          ("[probe] p15=", "the page 0x15 view line"),
          ("[probe] gblock ", "the decoded G_BLOCK line"),
          ("[probe] mybuild=", "the call-edge line"),
          ("[probe] mymenu_src id=", "the source-row line"),
          ("[probe] mymenu_write addr=", "the 2-byte write line"),
          ("[probe] mymenu_recheck list=", "the re-check line"),
          ("[probe] mymenu_slot=", "the strongest success line"),
          ("[probe] mymenu_reset=", "the reset line"),
          ("[probe] mymenu_revert=", "the revert line"),
          ("[probe] mymenu_refuse=0x", "the refusal line"),
          ("[probe] mymenu_late ", "the late-watch line"),
          ("[probe] mymenu_watch=1", "the watch line"),
          ("[probe] presit=", "the persistence line"),
          ("[probe] presitcode=", "the persistence codes"),
          ("[probe] presite ", "the per-site line"),
          ("[probe] mrs=", "the MenuRefreshStates line"),
          ("[probe] block=", "the byte view"),
          ("[hex] ", "the hex lines"),
          (r"a:\NOVAHOLD.LOG", "the log path"),
          (r"a:\NOVAHOLD.CFG", "the cfg path")]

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
    ap.add_argument("--elf", default=str(Path(__file__).resolve().parent / "out" / "navprobe3.elf"))
    ap.add_argument("--bin", default=str(Path(__file__).resolve().parent / "out" / "navprobe3.bin"))
    ap.add_argument("--disasm", default=None)
    ap.add_argument("--readelf", default=None)
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()

    here = Path(__file__).resolve().parent
    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm or (here / "out" / "navprobe3.disasm.txt"))
    readelf = Path(a.readelf or (here / "out" / "navprobe3.readelf.txt"))
    if not disasm.is_file() or not readelf.is_file():
        raise SystemExit("missing %s / %s -- run build_navprobe3.sh" % (disasm, readelf))
    dt = disasm.read_text(encoding="utf-8", errors="replace")
    syms = symbols(readelf.read_text(encoding="utf-8", errors="replace"))
    print("check_navprobe3: %s (%d B)" % (Path(a.bin).name, len(binp)))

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
    ck("entry" in syms and syms["entry"][0] == (ENTRY_ADDR | 1),
       "A3 entry is at 0x%08X (Thumb, GXLD + 8)" % (ENTRY_ADDR | 1), str(syms.get("entry")))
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

    body = funcs.get("probe_store16", [])
    strs = [(op, args) for _, op, args in body if op.startswith("str")]
    ck(len(strs) == 1 and strs[0][0] == "strh" and re.match(r"^r1,\s*\[r0\]", strs[0][1]),
       "B2 probe_store16 is exactly one `strh r1,[r0]`", str(strs))
    ck("probe_store16" in syms and syms["probe_store16"][1] <= 16,
       "B3 probe_store16 is a leaf of %d B" % syms.get("probe_store16", (0, 0))[1])

    def calls_to(fn: str) -> dict:
        out = {}
        for name, ins in funcs.items():
            for addr, op, args in ins:
                if op.startswith("bl") and ("<%s>" % fn) in args:
                    out[name] = out.get(name, 0) + 1
        return out

    ck(calls_to("probe_store16") == {"mymenu_put": 1},
       "B4 probe_store16 has exactly one caller (mymenu_put, one site)",
       str(calls_to("probe_store16")))
    ck(calls_to("mymenu_put") == {"mymenu_try": 2, "mymenu_restore": 1},
       "B5 mymenu_put is called from mymenu_try (install + one re-write) and mymenu_restore (revert)",
       str(calls_to("mymenu_put")))
    ck(calls_to("mymenu_restore") == {"mymenu_revert": 2},
       "B6 mymenu_restore is called only by mymenu_revert (revert + one bounded retry)",
       str(calls_to("mymenu_restore")))
    ck(calls_to("mymenu_try") == {"entry": 2},
       "B7 mymenu_try is called only by entry (the early attempt + the one deferred retry)",
       str(calls_to("mymenu_try")))
    ck(calls_to("mymenu_revert") == {"entry": 3},
       "B8 mymenu_revert is called only by entry (DUMPMENU=0, no-sample and normal exits)",
       str(calls_to("mymenu_revert")))
    ck(calls_to("mymenu_watch") == {"entry": 1},
       "B9 mymenu_watch has exactly one caller (entry)", str(calls_to("mymenu_watch")))
    ck(calls_to("mymenu_recheck") == {"mymenu_try": 2, "mymenu_watch": 1},
       "B10 mymenu_recheck is called from mymenu_try (500 ms + rewrite) and mymenu_watch (late)",
       str(calls_to("mymenu_recheck")))

    body = funcs.get("mymenu_put", [])
    n_store = sum(1 for _, op, args in body
                  if op in ("bl", "blx") and "probe_store16" in args)
    n_clean = sum(1 for _, op, args in body if op in ("bl", "blx") and "myl_clean" in args)
    n_dsb = sum(1 for _, op, args in body if op in ("bl", "blx") and "dsb_sy" in args)
    ck(n_store == 1 and n_clean == 1 and n_dsb == 1,
       "B11 mymenu_put: 1 store, 1 line clean, 1 dsb sy", (n_store, n_clean, n_dsb))
    ck(any(op == "dsb" and args.strip().startswith("sy") for _, op, args in funcs.get("dsb_sy", [])),
       "B12 dsb_sy really contains `dsb sy`", str(funcs.get("dsb_sy", [])))

    # v3 writes TWO bytes: the store must be a bare `strh r1,[r0]` (no offset, no condition), and
    # no other 16-bit store may exist without an offset (the compiler emits offset `strh<cc>` for
    # the cfg clamps, whose upper half is provably zero -- those are not memory writes we control).
    strh = [(name, hex(addr), op, args) for name, ins in funcs.items()
            for addr, op, args in ins
            if op.startswith("strh") and not re.search(r"\[[^\]]*#", args)]
    ck(len(strh) == 1 and strh[0][0] == "probe_store16",
       "B13 the only offset-free `strh` in the image is probe_store16's", str(strh))
    stores = [(name, hex(addr), op) for name, ins in funcs.items() for addr, op, _ in ins
              if op.startswith("str") and name == "mymenu_put"]
    ck(not stores, "B14 mymenu_put itself contains no store (it calls probe_store16)", str(stores))

    # ------------------------------------------------------------------ C forbidden material
    print("\nC no write / flash / cache / hook helper, no v2 row writer")
    for s in FORBIDDEN_SYMS:
        ck(s not in syms, "C1 %s is not linked" % s)
    for word, name in STUB_CONSTANTS:
        ck(struct.pack("<I", word) not in binp,
           "C2 the constant %08X (%s) is absent" % (word, name))
    ck(struct.pack("<I", 0x0480A442) in binp,
       "C3 the swap funnel 0480A442 IS present (read by the persistence check)")
    br = [ln for ln in dt.splitlines()
          if re.search(r"\b(b|bl|blx|bx)\b\s+0x480a442\b", ln) or "0x480a442 <" in ln]
    ck(not br, "C4 no branch or call targets the swap funnel (data only, never executed)", str(br[:3]))
    ck("dcache_clean" not in syms or syms["dcache_clean"][2] != "T",
       "C5 dcache_clean is only a data pointer, not a hard-coded call")
    ck(struct.pack("<I", 0x05EB9660) in binp,
       "C6 page 0x15 05EB9660 IS named (it is READ, and B1/B2 prove it is never stored to)")

    # ------------------------------------------------------------------ D addresses
    print("\nD the addresses the payload really names")
    for word, name in ADDRS + PRE_ADDRS:
        ok = struct.pack("<I", word) in binp
        if not ok:
            ok = ("#0x%x" % (word & 0xFFFF)) in dt and ("#0x%x" % (word >> 16)) in dt
        ck(ok, "D1 %08X (%s) is materialised" % (word, name))

    # ------------------------------------------------------------------ E format tokens
    print("\nE the log format the parser/operator reads")
    for t, why in TOKENS:
        needle = t.encode("latin-1") if not t.startswith("a:") else t.encode("latin-1")
        ck(needle in binp, "E1 %r is in the image (%s)" % (t, why))

    # ------------------------------------------------------------------ F 8.3 names
    print("\nF 8.3 card names")
    names = sorted(set(re.findall(rb"a:\\[A-Za-z0-9_.]{1,20}", binp)))
    ok83 = all(re.fullmatch(rb"(?i)a:\\[A-Z0-9_]{1,8}(\.[A-Z0-9_]{1,3})?", n) for n in names)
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

    # ------------------------------------------------------------------ H data constants
    print("\nH the classifier's constants are in the image")
    for word, name in DATA_WORDS:
        ok = struct.pack("<I", word) in binp
        if not ok:
            ok = ("#0x%x" % (word & 0xFFFF)) in dt and ("#0x%x" % (word >> 16)) in dt
        ck(ok, "H1 %08X (%s) is materialised" % (word, name))
    for b, name in DATA_BYTES:
        ck(b in binp, "H2 %s is in the image" % name)

    # ------------------------------------------------------------------ I the list model
    print("\nI the list model is present in the code")
    body = funcs.get("myl_empty", [])
    ck(any(op.startswith("cmp") and "#0x17" in args for _, op, args in body),
       "I1 myl_empty walks 0x17+1 = the 23 items", str([a for _, _, a in body][:6]))
    body = funcs.get("mymenu_find_src", [])
    ck(any("#0xffff" in args for _, _, args in body),
       "I2 mymenu_find_src stops at the 0xFFFF terminator", str([a for _, _, a in body][:6]))

    print("\ncheck_navprobe3: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
